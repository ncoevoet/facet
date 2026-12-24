"""What the viewer answers while it upgrades a library of an older release.

The upgrade (``db.thumbnails``) runs on the thread of ``api.schema_startup``. Until it ends
the thumbnails are in two places and writes would wait for minutes, so nothing but the
paths below reaches a route: a browser gets a page that reloads itself and shows the
progress, everything else the same 503 ``library_busy`` as a write during an index build.
"""

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from api.db_helpers import LIBRARY_BUSY_DETAIL, LIBRARY_BUSY_RETRY_AFTER_SECONDS
from api.localized_page import localized, preferred_language, text_page
from api.routers.health import LIVENESS_PATH
from api.schema_startup import UPGRADE_FAILED, UPGRADE_READY, library_upgrade_status, upgrade_lock_blocked

# None of these opens the library. The macOS app polls the scan status and stops the viewer without it.
OPEN_PATHS = frozenset({LIVENESS_PATH, '/api/scan/status'})
OPEN_PREFIX = '/api/i18n/'
_PAGE_RELOAD_SECONDS = 3


class LibraryUpgradeGate:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] not in ('http', 'websocket'):
            await self.app(scope, receive, send)
            return
        status = library_upgrade_status()
        if status['state'] == UPGRADE_READY or scope['path'] in OPEN_PATHS or scope['path'].startswith(OPEN_PREFIX):
            await self.app(scope, receive, send)
            return
        if scope['type'] == 'websocket':
            await send({'type': 'websocket.close', 'code': 1013})
            return
        headers = HTTPConnection(scope).headers
        if scope['method'] == 'GET' and 'text/html' in headers.get('accept', ''):
            blocked = status['state'] == UPGRADE_FAILED and upgrade_lock_blocked()
            response = self._page(preferred_language(headers.get('accept-language', '')), status,
                                  'lock_folder' if blocked else status['state'])
        else:
            response = JSONResponse({'detail': LIBRARY_BUSY_DETAIL}, status_code=503,
                                    headers={'Retry-After': str(LIBRARY_BUSY_RETRY_AFTER_SECONDS)})
        await response(scope, receive, send)

    @staticmethod
    def _page(lang, status, message):
        paragraphs = [localized(lang, 'library_upgrade', 'intro'), localized(lang, 'library_upgrade', message)]
        if status['progress'] is not None:
            paragraphs.append(f"{status['progress']} %")
        return text_page(lang, paragraphs, 503, {'Refresh': str(_PAGE_RELOAD_SECONDS), 'Cache-Control': 'no-store'})
