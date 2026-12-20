"""Error model, sanitized job errors, persistence, retry, watchdog and clean 500s."""

import errno
import json
import threading
import time
import urllib.error
from pathlib import Path

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from test_web import call

from andaazai.agents.model_client import ModelOutputError
from andaazai.aws.identity import AwsCredentialsError
from andaazai.config import Settings
from andaazai.errors import (
    JobTimeoutError,
    ModelApiError,
    TranscribeError,
    classify,
)
from andaazai.ingest import VideoSourceError, download_error
from andaazai.media.ffmpeg import MediaProcessingError
from andaazai.web.server import AppState, RetryNotPossible, create_server


def aws_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "arn:aws:iam::123:user/secret"}}, "Op")


@pytest.mark.parametrize(
    ("exc", "code", "retryable"),
    [
        (MediaProcessingError("ffmpeg failed: /srv/secret/path.mp4"), "ffmpeg_failed", False),
        (ModelOutputError("bad json"), "model_output", True),
        (AwsCredentialsError("token for arn:aws:iam::1:user/x"), "aws_credentials", False),
        (aws_error("AccessDenied"), "aws_access_denied", False),
        (aws_error("ThrottlingException"), "aws_throttled", True),
        (aws_error("NoSuchBucket"), "aws_config", False),
        (aws_error("Weird"), "aws_error", True),
        (EndpointConnectionError(endpoint_url="https://x"), "network_error", True),
        (urllib.error.URLError("dns"), "network_error", True),
        (TimeoutError("t"), "network_error", True),
        (OSError(errno.ENOSPC, "No space left on device"), "disk_full", False),
        (ModelApiError(429), "model_quota", True),
        (ModelApiError(403), "model_config", False),
        (ModelApiError(502), "model_unavailable", True),
        (TranscribeError("no audio stream found"), "no_speech", False),
        (TranscribeError("something odd"), "transcribe_failed", True),
        (TranscribeError("stuck", timed_out=True), "transcribe_timeout", True),
        (JobTimeoutError(60), "job_timeout", True),
        (RuntimeError("kaboom /home/me/.env"), "internal_error", True),
    ],
)
def test_classify_maps_errors_without_leaking_internals(exc, code, retryable) -> None:
    info = classify(exc, ref="abc12345")
    assert (info.code, info.retryable, info.ref) == (code, retryable, "abc12345")
    shown = json.dumps(info.to_dict())
    for secret in ("arn:aws", "/srv/secret", "/home/me", "kaboom", "bad json"):
        assert secret not in shown
    assert info.message and info.hint


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("ERROR: Sign in to confirm you’re not a bot", "youtube_blocked"),
        ("ERROR: Private video. Sign in if you've been granted access", "youtube_private"),
        ("ERROR: Sign in to confirm your age", "youtube_age_restricted"),
        ("ERROR: Video unavailable", "youtube_unavailable"),
        ("ERROR: Requested format is not available", "youtube_no_format"),
        ("ERROR: The read operation timed out", "download_network"),
        ("ERROR: something new", "download_failed"),
    ],
)
def test_download_errors_are_classified_and_raw_text_is_kept_for_logs(raw, code) -> None:
    err = download_error(raw)
    assert isinstance(err, VideoSourceError) and err.code == code
    assert raw not in err.message and raw == err.detail


def wait_for(state: AppState, job_id: str, status: str) -> dict:
    for _ in range(100):
        job = state.job(job_id)
        if job and job["status"] == status:
            return job
        time.sleep(0.05)
    raise AssertionError(f"job never reached {status}: {state.job(job_id)}")


def make_state(tmp_path: Path, **kw) -> AppState:
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work", **kw.pop("cfg", {}))
    return AppState(cfg, **kw)


def test_status_survives_a_restart_and_interrupted_jobs_are_marked(tmp_path: Path) -> None:
    state = make_state(tmp_path, pipeline_fn=lambda *a, **k: None)
    done_id = state.start_job(tmp_path / "v.mp4", "Halwa")
    wait_for(state, done_id, "done")

    # a job that was mid-flight when the process died
    dead = state.work_dir / "andaazai-0123456789"
    dead.mkdir()
    (dead / "status.json").write_text(
        json.dumps({"job_id": dead.name, "status": "running", "error": None}), encoding="utf-8"
    )

    fresh = make_state(tmp_path, pipeline_fn=lambda *a, **k: None)  # "restart"
    assert fresh.job(done_id)["status"] == "done"
    interrupted = fresh.job(dead.name)
    assert interrupted["status"] == "error" and interrupted["error"]["code"] == "job_interrupted"
    assert interrupted["error"]["retryable"] is True
    assert "source" not in fresh.job(done_id)
    assert fresh.job("../../etc/passwd") is None


def test_retry_reuses_saved_stages_and_same_folder(tmp_path: Path) -> None:
    calls: list[dict] = []

    def flaky(video, dish, settings, **kw):
        calls.append(kw)
        if len(calls) == 1:
            (settings.local_work_dir / kw["job_id"] / "transcript.json").write_text(
                json.dumps({"language": "hi-IN", "segments": []}), encoding="utf-8"
            )
            raise TimeoutError("network down")

    state = make_state(tmp_path, pipeline_fn=flaky)
    video = state.work_dir / "uploads" / "a_v.mp4"
    video.parent.mkdir()
    video.write_bytes(b"x")
    job_id = state.start_job(video, "Halwa")
    failed = wait_for(state, job_id, "error")
    assert failed["error"]["code"] == "network_error" and failed["error"]["retryable"]

    assert state.retry_job(job_id) == job_id
    wait_for(state, job_id, "done")
    assert calls[0].get("transcript") is None
    assert calls[1]["job_id"] == job_id and "transcript" in calls[1]  # resume state passed


def test_retry_refuses_unknown_running_or_missing_video(tmp_path: Path) -> None:
    release = threading.Event()
    state = make_state(tmp_path, pipeline_fn=lambda *a, **k: release.wait(5))
    with pytest.raises(RetryNotPossible):
        state.retry_job("andaazai-ffffffffff")
    video = state.work_dir / "uploads" / "v.mp4"
    video.parent.mkdir()
    video.write_bytes(b"x")
    job_id = state.start_job(video, "")
    with pytest.raises(RetryNotPossible):  # still running, not failed
        state.retry_job(job_id)
    release.set()
    wait_for(state, job_id, "done")


def test_watchdog_frees_the_slot_and_late_results_do_not_undo_it(tmp_path: Path) -> None:
    release = threading.Event()
    state = make_state(
        tmp_path, pipeline_fn=lambda *a, **k: release.wait(5), cfg={"job_timeout_minutes": 1}
    )
    job_id = state.start_job(tmp_path / "v.mp4", "")
    state._watchdog(job_id)  # what the timer does after job_timeout_minutes
    job = state.job(job_id)
    assert job["status"] == "error" and job["error"]["code"] == "job_timeout"
    assert state.active is None  # a new video can start
    release.set()
    time.sleep(0.2)
    assert state.job(job_id)["status"] == "error"  # the late "done" was ignored


@pytest.fixture
def server(tmp_path: Path):
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work", max_upload_mb=1)
    srv, state = create_server(cfg, port=0, dry_run=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], state
    srv.shutdown()
    srv.server_close()


def test_unexpected_bug_becomes_a_clean_500_with_a_reference(server) -> None:
    port, state = server
    state.recipes = lambda *a, **k: 1 / 0
    status, _, body = call(port, "GET", "/api/recipes")
    data = json.loads(body)
    assert status == 500 and data["code"] == "internal_error" and data["ref"]
    assert "division" not in body.decode()


def test_refused_video_returns_message_hint_and_code(server) -> None:
    port, _ = server
    status, _, body = call(
        port, "POST", "/api/process-url", body=json.dumps({"url": "https://evil.example/x"})
    )
    data = json.loads(body)
    assert status == 400 and data["code"] == "unsupported_link" and data["hint"]


def test_retry_endpoint_unknown_job_is_422(server) -> None:
    port, _ = server
    assert call(port, "POST", "/api/jobs/andaazai-aaaaaaaaaa/retry", body="{}")[0] == 422


def test_full_disk_refuses_new_jobs_with_507(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work", min_free_disk_mb=10**9)
    srv, _ = create_server(cfg, port=0, dry_run=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        status, _, body = call(
            srv.server_address[1],
            "POST",
            "/api/process-url",
            body=json.dumps({"url": "https://youtu.be/abc"}),
        )
        assert status == 507 and json.loads(body)["code"] == "disk_full"
    finally:
        srv.shutdown()
        srv.server_close()


def test_cli_error_text_is_plain_and_offers_resume() -> None:
    from andaazai.cli import cli_error_text

    text = cli_error_text(TranscribeError("stuck", timed_out=True), "andaazai-0123456789")
    assert "Error:" in text and "What to do:" in text and "--resume" in text
    assert "ref " in text


def test_partial_inspection_failure_adds_a_recipe_warning() -> None:
    from andaazai.agents.stages import uninspected_warning

    assert "2 of 8 key moments could not be inspected" in uninspected_warning(2, 8)
