"""FFmpeg-based targeted frame extraction and labeled horizontal filmstrip stitching."""

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from andaazai.config import Settings


class MediaProcessor:
    def __init__(self, settings: Settings) -> None:
        self.ffmpeg_bin = settings.ffmpeg_bin
        self.lead_sec = settings.filmstrip_lead_sec
        self.lag_sec = settings.filmstrip_lag_sec
        self.frame_count = settings.filmstrip_frame_count

    def extract_frame(self, video_path: Path, timestamp_sec: float, output_path: Path) -> Path:
        """Extract a single JPEG frame at timestamp_sec using FFmpeg."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ts = max(0.0, timestamp_sec)
        cmd = [
            self.ffmpeg_bin,
            "-y",
            "-ss",
            f"{ts:.2f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(output_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return output_path

    def build_filmstrip(
        self,
        video_path: Path,
        center_timestamp_sec: float,
        output_path: Path,
        work_dir: Path,
    ) -> Path:
        """Extract 5 frames across [t - 3s, t + 5s] and stitch into a labeled horizontal filmstrip."""
        start = max(0.0, center_timestamp_sec - self.lead_sec)
        end = center_timestamp_sec + self.lag_sec
        step = (end - start) / max(1, self.frame_count - 1)
        timestamps = [start + i * step for i in range(self.frame_count)]

        frames: list[tuple[float, Image.Image]] = []
        for idx, ts in enumerate(timestamps):
            frame_file = work_dir / f"frame_{center_timestamp_sec:.1f}_{idx}.jpg"
            self.extract_frame(video_path, ts, frame_file)
            img = Image.open(frame_file).convert("RGB")
            frames.append((ts, img))

        # Resize all frames to a consistent height for a clean contact sheet
        target_height = 360
        resized: list[tuple[float, Image.Image]] = []
        for ts, img in frames:
            ratio = target_height / img.height
            new_size = (int(img.width * ratio), target_height)
            resized.append((ts, img.resize(new_size, Image.Resampling.LANCZOS)))

        total_width = sum(img.width for _, img in resized)
        strip = Image.new("RGB", (total_width, target_height))
        draw = ImageDraw.Draw(strip)

        x_offset = 0
        for ts, img in resized:
            strip.paste(img, (x_offset, 0))
            label = f"t={ts:.1f}s"
            draw.rectangle([x_offset + 6, 6, x_offset + 90, 28], fill=(0, 0, 0))
            draw.text((x_offset + 10, 10), label, fill=(255, 255, 255))
            x_offset += img.width

        output_path.parent.mkdir(parents=True, exist_ok=True)
        strip.save(output_path, format="JPEG", quality=88)
        return output_path
