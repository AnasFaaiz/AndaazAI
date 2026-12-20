"""Tolerant LLM replies, retry-with-error, moment merging, run stats and resume. Offline."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel
from test_pipeline_stages import (
    NORMAL_TRANSCRIPT,
    VIDEO,
    FakeMedia,
    FakeModel,
    FakeS3,
    FakeVision,
    make_draft,
    moment,
)

from andaazai.agents.gemini_client import GeminiModelClient
from andaazai.agents.model_client import ModelOutputError
from andaazai.agents.stages import (
    RunStats,
    _structured_with_retry,
    flag_moments,
    merge_moments,
    run_recipe_stages,
    same_cue,
)
from andaazai.aws.bedrock import parse_vision_reply
from andaazai.aws.transcribe import load_transcript_file
from andaazai.cli import build_parser
from andaazai.config import Settings
from andaazai.json_reply import coerce_to_model, extract_json_object, extract_json_value
from andaazai.pipeline import ResumeState, load_resume_state, run_pipeline
from andaazai.schemas import (
    AmbiguousMoment,
    FlaggedMoments,
    MomentInspectionResult,
    RecipeDraft,
)

# --- tolerant parsing ---


def test_extracts_json_from_prose_fences_and_stray_brackets() -> None:
    assert extract_json_value('Sure! ```json\n{"a": 1}\n``` done') == {"a": 1}
    assert extract_json_value('[note] here you go: {"a": 1}') == {"a": 1}
    assert extract_json_value('[{"a": 1}, {"a": 2}]') == [{"a": 1}, {"a": 2}]
    with pytest.raises(ValueError):
        extract_json_value("no json here")


def test_extract_json_object_unwraps_a_list_of_objects() -> None:
    assert extract_json_object('[{"k": "v"}]') == {"k": "v"}
    with pytest.raises(ValueError):
        extract_json_object("[1, 2]")


def test_bare_list_is_wrapped_into_the_single_list_field() -> None:
    reply = json.dumps(
        [{"timestamp_sec": 5, "spoken_quote": "q", "reason": "vague_quantity", "notes": ""}]
    )
    moments = coerce_to_model(FlaggedMoments, reply)
    assert moments.moments[0].timestamp_sec == 5


def test_bare_list_is_refused_when_the_schema_has_several_list_fields() -> None:
    with pytest.raises(ValueError, match="list fields"):
        coerce_to_model(RecipeDraft, "[1, 2]")


def test_object_replies_still_validate() -> None:
    class Box(BaseModel):
        n: int

    assert coerce_to_model(Box, '{"n": 3}').n == 3


def test_gemini_client_accepts_a_bare_list_reply_and_uses_temperature_zero() -> None:
    seen: list[dict] = []
    reply = json.dumps(
        [{"timestamp_sec": 9, "spoken_quote": "q", "reason": "vague_quantity", "notes": ""}]
    )

    def post(url: str, payload: dict) -> dict:
        seen.append(payload)
        return {"candidates": [{"content": {"parts": [{"text": reply}]}}]}

    client = GeminiModelClient(
        Settings(_env_file=None, model_provider="gemini", gemini_api_key="k"),
        post_fn=post,
        sleep_fn=lambda _: None,
    )
    out = client.structured(FlaggedMoments, "sys", "flag")
    assert out.moments[0].timestamp_sec == 9
    assert seen[0]["generationConfig"]["temperature"] == 0.0


def test_vision_reply_given_as_a_one_item_list_is_parsed() -> None:
    reply = (
        '[{"visual_anchor": "spoon", "estimated_quantity": "~2 tbsp", '
        '"visual_observation": "ghee", "confidence": "high"}]'
    )
    assert parse_vision_reply(reply, 1.0, "uri").visual_anchor == "spoon"


# --- retry with the error, stats ---


def test_retry_prompt_carries_the_previous_error_and_stats_count_it() -> None:
    model = FakeModel(
        {
            FlaggedMoments: [
                ModelOutputError("reply was not a JSON object"),
                FlaggedMoments(moments=[moment(5)]),
            ]
        }
    )
    stats = RunStats()
    _structured_with_retry(model, FlaggedMoments, "sys", "PROMPT", stats)
    assert model.calls[0][1] == "PROMPT"
    assert "rejected: reply was not a JSON object" in model.calls[1][1]
    assert (stats.structured_calls, stats.structured_retries, stats.structured_failures) == (
        1,
        1,
        0,
    )


def test_two_bad_replies_fail_and_are_counted() -> None:
    model = FakeModel({FlaggedMoments: [ModelOutputError("bad"), ModelOutputError("bad again")]})
    stats = RunStats()
    with pytest.raises(ModelOutputError):
        _structured_with_retry(model, FlaggedMoments, "sys", "P", stats)
    assert stats.structured_failures == 1 and stats.structured_retries == 1


# --- merging moments (never two different cues) ---


def m(t: float, quote: str, notes: str = "") -> AmbiguousMoment:
    return AmbiguousMoment(
        timestamp_sec=t, spoken_quote=quote, reason="vague_quantity", notes=notes
    )


def test_same_cue_flagged_twice_merges_and_joins_different_questions() -> None:
    out = merge_moments(
        [m(10.0, "ek katori doodh daalo", "How much?"), m(11.5, "katori doodh", "Which bowl?")],
        merge_gap_sec=2.0,
    )
    assert len(out) == 1 and out[0].timestamp_sec == 10.0
    assert "How much?" in out[0].notes and "Which bowl?" in out[0].notes


def test_different_ingredients_a_second_apart_are_not_merged() -> None:
    water_then_milk = [m(10.0, "ek chammach paani"), m(11.0, "ek katori doodh")]
    assert len(merge_moments(water_then_milk, merge_gap_sec=2.0)) == 2
    assert not same_cue("ek chammach paani", "ek katori doodh")


def test_same_cue_outside_the_gap_and_the_same_instant_rules() -> None:
    assert len(merge_moments([m(10, "thoda ghee"), m(13, "thoda ghee")], 2.0)) == 2
    assert len(merge_moments([m(10, "alpha"), m(10.3, "beta")], 2.0)) == 1  # same instant


def test_flag_moments_uses_the_merge_gap() -> None:
    reply = FlaggedMoments(moments=[m(10.0, "thoda ghee daalo"), m(11.0, "thoda ghee")])
    model = FakeModel({FlaggedMoments: [reply]})
    assert len(flag_moments(NORMAL_TRANSCRIPT, "Halwa", model, 60.0, merge_gap_sec=2.0)) == 1


def test_devanagari_quotes_compare_by_words() -> None:
    assert same_cue("एक चम्मच घी डालिए", "चम्मच घी")
    assert not same_cue("एक चम्मच पानी", "एक लीटर दूध")


# --- resume: reuse saved stages ---


def inspection(t: float) -> MomentInspectionResult:
    return MomentInspectionResult(
        timestamp_sec=t,
        filmstrip_s3_uri="s3://x",
        visual_anchor="spoon",
        estimated_quantity="~2 tbsp",
        visual_observation="ghee",
        confidence="high",
    )


def test_supplied_flagged_and_inspections_skip_those_stages(tmp_path: Path) -> None:
    model = FakeModel({RecipeDraft: [make_draft()]})  # a flagging call would KeyError
    moments = [moment(5), moment(20)]
    recipe = run_recipe_stages(
        dish_name="Halwa",
        job_id="j1",
        local_video_path=VIDEO,
        work_dir=tmp_path,
        transcript=NORMAL_TRANSCRIPT,
        model=model,
        s3=FakeS3(),
        media=FakeMedia(),
        vision=FakeVision(),  # would be called for each moment if inspections were not reused
        flagged=moments,
        inspections=[inspection(5), inspection(20)],
    )
    assert recipe.dish_name
    assert [cls for cls, _ in model.calls] == [RecipeDraft]
    stats = json.loads((tmp_path / "run_stats.json").read_text())
    assert stats["structured_calls"] == 1 and stats["inspections_failed"] == 0


def test_mismatched_saved_inspections_are_redone(tmp_path: Path) -> None:
    vision = FakeVision()
    model = FakeModel({RecipeDraft: [make_draft()]})
    run_recipe_stages(
        dish_name="Halwa",
        job_id="j1",
        local_video_path=VIDEO,
        work_dir=tmp_path,
        transcript=NORMAL_TRANSCRIPT,
        model=model,
        s3=FakeS3(),
        media=FakeMedia(),
        vision=vision,
        flagged=[moment(5), moment(20)],
        inspections=[inspection(5)],  # one short: cannot be trusted
    )
    assert len(vision.prompts) == 2


def test_run_stats_are_written_even_when_a_stage_fails(tmp_path: Path) -> None:
    model = FakeModel({FlaggedMoments: [ModelOutputError("x"), ModelOutputError("y")]})
    with pytest.raises(ModelOutputError):
        run_recipe_stages(
            dish_name="Halwa",
            job_id="j1",
            local_video_path=VIDEO,
            work_dir=tmp_path,
            transcript=NORMAL_TRANSCRIPT,
            model=model,
            s3=FakeS3(),
            media=FakeMedia(),
            vision=FakeVision(),
        )
    assert json.loads((tmp_path / "run_stats.json").read_text())["structured_failures"] == 1


def test_load_resume_state_reads_valid_files_and_drops_bad_ones(tmp_path: Path) -> None:
    (tmp_path / "flagged.json").write_text(json.dumps([moment(5).model_dump()]))
    (tmp_path / "inspections.json").write_text(json.dumps([inspection(5).model_dump()]))
    state = load_resume_state(tmp_path)
    assert state.flagged and state.inspections and state.transcript is None
    (tmp_path / "inspections.json").write_text('[{"nonsense": 1}]')
    bad = load_resume_state(tmp_path)
    assert bad.flagged is None and bad.inspections is None  # invalid: redo rather than trust
    (tmp_path / "flagged.json").unlink()
    assert load_resume_state(tmp_path).inspections is None
    assert load_resume_state(tmp_path / "nowhere") == ResumeState()


def test_transcript_file_loader_accepts_a_job_folder(tmp_path: Path) -> None:
    (tmp_path / "transcript.json").write_text(
        json.dumps({"segments": [{"start_sec": 0, "end_sec": 1, "text": "hi"}], "words": []})
    )
    assert load_transcript_file(tmp_path).segments[0].text == "hi"


def test_a_supplied_transcript_skips_upload_and_transcribe(
    sample_video: Path, tmp_path: Path
) -> None:
    class Boom:
        def transcribe_video(self, *a, **k):
            raise AssertionError("Transcribe must not be called")

    transcript = load_transcript_file_from_segments(tmp_path)
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")
    result = run_pipeline(
        sample_video,
        "Halwa",
        cfg,
        dry_run=True,
        transcriber=Boom(),
        transcript=transcript,
    )
    assert result.local_recipe_path.exists()
    assert (result.local_recipe_path.parent / "transcript.json").exists()
    uploaded = tmp_path / "work" / "dry_run_storage" / "jobs" / result.job_id
    assert not (uploaded / "raw").exists()  # the video was never uploaded


def load_transcript_file_from_segments(tmp_path: Path):
    path = tmp_path / "t.json"
    segments = [{"start_sec": i * 3, "end_sec": i * 3 + 2, "text": "daalo " * 8} for i in range(3)]
    path.write_text(json.dumps({"segments": segments, "words": []}))
    return load_transcript_file(path)


def test_cli_accepts_resume_and_from_transcript() -> None:
    args = build_parser().parse_args(
        ["process", "v.mp4", "--resume", "work/job1", "--from-transcript", "t.json"]
    )
    assert args.resume == Path("work/job1") and args.from_transcript == Path("t.json")
    assert args.dish is None
