"""End-to-end batch multimodal ETL pipeline for AndaazAI."""

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from andaazai.agents.gemini_client import GeminiModelClient, GeminiVisionClient
from andaazai.agents.model_client import ModelClient, StrandsModelClient
from andaazai.agents.prompts import DISH_NOT_GIVEN
from andaazai.agents.stages import run_recipe_stages
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.s3 import S3Storage
from andaazai.aws.transcribe import BatchTranscriber, load_transcript_file
from andaazai.config import Settings, get_settings
from andaazai.fakes import FakeModelClient, FakeTranscriber, FakeVisionClient, LocalStorage
from andaazai.media.ffmpeg import MediaProcessor
from andaazai.render import render_job
from andaazai.schemas import (
    AmbiguousMoment,
    MomentInspectionResult,
    Recipe,
    Transcript,
)

log = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    job_id: str
    recipe: Recipe
    recipe_s3_uri: str
    local_recipe_path: Path
    local_html_path: Path | None = None


def run_pipeline(
    video_path: Path,
    dish_name: str | None,
    settings: Settings | None = None,
    *,
    s3: S3Storage | None = None,
    transcriber: BatchTranscriber | None = None,
    media: MediaProcessor | None = None,
    vision: BedrockVisionClient | None = None,
    model: ModelClient | None = None,
    dry_run: bool = False,
    job_id: str | None = None,
    on_progress: Callable[..., None] | None = None,
    transcript: Transcript | None = None,
    flagged: list[AmbiguousMoment] | None = None,
    inspections: list[MomentInspectionResult] | None = None,
) -> PipelineResult:
    """Execute the batch pipeline:
    1. Ingest video to S3
    2. Batch Transcribe (hi-IN + en-IN)
    3. Flag ambiguous moments -> 4. Inspect each with Bedrock Vision -> 5. Synthesize the recipe

    The service clients are injectable so tests can pass fakes. With dry_run=True the AWS-backed
    pieces are replaced by offline fakes (see andaazai.fakes) and nothing touches the network.
    """
    cfg = settings or get_settings()
    job_id = job_id or f"andaazai-{uuid.uuid4().hex[:10]}"
    work_dir = cfg.local_work_dir / job_id
    work_dir.mkdir(parents=True, exist_ok=True)

    media = media or MediaProcessor(cfg)
    if dry_run:
        # No AWS at all: local storage + canned transcript/vision/LLM. ffmpeg still runs for real.
        s3 = s3 or LocalStorage(cfg.local_work_dir / "dry_run_storage")
        transcriber = transcriber or FakeTranscriber()
        vision = vision or FakeVisionClient()
        model = model or FakeModelClient(duration_sec=media.get_duration(video_path))
    else:
        s3 = s3 or S3Storage(cfg)
        if transcript is None:
            transcriber = transcriber or BatchTranscriber(cfg, s3=s3)
        if cfg.model_provider == "gemini":
            vision = vision or GeminiVisionClient(cfg)
            model = model or GeminiModelClient(cfg)
        else:
            vision = vision or BedrockVisionClient(cfg)
            model = model or StrandsModelClient(cfg)

    notify = on_progress or (lambda *_args: None)
    notify("transcribing")

    if transcript is None:
        # 1. Ingest
        video_s3_uri = s3.upload_file(
            video_path,
            s3_key=f"jobs/{job_id}/raw/{video_path.name}",
            content_type="video/mp4",
        )

        # 2. Transcribe
        transcript = transcriber.transcribe_video(
            job_id=job_id,
            media_s3_uri=video_s3_uri,
        )
    else:
        log.info("Using a supplied transcript: skipping upload and Transcribe.")

    # Keep the transcript next to the other intermediates: it is the first thing to check when
    # a recipe looks thin or wrong.
    (work_dir / "transcript.json").write_text(
        transcript.model_dump_json(indent=2), encoding="utf-8"
    )

    # 3-5. Flag -> inspect -> synthesize
    recipe = run_recipe_stages(
        dish_name=(dish_name or "").strip() or DISH_NOT_GIVEN,
        job_id=job_id,
        local_video_path=video_path,
        work_dir=work_dir,
        transcript=transcript.segments,
        model=model,
        s3=s3,
        media=media,
        vision=vision,
        on_progress=on_progress,
        max_moments=cfg.max_flagged_moments,
        low_speech_min_words=cfg.low_speech_min_words,
        low_speech_min_wpm=cfg.low_speech_min_wpm,
        merge_gap_sec=cfg.moment_merge_gap_sec,
        flagged=flagged,
        inspections=inspections,
    )

    recipe_json = recipe.model_dump_json(indent=2)
    local_recipe_path = work_dir / "recipe.json"
    local_recipe_path.write_text(recipe_json, encoding="utf-8")
    recipe_s3_uri = s3.upload_json(recipe_json, s3_key=f"jobs/{job_id}/recipe.json")

    # 6. Static viewer next to recipe.json. A rendering problem must never lose the recipe.
    html_path: Path | None = None
    try:
        html_path = render_job(
            work_dir,
            video=video_path,
            lead_sec=cfg.filmstrip_lead_sec,
            lag_sec=cfg.filmstrip_lag_sec,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("recipe.html was not written: %s", exc)

    return PipelineResult(
        job_id=job_id,
        recipe=recipe,
        recipe_s3_uri=recipe_s3_uri,
        local_recipe_path=local_recipe_path,
        local_html_path=html_path,
    )


@dataclass
class ResumeState:
    """Results saved by an earlier run of the same job; any missing piece is simply None."""

    transcript: Transcript | None = None
    flagged: list[AmbiguousMoment] | None = None
    inspections: list[MomentInspectionResult] | None = None


def load_resume_state(job_dir: Path) -> ResumeState:
    """Load transcript.json / flagged.json / inspections.json from a job folder, if valid."""

    def read(name: str) -> object | None:
        path = job_dir / name
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            log.warning("Ignoring unreadable %s", path)
            return None

    state = ResumeState()
    try:
        if (job_dir / "transcript.json").is_file():
            state.transcript = load_transcript_file(job_dir)
        raw_flagged = read("flagged.json")
        if isinstance(raw_flagged, list):
            state.flagged = [AmbiguousMoment.model_validate(m) for m in raw_flagged]
        raw_inspections = read("inspections.json")
        if isinstance(raw_inspections, list):
            state.inspections = [MomentInspectionResult.model_validate(r) for r in raw_inspections]
    except (ValidationError, ValueError, json.JSONDecodeError) as exc:
        log.warning("Some saved results in %s are invalid and will be redone: %s", job_dir, exc)
        return ResumeState(transcript=state.transcript)
    if state.flagged is None:
        state.inspections = None  # inspections only make sense for the moments they came from
    return state
