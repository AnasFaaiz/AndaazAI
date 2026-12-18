"""Tests for the flag -> inspect -> synthesize stages, using fakes (no AWS, no ffmpeg)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from andaazai.agents.model_client import ModelOutputError
from andaazai.agents.stages import (
    attach_checkpoints,
    flag_moments,
    inspect_moments,
    run_recipe_stages,
)
from andaazai.media.ffmpeg import MediaProcessingError
from andaazai.schemas import (
    AmbiguousMoment,
    CheckpointDraft,
    ClipTimestamp,
    FlaggedMoments,
    Ingredient,
    MomentInspectionResult,
    Recipe,
    RecipeDraft,
    RecipeStepDraft,
    TranscriptSegment,
)

VIDEO = Path("video.mp4")
TRANSCRIPT = [TranscriptSegment(start_sec=0, end_sec=4, text="thoda sa ghee daalo")]


def moment(t: float, quote: str = "thoda sa ghee") -> AmbiguousMoment:
    return AmbiguousMoment(
        timestamp_sec=t, spoken_quote=quote, reason="vague_quantity", notes="How much?"
    )


class FakeModel:
    """Returns scripted responses per schema class; Exceptions in the script are raised."""

    def __init__(self, script: dict[type, list]) -> None:
        self.script = script
        self.calls: list[tuple[type, str]] = []

    def structured(self, model_cls, system_prompt, prompt):
        self.calls.append((model_cls, prompt))
        item = self.script[model_cls].pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeS3:
    def __init__(self) -> None:
        self.keys: list[str] = []

    def upload_file(self, local_path, s3_key, content_type=None):
        self.keys.append(s3_key)
        return f"s3://fake-bucket/{s3_key}"


class FakeMedia:
    def __init__(self, duration: float = 60.0, fail_extract: bool = False) -> None:
        self.duration = duration
        self.fail_extract = fail_extract

    def get_duration(self, video_path):
        return self.duration

    def clamp_timestamp(self, video_path, ts):
        return min(max(0.0, ts), self.duration - 0.1)

    def build_filmstrip(self, video_path, center_timestamp_sec, output_path, work_dir):
        output_path.write_bytes(b"strip")
        return output_path

    def extract_frame(self, video_path, ts, output_path):
        if self.fail_extract:
            raise MediaProcessingError("boom")
        output_path.write_bytes(b"frame")
        return output_path


class FakeVision:
    def __init__(self, fail_at: set[float] | None = None, fail_all: bool = False) -> None:
        self.fail_at = fail_at or set()
        self.fail_all = fail_all
        self.prompts: list[str] = []

    def inspect_moment(self, image_path, system_prompt, user_prompt, timestamp_sec, filmstrip_uri):
        self.prompts.append(user_prompt)
        if self.fail_all or timestamp_sec in self.fail_at:
            raise RuntimeError("bedrock unavailable")
        return MomentInspectionResult(
            timestamp_sec=timestamp_sec,
            filmstrip_s3_uri=filmstrip_uri,
            visual_anchor="1 small spoon",
            estimated_quantity="~2 tbsp",
            visual_observation="Ghee poured.",
            confidence="high",
        )


def make_draft(with_checkpoint: bool = True) -> RecipeDraft:
    return RecipeDraft(
        dish_name="Gajar ka Halwa",
        dadis_twists=["Adds khoya at the end"],
        ingredients=[
            Ingredient(
                item="Ghee",
                spoken_cue="thoda sa ghee",
                visual_anchor="1 small spoon",
                estimated_quantity="~2 tbsp",
                confidence="high",
                clip_timestamp=ClipTimestamp(start_sec=1, end_sec=5),
            )
        ],
        steps=[
            RecipeStepDraft(
                step_number=1,
                instruction="Heat the ghee, then saute the carrots.",
                spoken_quote="jab tak rang badal jaye",
                checkpoint=CheckpointDraft(
                    before_sec=5, ready_sec=12, what_to_look_for="Deep orange, no liquid."
                )
                if with_checkpoint
                else None,
                confidence="high",
                clip_timestamp=ClipTimestamp(start_sec=5, end_sec=12),
            )
        ],
    )


# --- stage 1 ---


def test_flag_moments_clamps_sorts_and_dedupes() -> None:
    model = FakeModel(
        {FlaggedMoments: [FlaggedMoments(moments=[moment(90), moment(10), moment(10.2)])]}
    )
    result = flag_moments(TRANSCRIPT, "Halwa", model, duration_sec=60)
    assert [m.timestamp_sec for m in result] == [10, pytest.approx(59.9)]


def test_flag_moments_retries_once_on_validation_error() -> None:
    try:
        FlaggedMoments(moments=[])
    except ValidationError as exc:
        invalid = exc
    model = FakeModel({FlaggedMoments: [invalid, FlaggedMoments(moments=[moment(5)])]})
    assert len(flag_moments(TRANSCRIPT, "Halwa", model, 60)) == 1
    assert len(model.calls) == 2


def test_flag_moments_gives_up_after_two_failures() -> None:
    err = ModelOutputError("bad")
    model = FakeModel({FlaggedMoments: [err, err]})
    with pytest.raises(ModelOutputError, match="after 2 attempts"):
        flag_moments(TRANSCRIPT, "Halwa", model, 60)


def test_flagged_moments_schema_rejects_more_than_ten() -> None:
    with pytest.raises(ValidationError):
        FlaggedMoments(moments=[moment(float(i)) for i in range(11)])


# --- stage 2 ---


def run_inspect(moments, vision, tmp_path):
    return inspect_moments(
        moments,
        job_id="j1",
        video_path=VIDEO,
        work_dir=tmp_path,
        media=FakeMedia(),
        s3=FakeS3(),
        vision=vision,
    )


def test_inspect_moments_isolates_one_failure(tmp_path: Path) -> None:
    results = run_inspect([moment(5), moment(20), moment(35)], FakeVision(fail_at={20}), tmp_path)
    assert [r.confidence for r in results] == ["high", "low", "high"]
    assert "bedrock unavailable" in results[1].visual_observation
    assert results[1].estimated_quantity is None


def test_inspect_moments_raises_when_everything_fails(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="All 2 moment inspections failed"):
        run_inspect([moment(5), moment(20)], FakeVision(fail_all=True), tmp_path)


def test_inspect_prompt_carries_quote_and_question(tmp_path: Path) -> None:
    vision = FakeVision()
    run_inspect([moment(5, "ek katori doodh")], vision, tmp_path)
    assert "ek katori doodh" in vision.prompts[0] and "How much?" in vision.prompts[0]


# --- stage 3 ---


def attach(draft, media, tmp_path):
    return attach_checkpoints(
        draft, job_id="j1", video_path=VIDEO, work_dir=tmp_path, media=media, s3=FakeS3()
    )


def test_checkpoint_uris_are_attached_by_code(tmp_path: Path) -> None:
    recipe = attach(make_draft(), FakeMedia(), tmp_path)
    cp = recipe.steps[0].visual_checkpoint
    assert cp is not None
    assert cp.before_frame_url == "s3://fake-bucket/jobs/j1/checkpoints/step1_before.jpg"
    assert cp.ready_frame_url == "s3://fake-bucket/jobs/j1/checkpoints/step1_ready.jpg"
    assert cp.what_to_look_for == "Deep orange, no liquid."


def test_step_without_checkpoint_stays_without(tmp_path: Path) -> None:
    assert (
        attach(make_draft(with_checkpoint=False), FakeMedia(), tmp_path).steps[0].visual_checkpoint
        is None
    )


def test_checkpoint_extraction_failure_skips_checkpoint_not_the_recipe(tmp_path: Path) -> None:
    recipe = attach(make_draft(), FakeMedia(fail_extract=True), tmp_path)
    assert recipe.steps[0].visual_checkpoint is None
    assert recipe.steps[0].instruction.startswith("Heat the ghee")


# --- end to end ---


def test_run_recipe_stages_end_to_end(tmp_path: Path) -> None:
    model = FakeModel(
        {
            FlaggedMoments: [FlaggedMoments(moments=[moment(5), moment(20)])],
            RecipeDraft: [make_draft()],
        }
    )
    recipe = run_recipe_stages(
        dish_name="Gajar ka Halwa",
        job_id="j1",
        local_video_path=VIDEO,
        work_dir=tmp_path,
        transcript=TRANSCRIPT,
        model=model,
        s3=FakeS3(),
        media=FakeMedia(),
        vision=FakeVision(),
    )
    assert Recipe.model_validate(recipe.model_dump()).dish_name == "Gajar ka Halwa"
    assert recipe.steps[0].visual_checkpoint.before_frame_url.startswith("s3://fake-bucket/")
    assert len(json.loads((tmp_path / "flagged.json").read_text())) == 2
    assert len(json.loads((tmp_path / "inspections.json").read_text())) == 2
    # the synthesis prompt includes the visual evidence from stage 2
    synthesis_prompt = next(p for cls, p in model.calls if cls is RecipeDraft)
    assert "1 small spoon" in synthesis_prompt
