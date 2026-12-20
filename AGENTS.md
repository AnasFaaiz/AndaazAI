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
andaazai render .andaazai_work/<job_id> --video path/to/video.mp4      # rebuild recipe.html, offline
andaazai process "https://youtu.be/<id>"                               # YouTube URL instead of a file (yt-dlp, <=720p); --dish is optional, the LLM infers it
andaazai process video.mp4 --from-transcript <transcript.json|job dir>  # skip upload + Transcribe (no Transcribe bill)
andaazai process video.mp4 --resume .andaazai_work/<job_id>             # reuse saved transcript/flagged/inspections; delete a file to redo that stage
andaazai evaluate .andaazai_work/<job_id>                               # loose check of a recipe.json against samples/gajar_halwa.golden.json (offline, not a gate)
andaazai compare-layouts video.mp4 --transcript <transcript.json|raw Transcribe json>  # row vs grid report in .andaazai_work/layout_comparison/ (Gemini or Bedrock calls, no S3)
andaazai serve [--port 8000] [--dry-run]                               # web app: upload / paste URL. LIVE (billed, asks to confirm the AWS account) unless --dry-run
```
- `ffmpeg` and `ffprobe` must be on PATH (or set `FFMPEG_BIN` / `FFPROBE_BIN`).
- A real run needs AWS credentials (`export AWS_PROFILE=...`; boto3 does not read the profile from `.env`) and costs money. It prints the AWS account and asks for confirmation first; `--yes` skips the prompt.
- `--dry-run` makes no AWS calls: canned, `[dry-run]`-tagged transcript, vision and LLM output; ffmpeg runs for real.

## CI/CD
`.github/workflows/ci.yml` (ruff, pytest on 3.11/3.12, docker build) and `release.yml` (GHCR image, SSM deploy to EC2, `/api/health` smoke test). Setup and rollback: `docs/deploy.md`. `web/security.py` holds the optional `ACCESS_TOKEN` gate and per-IP rate limit (`RATE_LIMIT_JOBS_PER_HOUR`); `/api/health` is always open.

## Errors
`errors.py` is the one error model: `AndaazError` (safe `message`, `hint`, `code`, `retryable`, raw text only in `detail`) and `classify(exc)` -> `ErrorInfo` with a log `ref`. Never put `str(exc)` of a library error in anything a visitor sees. Web jobs write `status.json` (survives restarts, retry resumes saved stages), a watchdog frees the job slot after `JOB_TIMEOUT_MINUTES`, handler bugs become a clean 500 with a ref.

## Repo map (`src/andaazai/`)
- `config.py` — `Settings` (pydantic-settings, reads `.env`). The only place env vars are read.
- `schemas.py` — Pydantic models. `Recipe` is the output contract and must stay in sync with `CONTEXT.md`.
- `pipeline.py` — `run_pipeline()` orchestrator: ingest → transcribe → stages → write `recipe.json`. Clients are injectable; `dry_run=True` swaps in `fakes.py`.
- `cli.py` — `andaazai process` entry point, `--dry-run`, the AWS-account confirmation, and `andaazai render`.
- `evaluate.py` — loose golden-file checks (ingredient aliases, spoken quantities, forbidden mix-ups, step range). `layout_compare.py` — same moments inspected under row and grid, markdown report. Golden file: `samples/gajar_halwa.golden.json` (DRAFT, built from the transcript's spoken quantities; needs a human pass against the video).
- `json_reply.py` — tolerant LLM reply parsing (prose/fences, bare list wrapped into the schema's one list field); shared by Gemini and Bedrock paths. Each job folder also gets `run_stats.json` (model retries/failures, failed and low-confidence inspections).
- `ingest.py` — `resolve_video()`: local path or YouTube URL (host allow-list, `yt-dlp`, <=720p) -> local file. `check_duration()` enforces `MAX_VIDEO_MINUTES` on links, CLI files and web uploads alike.
- `web/` — `andaazai serve` (stdlib only). `server.py`: upload/URL -> one background job at a time -> `recipe.html`; localhost Host/Origin checks, Range support, jobs are live unless the server runs with `--dry-run` (demo banner shown); dish name optional. `page.py`: the home page (hero, source toggle, drop zone, 4-step progress, how-it-works, recent-recipes grid) and the "All recipes" bar injected into served `recipe.html` (never written to disk). Progress comes from the optional `on_progress(stage, fraction=None)` callback in `run_pipeline` (the page shows a percentage bar plus a 4-step stepper). Each job folder keeps `transcript.json`, `flagged.json` and `inspections.json`: check them first when a recipe looks thin.
- `theme.py` — shared design tokens (light/dark palette, AA contrast), base CSS, theme-toggle JS, favicon and top bar used by the home, login and recipe pages. Change colors there only.
- `render/` — static `recipe.html` viewer (`view_model.py` loads a job folder, `html.py` renders it; no deps, no AWS). `process` writes it next to `recipe.json`; `andaazai render <job_dir> [--video v.mp4] [--embed]` re-renders. Images come from local frame copies first, recipe URLs second.
- `fakes.py` — offline stand-ins for dry-run mode (`LocalStorage`, `FakeTranscriber`, `FakeVisionClient`, `FakeModelClient`).
- `aws/s3.py`, `aws/transcribe.py`, `aws/bedrock.py`, `aws/identity.py` — thin boto3 wrappers (each takes `Settings`; clients are injectable for tests). `bedrock.py` parses vision replies (retry, then low-confidence fallback).
- `media/ffmpeg.py` — `MediaProcessor`: ffprobe duration/clamping, frame extraction, filmstrip stitching (row or grid). Errors carry ffmpeg's stderr.
- `agents/stages.py` — the three stages: `flag_moments` → `inspect_moments` (plain loop, the LLM cannot skip it) → `synthesize_recipe` + `attach_checkpoints` (code attaches frame URIs; the LLM never writes URLs).
- `agents/model_client.py` — `ModelClient` protocol + `StrandsModelClient`. `agents/gemini_client.py` — stdlib REST fallback (`GeminiModelClient` / `GeminiVisionClient`) selected via `MODEL_PROVIDER=gemini`. `agents/tools.py` — plain `inspect_moment` / `extract_checkpoint`. `agents/prompts.py` — all prompts.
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
- **Bedrock invocation is blocked on the account** (cross-region quotas = 0, "Operation not allowed"; AWS Support returned an automated denial on Basic Support; hackathon account cannot be swapped). Set `MODEL_PROVIDER=gemini` and `GEMINI_API_KEY=...` in `.env` to use the built-in Gemini fallback; flip back to `MODEL_PROVIDER=bedrock` once Bedrock unlocks. Prompts in `agents/prompts.py` are untuned.
- Filmstrip default (single row, 240px tall, ~2100px wide) is untested with a real model. If labels or detail are unreadable, try `FILMSTRIP_LAYOUT=grid` or a different frame height.
- No golden `recipe.json` for the demo video to evaluate against.
- Same-cue moment merging (`MOMENT_MERGE_GAP_SEC`, default 2.0s) never merges different cues (water vs milk stay separate). Low-speech handling (`stages.py`: `is_low_speech`, `top_up_with_samples`) and the length-aware moment cap are unit-tested with fakes only; thresholds (`LOW_SPEECH_MIN_WORDS=20`, `LOW_SPEECH_MIN_WPM=20`, `MAX_FLAGGED_MOMENTS=10`) are guesses until tried on real videos. Row vs grid was compared once on `gajar_halwa.mp4` (6 moments, one run each, Gemini): inconclusive, so `row` stays the default.
- YouTube download (`yt-dlp`) and the web page UI (including the new homepage) are not yet tried against real YouTube / in a browser; tests mock the download and drive the server over HTTP.
- `recipe.html` was unit-tested and rendered from a dry run, but not yet checked in a real browser (lightbox, clip seeking, print preview). The redesigned pages (shared theme, beginner layout, cooking mode) were checked in headless Firefox screenshots only (desktop, phone, dark); click paths, wake lock and print are untested by hand.

## Maintenance
Update this file when the architecture, commands or a known issue changes. Keep it short.
