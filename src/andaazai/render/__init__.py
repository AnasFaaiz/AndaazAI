"""Render a finished job folder (recipe.json + intermediates) into a static recipe.html."""

from pathlib import Path

from andaazai.render.html import render_html
from andaazai.render.view_model import build_view_model

__all__ = ["build_view_model", "render_html", "render_job"]


def render_job(
    job_dir: Path,
    *,
    video: Path | None = None,
    out: Path | None = None,
    embed: bool = False,
    lead_sec: float = 3.0,
    lag_sec: float = 5.0,
) -> Path:
    """Write recipe.html for the job in `job_dir` and return its path.

    Images are the local frame copies in `job_dir` (falling back to the URLs in recipe.json).
    With `embed=True` they are inlined as base64 so the single file can be sent around.
    """
    out_path = out or job_dir / "recipe.html"
    vm = build_view_model(job_dir, video=video, lead_sec=lead_sec, lag_sec=lag_sec)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_html(vm, base_dir=out_path.parent, embed=embed), encoding="utf-8")
    return out_path
