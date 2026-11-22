"""
cPanel Phusion Passenger WSGI entrypoint for PT MUSTDHIYA TEKNOLOGI INDONESIA (mustdhiya.com).
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Pastikan direktori root proyek selalu ada di sys.path (mencegah ModuleNotFoundError di cPanel)
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# Muat file .env secara otomatis sebelum Django menginisialisasi settings
env_path = BASE_DIR / ".env"
if env_path.exists():
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path)
    except ImportError:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mainMustDhiya.settings")

from mainMustDhiya.wsgi import application  # noqa: E402, F401
