# AndaazAI (Andaaz Se)

An **audio-first, vision-triggered batch multimodal ETL pipeline** that turns pre-recorded cooking videos with informal, code-switched Hindi/Hinglish narration into beginner-proof, reproducible recipes.

## Architecture

1. **Ingest** (`aws/s3.py`): Upload cooking video (`video.mp4`) + dish name to Amazon S3.
2. **Transcribe** (`aws/transcribe.py`): Run batch Amazon Transcribe (`hi-IN` + `en-IN`) for word-level timestamps.
3. **Ambiguity Detection** (`agents/stages.py::flag_moments`): an LLM call (AWS Strands + Bedrock) repairs noisy Hinglish cooking terms and flags 1–10 underspecified timestamps (*"thoda sa"*, *"andaaz se"*, *"rang badal jaye"*).
4. **Targeted Vision** (`agents/stages.py::inspect_moments`, `media/ffmpeg.py`, `aws/bedrock.py`): for every flagged moment, FFmpeg extracts 5 frames across `[t - 3s, t + 5s]` (clamped to the video length), stitches a labeled filmstrip, and sends it to Amazon Bedrock Vision using **utensil anchoring** and **honest uncertainty** (unparseable replies become `confidence="low"`).
5. **Synthesis & Diff** (`agents/stages.py::synthesize_recipe`, `attach_checkpoints`): produces structured `recipe.json` with quantified ingredients, **Before → Ready** visual checkpoints (frame URIs attached by code), micro-clip timestamps, and **Dadi's Twists**.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Ensure `ffmpeg` and `ffprobe` are installed and on your `PATH` (or set `FFMPEG_BIN` / `FFPROBE_BIN` in `.env`).

For real runs, select your AWS profile in the shell (`export AWS_PROFILE=...`) and set the region, bucket and model IDs in `.env`.

## Usage

```bash
# Offline: canned, clearly labeled output, no AWS calls (ffmpeg runs for real)
andaazai process path/to/video.mp4 --dish "Gajar ka Halwa" --dry-run

# Real run: shows the AWS account and asks for confirmation first (--yes to skip). Billed.
andaazai process path/to/video.mp4 --dish "Gajar ka Halwa"
```

Intermediate results (`flagged.json`, `inspections.json`, filmstrips) are saved under `.andaazai_work/<job_id>/`.

## Project Layout

```text
src/andaazai/
├── config.py              # Environment & AWS settings
├── schemas.py             # Pydantic models for recipe.json & pipeline data
├── pipeline.py            # End-to-end batch ETL orchestrator
├── cli.py                 # CLI entry point (--dry-run, AWS account confirmation)
├── fakes.py               # Offline stand-ins used by --dry-run
├── aws/
│   ├── s3.py              # S3 upload/download helpers
│   ├── transcribe.py      # Batch Amazon Transcribe runner & parser
│   ├── bedrock.py         # Bedrock Converse helper: vision call + reply parsing
│   └── identity.py        # STS identity check
├── media/
│   └── ffmpeg.py          # ffprobe clamping, frame extraction, filmstrip stitching
└── agents/
    ├── prompts.py         # Prompts for flagging, vision & synthesis
    ├── model_client.py    # Text-LLM seam (Strands/Bedrock implementation)
    ├── tools.py           # inspect_moment / extract_checkpoint operations
    └── stages.py          # flag -> inspect -> synthesize
```
