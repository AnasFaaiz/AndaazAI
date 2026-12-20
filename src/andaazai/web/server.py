"""Local web app for AndaazAI (stdlib only): upload a video or paste a YouTube URL.

Safety rules baked in:
- binds to loopback by default and rejects requests whose Host/Origin is not the local server
  (blocks DNS-rebinding and cross-site POSTs that could start a billed job);
- every job is a real, billed run unless the server was started with --dry-run (demo mode), and
  `serve` asks you to confirm the AWS account at startup, like `process` does;
- one job at a time; uploads are size-capped and streamed to disk; files are only served from
  inside the work folder.
"""

import json
import logging
import mimetypes
import re
import threading
import uuid
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from andaazai.config import Settings
from andaazai.ingest import (
    VideoSourceError,
    check_duration,
    is_url,
    resolve_video,
    validate_youtube_url,
)
from andaazai.pipeline import PipelineResult, run_pipeline
from andaazai.web.page import HOME_HTML, HOME_NAV, LOGIN_HTML
from andaazai.web.security import (
    COOKIE_MAX_AGE,
    COOKIE_NAME,
    RateLimiter,
    auth_cookie_value,
    bearer_matches,
    cookie_matches,
    token_matches,
)

log = logging.getLogger(__name__)

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
LOOPBACK = {"127.0.0.1", "localhost", "[::1]", "::1"}
CHUNK = 1 << 20


class JobBusy(RuntimeError):
    """Another job is already running."""


class AppState:
    """Shared state: settings, the job table, and the single-job lock."""

    def __init__(
        self,
        settings: Settings,
        *,
        dry_run: bool = False,
        pipeline_fn: Callable[..., PipelineResult] = run_pipeline,
        resolver: Callable[..., Path] = resolve_video,
        duration_fn: Callable[[Path], float] | None = None,
        extra_hosts: set[str] | None = None,
    ) -> None:
        self.settings = settings
        self.work_dir = settings.local_work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.dry_run = dry_run
        self.pipeline_fn = pipeline_fn
        self.resolver = resolver
        self.duration_fn = duration_fn
        self.allowed_hosts = LOOPBACK | settings.allowed_host_set | (extra_hosts or set())
        self.rate_limiter = RateLimiter(settings.rate_limit_jobs_per_hour)
        self.jobs: dict[str, dict] = {}
        self.active: str | None = None
        self.lock = threading.Lock()

    def start_job(self, source: str | Path, dish: str) -> str:
        with self.lock:
            if self.active is not None:
                raise JobBusy("Another video is still being processed. Try again when it finishes.")
            job_id = f"andaazai-{uuid.uuid4().hex[:10]}"
            self.jobs[job_id] = {
                "job_id": job_id,
                "status": "queued",
                "dish": dish or None,
                "stage": None,
                "fraction": None,
                "error": None,
            }
            self.active = job_id
        threading.Thread(target=self._run, args=(job_id, source, dish), daemon=True).start()
        return job_id

    def _set(self, job_id: str, **fields: object) -> None:
        with self.lock:
            self.jobs[job_id].update(fields)

    def _run(self, job_id: str, source: str | Path, dish: str) -> None:
        try:
            if isinstance(source, str):
                self._set(job_id, status="downloading")
                video = self.resolver(source, self.work_dir / "downloads", self.settings)
            else:
                video = source
            self._set(job_id, status="running")
            self.pipeline_fn(
                video,
                dish,
                self.settings,
                dry_run=self.dry_run,
                job_id=job_id,
                on_progress=lambda stage, fraction=None: self._set(
                    job_id, stage=stage, fraction=fraction
                ),
            )
            self._set(job_id, status="done")
        except Exception as exc:
            log.exception("Job %s failed", job_id)
            self._set(job_id, status="error", error=str(exc) or type(exc).__name__)
        finally:
            with self.lock:
                self.active = None

    def job(self, job_id: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def recipes(self, limit: int = 50) -> list[dict]:
        found = []
        for d in self.work_dir.iterdir():
            rp = d / "recipe.json"
            if not rp.is_file():
                continue
            try:
                data = json.loads(rp.read_text(encoding="utf-8"))
                dish = str(data.get("dish_name") or d.name)
                steps = len(data.get("steps") or [])
                ingredients = len(data.get("ingredients") or [])
            except (OSError, ValueError, AttributeError):
                continue
            thumbs = sorted(d.glob("step*_before.jpg"))
            found.append(
                {
                    "job_id": d.name,
                    "dish": dish,
                    "mtime": rp.stat().st_mtime,
                    "steps": steps,
                    "ingredients": ingredients,
                    "dry_run": dish.startswith("[dry-run]"),
                    "warnings": len(data.get("warnings") or []),
                    "thumb": thumbs[0].name if thumbs else None,
                }
            )
        found.sort(key=lambda r: r["mtime"], reverse=True)
        return found[:limit]


def safe_filename(name: str) -> str | None:
    """Keep the base name, replace odd characters; None if the extension is not a video type."""
    base = Path(name.replace("\\", "/")).name
    stem, ext = Path(base).stem, Path(base).suffix.lower()
    if ext not in VIDEO_EXTENSIONS:
        return None
    return (re.sub(r"[^A-Za-z0-9._-]", "_", stem)[:60] or "video") + ext


def parse_range(header: str, size: int) -> tuple[int, int] | None:
    """Parse a single `bytes=a-b` range; None if absent/invalid/unsatisfiable."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if m.group(1):
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else size - 1
    else:  # suffix range: last N bytes
        start = max(0, size - int(m.group(2)))
        end = size - 1
    end = min(end, size - 1)
    return (start, end) if 0 <= start <= end < size else None


def make_handler(state: AppState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "AndaazAI"

        def log_message(self, fmt: str, *args: object) -> None:
            log.debug(fmt, *args)

        # --- helpers ---
        def _send(self, code: int, body: bytes, ctype: str, extra: dict[str, str] | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: object) -> None:
            self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

        def _fail(self, code: int, message: str, *, close: bool = False) -> None:
            if close:
                self.close_connection = True  # an unread request body must not be reused
            self._json(code, {"error": message})

        def _host_ok(self) -> bool:
            raw = (self.headers.get("Host") or "").strip().lower()
            host = raw[: raw.index("]") + 1] if raw.startswith("[") else raw.split(":")[0]
            return host in state.allowed_hosts

        def _client_ip(self) -> str:
            if state.settings.trust_proxy:
                forwarded = self.headers.get("X-Forwarded-For", "")
                if forwarded:
                    return forwarded.split(",")[-1].strip()  # the hop our own proxy appended
            return self.client_address[0]

        def _authorized(self) -> bool:
            token = state.settings.access_token
            if not token:
                return True
            return cookie_matches(self.headers.get("Cookie"), token) or bearer_matches(
                self.headers.get("Authorization"), token
            )

        def _secure_request(self) -> bool:
            return self.headers.get("X-Forwarded-Proto", "").lower() == "https"

        def _login(self) -> None:
            token = state.settings.access_token
            try:
                length = int(self.headers.get("Content-Length") or 0)
                supplied = str(
                    json.loads(self.rfile.read(min(length, 4096)) or b"{}").get("token", "")
                )
            except (ValueError, AttributeError):
                return self._fail(400, 'Send JSON like {"token": "..."}.', close=True)
            if not token or not token_matches(supplied, token):
                return self._fail(401, "That access token is not correct.", close=True)
            cookie = (
                f"{COOKIE_NAME}={auth_cookie_value(token)}; Path=/; HttpOnly; SameSite=Lax; "
                f"Max-Age={COOKIE_MAX_AGE}" + ("; Secure" if self._secure_request() else "")
            )
            self._send(200, b'{"ok": true}', "application/json", extra={"Set-Cookie": cookie})

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            return origin is None or urlparse(origin).netloc == self.headers.get("Host")

        # --- GET ---
        def do_GET(self) -> None:
            if not self._host_ok():
                return self._fail(HTTPStatus.MISDIRECTED_REQUEST, "Unknown host.")
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/api/health":  # always open: Docker healthcheck and deploy smoke test
                return self._json(200, {"ok": True})
            if not self._authorized():
                if path == "/":
                    return self._send(200, LOGIN_HTML.encode("utf-8"), "text/html; charset=utf-8")
                return self._fail(401, "Access token required.")
            if path == "/":
                return self._send(200, HOME_HTML.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/api/config":
                return self._json(
                    200,
                    {
                        "dry_run": state.dry_run,
                        "max_upload_mb": state.settings.max_upload_mb,
                        "max_video_minutes": state.settings.max_video_minutes,
                    },
                )
            if path == "/api/recipes":
                return self._json(200, state.recipes())
            if path.startswith("/api/jobs/"):
                job = state.job(unquote(path.removeprefix("/api/jobs/")))
                return self._json(200, job) if job else self._fail(404, "Unknown job.")
            if path.startswith("/w/"):
                return self._serve_file(unquote(path.removeprefix("/w/")))
            self._fail(404, "Not found.")

        def _serve_file(self, rel: str) -> None:
            root = state.work_dir.resolve()
            target = (root / rel).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                return self._fail(404, "Not found.")
            if target.name == "recipe.html" and not self.headers.get("Range"):
                return self._send_recipe_page(target)
            size = target.stat().st_size
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if target.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            start, end, code = 0, size - 1, 200
            range_header = self.headers.get("Range")
            if range_header:
                rng = parse_range(range_header, size)
                if rng is None:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start, end = rng
                code = 206
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("X-Content-Type-Options", "nosniff")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with target.open("rb") as fh:
                fh.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = fh.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    remaining -= len(chunk)

        def _send_recipe_page(self, target: Path) -> None:
            """Serve a recipe page with a "back to all recipes" bar added at request time.

            The file on disk stays a clean standalone page; only the served copy gets the bar.
            """
            html = target.read_text(encoding="utf-8")
            html = html.replace("<body>", "<body>" + HOME_NAV, 1)
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

        # --- POST ---
        def do_POST(self) -> None:
            if not self._host_ok() or not self._origin_ok():
                return self._fail(HTTPStatus.FORBIDDEN, "Request not allowed.", close=True)
            parsed = urlparse(self.path)
            if parsed.path == "/api/login":
                return self._login()
            if not self._authorized():
                return self._fail(401, "Access token required.", close=True)
            if parsed.path in {"/api/process", "/api/process-url"}:
                wait = state.rate_limiter.retry_after(self._client_ip())
                if wait:
                    self.close_connection = True
                    return self._send(
                        429,
                        json.dumps(
                            {
                                "error": f"Too many videos from your address. Try again in {wait // 60 + 1} min."
                            }
                        ).encode("utf-8"),
                        "application/json",
                        extra={"Retry-After": str(wait)},
                    )
            if parsed.path == "/api/process":
                return self._post_upload(parse_qs(parsed.query))
            if parsed.path == "/api/process-url":
                return self._post_url()
            self._fail(404, "Not found.", close=True)

        def _check_dish(self, dish: str) -> str | None:
            """The dish name is optional (blank = worked out from the audio); cap its length."""
            dish = dish.strip()
            if len(dish) > 100:
                self._fail(400, "Dish name is too long (100 characters at most).", close=True)
                return None
            return dish

        def _start(self, source: str | Path, dish: str) -> None:
            try:
                job_id = state.start_job(source, dish)
            except JobBusy as exc:
                return self._fail(409, str(exc), close=True)
            state.rate_limiter.record(self._client_ip())
            self._json(202, {"job_id": job_id})

        def _post_upload(self, query: dict[str, list[str]]) -> None:
            dish = self._check_dish(query.get("dish", [""])[0])
            if dish is None:
                return
            name = safe_filename(query.get("filename", [""])[0])
            if name is None:
                return self._fail(
                    400,
                    f"Unsupported file type. Use one of: {', '.join(sorted(VIDEO_EXTENSIONS))}",
                    close=True,
                )
            length_header = self.headers.get("Content-Length")
            if not length_header or not length_header.isdigit() or int(length_header) == 0:
                return self._fail(411, "A non-empty upload is required.", close=True)
            length = int(length_header)
            limit = state.settings.max_upload_mb * 1024 * 1024
            if length > limit:
                return self._fail(
                    413, f"File is over the {state.settings.max_upload_mb} MB limit.", close=True
                )
            with state.lock:
                busy = state.active is not None
            if busy:
                return self._fail(409, "Another video is still being processed.", close=True)

            dest_dir = state.work_dir / "uploads"
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / f"{uuid.uuid4().hex[:8]}_{name}"
            remaining = length
            with dest.open("wb") as fh:
                while remaining > 0:
                    chunk = self.rfile.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    fh.write(chunk)
                    remaining -= len(chunk)
            if remaining > 0:
                dest.unlink(missing_ok=True)
                return self._fail(400, "Upload was cut short.", close=True)
            try:
                check_duration(dest, state.settings, state.duration_fn)
            except VideoSourceError as exc:
                dest.unlink(missing_ok=True)  # never keep a video we refused to process
                return self._fail(400, str(exc))
            self._start(dest, dish)

        def _post_url(self) -> None:
            length_header = self.headers.get("Content-Length") or "0"
            if not length_header.isdigit() or int(length_header) > 10_000:
                return self._fail(400, "Bad request body.", close=True)
            try:
                body = json.loads(self.rfile.read(int(length_header)) or b"{}")
                url, dish = str(body["url"]), str(body.get("dish") or "")
            except (KeyError, ValueError, TypeError):
                return self._fail(400, "Send JSON with a url.", close=True)
            checked = self._check_dish(dish)
            if checked is None:
                return
            if not is_url(url):
                return self._fail(400, "Paste a full YouTube link (https://...).")
            try:
                clean = validate_youtube_url(url)
            except VideoSourceError as exc:
                return self._fail(400, str(exc))
            self._start(clean, checked)

    return Handler


def create_server(
    settings: Settings,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    dry_run: bool = False,
    state: AppState | None = None,
) -> tuple[ThreadingHTTPServer, AppState]:
    state = state or AppState(settings, dry_run=dry_run, extra_hosts={host.lower()})
    return ThreadingHTTPServer((host, port), make_handler(state)), state


def serve(settings: Settings, *, host: str, port: int, dry_run: bool = False) -> None:
    server, _ = create_server(settings, host=host, port=port, dry_run=dry_run)
    shown = host if host not in {"0.0.0.0", "::"} else "localhost"
    print(f"AndaazAI web app: http://{shown}:{server.server_address[1]}/")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        print("WARNING: bound to a non-local address; anyone who can reach it can upload videos.")
    print(
        "Mode: "
        + ("DEMO (dry run, canned output, no AWS)" if dry_run else "LIVE (billed AWS runs)")
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
