"""Offline unit tests for the Google Gemini fallback clients."""

import io
import json
import urllib.error
from pathlib import Path

import pytest

from andaazai.agents.gemini_client import GeminiModelClient, GeminiVisionClient
from andaazai.agents.model_client import ModelOutputError
from andaazai.config import Settings
from andaazai.schemas import ClipTimestamp


def _gemini_response(text: str) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, model_provider="gemini", gemini_api_key="test-key", **overrides)


def test_missing_api_key_raises() -> None:
    cfg = Settings(_env_file=None, model_provider="gemini", gemini_api_key=None)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiModelClient(cfg)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiVisionClient(cfg)


def test_gemini_model_client_parses_structured_output() -> None:
    calls: list[tuple[str, dict]] = []

    def fake_post(url: str, payload: dict) -> dict:
        calls.append((url, payload))
        return _gemini_response('{"start_sec": 5.0, "end_sec": 12.0}')

    client = GeminiModelClient(_settings(), post_fn=fake_post, sleep_fn=lambda _: None)
    result = client.structured(ClipTimestamp, "sys", "extract clip")

    assert result == ClipTimestamp(start_sec=5.0, end_sec=12.0)
    assert "gemini-3.5-flash-lite:generateContent" in calls[0][0]
    assert calls[0][1]["generationConfig"]["responseMimeType"] == "application/json"


def test_gemini_model_client_raises_model_output_error_on_invalid_json() -> None:
    client = GeminiModelClient(
        _settings(),
        post_fn=lambda _u, _p: _gemini_response("not json"),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ModelOutputError):
        client.structured(ClipTimestamp, "sys", "extract clip")


def test_gemini_retries_on_429_and_succeeds() -> None:
    attempts = 0
    sleeps: list[float] = []

    def fake_post(_url: str, _payload: dict) -> dict:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise urllib.error.HTTPError("http://x", 429, "Too Many Requests", {}, io.BytesIO(b""))
        return _gemini_response('{"start_sec": 1.0, "end_sec": 2.0}')

    client = GeminiModelClient(_settings(), post_fn=fake_post, sleep_fn=sleeps.append)
    result = client.structured(ClipTimestamp, "sys", "extract clip")

    assert result == ClipTimestamp(start_sec=1.0, end_sec=2.0)
    assert attempts == 2
    assert len(sleeps) == 1


def test_gemini_vision_client_inspects_filmstrip(tmp_path: Path) -> None:
    img = tmp_path / "strip.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")

    reply = json.dumps(
        {
            "visual_anchor": "1 steel ladle",
            "estimated_quantity": "~2 tbsp",
            "visual_observation": "Cook pours melted ghee into pan.",
            "confidence": "high",
        }
    )
    client = GeminiVisionClient(
        _settings(),
        post_fn=lambda _u, _p: _gemini_response(reply),
        sleep_fn=lambda _: None,
    )
    res = client.inspect_moment(img, "sys", "user", 12.0, "s3://bucket/strip.jpg")

    assert res.visual_anchor == "1 steel ladle"
    assert res.estimated_quantity == "~2 tbsp"
    assert res.confidence == "high"
    assert res.filmstrip_s3_uri == "s3://bucket/strip.jpg"


def test_gemini_vision_client_falls_back_to_low_confidence(tmp_path: Path) -> None:
    img = tmp_path / "strip.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")

    client = GeminiVisionClient(
        _settings(),
        post_fn=lambda _u, _p: _gemini_response("unparseable text"),
        sleep_fn=lambda _: None,
    )
    res = client.inspect_moment(img, "sys", "user", 12.0, "s3://bucket/strip.jpg")
    assert res.confidence == "low"
    assert res.estimated_quantity is None
