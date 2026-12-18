"""AWS Strands @tool definitions for targeted vision inspection and checkpoint extraction."""

from pathlib import Path

from strands import tool

from andaazai.agents.prompts import VISION_INSPECTION_SYSTEM_PROMPT
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.s3 import S3Storage
from andaazai.media.ffmpeg import MediaProcessor


def build_agent_tools(
    *,
    job_id: str,
    local_video_path: Path,
    work_dir: Path,
    media: MediaProcessor,
    s3: S3Storage,
    vision: BedrockVisionClient,
) -> list:
    """Create bound Strands tools for a specific video processing job."""

    @tool
    def inspect_moment(timestamp_sec: float, spoken_quote: str, question: str) -> dict:
        """Inspect a flagged timestamp by extracting a 5-frame filmstrip across [t-3s, t+5s]
        and analyzing it with Amazon Bedrock Vision using utensil anchoring.

        Args:
            timestamp_sec: Timestamp in seconds where the ambiguous verbal cue occurred.
            spoken_quote: Exact Hinglish/Hindi quote spoken around this timestamp.
            question: What to resolve (e.g., quantity of ghee, visual state of carrots).
        """
        filmstrip_local = work_dir / f"filmstrip_{timestamp_sec:.1f}s.jpg"
        media.build_filmstrip(
            video_path=local_video_path,
            center_timestamp_sec=timestamp_sec,
            output_path=filmstrip_local,
            work_dir=work_dir / "frames",
        )
        filmstrip_s3_uri = s3.upload_file(
            filmstrip_local,
            s3_key=f"jobs/{job_id}/filmstrips/{filmstrip_local.name}",
            content_type="image/jpeg",
        )

        user_prompt = (
            f"Timestamp: {timestamp_sec:.1f}s\n"
            f"Spoken quote: {spoken_quote}\n"
            f"Question to resolve: {question}"
        )
        raw_analysis = vision.inspect_filmstrip(
            image_path=filmstrip_local,
            system_prompt=VISION_INSPECTION_SYSTEM_PROMPT,
            user_prompt=user_prompt,
        )
        return {
            "timestamp_sec": timestamp_sec,
            "filmstrip_s3_uri": filmstrip_s3_uri,
            "analysis": raw_analysis,
        }

    @tool
    def extract_checkpoint_frames(
        step_number: int,
        before_sec: float,
        ready_sec: float,
    ) -> dict:
        """Extract Before -> Ready visual checkpoint frames for a cooking step and upload to S3.

        Args:
            step_number: 1-based step number in the recipe.
            before_sec: Timestamp in seconds showing the 'before' state.
            ready_sec: Timestamp in seconds showing the 'ready' state.
        """
        before_local = work_dir / f"step{step_number}_before.jpg"
        ready_local = work_dir / f"step{step_number}_ready.jpg"

        media.extract_frame(local_video_path, before_sec, before_local)
        media.extract_frame(local_video_path, ready_sec, ready_local)

        before_uri = s3.upload_file(
            before_local,
            s3_key=f"jobs/{job_id}/checkpoints/{before_local.name}",
            content_type="image/jpeg",
        )
        ready_uri = s3.upload_file(
            ready_local,
            s3_key=f"jobs/{job_id}/checkpoints/{ready_local.name}",
            content_type="image/jpeg",
        )
        return {
            "step_number": step_number,
            "before_frame_url": before_uri,
            "ready_frame_url": ready_uri,
        }

    return [inspect_moment, extract_checkpoint_frames]
