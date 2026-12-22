"""Gzip for the viewer's text responses: JSON, JavaScript, CSS and HTML.

Images, fonts, archives and RAW downloads are already compressed, and an event stream must
reach the browser as it is written, so they are never touched. Neither are the protocol
endpoints passed as ``exempt_prefixes``: WebDAV and MCP clients talk to those directly.
"""

import inspect

from starlette.middleware import gzip

# Under one network packet, compressing saves no round trip.
MINIMUM_BYTES = 1024
# Level 9, Starlette's default, takes about four times as long as 5 for a page 5% smaller.
COMPRESSION_LEVEL = 5
# Starlette 1.5.0 added the exclusion list. Without it every photo and RAW download would be
# compressed again, so an older one serves everything uncompressed. Before 0.46 it has no default
# list either, and this module must still import.
COMPRESSION_AVAILABLE = "exclude_content_types" in inspect.signature(gzip.GZipMiddleware.__init__).parameters
EXCLUDED_CONTENT_TYPES = (*getattr(gzip, "DEFAULT_EXCLUDED_CONTENT_TYPES", ()),
                          "image/*", "font/*", "application/octet-stream")


class CompressionMiddleware(gzip.GZipMiddleware):
    """``GZipMiddleware`` with Facet's thresholds, skipping ``exempt_prefixes`` and what is below them."""

    def __init__(self, app, exempt_prefixes: tuple[str, ...] = ()):
        super().__init__(app, minimum_size=MINIMUM_BYTES, compresslevel=COMPRESSION_LEVEL,
                         exclude_content_types=EXCLUDED_CONTENT_TYPES)
        self._exempt_prefixes = exempt_prefixes

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if any(path == prefix or path.startswith(prefix + "/") for prefix in self._exempt_prefixes):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)
