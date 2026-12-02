"""
Context processors global untuk template Django.

`demo_mode` memetakan saklar demo:
- Mode development (DEBUG=True / IS_DEMO_MODE=True): UI Quick Demo Login, banner
  demo, dan seeder demo AKTIF.
- Mode production (DEBUG=False / IS_DEMO_MODE=False): seluruh elemen demo
  disembunyikan & seeder demo ditolak.
"""
from django.conf import settings


def demo_mode(request):
    is_demo = bool(getattr(settings, 'IS_DEMO_MODE', settings.DEBUG))
    return {
        'IS_DEMO_MODE': is_demo,
        'APP_ENV': getattr(settings, 'APP_ENV', 'development' if is_demo else 'production'),
    }
