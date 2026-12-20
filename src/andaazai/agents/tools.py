"""Plain pipeline operations used by the stages: vision inspection and checkpoint frames.

These are ordinary functions (not LLM tools): the pipeline decides when to call them, so the
model cannot skip them.
"""

from pathlib import Path

from andaazai.agents.prompts import VISION_INSPECTION_SYSTEM_PROMPT
from andaazai.aws.bedrock import BedrockVisionClient
from andaazai.aws.s3 import S3Storage
from andaazai.media.ffmpeg import MediaProcessor
from andaazai.schemas import AmbiguousMoment, MomentInspectionResult


def inspect_moment(
    moment: AmbiguousMoment,
    index: int,
    *,
    job_id: str,
    video_path: Path,
    work_dir: Path,
    media: MediaProcessor,
    s3: S3Storage,
    vision: BedrockVisionClient,
) -> MomentInspectionResult:
    """Build a filmstrip around a flagged moment, upload it, and ask Bedrock Vision about it."""
    t = moment.timestamp_sec
    filmstrip_local = work_dir / f"filmstrip_{index:02d}_{t:.1f}s.jpg"
    media.build_filmstrip(
        video_path=video_path,
        center_timestamp_sec=t,
        output_path=filmstrip_local,
        work_dir=work_dir / "frames" / f"m{index:02d}",
    )
    filmstrip_uri = s3.upload_file(
        filmstrip_local,
        s3_key=f"jobs/{job_id}/filmstrips/{filmstrip_local.name}",
        content_type="image/jpeg",
    )
    user_prompt = (
        f"Timestamp: {t:.1f}s\n"
        f"Spoken quote: {moment.spoken_quote}\n"
        f"Why it is ambiguous: {moment.reason}\n"
        f"Question to resolve: {moment.notes or 'What is being added or done here?'}"
    )
    return vision.inspect_moment(
        image_path=filmstrip_local,
        system_prompt=VISION_INSPECTION_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        timestamp_sec=t,
        filmstrip_uri=filmstrip_uri,
    )


def extract_checkpoint(
    step_number: int,
    before_sec: float,
    ready_sec: float,
    *,
    job_id: str,
    video_path: Path,
    work_dir: Path,
    media: MediaProcessor,
    s3: S3Storage,
) -> tuple[str, str]:
    """Extract the Before and Ready frames for a step, upload them, return both frame URLs.

    URLs come from `s3.url_for` (presigned HTTPS by default, or s3:// per `FRAME_URL_MODE`).
    """
    uris: list[str] = []
    for label, sec in (("before", before_sec), ("ready", ready_sec)):
        local = work_dir / f"step{step_number}_{label}.jpg"
        media.extract_frame(video_path, media.clamp_timestamp(video_path, sec), local)
        key = f"jobs/{job_id}/checkpoints/{local.name}"
        s3.upload_file(local, s3_key=key, content_type="image/jpeg")
        uris.append(s3.url_for(key))
    return uris[0], uris[1]
