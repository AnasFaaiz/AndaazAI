"""One error model for the whole app: what went wrong, in words a visitor can act on.

Two audiences, kept apart on purpose:
- the *visitor* gets `ErrorInfo` (stable `code`, a plain `message`, a `hint`, whether trying again
  can help, and a short `ref`). It never contains file paths, ARNs, ffmpeg stderr or API bodies.
- the *log* gets the full exception plus the same `ref`, so an owner can look the failure up.

`AndaazError` messages are written by us and are safe to show. Put anything raw (a library's own
message, stderr) in `detail`; `classify` logs it and does not return it to the visitor.
"""

import errno
import logging
import socket
import urllib.error
import uuid
from dataclasses import asdict, dataclass

log = logging.getLogger(__name__)

OWNER_HINT = "This is a server setup problem. Please tell the site owner."


@dataclass(frozen=True)
class ErrorInfo:
    code: str
    message: str
    hint: str
    retryable: bool
    ref: str

    def to_dict(self) -> dict:
        return asdict(self)


class AndaazError(Exception):
    """An error whose `message` is safe to show to a visitor."""

    code = "internal_error"
    hint = "Please try again. If it keeps happening, tell the site owner."
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        hint: str | None = None,
        retryable: bool | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if hint is not None:
            self.hint = hint
        if retryable is not None:
            self.retryable = retryable
        self.detail = detail


class ConfigError(AndaazError, ValueError):
    """The server is missing a setting it needs (an API key, a bucket name)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="server_config", hint=OWNER_HINT, retryable=False)


class ModelApiError(AndaazError):
    """The AI provider's API refused or failed a request (status code decides the advice)."""

    def __init__(self, status: int, detail: str = "") -> None:
        if status == 429:
            super().__init__(
                "The AI service is busy or over its usage limit.",
                code="model_quota",
                hint="Wait a minute and try again.",
                retryable=True,
                detail=detail,
            )
        elif status in {400, 401, 403}:
            super().__init__(
                "The AI service rejected the server's request.",
                code="model_config",
                hint=OWNER_HINT,
                retryable=False,
                detail=detail,
            )
        else:
            super().__init__(
                "The AI service is having trouble right now.",
                code="model_unavailable",
                hint="Try again in a few minutes.",
                retryable=True,
                detail=detail,
            )
        self.status = status


class TranscribeError(AndaazError):
    """Speech-to-text failed or took too long."""

    def __init__(self, reason: str, *, timed_out: bool = False) -> None:
        low = reason.lower()
        if timed_out:
            super().__init__(
                "Transcribing the audio took too long.",
                code="transcribe_timeout",
                hint="Try again, or use a shorter video.",
                retryable=True,
                detail=reason,
            )
        elif any(w in low for w in ("audio", "speech", "language", "media format", "codec")):
            super().__init__(
                "We could not find clear speech in this video.",
                code="no_speech",
                hint="Check that the video has an audio track with the cook talking, "
                "then upload it again.",
                retryable=False,
                detail=reason,
            )
        else:
            super().__init__(
                "Transcribing the audio failed.",
                code="transcribe_failed",
                hint="Try again. If it keeps failing, tell the site owner.",
                retryable=True,
                detail=reason,
            )


class InspectionError(AndaazError, RuntimeError):
    """Not a single flagged moment could be inspected."""

    def __init__(self, count: int, first_error: str) -> None:
        super().__init__(
            f"All {count} moment inspections failed.",
            code="inspection_failed",
            hint="Try again. If it keeps happening, tell the site owner.",
            retryable=True,
            detail=first_error,
        )


class JobTimeoutError(AndaazError):
    """A job ran past the allowed time and was stopped."""

    def __init__(self, minutes: int) -> None:
        super().__init__(
            f"This video took longer than {minutes} minutes and was stopped.",
            code="job_timeout",
            hint="Try a shorter video, or try again later.",
            retryable=True,
        )


class JobInterruptedError(AndaazError):
    """The server restarted while the job was running."""

    def __init__(self) -> None:
        super().__init__(
            "The server restarted while this video was being processed.",
            code="job_interrupted",
            hint="Try again. Finished steps are reused, so it will not start from zero.",
            retryable=True,
        )


def new_ref() -> str:
    return uuid.uuid4().hex[:8]


def _info(code: str, message: str, hint: str, retryable: bool, ref: str) -> ErrorInfo:
    return ErrorInfo(code=code, message=message, hint=hint, retryable=retryable, ref=ref)


def classify(exc: BaseException, *, ref: str | None = None) -> ErrorInfo:
    """Turn any exception into visitor-safe `ErrorInfo`, logging the real one under `ref`."""
    # Imported here: these modules import this one for AndaazError.
    from botocore.exceptions import BotoCoreError, ClientError
    from pydantic import ValidationError

    from andaazai.agents.model_client import ModelOutputError
    from andaazai.aws.identity import AwsCredentialsError
    from andaazai.media.ffmpeg import MediaProcessingError

    ref = ref or new_ref()
    log.error("Job error ref=%s: %r", ref, exc, exc_info=exc)

    if isinstance(exc, AndaazError):
        return _info(exc.code, exc.message, exc.hint, exc.retryable, ref)
    if isinstance(exc, MediaProcessingError):
        return _info(
            "ffmpeg_failed",
            "We could not read or process this video file.",
            "Re-export it as a standard MP4 (H.264) and upload it again.",
            False,
            ref,
        )
    if isinstance(exc, (ModelOutputError, ValidationError)):
        return _info(
            "model_output",
            "The AI returned an answer we could not read.",
            "This is usually temporary. Please try again.",
            True,
            ref,
        )
    if isinstance(exc, AwsCredentialsError):
        return _info("aws_credentials", "The server cannot reach AWS.", OWNER_HINT, False, ref)
    if isinstance(exc, ClientError):
        aws_code = str(exc.response.get("Error", {}).get("Code", ""))
        if aws_code in {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation"}:
            return _info(
                "aws_access_denied", "The server is not allowed to use AWS.", OWNER_HINT, False, ref
            )
        if aws_code in {"ExpiredToken", "InvalidClientTokenId", "UnrecognizedClientException"}:
            return _info("aws_credentials", "The server cannot reach AWS.", OWNER_HINT, False, ref)
        if aws_code in {"NoSuchBucket", "NoSuchKey", "NotFound"}:
            return _info(
                "aws_config",
                "A storage location the server needs is missing.",
                OWNER_HINT,
                False,
                ref,
            )
        if "Throttl" in aws_code or aws_code in {"SlowDown", "RequestLimitExceeded"}:
            return _info(
                "aws_throttled",
                "AWS is asking us to slow down.",
                "Wait a minute and try again.",
                True,
                ref,
            )
        return _info(
            "aws_error",
            "An AWS service call failed.",
            "Try again. If it keeps failing, tell the site owner.",
            True,
            ref,
        )
    if isinstance(
        exc, (BotoCoreError, urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError)
    ):
        return _info(
            "network_error",
            "A network connection failed.",
            "Check your connection and try again.",
            True,
            ref,
        )
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return _info("disk_full", "The server is out of disk space.", OWNER_HINT, False, ref)
    return _info(
        "internal_error",
        "Something went wrong on our side.",
        f"Please try again. If it keeps happening, tell the site owner and quote ref {ref}.",
        True,
        ref,
    )
