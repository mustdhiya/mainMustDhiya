"""
Demo Guard: memisahkan perilaku DEBUG (development) vs PRODUCTION (DEBUG=False).

- `ensure_seed_data_guarded()`: memanggil `ensure_seed_data()` HANYA saat DEBUG=True.
  Di production, data dummy (tenant klinik, dr_hendra, dsb.) TIDAK akan di-create.
- `block_if_production(view_func)`: decorator untuk view yang HARUS TIDAK tersedia
  saat DEBUG=False (mis. Quick Demo Login, tombol demo, API config). Mengembalikan
  `HttpResponseForbidden` (HTTP 403) + log di production.
"""
import logging
from functools import wraps

from django.conf import settings
from django.http import HttpResponseForbidden

from .seed_data import ensure_seed_data, is_demo_mode

logger = logging.getLogger(__name__)


def ensure_seed_data_guarded() -> bool:
    """
    Idempotent. Returns True kalau seed demo berhasil di-load,
    False kalau mode produksi (data dummy di-skip).
    """
    if not is_demo_mode():
        return False
    ensure_seed_data()
    return True


def block_if_production(view_func):
    """Decorator: view tidak boleh diakses saat DEBUG=False."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if is_demo_mode():
            return view_func(request, *args, **kwargs)
        logger.warning(
            'Blocked demo-only view in production: %s (user=%s, path=%s)',
            view_func.__name__,
            getattr(getattr(request, 'user', None), 'username', 'anonymous'),
            getattr(request, 'path', ''),
        )
        return HttpResponseForbidden(
            'Fitur demo tidak tersedia di lingkungan produksi. '
            'Gunakan akun resmi (mis. pmb_stiksam atau akun SPOC MDT) untuk login.'
        )

    return _wrapped
