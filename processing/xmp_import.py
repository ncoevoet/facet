"""Import external XMP sidecar metadata back into Facet's database.

The reverse of :mod:`processing.xmp_export`: read ``<image>.xmp`` written by
darktable / Lightroom / etc. and fold ratings, picks and keywords back into the
``photos`` table. Pure stdlib XML — no exiftool needed (sidecars are plain XMP).

Facet decisions apply on explicit import when standard review fields agree or
are absent. A mismatch indicates an external editor changed standard fields
while preserving Facet's private tag; those standard fields then follow the
legacy timestamp gate and the stale private decision is ignored. A decision
that rides with standard fields follows the same timestamp gate, unless the
photo has no review state yet (no stars, favourite, Keep or reject), so a
stale export cannot revert a decision made in Facet after a later scan.
Manual GPS overrides (including clears) import only where no manual override
exists, unless the caller requests ``overwrite_manual_gps=True``; they never use
scanned_at as a proxy for the time of a manual edit. Missing/invalid new fields
preserve state. If both primary and fallback sidecars exist, read the most
recently modified file. If that is ``<image>.facet.xmp`` and it holds no review, stars,
label and decision come from ``<image>.xmp``, with their date (``_editor_review``).

Conflict policy for untracked rows (no review edit receipt): ratings / labels
apply **newest-wins** by ``xmp:MetadataDate`` (falling back to the sidecar file
mtime) versus the photo's ``scanned_at``; when the photo has no ``scanned_at``,
the sidecar wins. Stars that Facet made from the score (``facet:ScoreRating``) are
nobody's rating: the stars held in the database stay. A row with no review at all (no stars, favourite, Keep or
reject) takes the sidecar whatever its age: it has nothing to protect. A row with receipts is judged by its receipt clocks instead,
so a rescan never hides a sidecar edited after the last Facet review edit. Keywords
never touch ``photos.tags`` (the tagger owns that column and rewrites it on every
retag): the foreign ones are stored in ``photo_manual_tags`` with
``source='xmp'`` and are never lost to a retag. A keyword is foreign unless it
already is one of the photo's AI tags or a person name of the photo. Explicit
Lightroom hierarchy paths import separately with stable catalog identities;
flat pipe/slash names never imply a hierarchy. Generated paths carry separate
provenance, while user assignments and removal intent stay protected.

Review edits after schema upgrade have per-field clocks in photo_metadata_edits,
covering direct global/per-user SQL writes and explicit resets. An older packet
cannot replace a changed review field unless overwrite_review=True; review
changes are refused together to preserve Keep/reject invariants. XMP receipts
record the changed fields and source packet, not a guessed human author. Old
untracked rows that hold a review retain the legacy scan-time policy with an explicit diagnostic;
no pre-upgrade edit timestamps are invented. dry_run=True returns a read-only
plan. Apply reads the files afresh before taking the writer lock and checks
that its database snapshot is still current before writing. After two plans
that an edit made stale, it makes the last one under the lock.

By default imports write
the global ``photos.*`` rating columns; pass ``user_id`` (CLI ``--user``) in
multi-user mode to read and write that user's ``user_preferences`` ratings
instead. Keywords always go to the global ``photo_manual_tags`` (tags are not
per-user); ``user_id`` is recorded as ``created_by``.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

from db.connection import select_in_chunks
from db.manual_tags import (
    MAX_TAGS_PER_PHOTO,
    SOURCE_XMP,
    ManualTagError,
    insert_manual_tag,
    is_ai_tag,
    load_manual_tags_map,
    normalize_manual_tag,
)
from db.keyword_hierarchy import HierarchyError, ImportVocabulary, parse_imported_path, plan_path_import
from db.metadata_edits import REVIEW_FIELDS, record_sidecar_receipt
from db.transactions import savepoint
from processing.rating_writer import upsert_rating_state
from processing.xmp_export import (
    FAVORITE_TAKEN_BACK,
    HIER_CATEGORY,
    HIER_PEOPLE,
    LABEL_FAVORITE,
    LABEL_REJECTED,
    NS_DC,
    NS_EXIF,
    NS_FACET,
    NS_LR,
    NS_RDF,
    NS_XMP,
    _parse_xmp,
    coordinate_degrees,
    is_score_rating,
    newest_sidecar,
    sidecar_scope,
    valid_coordinate_pair,
)
from processing.xmp_keywords import keyword_key, parse_keyword_state
from utils.image_loading import WATCHABLE_IMAGE_EXTENSIONS

logger = logging.getLogger(__name__)
_WINDOWS = os.name == "nt"

# Field groups an import may select; the CLI validates against the same tuple.
SIDECAR_FIELDS = ('review', 'gps', 'keywords')


def _find_scalar(root, qname: str):
    """Return a scalar XMP value written either as an attribute (darktable) or
    as a child element (exiftool), or ``None``."""
    for el in root.iter():
        if qname in el.attrib:
            return el.attrib[qname]
    for el in root.iter(qname):
        if el.text and el.text.strip():
            return el.text.strip()
    return None


def _find_subjects(root) -> list[str]:
    """Collect ``dc:subject`` keywords from every ``rdf:Bag`` in the packet."""
    subjects: list[str] = []
    for subject in root.iter(f"{{{NS_DC}}}subject"):
        for li in subject.iter(f"{{{NS_RDF}}}li"):
            if li.text and li.text.strip():
                subjects.append(li.text.strip())
    return subjects


def _parse_date(value):
    """Parse an XMP / SQL timestamp into a datetime, or ``None``."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _to_epoch(dt) -> float | None:
    """Epoch seconds for a datetime (naive values are assumed UTC)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _gps_override(root):
    state = _find_scalar(root, f"{{{NS_FACET}}}GPSState")
    if state not in {"set", "cleared"}:
        return None
    latitude = _find_scalar(root, f"{{{NS_EXIF}}}GPSLatitude")
    longitude = _find_scalar(root, f"{{{NS_EXIF}}}GPSLongitude")
    # Editors may retain the private clear marker when adding standard GPS.
    # Only an absent/blank pair is an unambiguous clear; partial/invalid
    # coordinates must never delete the destination location.
    if state == "cleared" and not (latitude or "").strip() and not (longitude or "").strip():
        return (None, None)
    lat = coordinate_degrees(latitude, "NS")
    lon = coordinate_degrees(longitude, "EW")
    return (lat, lon) if valid_coordinate_pair(lat, lon) else None


def parse_sidecar(path: str):
    """Parse an XMP sidecar into a dict of Facet fields, or ``None`` on error.

    Maps ``xmp:Rating`` (−1 → rejected, 0-5 → stars), ``xmp:Label`` (Red →
    rejected, Yellow → favorite), ``dc:subject`` → tags, and ``xmp:MetadataDate``.
    Stars marked as made from the score read as none, and without ``has_stars`` the
    packet says nothing about the rating.
    """
    try:
        with open(path, "rb") as handle:
            data = handle.read()
        return _parse_sidecar_data(data)
    except (ET.ParseError, OSError):
        return None


def _parse_sidecar_data(data: bytes) -> dict:
    root = _parse_xmp(data)
    rating_raw = _find_scalar(root, f"{{{NS_XMP}}}Rating")
    label = _find_scalar(root, f"{{{NS_XMP}}}Label")
    metadata_date = _find_scalar(root, f"{{{NS_XMP}}}MetadataDate")
    decision = _find_scalar(root, f"{{{NS_FACET}}}ReviewDecision")
    if decision not in {"kept", "rejected", "undecided"}:
        decision = None
    score_stars = is_score_rating(rating_raw, _find_scalar(root, f"{{{NS_FACET}}}ScoreRating"))

    favorite_mark = _find_scalar(root, f"{{{NS_FACET}}}Favorite")

    invalid_rating = False
    star_rating = 0
    is_rejected = False
    is_favorite = False
    if rating_raw is not None and not score_stars:
        try:
            value = int(float(rating_raw))
        except (ValueError, OverflowError):
            value = 0
            invalid_rating = True
        if value < 0:
            is_rejected = True
        else:
            star_rating = max(0, min(5, value))
    if label == LABEL_REJECTED:
        is_rejected = True
    elif label == LABEL_FAVORITE:
        is_favorite = True

    raw_hierarchy_state = _find_scalar(root, f"{{{NS_FACET}}}HierarchyState")
    hierarchy_state = parse_keyword_state(raw_hierarchy_state)
    return {
        "keyword_state": parse_keyword_state(_find_scalar(root, f"{{{NS_FACET}}}KeywordState")),
        "hierarchy_state": hierarchy_state,
        "hierarchy_state_invalid": raw_hierarchy_state is not None and hierarchy_state is None,
        "hierarchy_paths": [li.text for subject in root.iter(f"{{{NS_LR}}}hierarchicalSubject")
                            for li in subject.iter(f"{{{NS_RDF}}}li") if li.text is not None],
        "review_decision": decision,
        "gps": _gps_override(root),
        "star_rating": star_rating,
        "is_favorite": is_favorite,
        "is_rejected": is_rejected,
        "tags": _find_subjects(root),
        "metadata_date": _parse_date(metadata_date),
        # A Facet export leaves the rating out when the account never gave one; its
        # cleared rating is a 0.
        "has_stars": not score_stars and (rating_raw is not None or decision is None),
        "has_rating": (label is not None or favorite_mark == FAVORITE_TAKEN_BACK
                       or (decision if score_stars else rating_raw) is not None),
        "invalid_rating": invalid_rating,
    }


class _SidecarChanged(Exception):
    """The selected file no longer describes the packet that was read."""


def _sidecar_identity(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _current_identity(path: str):
    if _WINDOWS:
        # Windows' path stat can expose creation time as st_ctime_ns while
        # fstat exposes metadata change time. Compare like with like without
        # reading the replacement's content or using its clock.
        with open(path, "rb") as handle:
            return _sidecar_identity(os.fstat(handle.fileno()))
    return _sidecar_identity(os.stat(path))


@dataclass(slots=True)
class _Snapshot:
    parsed: dict
    mtime: float
    identity: tuple[int, int, int, int, int]


def _read_sidecar_snapshot(path: str) -> _Snapshot:
    """Pair packet bytes with their own mtime and reject a detected change."""
    with open(path, "rb") as handle:
        opened = os.fstat(handle.fileno())
        data = handle.read()
    parsed = _parse_sidecar_data(data)
    identity = _sidecar_identity(opened)
    if _current_identity(path) != identity:
        raise _SidecarChanged
    return _Snapshot(parsed, opened.st_mtime, identity)


def _holds_review(parsed: dict) -> bool:
    return parsed["has_rating"] or parsed["review_decision"] is not None


def _read_failure(ex: Exception) -> str:
    """The diagnostic reason of a sidecar that ``_read_sidecar_snapshot`` could not read."""
    if isinstance(ex, _SidecarChanged):
        return "sidecar_changed_during_read"
    return "sidecar_inspection_failed" if isinstance(ex, OSError) else "unparseable_sidecar"


def _editor_review(image_path: str, sidecar: str, parsed: dict,
                   diagnostics: list[dict]) -> _Snapshot | None:
    """The review of ``<image>.xmp`` where Facet's own newer ``sidecar`` holds none.

    Without ExifTool, Facet writes ``<image>.facet.xmp`` beside an editor's sidecar and,
    for a photo nobody reviewed, no review into it. That is no reason to pass over the
    rating the editor's file still holds. None: there is none, or it cannot be read,
    which ``diagnostics`` then tells.
    """
    if not sidecar.endswith(".facet.xmp") or _holds_review(parsed):
        return None
    editors = image_path + ".xmp"
    try:
        review = _read_sidecar_snapshot(editors)
    except FileNotFoundError:
        return None
    except (ET.ParseError, OSError, _SidecarChanged) as ex:
        reason = _read_failure(ex)
        logger.warning("Importing %s without the review in %s (%s)", image_path, editors, reason)
        diagnostics.append({"field": "review", "reason": reason, "sidecar": editors})
        return None
    return review if _holds_review(review.parsed) else None


def _person_names(conn, paths):
    """Normalized names of the persons recognised in each requested photo."""
    names: dict[str, set[str]] = {}
    for path, name in select_in_chunks(
        conn, "SELECT f.photo_path, pe.name FROM faces f JOIN persons pe ON f.person_id = pe.id "
        "WHERE f.photo_path IN ({placeholders}) AND pe.name IS NOT NULL", paths,
    ):
        try:
            names.setdefault(path, set()).add(normalize_manual_tag(name))
        except ManualTagError:
            continue
    return names


def _foreign_keywords(path: str, ai_tags, keywords: list[str], people, diagnostics=None) -> list[str]:
    """Normalized literal flat keywords, excluding AI tags and person names."""
    foreign: list[str] = []
    for keyword in keywords:
        try:
            tag = normalize_manual_tag(keyword)
        except ManualTagError as ex:
            if diagnostics is not None:
                diagnostics.append({"field": "keywords", "value": keyword, "reason": "invalid_keyword", "detail": str(ex)})
            logger.warning("Ignoring XMP keyword %r on %s: %s", keyword, path, ex)
            continue
        if is_ai_tag(ai_tags, tag) or tag in foreign:
            if diagnostics is not None:
                diagnostics.append({"field": "keywords", "value": keyword, "reason": "ai_or_duplicate"})
            continue
        if tag not in people:
            foreign.append(tag)
        elif diagnostics is not None:
            diagnostics.append({"field": "keywords", "value": keyword, "reason": "person_name"})
    return foreign


def _hierarchy_key(value: str) -> tuple[str, ...] | None:
    """Use node identity for provenance; keep the original spelling for export."""
    try:
        return tuple(name.casefold() for name in parse_imported_path(value))
    except HierarchyError:
        return None


def _image_key(path: str) -> str:
    """Treat case and Unicode normalization variants as one packet filename."""
    return unicodedata.normalize("NFC", os.path.normcase(os.path.abspath(path)).casefold())


def _sidecar_stems(path: str) -> tuple[str, str, str]:
    """Names before .xmp for this image's basename, full and fallback packets.

    IMG.CR2.xmp belongs to IMG.CR2 by full name, so IMG.CR2.jpg must not also
    claim it by basename. The same collision can involve .facet.xmp fallbacks.
    """
    return _image_key(os.path.splitext(path)[0]), _image_key(path), _image_key(path + ".facet")


def _shared_indexed_stems(conn) -> set[str]:
    """Find packet names claimed by multiple photos, including outside scope."""
    first: dict[str, str] = {}
    shared: set[str] = set()
    for (path,) in conn.execute("SELECT path FROM photos"):
        # Keep logical photo owners distinct even when their packet keys alias.
        normalized = os.path.normcase(os.path.abspath(path))
        for stem in _sidecar_stems(path):
            if stem in first and first[stem] != normalized:
                shared.add(stem)
            first[stem] = normalized
    return shared


def _directory_image_claims(directory: str) -> dict[str, set[str]]:
    """Index all sibling image packet names; decoding availability is irrelevant."""
    images: dict[str, set[str]] = {}
    with os.scandir(directory) as entries:
        for entry in entries:
            if (os.path.splitext(entry.name)[1].lower() in WATCHABLE_IMAGE_EXTENSIONS
                    and entry.is_file()):
                normalized = os.path.normcase(os.path.abspath(entry.path))
                for stem in _sidecar_stems(entry.path):
                    images.setdefault(stem, set()).add(normalized)
    return images


_FULL_NAMING_NOTICE = ("Full-name sidecar policy for %s: selected %s; ignoring basename packet %s. "
                       "Check --sidecar-naming and image ownership before changing policy; "
                       "shared or other-image packets are refused")


def _warn_discovery_once(reported: set[str], kind: str, message: str, *args: object) -> None:
    if kind not in reported:
        reported.add(kind)
        logger.warning(message + "; further notices of this kind are suppressed for this run", *args)


def _discover_sidecar(image_path: str, naming: str, shared_stems: set[str],
                      directory_images: dict[str, dict[str, set[str]]],
                      reported: set[str]) -> tuple[str | None, str | None]:
    """Choose a naming family before parsing; never use mtime across families.

    Return ``(path, None)``, ``(None, reason)``, or ``(path, reason)`` when the other
    naming family's packet was ignored. Basename discovery refuses any
    packet also claimed by another indexed or on-disk image, by basename, full
    name or fallback. Directory scans and full-policy notices are cached only
    for this import; inspection failures propagate for the caller to report.
    """
    full = newest_sidecar(image_path)
    basename = os.path.splitext(image_path)[0] + ".xmp"
    has_basename = basename != image_path + ".xmp" and os.path.exists(basename)
    if full and has_basename and naming == "auto":
        _warn_discovery_once(reported, "ambiguous_families",
                             "Skipping %s: ambiguous sidecar naming (%s and %s); "
                             "select --sidecar-naming full or basename", image_path, full, basename)
        return None, "ambiguous"
    if naming != "basename" and full:
        # IMG.CR2.xmp beside IMG.CR2.jpg is IMG.CR2's own full-name packet, not one ignored here.
        if has_basename and not os.path.exists(os.path.splitext(basename)[0]):
            _warn_discovery_once(reported, "full_naming", _FULL_NAMING_NOTICE,
                                 image_path, full, basename)
            return full, "basename_ignored"
        return full, None
    if naming != "full" and has_basename:
        stem = _sidecar_stems(image_path)[0]
        directory = os.path.dirname(os.path.abspath(image_path))
        shared = stem in shared_stems
        if not shared:
            if directory not in directory_images:
                directory_images[directory] = _directory_image_claims(directory)
            siblings = directory_images[directory].get(stem, set())
            for sibling in siblings - {os.path.normcase(os.path.abspath(image_path))}:
                # APFS may return this image's own entry in a different Unicode
                # spelling. Only that same canonical full name AND inode is self;
                # another image name (even a hard link) still owns its packets.
                if _image_key(sibling) == _image_key(image_path):
                    try:
                        if os.path.samefile(sibling, image_path):
                            continue
                    except FileNotFoundError:
                        pass
                shared = True
                break
        if shared:
            _warn_discovery_once(reported, "shared_basename",
                                 "Skipping %s: shared basename or another image's full-name/fallback "
                                 "sidecar makes %s ambiguous; use per-image full-name sidecars", image_path, basename)
            return None, "ambiguous"
        if full:
            _warn_discovery_once(reported, "basename_selected",
                                 "Sidecar naming basename for %s: selecting %s; ignoring %s", image_path, basename, full)
            return basename, "full_ignored"
        return basename, None
    if full or has_basename:
        if naming == "full":
            _warn_discovery_once(reported, "full_naming", _FULL_NAMING_NOTICE,
                                 image_path, "no full-name sidecar", basename)
        else:
            _warn_discovery_once(reported, "missing_basename",
                                 "No basename sidecar for %s; found %s; use --sidecar-naming full to read it",
                                 image_path, full)
        return None, "naming_mismatch"
    return None, "missing"


def _sidecar_review(parsed, held, wins):
    """The review ``(stars, favorite, rejected, kept)`` a sidecar leaves of the ``held`` one.

    ``wins`` says whether it may replace the held one.
    """
    star, favorite, rejected, kept = held
    if parsed["has_rating"] and wins:
        rejected = parsed["is_rejected"]
        if rejected:
            star = 0
        elif parsed["has_stars"]:
            star = parsed["star_rating"]
        favorite = parsed["is_favorite"] and not rejected

    # Facet exports consistent private/standard rejection state. Editors
    # preserve unknown tags, so disagreement means the private decision is
    # stale: leave the standard fields to the timestamp gate. Every Facet
    # export of a reviewed photo stamps a decision, alone if the photo was
    # only kept, so a decision follows the timestamp gate too.
    decision = parsed["review_decision"]
    decision_conflicts = (parsed["has_rating"] and decision is not None
                          and parsed["is_rejected"] != (decision == "rejected"))
    if decision is not None and not decision_conflicts and wins:
        kept = decision == "kept"
        rejected = decision == "rejected"
        if rejected:
            star, favorite = 0, False
    if rejected:
        kept = False
    return star, int(favorite), int(rejected), int(kept)


@dataclass(slots=True)
class _Packet:
    path: str
    sidecar: str | None
    reason: str | None
    source_identity: tuple | None = None
    editor_identity: tuple | None = None
    offset: int = 0
    has_tags: bool = False
    has_hierarchy: bool = False
    editor_diagnostics: list[dict] | None = None
    error: str | None = None

    def store(self, spool, source, editor):
        self.source_identity = source.identity
        self.editor_identity = editor.identity if editor else None
        self.has_tags = bool(source.parsed['tags'])
        self.has_hierarchy = bool(source.parsed['hierarchy_paths'])
        self.offset = spool.tell()
        # The import only uses the manual and AI lists from the two ownership markers.
        for key in ('keyword_state', 'hierarchy_state'):
            state = source.parsed[key]
            if state is not None:
                source.parsed[key] = {'manual': state['manual'], 'ai': state['ai']}
        data = (source.parsed, source.mtime, editor.parsed if editor else None, editor.mtime if editor else None)
        spool.write(json.dumps(data, default=datetime.isoformat, separators=(',', ':')).encode('ascii') + b'\n')

    def load(self, spool):
        spool.seek(self.offset)
        parsed, mtime, editor, editor_mtime = json.loads(spool.readline())
        if parsed['gps'] is not None:
            parsed['gps'] = tuple(parsed['gps'])
        review = editor if self.editor_identity else parsed
        review['metadata_date'] = _parse_date(review['metadata_date'])
        return parsed, review, editor_mtime if self.editor_identity else mtime


def _read_packets(conn, root, user_id, fields, naming, reported, spool):
    """Finish the scope query before touching the filesystem, including slow network shares."""
    where, params = sidecar_scope(root, user_id)
    paths = [row[0] for row in conn.execute(f"SELECT photos.path FROM photos {where}", params)]
    shared = _shared_indexed_stems(conn) if naming != "full" else set()
    directories: dict[str, dict[str, set[str]]] = {}
    packets = {}
    for path in paths:
        try:
            sidecar, reason = _discover_sidecar(path, naming, shared, directories, reported)
        except OSError as ex:
            logger.warning("Skipping %s: cannot inspect sidecars or image siblings: %s", path, ex)
            packets[path] = _Packet(path, None, None, error="sidecar_inspection_failed")
            continue
        packet = packets[path] = _Packet(path, sidecar, reason)
        if sidecar is None:
            continue
        try:
            source = _read_sidecar_snapshot(sidecar)
        except (ET.ParseError, OSError, _SidecarChanged) as ex:
            packet.error = _read_failure(ex)
            logger.warning("Skipping %s: %s (%s)", path, sidecar, packet.error)
            continue
        editor = None
        if 'review' in fields and sidecar.endswith('.facet.xmp'):
            packet.editor_diagnostics = []
            editor = _editor_review(path, sidecar, source.parsed, packet.editor_diagnostics)
        packet.store(spool, source, editor)
    return packets


def _recheck_packets(packets, naming, reported):
    """Discard changed inputs before applying the plan. Indexed siblings are checked by the plan."""
    directories: dict[str, dict[str, set[str]]] = {}
    changed = False
    for packet in packets.values():
        if packet.source_identity is None or packet.error:
            continue
        path = packet.path
        try:
            current, reason = _discover_sidecar(path, naming, set(), directories, reported)
            if reason == 'ambiguous':
                packets[path] = _Packet(path, None, reason)
                changed = True
                continue
            if current != packet.sidecar or _current_identity(current) != packet.source_identity:
                raise _SidecarChanged
        except (OSError, _SidecarChanged) as ex:
            packet.error = _read_failure(ex)
            logger.warning("Skipping %s: %s (%s)", path, packet.sidecar, packet.error)
            changed = True
            continue
        if packet.editor_identity:
            editor = path + '.xmp'
            try:
                if _current_identity(editor) != packet.editor_identity:
                    raise _SidecarChanged
            except (OSError, _SidecarChanged) as ex:
                packet.editor_identity = None
                packet.editor_diagnostics = [{'field': 'review', 'reason': _read_failure(ex), 'sidecar': editor}]
                changed = True
    return changed


@dataclass(slots=True)
class _Update:
    path: str
    keywords: list[str]
    review: dict
    review_path: str
    source_at: str
    gps: tuple | None


def _apply_updates(conn, updates, vocabulary, per_user, user_id):
    created_by = user_id if per_user else None
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    hierarchy_updated = vocabulary.apply(conn, created_by)
    tags_added = 0
    for change in updates:
        for tag in change.keywords:
            if insert_manual_tag(conn, change.path, tag, SOURCE_XMP, created_by, created_at):
                tags_added += 1
        if change.review:
            upsert_rating_state(conn, change.path, user_id, per_user=per_user, **change.review)
            record_sidecar_receipt(conn, change.path, created_by or '', change.review,
                                   change.review_path, change.source_at)
        if change.gps is not None:
            conn.execute("UPDATE photos SET gps_latitude=?, gps_longitude=?, gps_manually_set=1 WHERE path=?",
                         (*change.gps, change.path))
    return tags_added, hierarchy_updated


# Plans thrown away because the library or a sidecar changed, before one is made under the lock.
_MAX_REPLANS = 2


def import_sidecars(conn, root: str | None = None, *, user_id: str | None = None,
                    overwrite_manual_gps: bool = False, dry_run: bool = False,
                    fields=None, overwrite_review: bool = False, sidecar_naming: str = "full") -> dict:
    """Preview or apply scoped ``<image>.xmp`` sidecars; previews perform only SELECTs.

    Fields are review (stars/favorite/reject/Keep together), gps, and keywords.
    Apply always makes a fresh plan. A preview is not a write token.

    ``root`` limits the import to photos whose path is, or is under, that path.
    By default ratings are written to the global ``photos`` columns. When
    ``user_id`` is given and multi-user mode is enabled, ratings are read from and
    written to that user's ``user_preferences`` row instead. Foreign keywords are
    written to the global ``photo_manual_tags`` (``source='xmp'``), never to
    ``photos.tags``. Returns counts: ``updated`` / ``unchanged`` / ``missing`` (no
    sidecar) / ``skipped`` (unparseable, unreadable or ambiguous) / ``tags_added``.
    ``ambiguous`` is a subset of skipped; ``naming_mismatch`` is a subset of missing;
    ``full_ignored`` counts photos whose full-name sidecar was ignored under ``basename``;
    ``basename_ignored`` counts photos whose basename packet was ignored under ``full``.
    ``sidecar_naming`` selects ``full`` (default: newest of ``<image>.xmp`` and
    ``<image>.facet.xmp``), ``basename`` (strip image extension), or ``auto``
    (accept one family only). Basename packets also claimed by another image's
    basename, full name or fallback are refused even when only one photo is in
    scope. No sidecars are rewritten.
    """
    if sidecar_naming not in {"full", "basename", "auto"}:
        raise ValueError("sidecar_naming must be full, basename, or auto")
    selected = frozenset(SIDECAR_FIELDS if fields is None else fields)
    if not selected or not selected <= set(SIDECAR_FIELDS):
        raise ValueError('fields must select review, gps and/or keywords')
    per_user = False
    if user_id:
        from api.config import is_multi_user_enabled
        per_user = is_multi_user_enabled()
    reported: set[str] = set()
    # data_version observes commits by other connections, total_changes our own.
    # Compare on this same connection after BEGIN has waited for any viewer write.
    def version():
        return conn.execute('PRAGMA data_version').fetchone()[0], conn.total_changes

    # Bound the parsed payloads retained in memory. A conflicting viewer write
    # can then be retried without reopening or parsing the library's sidecars.
    with tempfile.SpooledTemporaryFile(max_size=1024 * 1024) as spool:
        packets = _read_packets(conn, root, user_id, selected, sidecar_naming, reported, spool)
        owns_transaction = not conn.in_transaction
        replans = 0
        while True:
            # Edits or sidecar changes that never stop must not starve the import: after
            # _MAX_REPLANS the write lock keeps the library still while planning. It does not
            # hold the files, so a sidecar changed since is dropped by one more plan.
            locked = replans >= _MAX_REPLANS and owns_transaction and not dry_run
            try:
                if locked and not conn.in_transaction:
                    conn.execute('BEGIN IMMEDIATE')
                # All batched reads must see the same assignments, ancestors and edit clocks.
                with savepoint(conn):
                    before = version()
                    result, updates, vocabulary = _plan_import(
                        conn, root, packets, spool, per_user=per_user, user_id=user_id, fields=selected,
                        overwrite_manual_gps=overwrite_manual_gps, overwrite_review=overwrite_review,
                        dry_run=dry_run, sidecar_naming=sidecar_naming)
                if replans <= _MAX_REPLANS and _recheck_packets(packets, sidecar_naming, reported):
                    # Discarded paths can free capacity for another photo.
                    replans += 1
                    continue
                if dry_run or (not updates and owns_transaction):
                    if locked:
                        conn.rollback()
                    return result
                if owns_transaction and not locked:
                    conn.execute('BEGIN IMMEDIATE')
                if replans < _MAX_REPLANS and version() != before:
                    if owns_transaction:
                        conn.rollback()
                    replans += 1
                    continue
                with savepoint(conn):
                    result['tags_added'], result['hierarchy_updated'] = _apply_updates(
                        conn, updates, vocabulary, per_user, user_id)
                conn.commit()
                return result
            except BaseException:
                if owns_transaction:
                    conn.rollback()
                raise


_PLAN_DETAIL_LIMIT = 1000


def _plan_entry(entries: list[dict], path: str, sidecar: str | None, changes: dict,
                diagnostics: list[dict], **extra: object) -> None:
    """Append one per-photo plan entry while the preview stays bounded."""
    if len(entries) < _PLAN_DETAIL_LIMIT:
        entries.append({"path": path, "sidecar": sidecar, "changes": changes,
                        "diagnostics": diagnostics, **extra})


def _photo_state(conn, rows, packets, tables, fields, clock_scope, vocabulary):
    """Keep the tag, face and edit-clock lookups bounded to one batch of readable packets."""
    while chunk := rows.fetchmany(500):
        # Only files discovered in the original scope and still visible can be imported.
        batch = [row for row in chunk if row['path'] in packets]
        paths = [row['path'] for row in batch if packets[row['path']].source_identity is not None
                 and not packets[row['path']].error]
        tagged = [path for path in paths if packets[path].has_tags] if 'keywords' in fields else []
        hierarchies = [path for path in paths if packets[path].has_hierarchy] if 'keywords' in fields else []
        vocabulary.load_batch(conn, hierarchies)
        tags = load_manual_tags_map(conn, tagged, has_table='photo_manual_tags' in tables)
        people = _person_names(conn, tagged)
        edits: dict[str, dict] = {}
        if 'photo_metadata_edits' in tables:
            for edit in select_in_chunks(
                conn, 'SELECT * FROM photo_metadata_edits WHERE photo_path IN ({placeholders}) AND user_id=?',
                paths, after=[clock_scope],
            ):
                edits.setdefault(edit['photo_path'], {})[edit['field']] = dict(edit)
        for row in batch:
            path = row['path']
            yield row, packets[path], tags.get(path, ()), people.get(path, ()), edits.get(path, {})


def _plan_import(conn, root, packets, spool, *, per_user, user_id, overwrite_manual_gps, dry_run, fields,
                 overwrite_review, sidecar_naming):
    """Compare the parsed sidecars with the library, without writing.

    Returns ``(result, updates, vocabulary)``: the counts and entries of
    ``import_sidecars``, and the changes for ``_apply_updates``.
    """
    # A read-only preview must inspect released schemas without migrating them.
    # Keep did not exist there; an absent decision is explicitly undecided.
    photo_columns = {row[1] for row in conn.execute('PRAGMA table_info(photos)')}
    preference_columns = {row[1] for row in conn.execute('PRAGMA table_info(user_preferences)')} if per_user else set()
    global_keep = 'is_kept' if 'is_kept' in photo_columns else '0 AS is_kept'
    user_keep = 'COALESCE(up.is_kept, 0)' if 'is_kept' in preference_columns else '0'

    where, params = sidecar_scope(root, user_id)

    if per_user:
        rows = conn.execute(
            f"SELECT photos.path AS path, photos.tags AS tags, photos.scanned_at AS scanned_at, "
            f"COALESCE(up.star_rating, 0) AS star_rating, "
            f"COALESCE(up.is_favorite, 0) AS is_favorite, "
            f"COALESCE(up.is_rejected, 0) AS is_rejected, {user_keep} AS is_kept, "
            f"photos.gps_latitude, photos.gps_longitude, photos.gps_manually_set "
            f"FROM photos LEFT JOIN user_preferences up "
            f"ON up.photo_path = photos.path AND up.user_id = ? {where}",
            [user_id] + params,
        )
    else:
        rows = conn.execute(
            f"SELECT path, tags, star_rating, is_favorite, is_rejected, {global_keep}, scanned_at, "
            f"gps_latitude, gps_longitude, gps_manually_set "
            f"FROM photos {where}",
            params,
        )

    updated = unchanged = missing = skipped = tags_added = conflicts = legacy_review_warnings = ambiguous = naming_mismatch = full_ignored = basename_ignored = older_than_scan = 0
    hierarchy_updated = 0
    updates = []
    entries: list[dict] = []
    shared_stems = _shared_indexed_stems(conn) if sidecar_naming != "full" else set()
    clock_scope = user_id if per_user else ''
    schema_tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    hierarchy_table = 'photo_keyword_nodes' in schema_tables
    vocabulary = ImportVocabulary(has_table=hierarchy_table)
    for row, packet, existing, people, clocks in _photo_state(conn, rows, packets, schema_tables, fields, clock_scope, vocabulary):
        sidecar, reason = packet.sidecar, packet.reason
        if sidecar is None and packet.error:
            skipped += 1
            _plan_entry(entries, row["path"], None, {}, [{"reason": packet.error}])
            continue
        if (shared_stems and sidecar == os.path.splitext(row['path'])[0] + '.xmp'
                and _sidecar_stems(row['path'])[0] in shared_stems):
            sidecar, reason = None, "ambiguous"
        if sidecar is None:
            if reason == "ambiguous":
                ambiguous += 1
                skipped += 1
            else:
                missing += 1
                if reason == "naming_mismatch":
                    naming_mismatch += 1
            _plan_entry(entries, row["path"], None, {},
                        [{"reason": "missing_sidecar" if reason == "missing" else reason or "missing_sidecar"}])
            continue
        if reason == "full_ignored":
            full_ignored += 1
        elif reason == "basename_ignored":
            basename_ignored += 1
        diagnostics = [{"reason": reason}] if reason in ("full_ignored", "basename_ignored") else []
        if packet.error:
            skipped += 1
            diagnostics.append({"reason": packet.error})
            _plan_entry(entries, row["path"], sidecar, {}, diagnostics)
            continue

        parsed, review, packet_mtime = packet.load(spool)
        new_keywords = []
        hierarchy_plan = []
        if 'keywords' in fields:
            marker = parsed.get("keyword_state") or {}
            manual = {keyword_key(tag) for tag in marker.get("manual", [])}
            # Present subjects supersede stale deletion markers: another editor
            # may have re-added them without updating our private packet state.
            # AI provenance remains independent of deletion/re-addition.
            excluded = {keyword_key(tag) for tag in marker.get("ai", []) if keyword_key(tag) not in manual}
            # A literal flat pipe/slash remains a flat tag. Only an explicitly
            # returned LR path identifies its duplicate flat compatibility spelling.
            hierarchy_keys = {key for path in parsed['hierarchy_paths'] if (key := _hierarchy_key(path)) is not None}
            keywords = [tag for tag in parsed["tags"] if keyword_key(tag) not in excluded
                        and _hierarchy_key(tag) not in hierarchy_keys]
            hierarchy_marker = parsed['hierarchy_state'] or {}
            explicit = {key for path in hierarchy_marker.get('manual', []) if (key := _hierarchy_key(path)) is not None}
            generated = {key for path in hierarchy_marker.get('ai', []) if (key := _hierarchy_key(path)) is not None} - explicit
            if parsed['keyword_state'] is not None and parsed['hierarchy_state'] is None:
                # Facet <= 1.28 wrote its generated Category|/People| paths with
                # no HierarchyState; such a packet's own marker is KeywordState.
                # A path the user typed under those roots cannot be told apart, so it is set aside
                # too; each one is reported rather than dropped silently.
                legacy_roots = {HIER_CATEGORY.casefold(), HIER_PEOPLE.casefold()}
                for path in parsed['hierarchy_paths']:
                    key = _hierarchy_key(path)
                    if key is not None and key[0] in legacy_roots:
                        generated.add(key)
                        diagnostics.append({'field': 'hierarchy', 'value': path, 'reason': 'legacy_generated_path'})
            if parsed['hierarchy_state_invalid']:
                diagnostics.append({'field': 'hierarchy', 'reason': 'invalid_hierarchy_ownership'})
            elif parsed['hierarchy_paths']:
                hierarchy_plan, hierarchy_diagnostics = plan_path_import(
                    conn, row['path'], [
                        path for path in parsed['hierarchy_paths'] if _hierarchy_key(path) not in generated],
                    vocabulary=vocabulary)
                diagnostics.extend(hierarchy_diagnostics)
            new_keywords = [
                tag for tag in _foreign_keywords(row["path"], row["tags"], keywords, people, diagnostics)
                if tag not in existing
            ]
            room = max(0, MAX_TAGS_PER_PHOTO - len(existing))
            if len(new_keywords) > room:
                logger.info("Skipping %d keyword(s) on %s: photo is at the %d-tag cap",
                            len(new_keywords) - room, row["path"], MAX_TAGS_PER_PHOTO)
                diagnostics.extend({"field": "keywords", "value": tag, "reason": "tag_cap"} for tag in new_keywords[room:])
                new_keywords = new_keywords[:room]
        original_review = {field: row[field] or 0 for field in REVIEW_FIELDS}
        held = tuple(original_review.values())
        untouched = not any(held)

        review_path = sidecar
        if packet.editor_diagnostics:
            diagnostics.extend(packet.editor_diagnostics)
        if packet.editor_identity:
            review_path = row['path'] + '.xmp'
            diagnostics.append({"field": "review", "reason": "review_from_editor_sidecar", "sidecar": review_path})
        metadata_epoch = _to_epoch(review["metadata_date"])
        sidecar_epoch = packet_mtime if metadata_epoch is None else metadata_epoch
        photo_epoch = _to_epoch(_parse_date(row["scanned_at"]))
        # A row with edit receipts is judged by them (the stale check below), and
        # one without any review has nothing to protect. Only an untracked review
        # falls back to the legacy scan-time gate.
        sidecar_wins = (overwrite_review or bool(clocks) or untouched
                        or photo_epoch is None or sidecar_epoch >= photo_epoch)
        proposed = _sidecar_review(review, held, sidecar_wins)
        source_at = datetime.fromtimestamp(sidecar_epoch, timezone.utc).isoformat()
        this_packet = ('xmp', review_path, source_at)
        gps = parsed["gps"]
        manual_gps = row["gps_manually_set"]
        gps_changed = gps is not None and (
            not manual_gps
            or (overwrite_manual_gps and gps != (row["gps_latitude"], row["gps_longitude"])))

        proposed_review = dict(zip(REVIEW_FIELDS, proposed))
        review_changes = {field: {"before": original_review[field], "after": proposed_review[field]}
                          for field in REVIEW_FIELDS if original_review[field] != proposed_review[field]}
        if "review" not in fields:
            review_changes = {}
        elif review["invalid_rating"]:
            diagnostics.append({"field": "review", "reason": "invalid_rating"})
            review_changes = {}
        elif review_changes:
            # A value that came from this very packet is no edit made after it.
            stale = [field for field in review_changes if field in clocks
                     and tuple(clocks[field][name] for name in ('source', 'source_path', 'source_at')) != this_packet
                     and (_to_epoch(_parse_date(clocks[field]['changed_at'])) or 0) > sidecar_epoch]
            if stale and not overwrite_review:
                conflicts += 1
                diagnostics.append({"field": "review", "reason": "newer_local_edit", "fields": stale,
                                    "incoming": review_changes})
                review_changes = {}
            elif not clocks and not untouched:
                legacy_review_warnings += 1
                diagnostics.append({"field": "review", "reason": "untracked_legacy_edit"})
                if not dry_run and legacy_review_warnings <= 20:
                    logger.warning("Review edit time is unknown for %s; applying the legacy scan-time policy. Preview first with --dry-run.", row["path"])
        if _holds_review(review) and not sidecar_wins and "review" in fields:
            # Counted only when the refusal kept something out: a sidecar that
            # says what Facet already holds lost nothing, and a rating that
            # cannot be read is not imported at any age.
            if not review["invalid_rating"]:
                older_than_scan += _sidecar_review(review, held, True) != proposed
            diagnostics.append({"field": "review", "reason": "older_than_scan"})
        if "gps" not in fields:
            gps_changed = False
        elif gps is not None and row['gps_manually_set'] and not overwrite_manual_gps:
            diagnostics.append({"field": "gps", "reason": "manual_gps_protected"})
        changes = dict(review_changes)
        if gps_changed:
            changes['gps'] = {"before": [row['gps_latitude'], row['gps_longitude'], row['gps_manually_set']],
                              "after": [*gps, 1]}
        if new_keywords:
            changes['keywords'] = {"added": new_keywords}
        if hierarchy_plan:
            changes['hierarchy'] = {'assigned': [raw for _, raw in hierarchy_plan]}
        _plan_entry(entries, row['path'], sidecar, changes, diagnostics[:100],
                    diagnostics_omitted=max(0, len(diagnostics) - 100),
                    source={"metadata_date": review['metadata_date'].isoformat() if review['metadata_date'] else None,
                            "effective_at": source_at,
                            "clock": "metadata_date" if metadata_epoch is not None else "file_mtime"},
                    review_provenance=clocks)
        if not changes:
            unchanged += 1
            continue
        if dry_run:
            tags_added += len(new_keywords)
            hierarchy_updated += len(hierarchy_plan)
        else:
            if hierarchy_plan and not hierarchy_table:
                raise HierarchyError('Initialize the database schema before importing keyword hierarchies')
            if hierarchy_plan:
                vocabulary.prepare(row['path'], hierarchy_plan)
            updates.append(_Update(packet.path, new_keywords,
                                   {field: values['after'] for field, values in review_changes.items()},
                                   review_path, source_at, gps if gps_changed else None))
        updated += 1

    return {"updated": updated, "unchanged": unchanged, "missing": missing, "skipped": skipped,
            "tags_added": tags_added, "hierarchy_updated": hierarchy_updated,
            "ambiguous": ambiguous, "naming_mismatch": naming_mismatch, "full_ignored": full_ignored,
            "basename_ignored": basename_ignored, "conflicts": conflicts, "legacy_review_warnings": legacy_review_warnings,
            "older_than_scan": older_than_scan,
            "dry_run": dry_run, "entries": entries,
            "details_truncated": updated + unchanged + missing + skipped - len(entries)}, updates, vocabulary
