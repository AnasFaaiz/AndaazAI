"""Web app + video intake: offline (dry-run pipeline, mocked downloads, no AWS, no network)."""

import http.client
import json
import threading
import time
from pathlib import Path

import pytest

from andaazai.config import Settings
from andaazai.ingest import VideoSourceError, resolve_video, validate_youtube_url
from andaazai.web.server import AppState, create_server, parse_range, safe_filename

# --- ingest ---


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abc",
        "https://youtu.be/abc",
        "https://www.youtube.com/shorts/abc",
        "http://m.youtube.com/watch?v=abc",
    ],
)
def test_youtube_urls_are_accepted(url: str) -> None:
    assert validate_youtube_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/x",
        "http://169.254.169.254/latest/meta-data",
        "https://youtube.com.evil.example/watch",
        "https://evil.example/?u=youtube.com",
        "file:///etc/passwd",
        "ftp://youtube.com/x",
    ],
)
def test_other_urls_are_refused(url: str) -> None:
    with pytest.raises(VideoSourceError):
        validate_youtube_url(url)


def test_resolve_video_downloads_urls_and_passes_files(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None)
    calls = []

    def fake_dl(url: str, dest: Path, settings: Settings) -> Path:
        calls.append(url)
        return dest / "x.mp4"

    assert resolve_video("https://youtu.be/abc", tmp_path, cfg, downloader=fake_dl) == (
        tmp_path / "x.mp4"
    )
    assert calls == ["https://youtu.be/abc"]
    local = tmp_path / "v.mp4"
    local.write_bytes(b"x")
    assert (
        resolve_video(str(local), tmp_path, cfg, downloader=fake_dl, duration_fn=lambda p: 30.0)
        == local
    )
    with pytest.raises(VideoSourceError, match="the limit is 15 min"):
        resolve_video(str(local), tmp_path, cfg, downloader=fake_dl, duration_fn=lambda p: 2700.0)
    with pytest.raises(VideoSourceError, match="not found"):
        resolve_video(str(tmp_path / "missing.mp4"), tmp_path, cfg)
    with pytest.raises(VideoSourceError):
        resolve_video("https://evil.example/v.mp4", tmp_path, cfg, downloader=fake_dl)


# --- helpers ---


def test_safe_filename() -> None:
    assert safe_filename("../../etc/My Halwa (1).MP4") == "My_Halwa__1_.mp4"
    assert safe_filename("notes.txt") is None
    assert safe_filename("C:\\x\\clip.mov") == "clip.mov"


def test_parse_range() -> None:
    assert parse_range("bytes=0-9", 100) == (0, 9)
    assert parse_range("bytes=90-", 100) == (90, 99)
    assert parse_range("bytes=-10", 100) == (90, 99)
    assert parse_range("bytes=50-500", 100) == (50, 99)
    assert parse_range("bytes=200-300", 100) is None
    assert parse_range("garbage", 100) is None


# --- server ---


@pytest.fixture
def app(tmp_path: Path):
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work", max_upload_mb=1)
    server, state = create_server(cfg, port=0, dry_run=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], state
    server.shutdown()
    server.server_close()


def call(port: int, method: str, path: str, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        conn.request(method, path, body=body, headers=headers or {})
    except (BrokenPipeError, ConnectionResetError):
        pass  # server answered early (e.g. 413) and closed while we were still sending
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, dict(resp.getheaders()), data


def wait_done(port: int, job_id: str) -> dict:
    for _ in range(100):
        _, _, data = call(port, "GET", f"/api/jobs/{job_id}")
        job = json.loads(data)
        if job["status"] in {"done", "error"}:
            return job
        time.sleep(0.2)
    raise AssertionError("job did not finish")


def test_home_and_config(app) -> None:
    port, _ = app
    status, _, body = call(port, "GET", "/")
    assert status == 200 and b"AndaazAI" in body
    cfg = json.loads(call(port, "GET", "/api/config")[2])
    assert cfg["dry_run"] is True and cfg["max_upload_mb"] == 1
    assert "allow_real" not in cfg


def test_upload_runs_dry_job_and_serves_recipe_with_ranges(app, sample_video: Path) -> None:
    port, _ = app
    status, _, data = call(
        port,
        "POST",
        "/api/process?dish=Gajar+ka+Halwa&filename=clip.mp4",
        body=sample_video.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert status == 202, data
    job_id = json.loads(data)["job_id"]
    assert wait_done(port, job_id)["status"] == "done"

    status, _, page = call(port, "GET", f"/w/{job_id}/recipe.html")
    assert status == 200 and b"DRY RUN" in page and b"<video" in page
    assert b"/uploads/" in page or b"../uploads/" in page

    listed = json.loads(call(port, "GET", "/api/recipes")[2])
    assert any(r["job_id"] == job_id for r in listed)

    upload = next((app[1].work_dir / "uploads").iterdir())
    status, headers, chunk = call(
        port, "GET", f"/w/uploads/{upload.name}", headers={"Range": "bytes=0-99"}
    )
    assert status == 206 and len(chunk) == 100
    assert headers["Content-Range"].startswith("bytes 0-99/")
    assert call(port, "GET", f"/w/uploads/{upload.name}", headers={"Range": "bytes=-"})[0] == 416


def test_url_job_uses_resolver(app, sample_video: Path) -> None:
    port, state = app
    state.resolver = lambda url, dest, settings: sample_video
    body = json.dumps({"url": "https://youtu.be/abc", "dish": "Halwa"})
    status, _, data = call(
        port, "POST", "/api/process-url", body=body, headers={"Content-Type": "application/json"}
    )
    assert status == 202, data
    assert wait_done(port, json.loads(data)["job_id"])["status"] == "done"


def test_bad_url_and_non_youtube_refused(app) -> None:
    port, _ = app
    for url in ("http://169.254.169.254/x", "https://evil.example/a"):
        body = json.dumps({"url": url, "dish": "Halwa"})
        status, _, _ = call(port, "POST", "/api/process-url", body=body)
        assert status == 400


def test_dish_name_is_optional(app, sample_video: Path) -> None:
    port, state = app
    seen: list[str] = []

    def fake_pipeline(video, dish, settings, *, dry_run, job_id, on_progress):
        seen.append(dish)

    state.pipeline_fn = fake_pipeline
    state.resolver = lambda url, dest, settings: sample_video
    body = json.dumps({"url": "https://youtu.be/abc"})
    status, _, data = call(port, "POST", "/api/process-url", body=body)
    assert status == 202, data
    assert wait_done(port, json.loads(data)["job_id"])["status"] == "done"
    assert seen == [""]
    long_name = "x" * 101
    status, _, _ = call(
        port,
        "POST",
        "/api/process-url",
        body=json.dumps({"url": "https://youtu.be/a", "dish": long_name}),
    )
    assert status == 400


def test_jobs_are_live_unless_server_is_in_demo_mode(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")
    flags: list[bool] = []

    def spy(video, dish, settings, *, dry_run, job_id, on_progress):
        flags.append(dry_run)

    for demo in (False, True):
        state = AppState(cfg, dry_run=demo, pipeline_fn=spy)
        job_id = state.start_job(tmp_path / "v.mp4", "Halwa")
        for _ in range(50):
            job = state.job(job_id)
            if job and job["status"] == "done":
                break
            time.sleep(0.05)
    assert flags == [False, True]


def test_upload_limits_and_validation(app) -> None:
    port, _ = app
    big = b"0" * (1024 * 1024 + 1)
    assert call(port, "POST", "/api/process?dish=H&filename=a.mp4", body=big)[0] == 413
    assert call(port, "POST", "/api/process?dish=H&filename=a.txt", body=b"x")[0] == 400
    assert call(port, "POST", "/api/process?filename=a.mp4", body=b"x")[0] == 400  # not a video


def test_only_one_job_at_a_time(app) -> None:
    port, state = app
    release = threading.Event()
    state.pipeline_fn = lambda *a, **k: release.wait(10)
    state.resolver = lambda url, dest, settings: Path("v.mp4")
    body = json.dumps({"url": "https://youtu.be/abc", "dish": "Halwa"})
    assert call(port, "POST", "/api/process-url", body=body)[0] == 202
    assert call(port, "POST", "/api/process-url", body=body)[0] == 409
    release.set()


def test_path_traversal_and_foreign_hosts_are_blocked(app) -> None:
    port, state = app
    (state.work_dir.parent / "secret.txt").write_text("secret")
    assert call(port, "GET", "/w/../secret.txt")[0] == 404
    assert call(port, "GET", "/w/%2e%2e/secret.txt")[0] == 404
    assert call(port, "GET", "/w/")[0] == 404
    assert call(port, "GET", "/", headers={"Host": "evil.example"})[0] == 421
    status, _, _ = call(
        port,
        "POST",
        "/api/process-url",
        body=json.dumps({"url": "https://youtu.be/a", "dish": "H"}),
        headers={"Origin": "https://evil.example"},
    )
    assert status == 403


def test_state_job_failure_is_reported(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")

    def boom(*a, **k):
        raise RuntimeError("kaboom")

    state = AppState(cfg, pipeline_fn=boom)
    job_id = state.start_job(tmp_path / "v.mp4", "Halwa")
    for _ in range(50):
        job = state.job(job_id)
        if job and job["status"] == "error":
            break
        time.sleep(0.1)
    assert job and job["status"] == "error"
    assert job["error"]["code"] == "internal_error" and job["error"]["ref"]
    assert "kaboom" not in json.dumps(job)  # the raw message stays in the log


# --- homepage, progress, navigation ---


def test_pipeline_reports_progress_in_order(sample_video: Path, tmp_path: Path) -> None:
    from andaazai.pipeline import run_pipeline

    events: list[tuple[str, float | None]] = []
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")
    result = run_pipeline(
        sample_video,
        "Halwa",
        cfg,
        dry_run=True,
        on_progress=lambda stage, fraction=None: events.append((stage, fraction)),
    )
    stages = [s for s, f in events if f is None]
    assert stages == ["transcribing", "inspecting", "building"]
    fractions = [f for s, f in events if s == "inspecting" and f is not None]
    assert fractions and fractions[-1] == 1.0 and fractions == sorted(fractions)
    assert (result.local_recipe_path.parent / "transcript.json").exists()


def test_job_status_exposes_the_stage(app) -> None:
    port, state = app
    release = threading.Event()

    def slow(video, dish, settings, *, dry_run, job_id, on_progress):
        on_progress("inspecting")
        release.wait(10)

    state.pipeline_fn = slow
    state.resolver = lambda url, dest, settings: Path("v.mp4")
    body = json.dumps({"url": "https://youtu.be/abc", "dish": "Halwa"})
    job_id = json.loads(call(port, "POST", "/api/process-url", body=body)[2])["job_id"]
    for _ in range(50):
        job = json.loads(call(port, "GET", f"/api/jobs/{job_id}")[2])
        if job["stage"] == "inspecting":
            break
        time.sleep(0.1)
    assert job["status"] == "running" and job["stage"] == "inspecting"
    release.set()
    assert wait_done(port, job_id)["status"] == "done"


def test_homepage_has_the_demo_sections(app) -> None:
    port, _ = app
    html = call(port, "GET", "/")[2].decode("utf-8")
    for needle in (
        "beginner-proof recipes",
        "YouTube URL",
        "Upload video",
        'id="drop"',
        "Generate recipe",
        "(optional)",
        "How AndaazAI works",
        "Audio first",
        "Flag vague cues",
        "Look only there",
        "Beginner-proof recipe",
        "Recent recipes",
        'aria-live="polite"',
    ):
        assert needle in html, needle
    assert 'id="dry"' not in html and "Dry run (free" not in html
    assert "<script src" not in html and 'href="http' not in html  # nothing loaded from outside


def test_recipe_list_has_counts_thumbnail_and_dry_run_flag(app) -> None:
    port, state = app
    job = state.work_dir / "job1"
    job.mkdir()
    (job / "recipe.json").write_text(
        json.dumps(
            {
                "dish_name": "[dry-run] Halwa",
                "ingredients": [{}, {}],
                "steps": [{}, {}, {}],
            }
        ),
        encoding="utf-8",
    )
    (job / "step2_before.jpg").write_bytes(b"x")
    (job / "step1_before.jpg").write_bytes(b"x")
    (state.work_dir / "broken").mkdir()
    (state.work_dir / "broken" / "recipe.json").write_text("{not json", encoding="utf-8")
    items = json.loads(call(port, "GET", "/api/recipes")[2])
    assert len(items) == 1
    item = items[0]
    assert (item["steps"], item["ingredients"]) == (3, 2)
    assert item["dry_run"] is True and item["thumb"] == "step1_before.jpg"


def test_served_recipe_gets_back_link_but_file_on_disk_does_not(app) -> None:
    port, state = app
    job = state.work_dir / "job1"
    job.mkdir()
    page = "<!DOCTYPE html><html><body><main>Halwa</main></body></html>"
    (job / "recipe.html").write_text(page, encoding="utf-8")
    status, _, body = call(port, "GET", "/w/job1/recipe.html")
    served = body.decode("utf-8")
    assert status == 200 and "\u2190 All recipes" in served and 'href="/"' in served
    assert "<main>Halwa</main>" in served
    assert (job / "recipe.html").read_text(encoding="utf-8") == page


def test_blank_dish_tells_the_model_to_infer_it(sample_video: Path, tmp_path: Path) -> None:
    from andaazai.agents.prompts import DISH_NOT_GIVEN
    from andaazai.fakes import FakeModelClient
    from andaazai.pipeline import run_pipeline

    class Spy(FakeModelClient):
        def __init__(self, duration_sec: float) -> None:
            super().__init__(duration_sec)
            self.prompts: list[str] = []

        def structured(self, model_cls, system_prompt, prompt):
            self.prompts.append(prompt)
            return super().structured(model_cls, system_prompt, prompt)

    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work")
    spy = Spy(duration_sec=6.0)
    run_pipeline(sample_video, "  ", cfg, dry_run=True, model=spy)
    assert spy.prompts and all(f"Dish name: {DISH_NOT_GIVEN}" in p for p in spy.prompts)


def test_overlong_upload_is_refused_and_deleted(app) -> None:
    port, state = app
    state.duration_fn = lambda path: 45 * 60.0
    status, _, data = call(port, "POST", "/api/process?dish=H&filename=long.mp4", body=b"x" * 100)
    assert status == 400 and "45 min" in json.loads(data)["error"]
    assert not list((state.work_dir / "uploads").glob("*"))


def test_unreadable_upload_is_refused(app) -> None:
    port, _ = app
    status, _, data = call(port, "POST", "/api/process?dish=H&filename=a.mp4", body=b"not a video")
    assert status == 400 and "Could not read" in json.loads(data)["error"]


def test_dish_less_upload_starts_a_job(app, sample_video: Path) -> None:
    port, _ = app
    status, _, data = call(
        port, "POST", "/api/process?filename=a.mp4", body=sample_video.read_bytes()
    )
    assert status == 202, data
    assert wait_done(port, json.loads(data)["job_id"])["status"] == "done"


# --- access gate, rate limit, health --------------------------------------------------------


def make_gated_app(tmp_path: Path, **overrides):
    cfg = Settings(_env_file=None, local_work_dir=tmp_path / "work", **overrides)
    server, state = create_server(cfg, port=0, dry_run=True)
    state.pipeline_fn = lambda *a, **k: None
    state.resolver = lambda url, dest, settings: Path("v.mp4")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, state


def test_health_is_always_open_and_gate_blocks_the_rest(tmp_path: Path) -> None:
    server, _ = make_gated_app(tmp_path, access_token="s3cret")
    port = server.server_address[1]
    try:
        assert call(port, "GET", "/api/health")[0] == 200
        status, _, body = call(port, "GET", "/")
        assert status == 200 and b"access token" in body.lower()
        assert call(port, "GET", "/api/recipes")[0] == 401
        post = json.dumps({"url": "https://youtu.be/a", "dish": "H"})
        assert call(port, "POST", "/api/process-url", body=post)[0] == 401
    finally:
        server.shutdown()


def test_login_sets_cookie_and_bearer_works(tmp_path: Path) -> None:
    server, _ = make_gated_app(tmp_path, access_token="s3cret")
    port = server.server_address[1]
    try:
        assert call(port, "POST", "/api/login", body=json.dumps({"token": "nope"}))[0] == 401
        status, headers, _ = call(port, "POST", "/api/login", body=json.dumps({"token": "s3cret"}))
        assert status == 200
        cookie = headers["Set-Cookie"].split(";")[0]
        assert "s3cret" not in cookie  # only a derived value is stored
        assert "HttpOnly" in headers["Set-Cookie"]
        assert call(port, "GET", "/api/recipes", headers={"Cookie": cookie})[0] == 200
        auth = {"Authorization": "Bearer s3cret"}
        assert call(port, "GET", "/api/recipes", headers=auth)[0] == 200
    finally:
        server.shutdown()


def test_rate_limit_returns_429_with_retry_after(tmp_path: Path) -> None:
    server, state = make_gated_app(tmp_path, rate_limit_jobs_per_hour=1)
    port = server.server_address[1]
    body = json.dumps({"url": "https://youtu.be/a", "dish": "H"})
    try:
        assert call(port, "POST", "/api/process-url", body=body)[0] == 202
        for _ in range(50):  # wait for the job so the next refusal is the limiter, not "busy"
            if state.active is None:
                break
            time.sleep(0.1)
        status, headers, _ = call(port, "POST", "/api/process-url", body=body)
        assert status == 429 and int(headers["Retry-After"]) > 0
    finally:
        server.shutdown()


def test_rate_limiter_window_and_off_switch() -> None:
    from andaazai.web.security import RateLimiter

    limiter = RateLimiter(2, window_sec=0.2)
    limiter.record("a")
    limiter.record("a")
    assert limiter.retry_after("a") > 0 and limiter.retry_after("b") == 0
    time.sleep(0.25)
    assert limiter.retry_after("a") == 0
    off = RateLimiter(0)
    off.record("a")
    assert off.retry_after("a") == 0
