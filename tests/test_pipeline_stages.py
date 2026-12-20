"""Tests for the flag -> inspect -> synthesize stages, using fakes (no AWS, no ffmpeg)."""

import itertools
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from andaazai.agents.model_client import ModelOutputError
from andaazai.agents.stages import (
    LOW_SPEECH_WARNING,
    SAMPLED_QUOTE,
    attach_checkpoints,
    flag_moments,
    inspect_moments,
    is_low_speech,
    run_recipe_stages,
    top_up_with_samples,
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
# ~30 words over a 60s video: enough narration, so no low-speech handling kicks in
NORMAL_TRANSCRIPT = [
    TranscriptSegment(start_sec=0, end_sec=30, text=" ".join(["daalo"] * 15)),
    TranscriptSegment(start_sec=30, end_sec=60, text=" ".join(["pakao"] * 15)),
]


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

    def url_for(self, s3_key):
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


def test_flagged_moments_schema_has_a_hard_ceiling_of_thirty() -> None:
    FlaggedMoments(moments=[moment(float(i)) for i in range(30)])
    with pytest.raises(ValidationError):
        FlaggedMoments(moments=[moment(float(i)) for i in range(31)])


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
        transcript=NORMAL_TRANSCRIPT,
        model=model,
        s3=FakeS3(),
        media=FakeMedia(),
        vision=FakeVision(),
    )
    assert Recipe.model_validate(recipe.model_dump()).dish_name == "Gajar ka Halwa"
    assert recipe.warnings == []
    assert recipe.steps[0].visual_checkpoint.before_frame_url.startswith("s3://fake-bucket/")
    assert len(json.loads((tmp_path / "flagged.json").read_text())) == 2
    assert len(json.loads((tmp_path / "inspections.json").read_text())) == 2
    # the synthesis prompt includes the visual evidence from stage 2
    synthesis_prompt = next(p for cls, p in model.calls if cls is RecipeDraft)
    assert "1 small spoon" in synthesis_prompt


# --- configurable cap, low speech ---


def test_flag_moments_keeps_at_most_max_moments_and_tells_the_model() -> None:
    model = FakeModel(
        {FlaggedMoments: [FlaggedMoments(moments=[moment(float(i * 5)) for i in range(8)])]}
    )
    moments = flag_moments(TRANSCRIPT, "Halwa", model, 60.0, max_moments=3)
    assert [m.timestamp_sec for m in moments] == [0.0, 5.0, 10.0]
    assert "Flag the 3-3 moments" in model.calls[0][1]


def test_is_low_speech_rules() -> None:
    few = [TranscriptSegment(start_sec=0, end_sec=4, text="hello there")]
    assert is_low_speech(few, 74.0, min_words=20, min_wpm=20.0)
    clip = [TranscriptSegment(start_sec=0, end_sec=8, text="ek katori doodh daalo aur chalao ab")]
    assert not is_low_speech(clip, 8.0, min_words=20, min_wpm=20.0)  # short clips: judged by pace
    assert is_low_speech([], 60.0, min_words=20, min_wpm=20.0)
    assert not is_low_speech(NORMAL_TRANSCRIPT, 60.0, min_words=20, min_wpm=20.0)


def test_top_up_adds_evenly_spaced_sampled_frames_and_keeps_real_moments() -> None:
    topped = top_up_with_samples([moment(10.0)], 100.0, target=5)
    assert len(topped) == 5 and topped == sorted(topped, key=lambda m: m.timestamp_sec)
    assert any(m.spoken_quote == "thoda sa ghee" for m in topped)
    assert sum(m.spoken_quote == SAMPLED_QUOTE for m in topped) == 4
    gaps = [b.timestamp_sec - a.timestamp_sec for a, b in itertools.pairwise(topped)]
    assert min(gaps) >= 3.0
    assert top_up_with_samples([moment(1.0)] * 5, 100.0, target=5) == [moment(1.0)] * 5


def run_stages(transcript, model, tmp_path, **kw):
    return run_recipe_stages(
        dish_name="Halwa",
        job_id="j1",
        local_video_path=VIDEO,
        work_dir=tmp_path,
        transcript=transcript,
        model=model,
        s3=FakeS3(),
        media=FakeMedia(),
        vision=FakeVision(),
        **kw,
    )


def test_sparse_narration_warns_samples_frames_and_tells_synthesis(tmp_path: Path) -> None:
    model = FakeModel(
        {FlaggedMoments: [FlaggedMoments(moments=[moment(5)])], RecipeDraft: [make_draft()]}
    )
    recipe = run_stages(TRANSCRIPT, model, tmp_path)
    assert recipe.warnings == [LOW_SPEECH_WARNING]
    assert len(json.loads((tmp_path / "flagged.json").read_text())) == 5
    synthesis_prompt = next(p for cls, p in model.calls if cls is RecipeDraft)
    assert "narration was very sparse" in synthesis_prompt


def test_silent_video_skips_the_flagging_call_and_still_makes_a_recipe(tmp_path: Path) -> None:
    model = FakeModel(
        {RecipeDraft: [make_draft()]}
    )  # no FlaggedMoments scripted: must not be called
    recipe = run_stages([], model, tmp_path)
    assert recipe.warnings == [LOW_SPEECH_WARNING]
    assert all(cls is not FlaggedMoments for cls, _ in model.calls)
    assert len(json.loads((tmp_path / "flagged.json").read_text())) == 5
