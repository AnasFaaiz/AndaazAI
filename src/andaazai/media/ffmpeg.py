"""FFmpeg-based targeted frame extraction and labeled filmstrip stitching."""

import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from andaazai.config import Settings

# Stay slightly inside the video so `-ss` never lands past the last frame.
END_MARGIN_SEC = 0.1
# Offsets (seconds earlier) tried when a frame near the end of the video cannot be decoded.
FRAME_RETRY_BACKOFF_SEC = (0.0, 0.4, 1.0, 2.0)
STDERR_TAIL_LINES = 5


class MediaProcessingError(RuntimeError):
    """Raised when ffmpeg/ffprobe fails; the message carries the tool's own stderr."""


class MediaProcessor:
    def __init__(self, settings: Settings) -> None:
        self.ffmpeg_bin = settings.ffmpeg_bin
        self.ffprobe_bin = settings.ffprobe_bin
        self.lead_sec = settings.filmstrip_lead_sec
        self.lag_sec = settings.filmstrip_lag_sec
        self.frame_count = settings.filmstrip_frame_count
        self.frame_height = settings.filmstrip_frame_height
        self.layout = settings.filmstrip_layout
        self.grid_columns = settings.filmstrip_grid_columns
        self._durations: dict[Path, float] = {}

    def _run(self, cmd: list[str], what: str) -> subprocess.CompletedProcess[str]:
        """Run a media tool, surfacing its stderr in the exception on failure."""
        try:
            return subprocess.run(cmd, check=True, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise MediaProcessingError(
                f"{what}: '{cmd[0]}' was not found. Install it or set FFMPEG_BIN/FFPROBE_BIN."
            ) from exc
        except subprocess.CalledProcessError as exc:
            lines = (exc.stderr or "").strip().splitlines()[-STDERR_TAIL_LINES:]
            detail = " | ".join(line.strip() for line in lines) or "no output"
            raise MediaProcessingError(f"{what} failed (exit {exc.returncode}): {detail}") from exc

    def get_duration(self, video_path: Path) -> float:
        """Return the video duration in seconds using ffprobe (cached per path)."""
        key = Path(video_path)
        if key not in self._durations:
            cmd = [
                self.ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ]
            out = self._run(cmd, f"ffprobe duration of {video_path.name}").stdout.strip()
            try:
                self._durations[key] = float(out)
            except ValueError as exc:
                raise MediaProcessingError(
                    f"ffprobe returned no usable duration for {video_path.name}: {out!r}"
                ) from exc
        return self._durations[key]

    def clamp_timestamp(self, video_path: Path, timestamp_sec: float) -> float:
        """Clamp a timestamp into the video so a frame can always be extracted there."""
        max_ts = max(0.0, self.get_duration(video_path) - END_MARGIN_SEC)
        return min(max(0.0, timestamp_sec), max_ts)

    def extract_frame(self, video_path: Path, timestamp_sec: float, output_path: Path) -> Path:
        """Extract a single JPEG frame at timestamp_sec using FFmpeg.

        The container's reported duration can be a little longer than the last decodable frame,
        so a frame at the very end may fail. If it does, retry slightly earlier (up to 2s back).
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ts = max(0.0, timestamp_sec)
        last_error: MediaProcessingError | None = None
        for back_off in FRAME_RETRY_BACKOFF_SEC:
            attempt = max(0.0, ts - back_off)
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-ss",
                f"{attempt:.2f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(output_path),
            ]
            try:
                self._run(cmd, f"ffmpeg frame at {attempt:.2f}s")
            except MediaProcessingError as exc:
                last_error = exc
                if "was not found" in str(exc) or not video_path.exists():
                    break  # retrying earlier cannot fix a missing tool or file
                continue
            if output_path.exists():
                return output_path
            last_error = MediaProcessingError(
                f"ffmpeg produced no frame at {attempt:.2f}s for {video_path.name}"
            )
            if attempt == 0.0:
                break
        assert last_error is not None
        raise last_error

    def frame_timestamps(self, center_timestamp_sec: float, duration_sec: float) -> list[float]:
        """Return `frame_count` timestamps across [t - lead, t + lag], kept inside the video.

        If the window runs past the end it is shifted earlier (not squashed), so the
        frames stay spread out instead of collapsing onto the last frame.
        """
        window = self.lead_sec + self.lag_sec
        max_ts = max(0.0, duration_sec - END_MARGIN_SEC)
        start = max(0.0, center_timestamp_sec - self.lead_sec)
        end = center_timestamp_sec + self.lag_sec
        if end > max_ts:
            end = max_ts
            start = max(0.0, min(start, end - window))
        start = min(start, end)
        step = (end - start) / max(1, self.frame_count - 1)
        return [min(max_ts, start + i * step) for i in range(self.frame_count)]

    def build_filmstrip(
        self,
        video_path: Path,
        center_timestamp_sec: float,
        output_path: Path,
        work_dir: Path,
    ) -> Path:
        """Extract frames across [t - lead, t + lag] and stitch a labeled filmstrip.

        Layout is a single row (default) or a grid, per `Settings.filmstrip_layout`.
        """
        duration = self.get_duration(video_path)
        timestamps = self.frame_timestamps(center_timestamp_sec, duration)

        resized: list[tuple[float, Image.Image]] = []
        for idx, ts in enumerate(timestamps):
            frame_file = work_dir / f"frame_{center_timestamp_sec:.1f}_{idx}.jpg"
            self.extract_frame(video_path, ts, frame_file)
            with Image.open(frame_file) as raw:
                img = raw.convert("RGB")
            ratio = self.frame_height / img.height
            size = (max(1, int(img.width * ratio)), self.frame_height)
            resized.append((ts, img.resize(size, Image.Resampling.LANCZOS)))

        strip = self._compose(resized)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        strip.save(output_path, format="JPEG", quality=88)
        return output_path

    def _compose(self, frames: list[tuple[float, Image.Image]]) -> Image.Image:
        height = self.frame_height
        if self.layout == "grid":
            cols = min(self.grid_columns, len(frames))
            rows = math.ceil(len(frames) / cols)
            cell_w = max(img.width for _, img in frames)
            canvas = Image.new("RGB", (cols * cell_w, rows * height))
            positions = [((i % cols) * cell_w, (i // cols) * height) for i in range(len(frames))]
        else:
            canvas = Image.new("RGB", (sum(img.width for _, img in frames), height))
            positions = []
            x = 0
            for _, img in frames:
                positions.append((x, 0))
                x += img.width

        draw = ImageDraw.Draw(canvas)
        font = ImageFont.load_default(size=max(12, height // 14))
        for (ts, img), (x, y) in zip(frames, positions, strict=True):
            canvas.paste(img, (x, y))
            label = f"t={ts:.1f}s"
            left, top, right, bottom = draw.textbbox((x + 10, y + 8), label, font=font)
            draw.rectangle([left - 4, top - 3, right + 4, bottom + 3], fill=(0, 0, 0))
            draw.text((x + 10, y + 8), label, fill=(255, 255, 255), font=font)
        return canvas
