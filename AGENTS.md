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
andaazai process path/to/video.mp4 --dish "Gajar ka Halwa"   # real run
```
- `ffmpeg` must be on PATH (or set `FFMPEG_BIN`).
- A real run needs AWS credentials and costs money (Transcribe, Bedrock, S3).

## Repo map (`src/andaazai/`)
- `config.py` — `Settings` (pydantic-settings, reads `.env`). The only place env vars are read.
- `schemas.py` — Pydantic models. `Recipe` is the output contract and must stay in sync with `CONTEXT.md`.
- `pipeline.py` — `run_pipeline()` orchestrator: ingest → transcribe → agent → write `recipe.json`.
- `cli.py` — `andaazai process` entry point.
- `aws/s3.py`, `aws/transcribe.py`, `aws/bedrock.py` — thin boto3 wrappers (each takes `Settings`).
- `media/ffmpeg.py` — `MediaProcessor`: frame extraction and filmstrip stitching.
- `agents/pipeline_agent.py` — Strands agent run. `agents/tools.py` — `inspect_moment`, `extract_checkpoint_frames`. `agents/prompts.py` — all prompts.
- `tests/` — pytest. `tests/test_schemas.py` is the schema contract test.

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
- Use fixture JSON for the Transcribe parser.
- Don't commit real video files (`*.mp4` etc. are gitignored).

## Safety and git
- Never commit `.env`, media files or `.andaazai_work/`.
- Ask before running anything that calls AWS (Transcribe, Bedrock, S3 uploads).
- Say why when adding a dependency. Keep commits small.

## Known issues / TODO
Found in the scaffold review and not fixed yet. Don't build on these parts as if they work, and remove an item once it is fixed.
- `agents/pipeline_agent.py`: `agent.structured_output(Recipe, ...)` likely skips the tool loop, so `inspect_moment` may never run. Run `agent(prompt)` first, then `structured_output`. Pin `strands-agents`; `>=0.1.0` is too loose.
- Model ID `us.amazon.nova-pro-v1:0` is a US inference profile but the default region is `ap-south-1`. Use an `apac.*` profile, or add a separate `bedrock_region`.
- `media/ffmpeg.py`: `build_filmstrip` doesn't clamp `t+5s` to the video duration (use ffprobe), and `extract_frame` hides ffmpeg stderr on failure.
- Ambiguity detection is folded into one agent, and `AmbiguousMoment` and `MomentInspectionResult` are unused. Target design: structured flagging call (validate 5–10 moments) → deterministic `inspect_moment` loop → synthesis call.
- The LLM currently writes `before_frame_url` and `ready_frame_url`. Code should attach the real S3 URIs after synthesis.
- `aws/bedrock.py`: the vision reply is raw text and isn't parsed into `MomentInspectionResult`. Parse it with a retry, and fall back to `confidence="low"`.
- `ClipTimestamp` doesn't check `end_sec >= start_sec`.
- `aws/transcribe.py`: uses sentence-level `audio_segments` (CONTEXT.md says word-level). It also needs `OutputBucketName` and a unique job name per retry.
- The filmstrip is about 3200px wide and Bedrock may downscale it. Consider smaller frames or a grid.
- Test coverage is schema-only.

## Maintenance
Update this file when the architecture, commands or a known issue changes. Keep it short.
