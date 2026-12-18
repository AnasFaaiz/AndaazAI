# AndaazAI (Andaaz Se)

An **audio-first, vision-triggered batch multimodal ETL pipeline** that turns pre-recorded cooking videos with informal, code-switched Hindi/Hinglish narration into beginner-proof, reproducible recipes.

## Architecture

1. **Ingest** (`aws/s3.py`): Upload cooking video (`video.mp4`) + dish name to Amazon S3.
2. **Transcribe** (`aws/transcribe.py`): Run batch Amazon Transcribe (`hi-IN` + `en-IN`) for word-level timestamps.
3. **Ambiguity Detection** (`agents/pipeline_agent.py`): AWS Strands Agent repairs noisy Hinglish cooking terms and flags 5–10 underspecified timestamps (*"thoda sa"*, *"andaaz se"*, *"rang badal jaye"*).
4. **Targeted Vision (`inspect_moment`)** (`media/ffmpeg.py`, `aws/bedrock.py`, `agents/tools.py`): FFmpeg extracts 5 frames across `[t - 3s, t + 5s]`, stitches a labeled horizontal filmstrip, and sends it to Amazon Bedrock Vision using **utensil anchoring** and **honest uncertainty**.
5. **Synthesis & Diff** (`pipeline.py`, `schemas.py`): Produces structured `recipe.json` with quantified ingredients, **Before → Ready** visual checkpoints, micro-clip timestamps, and **Dadi's Twists**.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Ensure `ffmpeg` is installed and available on your `PATH` (or set `FFMPEG_BIN` in `.env`).

## Usage

```bash
andaazai process path/to/video.mp4 --dish "Gajar ka Halwa"
```

## Project Layout

```text
src/andaazai/
├── config.py              # Environment & AWS settings
├── schemas.py             # Pydantic models for recipe.json & pipeline data
├── pipeline.py            # End-to-end batch ETL orchestrator
├── cli.py                 # CLI entry point
├── aws/
│   ├── s3.py              # S3 upload/download helpers
│   ├── transcribe.py      # Batch Amazon Transcribe runner & parser
│   └── bedrock.py         # Bedrock Converse API helper for vision
├── media/
│   └── ffmpeg.py          # Frame extraction & labeled filmstrip stitching
└── agents/
    ├── prompts.py         # Prompts for Hinglish repair, vision & synthesis
    ├── tools.py           # Strands @tool definitions (inspect_moment, etc.)
    └── pipeline_agent.py  # Strands Agent orchestration
```
