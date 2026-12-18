"""Amazon Bedrock Converse API wrapper for multimodal filmstrip inspection."""

import json
from pathlib import Path

import boto3

from andaazai.config import Settings
from andaazai.schemas import MomentInspectionResult

RETRY_SUFFIX = (
    "\n\nYour previous reply could not be parsed. Reply again with ONLY a single JSON object "
    "with the keys visual_anchor, estimated_quantity, visual_observation, confidence. "
    "No markdown, no extra text."
)
MAX_FALLBACK_OBSERVATION_CHARS = 500


def _extract_json_object(text: str) -> dict:
    """Return the first JSON object in a model reply, tolerating code fences and prose."""
    start = text.find("{")
    if start == -1:
        raise ValueError("no JSON object found in model reply")
    # text[start] is "{", so a successful decode is always a dict.
    obj, _ = json.JSONDecoder().raw_decode(text[start:])
    return obj


def parse_vision_reply(
    text: str, timestamp_sec: float, filmstrip_uri: str
) -> MomentInspectionResult:
    """Parse the vision model's reply into a MomentInspectionResult.

    Raises ValueError (pydantic's ValidationError is a subclass) if the reply is unusable.
    """
    obj = _extract_json_object(text)
    confidence = obj.get("confidence")
    return MomentInspectionResult(
        timestamp_sec=timestamp_sec,
        filmstrip_s3_uri=filmstrip_uri,
        visual_anchor=obj.get("visual_anchor"),
        estimated_quantity=obj.get("estimated_quantity"),
        visual_observation=obj.get("visual_observation"),
        confidence=confidence.strip().lower() if isinstance(confidence, str) else confidence,
    )


def low_confidence_result(
    raw_text: str, timestamp_sec: float, filmstrip_uri: str
) -> MomentInspectionResult:
    """Honest fallback when the reply cannot be parsed: never guess a quantity."""
    observation = raw_text.strip()[:MAX_FALLBACK_OBSERVATION_CHARS] or "No usable model reply."
    return MomentInspectionResult(
        timestamp_sec=timestamp_sec,
        filmstrip_s3_uri=filmstrip_uri,
        visual_anchor="unclear",
        estimated_quantity=None,
        visual_observation=f"Could not parse the vision model's reply. Raw reply: {observation}",
        confidence="low",
    )


class BedrockVisionClient:
    def __init__(self, settings: Settings, client=None) -> None:
        self.model_id = settings.bedrock_vision_model_id
        self.client = client or boto3.client("bedrock-runtime", region_name=settings.aws_region)

    def inspect_filmstrip(
        self,
        image_path: Path,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """Send a labeled filmstrip image + prompt to Bedrock Vision and return the raw reply."""
        image_bytes = image_path.read_bytes()
        image_format = "jpeg" if image_path.suffix.lower() in {".jpg", ".jpeg"} else "png"

        response = self.client.converse(
            modelId=self.model_id,
            system=[{"text": system_prompt}],
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "image": {
                                "format": image_format,
                                "source": {"bytes": image_bytes},
                            }
                        },
                        {"text": user_prompt},
                    ],
                }
            ],
            inferenceConfig={"temperature": 0.2, "maxTokens": 1024},
        )
        return response["output"]["message"]["content"][0]["text"]

    def inspect_moment(
        self,
        image_path: Path,
        system_prompt: str,
        user_prompt: str,
        timestamp_sec: float,
        filmstrip_uri: str,
    ) -> MomentInspectionResult:
        """Inspect a filmstrip and return a parsed result.

        Retries once if the reply is not valid JSON, then falls back to a low-confidence result
        instead of raising, so one bad reply never aborts the whole pipeline.
        """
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
