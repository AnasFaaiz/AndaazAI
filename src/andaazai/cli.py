"""CLI entry point for AndaazAI."""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from andaazai.aws.identity import AwsCredentialsError, AwsIdentity, get_identity
from andaazai.aws.transcribe import load_transcript_file
from andaazai.config import Settings, get_settings
from andaazai.errors import classify
from andaazai.ingest import VideoSourceError, resolve_video
from andaazai.pipeline import ResumeState, load_resume_state, run_pipeline
from andaazai.render import render_job
from andaazai.schemas import Recipe


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="andaazai",
        description="Turn informal Hinglish cooking videos into beginner-proof recipes.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    process_parser = subparsers.add_parser(
        "process", help="Process a cooking video into recipe.json"
    )
    process_parser.add_argument(
        "video", help="Path to a cooking video (.mp4) or a YouTube / Shorts URL"
    )
    process_parser.add_argument(
        "--dish",
        default=None,
        help="Dish name (e.g., 'Gajar ka Halwa'). Optional: it is worked out from the audio.",
    )
    process_parser.add_argument(
        "--from-transcript",
        type=Path,
        default=None,
        help="Use this transcript (our transcript.json, raw Transcribe output, or a job folder) "
        "instead of uploading and transcribing: no Transcribe bill.",
    )
    process_parser.add_argument(
        "--resume",
        type=Path,
        default=None,
        metavar="JOB_DIR",
        help="Reuse the transcript, flagged moments and inspections saved in this job folder "
        "(inside the work folder). A stage re-runs only if its file is missing: delete "
        "flagged.json or inspections.json to redo that stage.",
    )
    process_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run offline with canned (clearly labeled) transcript, vision and LLM output. "
        "Makes no AWS calls; ffmpeg still runs for real.",
    )
    process_parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip the AWS account confirmation prompt (for scripts).",
    )

    serve_parser = subparsers.add_parser(
        "serve", help="Run the local web app: upload a video or paste a YouTube URL"
    )
    serve_parser.add_argument(
        "--host", default="127.0.0.1", help="Bind address (default: local only)"
    )
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Demo mode: canned output, no AWS calls (for development and offline demos).",
    )
    serve_parser.add_argument(
        "--yes", "-y", action="store_true", help="Skip the AWS account confirmation prompt."
    )

    eval_parser = subparsers.add_parser(
        "evaluate", help="Loosely compare a recipe.json to a golden file (offline, not a gate)"
    )
    eval_parser.add_argument("recipe", type=Path, help="recipe.json (or its job folder)")
    eval_parser.add_argument(
        "--golden", type=Path, default=Path("samples/gajar_halwa.golden.json"), help="Golden file"
    )

    compare_parser = subparsers.add_parser(
        "compare-layouts",
        help="Run one video through the row and grid filmstrip layouts and write a report",
    )
    compare_parser.add_argument("video", type=Path)
    compare_parser.add_argument(
        "--transcript", type=Path, required=True, help="transcript.json or raw Transcribe output"
    )
    compare_parser.add_argument("--dish", default=None)
    compare_parser.add_argument("--out", type=Path, default=None)
    compare_parser.add_argument("--yes", "-y", action="store_true")

    render_parser = subparsers.add_parser(
        "render", help="Render recipe.html from a finished job folder (no AWS, no ffmpeg)"
    )
    render_parser.add_argument(
        "job", type=Path, help="Job folder (or its recipe.json), e.g. .andaazai_work/andaazai-xxxx"
    )
    render_parser.add_argument(
        "--video", type=Path, help="Cooking video: adds a player and clickable clip timestamps."
    )
    render_parser.add_argument(
        "--embed",
        action="store_true",
        help="Inline all images as base64 so recipe.html is one portable file.",
    )
    render_parser.add_argument("--out", type=Path, help="Output path (default: <job>/recipe.html)")
    return parser


def confirm_aws_target(
    settings: Settings,
    assume_yes: bool,
    *,
    uses_transcribe: bool = True,
    identity_fn: Callable[[Settings], AwsIdentity] = get_identity,
    input_fn: Callable[[str], str] = input,
    interactive: bool | None = None,
) -> AwsIdentity:
    """Show which AWS account a real run will use and ask for confirmation.

    Real runs create billable Transcribe, Bedrock and S3 usage, so a wrong active profile should
    fail here, before anything is uploaded. Raises SystemExit if declined or unverifiable.
    """
    try:
        identity = identity_fn(settings)
    except AwsCredentialsError as exc:
        raise SystemExit(str(exc)) from exc

    print(f"AWS account: {identity.account}  ({identity.arn})")
    print(f"Region: {settings.aws_region}   Bucket: {settings.s3_bucket_name}")
    provider_label = "Gemini" if settings.model_provider == "gemini" else "Bedrock"
    services = "Transcribe, " if uses_transcribe else ""
    print(f"This run uses {services}{provider_label} and S3 (billed).")
    if assume_yes:
        return identity
    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        raise SystemExit("Not a terminal: pass --yes to confirm the AWS account above.")
    if input_fn("Continue? [y/N] ").strip().lower() not in {"y", "yes"}:
        raise SystemExit("Aborted.")
    return identity


def cli_error_text(exc: BaseException, job_id: str | None) -> str:
    """Plain message + hint for the terminal; the owner's detail goes below it."""
    info = classify(exc)
    lines = [f"Error: {info.message}", f"What to do: {info.hint}"]
    detail = getattr(exc, "detail", None)
    if detail:
        lines.append(f"Detail: {detail}")
    if job_id and info.retryable:
        lines.append(f"Finished steps are saved: rerun with --resume .andaazai_work/{job_id}")
    lines.append(f"(ref {info.ref}; the full traceback is in the log above)")
    return "\n".join(lines)


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "process":
        settings = get_settings()
        try:
            video = resolve_video(args.video, settings.local_work_dir / "downloads", settings)
        except VideoSourceError as exc:
            raise SystemExit(str(exc)) from exc
        if args.dry_run:
            print("*** DRY RUN: canned output, no AWS calls. The recipe is NOT real. ***")
        state = ResumeState()
        job_id = None
        if args.resume is not None:
            root = settings.local_work_dir.resolve()
            if not args.resume.is_dir() or args.resume.resolve().parent != root:
                raise SystemExit(f"--resume needs a job folder directly inside {root}")
            state = load_resume_state(args.resume)
            job_id = args.resume.name
            reused = [
                name
                for name, value in (
                    ("transcript", state.transcript),
                    ("flagged moments", state.flagged),
                    ("inspections", state.inspections),
                )
                if value is not None
            ]
            print(f"Resuming {job_id}: reusing {', '.join(reused) or 'nothing saved'}.")
        transcript = state.transcript
        if args.from_transcript is not None:
            try:
                transcript = load_transcript_file(args.from_transcript)
            except (OSError, ValueError) as exc:
                raise SystemExit(f"Could not read the transcript: {exc}") from exc
        if not args.dry_run:
            confirm_aws_target(settings, assume_yes=args.yes, uses_transcribe=transcript is None)
        try:
            result = run_pipeline(
                video_path=video,
                dish_name=args.dish,
                settings=settings,
                dry_run=args.dry_run,
                job_id=job_id,
                transcript=transcript,
                flagged=state.flagged,
                inspections=state.inspections,
            )
        except Exception as exc:
            raise SystemExit(cli_error_text(exc, job_id)) from exc
        print(f"Job ID: {result.job_id}")
        print(f"Local recipe: {result.local_recipe_path}")
        print(f"Recipe URI: {result.recipe_s3_uri}")
        if result.local_html_path is not None:
            print(f"Recipe page: {result.local_html_path}")
        for warning in result.recipe.warnings:
            print(f"WARNING: {warning}")
    elif args.command == "serve":
        from andaazai.web.server import serve

        settings = get_settings()
        if not args.dry_run:
            confirm_aws_target(settings, assume_yes=args.yes)
        serve(settings, host=args.host, port=args.port, dry_run=args.dry_run)
    elif args.command == "evaluate":
        from andaazai.evaluate import evaluate, format_report, load_golden

        path = args.recipe / "recipe.json" if args.recipe.is_dir() else args.recipe
        if not path.exists() or not args.golden.exists():
            raise SystemExit(f"Need both {path} and {args.golden} to exist.")
        recipe = Recipe.model_validate_json(path.read_text(encoding="utf-8"))
        print(format_report(evaluate(recipe, load_golden(args.golden))))
    elif args.command == "compare-layouts":
        from andaazai.layout_compare import load_transcript, run_comparison

        settings = get_settings()
        if not args.video.exists() or not args.transcript.exists():
            raise SystemExit("The video and the transcript file must both exist.")
        if settings.model_provider == "bedrock":
            confirm_aws_target(settings, assume_yes=args.yes)
        else:
            print("Uses the Gemini API (billed, small); no AWS calls.")
        out = args.out or settings.local_work_dir / "layout_comparison"
        report = run_comparison(
            args.video, load_transcript(args.transcript), args.dish, settings, out
        )
        print(f"Report: {report}")
    elif args.command == "render":
        job_dir = args.job.parent if args.job.is_file() else args.job
        if not (job_dir / "recipe.json").exists():
            raise SystemExit(f"No recipe.json found in {job_dir}")
        if args.video is not None and not args.video.exists():
            raise SystemExit(f"Video file not found: {args.video}")
        settings = get_settings()
        out = render_job(
            job_dir,
            video=args.video,
            out=args.out,
            embed=args.embed,
            lead_sec=settings.filmstrip_lead_sec,
            lag_sec=settings.filmstrip_lag_sec,
        )
        print(f"Recipe page: {out}")


if __name__ == "__main__":
    main()
