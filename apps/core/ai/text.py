"""Text helpers for the local AI provider (standard library only)."""

import logging
import re
import zipfile

logger = logging.getLogger(__name__)

STOPWORDS = set("""
a about above after again against all am an and any are as at be because been before being below between both but by
can could did do does doing down during each few for from further had has have having he her here hers him his how i
if in into is it its itself just me more most my no nor not now of off on once only or other our out over own same she
should so some such than that the their them then there these they this those through to too under until up very was
we were what when where which while who whom why will with you your yours will must able work working team teams
student students intern interns internship internships good strong knowledge experience basic understanding skill
skills year years week weeks month months etc using use used also new including include well
""".split())

WORD_RE = re.compile(r'[a-z0-9][a-z0-9+#.]*[a-z0-9+#]|[a-z0-9]')


def tokens(text):
    """Lower-case keyword tokens without stopwords."""
    found = WORD_RE.findall((text or '').lower())
    return [t.strip('.') for t in found if t.strip('.') and t not in STOPWORDS and len(t) > 1]


def terms(text):
    """Set of single-word tokens plus comma-separated phrases (e.g. 'machine learning')."""
    result = set(tokens(text))
    for phrase in re.split(r'[,\n;/]', (text or '').lower()):
        phrase = ' '.join(tokens(phrase))
        if ' ' in phrase and len(phrase) <= 40:
            result.add(phrase)
    return result


def sentences(text):
    parts = re.split(r'(?<=[.!?])\s+|\n+', (text or '').strip())
    return [p.strip() for p in parts if len(p.strip()) > 3]


def cv_text(file_field, limit=20000):
    """Plain text of a CV (DOCX via zipfile; TXT). PDF/DOC are skipped without extra libraries."""
    if not file_field:
        return ''
    name = file_field.name.lower()
    try:
        if name.endswith('.docx'):
            with zipfile.ZipFile(file_field.path) as archive:
                xml = archive.read('word/document.xml').decode('utf-8', 'ignore')
            return re.sub(r'<[^>]+>', ' ', xml)[:limit]
        if name.endswith('.txt'):
            with open(file_field.path, encoding='utf-8', errors='ignore') as handle:
                return handle.read(limit)
    except (OSError, KeyError, zipfile.BadZipFile, ValueError):
        logger.warning('Could not read CV text for %s', file_field.name)
    return ''
