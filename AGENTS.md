# AGENTS.md — AndaazAI

Audio-first, vision-triggered **batch** pipeline: pre-recorded Hinglish cooking video → beginner-proof `recipe.json`.
The product spec and target `recipe.json` schema live in `CONTEXT.md`. **Read it first.** Don't duplicate it here.

## Hard guardrails (do NOT build)
- No live streaming / real-time ASR (no WebSockets).
- No continuous per-frame CV (no YOLO, OpenCV hand tracking, action recognition).
- No Amazon Translate. The LLM repairs and translates noisy Hinglish.
- Vision runs only on flagged moments: 5 frames across `[t-3s, t+5s]`, stitched into one labeled filmstrip.

## Commands
```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env              # then fill in values
pytest                            # unit tests, must not call AWS
ruff check . && ruff format .     # line length 100, py311
andaazai process path/to/video.mp4 --dish "Gajar ka Halwa" --dry-run   # offline, canned output
andaazai process path/to/video.mp4 --dish "Gajar ka Halwa"             # real run (billed)
```
- `ffmpeg` and `ffprobe` must be on PATH (or set `FFMPEG_BIN` / `FFPROBE_BIN`).
- A real run needs AWS credentials (`export AWS_PROFILE=...`; boto3 does not read the profile from `.env`) and costs money. It prints the AWS account and asks for confirmation first; `--yes` skips the prompt.
- `--dry-run` makes no AWS calls: canned, `[dry-run]`-tagged transcript, vision and LLM output; ffmpeg runs for real.

## Repo map (`src/andaazai/`)
- `config.py` — `Settings` (pydantic-settings, reads `.env`). The only place env vars are read.
- `schemas.py` — Pydantic models. `Recipe` is the output contract and must stay in sync with `CONTEXT.md`.
- `pipeline.py` — `run_pipeline()` orchestrator: ingest → transcribe → stages → write `recipe.json`. Clients are injectable; `dry_run=True` swaps in `fakes.py`.
- `cli.py` — `andaazai process` entry point, `--dry-run`, and the AWS-account confirmation.
- `fakes.py` — offline stand-ins for dry-run mode (`LocalStorage`, `FakeTranscriber`, `FakeVisionClient`, `FakeModelClient`).
- `aws/s3.py`, `aws/transcribe.py`, `aws/bedrock.py`, `aws/identity.py` — thin boto3 wrappers (each takes `Settings`; clients are injectable for tests). `bedrock.py` parses vision replies (retry, then low-confidence fallback).
- `media/ffmpeg.py` — `MediaProcessor`: ffprobe duration/clamping, frame extraction, filmstrip stitching (row or grid). Errors carry ffmpeg's stderr.
- `agents/stages.py` — the three stages: `flag_moments` → `inspect_moments` (plain loop, the LLM cannot skip it) → `synthesize_recipe` + `attach_checkpoints` (code attaches frame URIs; the LLM never writes URLs).
- `agents/model_client.py` — `ModelClient` protocol + `StrandsModelClient`. `agents/tools.py` — plain `inspect_moment` / `extract_checkpoint`. `agents/prompts.py` — all prompts.
- `tests/` — pytest. `tests/test_schemas.py` is the schema contract test; `tests/conftest.py` generates a sample video with ffmpeg.

## Conventions
- Pydantic v2 for all structured data. Type hints everywhere.
- Config only through `config.Settings`. No `os.environ` reads elsewhere.
- AWS calls live in `aws/` wrappers. Don't call boto3 from agents or the pipeline directly.
- Prompts live in `agents/prompts.py`, not inline.
- Honest uncertainty: never invent quantities. If steam, occlusion or angle hides the action, use `confidence="low"` and say what is obscured.
- Utensil anchoring: identify the vessel or gesture first, then convert to beginner units.
- S3 layout: `jobs/{job_id}/raw/`, `jobs/{job_id}/filmstrips/`, `jobs/{job_id}/checkpoints/`, `jobs/{job_id}/recipe.json`.

## Testing
- Mock boto3 and ffmpeg at the wrapper boundary. Unit tests never touch AWS.
- Use fixture JSON for the Transcribe parser (`tests/fixtures/`), fake clients for Bedrock/STS/S3, and the generated `sample_video` for ffmpeg tests.
- Don't commit real video files (`*.mp4` etc. are gitignored).

## Safety and git
- Never commit `.env`, media files or `.andaazai_work/`.
- Ask before running anything that calls AWS (Transcribe, Bedrock, S3 uploads). Test with `--dry-run` first.
- Say why when adding a dependency. Keep commits small.

## Known issues / TODO
Offline code is done and tested; what is **unverified against real AWS** is listed here. Remove an item once it is verified.
- **Bedrock invocation is blocked on the account** (cross-region quotas = 0, "Operation not allowed"; AWS support case open). The vision and LLM path has only run against fakes. Prompts in `agents/prompts.py` are untuned.
- **Transcribe parser is unverified.** The real test is pending a short Hindi clip in `samples/` (see `CONTEXT.md` section 7). `tests/fixtures/transcribe_sample.json` is hand-written from the documented output shape. After the first real run, replace it with real output and fix the parser if the shape differs.
- Filmstrip default (single row, 240px tall, ~2100px wide) is untested with a real model. If labels or detail are unreadable, try `FILMSTRIP_LAYOUT=grid` or a different frame height.
- Frame URLs in `recipe.json` are `s3://` URIs (private bucket, not browser-viewable). Presigned URLs are not implemented yet.
- No golden `recipe.json` for the demo video to evaluate against.

## Maintenance
Update this file when the architecture, commands or a known issue changes. Keep it short.
