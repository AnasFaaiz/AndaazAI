"""Batch Amazon Transcribe wrapper for Hindi/Hinglish (hi-IN + en-IN) ASR."""

import json
import time
import urllib.request

import boto3

from andaazai.config import Settings
from andaazai.schemas import TranscriptSegment


class BatchTranscriber:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = boto3.client("transcribe", region_name=settings.aws_region)

    def transcribe_video(
        self, job_name: str, media_s3_uri: str, poll_interval_sec: int = 5
    ) -> list[TranscriptSegment]:
        """Start a batch Amazon Transcribe job and return timestamped transcript segments."""
        languages = self.settings.transcribe_languages

        job_kwargs: dict = {
            "TranscriptionJobName": job_name,
            "Media": {"MediaFileUri": media_s3_uri},
        }
        if len(languages) > 1:
            job_kwargs["IdentifyMultipleLanguages"] = True
            job_kwargs["LanguageOptions"] = languages
        else:
            job_kwargs["LanguageCode"] = languages[0]

        self.client.start_transcription_job(**job_kwargs)

        while True:
            resp = self.client.get_transcription_job(TranscriptionJobName=job_name)
            job = resp["TranscriptionJob"]
            status = job["TranscriptionJobStatus"]
            if status == "COMPLETED":
                transcript_uri = job["Transcript"]["TranscriptFileUri"]
                return self._fetch_and_parse(transcript_uri)
            if status == "FAILED":
                reason = job.get("FailureReason", "Unknown error")
                raise RuntimeError(f"Transcribe job '{job_name}' failed: {reason}")
            time.sleep(poll_interval_sec)

    @staticmethod
    def _fetch_and_parse(transcript_uri: str) -> list[TranscriptSegment]:
        """Fetch Transcribe JSON output and convert audio segments into TranscriptSegment objects."""
        with urllib.request.urlopen(transcript_uri) as response:
            payload = json.loads(response.read().decode("utf-8"))

        results = payload.get("results", {})
        audio_segments = results.get("audio_segments", [])

        segments: list[TranscriptSegment] = []
        for seg in audio_segments:
            segments.append(
                TranscriptSegment(
                    start_sec=float(seg["start_time"]),
                    end_sec=float(seg["end_time"]),
                    text=seg["transcript"].strip(),
                )
            )
        return segments
