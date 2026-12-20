"""recipe.html rendering: offline, no AWS, no ffmpeg (except the dry-run smoke test)."""

import json
import re
from pathlib import Path

import pytest

from andaazai.cli import build_parser
from andaazai.config import Settings
from andaazai.pipeline import run_pipeline
from andaazai.render import build_view_model, render_job
from andaazai.schemas import Recipe

EVIL = '<script>alert("x")</script>'


def recipe_dict(dish: str = "Gajar ka Halwa") -> dict:
    clip = {"start_sec": 44.0, "end_sec": 58.3}
    return {
        "dish_name": dish,
        "dadis_twists": ["Adds khoya at the end"],
        "ingredients": [
            {
                "item": "Ghee",
                "spoken_cue": "thoda sa ghee",
                "visual_anchor": "1 small steel spoon",
                "estimated_quantity": "~2 tbsp",
                "confidence": "low",
                "clip_timestamp": clip,
            },
            {
                "item": "Milk",
                "spoken_cue": "ek katori doodh",
                "visual_anchor": "half katori",
                "estimated_quantity": "~100 ml",
                "confidence": "high",
                "clip_timestamp": clip,
            },
        ],
        "steps": [
            {
                "step_number": 1,
                "instruction": "Saute the carrots.",
                "spoken_quote": "rang badal jaye",
                "visual_checkpoint": {
                    "before_frame_url": "https://bkt.s3.amazonaws.com/b.jpg?X-Amz-Signature=1",
                    "ready_frame_url": "https://bkt.s3.amazonaws.com/r.jpg?X-Amz-Signature=1",
                    "what_to_look_for": "Deep orange",
                },
                "confidence": "medium",
                "clip_timestamp": clip,
            },
            {
                "step_number": 2,
                "instruction": "Add milk.",
                "spoken_quote": "doodh daalo",
                "visual_checkpoint": None,
                "confidence": "high",
                "clip_timestamp": clip,
            },
        ],
    }


@pytest.fixture
def job(tmp_path: Path) -> Path:
    d = tmp_path / "job"
    d.mkdir()
    (d / "recipe.json").write_text(json.dumps(recipe_dict()), encoding="utf-8")
    (d / "step1_before.jpg").write_bytes(b"\xff\xd8before")
    (d / "step1_ready.jpg").write_bytes(b"\xff\xd8ready")
    (d / "flagged.json").write_text(
        json.dumps(
            [
                {
                    "timestamp_sec": 10.0,
                    "spoken_quote": "thoda sa ghee",
                    "reason": "vague_quantity",
                    "notes": "How much?",
                }
            ]
        ),
        encoding="utf-8",
    )
    (d / "inspections.json").write_text(
        json.dumps(
            [
                {
                    "timestamp_sec": 10.0,
                    "filmstrip_s3_uri": "s3://private/f.jpg",
                    "visual_anchor": "steel spoon",
                    "estimated_quantity": "~2 tbsp",
                    "visual_observation": "Ghee melts",
                    "confidence": "high",
                }
            ]
        ),
        encoding="utf-8",
    )
    (d / "filmstrip_00_10.0s.jpg").write_bytes(b"\xff\xd8strip")
    return d


def test_view_model_stats(job: Path) -> None:
    vm = build_view_model(job)
    assert (vm.ingredient_count, vm.step_count, vm.checkpoint_count) == (2, 2, 1)
    assert vm.low_confidence_count == 1
    assert vm.has_inspection_data and len(vm.moments) == 1
    assert (vm.moments[0].window_start, vm.moments[0].window_end) == (7.0, 15.0)


def test_core_sections_and_local_images(job: Path) -> None:
    html = render_job(job).read_text(encoding="utf-8")
    assert "Dadi's Twists" in html and "Adds khoya at the end" in html
    assert 'type="checkbox"' in html
    assert 'src="step1_before.jpg"' in html  # local copy beats the expiring URL
    assert "X-Amz-Signature" not in html
    assert "How AndaazAI saw it" in html and 'src="filmstrip_00_10.0s.jpg"' in html
    assert "s3://private" not in html  # private URIs never reach the page
    assert "<video" not in html  # no video given


def test_video_adds_player_and_clip_buttons(job: Path, tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    html = render_job(job, video=video).read_text(encoding="utf-8")
    assert '<video id="player"' in html and 'src="../v.mp4"' in html
    assert 'data-start="44.00" data-end="58.30"' in html
    assert 'data-start="7.00" data-end="15.00"' in html  # drawer plays the vision window


def test_embed_inlines_images(job: Path) -> None:
    html = render_job(job, embed=True).read_text(encoding="utf-8")
    assert "data:image/jpeg;base64," in html
    assert 'src="step1_before.jpg"' not in html


def test_missing_local_frames_fall_back_to_url_then_placeholder(job: Path) -> None:
    (job / "step1_before.jpg").unlink()
    (job / "step1_ready.jpg").unlink()
    (job / "filmstrip_00_10.0s.jpg").unlink()
    html = render_job(job).read_text(encoding="utf-8")
    assert "https://bkt.s3.amazonaws.com/b.jpg" in html
    assert "Filmstrip image not found" in html


def test_works_with_only_recipe_json(tmp_path: Path) -> None:
    (tmp_path / "recipe.json").write_text(json.dumps(recipe_dict()), encoding="utf-8")
    html = render_job(tmp_path).read_text(encoding="utf-8")
    assert "How AndaazAI saw it" not in html and "Gajar ka Halwa" in html


def test_llm_text_is_escaped(job: Path) -> None:
    data = recipe_dict(dish=EVIL)
    data["dadis_twists"] = [EVIL]
    data["ingredients"][0]["item"] = EVIL
    data["steps"][0]["instruction"] = EVIL
    data["steps"][0]["visual_checkpoint"]["what_to_look_for"] = EVIL
    (job / "recipe.json").write_text(json.dumps(data), encoding="utf-8")
    html = render_job(job).read_text(encoding="utf-8")
    assert EVIL not in html
    assert "&lt;script&gt;" in html
    assert len(re.findall(r"<script", html)) == 1  # only our own script


def test_missing_recipe_json_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="recipe.json"):
        render_job(tmp_path)


def test_cli_parses_render_args() -> None:
    args = build_parser().parse_args(["render", "job", "--video", "v.mp4", "--embed"])
    assert args.command == "render" and args.embed is True and args.video == Path("v.mp4")


def test_dry_run_writes_html_with_banner(sample_video: Path, tmp_path: Path) -> None:
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")
    result = run_pipeline(sample_video, "Gajar ka Halwa", cfg, dry_run=True)
    assert result.local_html_path is not None and result.local_html_path.exists()
    html = result.local_html_path.read_text(encoding="utf-8")
    assert "DRY RUN" in html and "<video" in html and "How AndaazAI saw it" in html
    Recipe.model_validate_json(result.local_recipe_path.read_text(encoding="utf-8"))


def test_warnings_show_as_a_banner(job: Path) -> None:
    data = recipe_dict()
    data["warnings"] = ["Low speech detected: <b>check</b> the quantities"]
    (job / "recipe.json").write_text(json.dumps(data), encoding="utf-8")
    html = render_job(job).read_text(encoding="utf-8")
    assert 'class="banner warn"' in html and "Low speech detected" in html
    assert "<b>check</b>" not in html  # escaped like everything else


def test_beginner_layout_has_cooking_mode_and_plain_words(job: Path) -> None:
    html = render_job(job).read_text(encoding="utf-8")
    assert 'id="startCook"' in html and 'id="cookbar"' in html  # cooking mode
    assert "Check this yourself" in html  # low confidence in plain words
    assert ">low<" not in html
    assert "data-theme-toggle" in html and "prefers-color-scheme" in html
    assert "What the cook said" in html and "Measured with:" in html
    assert "<table" not in html  # ingredient list, not a wide table
    assert "@media print" in html


def test_long_quantity_moves_to_the_detail_line(job: Path) -> None:
    data = recipe_dict()
    long_qty = "about 2-3 tbsp each, camera angle unclear for exact amount"
    data["ingredients"][0]["estimated_quantity"] = long_qty
    (job / "recipe.json").write_text(json.dumps(data), encoding="utf-8")
    html = render_job(job).read_text(encoding="utf-8")
    assert f"Amount: {long_qty}" in html and f'class="qty">{long_qty}' not in html


def test_no_steps_means_no_cooking_mode(job: Path) -> None:
    data = recipe_dict()
    data["steps"] = []
    (job / "recipe.json").write_text(json.dumps(data), encoding="utf-8")
    html = render_job(job).read_text(encoding="utf-8")
    assert 'id="startCook"' not in html and 'id="cookbar"' not in html
