"""Golden-recipe evaluation and filmstrip layout comparison. Offline: fakes only."""

import json
from pathlib import Path

from andaazai.config import Settings
from andaazai.evaluate import evaluate, format_report, load_golden
from andaazai.fakes import FakeModelClient, FakeVisionClient
from andaazai.layout_compare import load_transcript, run_comparison
from andaazai.schemas import Recipe

GOLDEN = Path(__file__).parent.parent / "samples" / "gajar_halwa.golden.json"
CLIP = {"start_sec": 1, "end_sec": 2}


def ing(item: str, qty: str, cue: str = "", anchor: str = "a bowl") -> dict:
    return {
        "item": item,
        "spoken_cue": cue or item,
        "visual_anchor": anchor,
        "estimated_quantity": qty,
        "confidence": "high",
        "clip_timestamp": CLIP,
    }


def recipe(ingredients: list[dict], steps: int = 8) -> Recipe:
    return Recipe.model_validate(
        {
            "dish_name": "Gajar ka Halwa",
            "ingredients": ingredients,
            "steps": [
                {
                    "step_number": i + 1,
                    "instruction": "x",
                    "spoken_quote": "y",
                    "confidence": "high",
                    "clip_timestamp": CLIP,
                }
                for i in range(steps)
            ],
        }
    )


GOOD = [
    ing("Carrots", "1 kg"),
    ing("Full Cream Milk", "1 litre"),
    ing("Ghee", "~3 tbsp"),
    ing("Khoya and Sugar", "~1 cup each"),
    ing("Cardamom Powder", "1/2 tsp"),
    ing("Cashews and Almonds", "a handful"),
]


def test_golden_draft_is_valid_and_flagged_as_a_draft() -> None:
    golden = load_golden(GOLDEN)
    assert golden["status"].startswith("DRAFT")
    assert {"Carrots", "Full cream milk"} <= {i["item"] for i in golden["ingredients"]}


def test_a_good_recipe_passes_every_check() -> None:
    report = evaluate(recipe(GOOD), load_golden(GOLDEN))
    assert report.passed == report.total, format_report(report)


def test_missing_ingredient_and_wrong_quantity_are_reported() -> None:
    bad = [i for i in GOOD if i["item"] != "Ghee"]
    bad[0] = ing("Carrots", "~500 g")
    report = evaluate(recipe(bad), load_golden(GOLDEN))
    failed = {c.name for c in report.checks if not c.ok}
    assert "Ghee: present" in failed and "Carrots: quantity 1 kg" in failed
    assert report.score < 1.0


def test_water_milk_mixup_is_caught() -> None:
    mixed = [*GOOD, ing("Water", "~500ml milk", cue="एक चम्मच पानी", anchor="milk packet poured")]
    report = evaluate(recipe(mixed), load_golden(GOLDEN))
    assert any(c.name.startswith("avoid:") and not c.ok for c in report.checks)


def test_step_count_range_is_checked() -> None:
    report = evaluate(recipe(GOOD, steps=2), load_golden(GOLDEN))
    assert any(c.name.startswith("steps:") and not c.ok for c in report.checks)


def test_load_transcript_reads_both_formats(tmp_path: Path) -> None:
    ours = tmp_path / "t.json"
    ours.write_text(
        json.dumps({"segments": [{"start_sec": 0, "end_sec": 1, "text": "hello"}], "words": []})
    )
    assert load_transcript(ours).segments[0].text == "hello"
    raw = tmp_path / "raw.json"
    raw.write_text(
        json.dumps(
            {
                "results": {
                    "transcripts": [{"transcript": "hi"}],
                    "items": [
                        {
                            "type": "pronunciation",
                            "start_time": "0.0",
                            "end_time": "0.5",
                            "alternatives": [{"content": "hi", "confidence": "0.9"}],
                        }
                    ],
                }
            }
        )
    )
    assert load_transcript(raw).segments


def test_comparison_runs_both_layouts_on_the_same_moments(
    sample_video: Path, tmp_path: Path
) -> None:
    ours = tmp_path / "t.json"
    ours.write_text(
        json.dumps(
            {"segments": [{"start_sec": 0, "end_sec": 3, "text": "thoda ghee"}], "words": []}
        )
    )
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")
    report = run_comparison(
        sample_video,
        load_transcript(ours),
        "Halwa",
        cfg,
        tmp_path / "cmp",
        model=FakeModelClient(duration_sec=6.0),
        vision=FakeVisionClient(),
    )
    text = report.read_text(encoding="utf-8")
    assert "**row**" in text and "**grid**" in text and "## Summary" in text
    moments = json.loads((tmp_path / "cmp" / "moments.json").read_text())
    row = json.loads((tmp_path / "cmp" / "inspections_row.json").read_text())
    grid = json.loads((tmp_path / "cmp" / "inspections_grid.json").read_text())
    assert len(moments) == len(row) == len(grid) >= 1
    assert list((tmp_path / "cmp" / "row").glob("filmstrip_*.jpg"))
    assert list((tmp_path / "cmp" / "grid").glob("filmstrip_*.jpg"))
