"""
Entry point for the FastAPI API server.

Usage:
    python viewer.py                    # Normal start
    python viewer.py --workers 4        # Several server processes
    python viewer.py --reload           # For developers: restart after a .py edit

Or directly with uvicorn:
    uvicorn api:create_app --factory --reload --port 5000
"""

import os
import sys
import argparse

# Ensure the script's directory is in Python path for local imports
_script_dir = os.path.dirname(os.path.abspath(__file__))
if _script_dir not in sys.path:
    sys.path.insert(0, _script_dir)

import library_telemetry  # noqa: E402,F401  (before any library that reads these variables)

# uvicorn waits for every in-flight request before a worker exits, by default
# forever, so one request that never finishes (a stalled MCP call, say) hung a
# --reload, Ctrl+C or container stop while new requests queued behind it.
GRACEFUL_SHUTDOWN_SECONDS = 5

def main():
    parser = argparse.ArgumentParser(description='Facet API Server')
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT', 5000)),
                        help='Port to listen on (default: 5000)')
    parser.add_argument('--host', default='0.0.0.0', help='Host to bind to (default: 0.0.0.0)')
    parser.add_argument('--workers', type=int, default=1, help='Number of server processes (default: 1)')
    parser.add_argument('--reload', action='store_true',
                        help='For developers: restart the server when a .py file changes. '
                             'Checks every .py file under this folder all the time; not with --workers')
    parser.add_argument('--production', action='store_true',
                        help='Accepted for existing service files: this is the normal start now')
    args = parser.parse_args()
    if args.reload and args.workers > 1:
        parser.error('--reload runs a single server process: leave out --workers')

    from api import BIND_HOST_ENV, CONFIGURE_LOGGING_ENV, configure_logging
    configure_logging()
    # uvicorn serves from processes it spawns (each --workers worker, the --reload
    # child); they inherit the environment, and the app factory configures their
    # logging from this flag, so the app's INFO lines reach the log there too.
    os.environ[CONFIGURE_LOGGING_ENV] = "1"
    # The same inheritance carries the bind address to the factory, which warns
    # when an install with no viewer.password is reachable beyond this machine.
    # It is not decided here: importing the auth module would run the config
    # bootstrap in this launcher too, doubling its warnings and, under --reload,
    # taking the reloader down on a broken config the child merely survives.
    os.environ[BIND_HOST_ENV] = args.host

    import uvicorn

    # Disable uvicorn's access log: its default format records the full request
    # line including the query string, which would leak share/frame/scan tokens
    # (passed as query params) into plaintext logs. The app's own
    # RequestLoggingMiddleware logs the path only.
    uvicorn.run(
        "api:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        workers=args.workers,
        reload=args.reload,
        reload_dirs=[_script_dir] if args.reload else None,
        access_log=False,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )


if __name__ == '__main__':
    main()
