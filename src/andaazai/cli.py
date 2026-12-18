"""CLI entry point for AndaazAI."""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from andaazai.aws.identity import AwsCredentialsError, AwsIdentity, get_identity
from andaazai.config import Settings, get_settings
from andaazai.pipeline import run_pipeline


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
        "video", type=Path, help="Path to the pre-recorded cooking video (.mp4)"
    )
    process_parser.add_argument("--dish", required=True, help="Dish name (e.g., 'Gajar ka Halwa')")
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
    return parser


def confirm_aws_target(
    settings: Settings,
    assume_yes: bool,
    *,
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
    print("This run uses Transcribe, Bedrock and S3 (billed).")
    if assume_yes:
        return identity
    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        raise SystemExit("Not a terminal: pass --yes to confirm the AWS account above.")
    if input_fn("Continue? [y/N] ").strip().lower() not in {"y", "yes"}:
        raise SystemExit("Aborted.")
    return identity


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "process":
        if not args.video.exists():
            raise SystemExit(f"Video file not found: {args.video}")
        settings = get_settings()
        if args.dry_run:
            print("*** DRY RUN: canned output, no AWS calls. The recipe is NOT real. ***")
        else:
            confirm_aws_target(settings, assume_yes=args.yes)
        result = run_pipeline(
            video_path=args.video, dish_name=args.dish, settings=settings, dry_run=args.dry_run
        )
        print(f"Job ID: {result.job_id}")
        print(f"Local recipe: {result.local_recipe_path}")
        print(f"Recipe URI: {result.recipe_s3_uri}")


if __name__ == "__main__":
    main()
