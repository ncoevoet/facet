"""A small page the viewer writes itself, for a browser that cannot be given the gallery."""

import re
from html import escape

from starlette.responses import HTMLResponse

from api.routers.i18n import _load_translations
from i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES


def preferred_language(accept_language: str) -> str:
    for part in accept_language.split(','):
        # The whole language subtag: "kok" (Konkani) is not "ko".
        code = re.split('[-_]', part.split(';')[0].strip())[0].lower()
        if code in SUPPORTED_LANGUAGES:
            return code
    return DEFAULT_LANGUAGE


def _translated(lang: str, path: tuple[str, ...]) -> str:
    node: object = _load_translations(lang)
    for part in path:
        node = node.get(part) if isinstance(node, dict) else None
    return node if isinstance(node, str) else ''


def localized(lang: str, *path: str) -> str:
    return _translated(lang, path) or _translated(DEFAULT_LANGUAGE, path)


def text_page(lang: str, paragraphs: list[str], status_code: int, headers: dict[str, str] | None = None) -> HTMLResponse:
    body = ''.join(f'<p>{escape(text)}</p>' for text in paragraphs)
    return HTMLResponse(
        f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>Facet</title>'
        '<meta name="viewport" content="width=device-width"><meta name="color-scheme" content="light dark">'
        f'<body style="font:16px system-ui;margin:3em auto;padding:0 1em;max-width:32em">{body}</body></html>',
        status_code=status_code, headers=headers)
