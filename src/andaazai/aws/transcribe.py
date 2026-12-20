"""Batch Amazon Transcribe wrapper for Hindi/Hinglish (hi-IN + en-IN) ASR."""

import json
import time
import uuid
from pathlib import Path

import boto3

from andaazai.aws.s3 import S3Storage
from andaazai.config import Settings
from andaazai.errors import TranscribeError
from andaazai.schemas import Transcript, TranscriptSegment, TranscriptWord

# Fallback segmentation (used only when Transcribe returns no audio_segments).
SENTENCE_END = {".", "?", "!", "।"}
MAX_PAUSE_SEC = 1.0
MAX_WORDS_PER_SEGMENT = 25


def parse_transcript(payload: dict) -> Transcript:
    """Convert Transcribe JSON output into word-level and sentence-level transcripts."""
    results = payload.get("results", {})
    items = results.get("items", [])

    words: list[TranscriptWord] = []
    for item in items:
        if item.get("type") != "pronunciation":
            continue
        alt = (item.get("alternatives") or [{}])[0]
        confidence = alt.get("confidence")
        words.append(
            TranscriptWord(
                start_sec=float(item["start_time"]),
                end_sec=float(item["end_time"]),
                text=alt.get("content", ""),
                confidence=float(confidence) if confidence is not None else None,
            )
        )

    segments = [
        TranscriptSegment(
            start_sec=float(seg["start_time"]),
            end_sec=float(seg["end_time"]),
            text=seg["transcript"].strip(),
        )
        for seg in results.get("audio_segments", [])
        if seg.get("transcript", "").strip()
    ]
    if not segments:
        segments = _segments_from_items(items)
    return Transcript(segments=segments, words=words)


def _segments_from_items(items: list[dict]) -> list[TranscriptSegment]:
    """Group word items into segments at sentence punctuation, long pauses or a length cap."""
    segments: list[TranscriptSegment] = []
    tokens: list[str] = []
    seg_start: float | None = None
    last_end = 0.0

    def flush() -> None:
        nonlocal tokens, seg_start
        if tokens and seg_start is not None:
            segments.append(
                TranscriptSegment(start_sec=seg_start, end_sec=last_end, text=" ".join(tokens))
            )
        tokens, seg_start = [], None

    for item in items:
        content = (item.get("alternatives") or [{}])[0].get("content", "")
        if item.get("type") == "punctuation":
            if tokens:
                tokens[-1] += content
            if content in SENTENCE_END:
                flush()
            continue
        start, end = float(item["start_time"]), float(item["end_time"])
        if seg_start is not None and (
            start - last_end > MAX_PAUSE_SEC or len(tokens) >= MAX_WORDS_PER_SEGMENT
        ):
            flush()
        if seg_start is None:
            seg_start = start
        tokens.append(content)
        last_end = end
    flush()
    return segments


class BatchTranscriber:
    def __init__(self, settings: Settings, client=None, s3: S3Storage | None = None) -> None:
        self.settings = settings
        self.client = client or boto3.client("transcribe", region_name=settings.aws_region)
        self._s3 = s3

    @property
    def s3(self) -> S3Storage:
        if self._s3 is None:
            self._s3 = S3Storage(self.settings)
        return self._s3

    def transcribe_video(
        self, job_id: str, media_s3_uri: str, poll_interval_sec: float = 5
    ) -> Transcript:
        """Run a batch Transcribe job and return the parsed, timestamped transcript.

        The job name gets a random suffix (Transcribe rejects reused names), and output is
        written to our own bucket at jobs/{job_id}/transcript.json.
        """
        job_name = f"{job_id}-{uuid.uuid4().hex[:6]}"
        output_key = f"jobs/{job_id}/transcript.json"
        languages = self.settings.transcribe_languages

        job_kwargs: dict = {
            "TranscriptionJobName": job_name,
            "Media": {"MediaFileUri": media_s3_uri},
            "OutputBucketName": self.settings.s3_bucket_name,
            "OutputKey": output_key,
        }
        if len(languages) > 1:
            job_kwargs["IdentifyMultipleLanguages"] = True
            job_kwargs["LanguageOptions"] = languages
        else:
            job_kwargs["LanguageCode"] = languages[0]

        self.client.start_transcription_job(**job_kwargs)

        deadline = time.monotonic() + self.settings.transcribe_timeout_sec
        while True:
            job = self.client.get_transcription_job(TranscriptionJobName=job_name)[
                "TranscriptionJob"
            ]
            status = job["TranscriptionJobStatus"]
            if status == "COMPLETED":
                return parse_transcript(json.loads(self.s3.read_text(output_key)))
            if status == "FAILED":
                reason = job.get("FailureReason", "Unknown error")
                raise TranscribeError(f"Transcribe job '{job_name}' failed: {reason}")
            if time.monotonic() > deadline:
                raise TranscribeError(
                    f"Transcribe job '{job_name}' still {status} after "
                    f"{self.settings.transcribe_timeout_sec}s",
                    timed_out=True,
                )
            time.sleep(poll_interval_sec)


def load_transcript_file(path: Path) -> Transcript:
    """Read a transcript from our own transcript.json, a raw Transcribe output, or a job folder."""
    if path.is_dir():
        path = path / "transcript.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if "results" in payload:
        return parse_transcript(payload)
    return Transcript.model_validate(payload)
