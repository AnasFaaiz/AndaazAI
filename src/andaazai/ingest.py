"""Turn a video source (local file or YouTube URL) into a local file path for the pipeline."""

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from andaazai.config import Settings
from andaazai.media.ffmpeg import MediaProcessingError, MediaProcessor

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


class VideoSourceError(ValueError):
    """The video source is not usable (bad URL, too long, download failed, missing file)."""


def is_url(source: str | Path) -> bool:
    return str(source).lower().startswith(("http://", "https://"))


def validate_youtube_url(url: str) -> str:
    """Accept only http(s) YouTube hosts so this can never be pointed at internal addresses."""
    parsed = urlparse(url.strip())
    if (
        parsed.scheme not in {"http", "https"}
        or (parsed.hostname or "").lower() not in YOUTUBE_HOSTS
    ):
        raise VideoSourceError("Only YouTube links (youtube.com, youtu.be, Shorts) are supported.")
    return url.strip()


def download_youtube(url: str, dest_dir: Path, settings: Settings) -> Path:
    """Download a single YouTube video at <=720p as mp4 into dest_dir (cached by video id)."""
    try:
        import yt_dlp  # lazy: only needed for URLs
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise VideoSourceError("yt-dlp is not installed (pip install yt-dlp).") from exc

    dest_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        # Prefer <=720p mp4, but never fail just because YouTube hides those formats
        # (restricted clients, missing JS runtime): fall back to whatever is best.
        "format": (
            "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]"
            "/bv*[height<=720]+ba/b[height<=720]/bv*+ba/b"
        ),
        "format_sort": ["res:720"],
        "merge_output_format": "mp4",
        "outtmpl": str(dest_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if settings.yt_dlp_cookies_file and settings.yt_dlp_cookies_file.is_file():
        opts["cookiefile"] = str(settings.yt_dlp_cookies_file)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("is_live"):
                raise VideoSourceError("Live streams are not supported.")
            duration = info.get("duration")
            limit_sec = settings.max_video_minutes * 60
            if not duration or duration > limit_sec:
                raise VideoSourceError(
                    f"Video is {'of unknown length' if not duration else f'{duration / 60:.0f} min'}"
                    f"; the limit is {settings.max_video_minutes} min (MAX_VIDEO_MINUTES)."
                )
            target = dest_dir / f"{info['id']}.mp4"
            if not target.exists():
                ydl.process_ie_result(info, download=True)
    except yt_dlp.utils.DownloadError as exc:
        msg = str(exc)
        if "confirm you’re not a bot" in msg or "confirm you're not a bot" in msg:
            raise VideoSourceError(
                "YouTube blocked this download from the server. "
                "Please upload the video file directly, or configure YT_DLP_COOKIES_FILE."
            ) from exc
        raise VideoSourceError(f"Could not download the video: {exc}") from exc
    if not target.exists():
        raise VideoSourceError("Download finished but no mp4 file was produced.")
    return target


def check_duration(
    path: Path, settings: Settings, duration_fn: Callable[[Path], float] | None = None
) -> float:
    """Refuse videos longer than MAX_VIDEO_MINUTES (before any billed step) and return the length."""
    measure = duration_fn or MediaProcessor(settings).get_duration
    try:
        duration = measure(path)
    except MediaProcessingError as exc:
        raise VideoSourceError(f"Could not read this video file: {exc}") from exc
    if duration > settings.max_video_minutes * 60:
        raise VideoSourceError(
            f"Video is {duration / 60:.0f} min; the limit is {settings.max_video_minutes} min "
            "(MAX_VIDEO_MINUTES). Trim it or raise the limit in .env."
        )
    return duration


def resolve_video(
    source: str | Path,
    work_dir: Path,
    settings: Settings,
    *,
    downloader: Callable[[str, Path, Settings], Path] = download_youtube,
    duration_fn: Callable[[Path], float] | None = None,
) -> Path:
    """Return a local video path: files are length-checked, YouTube URLs are downloaded."""
    if is_url(source):
        return downloader(validate_youtube_url(str(source)), work_dir, settings)
    path = Path(source)
    if not path.is_file():
        raise VideoSourceError(f"Video file not found: {source}")
    check_duration(path, settings, duration_fn)
    return path
