"""
Shared Gemini AI Gateway with Automatic Multi-Key Failover:
- Reads GEMINI_API_KEYS (comma-separated) and GEMINI_API_KEY from environment/settings.
- Automatically fails over from key 1 -> key 2 -> key 3 on HTTP/network/timeout errors.
- Never logs or exposes raw API keys.
"""
import base64
import http.client
import json
import logging
import os
import urllib.error
import urllib.request
from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = 'gemini-flash-lite-latest'
DEFAULT_TIMEOUT_SEC = 18.0


def _get_config(key: str, default: str = '') -> str:
    """Return a configuration value from environment variables.
    Previously this also consulted Django settings, which caused failures in
    test environments where settings are not configured. We now solely rely on
    OS environment variables to keep the gateway lightweight and test‑friendly.
    """
    return os.getenv(key, default).strip()


def get_gemini_api_keys() -> list[str]:
    """Return deduplicated list of configured Gemini API keys in priority order."""
    keys: list[str] = []
    seen: set[str] = set()
    multi_raw = _get_config('GEMINI_API_KEYS')
    single_raw = _get_config('GEMINI_API_KEY')
    for chunk in (multi_raw.split(',') if multi_raw else []) + ([single_raw] if single_raw else []):
        cleaned = chunk.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            keys.append(cleaned)
    return keys


def extract_json_object(raw_text: str) -> dict | None:
    text = (raw_text or '').strip()
    if not text:
        return None
    if text.startswith('```'):
        lines = text.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith('```'):
            lines = lines[:-1]
        text = '\n'.join(lines).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start:end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
        return None


def call_gemini_generate_content(
    parts: list[dict] | str,
    model: str = '',
    timeout: float = DEFAULT_TIMEOUT_SEC,
    **kwargs,
) -> dict | bytes | None:

    """Call Gemini generateContent across configured API keys with automatic failover.
    Supports both the newer `model` argument and legacy `model_name` keyword for
    compatibility with existing code. The effective model name is the first
    non‑empty value among `model` and `kwargs.get('model_name')`.
    """
    # Resolve model name from possible arguments.
    model_name = model.strip() or str(kwargs.get('model_name', '')).strip() or _get_config('SOCIFY_GEMINI_MODEL', DEFAULT_GEMINI_MODEL)
    keys = get_gemini_api_keys()
    if not keys:
        return None

    if isinstance(parts, str):
        parts = [{'text': parts}]

    base_url = f'https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent'
    body_obj: dict = {'contents': [{'parts': parts}]}
    generation_config = kwargs.get('generation_config')
    if isinstance(generation_config, dict) and generation_config:
        body_obj['generationConfig'] = generation_config
    payload = json.dumps(body_obj).encode('utf-8')

    for idx, api_key in enumerate(keys, start=1):
        url = f'{base_url}?key={api_key}'
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                'Content-Type': 'application/json',
                'x-goog-api-key': api_key,
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
                try:
                    return json.loads(raw_bytes.decode('utf-8'))
                except Exception:
                    return raw_bytes
        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
        ) as exc:
            logger.warning(
                'Gemini API key #%d/%d failed (%s); failing over to next key.',
                idx,
                len(keys),
                type(exc).__name__,
            )
    return None




def generate_gemini_json(prompt: str, model_name: str = '', timeout: float = DEFAULT_TIMEOUT_SEC) -> dict | None:
    """Generate a JSON object via Gemini with automatic multi-key failover.
    Extracts an inner JSON object when candidates text contains valid JSON;
    otherwise returns the raw response dict.
    """
    result = call_gemini_generate_content([{'text': prompt}], model_name=model_name, timeout=timeout)
    if isinstance(result, (bytes, bytearray)):
        try:
            result = json.loads(result.decode('utf-8'))
        except Exception:
            return None
    if isinstance(result, dict):
        try:
            inner_text = result['candidates'][0]['content']['parts'][0]['text']
            parsed_inner = extract_json_object(inner_text)
            if isinstance(parsed_inner, dict):
                return parsed_inner
        except (KeyError, IndexError, TypeError):
            pass
        return result
    return None


def generate_gemini_multimodal_raw(
    prompt_text: str,
    raw_bytes: bytes,
    mime_type: str,
    model_name: str = '',
    timeout: float = DEFAULT_TIMEOUT_SEC,
) -> bytes | None:
    """Send text + inline_data media to Gemini with automatic multi-key failover."""
    b64 = base64.b64encode(raw_bytes).decode('ascii')
    parts = [
        {'text': prompt_text},
        {'inline_data': {'mime_type': mime_type, 'data': b64}},
    ]
    return call_gemini_generate_content(parts, model_name=model_name, timeout=timeout)
