"""Three-stage recipe synthesis: flag ambiguous moments -> inspect them -> synthesize.

Only stages 1 and 3 call the text LLM. Stage 2 is a plain loop, so the model cannot skip a
vision inspection, and frame URLs are attached by code, never written by the model.
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from andaazai.agents.model_client import ModelClient, ModelOutputError, T
from andaazai.agents.prompts import FLAGGING_SYSTEM_PROMPT, SYNTHESIS_SYSTEM_PROMPT
from andaazai.agents.tools import extract_checkpoint, inspect_moment
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.s3 import S3Storage
from andaazai.media.ffmpeg import END_MARGIN_SEC, MediaProcessingError, MediaProcessor
from andaazai.schemas import (
    AmbiguousMoment,
    FlaggedMoments,
    MomentInspectionResult,
    Recipe,
    RecipeDraft,
    RecipeStep,
    TranscriptSegment,
    VisualCheckpoint,
)

log = logging.getLogger(__name__)

RECOMMENDED_MIN_MOMENTS = 5
MIN_MOMENT_GAP_SEC = 0.5
STRUCTURED_ATTEMPTS = 2
INSPECT_WORKERS = 3


def format_transcript(segments: list[TranscriptSegment]) -> str:
    """Format timestamped transcript segments for the LLM."""
    return "\n".join(f"[{seg.start_sec:.1f}s - {seg.end_sec:.1f}s] {seg.text}" for seg in segments)


def _structured_with_retry(model: ModelClient, model_cls: type[T], system: str, prompt: str) -> T:
    """Call the model for structured output, retrying once if validation fails."""
    last: ValueError | None = None
    for attempt in range(1, STRUCTURED_ATTEMPTS + 1):
        try:
            return model.structured(model_cls, system, prompt)
        except ValueError as exc:  # pydantic ValidationError and ModelOutputError
            log.warning("%s attempt %d failed: %s", model_cls.__name__, attempt, exc)
            last = exc
    raise ModelOutputError(
        f"{model_cls.__name__} failed after {STRUCTURED_ATTEMPTS} attempts: {last}"
    ) from last


# --- Stage 1: flag ---------------------------------------------------------------------------


def flag_moments(
    transcript: list[TranscriptSegment],
    dish_name: str,
    model: ModelClient,
    duration_sec: float,
) -> list[AmbiguousMoment]:
    """Ask the LLM which moments need visual evidence; return them clamped, sorted, de-duplicated."""
    prompt = (
        f"Dish name: {dish_name}\n"
        f"Video length: {duration_sec:.0f}s\n\n"
        f"Timestamped transcript:\n{format_transcript(transcript)}\n\n"
        "Flag the 5-10 moments that need visual evidence."
    )
    flagged = _structured_with_retry(model, FlaggedMoments, FLAGGING_SYSTEM_PROMPT, prompt)

    max_ts = max(0.0, duration_sec - END_MARGIN_SEC)
    clamped = [
        m.model_copy(update={"timestamp_sec": min(max(0.0, m.timestamp_sec), max_ts)})
        for m in flagged.moments
    ]
    moments: list[AmbiguousMoment] = []
    for m in sorted(clamped, key=lambda x: x.timestamp_sec):
        if moments and m.timestamp_sec - moments[-1].timestamp_sec < MIN_MOMENT_GAP_SEC:
            continue  # same instant: one filmstrip is enough
        moments.append(m)
    if len(moments) < RECOMMENDED_MIN_MOMENTS:
        log.warning("Only %d ambiguous moments flagged (aim for 5-10).", len(moments))
    return moments


# --- Stage 2: inspect (deterministic) -------------------------------------------------------


def _failed_inspection(moment: AmbiguousMoment, exc: Exception) -> MomentInspectionResult:
    return MomentInspectionResult(
        timestamp_sec=moment.timestamp_sec,
        filmstrip_s3_uri="",
        visual_anchor="unclear",
        estimated_quantity=None,
        visual_observation=f"Inspection failed: {exc}",
        confidence="low",
    )


def inspect_moments(
    moments: list[AmbiguousMoment],
    *,
    job_id: str,
    video_path: Path,
    work_dir: Path,
    media: MediaProcessor,
    s3: S3Storage,
    vision: BedrockVisionClient,
) -> list[MomentInspectionResult]:
    """Inspect every flagged moment, in order. One failure does not abort the others.

    If *every* inspection fails the cause is systemic (credentials, quota, network), so we raise
    instead of producing a recipe made only of low-confidence guesses.
    """

    def one(item: tuple[int, AmbiguousMoment]) -> tuple[MomentInspectionResult, Exception | None]:
        idx, moment = item
        try:
            result = inspect_moment(
                moment,
                idx,
                job_id=job_id,
                video_path=video_path,
                work_dir=work_dir,
                media=media,
                s3=s3,
                vision=vision,
            )
        except Exception as exc:  # noqa: BLE001 - isolate per-moment failures
            log.warning("Inspection at %.1fs failed: %s", moment.timestamp_sec, exc)
            return _failed_inspection(moment, exc), exc
        return result, None

    with ThreadPoolExecutor(max_workers=INSPECT_WORKERS) as pool:
        outcomes = list(pool.map(one, enumerate(moments)))

    errors = [exc for _, exc in outcomes if exc is not None]
    if moments and len(errors) == len(moments):
        raise RuntimeError(
            f"All {len(moments)} moment inspections failed; first error: {errors[0]}"
        ) from errors[0]
    return [result for result, _ in outcomes]


# --- Stage 3: synthesize --------------------------------------------------------------------


def synthesize_recipe(
    dish_name: str,
    transcript: list[TranscriptSegment],
    moments: list[AmbiguousMoment],
    inspections: list[MomentInspectionResult],
    model: ModelClient,
) -> RecipeDraft:
    """Ask the LLM for the recipe (without frame URLs) from the transcript and visual evidence."""
    evidence = [
        {
            "timestamp_sec": m.timestamp_sec,
            "spoken_quote": m.spoken_quote,
            "question": m.notes,
            "visual": r.model_dump(exclude={"timestamp_sec", "filmstrip_s3_uri"}),
        }
        for m, r in zip(moments, inspections, strict=True)
    ]
    prompt = (
        f"Dish name: {dish_name}\n\n"
        f"Timestamped transcript:\n{format_transcript(transcript)}\n\n"
        f"Visual evidence:\n{json.dumps(evidence, ensure_ascii=False, indent=2)}"
    )
    return _structured_with_retry(model, RecipeDraft, SYNTHESIS_SYSTEM_PROMPT, prompt)


def attach_checkpoints(
    draft: RecipeDraft,
    *,
    job_id: str,
    video_path: Path,
    work_dir: Path,
    media: MediaProcessor,
    s3: S3Storage,
) -> Recipe:
    """Turn the draft into the final Recipe, attaching real Before/Ready frame URIs in code."""
    steps: list[RecipeStep] = []
    for step in draft.steps:
        checkpoint = None
        if step.checkpoint is not None:
            try:
                before_uri, ready_uri = extract_checkpoint(
                    step.step_number,
                    step.checkpoint.before_sec,
                    step.checkpoint.ready_sec,
                    job_id=job_id,
                    video_path=video_path,
                    work_dir=work_dir,
                    media=media,
                    s3=s3,
                )
                checkpoint = VisualCheckpoint(
                    before_frame_url=before_uri,
                    ready_frame_url=ready_uri,
                    what_to_look_for=step.checkpoint.what_to_look_for,
                )
            except MediaProcessingError as exc:
                log.warning("Step %d checkpoint skipped: %s", step.step_number, exc)
        steps.append(
            RecipeStep(
                step_number=step.step_number,
                instruction=step.instruction,
                spoken_quote=step.spoken_quote,
                visual_checkpoint=checkpoint,
                confidence=step.confidence,
                clip_timestamp=step.clip_timestamp,
            )
        )
    return Recipe(
        dish_name=draft.dish_name,
        dadis_twists=draft.dadis_twists,
        ingredients=draft.ingredients,
        steps=steps,
    )


# --- Orchestration -------------------------------------------------------------------------


def run_recipe_stages(
    *,
    dish_name: str,
    job_id: str,
    local_video_path: Path,
    work_dir: Path,
    transcript: list[TranscriptSegment],
    model: ModelClient,
    s3: S3Storage,
    media: MediaProcessor,
    vision: BedrockVisionClient,
) -> Recipe:
    """Run flag -> inspect -> synthesize, saving intermediate results to work_dir for debugging."""
    duration = media.get_duration(local_video_path)

    moments = flag_moments(transcript, dish_name, model, duration)
    (work_dir / "flagged.json").write_text(
        json.dumps([m.model_dump() for m in moments], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    inspections = inspect_moments(
        moments,
        job_id=job_id,
        video_path=local_video_path,
        work_dir=work_dir,
        media=media,
        s3=s3,
        vision=vision,
    )
    (work_dir / "inspections.json").write_text(
        json.dumps([r.model_dump() for r in inspections], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    draft = synthesize_recipe(dish_name, transcript, moments, inspections, model)
    return attach_checkpoints(
        draft,
        job_id=job_id,
        video_path=local_video_path,
        work_dir=work_dir,
        media=media,
        s3=s3,
    )
