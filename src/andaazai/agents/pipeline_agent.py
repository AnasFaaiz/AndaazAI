"""AWS Strands Agent that orchestrates ambiguity detection, vision tools, and recipe synthesis."""

from pathlib import Path
from strands import Agent
from strands.models import BedrockModel

from andaazai.agents.prompts import PIPELINE_AGENT_SYSTEM_PROMPT
from andaazai.agents.tools import build_agent_tools
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.s3 import S3Storage
from andaazai.config import Settings
from andaazai.media.ffmpeg import MediaProcessor
from andaazai.schemas import Recipe, TranscriptSegment


def format_transcript(segments: list[TranscriptSegment]) -> str:
    """Format timestamped transcript segments for the Strands Agent."""
    return "\n".join(
        f"[{seg.start_sec:.1f}s - {seg.end_sec:.1f}s] {seg.text}" for seg in segments
    )


def run_recipe_agent(
    *,
    dish_name: str,
    job_id: str,
    local_video_path: Path,
    work_dir: Path,
    transcript: list[TranscriptSegment],
    settings: Settings,
    s3: S3Storage,
    media: MediaProcessor,
    vision: BedrockVisionClient,
) -> Recipe:
    """Run the Strands Agent to produce a structured Recipe from the transcript and video."""
    model = BedrockModel(
        model_id=settings.bedrock_text_model_id,
        region_name=settings.aws_region,
    )
    tools = build_agent_tools(
        job_id=job_id,
        local_video_path=local_video_path,
        work_dir=work_dir,
        media=media,
        s3=s3,
        vision=vision,
    )

    agent = Agent(
        model=model,
        system_prompt=PIPELINE_AGENT_SYSTEM_PROMPT,
        tools=tools,
    )

    prompt = (
        f"Dish name: {dish_name}\n\n"
        f"Timestamped Transcript:\n{format_transcript(transcript)}\n\n"
        "Follow your workflow: repair Hinglish terms, identify 5-10 ambiguous moments, "
        "call `inspect_moment` on them, call `extract_checkpoint_frames` for key state changes, "
        "and return the final Recipe matching the required schema."
    )

    result = agent.structured_output(Recipe, prompt)
    return result
