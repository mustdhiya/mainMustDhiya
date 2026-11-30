# AI Gateway Service

This module provides a thin wrapper around the Gemini API for generating content.

## Overview

`portal/services/ai_gateway.py` implements:
- Loading multiple API keys from the environment variable `GEMINI_API_KEYS` (comma‑separated).
- Automatic fail‑over: if a request to a key raises a network‑related exception (e.g., `urllib.error.HTTPError`, `URLError`, or a timeout), the next key in the list is tried.
- Simple helper functions:
  - `get_gemini_api_keys()` – parses the env var.
  - `call_gemini_generate_content(prompt: str, model: str = DEFAULT_GEMINI_MODEL) -> dict` – performs the HTTP request and returns the decoded JSON.
  - `generate_gemini_json(prompt: str) -> dict` – convenience wrapper that uses the default model.

The gateway is deliberately **standard‑library only** (uses `urllib.request` and `json`). No external dependencies are required, keeping the deployment footprint small.

## Configuration

Add the following entries to your project's ``.env`` (and ``.env.example``):

```
# Comma-separated list of Gemini API keys. Keys are tried in order.
GEMINI_API_KEYS=your-gemini-api-key-1,your-gemini-api-key-2,your-gemini-api-key-3

# Default model to use (must be an available Gemini model).
DEFAULT_GEMINI_MODEL=gemini-flash-latest
```

The service will raise a `RuntimeError` at start‑up if `GEMINI_API_KEYS` is empty.

## Usage Example

```python
from portal.services.ai_gateway import generate_gemini_json

prompt = "Write a short marketing copy for a new AI‑powered ad analysis tool."
result = generate_gemini_json(prompt)
print(result["candidates"][0]["content"]["parts"][0]["text"])  # → generated copy
```

All existing code (e.g., `socify_strategist.py`, `socify_extractor.py`) now imports these helpers, so you can continue using the same function signatures as before.

## Testing

Run the gateway unit tests with:
```
$ pytest portal/tests/test_ai_gateway.py
```
They mock HTTP responses to ensure the fail‑over logic works as expected.

---

**Note:** The gateway does **not** implement any rate‑limiting or caching. If you need those, wrap the helper functions in your own layer.
