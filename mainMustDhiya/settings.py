"""
Django settings for mainMustDhiya project — PT MUSTDHIYA TEKNOLOGI INDONESIA (MDT)
Digital Department as a Service (DDaaS) & AI Business Automation.
Production-ready for cPanel Phusion Passenger (mustdhiya.com) & Local XAMPP Development.
"""

import os
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Muat variabel lingkungan dari file .env jika tersedia
_ENV_FILE = BASE_DIR / '.env'
if _ENV_FILE.exists():
    try:
        from dotenv import load_dotenv
        load_dotenv(_ENV_FILE)
    except ImportError:
        for _raw in _ENV_FILE.read_text(encoding='utf-8').splitlines():
            _line = _raw.strip()
            if not _line or _line.startswith('#') or '=' not in _line:
                continue
            _k, _v = _line.split('=', 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ('true', '1', 'yes', 'on')


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(name, '').strip()
    if not raw:
        return default
    return [item.strip() for item in raw.split(',') if item.strip()]


# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-k#s6ipyxkp$9*sqy(1)5u&8qqemz^mm5k1$3=9*ys+rk)5@9lb',
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = _env_bool('DJANGO_DEBUG', default=True)

# Mode aplikasi: 'development' / 'production'.
# DEBUG=True  -> environment development : seeder & UI akun demo AKTIF.
# DEBUG=False -> environment production  : seeder demo DITOLAK (CommandError),
#                                          seluruh tombol/banner demo disembunyikan,
#                                          password akun produksi dari env (STIKSAM_OWNER_PASSWORD, dll).
APP_ENV = os.environ.get('APP_ENV', 'production').strip().lower()
IS_PRODUCTION = APP_ENV == 'production' or not DEBUG

# Saklar demo eksplisit — DAPAT di-override oleh `IS_DEMO_MODE` (env).
# Django test runner memaksa settings.DEBUG=False pada proses test, sehingga
# kita tidak bisa andalkan `settings.DEBUG` saat test; flag ini bisa di-override
# secara eksplisit via env IS_DEMO_MODE=True/False (atau via override_settings).
IS_DEMO_MODE = _env_bool('IS_DEMO_MODE', default=DEBUG)

# Default development server port (8001 to avoid conflicts with services on 8000)
DEV_SERVER_PORT = int(os.environ.get('PORT', 8001))

ALLOWED_HOSTS = _env_list(
    'DJANGO_ALLOWED_HOSTS',
    ['mustdhiya.com', 'www.mustdhiya.com', 'localhost', '127.0.0.1', 'testserver'],
)

CSRF_TRUSTED_ORIGINS = _env_list(
    'DJANGO_CSRF_TRUSTED_ORIGINS',
    [
        'https://mustdhiya.com',
        'https://www.mustdhiya.com',
        'http://mustdhiya.com',
        'http://www.mustdhiya.com',
        'http://127.0.0.1:8001',
        'http://localhost:8001',
    ],
)


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'rest_framework',
    'portal.apps.PortalConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'mainMustDhiya.urls'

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
                'portal.context_processors.demo_mode',
            ],
        },
    },
]

WSGI_APPLICATION = 'mainMustDhiya.wsgi.application'


# Database Architecture:
# Mendukung MySQL cPanel / XAMPP (default), PostgreSQL (via POSTGRES_DB), atau SQLite (via USE_SQLITE=1).
if os.environ.get('POSTGRES_DB'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('POSTGRES_DB', 'mdt_ddaas_db'),
            'USER': os.environ.get('POSTGRES_USER', 'postgres'),
            'PASSWORD': os.environ.get('POSTGRES_PASSWORD', ''),
            'HOST': os.environ.get('POSTGRES_HOST', '127.0.0.1'),
            'PORT': os.environ.get('POSTGRES_PORT', '5432'),
            'CONN_MAX_AGE': 60,
        }
    }
elif _env_bool('USE_SQLITE', default=False):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
else:
    MYSQL_DB_NAME = os.environ.get('MYSQL_DB', 'db_mustdhiya')
    MYSQL_USER = os.environ.get('MYSQL_USER', 'root')
    MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
    MYSQL_HOST = os.environ.get('MYSQL_HOST', '127.0.0.1')
    MYSQL_PORT = int(os.environ.get('MYSQL_PORT', '3306'))

    # Auto-create database hanya aktif di local XAMPP dev (di cPanel database dibuat lewat panel)
    if _env_bool('MYSQL_AUTO_CREATE_DB', default=DEBUG):
        try:
            import pymysql
            with pymysql.connect(
                host=MYSQL_HOST,
                port=MYSQL_PORT,
                user=MYSQL_USER,
                password=MYSQL_PASSWORD,
                connect_timeout=3,
            ) as _conn:
                with _conn.cursor() as _cur:
                    _cur.execute(
                        f"CREATE DATABASE IF NOT EXISTS `{MYSQL_DB_NAME}` "
                        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
                    )
        except Exception:
            pass

    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.mysql',
            'NAME': MYSQL_DB_NAME,
            'USER': MYSQL_USER,
            'PASSWORD': MYSQL_PASSWORD,
            'HOST': MYSQL_HOST,
            'PORT': str(MYSQL_PORT),
            'CONN_MAX_AGE': 60,
            'OPTIONS': {
                'charset': 'utf8mb4',
                'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
            },
        }
    }


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Internationalization
LANGUAGE_CODE = 'id-id'
TIME_ZONE = 'Asia/Makassar'  # WITA (Kalimantan Timur - BRIDA Kaltim / UMKT)
USE_I18N = True
USE_TZ = True


# Authentication Redirects
LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/login/'


# Django REST Framework Configuration
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.BasicAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ],
}

# Omnichannel AI CS Webhook Secret (n8n.mustdhiya.com -> /api/v1/omnichannel/webhook/)
# Di production (DJANGO_DEBUG=False), wajib diset via env MDT_OMNICHANNEL_WEBHOOK_SECRET (fail-closed jika kosong).
OMNICHANNEL_DEV_WEBHOOK_FALLBACK = 'mdt-dev-omnichannel-webhook-secret'
OMNICHANNEL_WEBHOOK_SECRET = os.environ.get('MDT_OMNICHANNEL_WEBHOOK_SECRET', '').strip()
if not OMNICHANNEL_WEBHOOK_SECRET and DEBUG:
    OMNICHANNEL_WEBHOOK_SECRET = OMNICHANNEL_DEV_WEBHOOK_FALLBACK


# Static & Media files (WhiteNoise CompressedStaticFilesStorage untuk DEBUG=False di cPanel)
STATIC_URL = '/static/'
MEDIA_URL = '/media/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_ROOT = BASE_DIR / 'media'

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}


# Production Security Headers (Otomatis aktif saat DJANGO_DEBUG=False)
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = _env_bool('DJANGO_SECURE_SSL_REDIRECT', default=True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'


# Production Logging (Menulis error penting ke stderr agar terbaca di stderr.log cPanel)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '[{asctime}] {levelname} {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'loggers': {
        'django.request': {
            'handlers': ['console'],
            'level': 'ERROR',
            'propagate': False,
        },
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
