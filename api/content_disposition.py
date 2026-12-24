"""The `Content-Disposition` value of a file the viewer sends for download."""

import ntpath
import os
import re
from urllib.parse import quote

_UNSAFE = re.compile(r'[\x00-\x1f\x7f"\\]')


def stored_stem(db_path: str) -> str:
    """The file name of a stored path, without its extension.

    A library scanned on Windows stores backslashes, which ``os.path`` does not split elsewhere.
    """
    return os.path.splitext((ntpath if '\\' in db_path else os.path).basename(db_path))[0]


def attachment_disposition(filename: str) -> str:
    """Quote and control characters become ``_``, so a file name cannot inject header syntax.

    A header holds Latin-1 only, so a name outside ASCII is sent percent-encoded.
    """
    name = _UNSAFE.sub("_", filename)
    if name.isascii():
        return f'attachment; filename="{name}"'
    return f"attachment; filename*=utf-8''{quote(name)}"
