"""RIZSHAH brain server.

Two honest modes:
1. FastAPI app (``create_app``) when fastapi is installed — the production
   route. If fastapi is missing this raises a clear error; it is NOT faked.
2. Stdlib dev server (``python -m rizshah.server``) that runs anywhere with
   zero dependencies, for local development/testing today.

Security: binds to 127.0.0.1 by default. Set RIZSHAH_API_TOKEN to require a
bearer token before exposing it beyond localhost.
"""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .. import __version__
from ..app import Rizshah


def handle_command(agent: Rizshah, payload: dict) -> dict:
    """Pure request handler, shared by both server modes and unit tests."""
    text = str(payload.get("text", "")).strip()
    if not text:
        return {"error": "Field 'text' is required."}
    return agent.handle(text,
                        approved=bool(payload.get("approved", False)),
                        explicit_confirm=bool(
                            payload.get("explicit_confirm", False)))


def create_app(agent: Rizshah | None = None):
    try:
        from fastapi import FastAPI, Header, HTTPException
        from pydantic import BaseModel
    except ImportError as exc:
        raise RuntimeError(
            "FastAPI mode needs: pip install fastapi uvicorn. "
            "Until then use the stdlib dev server: python -m rizshah.server"
        ) from exc

    agent = agent or Rizshah(db_path=os.environ.get("RIZSHAH_DB") or None)
    app = FastAPI(title="RIZSHAH Brain", version=__version__)
    token = os.environ.get("RIZSHAH_API_TOKEN", "")

    class Command(BaseModel):
        text: str
        approved: bool = False
        explicit_confirm: bool = False

    def check_token(authorization: str | None):
        if token and authorization != f"Bearer {token}":
            raise HTTPException(status_code=401, detail="Invalid token")

    @app.get("/health")
    def health():
        return {"status": "ok", "name": "RIZSHAH", "version": __version__}

    @app.get("/tools")
    def tools(authorization: str | None = Header(default=None)):
        check_token(authorization)
        return {"tools": agent.registry.list_tools()}

    @app.post("/command")
    def command(body: Command,
                authorization: str | None = Header(default=None)):
        check_token(authorization)
        return handle_command(agent, body.model_dump())

    return app


def run_dev_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    agent = Rizshah(db_path=os.environ.get("RIZSHAH_DB") or None)
    token = os.environ.get("RIZSHAH_API_TOKEN", "")

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            return not token or \
                self.headers.get("Authorization") == f"Bearer {token}"

        def do_GET(self):  # noqa: N802 - http.server API
            if self.path == "/health":
                self._send(200, {"status": "ok", "name": "RIZSHAH",
                                 "version": __version__})
            elif self.path == "/tools" and self._authorized():
                self._send(200, {"tools": agent.registry.list_tools()})
            else:
                self._send(404, {"error": "Not found or unauthorized."})

        def do_POST(self):  # noqa: N802
            if self.path != "/command" or not self._authorized():
                self._send(404, {"error": "Not found or unauthorized."})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send(400, {"error": "Invalid JSON."})
                return
            self._send(200, handle_command(agent, payload))

        def log_message(self, *args):  # keep console clean
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"RIZSHAH dev brain server on http://{host}:{port} "
          f"(GET /health, POST /command)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
