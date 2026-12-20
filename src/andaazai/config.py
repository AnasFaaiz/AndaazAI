"""Application configuration loaded from environment variables."""

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # AWS
    aws_region: str = Field(default="ap-south-1")
    s3_bucket_name: str = Field(default="andaazai-media")

    # How frame URLs appear in recipe.json: browser-viewable presigned HTTPS links, or s3:// URIs.
    frame_url_mode: Literal["presigned", "s3"] = Field(default="presigned")
    presign_expiry_sec: int = Field(default=3600, ge=60, le=604800)

    # Model Provider ("bedrock" default; "gemini" fallback when Bedrock is unavailable)
    model_provider: Literal["bedrock", "gemini"] = Field(default="bedrock")

    # Amazon Bedrock
    bedrock_text_model_id: str = Field(default="apac.amazon.nova-pro-v1:0")
    bedrock_vision_model_id: str = Field(default="apac.amazon.nova-pro-v1:0")

    # Google Gemini API (used only when MODEL_PROVIDER=gemini)
    gemini_api_key: str | None = Field(default=None)
    gemini_text_model: str = Field(default="gemini-3.5-flash-lite")
    gemini_vision_model: str = Field(default="gemini-3.5-flash-lite")

    # Amazon Transcribe
    transcribe_language_options: str = Field(default="hi-IN,en-IN")

    # Local FFmpeg / Media
    ffmpeg_bin: str = Field(default="ffmpeg")
    ffprobe_bin: str = Field(default="ffprobe")
    local_work_dir: Path = Field(default=Path(".andaazai_work"))

    # Video intake limits (YouTube downloads and web uploads). They cap billed processing.
    max_video_minutes: int = Field(default=15, ge=1)
    max_upload_mb: int = Field(default=1024, ge=1)
    yt_dlp_cookies_file: Path | None = Field(default=None)

    # Flagging: how many ambiguous moments get a vision inspection (each one is a billed model call)
    max_flagged_moments: int = Field(default=10, ge=1, le=30)

    # Same cue flagged twice within this many seconds becomes one moment (different cues never merge)
    moment_merge_gap_sec: float = Field(default=2.0, ge=0.5)

    # Failure handling: give up on a stuck Transcribe job / whole web job, refuse jobs on a full disk.
    transcribe_timeout_sec: int = Field(default=1800, ge=30)
    job_timeout_minutes: int = Field(default=60, ge=1)
    min_free_disk_mb: int = Field(default=500, ge=0)

    # Low-speech detection: sparse narration triggers a warning and sampled frames
    low_speech_min_words: int = Field(default=20, ge=0)
    low_speech_min_wpm: float = Field(default=20.0, ge=0)

    # Targeted Vision Window ([t - 3s, t + 5s], 5 frames)
    filmstrip_lead_sec: float = Field(default=3.0)
    filmstrip_lag_sec: float = Field(default=5.0)
    filmstrip_frame_count: int = Field(default=5)

    # Filmstrip rendering: a single row (spec default) or a grid of N columns.
    filmstrip_frame_height: int = Field(default=240, ge=64)
    filmstrip_layout: Literal["row", "grid"] = Field(default="row")
    filmstrip_grid_columns: int = Field(default=3, ge=1)

    # Web server: extra Host/Origin names accepted beyond localhost (comma-separated, e.g. EC2 IP/domain)
    allowed_hosts: str = Field(default="")

    # Public deployment: optional shared access token (empty = open), per-client job rate limit
    # (0 = off) and whether to trust X-Forwarded-For from the reverse proxy (Caddy).
    access_token: str = Field(default="")
    rate_limit_jobs_per_hour: int = Field(default=6, ge=0)
    trust_proxy: bool = Field(default=False)

    @property
    def allowed_host_set(self) -> set[str]:
        return {h.strip().lower() for h in self.allowed_hosts.split(",") if h.strip()}

    @property
    def transcribe_languages(self) -> list[str]:
        return [
            lang.strip() for lang in self.transcribe_language_options.split(",") if lang.strip()
        ]


def get_settings() -> Settings:
    return Settings()
