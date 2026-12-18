"""CLI entry point for AndaazAI."""

import argparse
from pathlib import Path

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
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "process":
        if not args.video.exists():
            raise SystemExit(f"Video file not found: {args.video}")
        if args.dry_run:
            print("*** DRY RUN: canned output, no AWS calls. The recipe is NOT real. ***")
        result = run_pipeline(video_path=args.video, dish_name=args.dish, dry_run=args.dry_run)
        print(f"Job ID: {result.job_id}")
        print(f"Local recipe: {result.local_recipe_path}")
        print(f"Recipe URI: {result.recipe_s3_uri}")


if __name__ == "__main__":
    main()
