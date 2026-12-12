"""Offline transport: serves ./fixtures/helpcenter as if it were the help center (demo, tests, CI)."""
from __future__ import annotations
import mimetypes, os
import httpx

HOST = "https://demo-help.example.com"


def fixture_transport(root: str) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path.lstrip("/")
        if path == "robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        fp = os.path.join(root, path)
        if os.path.isfile(fp):
            ctype = mimetypes.guess_type(fp)[0] or "text/html"
            with open(fp, "rb") as f:
                return httpx.Response(200, content=f.read(), headers={"content-type": ctype})
        return httpx.Response(404, text="not found")
    return httpx.MockTransport(handler)
