"""Google Gemini REST API fallback clients for text (structured) and vision.

Used only when `MODEL_PROVIDER=gemini` in `.env` (e.g. while Bedrock is blocked on the AWS
account). Uses stdlib `urllib.request` so no extra dependencies are required.
"""

import base64
import json
import random
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from andaazai.agents.model_client import ModelOutputError
from andaazai.aws.bedrock import RETRY_SUFFIX, low_confidence_result, parse_vision_reply
from andaazai.config import Settings
from andaazai.errors import ConfigError, ModelApiError
from andaazai.json_reply import coerce_to_model
from andaazai.schemas import MomentInspectionResult

T = TypeVar("T", bound=BaseModel)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
RETRYABLE_STATUS_CODES = {429, 503}
RETRY_BACKOFF_SECS = (5.0, 10.0, 20.0)
MAX_RETRY_AFTER_SEC = 60.0
# urllib wraps most socket problems in URLError; timeouts and resets can also arrive bare.
TRANSIENT_NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError)


def _backoff_delay(attempt: int, retry_after: str | None) -> float:
    """Wait for the server's Retry-After when it sends one (capped), else back off with jitter."""
    if retry_after and retry_after.strip().isdigit():
        return min(float(retry_after.strip()), MAX_RETRY_AFTER_SEC)
    base = RETRY_BACKOFF_SECS[min(attempt, len(RETRY_BACKOFF_SECS) - 1)]
    return base * random.uniform(0.75, 1.25)


def _post_json(url: str, payload: dict, timeout_sec: float = 90.0) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _generate_content(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    parts: list[dict],
    json_mode: bool = False,
    temperature: float = 0.2,
    max_output_tokens: int = 4096,
    post_fn: Callable[[str, dict], dict] = _post_json,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    url = f"{GEMINI_API_BASE}/{model}:generateContent?key={api_key}"
    gen_config: dict = {
        "temperature": temperature,
        "maxOutputTokens": max_output_tokens,
    }
    if json_mode:
        gen_config["responseMimeType"] = "application/json"

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": gen_config,
    }

    last_exc: Exception | None = None
    attempts = len(RETRY_BACKOFF_SECS) + 1
    for attempt in range(attempts):
        try:
            data = post_fn(url, payload)
            candidates = data.get("candidates") or []
            if not candidates:
                raise ModelOutputError(f"Gemini returned no candidates: {data}")
            resp_parts = candidates[0].get("content", {}).get("parts") or []
            text = "".join(p.get("text", "") for p in resp_parts).strip()
            if not text:
                raise ModelOutputError("Gemini returned empty text")
            return text
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in RETRYABLE_STATUS_CODES and attempt < attempts - 1:
                sleep_fn(
                    _backoff_delay(attempt, exc.headers.get("Retry-After") if exc.headers else None)
                )
                continue
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise ModelApiError(exc.code, detail=f"HTTP {exc.code}: {detail}") from exc
        except TRANSIENT_NETWORK_ERRORS as exc:  # reset, DNS blip, timeout
            last_exc = exc
            if attempt < attempts - 1:
                sleep_fn(_backoff_delay(attempt, None))
                continue
            raise

    raise ModelApiError(503, detail=f"failed after retries: {last_exc}") from last_exc


def _require_api_key(settings: Settings) -> str:
    if not settings.gemini_api_key:
        raise ConfigError("GEMINI_API_KEY must be set in .env when MODEL_PROVIDER=gemini")
    return settings.gemini_api_key


class GeminiModelClient:
    """Text-LLM client backed by Google Gemini REST API (implements ModelClient protocol)."""

    def __init__(
        self,
        settings: Settings,
        *,
        post_fn: Callable[[str, dict], dict] = _post_json,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = _require_api_key(settings)
        self.model = settings.gemini_text_model
        self._post_fn = post_fn
        self._sleep_fn = sleep_fn

    def structured(self, model_cls: type[T], system_prompt: str, prompt: str) -> T:
        schema_json = json.dumps(model_cls.model_json_schema(), ensure_ascii=False)
        full_prompt = (
            f"{prompt}\n\n"
            "Return ONLY a valid JSON object matching this JSON Schema (no markdown, no prose):\n"
            f"{schema_json}"
        )
        raw = _generate_content(
            api_key=self.api_key,
            model=self.model,
            system_prompt=system_prompt,
            parts=[{"text": full_prompt}],
            json_mode=True,
            temperature=0.0,  # structured output should be repeatable, not creative
            post_fn=self._post_fn,
            sleep_fn=self._sleep_fn,
        )
        try:
            return coerce_to_model(model_cls, raw)
        except (ValueError, ValidationError) as exc:
            raise ModelOutputError(
                f"Gemini output failed {model_cls.__name__} validation: {exc}"
            ) from exc


class GeminiVisionClient:
    """Multimodal filmstrip client backed by Google Gemini REST API."""

    def __init__(
        self,
        settings: Settings,
        *,
        post_fn: Callable[[str, dict], dict] = _post_json,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = _require_api_key(settings)
        self.model = settings.gemini_vision_model
        self._post_fn = post_fn
        self._sleep_fn = sleep_fn

    def inspect_filmstrip(
        self,
        image_path: Path,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        mime_type = "image/jpeg" if image_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        return _generate_content(
            api_key=self.api_key,
            model=self.model,
            system_prompt=system_prompt,
            parts=[
                {"inline_data": {"mime_type": mime_type, "data": encoded}},
                {"text": user_prompt},
            ],
            json_mode=True,
            max_output_tokens=1024,
            post_fn=self._post_fn,
            sleep_fn=self._sleep_fn,
        )

    def inspect_moment(
        self,
        image_path: Path,
        system_prompt: str,
        user_prompt: str,
        timestamp_sec: float,
        filmstrip_uri: str,
    ) -> MomentInspectionResult:
        raw = self.inspect_filmstrip(image_path, system_prompt, user_prompt)
        try:
            return parse_vision_reply(raw, timestamp_sec, filmstrip_uri)
        except ValueError:
            pass
        raw = self.inspect_filmstrip(image_path, system_prompt, user_prompt + RETRY_SUFFIX)
        try:
            return parse_vision_reply(raw, timestamp_sec, filmstrip_uri)
        except ValueError:
            return low_confidence_result(raw, timestamp_sec, filmstrip_uri)
