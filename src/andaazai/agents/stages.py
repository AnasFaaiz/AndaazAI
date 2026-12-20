"""Three-stage recipe synthesis: flag ambiguous moments -> inspect them -> synthesize.

Only stages 1 and 3 call the text LLM. Stage 2 is a plain loop, so the model cannot skip a
vision inspection, and frame URLs are attached by code, never written by the model.
"""

import json
import logging
import threading
from collections.abc import Callable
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
SAMPLE_MIN_GAP_SEC = 3.0
SHORT_VIDEO_SEC = 30.0  # below this, a small word count is normal, so only words/min is judged
SAMPLED_QUOTE = "[no narration here: frame sampled]"
LOW_SPEECH_WARNING = (
    "Low speech detected: there was very little narration to go on, so this recipe may be "
    "incomplete. Check the frames and quantities yourself."
)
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
    max_moments: int = 10,
) -> list[AmbiguousMoment]:
    """Ask the LLM which moments need visual evidence; return them clamped, sorted, de-duplicated.

    At most `max_moments` are kept (each one is a billed vision call).
    """
    low = min(RECOMMENDED_MIN_MOMENTS, max_moments)
    prompt = (
        f"Dish name: {dish_name}\n"
        f"Video length: {duration_sec:.0f}s\n\n"
        f"Timestamped transcript:\n{format_transcript(transcript)}\n\n"
        f"Flag the {low}-{max_moments} moments that need visual evidence."
    )
    flagged = _structured_with_retry(model, FlaggedMoments, FLAGGING_SYSTEM_PROMPT, prompt)

    max_ts = max(0.0, duration_sec - END_MARGIN_SEC)
    clamped = [
        m.model_copy(update={"timestamp_sec": min(max(0.0, m.timestamp_sec), max_ts)})
        for m in flagged.moments[:max_moments]
    ]
    moments: list[AmbiguousMoment] = []
    for m in sorted(clamped, key=lambda x: x.timestamp_sec):
        if moments and m.timestamp_sec - moments[-1].timestamp_sec < MIN_MOMENT_GAP_SEC:
            continue  # same instant: one filmstrip is enough
        moments.append(m)
    if len(moments) < low:
        log.warning(
            "Only %d ambiguous moments flagged (aim for %d-%d).", len(moments), low, max_moments
        )
    return moments


# --- Sparse narration -----------------------------------------------------------------------


def count_words(transcript: list[TranscriptSegment]) -> int:
    return sum(len(seg.text.split()) for seg in transcript)


def is_low_speech(
    transcript: list[TranscriptSegment], duration_sec: float, min_words: int, min_wpm: float
) -> bool:
    """True when the narration is too sparse to build a recipe from audio alone."""
    words = count_words(transcript)
    words_per_min = words / max(duration_sec / 60.0, 1 / 60.0)
    too_few_words = duration_sec >= SHORT_VIDEO_SEC and words < min_words
    return too_few_words or words_per_min < min_wpm


def top_up_with_samples(
    moments: list[AmbiguousMoment], duration_sec: float, target: int
) -> list[AmbiguousMoment]:
    """Add evenly spaced frames (marked as sampled, not spoken) until there are `target` moments."""
    if len(moments) >= target:
        return moments
    out = list(moments)
    for i in range(target):
        t = duration_sec * (i + 0.5) / target
        if len(out) >= target:
            break
        if any(abs(t - m.timestamp_sec) < SAMPLE_MIN_GAP_SEC for m in out):
            continue
        out.append(
            AmbiguousMoment(
                timestamp_sec=min(t, max(0.0, duration_sec - END_MARGIN_SEC)),
                spoken_quote=SAMPLED_QUOTE,
                reason="visual_state_cue",
                notes="Little was said here. What is being cooked or added, and with what utensil?",
            )
        )
    return sorted(out, key=lambda m: m.timestamp_sec)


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
    on_item_done: Callable[[int, int], None] | None = None,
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

    finished = 0
    count_lock = threading.Lock()

    def tracked(
        item: tuple[int, AmbiguousMoment],
    ) -> tuple[MomentInspectionResult, Exception | None]:
        nonlocal finished
        outcome = one(item)
        with count_lock:
            finished += 1
            done = finished
        if on_item_done is not None:
            on_item_done(done, len(moments))
        return outcome

    with ThreadPoolExecutor(max_workers=INSPECT_WORKERS) as pool:
        outcomes = list(pool.map(tracked, enumerate(moments)))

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
    sparse_speech: bool = False,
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
    if sparse_speech:
        prompt += (
            "\n\nNOTE: the narration was very sparse. Rely on the visual evidence, keep "
            "confidence low wherever you are unsure, and never invent quantities or steps."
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
    warnings: list[str] | None = None,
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
        warnings=warnings or [],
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
    on_progress: Callable[..., None] | None = None,
    max_moments: int = 10,
    low_speech_min_words: int = 20,
    low_speech_min_wpm: float = 20.0,
) -> Recipe:
    """Run flag -> inspect -> synthesize, saving intermediate results to work_dir for debugging.

    `on_progress(stage, fraction=None)` (optional) is told "inspecting" before stage 1 (then the
    fraction of moments finished) and "building" before stage 3.
    """
    notify = on_progress or (lambda *_args: None)
    notify("inspecting")
    duration = media.get_duration(local_video_path)

    low_speech = is_low_speech(transcript, duration, low_speech_min_words, low_speech_min_wpm)
    if count_words(transcript) == 0:
        moments = []  # nothing to read the LLM: go straight to sampled frames
    else:
        moments = flag_moments(transcript, dish_name, model, duration, max_moments)
    if low_speech:
        log.warning("Low speech detected: topping up with sampled frames.")
        moments = top_up_with_samples(moments, duration, min(RECOMMENDED_MIN_MOMENTS, max_moments))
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
        on_item_done=lambda done, total: notify("inspecting", done / total),
    )
    (work_dir / "inspections.json").write_text(
        json.dumps([r.model_dump() for r in inspections], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    notify("building")
    draft = synthesize_recipe(
        dish_name, transcript, moments, inspections, model, sparse_speech=low_speech
    )
    return attach_checkpoints(
        draft,
        job_id=job_id,
        video_path=local_video_path,
        work_dir=work_dir,
        media=media,
        s3=s3,
        warnings=[LOW_SPEECH_WARNING] if low_speech else [],
    )
