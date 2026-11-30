import json
import urllib.error
from unittest import mock

import pytest

from portal.services.ai_gateway import (
    get_gemini_api_keys,
    call_gemini_generate_content,
    generate_gemini_json,
    DEFAULT_GEMINI_MODEL,
)

# Mock response object
class MockResponse:
    def __init__(self, data, status=200):
        self.status = status
        self.data = data.encode()
    def read(self):
        return self.data
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        pass

@pytest.fixture(autouse=True)
def set_env(monkeypatch):
    # Set environment variable for keys
    monkeypatch.setenv(
        "GEMINI_API_KEYS",
        "key1,key2,key3",
    )
    # Ensure default model is set
    monkeypatch.setenv("DEFAULT_GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

def test_get_gemini_api_keys():
    keys = get_gemini_api_keys()
    assert keys == ["key1", "key2", "key3"]

def test_successful_call(monkeypatch):
    # Simulate a successful HTTP response on the first key
    dummy_payload = {"candidates": [{"content": {"parts": [{"text": "generated"}]}}]}
    mock_resp = MockResponse(json.dumps(dummy_payload))
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: mock_resp,
    )
    result = call_gemini_generate_content("prompt", model=DEFAULT_GEMINI_MODEL)
    assert result == dummy_payload

def test_failover_calls(monkeypatch):
    # First key raises HTTPError, second raises URLError, third succeeds
    calls = []
    def fake_urlopen(req, timeout=None):
        url = req.full_url
        calls.append(url)
        if "key1" in url:
            raise urllib.error.HTTPError(url, 403, "Forbidden", hdrs=None, fp=None)
        if "key2" in url:
            raise urllib.error.URLError("Network unreachable")
        # key3 succeeds
        dummy = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        return MockResponse(json.dumps(dummy))
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = call_gemini_generate_content("test prompt", model=DEFAULT_GEMINI_MODEL)
    assert result["candidates"][0]["content"]["parts"][0]["text"] == "ok"
    # Ensure three attempts were made
    assert len(calls) == 3
    assert all("key" in c for c in calls)

def test_generate_gemini_json_uses_default(monkeypatch):
    dummy = {"candidates": [{"content": {"parts": [{"text": "default"}]}}]}
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: MockResponse(json.dumps(dummy)),
    )
    result = generate_gemini_json("any prompt")
    assert result == dummy
