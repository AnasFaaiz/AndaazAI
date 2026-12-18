"""Tests for parsing Bedrock vision replies, the retry, and the low-confidence fallback."""

import json
from pathlib import Path

import pytest

from andaazai.aws.bedrock import BedrockVisionClient, parse_vision_reply
from andaazai.config import Settings

URI = "s3://bucket/jobs/j/filmstrips/f.jpg"
GOOD = {
    "visual_anchor": "1 small metal serving spoon",
    "estimated_quantity": "~2 tbsp",
    "visual_observation": "Ghee is poured into the pan.",
    "confidence": "high",
}


def test_parses_clean_json() -> None:
    r = parse_vision_reply(json.dumps(GOOD), 12.0, URI)
    assert r.visual_anchor == "1 small metal serving spoon"
    assert r.estimated_quantity == "~2 tbsp"
    assert r.confidence == "high" and r.timestamp_sec == 12.0 and r.filmstrip_s3_uri == URI


def test_parses_fenced_json_and_surrounding_prose() -> None:
    fenced = f"```json\n{json.dumps(GOOD)}\n```"
    assert parse_vision_reply(fenced, 1.0, URI).confidence == "high"
    prose = f"Here is my analysis:\n{json.dumps(GOOD)}\nHope that helps!"
    assert parse_vision_reply(prose, 1.0, URI).visual_anchor.startswith("1 small")


def test_null_quantity_and_confidence_casing() -> None:
    reply = json.dumps({**GOOD, "estimated_quantity": None, "confidence": " Low "})
    r = parse_vision_reply(reply, 1.0, URI)
    assert r.estimated_quantity is None and r.confidence == "low"


@pytest.mark.parametrize(
    "bad",
    [
        "no json here at all",
        "[1, 2, 3]",
        '{"visual_anchor": "x"}',  # missing required fields
        json.dumps({**GOOD, "confidence": "certain"}),  # invalid level
    ],
)
def test_unusable_replies_raise_value_error(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_vision_reply(bad, 1.0, URI)


class FakeBedrock:
    def __init__(self, replies: list[str]) -> None:
        self.replies = replies
        self.calls: list[dict] = []

    def converse(self, **kwargs: object) -> dict:
        self.calls.append(kwargs)
        return {"output": {"message": {"content": [{"text": self.replies.pop(0)}]}}}


def make_client(replies: list[str]) -> tuple[BedrockVisionClient, FakeBedrock]:
    fake = FakeBedrock(replies)
    return BedrockVisionClient(Settings(_env_file=None), client=fake), fake


@pytest.fixture
def image(tmp_path: Path) -> Path:
    path = tmp_path / "strip.jpg"
    path.write_bytes(b"\xff\xd8fake-jpeg")
    return path


def test_inspect_moment_succeeds_first_try(image: Path) -> None:
    client, fake = make_client([json.dumps(GOOD)])
    r = client.inspect_moment(image, "sys", "user", 5.0, URI)
    assert r.confidence == "high" and len(fake.calls) == 1


def test_inspect_moment_retries_once_then_succeeds(image: Path) -> None:
    client, fake = make_client(["sorry, I cannot tell", json.dumps(GOOD)])
    r = client.inspect_moment(image, "sys", "user", 5.0, URI)
    assert r.estimated_quantity == "~2 tbsp" and len(fake.calls) == 2
    retry_text = fake.calls[1]["messages"][0]["content"][1]["text"]
    assert "ONLY a single JSON object" in retry_text


def test_inspect_moment_falls_back_to_low_confidence(image: Path) -> None:
    client, fake = make_client(["not json", "still not json"])
    r = client.inspect_moment(image, "sys", "user", 5.0, URI)
    assert r.confidence == "low" and r.estimated_quantity is None
    assert "still not json" in r.visual_observation
    assert len(fake.calls) == 2  # exactly one retry, then give up
