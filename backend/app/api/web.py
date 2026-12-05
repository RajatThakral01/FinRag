"""
Serve the built web app from the API's own origin (production / Docker).

- `/assets/*` are content-hashed by Vite → cached for a year, immutable.
- Other files in the build root (favicon, robots.txt) → short cache.
- Any other GET outside the API → `index.html` (client-side routing), never cached so a deploy
  is picked up on the next load.
- Inline scripts in `index.html` (the theme bootstrap) are hashed for the CSP.
"""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

from starlette.responses import FileResponse, JSONResponse, Response
from starlette.types import Receive, Scope, Send

from app.api.errors import body as error_body

RESERVED = ("/api/", "/docs", "/redoc", "/openapi.json", "/health", "/ready")
_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)


def inline_script_hashes(index_html: str) -> list[str]:
    return [
        "sha256-" + base64.b64encode(hashlib.sha256(m.encode()).digest()).decode()
        for m in _INLINE_SCRIPT.findall(index_html)
    ]


def find_dist(configured: Path | None) -> Path | None:
    if configured and (configured / "index.html").is_file():
        return configured.resolve()
    return None


class WebApp:
    """ASGI app mounted at `/` after every API route."""

    def __init__(self, dist: Path) -> None:
        self.dist = dist
        self.index = dist / "index.html"

    def _file(self, path: str) -> Path | None:
        candidate = (self.dist / path.lstrip("/")).resolve()
        if candidate.is_relative_to(self.dist) and candidate.is_file():
            return candidate
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path: str = scope.get("path", "") or "/"
        response: Response
        if scope["method"] not in ("GET", "HEAD") or path.startswith(RESERVED):
            response = JSONResponse(error_body("not_found", "Not Found"), status_code=404)
        elif (file := self._file(path)) is not None and file != self.index:
            cache = (
                "public, max-age=31536000, immutable"
                if path.startswith("/assets/")
                else "public, max-age=3600"
            )
            response = FileResponse(file, headers={"Cache-Control": cache})
        elif path.startswith("/assets/"):
            response = JSONResponse(error_body("not_found", "Not Found"), status_code=404)
        else:
            response = FileResponse(self.index, headers={"Cache-Control": "no-cache"})
        await response(scope, receive, send)
