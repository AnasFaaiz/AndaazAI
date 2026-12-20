"""Compare filmstrip layouts (row vs grid) on one video, holding everything else fixed.

The same transcript and the same flagged moments are inspected once per layout, so any difference
in the vision answers comes from the layout alone. Output is a markdown report plus the filmstrip
images, for a human to judge. Uses local storage: nothing is uploaded to S3.
"""

import json
from collections.abc import Sequence
from pathlib import Path

from andaazai.agents.gemini_client import GeminiModelClient, GeminiVisionClient
from andaazai.agents.model_client import ModelClient, StrandsModelClient
from andaazai.agents.prompts import DISH_NOT_GIVEN
from andaazai.agents.stages import flag_moments, inspect_moments
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.transcribe import parse_transcript
from andaazai.config import Settings
from andaazai.fakes import LocalStorage
from andaazai.media.ffmpeg import MediaProcessor
from andaazai.schemas import AmbiguousMoment, MomentInspectionResult, Transcript


def load_transcript(path: Path) -> Transcript:
    """Read either our own transcript.json or a raw Amazon Transcribe output file."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if "results" in payload:
        return parse_transcript(payload)
    return Transcript.model_validate(payload)


def _confidence_counts(results: list[MomentInspectionResult]) -> dict[str, int]:
    counts = {"high": 0, "medium": 0, "low": 0}
    for r in results:
        counts[r.confidence] += 1
    return counts


def build_report(
    video_name: str,
    moments: list[AmbiguousMoment],
    results: dict[str, list[MomentInspectionResult]],
    strips: dict[str, list[str]],
) -> str:
    layouts = list(results)
    out = [f"# Filmstrip layout comparison: {video_name}", ""]
    out.append("Same transcript, same flagged moments, same model. Only the layout differs.\n")
    out.append("## Summary\n")
    for layout in layouts:
        res = results[layout]
        c = _confidence_counts(res)
        with_qty = sum(1 for r in res if r.estimated_quantity)
        unclear = sum(1 for r in res if r.visual_anchor.strip().lower() == "unclear")
        out.append(
            f"- **{layout}**: confidence high {c['high']} / medium {c['medium']} / low {c['low']}; "
            f"{with_qty}/{len(res)} gave a quantity; {unclear} anchors 'unclear'"
        )
    out.append("\n## Per moment\n")
    for i, m in enumerate(moments):
        out.append(f"### {i + 1}. {m.timestamp_sec:.1f}s: \u201c{m.spoken_quote}\u201d")
        out.append(f"Question: {m.notes or '(none)'}\n")
        for layout in layouts:
            r = results[layout][i]
            out.append(f"- **{layout}** ({strips[layout][i]})")
            out.append(f"  - anchor: {r.visual_anchor}; quantity: {r.estimated_quantity or 'n/a'}")
            out.append(f"  - confidence: {r.confidence}")
            out.append(f"  - saw: {r.visual_observation}")
        out.append("")
    return "\n".join(out)


def run_comparison(
    video_path: Path,
    transcript: Transcript,
    dish_name: str | None,
    settings: Settings,
    out_dir: Path,
    *,
    layouts: Sequence[str] = ("row", "grid"),
    model: ModelClient | None = None,
    vision: object | None = None,
) -> Path:
    """Flag moments once, inspect them under each layout, write report.md and return its path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    gemini = settings.model_provider == "gemini"
    model = model or (GeminiModelClient(settings) if gemini else StrandsModelClient(settings))
    vision = vision or (GeminiVisionClient(settings) if gemini else BedrockVisionClient(settings))

    duration = MediaProcessor(settings).get_duration(video_path)
    moments = flag_moments(
        transcript.segments,
        (dish_name or "").strip() or DISH_NOT_GIVEN,
        model,
        duration,
        settings.max_flagged_moments,
    )
    (out_dir / "moments.json").write_text(
        json.dumps([m.model_dump() for m in moments], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    storage = LocalStorage(out_dir / "storage")
    results: dict[str, list[MomentInspectionResult]] = {}
    strips: dict[str, list[str]] = {}
    for layout in layouts:
        cfg = settings.model_copy(update={"filmstrip_layout": layout})
        work = out_dir / layout
        work.mkdir(exist_ok=True)
        results[layout] = inspect_moments(
            moments,
            job_id=f"compare-{layout}",
            video_path=video_path,
            work_dir=work,
            media=MediaProcessor(cfg),
            s3=storage,  # type: ignore[arg-type]
            vision=vision,  # type: ignore[arg-type]
        )
        strips[layout] = [
            next(iter(sorted(p.name for p in work.glob(f"filmstrip_{i:02d}_*.jpg"))), "missing")
            for i in range(len(moments))
        ]
        strips[layout] = [f"{layout}/{n}" for n in strips[layout]]
        (out_dir / f"inspections_{layout}.json").write_text(
            json.dumps([r.model_dump() for r in results[layout]], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    report = out_dir / "report.md"
    report.write_text(build_report(video_path.name, moments, results, strips), encoding="utf-8")
    return report
