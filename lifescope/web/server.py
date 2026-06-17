"""A dependency-free HTTP server for the LifeScope dashboard.

Built entirely on :mod:`http.server`. It serves two things:

* ``/api/*`` — JSON endpoints backed by :mod:`lifescope.web.api`. Each request
  opens its own short-lived :class:`~lifescope.storage.Database` connection
  (SQLite handles are not shareable across threads, and ``ThreadingHTTPServer``
  dispatches each request on its own thread).
* everything else — static files (``index.html``, ``app.js``, ``styles.css``)
  from the packaged ``static/`` directory, with strict path containment so a
  crafted URL can never escape that directory.

The server binds to ``127.0.0.1`` by default — the dashboard exposes your full
activity history and is **not** meant to face the network. Binding to a public
interface is possible via config but is the operator's explicit choice.
"""

from __future__ import annotations

import json
import threading
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from lifescope.config import Settings
from lifescope.logging_setup import get_logger
from lifescope.storage import Database
from lifescope.web import api

log = get_logger("web")

_STATIC_DIR = Path(__file__).with_name("static")

# Image types served from the screenshot store under /media/.
_MEDIA_CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def resolve_media_path(data_dir: Path, rel: str) -> Path | None:
    """Resolve a ``/media/<rel>`` request to a real screenshot file, or ``None``.

    Screenshots live under ``DATA_DIR`` (e.g. ``data/screenshots/...``) and their
    paths are stored relative to it. This maps the request back to disk while
    strictly containing it: the resolved path must stay inside ``DATA_DIR``, must
    exist as a file, and must be an allowed image type. Anything else — traversal
    attempts, non-images, missing files — yields ``None`` so the caller 404s.
    """
    rel = rel.lstrip("/")
    if not rel:
        return None
    root = data_dir.resolve()
    target = (root / rel).resolve()
    if root not in target.parents:
        return None
    if target.suffix.lower() not in _MEDIA_CONTENT_TYPES:
        return None
    if not target.is_file():
        return None
    return target

# Minimal extension -> content-type map for the handful of files we serve.
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".map": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
}
_DEFAULT_CONTENT_TYPE = "application/octet-stream"


class DashboardHandler(BaseHTTPRequestHandler):
    """Routes ``/api/*`` to the JSON API and everything else to static files."""

    server_version = "LifeScope/1.0"
    settings: Settings  # injected via functools.partial in :func:`create_server`

    # ── Routing ───────────────────────────────────────────────────────────────
    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith("/api/"):
                self._handle_api(path, parse_qs(parsed.query))
            elif path.startswith("/media/"):
                self._handle_media(path)
            else:
                self._handle_static(path)
        except BrokenPipeError:  # client navigated away mid-response
            pass
        except Exception as exc:  # noqa: BLE001 - one bad request must not kill the server
            log.exception("dashboard request failed: %s", exc)
            self._send_json(
                {"error": "internal server error"}, HTTPStatus.INTERNAL_SERVER_ERROR
            )

    # ── API ───────────────────────────────────────────────────────────────────
    def _handle_api(self, path: str, query: dict[str, list[str]]) -> None:
        params = {k: v[0] for k, v in query.items() if v}
        route = path[len("/api/") :].strip("/")

        if route == "status":
            self._send_json(api.status_payload(self.settings))
            return
        if route == "meta":
            self._send_json(api.meta_payload(self.settings))
            return

        # Routes that need the database open a per-request connection.
        if route in {"report", "streaks", "captures"}:
            with Database(self.settings.db_path, check_same_thread=False) as db:
                db.init_schema()
                if route == "report":
                    try:
                        payload = api.report_payload(db, params)
                    except api.ApiError as exc:
                        self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                        return
                elif route == "captures":
                    try:
                        payload = api.captures_payload(db, params)
                    except api.ApiError as exc:
                        self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                        return
                else:
                    payload = api.streaks_payload(db)
            self._send_json(payload)
            return

        self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    # ── Screenshot media ────────────────────────────────────────────────────────
    def _handle_media(self, path: str) -> None:
        """Serve a saved screenshot from under DATA_DIR (strictly contained)."""
        rel = path[len("/media/") :]
        target = resolve_media_path(self.settings.data_dir, rel)
        if target is None:
            self._send_text("not found", HTTPStatus.NOT_FOUND)
            return
        body = target.read_bytes()
        ctype = _MEDIA_CONTENT_TYPES.get(target.suffix.lower(), _DEFAULT_CONTENT_TYPE)
        self._send_bytes(body, HTTPStatus.OK, ctype)

    # ── Static files ──────────────────────────────────────────────────────────
    def _handle_static(self, path: str) -> None:
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (_STATIC_DIR / rel).resolve()

        # Containment check: the resolved path must stay inside _STATIC_DIR.
        static_root = _STATIC_DIR.resolve()
        if static_root not in target.parents and target != static_root:
            self._send_text("forbidden", HTTPStatus.FORBIDDEN)
            return
        if not target.is_file():
            self._send_text("not found", HTTPStatus.NOT_FOUND)
            return

        body = target.read_bytes()
        ctype = _CONTENT_TYPES.get(target.suffix, _DEFAULT_CONTENT_TYPE)
        self._send_bytes(body, HTTPStatus.OK, ctype)

    # ── Response helpers ──────────────────────────────────────────────────────
    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self._send_bytes(body, status, "application/json; charset=utf-8")

    def _send_text(self, text: str, status: HTTPStatus) -> None:
        self._send_bytes(text.encode("utf-8"), status, "text/plain; charset=utf-8")

    def _send_bytes(self, body: bytes, status: HTTPStatus, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # The dashboard is single-origin and localhost; no caching of API data.
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # Quiet the default noisy stderr logging; route through our logger at debug.
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A002
        log.debug("%s - %s", self.address_string(), fmt % args)


def create_server(settings: Settings) -> ThreadingHTTPServer:
    """Build (but do not start) the dashboard HTTP server."""
    handler = partial(_handler_with_settings, settings)
    httpd = ThreadingHTTPServer((settings.web_host, settings.web_port), handler)
    httpd.daemon_threads = True
    return httpd


def _handler_with_settings(
    settings: Settings, *args: Any, **kwargs: Any
) -> DashboardHandler:
    """Construct a handler with ``settings`` bound as a class-level attribute."""
    handler_cls = type("BoundDashboardHandler", (DashboardHandler,), {"settings": settings})
    return handler_cls(*args, **kwargs)


def serve(settings: Settings, *, open_browser: bool = True) -> None:
    """Run the dashboard server until interrupted (Ctrl-C)."""
    httpd = create_server(settings)
    url = f"http://{settings.web_host}:{settings.web_port}/"

    if open_browser:
        _open_browser_later(url)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        httpd.server_close()


def _open_browser_later(url: str, *, delay: float = 0.7) -> None:
    """Open the default browser shortly after the server starts (best-effort)."""

    def _open() -> None:
        import contextlib
        import webbrowser

        # Headless / no browser available is fine — the URL is printed anyway.
        with contextlib.suppress(Exception):
            webbrowser.open(url)

    timer = threading.Timer(delay, _open)
    timer.daemon = True
    timer.start()
