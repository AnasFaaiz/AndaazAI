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

    # Amazon Bedrock
    bedrock_text_model_id: str = Field(default="apac.amazon.nova-pro-v1:0")
    bedrock_vision_model_id: str = Field(default="apac.amazon.nova-pro-v1:0")

    # Amazon Transcribe
    transcribe_language_options: str = Field(default="hi-IN,en-IN")

    # Local FFmpeg / Media
    ffmpeg_bin: str = Field(default="ffmpeg")
    ffprobe_bin: str = Field(default="ffprobe")
    local_work_dir: Path = Field(default=Path(".andaazai_work"))

    # Targeted Vision Window ([t - 3s, t + 5s], 5 frames)
    filmstrip_lead_sec: float = Field(default=3.0)
    filmstrip_lag_sec: float = Field(default=5.0)
    filmstrip_frame_count: int = Field(default=5)

    # Filmstrip rendering: a single row (spec default) or a grid of N columns.
    filmstrip_frame_height: int = Field(default=240, ge=64)
    filmstrip_layout: Literal["row", "grid"] = Field(default="row")
    filmstrip_grid_columns: int = Field(default=3, ge=1)

    @property
    def transcribe_languages(self) -> list[str]:
        return [
            lang.strip() for lang in self.transcribe_language_options.split(",") if lang.strip()
        ]


def get_settings() -> Settings:
    return Settings()
