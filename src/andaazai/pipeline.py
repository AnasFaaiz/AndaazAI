"""End-to-end batch multimodal ETL pipeline for AndaazAI."""

import uuid
from dataclasses import dataclass
from pathlib import Path

from andaazai.agents.pipeline_agent import run_recipe_agent
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.s3 import S3Storage
from andaazai.aws.transcribe import BatchTranscriber
from andaazai.config import Settings, get_settings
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
) -> PipelineResult:
    """Execute the 5-stage AndaazAI batch pipeline:
    1. Ingest video to S3
    2. Batch Transcribe (hi-IN + en-IN)
    3. Ambiguity Detection + 4. Targeted Vision (`inspect_moment`) + 5. Synthesis & Diff
    """
    cfg = settings or get_settings()
    job_id = f"andaazai-{uuid.uuid4().hex[:10]}"
    work_dir = cfg.local_work_dir / job_id
    work_dir.mkdir(parents=True, exist_ok=True)

    s3 = S3Storage(cfg)
    transcriber = BatchTranscriber(cfg)
    media = MediaProcessor(cfg)
    vision = BedrockVisionClient(cfg)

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

    # 3, 4, 5. Strands Agent: Ambiguity Detection -> Targeted Vision -> Synthesis & Diff
    recipe = run_recipe_agent(
        dish_name=dish_name,
        job_id=job_id,
        local_video_path=video_path,
        work_dir=work_dir,
        transcript=transcript.segments,
        settings=cfg,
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
