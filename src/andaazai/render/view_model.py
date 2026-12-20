"""Plain view model for recipe.html, built from a job folder. No HTML here."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

from pydantic import ValidationError

from andaazai.schemas import AmbiguousMoment, MomentInspectionResult, Recipe

DRY_RUN_TAG = "[dry-run]"


@dataclass
class ImageSource:
    """Where an image can come from: a local file (preferred) and/or a URL from recipe.json."""

    local: Path | None = None
    url: str | None = None


@dataclass
class MomentView:
    index: int
    moment: AmbiguousMoment
    inspection: MomentInspectionResult | None
    filmstrip: ImageSource
    window_start: float
    window_end: float


@dataclass
class ViewModel:
    recipe: Recipe
    job_dir: Path
    video: Path | None
    ingredient_count: int
    step_count: int
    checkpoint_count: int
    low_confidence_count: int
    is_dry_run: bool
    step_images: dict[int, tuple[ImageSource, ImageSource]] = field(default_factory=dict)
    moments: list[MomentView] = field(default_factory=list)
    has_inspection_data: bool = False


def fmt_seconds(sec: float) -> str:
    return f"{sec:.1f}s"


def fmt_range(start: float, end: float) -> str:
    return f"{fmt_seconds(start)} \u2013 {fmt_seconds(end)}"


def _url_to_local(url: str) -> Path | None:
    """file:// URLs (dry-run) point at real local files; anything else has no local path."""
    parsed = urlparse(url)
    return Path(unquote(parsed.path)) if parsed.scheme == "file" else None


def _frame_source(job_dir: Path, name: str, url: str) -> ImageSource:
    local = job_dir / name
    if not local.exists():
        local = _url_to_local(url)
        if local is not None and not local.exists():
            local = None
    web_url = url if urlparse(url).scheme in {"http", "https"} else None
    return ImageSource(local=local, url=web_url)


def _read_json_list(path: Path) -> list:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _load_moments(job_dir: Path, lead_sec: float, lag_sec: float) -> list[MomentView]:
    raw_moments = _read_json_list(job_dir / "flagged.json")
    raw_inspections = _read_json_list(job_dir / "inspections.json")
    views: list[MomentView] = []
    for i, raw in enumerate(raw_moments):
        try:
            moment = AmbiguousMoment.model_validate(raw)
        except ValidationError:
            continue
        inspection = None
        if i < len(raw_inspections):
            try:
                inspection = MomentInspectionResult.model_validate(raw_inspections[i])
            except ValidationError:
                inspection = None
        strips = sorted(job_dir.glob(f"filmstrip_{i:02d}_*.jpg"))
        views.append(
            MomentView(
                index=i,
                moment=moment,
                inspection=inspection,
                filmstrip=ImageSource(local=strips[0] if strips else None),
                window_start=max(0.0, moment.timestamp_sec - lead_sec),
                window_end=moment.timestamp_sec + lag_sec,
            )
        )
    return views


def build_view_model(
    job_dir: Path,
    *,
    video: Path | None = None,
    lead_sec: float = 3.0,
    lag_sec: float = 5.0,
) -> ViewModel:
    """Load recipe.json (required) plus flagged/inspections/filmstrips (optional) from job_dir."""
    recipe_path = job_dir / "recipe.json"
    if not recipe_path.exists():
        raise FileNotFoundError(f"No recipe.json in {job_dir}")
    recipe = Recipe.model_validate_json(recipe_path.read_text(encoding="utf-8"))

    step_images: dict[int, tuple[ImageSource, ImageSource]] = {}
    for step in recipe.steps:
        cp = step.visual_checkpoint
        if cp is not None:
            n = step.step_number
            step_images[n] = (
                _frame_source(job_dir, f"step{n}_before.jpg", cp.before_frame_url),
                _frame_source(job_dir, f"step{n}_ready.jpg", cp.ready_frame_url),
            )

    confidences = [i.confidence for i in recipe.ingredients] + [s.confidence for s in recipe.steps]
    moments = _load_moments(job_dir, lead_sec, lag_sec)
    return ViewModel(
        recipe=recipe,
        job_dir=job_dir,
        video=video,
        ingredient_count=len(recipe.ingredients),
        step_count=len(recipe.steps),
        checkpoint_count=len(step_images),
        low_confidence_count=sum(1 for c in confidences if c == "low"),
        is_dry_run=recipe.dish_name.startswith(DRY_RUN_TAG),
        step_images=step_images,
        moments=moments,
        has_inspection_data=any(m.inspection is not None for m in moments),
    )
