"""
Remote text-generation providers (D-007, D-016). Standard library only (``urllib``), no SDK install.

``groq`` uses Groq's OpenAI-compatible chat API. Only drafting and summary text is sent; CVs, contact
details, CGPA and names are never sent (NF2, NF3). Every call has a timeout (NF1).

Model mismatch protection: providers retire models often. On first use UIMS reads the list of models
the API key can use. If ``AI_MODEL`` is empty or not available, the best available chat model from
``PREFERRED_MODELS`` is used instead (a warning is logged). A call that fails with a model error
refreshes the list and retries once.
"""

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

API_BASE = {
    'groq': 'https://api.groq.com/openai/v1',
}

# Best first. Used when AI_MODEL is empty or not available for the key.
PREFERRED_MODELS = [
    'openai/gpt-oss-120b',
    'llama-3.3-70b-versatile',
    'openai/gpt-oss-20b',
    'qwen/qwen3.8-27b',
    'llama-3.1-8b-instant',
]
# Models that are not general chat models (speech, audio, safety classifiers).
NON_CHAT = re.compile(r'whisper|orpheus|tts|guard|safeguard|embed', re.I)
REASONING = re.compile(r'gpt-oss|qwen3|deepseek-r1|reasoning', re.I)
MODEL_LIST_TTL = 3600

SYSTEM_PROMPT = (
    'You help staff of a university internship system. Write in plain, professional English. '
    'Only use the facts you are given; do not invent names, numbers or personal details. '
    'Return only the requested text, without preamble.'
)

_lock = threading.Lock()
_cache = {'models': None, 'fetched_at': 0.0, 'resolved': None, 'cooldown_until': 0.0}


def _parse_wait(value, default=60.0):
    """Seconds from a Retry-After header or Groq reset value like '7m12s', '697ms', '1m26.4s'."""
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        pass
    total = 0.0
    for number, unit in re.findall(r'([\d.]+)(ms|h|m|s)', value):
        total += float(number) * {'ms': 0.001, 's': 1, 'm': 60, 'h': 3600}[unit]
    return total or default


def cooling_down():
    """True while the provider asked us to wait after a rate limit (HTTP 429)."""
    return time.time() < _cache['cooldown_until']


class ProviderError(Exception):
    pass


def remote_enabled():
    return settings.AI_PROVIDER in API_BASE and bool(settings.AI_API_KEY)


def configured_model():
    from apps.core.site import site_settings
    return (site_settings().ai_model or settings.AI_MODEL or '').strip()


def timeout_seconds():
    from apps.core.site import site_settings
    return site_settings().ai_timeout_seconds or settings.AI_TIMEOUT_SECONDS


def _request(path, payload=None):
    req = urllib.request.Request(
        API_BASE[settings.AI_PROVIDER] + path,
        data=json.dumps(payload).encode('utf-8') if payload is not None else None,
        method='POST' if payload is not None else 'GET',
        headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {settings.AI_API_KEY}',
                 'User-Agent': 'UIMS/1.0'},
    )
    with urllib.request.urlopen(req, timeout=timeout_seconds()) as resp:
        return json.loads(resp.read().decode('utf-8'))


def available_models(refresh=False):
    """Chat models this API key can use (cached for an hour). Empty list if the list cannot be read."""
    with _lock:
        fresh = _cache['models'] is not None and time.time() - _cache['fetched_at'] < MODEL_LIST_TTL
        if fresh and not refresh:
            return _cache['models']
    try:
        data = _request('/models')
        models = sorted(m['id'] for m in data.get('data', []) if m.get('active', True) and not NON_CHAT.search(m['id']))
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError) as exc:
        logger.warning('Could not read the AI model list: %s', exc.__class__.__name__)
        models = []
    with _lock:
        _cache.update(models=models, fetched_at=time.time(), resolved=None)
    return models


def model_name(refresh=False):
    """The model actually used: AI_MODEL when available, otherwise the best available fallback."""
    configured = configured_model()
    with _lock:
        if _cache['resolved'] and _cache.get('configured') == configured and not refresh:
            return _cache['resolved']
    models = available_models(refresh=refresh)
    if not models:  # list unknown: trust the configuration
        chosen = configured or PREFERRED_MODELS[0]
    elif configured in models:
        chosen = configured
    else:
        chosen = next((m for m in PREFERRED_MODELS if m in models), models[0])
        if configured:
            logger.warning('AI_MODEL "%s" is not available for this API key; using "%s" instead. '
                           'Update AI_MODEL in .env.', configured, chosen)
    with _lock:
        _cache['resolved'] = chosen
        _cache['configured'] = configured
    return chosen


def clean_reply(text):
    """Remove hidden reasoning (<think>...</think>) that some models return."""
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S | re.I)
    # Plain punctuation renders the same in every font, email client and export.
    text = text.translate({0x2011: '-', 0x2010: '-', 0x2013: '-', 0x2014: '-', 0x202F: ' ', 0x00A0: ' ',
                           0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2022: '-'})
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)  # drop Markdown bold; templates show plain text
    text = '\n'.join(line.rstrip() for line in text.splitlines())
    return text.strip()


def _payload(model, prompt, max_tokens):
    payload = {
        'model': model,
        'messages': [{'role': 'system', 'content': SYSTEM_PROMPT}, {'role': 'user', 'content': prompt}],
        'temperature': 0.3,
    }
    if REASONING.search(model):
        # Reasoning models spend tokens thinking before they answer; give them room and keep thinking short.
        payload['max_completion_tokens'] = max(max_tokens * 4, 1500)
        if 'gpt-oss' in model:
            payload['reasoning_effort'] = 'low'
    else:
        payload['max_tokens'] = max_tokens
    return payload


def _is_model_error(code, body):
    return code in (400, 404) and ('model' in body.lower())


def chat(prompt, max_tokens=500):
    """Send one prompt and return the reply text. Raises ProviderError on any failure."""
    if not remote_enabled():
        raise ProviderError('No remote AI provider is configured.')
    if cooling_down():
        raise ProviderError('AI provider rate limit reached; using the built-in assistant for now.')
    for attempt in (1, 2):
        model = model_name(refresh=attempt == 2)
        try:
            data = _request('/chat/completions', _payload(model, prompt, max_tokens))
            text = clean_reply(data['choices'][0]['message'].get('content') or '')
        except urllib.error.HTTPError as exc:
            body = exc.read().decode('utf-8', 'ignore')[:500] if exc.fp else ''
            if exc.code == 429:  # rate limit: wait as long as the provider asks, then try again
                wait = _parse_wait(exc.headers.get('retry-after') or exc.headers.get('x-ratelimit-reset-tokens'))
                with _lock:
                    _cache['cooldown_until'] = time.time() + min(max(wait, 5.0), 3600.0)
                logger.warning('AI provider rate limit reached; pausing remote calls for %.0f s.', wait)
                raise ProviderError('AI provider rate limit reached.') from exc
            if attempt == 1 and _is_model_error(exc.code, body):
                logger.warning('AI model "%s" was refused (%s); refreshing the model list.', model, exc.code)
                continue
            logger.warning('AI provider HTTP %s', exc.code)
            raise ProviderError('AI provider unavailable.') from exc
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError, OSError) as exc:
            logger.warning('AI provider call failed: %s', exc.__class__.__name__)
            raise ProviderError('AI provider unavailable.') from exc
        if not text:
            raise ProviderError('AI provider returned no text.')
        return text
    raise ProviderError('AI provider unavailable.')
