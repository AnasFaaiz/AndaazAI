"""Tests for ffmpeg helpers: duration clamping, error surfacing and filmstrip layout."""

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from andaazai.config import Settings
from andaazai.media.ffmpeg import MediaProcessingError, MediaProcessor

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)


def make_processor(**overrides: object) -> MediaProcessor:
    return MediaProcessor(Settings(_env_file=None, **overrides))


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("media") / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=6:size=320x180:rate=10",
            "-pix_fmt", "yuv420p", str(path),
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return path


def test_frame_timestamps_inside_video_are_unchanged() -> None:
    ts = make_processor().frame_timestamps(center_timestamp_sec=10.0, duration_sec=120.0)
    assert ts == pytest.approx([7.0, 9.0, 11.0, 13.0, 15.0])


def test_frame_timestamps_clamp_near_end_and_stay_spread_out() -> None:
    ts = make_processor().frame_timestamps(center_timestamp_sec=118.0, duration_sec=120.0)
    assert len(ts) == 5
    assert max(ts) == pytest.approx(119.9)
    assert ts == sorted(ts) and len(set(ts)) == 5


def test_frame_timestamps_clamp_at_start_and_short_videos() -> None:
    proc = make_processor()
    assert proc.frame_timestamps(1.0, 120.0)[0] == 0.0
    short = proc.frame_timestamps(center_timestamp_sec=50.0, duration_sec=4.0)
    assert all(0.0 <= t <= 3.9 for t in short)


@needs_ffmpeg
def test_get_duration(sample_video: Path) -> None:
    assert make_processor().get_duration(sample_video) == pytest.approx(6.0, abs=0.3)


@needs_ffmpeg
def test_errors_include_ffmpeg_stderr(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.mp4"
    with pytest.raises(MediaProcessingError, match="No such file"):
        make_processor().extract_frame(missing, 1.0, tmp_path / "out.jpg")


def test_missing_binary_gives_clear_error(tmp_path: Path) -> None:
    proc = make_processor(ffprobe_bin="definitely-not-a-real-binary")
    with pytest.raises(MediaProcessingError, match="was not found"):
        proc.get_duration(tmp_path / "x.mp4")


@needs_ffmpeg
def test_row_filmstrip_near_end_does_not_crash(sample_video: Path, tmp_path: Path) -> None:
    out = make_processor().build_filmstrip(sample_video, 5.8, tmp_path / "row.jpg", tmp_path)
    with Image.open(out) as img:
        assert img.height == 240
        assert img.width >= 5 * 400  # five 16:9 frames at 240px tall


@needs_ffmpeg
def test_grid_filmstrip_layout(sample_video: Path, tmp_path: Path) -> None:
    proc = make_processor(filmstrip_layout="grid", filmstrip_grid_columns=3)
    out = proc.build_filmstrip(sample_video, 3.0, tmp_path / "grid.jpg", tmp_path)
    with Image.open(out) as img:
        assert img.height == 2 * 240  # 5 frames in 3 columns -> 2 rows
        assert img.width < 5 * 400


@needs_ffmpeg
def test_clamp_timestamp(sample_video: Path) -> None:
    proc = make_processor()
    assert proc.clamp_timestamp(sample_video, -3.0) == 0.0
    assert proc.clamp_timestamp(sample_video, 2.0) == 2.0
    assert proc.clamp_timestamp(sample_video, 999.0) == pytest.approx(5.9, abs=0.3)
