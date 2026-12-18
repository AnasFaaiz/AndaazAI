"""End-to-end batch multimodal ETL pipeline for AndaazAI."""

import uuid
from dataclasses import dataclass
from pathlib import Path

from andaazai.agents.model_client import ModelClient, StrandsModelClient
from andaazai.agents.stages import run_recipe_stages
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.s3 import S3Storage
from andaazai.aws.transcribe import BatchTranscriber
from andaazai.config import Settings, get_settings
from andaazai.fakes import FakeModelClient, FakeTranscriber, FakeVisionClient, LocalStorage
from andaazai.media.ffmpeg import MediaProcessor
from andaazai.schemas import Recipe


@dataclass
class PipelineResult:
    job_id: str
    recipe: Recipe
    recipe_s3_uri: str
    local_recipe_path: Path


def run_pipeline(
    video_path: Path,
    dish_name: str,
    settings: Settings | None = None,
    *,
    s3: S3Storage | None = None,
    transcriber: BatchTranscriber | None = None,
    media: MediaProcessor | None = None,
    vision: BedrockVisionClient | None = None,
    model: ModelClient | None = None,
    dry_run: bool = False,
) -> PipelineResult:
    """Execute the batch pipeline:
    1. Ingest video to S3
    2. Batch Transcribe (hi-IN + en-IN)
    3. Flag ambiguous moments -> 4. Inspect each with Bedrock Vision -> 5. Synthesize the recipe

    The service clients are injectable so tests can pass fakes. With dry_run=True the AWS-backed
    pieces are replaced by offline fakes (see andaazai.fakes) and nothing touches the network.
    """
    cfg = settings or get_settings()
    job_id = f"andaazai-{uuid.uuid4().hex[:10]}"
    work_dir = cfg.local_work_dir / job_id
    work_dir.mkdir(parents=True, exist_ok=True)

    media = media or MediaProcessor(cfg)
    if dry_run:
        # No AWS at all: local storage + canned transcript/vision/LLM. ffmpeg still runs for real.
        s3 = s3 or LocalStorage(cfg.local_work_dir / "dry_run_storage")
        transcriber = transcriber or FakeTranscriber()
        vision = vision or FakeVisionClient()
        model = model or FakeModelClient(duration_sec=media.get_duration(video_path))
    else:
        s3 = s3 or S3Storage(cfg)
        transcriber = transcriber or BatchTranscriber(cfg, s3=s3)
        vision = vision or BedrockVisionClient(cfg)
        model = model or StrandsModelClient(cfg)

    # 1. Ingest
    video_s3_uri = s3.upload_file(
        video_path,
        s3_key=f"jobs/{job_id}/raw/{video_path.name}",
        content_type="video/mp4",
    )

    # 2. Transcribe
    transcript = transcriber.transcribe_video(
        job_id=job_id,
        media_s3_uri=video_s3_uri,
    )

    # 3-5. Flag -> inspect -> synthesize
    recipe = run_recipe_stages(
        dish_name=dish_name,
        job_id=job_id,
        local_video_path=video_path,
        work_dir=work_dir,
        transcript=transcript.segments,
        model=model,
        s3=s3,
        media=media,
        vision=vision,
    )

    recipe_json = recipe.model_dump_json(indent=2)
    local_recipe_path = work_dir / "recipe.json"
    local_recipe_path.write_text(recipe_json, encoding="utf-8")
    recipe_s3_uri = s3.upload_json(recipe_json, s3_key=f"jobs/{job_id}/recipe.json")

    return PipelineResult(
        job_id=job_id,
        recipe=recipe,
        recipe_s3_uri=recipe_s3_uri,
        local_recipe_path=local_recipe_path,
    )
