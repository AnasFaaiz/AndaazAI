# AndaazAI (Andaaz Se)

An **audio-first, vision-triggered batch multimodal ETL pipeline** that turns pre-recorded cooking videos with informal, code-switched Hindi/Hinglish narration into beginner-proof, reproducible recipes.

## Architecture

1. **Ingest** (`aws/s3.py`): Upload cooking video (`video.mp4`) + dish name to Amazon S3.
2. **Transcribe** (`aws/transcribe.py`): Run batch Amazon Transcribe (`hi-IN` + `en-IN`) for word-level timestamps.
3. **Ambiguity Detection** (`agents/stages.py::flag_moments`): an LLM call (AWS Strands + Bedrock) repairs noisy Hinglish cooking terms and flags up to `MAX_FLAGGED_MOMENTS` (default 10) underspecified timestamps (*"thoda sa"*, *"andaaz se"*, *"rang badal jaye"*).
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

Tune prompts without paying for Transcribe again: `andaazai process video.mp4 --resume .andaazai_work/<job_id>` reuses the saved transcript, flagged moments and inspections (delete `flagged.json` or `inspections.json` to redo that stage); `--from-transcript <file>` supplies a transcript directly.

Check a result against the golden draft with `andaazai evaluate .andaazai_work/<job_id>` (a loose, offline score, not a gate), and compare filmstrip layouts with `andaazai compare-layouts`.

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

## Assumptions & Limits

- **Batch only.** Pre-recorded videos; no live streaming, no real-time speech recognition, no per-frame computer vision. Vision runs only on flagged moments (5 frames across `[t-3s, t+5s]`).
- **Audio first.** The recipe is only as good as the transcript. Music-heavy or barely narrated videos trigger a *low speech* warning (shown on the page and in `recipe.json` under `warnings`); the pipeline then also samples evenly spaced frames, but the result may be incomplete.
- **Length.** Videos over `MAX_VIDEO_MINUTES` (default 15) are refused for links, CLI files and uploads, before anything is billed. Uploads are also capped at `MAX_UPLOAD_MB` (default 1024).
- **Moments.** At most `MAX_FLAGGED_MOMENTS` (default 10, hard ceiling 30) moments get a vision inspection; each is a billed model call. Raise it for longer videos.
- **Cost.** Real runs bill Transcribe (per audio minute), the model, and S3. One web job runs at a time. `serve --dry-run` and `process --dry-run` make no AWS calls.
- **Honest uncertainty.** Quantities are never invented: steam, occlusion or a bad angle gives `confidence="low"`.
- **Models.** Bedrock is blocked on the hackathon account; set `MODEL_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env` to use the Gemini fallback.
- **YouTube.** Downloads use `yt-dlp`, which breaks when YouTube changes, and may be restricted by YouTube's terms. Keep a local file such as `samples/gajar_halwa.mp4` as a backup for live demos.
- **Presigned frame links expire** (`PRESIGN_EXPIRY_SEC`, default 1 hour). `recipe.html` prefers the local frame copies in the job folder, so it keeps working offline.
- **Web app** has no user accounts and runs one job at a time; bind to `127.0.0.1` locally or set `ALLOWED_HOSTS` when deploying behind EC2/Docker.

## Deploy on AWS EC2 (Docker)

1. **Launch an EC2 instance** (`t3.micro` Free Tier, Ubuntu 24.04, `ap-south-1`, open inbound TCP `8000` or `80`/`443` in the Security Group).
2. **Attach an IAM Instance Role** with S3 (your bucket), Amazon Transcribe, and Bedrock permissions so `boto3` inside the container needs no static AWS keys. Set IMDSv2 hop limit to `2` so Docker can reach the instance metadata service:
   ```bash
   aws ec2 modify-instance-metadata-options --instance-id <i-xxxx> --http-put-response-hop-limit 2
   ```
3. **Install Docker & run:**
   ```bash
   git clone <repo-url> && cd andaazai
   cp .env.example .env
   # Set S3_BUCKET_NAME, MODEL_PROVIDER=gemini, GEMINI_API_KEY, and ALLOWED_HOSTS=<your-ec2-public-ip>
   docker compose up -d --build
   ```
   Open `http://<your-ec2-public-ip>:8000/`. Generated recipes and frames persist in the `andaazai_work` Docker volume.

## Deploying
Push to `main` runs CI, publishes the image to GHCR and redeploys the EC2 box over SSM.
One-time AWS/GitHub setup, rollback and the optional `ACCESS_TOKEN` login are in
[`docs/deploy.md`](docs/deploy.md).

## Troubleshooting
Every failure shows a plain message, what to do, and a short `ref` you can find in the server log
(`docker compose logs andaazai`). Failed jobs keep their finished steps, so **Try again** (or
`andaazai process ... --resume .andaazai_work/<job_id>`) does not pay for them twice.

- `youtube_blocked`, `youtube_no_format`, `youtube_age_restricted`: YouTube refused the server's
  download. Upload the file, or refresh the cookies file (`docs/deploy.md`).
- `youtube_private`, `youtube_unavailable`, `live_stream`: use a public, finished video.
- `video_too_long`: shorter video, or raise `MAX_VIDEO_MINUTES`.
- `unreadable_video`, `ffmpeg_failed`: the file is damaged or an odd format; re-export as MP4.
- `no_speech`: Transcribe could not hear the cook; check the audio track.
- `model_quota`, `model_unavailable`, `model_output`, `network_error`, `aws_throttled`: temporary;
  try again.
- `model_config`, `server_config`, `aws_credentials`, `aws_access_denied`, `aws_config`: server
  setup (API key, IAM role, bucket). The visitor sees "tell the site owner"; the log has the detail.
- `job_timeout`, `job_interrupted`: the job ran past `JOB_TIMEOUT_MINUTES` or the server restarted;
  try again.
- `disk_full`: free space on the server (`MIN_FREE_DISK_MB` refuses new jobs early).
