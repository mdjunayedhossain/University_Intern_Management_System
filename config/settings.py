"""
Django settings for the University Intern Management System (UIMS).

Values that differ between machines (secret key, debug flag, database
credentials, email account) are read from the .env file in the project root.
Copy .env.example to .env and fill in your own values.

UIMS runs only on packages that are already installed on the machine (D-015):
Django and psycopg2. The .env file is read by a small built-in loader.
"""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env_file(path):
    """Load KEY=VALUE lines from a .env file into os.environ (existing variables win)."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ.setdefault(key, value)


load_env_file(BASE_DIR / '.env')


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
DEBUG = env_bool('DEBUG', True)
SECRET_KEY = os.getenv('SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured('SECRET_KEY must be set in .env when DEBUG=False.')
    SECRET_KEY = 'dev-only-insecure-key-change-me'
ALLOWED_HOSTS = [h.strip() for h in os.getenv('ALLOWED_HOSTS', '127.0.0.1,localhost').split(',') if h.strip()]


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

UIMS_APPS = [
    'apps.accounts',       # users, roles, registration, login, account approval
    'apps.core',           # home page, dashboards, public intern page, shared utilities
    'apps.profiles',       # student, supervisor and company profiles
    'apps.internships',    # internship posts, applications, placements
    'apps.proposals',      # project proposals and proposal reviews
    'apps.tasks',          # weekly tasks, submissions and task reviews
    'apps.meetings',       # meeting requests, meetings, calendar
    'apps.extensions',     # extension requests, opinions and decisions
    'apps.evaluations',    # evaluations, grading criteria, final grades, certificates
    'apps.notifications',  # dashboard and email notifications
    'apps.reports',        # analytics, reports, audit trail, backups
]

INSTALLED_APPS = DJANGO_APPS + UIMS_APPS

AUTH_USER_MODEL = 'accounts.User'
AUTHENTICATION_BACKENDS = ['apps.accounts.backends.ApprovedUserBackend']

LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'core:dashboard'
LOGOUT_REDIRECT_URL = 'core:home'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'apps.accounts.middleware.ApprovalGateMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.navigation',
                'apps.notifications.context_processors.notifications',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# ---------------------------------------------------------------------------
# Database: PostgreSQL in production, SQLite until a PostgreSQL server exists (D-015)
# ---------------------------------------------------------------------------
DB_ENGINE = os.getenv('DB_ENGINE', 'sqlite').strip().lower()

if DB_ENGINE == 'postgresql':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('DB_NAME', 'uims_db'),
            'USER': os.getenv('DB_USER', 'postgres'),
            'PASSWORD': os.getenv('DB_PASSWORD', ''),
            'HOST': os.getenv('DB_HOST', '127.0.0.1'),
            'PORT': os.getenv('DB_PORT', '5432'),
            'CONN_MAX_AGE': 60,
        }
    }
elif DB_ENGINE == 'sqlite':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / os.getenv('SQLITE_NAME', 'db.sqlite3'),
        }
    }
else:
    raise ImproperlyConfigured("DB_ENGINE must be 'postgresql' or 'sqlite'.")

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------
LANGUAGE_CODE = 'en-us'
TIME_ZONE = os.getenv('TIME_ZONE', 'UTC')
USE_I18N = True
USE_TZ = True
DATE_FORMAT = 'd M Y'
DATETIME_FORMAT = 'd M Y, H:i'


# ---------------------------------------------------------------------------
# Static and uploaded files
# ---------------------------------------------------------------------------
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = 'media/'  # never served publicly; downloads go through /files/ (D-008)
MEDIA_ROOT = BASE_DIR / 'media'  # CVs, proposals, task files, certificates, reports

MAX_UPLOAD_SIZE_MB = env_int('MAX_UPLOAD_SIZE_MB', 10)
DATA_UPLOAD_MAX_MEMORY_SIZE = (MAX_UPLOAD_SIZE_MB + 1) * 1024 * 1024


# ---------------------------------------------------------------------------
# Email (console backend prints emails in the terminal during development)
# ---------------------------------------------------------------------------
EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = os.getenv('EMAIL_HOST', 'localhost')
EMAIL_PORT = env_int('EMAIL_PORT', 25)
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '').replace(' ', '')  # Gmail shows app passwords with spaces
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', False)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'UIMS <no-reply@uims.local>')
SITE_URL = os.getenv('SITE_URL', 'http://127.0.0.1:8000').rstrip('/')


# ---------------------------------------------------------------------------
# UIMS features
# ---------------------------------------------------------------------------
AI_PROVIDER = os.getenv('AI_PROVIDER', 'local').strip().lower()  # groq | local | none (D-007)
AI_API_KEY = os.getenv('AI_API_KEY', '')
AI_MODEL = os.getenv('AI_MODEL', '')
AI_TIMEOUT_SECONDS = env_int('AI_TIMEOUT_SECONDS', 15)
AI_USER_HOURLY_LIMIT = env_int('AI_USER_HOURLY_LIMIT', 20)  # AI text requests per user per hour (0 = no cap)
MEETING_LINK_PROVIDER = os.getenv('MEETING_LINK_PROVIDER', 'manual')  # D-012
BACKUP_DIR = Path(os.getenv('BACKUP_DIR', 'backups'))
if not BACKUP_DIR.is_absolute():
    BACKUP_DIR = BASE_DIR / BACKUP_DIR
BACKUP_KEEP = env_int('BACKUP_KEEP', 30)
PG_DUMP_PATH = os.getenv('PG_DUMP_PATH', 'pg_dump')


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'simple': {'format': '{asctime} {levelname} {name}: {message}', 'style': '{'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'}},
    'loggers': {'apps': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO')}},
}


# ---------------------------------------------------------------------------
# Production security (active when DEBUG=False)
# ---------------------------------------------------------------------------
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)
    SECURE_HSTS_SECONDS = env_int('SECURE_HSTS_SECONDS', 31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_HTTPONLY = True
    X_FRAME_OPTIONS = 'DENY'


# ---------------------------------------------------------------------------
# Tests never call external services (CONVENTIONS §11): no real AI provider, no SMTP.
# ---------------------------------------------------------------------------
TESTING = len(sys.argv) > 1 and sys.argv[1] == 'test'
if TESTING:
    AI_PROVIDER = 'local'
    AI_API_KEY = ''
    EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
