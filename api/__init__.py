"""
FastAPI application factory for the Facet API server.

Replaces Flask viewer — serves JSON API + Angular static files.
"""

import logging
import math
import os
import re
import sqlite3
import sys
import time
import warnings
from contextlib import asynccontextmanager
from typing import Optional, cast

# Ensure the project root is in Python path for local imports
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import library_telemetry  # noqa: E402,F401  (before any library that reads these variables)
import utils.cpu_limit  # noqa: E402,F401  (before db, which loads NumPy)

# scikit-image 0.26 deprecated SimilarityTransform.estimate() but InsightFace
# 0.7.3 still calls it. Drop once upstream ships a fix.
warnings.filterwarnings(
    "ignore", category=FutureWarning,
    message=r".*estimate.*deprecated.*", module=r"insightface\..*",
)

from fastapi import Depends, FastAPI, HTTPException, Request  # noqa: E402
from fastapi.encoders import jsonable_encoder  # noqa: E402
from fastapi.exception_handlers import http_exception_handler  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.exceptions import HTTPException as StarletteHTTPException  # noqa: E402
from starlette.datastructures import Headers as StarletteHeaders  # noqa: E402
from starlette.middleware.base import BaseHTTPMiddleware  # noqa: E402

logger = logging.getLogger(__name__)

# Set by viewer.py for the server it starts. uvicorn runs the app in processes it
# spawns (every --workers N worker, and the --reload child), which never run
# viewer.py's own setup, so the factory configures logging there itself.
CONFIGURE_LOGGING_ENV = "FACET_VIEWER_CONFIGURE_LOGGING"

# Also set by viewer.py: the address it asked uvicorn to bind. The app cannot see
# that from inside a worker, and ``create_app`` needs it to tell an open install
# that is reachable beyond this machine from one bound to loopback. Absent when
# the app was started by uvicorn directly (``uvicorn api:create_app --factory``).
BIND_HOST_ENV = "FACET_VIEWER_BIND_HOST"

# A script, style or bundled image whose name holds the hash of its content (`outputHashing: all`):
# another content means another name. Fonts and icons keep fixed names, so they are not in it.
HASHED_BUILD_FILE = re.compile(r"^(?:[^/]+-[\w-]{8}\.(?:js|css)|media/[^/]+-[\w-]{8}\.\w+)$")


def configure_logging():
    """Set up structured logging. Level comes from (in priority order):
    1. FACET_LOG_LEVEL env var
    2. scoring_config.json log_level field
    3. Default: INFO

    The config comes from ``config_resolve`` rather than a ``ScoringConfig``:
    ``config/__init__.py`` imports ``config.percentile_normalizer``, which imports
    ``db`` -- the whole database layer, pulled in to read one string.
    ``config_resolve`` is stdlib-only and reads the shipped defaults too, so a log
    level left at its default is still found in an install whose own config file
    only overrides three keys. A no-op on a process whose root logger already has a
    handler.
    """
    from config_resolve import load_resolved
    level_name = os.environ.get("FACET_LOG_LEVEL")
    if not level_name:
        try:
            level_name = load_resolved().get("log_level")
        except Exception:
            pass
    level_name = (level_name or "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-5s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # Quiet noisy third-party loggers
    for name in ("urllib3", "PIL", "matplotlib", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log HTTP requests with method, path, status, and duration.

    Requests slower than ``slow_request_ms`` are logged at WARNING with a SLOW
    marker so they stand out in production logs. A threshold <= 0 disables the
    escalation (everything stays at INFO).
    """

    def __init__(self, app, slow_request_ms: int = 1000):
        super().__init__(app)
        self.slow_request_ms = slow_request_ms

    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        # Default to 500: if the inner app raises, no response is produced and
        # the exception propagates to ServerErrorMiddleware which returns 500.
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            # finally — so failed requests (and slow failures) are still logged.
            elapsed_ms = (time.perf_counter() - start) * 1000
            # Skip logging static asset requests to reduce noise
            path = request.url.path
            if not path.startswith("/assets/") and not path.endswith((".js", ".css", ".ico", ".map")):
                if 0 < self.slow_request_ms < elapsed_ms:
                    logger.warning(
                        "SLOW %s %s %d (%.0fms)",
                        request.method, path, status_code, elapsed_ms,
                    )
                else:
                    logger.info(
                        "%s %s %d (%.0fms)",
                        request.method, path, status_code, elapsed_ms,
                    )


# Default Content-Security-Policy that permits exactly the SPA's own surface:
# the inline theme-bootstrap script and loading-spinner style in index.html
# ('unsafe-inline'), Google Fonts (Roboto + Material Icons), OpenStreetMap
# tiles and data/blob thumbnails (img-src), and same-origin API calls. Tighten
# or disable via viewer.security_headers.content_security_policy.
DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self'; "
    "frame-ancestors 'self'; "
    "base-uri 'self'"
)


class RequestBodyCapMiddleware:
    """Refuse a request body over the cap before a handler buffers it.

    Anonymous POST endpoints (login, proofing sessions, client error reports)
    buffer the whole body before validation and rate limiting run, so an
    unbounded body is a memory lever for any LAN peer. A declared
    ``Content-Length`` over the cap answers 413 before anything is read; a
    chunked body is refused as soon as it crosses the cap.

    Routes that enforce their own, larger cap while streaming are exempt by
    exact path or prefix: WebDAV uploads (``upload.max_file_mb``), the AI-edit
    import and the Lightroom state import.
    """

    DEFAULT_MAX_BYTES = 10 * 1024 * 1024

    def __init__(self, app, max_bytes: int = DEFAULT_MAX_BYTES,
                 exempt_paths: tuple[str, ...] = (), exempt_prefixes: tuple[str, ...] = ()):
        self.app = app
        self._max_bytes = max_bytes
        self._exempt_paths = frozenset(exempt_paths)
        self._exempt_prefixes = exempt_prefixes

    def _too_large(self) -> HTTPException:
        return HTTPException(status_code=413, detail="Request body too large")

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if (scope["type"] != "http" or path in self._exempt_paths
                or path.startswith(self._exempt_prefixes)):
            await self.app(scope, receive, send)
            return
        declared = StarletteHeaders(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self._max_bytes:
            await JSONResponse({"detail": self._too_large().detail}, status_code=413)(scope, receive, send)
            return
        seen = 0

        async def limited_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self._max_bytes:
                    # FastAPI re-raises an HTTPException met while reading the body.
                    raise self._too_large()
            return message

        await self.app(scope, limited_receive, send)


def _api_docs_enabled() -> bool:
    """``FACET_ENABLE_API_DOCS`` turns the interactive docs on; only explicit yes-values count."""
    return os.environ.get("FACET_ENABLE_API_DOCS", "").strip().lower() in ("1", "true", "yes", "on")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach security headers to every response.

    Three headers are always applied (no app-breaking risk): MIME-sniffing
    protection, same-origin framing, and a referrer policy. The
    Content-Security-Policy and HSTS headers are configurable via
    ``viewer.security_headers``. CSP defaults to a policy permitting the SPA's
    own resources; set it to an empty string to disable. HSTS is opt-in because
    the viewer often runs over plain HTTP on a LAN/NAS.
    """

    def __init__(self, app, csp: str = "", hsts: bool = False):
        super().__init__(app)
        self.csp = csp
        self.hsts = hsts

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if (request.url.path == "/api/organization_history" or request.url.path.startswith("/api/organization_history/")
                or request.url.path == "/api/stacks" or request.url.path.startswith("/api/stacks/")):
            response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if self.csp:
            response.headers.setdefault("Content-Security-Policy", self.csp)
        if self.hsts:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains",
            )
        return response


async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Handle request-validation (422) errors.

    FastAPI's default 422 is silent server-side, which makes a malformed client
    request hard to diagnose. This logs the failure at WARNING and returns
    FastAPI's standard 422 body. Nonfinite input floats become strings so the
    error itself can be encoded as valid JSON.

    Typed ``exc: Exception`` because that is the handler signature Starlette's
    ``add_exception_handler`` accepts; it is registered for
    ``RequestValidationError`` only, which the assert narrows to.
    """
    assert isinstance(exc, RequestValidationError)
    logger.warning("422 %s %s — %s", request.method, request.url.path, exc.errors())
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(
        exc.errors(), custom_encoder={float: lambda value: value if math.isfinite(value) else str(value)}
    )})


def _database_error_response(request: Request, exc: Optional[BaseException]) -> Optional[JSONResponse]:
    """The answer for a database error that ``exc`` is or was raised from, else None.

    503 when the library is busy or locked, 422 for a number that no SQLite INTEGER can hold.
    """
    from api.db_helpers import is_locked_error
    seen = set()
    while exc is not None and id(exc) not in seen:
        if is_locked_error(exc):
            return _library_busy_response(request, exc)
        if isinstance(exc, OverflowError) and "SQLite INTEGER" in str(exc):
            logger.warning("422 %s %s: %s", request.method, request.url.path, exc)
            return JSONResponse(status_code=422, content={"detail": "A number in the request is out of range"})
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


def _library_busy_response(request: Request, exc) -> JSONResponse:
    """503 ``library_busy`` + Retry-After: the write is possible, just not now.

    This logs one WARNING line and no traceback: the lock is held by another writer
    (most often the gallery index build after an upgrade, or a scan), not a fault.
    A busy export receipt, which another program holds open, gets the same answer.
    A route that logged the error itself before raising its HTTPException(500)
    has already logged it, traceback included; only the response changes.
    """
    from api.db_helpers import LIBRARY_BUSY_DETAIL, LIBRARY_BUSY_RETRY_AFTER_SECONDS
    logger.warning("503 %s on %s %s: %s", LIBRARY_BUSY_DETAIL, request.method,
                   request.url.path, exc)
    return JSONResponse(
        status_code=503, content={"detail": LIBRARY_BUSY_DETAIL},
        headers={"Retry-After": str(LIBRARY_BUSY_RETRY_AFTER_SECONDS), "Cache-Control": "no-store"},
    )


async def database_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """A busy/locked database escaping any route is a 503 ``library_busy``, a number too large for it a 422.

    SQLite reports the first once the connection's ``busy_timeout`` has run out while
    another connection held the write lock. Registered for ``sqlite3.OperationalError``
    and ``OverflowError`` rather than handled in the catch-all below, because Starlette
    re-raises whatever reaches the catch-all, which logs an "Exception in ASGI
    application" traceback for every refused request. Any other error of these two
    classes is still a 500, logged like the catch-all logs it.
    """
    return _database_error_response(request, exc) or await unhandled_exception_handler(request, exc)


async def http_error_handler(request: Request, exc: Exception) -> Response:
    """FastAPI's HTTPException handler, except that a 5xx raised from a database error
    that has its own answer gets that answer.

    Many handlers catch ``sqlite3.Error`` or every error and raise ``HTTPException(500)``;
    the error they caught is still on the exception's chain.
    """
    http_exc = cast(StarletteHTTPException, exc)  # registered for that class only
    answer = _database_error_response(request, http_exc) if http_exc.status_code >= 500 else None
    return answer or await http_exception_handler(request, http_exc)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all for unhandled errors.

    Logs the traceback and returns a clean JSON body so a failure never leaks a
    stack trace or an HTML error page. HTTPException keeps its own handler and
    is unaffected.
    """
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# Wall clock the shutdown waits on a pending rating sync before giving up on it
# and letting its daemon thread be reaped with the process.
RATING_FLUSH_TIMEOUT_SECONDS = 5.0


def _flush_pending_rating_syncs():
    """Fire the debounced rating syncs still waiting out their window.

    Unlike an armed ranker retrain — a multi-minute job, so shutdown cancels it —
    a pending sync is a short rebuild whose output is user signal: the star
    ratings just given, turned into comparison rows. Dropping it would silently
    discard them, so shutdown flushes instead.

    Bounded on purpose: the flush runs on a daemon thread joined for at most
    ``RATING_FLUSH_TIMEOUT_SECONDS``, and any failure inside it is logged rather
    than raised, so neither a slow rebuild on a large library nor a broken one
    can keep the process from exiting.
    """
    import threading

    def _flush():
        try:
            from api.routers.faces import flush_rating_comparisons
            flush_rating_comparisons()
        except Exception:
            logger.warning("Flushing pending rating syncs on shutdown failed", exc_info=True)

    flusher = threading.Thread(target=_flush, daemon=True, name="rating-sync-flush")
    flusher.start()
    flusher.join(timeout=RATING_FLUSH_TIMEOUT_SECONDS)
    if flusher.is_alive():
        logger.warning(
            "Pending rating sync still running after %.1fs, exiting without it",
            RATING_FLUSH_TIMEOUT_SECONDS,
        )


# How long shutdown waits for the background gallery index build to stop after
# interrupting it; the index in progress is rolled back and the next start resumes.
INDEX_BUILD_STOP_TIMEOUT_SECONDS = 30.0


def _wal_checkpoint():
    """``PRAGMA wal_checkpoint(TRUNCATE)`` on a fresh read-write connection. Raises on failure.

    Shared by the periodic thread and the shutdown checkpoint, which each log a
    failure their own way.
    """
    from api.database import get_db_connection
    conn = get_db_connection()
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
    finally:
        conn.close()


def _final_wal_checkpoint():
    """Truncate the WAL on a read-write connection, which is then the last closer.

    Best-effort: a failure is logged and never raised, so it cannot block shutdown.
    """
    try:
        _wal_checkpoint()
    except Exception:
        logger.warning("Final WAL checkpoint on shutdown failed", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan — startup/shutdown hooks."""
    # Apply any pending schema migrations before warming caches that read the
    # column list.  init_database is idempotent: it CREATEs missing tables and
    # ALTERs in missing columns from db/schema.py.  Without this, an older
    # photo_scores_pro.db missing newer columns (similarity_reviewed,
    # burst_group_id, gps_*, caption, ...) causes runtime 500s on the
    # culling, capsules, and similar-photos endpoints.
    # Only the migration runs here. The gallery covering indexes are minutes of
    # write-locked work per index on a large library, so they are built on a
    # background thread under facet.LibraryLock while the viewer already serves
    # (api/schema_startup.py); shutdown interrupts and joins it. Failures are logged
    # inside the helpers.
    from api.database import DEFAULT_DB_PATH
    from api.schema_startup import PhotoIndexBuild, migrate_schema_at_startup
    migrate_schema_at_startup(DEFAULT_DB_PATH)
    index_build = PhotoIndexBuild(DEFAULT_DB_PATH).start()
    app.state.index_build = index_build

    # init_database may have ALTERed columns onto the photos table — clear the
    # cache before warming it so the new column set is reflected. Without this,
    # a hot-deploy that adds a column would serve queries with the old column
    # set until the next API restart.
    from api.db_helpers import (
        get_existing_columns, is_photo_tags_available,
        repair_thumbnail_dimensions, invalidate_existing_columns_cache,
    )
    invalidate_existing_columns_cache()
    get_existing_columns()
    is_photo_tags_available()

    # The dimension repair walks the photos table with a correlated EXISTS into
    # faces — a minute of I/O on a large library — so it runs off the serving
    # path in a daemon thread, exactly like the capsule precompute below. It
    # applies once per library (a marker row in stats_cache), so this is a
    # first-boot cost rather than a per-boot one, and its errors are logged
    # rather than raised: a DB locked by a running scan must delay the API, not
    # abort its startup.
    import threading

    def _repair_dimensions():
        try:
            # Its full-table walk and marker write compete with the index build:
            # wait for it (returns at once when none runs), skip if shutdown ended it.
            from api.schema_startup import INTERRUPTED
            if index_build.wait() == INTERRUPTED:
                return
            repair_thumbnail_dimensions()
        except Exception:
            logger.warning("Thumbnail-dimension repair failed", exc_info=True)

    threading.Thread(target=_repair_dimensions, daemon=True,
                     name="thumbnail-dims-repair").start()

    # Pre-compute capsules in a background thread so first visitor gets instant results.
    # Only an open install can use it: the pass runs with no user, and on a protected one
    # that sees nothing (get_visibility_clause), so it would be a full scan for an empty list.
    from api.config import _FULL_CONFIG, config_number
    from api.db_helpers import is_access_controlled_install
    if (_FULL_CONFIG.get("viewer", {}).get("features", {}).get("show_capsules", True)
            and not is_access_controlled_install()):
        import threading
        def _precompute_capsules():
            try:
                # Two full-library scans at once slow both: wait for the index build
                # (returns at once when none runs), and skip it if shutdown ended it.
                from api.schema_startup import INTERRUPTED
                if index_build.wait() == INTERRUPTED:
                    return
                from api.database import get_db_connection
                from api.routers.capsules import _build_capsules
                conn = get_db_connection()
                try:
                    capsules = _build_capsules(conn, None)
                    logger.info("Pre-computed %d capsules on startup", len(capsules))
                finally:
                    conn.close()
            except Exception:
                logger.warning("Failed to pre-compute capsules", exc_info=True)
        threading.Thread(target=_precompute_capsules, daemon=True).start()

    # WAL checkpoint thread — periodically truncates the WAL to keep it from
    # ballooning on long-running deployments. Skip if interval <= 0.
    wal_minutes = int(config_number(_FULL_CONFIG.get("performance", {}) or {}, "wal_checkpoint_minutes", default=30, name="performance.wal_checkpoint_minutes"))
    wal_stop = None
    wal_thread = None
    if wal_minutes > 0:
        import threading
        wal_stop = threading.Event()

        def _wal_checkpoint_loop():
            interval = max(60, wal_minutes * 60)
            while not wal_stop.wait(interval):
                try:
                    _wal_checkpoint()
                except Exception:
                    # Broad except: the loop must survive any transient error
                    # (sqlite lock contention, extension load issues, OSError
                    # when the DB file is being moved, etc.). A narrow sqlite3.Error
                    # let non-sqlite exceptions kill the thread silently.
                    logger.warning("WAL checkpoint failed", exc_info=True)

        # daemon=True so the thread doesn't block process exit if join() times out,
        # but we still try to join cleanly on lifespan shutdown.
        wal_thread = threading.Thread(target=_wal_checkpoint_loop, daemon=True, name="wal-checkpoint")
        wal_thread.start()
        logger.info("WAL checkpoint thread enabled (every %d min)", wal_minutes)

    from api.model_cache import start_idle_model_release
    end_idle_model_release = start_idle_model_release()

    # Expose the WAL thread reference so /metrics can report whether it died.
    app.state.wal_thread = wal_thread

    logger.info("Facet API ready")
    # The MCP session manager's task group lives exactly as long as the app. It is
    # entered whatever viewer.mcp.enabled says: run() may be entered only once per
    # manager, so the flag is checked per request (api.agent.server), not here.
    mcp_manager = getattr(app.state, "mcp_session_manager", None)
    if mcp_manager is None:
        yield
    else:
        async with mcp_manager.run():
            yield
    # First: the index build holds the write lock for minutes per index, which every
    # shutdown step below that writes (rating flush, checkpoint) would wait on.
    index_build.stop(INDEX_BUILD_STOP_TIMEOUT_SECONDS)
    end_idle_model_release()
    if wal_stop is not None:
        wal_stop.set()
    if wal_thread is not None:
        # Bound the join so a stuck PRAGMA can't hang shutdown.
        wal_thread.join(timeout=5.0)
    # Flush before the retrain cancellation below: the sync writes comparison
    # rows a retrain would consume, so the writes must land first, and anything
    # the flush itself arms is then swept up by that same cancellation rather
    # than surviving it. After the WAL thread has stopped (no checkpoint
    # competing for the write lock) and before the final checkpoint, so the rows
    # it commits are checkpointed into the main DB file.
    _flush_pending_rating_syncs()
    # Close the change-token sentinels (read-only connections kept open for the life
    # of the process) before the final checkpoint: a reader that is still open when
    # the last read-write connection closes would leave the -wal behind, holding
    # commits the .db file alone does not have.
    from api.change_token import close_change_token_sentinels
    close_change_token_sentinels()
    # Same reason: the image routes' idle read-only connections.
    from api.read_pool import close_read_pool
    close_read_pool()
    # Disarm any ranker retrain waiting out its idle window: starting a
    # multi-minute train as the process goes away helps nobody, and the pending
    # counter is persisted, so the comparisons survive to trigger the next one.
    from optimization.auto_retrain import cancel_pending_retrains
    cancelled_retrains = cancel_pending_retrains()
    if cancelled_retrains:
        logger.info("Cancelled %d armed ranker retrain(s) on shutdown", cancelled_retrains)
    # One-time WAL checkpoint on clean shutdown so the next start doesn't
    # inherit a bloated -wal file. Always runs: wal_checkpoint_minutes governs only
    # the periodic thread above. Best-effort: a failure here is logged but never
    # blocks shutdown.
    _final_wal_checkpoint()
    # Shutdown: clean up plugin thread pool
    from plugins import get_plugin_manager
    _plugin_mgr = get_plugin_manager()
    if _plugin_mgr is not None:
        _plugin_mgr.shutdown()


def create_app() -> FastAPI:
    """FastAPI application factory."""
    if os.environ.get(CONFIGURE_LOGGING_ENV) == "1":
        configure_logging()

    # Once per worker process, whichever way the server was launched: the
    # factory is the one place every launch (viewer.py, `uvicorn api:create_app
    # --factory`, Docker) goes through.
    from api.auth import open_install_exposure_warning
    exposure_warning = open_install_exposure_warning(os.environ.get(BIND_HOST_ENV))
    if exposure_warning:
        logger.warning("%s", exposure_warning)

    from api.db_helpers import warm_schema_caches
    docs_enabled = _api_docs_enabled()
    app = FastAPI(
        title="Facet API",
        description="Multi-dimensional photo analysis engine API",
        version="1.0.0",
        lifespan=lifespan,
        # The interactive docs hand the complete route inventory, request models
        # and response shapes to anyone who can reach the server — on a
        # password-protected install that contradicts the "disabled feature
        # ⇒ 404" posture, so they are off unless a developer explicitly turns
        # them on. dump_openapi.py does not need the routes (it calls
        # app.openapi() directly), so npm run gen:api is unaffected.
        docs_url="/api/docs" if docs_enabled else None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
        # Before every route: the cached schema probes that handlers read
        # synchronously are filled on a worker thread, never on the event loop.
        dependencies=[Depends(warm_schema_caches)],
    )

    from api.config import _FULL_CONFIG, config_number

    # Install the licensing policy for this server. set_policy is in-process only;
    # spawned facet.py children inherit commercial mode through
    # api.config.child_process_env (FACET_LICENSING_MODE).
    import licensing
    pol = licensing.resolve_policy(_FULL_CONFIG)
    licensing.set_policy(pol.mode, pol.allow_unclear)

    # The AI-edit import refuses an oversized body while it streams in, not after buffering it.
    # Added first, so it is the innermost middleware: its receive is the one the route reads
    # (a BaseHTTPMiddleware outside it would turn its 413 into a 400 parse error).
    from api.routers.ai_edits import IMPORT_ROUTE, ImportBodyLimit
    app.add_middleware(ImportBodyLimit)

    # Body cap for every other route, declared or streamed. Pure ASGI like ImportBodyLimit,
    # so its 413 raised mid-read reaches the route as an HTTPException, not a parse error.
    from api.routers.lightroom import IMPORT_ROUTE as LIGHTROOM_IMPORT_ROUTE
    from api.routers.webdav import DAV_PREFIX
    app.add_middleware(RequestBodyCapMiddleware,
                       exempt_paths=(IMPORT_ROUTE, LIGHTROOM_IMPORT_ROUTE, DAV_PREFIX),
                       exempt_prefixes=(DAV_PREFIX + "/",))

    # Inside every BaseHTTPMiddleware below: each re-sends the body as a stream of unknown
    # length, which would hide a small answer from the size floor.
    from api import compression
    from api.agent import MCP_PATH
    if compression.COMPRESSION_AVAILABLE:
        app.add_middleware(compression.CompressionMiddleware, exempt_prefixes=(DAV_PREFIX, MCP_PATH))
    else:
        logger.warning("Responses are sent uncompressed: starlette is older than 1.5.0; "
                       "run `pip install -U fastapi starlette`")

    from api.library_upgrade import LibraryUpgradeGate
    app.add_middleware(LibraryUpgradeGate)

    # Request logging middleware — requests slower than the configured
    # threshold (performance.slow_request_ms) are logged at WARNING.
    slow_request_ms = int(config_number(_FULL_CONFIG.get("performance", {}) or {}, "slow_request_ms", default=1000, name="performance.slow_request_ms"))
    app.add_middleware(RequestLoggingMiddleware, slow_request_ms=slow_request_ms)

    # CORS middleware — origins from scoring_config.json viewer.allowed_origins
    default_origins = ["http://localhost:4200", "http://localhost:5000"]
    allowed_origins = _FULL_CONFIG.get("viewer", {}).get("allowed_origins", default_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Security headers — safe headers always on; CSP + HSTS configurable via
    # viewer.security_headers (CSP defaults to a SPA-safe policy, HSTS opt-in).
    sec_headers = _FULL_CONFIG.get("viewer", {}).get("security_headers", {})
    app.add_middleware(
        SecurityHeadersMiddleware,
        csp=sec_headers.get("content_security_policy", DEFAULT_CSP),
        hsts=bool(sec_headers.get("hsts", False)),
    )

    # Exception handlers — uniform JSON error responses + server-side logging.
    from api.sidecar_jobs import ReceiptBusy
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(sqlite3.OperationalError, database_error_handler)
    app.add_exception_handler(OverflowError, database_error_handler)
    app.add_exception_handler(ReceiptBusy, _library_busy_response)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    # Register routers
    from api.routers.health import router as health_router
    from api.routers.auth import router as auth_router
    from api.routers.gallery import router as gallery_router
    from api.routers.thumbnails import router as thumbnails_router
    from api.routers.filter_options import router as filter_options_router
    from api.routers.faces import router as faces_router
    from api.routers.ignored_faces import router as ignored_faces_router
    from api.routers.face_matches import router as face_matches_router
    from api.routers.persons import router as persons_router
    from api.routers.merge_suggestions import router as merge_suggestions_router
    from api.routers.comparison import router as comparison_router
    from api.routers.stats import router as stats_router
    from api.routers.scan import router as scan_router
    from api.routers.i18n import router as i18n_router
    from api.routers.search import router as search_router
    from api.routers.albums import router as albums_router
    from api.routers.shared_media import router as shared_media_router, SharedAlbumNoStoreMiddleware
    app.add_middleware(SharedAlbumNoStoreMiddleware)
    from api.routers.proofing import router as proofing_router
    from api.routers.critique import router as critique_router
    from api.routers.burst_culling import router as burst_culling_router
    from api.routers.plugins import router as plugins_router
    from api.routers.memories import router as memories_router
    from api.routers.caption import router as caption_router
    from api.routers.manual_tags import router as manual_tags_router
    from api.routers.album_tags import router as album_tags_router
    from api.routers.photo_objects import router as photo_objects_router
    from api.routers.annotations import router as annotations_router
    from api.routers.sets import router as sets_router
    from api.routers.timeline import router as timeline_router
    from api.routers.places import router as places_router
    from api.routers.map import router as map_router
    from api.routers.manual_faces import router as manual_faces_router
    from api.routers.capsules import router as capsules_router
    from api.routers.folders import router as folders_router
    from api.routers.export import router as export_router
    from api.routers.lightroom import router as lightroom_router
    from api.routers.ranker import router as ranker_router
    from api.routers.scenes import router as scenes_router
    from api.routers.saliency import router as saliency_router
    from api.routers.histogram import router as histogram_router
    from api.routers.social_crop import router as social_crop_router
    from api.routers.portfolio import router as portfolio_router
    from api.routers.cull_preview import router as cull_preview_router
    from api.routers.frame import router as frame_router
    from api.routers.webdav import router as webdav_router
    from api.routers.immich import router as immich_router
    from api.routers.immich_diagnostics import router as immich_diagnostics_router
    from api.routers.updates import router as updates_router
    from api.routers.mcp_tokens import access_router as mcp_access_router, router as mcp_tokens_router
    from api.routers.addons import router as addons_router
    from api.routers.ai_edits import router as ai_edits_router
    from api.routers.made_from import router as made_from_router

    from api.routers.photo_refresh import router as photo_refresh_router
    from api.routers.logical_assets import router as logical_assets_router
    app.include_router(logical_assets_router)
    app.include_router(photo_refresh_router)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(gallery_router)
    app.include_router(ai_edits_router)
    app.include_router(made_from_router)
    app.include_router(thumbnails_router)
    app.include_router(filter_options_router)
    app.include_router(faces_router)
    app.include_router(ignored_faces_router)
    app.include_router(face_matches_router)
    app.include_router(persons_router)
    app.include_router(merge_suggestions_router)
    app.include_router(comparison_router)
    app.include_router(stats_router)
    app.include_router(scan_router)
    app.include_router(i18n_router)
    app.include_router(search_router)
    app.include_router(albums_router)
    app.include_router(shared_media_router)
    app.include_router(proofing_router)
    app.include_router(critique_router)
    app.include_router(burst_culling_router)
    app.include_router(plugins_router)
    app.include_router(memories_router)
    app.include_router(caption_router)
    from api.routers.capture_dates import router as capture_dates_router
    app.include_router(capture_dates_router)
    from api.routers.organization_history import router as organization_history_router
    app.include_router(organization_history_router)

    from api.routers.stacks import router as stacks_router
    app.include_router(stacks_router)
    app.include_router(manual_tags_router)
    app.include_router(album_tags_router)
    app.include_router(photo_objects_router)
    app.include_router(annotations_router)
    app.include_router(sets_router)
    app.include_router(timeline_router)
    app.include_router(map_router)
    app.include_router(manual_faces_router)
    app.include_router(places_router)
    app.include_router(capsules_router)
    app.include_router(folders_router)
    app.include_router(export_router)
    app.include_router(lightroom_router)
    app.include_router(ranker_router)
    app.include_router(updates_router)
    app.include_router(scenes_router)
    app.include_router(saliency_router)
    app.include_router(histogram_router)
    app.include_router(social_crop_router)
    app.include_router(portfolio_router)
    app.include_router(cull_preview_router)
    app.include_router(frame_router)
    app.include_router(webdav_router)
    app.include_router(immich_router)
    app.include_router(immich_diagnostics_router)
    app.include_router(mcp_tokens_router)
    app.include_router(mcp_access_router)
    app.include_router(addons_router)

    # Agent (MCP) endpoint: POST /mcp. Appended here, before the SPA catch-all below.
    # An install upgraded without re-running `pip install -r requirements.txt` has no
    # `mcp` package: leave the feature off instead of failing to start the viewer.
    from api.config import set_mcp_available
    agent_paths: tuple[str, ...] = ()
    try:
        from api.agent.bridge import TabRegistry
        from api.agent.server import mount_agent
        from api.routers.mcp_bridge import router as mcp_bridge_router
        from api.routers.mcp_inpage import router as mcp_inpage_router, ui_router as mcp_ui_router
    except ImportError as ex:
        logger.warning("Agent (MCP) endpoint unavailable: %s; run `pip install -r requirements.txt`", ex)
        set_mcp_available(False)
        app.state.mcp_session_manager = None
    else:
        set_mcp_available(True)
        app.state.tab_registry = TabRegistry()
        app.include_router(mcp_bridge_router)
        app.include_router(mcp_inpage_router)
        app.include_router(mcp_ui_router)
        app.state.mcp_session_manager = mount_agent(app)
        agent_paths = (MCP_PATH,)

    # Outermost, so nothing answers before it: the macOS app's key (see api/access_key.py).
    from api.access_key import ACCESS_KEY_ENV, AccessKeyGate
    if os.environ.get(ACCESS_KEY_ENV):
        app.add_middleware(AccessKeyGate, key=os.environ[ACCESS_KEY_ENV], open_paths=agent_paths)

    # Check for plaintext passwords at startup
    from api.auth import check_legacy_password_warnings
    check_legacy_password_warnings()

    # Initialise plugin manager (global singleton + router reference)
    from plugins import init_global_plugin_manager
    from api.routers.plugins import init_plugin_manager
    init_plugin_manager(init_global_plugin_manager(config=_FULL_CONFIG))

    # Mount Angular static files (production)
    client_dist = os.path.join(_project_root, 'client', 'dist', 'client', 'browser')
    if os.path.isdir(client_dist):
        index_html = os.path.join(client_dist, 'index.html')
        client_dist_real = os.path.realpath(client_dist)

        # The service-worker control files and the app shell must revalidate on
        # every request; a heuristically cached ngsw.json / ngsw-worker.js leaves
        # an installed PWA stuck on a stale build.
        spa_no_cache_files = frozenset(
            {'ngsw-worker.js', 'ngsw.json', 'safety-worker.js', 'worker-basic.min.js', 'index.html'}
        )

        spa_files = StaticFiles(directory=client_dist)

        def _serve_spa_file(file_path, request):
            """The file with its cache rule, or 304 when the browser already holds it."""
            response = spa_files.file_response(file_path, os.stat(file_path), request.scope)
            name = os.path.basename(file_path)
            if name in spa_no_cache_files:
                response.headers['Cache-Control'] = 'no-cache'
            elif HASHED_BUILD_FILE.search(os.path.relpath(file_path, client_dist_real).replace(os.sep, '/')):
                response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
            return response

        # Serve static assets (JS, CSS, images) from the dist directory
        app.mount("/assets", StaticFiles(directory=os.path.join(client_dist, "assets")), name="assets") if os.path.isdir(os.path.join(client_dist, "assets")) else None

        # SPA catch-all: return index.html for any non-API route
        @app.get("/{path:path}", include_in_schema=False)
        async def spa_fallback(path: str, request: Request):
            if path == "api" or path.startswith("api/"):
                raise HTTPException(status_code=404)
            # Serve static files if they exist (JS chunks, CSS, etc.)
            resolved = os.path.realpath(os.path.join(client_dist, path))
            if not resolved.startswith(client_dist_real + os.sep):
                return _serve_spa_file(index_html, request)
            if os.path.isfile(resolved):
                return _serve_spa_file(resolved, request)
            # Otherwise return index.html for client-side routing
            return _serve_spa_file(index_html, request)

    return app
