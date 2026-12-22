"""Which responses the viewer gzips, and which it must leave alone (api/compression.py)."""

import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from api import compression, create_app
from api.compression import MINIMUM_BYTES, CompressionMiddleware

BIG = {"rows": ["the same caption again"] * 400}
PAYLOAD = b"compressible " * 1000


def _route(path, media_type, **kwargs):
    async def endpoint(request):
        return Response(PAYLOAD, media_type=media_type, **kwargs)
    return Route(path, endpoint)


async def _events(request):
    async def generate():
        for index in range(3):
            yield f"data: {index} {'x' * MINIMUM_BYTES}\n\n"
    return StreamingResponse(generate(), media_type="text/event-stream")


async def _big_json(request):
    return JSONResponse(BIG)


@pytest.fixture(scope="module")
def client():
    app = Starlette(routes=[
        Route("/api/big", _big_json),
        Route("/dav/listing", _big_json),
        Route("/mcp", _big_json),
        Route("/davenport", _big_json),
        Route("/api/events", _events),
        _route("/api/partial", "application/json", status_code=206),
        _route("/api/jpeg", "image/jpeg"),
        _route("/api/heic", "image/heic"),
        _route("/api/raw", "application/octet-stream"),
        _route("/api/zip", "application/zip"),
        _route("/font.woff2", "font/woff2"),
        _route("/main.js", "text/javascript"),
        _route("/styles.css", "text/css"),
    ])
    app.add_middleware(CompressionMiddleware, exempt_prefixes=("/dav", "/mcp"))
    return TestClient(app)


@pytest.mark.parametrize("path", ["/api/big", "/main.js", "/styles.css", "/davenport"])
def test_text_responses_are_gzipped(client, path):
    response = client.get(path)
    assert response.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in response.headers["vary"].lower()
    assert int(response.headers["content-length"]) < len(response.content) / 5


@pytest.mark.parametrize("path", [
    "/api/jpeg", "/api/heic", "/api/raw", "/api/zip", "/font.woff2",
    "/api/events", "/api/partial", "/dav/listing", "/mcp",
])
def test_binary_streamed_and_protocol_responses_are_untouched(client, path):
    response = client.get(path)
    assert response.status_code in (200, 206)
    assert "content-encoding" not in response.headers
    assert len(response.content) > MINIMUM_BYTES


def test_a_client_that_does_not_accept_gzip_gets_plain_json(client):
    response = client.get("/api/big", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in response.headers
    assert response.json() == BIG


@pytest.fixture(scope="module")
def app_client():
    return TestClient(create_app())


class TestRealApp:
    """The middleware as ``create_app`` wires it."""

    def test_a_large_json_route_is_gzipped_and_decodes_to_the_same_body(self, app_client):
        plain = app_client.get("/api/i18n/en", headers={"Accept-Encoding": "identity"})
        with app_client.stream("GET", "/api/i18n/en") as packed:
            raw = b"".join(packed.iter_raw())
        assert "content-encoding" not in plain.headers
        assert packed.headers["content-encoding"] == "gzip"
        assert len(raw) < len(plain.content) / 2
        assert json.loads(gzip.decompress(raw)) == plain.json()

    def test_webdav_and_mcp_answers_are_left_alone(self):
        entry, = [m for m in create_app().user_middleware if m.cls is compression.CompressionMiddleware]
        assert set(entry.kwargs["exempt_prefixes"]) == {"/dav", "/mcp"}

    def test_a_small_answer_keeps_its_length_and_is_not_gzipped(self, app_client):
        # REGRESSION GUARD: outside the BaseHTTPMiddleware classes every body looks streamed, so
        # the size floor never applies and a 15-byte answer is gzipped too.
        response = app_client.get("/health")
        assert response.status_code == 200
        assert "content-encoding" not in response.headers
        assert int(response.headers["content-length"]) == len(response.content) < MINIMUM_BYTES

    def test_an_older_starlette_starts_uncompressed_instead_of_failing(self, monkeypatch, caplog):
        monkeypatch.setattr(compression, "COMPRESSION_AVAILABLE", False)
        response = TestClient(create_app()).get("/api/i18n/en")
        assert response.status_code == 200
        assert "content-encoding" not in response.headers
        assert "pip install -U fastapi starlette" in caplog.text

    def test_a_starlette_without_the_default_exclusion_list_still_starts(self):
        # Starlette before 0.46 has neither the keyword nor the constant. A fresh interpreter,
        # because this one has already imported the module.
        script = ("import starlette.middleware.gzip as gzip\n"
                  "del gzip.DEFAULT_EXCLUDED_CONTENT_TYPES\n"
                  "class Old:\n"
                  "    def __init__(self, app, minimum_size=500, compresslevel=9): pass\n"
                  "gzip.GZipMiddleware = Old\n"
                  "from api import compression, create_app\n"
                  "create_app()\n"
                  "assert not compression.COMPRESSION_AVAILABLE\n")
        result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).parents[1],
                                capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr[-2000:]

    def test_an_install_without_the_mcp_package_still_starts(self):
        # In a fresh interpreter: this one has already imported the package.
        script = ("import sys; sys.modules['mcp'] = None; from api import create_app; "
                  "assert create_app().state.mcp_session_manager is None")
        result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).parents[1],
                                capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr[-2000:]
