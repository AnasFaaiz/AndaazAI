"""Tests for Transcribe output parsing and job setup. No AWS calls are made.

tests/fixtures/transcribe_sample.json is real Amazon Transcribe (hi-IN + en-IN) output from
an 84s Hindi/Hinglish Gajar ka Halwa clip.
"""

import copy
import json
from pathlib import Path

import pytest

from andaazai.aws.transcribe import BatchTranscriber, parse_transcript
from andaazai.config import Settings
from andaazai.errors import TranscribeError

FIXTURE = Path(__file__).parent / "fixtures" / "transcribe_sample.json"


@pytest.fixture
def payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_parse_words_and_segments(payload: dict) -> None:
    t = parse_transcript(payload)
    assert [w.text for w in t.words][:3] == ["आज", "हम", "बनाएंगे"]
    assert t.words[0].start_sec == pytest.approx(0.43)
    assert t.words[0].confidence == pytest.approx(0.997)
    assert len(t.words) == 264  # punctuation items are not words
    assert len(t.segments) == 4
    assert t.segments[0].start_sec == pytest.approx(0.31)
    assert "गाजर का हलवा" in t.segments[0].text


def test_segments_fall_back_to_items_when_audio_segments_missing(payload: dict) -> None:
    no_segments = copy.deepcopy(payload)
    del no_segments["results"]["audio_segments"]
    t = parse_transcript(no_segments)
    assert len(t.segments) >= 4
    assert t.segments[0].start_sec == pytest.approx(0.43)
    assert "गाजर का हलवा" in t.segments[0].text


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
    assert len(result.segments) == 4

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
    with pytest.raises(TranscribeError) as caught:
        tr.transcribe_video("job-3", "s3://test-bucket/v.mp4", poll_interval_sec=0)
    assert "bad audio" in caught.value.detail  # raw reason is kept for the log only
    assert "bad audio" not in caught.value.message


def test_stuck_job_times_out_with_a_retryable_error() -> None:
    tr, _, _ = make_transcriber(["IN_PROGRESS"] * 50, transcribe_timeout_sec=30)
    tr.settings.transcribe_timeout_sec = 0  # already past the deadline on the first poll
    with pytest.raises(TranscribeError) as caught:
        tr.transcribe_video("job-4", "s3://test-bucket/v.mp4", poll_interval_sec=0)
    assert caught.value.code == "transcribe_timeout" and caught.value.retryable
