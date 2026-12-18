"""Dry-run mode must run the full pipeline offline and produce a valid recipe."""

import json
from pathlib import Path

import boto3
import pytest

from andaazai.cli import build_parser
from andaazai.config import Settings
from andaazai.pipeline import run_pipeline
from andaazai.schemas import Recipe


def test_dry_run_pipeline_is_offline_and_valid(
    sample_video: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_aws(*args: object, **kwargs: object) -> None:
        raise AssertionError("dry-run must not create any AWS client")

    monkeypatch.setattr(boto3, "client", no_aws)
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")

    result = run_pipeline(sample_video, "Gajar ka Halwa", cfg, dry_run=True)

    recipe = Recipe.model_validate(json.loads(result.local_recipe_path.read_text("utf-8")))
    assert recipe.dish_name.startswith("[dry-run]")
    checkpoint = recipe.steps[0].visual_checkpoint
    assert checkpoint is not None and checkpoint.before_frame_url.startswith("file://")
    assert Path(checkpoint.before_frame_url.removeprefix("file://")).exists()
    assert result.recipe_s3_uri.startswith("file://")
    assert (result.local_recipe_path.parent / "flagged.json").exists()


def test_cli_accepts_dry_run_flag() -> None:
    args = build_parser().parse_args(["process", "v.mp4", "--dish", "Halwa", "--dry-run"])
    assert args.dry_run is True
