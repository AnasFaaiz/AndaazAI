"""Turn a video source (local file or YouTube URL) into a local file path for the pipeline."""

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from andaazai.config import Settings
from andaazai.errors import AndaazError
from andaazai.media.ffmpeg import MediaProcessingError, MediaProcessor

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


class VideoSourceError(AndaazError, ValueError):
    """The video source is not usable (bad URL, too long, download failed, missing file).

    Messages are written for the visitor; raw library text goes in `detail` (logged only).
    """

    code = "video_source"
    hint = "Check the video and try again."


def is_url(source: str | Path) -> bool:
    return str(source).lower().startswith(("http://", "https://"))


def validate_youtube_url(url: str) -> str:
    """Accept only http(s) YouTube hosts so this can never be pointed at internal addresses."""
    parsed = urlparse(url.strip())
    if (
        parsed.scheme not in {"http", "https"}
        or (parsed.hostname or "").lower() not in YOUTUBE_HOSTS
    ):
        raise VideoSourceError(
            "Only YouTube links (youtube.com, youtu.be, Shorts) are supported.",
            code="unsupported_link",
            hint="Paste a youtube.com or youtu.be link, or upload the video file.",
        )
    return url.strip()


def download_error(raw: str) -> VideoSourceError:
    """Classify yt-dlp's message. The raw text is kept as `detail` (logged), never shown."""
    low = raw.lower()
    upload = "Upload the video file instead."
    if "confirm your age" in low or "age-restricted" in low or "age restricted" in low:
        return VideoSourceError(
            "This video is age-restricted, so it cannot be downloaded.",
            code="youtube_age_restricted",
            hint=upload,
            detail=raw,
        )
    if "not a bot" in low or "sign in to confirm" in low:
        return VideoSourceError(
            "YouTube blocked this download from the server.",
            code="youtube_blocked",
            hint=upload,
            detail=raw,
        )
    if any(
        w in low for w in ("private video", "members-only", "members only", "join this channel")
    ):
        return VideoSourceError(
            "This video is private or for members only.",
            code="youtube_private",
            hint="Use a public video, or upload the file.",
            detail=raw,
        )
    if any(
        w in low
        for w in ("video unavailable", "has been removed", "no longer available", "does not exist")
    ):
        return VideoSourceError(
            "This video is unavailable. It may have been removed.",
            code="youtube_unavailable",
            hint="Check the link, or upload the file.",
            detail=raw,
        )
    if "requested format is not available" in low:
        return VideoSourceError(
            "YouTube did not offer a downloadable version of this video.",
            code="youtube_no_format",
            hint=upload,
            detail=raw,
        )
    if any(
        w in low
        for w in ("timed out", "timeout", "connection", "temporary failure", "http error 5")
    ):
        return VideoSourceError(
            "The download was interrupted by a network problem.",
            code="download_network",
            hint="Try again in a moment.",
            retryable=True,
            detail=raw,
        )
    return VideoSourceError(
        "We could not download this video.",
        code="download_failed",
        hint=upload,
        retryable=True,
        detail=raw,
    )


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
        "retries": 3,  # transient network errors: yt-dlp retries before giving up
        "fragment_retries": 3,
        "socket_timeout": 30,
    }
    if settings.yt_dlp_cookies_file and settings.yt_dlp_cookies_file.is_file():
        opts["cookiefile"] = str(settings.yt_dlp_cookies_file)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("is_live"):
                raise VideoSourceError(
                    "Live streams are not supported.",
                    code="live_stream",
                    hint="Wait until the stream ends, or upload a recording.",
                )
            duration = info.get("duration")
            limit_sec = settings.max_video_minutes * 60
            if not duration or duration > limit_sec:
                raise VideoSourceError(
                    f"Video is {'of unknown length' if not duration else f'{duration / 60:.0f} min'}"
                    f"; the limit is {settings.max_video_minutes} min (MAX_VIDEO_MINUTES).",
                    code="video_too_long",
                    hint="Use a shorter video, or trim this one and upload the file.",
                )
            target = dest_dir / f"{info['id']}.mp4"
            if not target.exists():
                ydl.process_ie_result(info, download=True)
    except yt_dlp.utils.DownloadError as exc:
        raise download_error(str(exc)) from exc
    if not target.exists():
        raise VideoSourceError(
            "The download finished but no video file was produced.",
            code="download_failed",
            hint="Try again, or upload the video file instead.",
            retryable=True,
        )
    return target


def check_duration(
    path: Path, settings: Settings, duration_fn: Callable[[Path], float] | None = None
) -> float:
    """Refuse videos longer than MAX_VIDEO_MINUTES (before any billed step) and return the length."""
    measure = duration_fn or MediaProcessor(settings).get_duration
    try:
        duration = measure(path)
    except MediaProcessingError as exc:
        raise VideoSourceError(
            "Could not read this video file. It may be damaged or not a real video.",
            code="unreadable_video",
            hint="Re-export it as a standard MP4 and upload it again.",
            detail=str(exc),
        ) from exc
    if duration > settings.max_video_minutes * 60:
        raise VideoSourceError(
            f"Video is {duration / 60:.0f} min; the limit is {settings.max_video_minutes} min "
            "(MAX_VIDEO_MINUTES). Trim it or raise the limit in .env.",
            code="video_too_long",
            hint="Use a shorter video, or trim this one first.",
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
        raise VideoSourceError(f"Video file not found: {source}", code="file_not_found")
    check_duration(path, settings, duration_fn)
    return path
