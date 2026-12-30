"""Out-of-process add-ons: a manifest on disk names a tool, and an add-on token limits it over ``/mcp``.

The operator (or the add-on's own installer) places ``<facet data>/addons/<id>/addon.json``; Facet only
reads it. *Facet data* is the folder that holds the database. Facet starts nothing and connects to nothing
here: the add-on runs by itself and calls ``/mcp`` with a token minted for it.

A token carries the permissions its manifest asked for when it was minted. On every call it may do what
BOTH the token and the manifest allow, so an edited manifest can narrow a token but never widen it. A
removed one only suspends the token: it works again if the manifest comes back, so revoke it to end it.
Manifests are read when they are needed and never cached, so there is nothing to reload. Everything fails
closed: a manifest that breaks a rule is refused as a whole, with its reason.
"""

import ipaddress
import json
import os
import re
from dataclasses import dataclass
from typing import Collection, Mapping, Optional
from urllib.parse import urlsplit

from db.connection import DEFAULT_DB_PATH

FACET_API = 1
MANIFEST_NAME = "addon.json"
MAX_MANIFEST_BYTES = 64 * 1024
# The id is also the folder name: no separator, no leading dot, so it can never name another folder.
ID_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
MAX_NAME_LENGTH = 64
MAX_VERSION_LENGTH = 32
MAX_PAGE_LENGTH = 2000
# Printable ASCII. Facet adds the query itself, and a browser reads a backslash as a slash.
_PAGE_RE = re.compile(r"https?://[!-~]+")
_HOST_RE = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*\.?")
# A browser reads a name whose last part is a number as an IPv4 address.
_NUMBER_LAST_RE = re.compile(r"(.*\.)?([0-9]+|0x[0-9a-f]*)\.?")
_KEYS = frozenset({"id", "name", "version", "facet_api", "permissions", "page"})

# What each manifest permission lets an add-on call. The one table: a tool that is not named here is out of
# reach for every add-on. Never name a destructive tool or a ``ui_*`` one (a test refuses both). A tool here
# may still offer to show its result in the open tab or to read its selection: ``show.call_tab`` refuses that
# at run time. A tool whose answer shows library data must hold it back without ``photos.read``, as
# ``set_location`` does (``tools_common.reads_photos``); ``resolve_target`` already refuses filters and the
# selection then. ``ratings.write`` holds the batch tools only: each call is one entry of the undo history,
# where the per-photo tools write one per photo and would push the user's own out of it.
PERMISSION_TOOLS: Mapping[str, frozenset[str]] = {
    "photos.read": frozenset({"status", "search_photos", "get_photo", "filter_options", "list_albums",
                              "get_thumbnail", "contact_sheet", "list_sets", "get_set", "semantic_search"}),
    "gps.write": frozenset({"status", "set_location"}),
    "dates.write": frozenset({"status", "set_capture_dates"}),
    "ratings.write": frozenset({"status", "batch_set_rating", "batch_set_favorite", "batch_set_rejected"}),
    "tags.write": frozenset({"status", "add_tags", "remove_tags"}),
    "annotations.write": frozenset({"status", "get_annotations", "set_annotations", "clear_annotations"}),
    "made_from.write": frozenset({"status", "link_made_from"}),
    "captions.write": frozenset({"status", "set_caption"}),
    "albums.write": frozenset({"status", "create_album", "album_add_photos", "album_remove_photos"}),
    "sets.write": frozenset({"status", "override_sequence", "clear_sequence_override"}),
}
WRITE_PERMISSIONS = PERMISSION_TOOLS.keys() - {"photos.read"}


@dataclass(frozen=True)
class Refused:
    """Why a manifest was refused, for the person who placed it. Always our own words, never an exception's text."""

    reason: str


@dataclass(frozen=True)
class Addon:
    """One valid manifest."""

    id: str
    name: str
    version: str
    permissions: tuple[str, ...]
    # Keys this version does not know. They have no effect and do not refuse the manifest.
    ignored_keys: tuple[str, ...] = ()
    # The add-on's own page. Facet only links to it, with the path of a photo and the language.
    page: Optional[str] = None

    @property
    def writes(self) -> bool:
        return not WRITE_PERMISSIONS.isdisjoint(self.permissions)


def addons_enabled() -> bool:
    """The operator's switch, ``addons.enabled`` (default false)."""
    from api.config import _FULL_CONFIG
    block = _FULL_CONFIG.get("addons")
    return isinstance(block, dict) and block.get("enabled") is True


def addons_dir() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(DEFAULT_DB_PATH)), "addons")


def _is_text(value: object, limit: int) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit and value.isprintable()


def _is_host(host: str) -> bool:
    """Whether a browser can open this host, given in lower case and without the brackets of an IPv6 address."""
    try:
        if ":" in host:
            return ipaddress.IPv6Address(host).scope_id is None
        if _NUMBER_LAST_RE.fullmatch(host):
            ipaddress.IPv4Address(host)
    except ValueError:
        return False
    return _HOST_RE.fullmatch(host) is not None


def _is_page(value: object) -> bool:
    if not isinstance(value, str) or len(value) > MAX_PAGE_LENGTH or not _PAGE_RE.fullmatch(value) \
            or not set(value).isdisjoint("?#\\"):
        return False
    try:
        address = urlsplit(value)
        # Reading the port raises when it is not a number up to 65535.
        return _is_host(address.hostname or "") and "@" not in address.netloc and address.port != 0
    except ValueError:
        return False


def _parse(data: object, folder: str) -> Addon | Refused:
    if not isinstance(data, dict):
        return Refused("the manifest must be a JSON object")
    addon_id = data.get("id")
    if not isinstance(addon_id, str) or not ID_RE.fullmatch(addon_id):
        return Refused("id must be 1 to 64 characters from a-z, 0-9, '.', '_' and '-', starting with a letter or digit")
    if addon_id != folder:
        return Refused("id must equal the name of the folder")
    api = data.get("facet_api")
    if not isinstance(api, int) or isinstance(api, bool) or not 1 <= api <= FACET_API:
        return Refused(f"facet_api must be {FACET_API}, the version this Facet speaks")
    permissions = data.get("permissions")
    if not isinstance(permissions, list) or not permissions or not all(isinstance(p, str) for p in permissions):
        return Refused("permissions must be a list with at least one permission")
    if not set(permissions) <= PERMISSION_TOOLS.keys():
        return Refused("permissions may only hold " + ", ".join(sorted(PERMISSION_TOOLS)))
    for key, limit in (("name", MAX_NAME_LENGTH), ("version", MAX_VERSION_LENGTH)):
        if not _is_text(data.get(key), limit):
            return Refused(f"{key} must be printable text of 1 to {limit} characters")
    page = data.get("page")
    if "page" in data and not _is_page(page):
        return Refused(f"page must be an address of up to {MAX_PAGE_LENGTH} ASCII characters that starts with http:// or https://, "
                       "without a space, a user name, '?', '#' or '\\'")
    ignored = sorted(key[:MAX_NAME_LENGTH] for key in data.keys() - _KEYS if key.isprintable())
    return Addon(addon_id, data["name"].strip(), data["version"].strip(), tuple(sorted(set(permissions))), tuple(ignored),
                 page)


def _folders() -> list[str]:
    """The names of the folders in the add-ons folder, as the disk spells them."""
    names = []
    try:
        with os.scandir(addons_dir()) as entries:
            for entry in entries:
                try:
                    if entry.is_dir():
                        names.append(entry.name)
                except OSError:  # a symlink loop or an unreachable target: keep the name, so that it is refused with a reason
                    names.append(entry.name)
    except OSError:
        return []
    return sorted(names)


def read_manifest(folder: str) -> Addon | Refused:
    """The manifest in ``<add-ons folder>/<folder>``, or why there is none that can be used."""
    try:
        with open(os.path.join(addons_dir(), folder, MANIFEST_NAME), "rb") as handle:
            raw = handle.read(MAX_MANIFEST_BYTES + 1)
    except FileNotFoundError:
        return Refused(f"there is no {MANIFEST_NAME}")
    except OSError:
        return Refused(f"{MANIFEST_NAME} cannot be read")
    if len(raw) > MAX_MANIFEST_BYTES:
        return Refused(f"{MANIFEST_NAME} is larger than {MAX_MANIFEST_BYTES // 1024} KB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return Refused(f"{MANIFEST_NAME} is not UTF-8 text")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):  # broken, a number too long to read, or nested too deeply
        return Refused(f"{MANIFEST_NAME} is not valid JSON")
    return _parse(data, folder)


def get_addon(addon_id: object) -> Optional[Addon]:
    """The usable add-on called ``addon_id``, or None: switched off, not installed, or its manifest is refused."""
    if not isinstance(addon_id, str) or not ID_RE.fullmatch(addon_id) or not addons_enabled():
        return None
    if addon_id not in _folders():  # Windows and macOS would open the folder "Sky" for "sky"
        return None
    found = read_manifest(addon_id)
    return found if isinstance(found, Addon) else None


def list_addons() -> tuple[list[Addon], list[dict[str, str]]]:
    """``(usable, refused)``: every folder in the add-ons folder, the refused ones as ``{folder, reason}``."""
    usable: list[Addon] = []
    refused: list[dict[str, str]] = []
    for folder in _folders():
        found = read_manifest(folder)
        if isinstance(found, Addon):
            usable.append(found)
        else:
            # A folder name need not be valid Unicode, and the response has to be.
            refused.append({"folder": folder.encode("utf-8", "replace").decode("utf-8"), "reason": found.reason})
    return usable, refused


def tools_for(addon_id: str, token_permissions: Collection[str]) -> Optional[frozenset[str]]:
    """The tools a token of ``addon_id`` may call now, or None when the add-on is not usable."""
    addon = get_addon(addon_id)
    if addon is None:
        return None
    return frozenset().union(*(PERMISSION_TOOLS[p] for p in addon.permissions if p in token_permissions))
