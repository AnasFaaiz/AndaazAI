"""Tests for Transcribe output parsing and job setup. No AWS calls are made.

NOTE: tests/fixtures/transcribe_sample.json is hand-written from the documented Transcribe
output shape. Replace it with a real output after the first real run to confirm the shape.
"""

import copy
import json
from pathlib import Path

import pytest

from andaazai.aws.transcribe import BatchTranscriber, parse_transcript
from andaazai.config import Settings

FIXTURE = Path(__file__).parent / "fixtures" / "transcribe_sample.json"


@pytest.fixture
def payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_parse_words_and_segments(payload: dict) -> None:
    t = parse_transcript(payload)
    assert [w.text for w in t.words][:3] == ["थोड़ा", "सा", "घी"]
    assert t.words[0].start_sec == 0.5 and t.words[0].confidence == pytest.approx(0.98)
    assert len(t.words) == 8  # punctuation items are not words
    assert [(s.start_sec, s.end_sec) for s in t.segments] == [(0.5, 1.9), (4.0, 5.0)]
    assert t.segments[1].text == "अब गाजर डाल दो."


def test_segments_fall_back_to_items_when_audio_segments_missing(payload: dict) -> None:
    no_segments = copy.deepcopy(payload)
    del no_segments["results"]["audio_segments"]
    t = parse_transcript(no_segments)
    assert [s.text for s in t.segments] == ["थोड़ा सा घी डालो.", "अब गाजर डाल दो."]
    assert t.segments[0].start_sec == 0.5 and t.segments[0].end_sec == 1.9


def test_parse_handles_empty_results() -> None:
    t = parse_transcript({"results": {}})
    assert t.segments == [] and t.words == []


class FakeTranscribeClient:
    def __init__(self, statuses: list[str]) -> None:
        self.statuses = statuses
        self.started: list[dict] = []

    def start_transcription_job(self, **kwargs: object) -> None:
        self.started.append(kwargs)

    def get_transcription_job(self, TranscriptionJobName: str) -> dict:
        status = self.statuses.pop(0)
        return {
            "TranscriptionJob": {"TranscriptionJobStatus": status, "FailureReason": "bad audio"}
        }


class FakeS3:
    def __init__(self, body: str) -> None:
        self.body = body
        self.read_keys: list[str] = []

    def read_text(self, key: str) -> str:
        self.read_keys.append(key)
        return self.body


def make_transcriber(statuses: list[str], body: str = "{}", **settings: object):
    cfg = Settings(_env_file=None, s3_bucket_name="test-bucket", **settings)
    client = FakeTranscribeClient(statuses)
    s3 = FakeS3(body)
    return BatchTranscriber(cfg, client=client, s3=s3), client, s3


def test_job_setup_unique_names_and_output_location(payload: dict) -> None:
    body = json.dumps(payload)
    tr, client, s3 = make_transcriber(["IN_PROGRESS", "COMPLETED"], body)
    result = tr.transcribe_video("job-1", "s3://test-bucket/video.mp4", poll_interval_sec=0)

    started = client.started[0]
    assert started["TranscriptionJobName"].startswith("job-1-")
    assert started["OutputBucketName"] == "test-bucket"
    assert started["OutputKey"] == "jobs/job-1/transcript.json"
    assert started["IdentifyMultipleLanguages"] is True
    assert started["LanguageOptions"] == ["hi-IN", "en-IN"]
    assert s3.read_keys == ["jobs/job-1/transcript.json"]
    assert len(result.segments) == 2

    tr2, client2, _ = make_transcriber(["COMPLETED"], body)
    tr2.transcribe_video("job-1", "s3://test-bucket/video.mp4", poll_interval_sec=0)
    assert client2.started[0]["TranscriptionJobName"] != started["TranscriptionJobName"]


def test_single_language_uses_language_code(payload: dict) -> None:
    tr, client, _ = make_transcriber(
        ["COMPLETED"], json.dumps(payload), transcribe_language_options="hi-IN"
    )
    tr.transcribe_video("job-2", "s3://test-bucket/v.mp4", poll_interval_sec=0)
    assert client.started[0]["LanguageCode"] == "hi-IN"
    assert "IdentifyMultipleLanguages" not in client.started[0]


def test_failed_job_raises_with_reason() -> None:
    tr, _, _ = make_transcriber(["FAILED"])
    with pytest.raises(RuntimeError, match="bad audio"):
        tr.transcribe_video("job-3", "s3://test-bucket/v.mp4", poll_interval_sec=0)
