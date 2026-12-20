"""Offline stand-ins for dry-run mode: run the whole pipeline with zero AWS calls.

Everything here returns clearly labeled canned data ("[dry-run]"), so it can never be mistaken
for a real result. ffmpeg still runs for real, so filmstrips and checkpoint frames are genuine.
"""

import shutil
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from andaazai.schemas import (
    AmbiguousMoment,
    CheckpointDraft,
    ClipTimestamp,
    FlaggedMoments,
    Ingredient,
    MomentInspectionResult,
    RecipeDraft,
    RecipeStepDraft,
    Transcript,
    TranscriptSegment,
)

T = TypeVar("T", bound=BaseModel)
TAG = "[dry-run]"


class LocalStorage:
    """Drop-in for S3Storage that writes under a local directory and returns file:// URIs."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.bucket = "local"

    def _dest(self, key: str) -> Path:
        dest = self.root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        return dest

    def upload_file(self, local_path: Path, s3_key: str, content_type: str | None = None) -> str:
        dest = self._dest(s3_key)
        shutil.copyfile(local_path, dest)
        return dest.resolve().as_uri()

    def upload_json(self, json_str: str, s3_key: str) -> str:
        dest = self._dest(s3_key)
        dest.write_text(json_str, encoding="utf-8")
        return dest.resolve().as_uri()

    def url_for(self, s3_key: str) -> str:
        return (self.root / s3_key).resolve().as_uri()

    def read_text(self, s3_key: str) -> str:
        return (self.root / s3_key).read_text(encoding="utf-8")


class FakeTranscriber:
    def transcribe_video(
        self, job_id: str, media_s3_uri: str, poll_interval_sec: float = 0
    ) -> Transcript:
        lines = [
            "pehle kadhai mein thoda sa ghee daalo",
            "ab gaajar daal do aur bhoonte raho jab tak rang badal jaye",
            "phir ek katori doodh daalo aur paani sukh jaye tab tak pakao",
        ]
        return Transcript(
            segments=[
                TranscriptSegment(start_sec=i * 4.0, end_sec=i * 4.0 + 3.5, text=f"{TAG} {line}")
                for i, line in enumerate(lines)
            ]
        )


class FakeVisionClient:
    def inspect_moment(
        self,
        image_path: Path,
        system_prompt: str,
        user_prompt: str,
        timestamp_sec: float,
        filmstrip_uri: str,
    ) -> MomentInspectionResult:
        return MomentInspectionResult(
            timestamp_sec=timestamp_sec,
            filmstrip_s3_uri=filmstrip_uri,
            visual_anchor=f"{TAG} 1 small metal serving spoon",
            estimated_quantity="~2 tbsp",
            visual_observation=f"{TAG} canned observation, no model was called.",
            confidence="low",
        )


class FakeModelClient:
    """Returns canned flagged moments and a canned recipe, spread across the video length."""

    def __init__(self, duration_sec: float) -> None:
        self.duration = duration_sec

    def structured(self, model_cls: type[T], system_prompt: str, prompt: str) -> T:
        d = self.duration
        if model_cls is FlaggedMoments:
            moments = [
                AmbiguousMoment(
                    timestamp_sec=d * frac,
                    spoken_quote=f"{TAG} thoda sa ghee",
                    reason="vague_quantity",
                    notes="How much is added?",
                )
                for frac in (0.1, 0.3, 0.5, 0.7, 0.9)
            ]
            return FlaggedMoments(moments=moments)  # type: ignore[return-value]
        if model_cls is RecipeDraft:
            draft = RecipeDraft(
                dish_name=f"{TAG} Gajar ka Halwa",
                dadis_twists=[f"{TAG} canned twist"],
                ingredients=[
                    Ingredient(
                        item="Ghee",
                        spoken_cue="thoda sa ghee",
                        visual_anchor=f"{TAG} 1 small metal serving spoon",
                        estimated_quantity="~2 tbsp",
                        confidence="low",
                        clip_timestamp=ClipTimestamp(start_sec=0, end_sec=d * 0.2),
                    )
                ],
                steps=[
                    RecipeStepDraft(
                        step_number=1,
                        instruction=f"{TAG} Saute the carrots until the color deepens.",
                        spoken_quote="jab tak rang badal jaye",
                        checkpoint=CheckpointDraft(
                            before_sec=d * 0.2,
                            ready_sec=d * 0.6,
                            what_to_look_for=f"{TAG} canned visual cue",
                        ),
                        confidence="low",
                        clip_timestamp=ClipTimestamp(start_sec=d * 0.2, end_sec=d * 0.6),
                    )
                ],
            )
            return draft  # type: ignore[return-value]
        raise ValueError(f"FakeModelClient has no canned output for {model_cls.__name__}")
