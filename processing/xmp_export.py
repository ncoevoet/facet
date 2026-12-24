"""Portable XMP metadata writer for Facet ratings / picks.

Two writers, picked by ``write_metadata`` per host capability:

* **exiftool path (preferred).** Writes/merges the ``<img>.xmp`` sidecar — the
  only channel darktable reads after import and the only safe channel for
  proprietary RAW (whose originals are never modified). When the caller passes
  ``embed_original=True`` it ALSO embeds metadata *in-file* for safe formats
  (JPEG/HEIC/TIFF/PNG/DNG) so the whole ecosystem (Lightroom, digiKam, immich,
  Apple / Synology / Google Photos) sees it. exiftool preserves foreign
  nodes outside Facet-owned fields (darktable's ``darktable:history`` and any external keywords, which are
  read and unioned with Facet's rather than wiped; only the opt-in
  ``--reconcile-keywords`` removes stale names Facet itself previously wrote).
* **pure-XML fallback (no exiftool).** ``build_xmp`` / ``write_sidecar`` generate
  a standard XMP packet as XML directly — **no dependency on the exiftool
  binary** (CI has none), so the sidecar path works with zero external deps.

Field mapping (chosen to be read by Lightroom *and* darktable)
--------------------------------------------------------------
* ``xmp:Rating``  = star_rating (0-5). A rejected photo is written as
  ``xmp:Rating = -1``, the Adobe convention for the "rejected" flag — Lightroom
  reads ``-1`` back as its reject pick, and darktable maps a negative rating to
  its own reject flag.
* ``xmp:Label``   = a colour label string. ``is_rejected`` wins and produces
  ``"Red"`` (the common "reject" colour); otherwise ``is_favorite`` produces
  ``"Yellow"`` (the "pick"/favourite colour). Both Lightroom and darktable read
  ``xmp:Label`` colour names.
* ``dc:subject``  = an ``rdf:Bag`` of the photo's tags (the standard keyword
  field every editor reads).
* ``facet:ReviewDecision`` = the explicit review state (kept / rejected / undecided)
  so a reject is not inferred from the rating alone.
* ``facet:GPSState`` = ``set`` / ``cleared`` for a hand-set location, with
  ``exif:GPSLatitude`` / ``exif:GPSLongitude`` carrying the coordinates when
  ``set`` (degrees,decimal-minutes plus hemisphere letter). In a sidecar ``facet:GPSWritten``
  repeats the coordinates Facet wrote and ``facet:GPSReplaced`` keeps the ones they replaced
  (both ``latitude,longitude`` in degrees). After a reset to the file's location the next
  export puts those back, or removes the coordinates, while they still equal that copy and this
  library had that location (db/past_locations.py).
* ``facet:DateState`` = ``set`` for a hand-set capture date, with
  ``exif:DateTimeOriginal`` carrying it. No ``exif:OffsetTimeOriginal``: Facet stores
  no zone or UTC offset for a capture time. ``facet:DateTimeOriginalWritten`` repeats the
  value Facet wrote: a date that differs from it is another editor's and survives the reset.
* ``photoshop:DateCreated`` = the same corrected date and time (so MWG readers that
  compare the two see one value), only where the target has none or holds Facet's own.
  ``facet:DateCreatedWritten`` repeats the value Facet wrote: a ``DateCreated`` still
  equal to it is Facet's and follows each correction and the reset; any other one
  (no marker, or edited since) is another tool's and is never written or removed.
* ``facet:CameraDateTimeOriginal`` = the camera's own capture time and
  ``facet:TimeCorrection`` = the correction as text (``+3m``, ``-9h41m``), both only for
  a corrected photo (db/camera_dates.py); an uncorrected photo's camera time is the
  file's own. All are local walltimes with the zone unknown. A reader wanting the true
  time takes ``exif:DateTimeOriginal`` when ``facet:DateState`` is ``set``, else the
  file's own date. The original's EXIF ``DateTimeOriginal`` is never written, so the
  camera time on disk survives ``embed_original``.
* ``facet:KeywordState`` = the names Facet itself wrote, so
  ``--reconcile-keywords`` can remove only those.
* ``facet:ScoreRating`` = the stars Facet made from the score, so a later export
  can take back only those and an import does not read them as a rating.
* ``facet:Favorite`` = ``0`` where a favourite was taken back, so an import into another
  library takes it back too.

``xmp:Rating``, ``xmp:Label`` and ``facet:ReviewDecision`` are written only as far as
the photo was reviewed in Facet: the rating of a photo that was only favourited, and
all three of one nobody reviewed, stay as the camera or another editor left them.
Stars made from the score are written only where nobody gave a rating, in Facet, in the
sidecar or in the photo, or where the rating was reset in Facet; with
``only_when_unrated: false`` they replace any rating
(``XmpRating.review_fields``, ``_planned_review``).

Clobber safety
--------------
darktable *authors its own* ``<image>.xmp`` sidecar to store its edit history
(``api/raw_processing.py`` feeds exactly this file to ``darktable-cli`` as the
2nd positional argument). The exiftool path merges into that sidecar in place,
preserving the ``darktable:*`` history/masks. The pure-XML fallback cannot merge
safely, so when a sidecar already exists and ``overwrite`` is False it instead
writes ``<image>.facet.xmp`` — a clearly-namespaced file editors ignore — and
never modifies the original image.

A file that already holds everything an export would write is left alone, with its
time and its dates (``_holds_all``, ``_holds_packet``). One exception: a sidecar that an
import would pass over for the photo's other one (``_passed_over``) is written again. With
ExifTool and an account that reviewed nothing it stays, and ``<image>.facet.xmp`` gets its
file time instead (``let_an_import_read``). An import takes ``xmp:MetadataDate``, else the
file time, as the time of the review; ``_review_time_args`` decides which time an ExifTool write
leaves.

Note: ``write_metadata`` only modifies the original file when the caller passes
``embed_original=True`` (safe-embed formats JPEG/HEIC/TIFF/PNG/DNG); the default
is sidecar-only, and proprietary RAW is never touched regardless.
"""

from __future__ import annotations

import base64
import binascii
import functools
import json
import logging
import math
import os
import re
import stat
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import NamedTuple
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

from db.camera_dates import attach_capture_times
from db.connection import select_in_chunks
from db.manual_tags import enrich_effective_tags, load_manual_tags_map, merge_effective_tags
from db.metadata_edits import REVIEW_FIELDS, reviewed_fields
from db.keyword_hierarchy import HierarchyError, MAX_ASSIGNMENTS, load_hierarchy_map, parse_imported_path
from db.past_locations import attach_past_locations
from processing.xmp_keywords import parse_keyword_state, reconcile_keywords as merge_keyword_state, serialize_keyword_state
from utils.capture_dates import is_same_walltime, parse_capture_date, time_correction
from utils.image_loading import JPEG_EXTENSIONS, KNOWN_HEIF_EXTENSIONS
from utils.exiftool_process import run_exiftool_process

logger = logging.getLogger(__name__)


# XMP namespaces. Registered so ElementTree emits the canonical prefixes that
# Lightroom / darktable expect rather than ns0:, ns1: …
NS_X = "adobe:ns:meta/"
NS_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS_XMP = "http://ns.adobe.com/xap/1.0/"
NS_EXIF = "http://ns.adobe.com/exif/1.0/"
NS_FACET = "https://github.com/ncoevoet/facet/ns/1.0/"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_LR = "http://ns.adobe.com/lightroom/1.0/"
NS_PHOTOSHOP = "http://ns.adobe.com/photoshop/1.0/"
NS_XML = "http://www.w3.org/XML/1998/namespace"

for _prefix, _uri in (
    ("x", NS_X),
    ("rdf", NS_RDF),
    ("xmp", NS_XMP),
    ("dc", NS_DC),
    ("lr", NS_LR),
    ("exif", NS_EXIF),
    ("photoshop", NS_PHOTOSHOP),
    ("facet", NS_FACET),
):
    ET.register_namespace(_prefix, _uri)

# Roots of the ``lr:hierarchicalSubject`` paths (``Root|Leaf``). The ``|``
# separator is the Lightroom / darktable convention for nested keywords.
HIER_PEOPLE = "People"
HIER_CATEGORY = "Category"

# XMP packet wrapper. ElementTree serialises only the ``x:xmpmeta`` element; the
# surrounding ``<?xpacket?>`` processing instructions are added by hand.
_XPACKET_HEADER = '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
_XPACKET_FOOTER = '\n<?xpacket end="w"?>\n'
_PACKET_DATE = re.compile(r' xmp:MetadataDate="[^"]*"')

# Colour-label strings understood by Lightroom and darktable.
LABEL_REJECTED = "Red"
LABEL_FAVORITE = "Yellow"

# Adobe / darktable convention: a negative rating flags a rejected photo.
RATING_REJECTED = -1


def _as_list(raw) -> list[str]:
    """Coerce a comma-separated string / list / None into a trimmed list."""
    if isinstance(raw, str):
        return [t.strip() for t in raw.split(",") if t.strip()]
    if isinstance(raw, (list, tuple)):
        return [str(t).strip() for t in raw if str(t).strip()]
    return []


@dataclass
class FaceRegion:
    """A named face region in MWG ``mwg-rs`` form (center-normalized area)."""

    name: str
    x: float
    y: float
    w: float
    h: float
    image_width: int
    image_height: int

    @classmethod
    def from_bbox(cls, name, x1, y1, x2, y2, width, height) -> "FaceRegion":
        """Build from a pixel bounding box. MWG areas are CENTER-normalized."""
        width = int(width)
        height = int(height)
        return cls(
            name=str(name),
            x=((x1 + x2) / 2) / width,
            y=((y1 + y2) / 2) / height,
            w=abs(x2 - x1) / width,
            h=abs(y2 - y1) / height,
            image_width=width,
            image_height=height,
        )


def person_names_from_regions(regions: list[FaceRegion]) -> list[str]:
    """Deduped, order-preserving person names from a list of face regions."""
    seen: set[str] = set()
    names: list[str] = []
    for r in regions:
        if r.name not in seen:
            seen.add(r.name)
            names.append(r.name)
    return names


def score_to_stars(score: float | None, sr_cfg: dict | None) -> tuple[int, str]:
    """Map a Facet aggregate score to ``(stars, label)`` via descending cut-points.

    ``sr_cfg`` is the ``xmp_export.score_to_rating`` block. ``thresholds`` is a
    descending list of cut-points; a score at/above the first maps to 5 stars,
    the second to 4, and so on. A score below the lowest cut-point maps to 0
    ("no opinion" — left unrated rather than stamped 1 star). Returns ``(0, "")``
    when disabled or the score is missing. No colour label is emitted: colour
    labels stay reserved for true favourite/reject so we don't fight darktable's
    label semantics.
    """
    if not sr_cfg or not sr_cfg.get("enabled") or score is None:
        return 0, ""
    thresholds = sr_cfg.get("thresholds", [9.0, 8.0, 7.0, 5.5])
    for i, cut in enumerate(thresholds):
        if score >= cut:
            return max(1, 5 - i), ""
    return 0, ""


def valid_coordinate_pair(latitude: float | None, longitude: float | None) -> bool:
    """True for a finite latitude/longitude pair inside +-90 / +-180."""
    return (latitude is not None and longitude is not None
            and math.isfinite(latitude) and math.isfinite(longitude)
            and abs(latitude) <= 90 and abs(longitude) <= 180)


def _gps_ref(value: float, axis: str) -> tuple[float, str]:
    """Split a signed coordinate into magnitude and hemisphere letter (``axis`` is "NS" or "EW")."""
    return abs(value), axis[0] if value >= 0 else axis[1]


def coordinate_degrees(raw: str | None, axis: str) -> float | None:
    """Parse standard XMP degrees/minutes[/seconds] plus a hemisphere of ``axis`` ("NS" or "EW").

    Range is checked on the pair by ``valid_coordinate_pair``.
    """
    if not raw:
        return None
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)(?:,(\d+(?:\.\d+)?))?(?:,(\d+(?:\.\d+)?))?([NSEW])\s*", raw)
    if not match:
        return None
    degrees, minutes, seconds, direction = match.groups()
    d, m, sec = float(degrees), float(minutes or 0), float(seconds or 0)
    value = d + m / 60 + sec / 3600
    if not math.isfinite(value) or m >= 60 or sec >= 60 or direction not in axis:
        return None
    return -value if direction in "SW" else value


@dataclass
class XmpRating:
    """The Facet rating fields written into a sidecar."""

    star_rating: int = 0
    is_favorite: bool = False
    is_rejected: bool = False
    is_kept: bool = False
    date_taken: str | None = None
    date_manually_set: bool = False
    # The camera's own capture time (equals date_taken while not corrected).
    date_taken_camera: str | None = None
    # The hand corrections the photo had before its present date, as this library knows them.
    past_corrections: list[str] = field(default_factory=list)
    gps_manually_set: bool = False
    gps_latitude: float | None = None
    gps_longitude: float | None = None
    # The manual locations the photo had before, as this library knows them; ``(None, None)`` is a clear.
    past_locations: list[tuple[float | None, float | None]] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    ai_tags: list[str] = field(default_factory=list)
    manual_tags: list[str] = field(default_factory=list)
    hierarchy_paths: list[str] = field(default_factory=list)
    caption: str = ""
    category: str = ""
    person_names: list[str] = field(default_factory=list)
    regions: list[FaceRegion] = field(default_factory=list)
    aggregate: float | None = None
    # The review fields that the exporting account set or cleared. What the file says
    # about the others is somebody else's to keep.
    reviewed_fields: frozenset[str] = frozenset(REVIEW_FIELDS)
    # Set by ``apply_score_mapping``: ``star_rating`` comes from the score, and may
    # also replace a rating that somebody gave (``only_when_unrated`` is off).
    stars_from_score: bool = False
    score_replaces_rating: bool = False

    @classmethod
    def from_row(cls, row) -> "XmpRating":
        """Build from a sqlite Row / dict of photo columns.

        Accepts ``star_rating`` / ``is_favorite`` / ``is_rejected`` (effective,
        per-user-resolved values), ``tags`` (comma-separated string or list),
        ``caption``, ``category`` and ``person_names`` (comma-separated string
        or list), plus the optional ``aggregate`` Facet quality score used by
        the score-to-stars mapping. Missing keys default to neutral values,
        and a row without ``reviewed_fields`` counts as reviewed in all of them.
        """
        data = dict(row) if not isinstance(row, dict) else row
        agg = data.get("aggregate")
        return cls(
            star_rating=int(data.get("star_rating") or 0),
            is_favorite=bool(data.get("is_favorite") or 0),
            is_rejected=bool(data.get("is_rejected") or 0),
            is_kept=bool(data.get("is_kept") or 0),
            date_taken=data.get("date_taken"),
            date_manually_set=bool(data.get("date_manually_set") or 0),
            date_taken_camera=data.get("date_taken_camera"),
            past_corrections=list(data.get("past_corrections") or []),
            gps_manually_set=bool(data.get("gps_manually_set") or 0),
            gps_latitude=data.get("gps_latitude"),
            gps_longitude=data.get("gps_longitude"),
            past_locations=list(data.get("past_locations") or []),
            tags=_as_list(data.get("tags")),
            ai_tags=_as_list(data.get("ai_tags")),
            manual_tags=_as_list(data.get("manual_tags")),
            hierarchy_paths=_explicit_hierarchy_paths(data.get("hierarchy_paths", [])),
            caption=(data.get("caption") or "").strip(),
            category=(data.get("category") or "").strip(),
            person_names=_as_list(data.get("person_names")),
            aggregate=float(agg) if agg is not None else None,
            reviewed_fields=frozenset(data.get("reviewed_fields", REVIEW_FIELDS)),
        )

    def review_decision(self) -> str:
        return "rejected" if self.is_rejected else "kept" if self.is_kept else "undecided"

    def manual_date(self) -> str | None:
        if not self.date_manually_set:
            return None
        date = parse_capture_date(self.date_taken)
        if date is None:
            raise ValueError("Manual capture date must be a full walltime")
        return date.isoformat(timespec='seconds')

    def camera_date(self) -> str | None:
        """The camera's own capture time of a corrected photo, or ``None``.

        ISO walltime when it is a full walltime; any other stored form (date only, with
        subseconds or a zone) is written as stored rather than dropped. ``None`` when
        the photo is not corrected (the file's own time is the camera time) or the camera
        time is unknown.
        """
        if not self.date_manually_set or not self.date_taken_camera:
            return None
        date = parse_capture_date(self.date_taken_camera)
        return date.isoformat(timespec='seconds') if date is not None else self.date_taken_camera.strip() or None

    def gps_state(self) -> str | None:
        if not self.gps_manually_set:
            return None
        if self.gps_latitude is None and self.gps_longitude is None:
            return "cleared"
        if valid_coordinate_pair(self.gps_latitude, self.gps_longitude):
            return "set"
        raise ValueError("Manual GPS must be a valid coordinate pair or both null")

    def apply_score_mapping(self, xmp_export_cfg: dict | None) -> "XmpRating":
        """Derive ``star_rating`` from the aggregate score when unrated.

        Any manual signal (rating, favourite, Keep, reject) always wins: with
        ``only_when_unrated`` (default true) the mapping is skipped for a photo
        the user has already touched. Returns self for chaining.
        """
        sr_cfg = (xmp_export_cfg or {}).get("score_to_rating", {})
        if not sr_cfg.get("enabled"):
            return self
        only_when_unrated = sr_cfg.get("only_when_unrated", True)
        if only_when_unrated and (
                self.is_kept or self.is_rejected or self.is_favorite or self.star_rating > 0):
            return self
        stars, _label = score_to_stars(self.aggregate, sr_cfg)
        if stars > 0:
            self.star_rating = stars
            self.stars_from_score = True
            self.score_replaces_rating = not only_when_unrated
        return self

    def all_keywords(self) -> list[str]:
        """Flat ``dc:subject`` keyword set: tags plus person names, deduped.

        Single source of truth shared by the sidecar (``build_xmp``) and the
        exiftool writer (``write_metadata``) so person names always reach
        non-hierarchical editors via the standard keyword field.
        """
        seen: set[str] = set()
        keywords: list[str] = []
        for keyword in (*self.tags, *self.person_names, *_explicit_hierarchy_paths(self.hierarchy_paths)):
            if keyword and keyword not in seen:
                seen.add(keyword)
                keywords.append(keyword)
        return keywords

    def xmp_values(self) -> tuple[int, str]:
        """Return the ``(xmp:Rating, xmp:Label)`` pair for this rating.

        A rejected photo maps to ``RATING_REJECTED`` and the ``"Red"`` label;
        otherwise the star rating is clamped to 0-5 and a favourite maps to the
        ``"Yellow"`` label. Single source of truth shared by the sidecar
        (``build_xmp``) and the exiftool writer (``write_metadata``) so the two
        paths can never diverge.
        """
        rating = RATING_REJECTED if self.is_rejected else max(0, min(5, self.star_rating))
        if self.is_rejected:
            label = LABEL_REJECTED
        elif self.is_favorite:
            label = LABEL_FAVORITE
        else:
            label = ""
        return rating, label

    def review_fields(self) -> dict[str, str]:
        """The review values to write, by field: ``Rating``, ``Label``, ``ReviewDecision``.

        A reviewed star rating writes the first, a reviewed favourite the second, an
        empty one included: that is what clears it. An empty label is not written to a
        new file, so a favourite taken back also writes ``Favorite``. A reject writes
        rating and label, and any review writes the decision. Stars made from the score carry ``ScoreRating``,
        reviewed or not, which marks them as Facet's.
        """
        rating, label = self.xmp_values()
        fields = {}
        if self.stars_from_score and rating > 0:
            fields = {"Rating": str(rating), "ScoreRating": str(rating)}
        if self.is_rejected or "star_rating" in self.reviewed_fields:
            fields["Rating"] = str(rating)
        if self.is_rejected or "is_favorite" in self.reviewed_fields:
            fields["Label"] = label
            if not label:
                fields["Favorite"] = FAVORITE_TAKEN_BACK
        if self.reviewed_fields:
            fields["ReviewDecision"] = self.review_decision()
        return fields

    def contradicts_reject(self) -> bool:
        """Whether the account's review says that the photo is not rejected.

        It took a reject back, or gave stars, a favourite or Keep. Favouriting or
        keeping a photo can leave an edit time on ``is_rejected`` too (NULL becomes 0),
        so this clears a reject in the file and never another rating.
        """
        return not self.is_rejected and (
            self.is_kept or self.is_favorite or "is_rejected" in self.reviewed_fields
            or self.star_rating > 0 and "star_rating" in self.reviewed_fields)

    def score_yields(self) -> bool:
        """Whether the stars come from the score and give way to a rating somebody else gave."""
        return (self.stars_from_score and not self.score_replaces_rating
                and "star_rating" not in self.reviewed_fields)


def _contained_sidecar(image_path: str, suffix: str) -> str:
    """Build a sidecar path for ``image_path`` and confirm it stays beside it.

    The sidecar is only ever ``<basename><suffix>`` inside the image's own
    resolved directory, so it cannot escape onto an unrelated path. Resolving
    the parent with ``realpath`` and re-asserting that the rebuilt path is
    confined to it makes the containment explicit (and recognised by static
    path-injection analysis) rather than implicit in the string concatenation.
    """
    base_dir = os.path.realpath(os.path.dirname(image_path))
    candidate = os.path.join(base_dir, os.path.basename(image_path) + suffix)
    if candidate != base_dir and not candidate.startswith(base_dir + os.sep):
        raise OSError(f"sidecar path escapes image directory: {image_path}")
    return candidate


def sidecar_path(image_path: str, *, overwrite: bool) -> str:
    """Resolve which sidecar file to write for ``image_path``.

    Returns ``<image>.xmp`` when it's safe (no existing sidecar, or the caller
    explicitly opted into overwriting). Otherwise returns the side-channel
    ``<image>.facet.xmp`` so an existing darktable-authored sidecar is left
    untouched. Both candidates are confined to the image's own directory.
    """
    primary = _contained_sidecar(image_path, ".xmp")
    if overwrite or not os.path.exists(primary):
        return primary
    return _contained_sidecar(image_path, ".facet.xmp")


def _rdf_bag(parent, tag: str, items: list[str]):
    """Append ``<tag><rdf:Bag><rdf:li>…</rdf:Bag></tag>`` under ``parent``."""
    node = ET.SubElement(parent, tag)
    bag = ET.SubElement(node, f"{{{NS_RDF}}}Bag")
    for item in items:
        ET.SubElement(bag, f"{{{NS_RDF}}}li").text = item
    return node


def _explicit_hierarchy_paths(values) -> list[str]:
    """Explicit portable paths only; commas/slashes in a label stay literal."""
    if not isinstance(values, (list, tuple)) or len(values) > MAX_ASSIGNMENTS:
        raise HierarchyError('Invalid explicit keyword hierarchy assignments')
    for path in values:
        parse_imported_path(path)
    return list(dict.fromkeys(values))


def _generated_hierarchy_paths(rating: XmpRating) -> list[str]:
    paths = [f"{HIER_CATEGORY}|{rating.category}"] if rating.category else []
    paths += [f"{HIER_PEOPLE}|{name}" for name in rating.person_names]
    return paths


def _hierarchical_paths(rating: XmpRating) -> list[str]:
    return _union(_generated_hierarchy_paths(rating), _explicit_hierarchy_paths(rating.hierarchy_paths))


def _is_edited_date(existing: str | None, written: str | None) -> bool:
    """Whether another editor changed the ``exif:DateTimeOriginal`` Facet wrote (``facet:DateState`` is ``set``).

    ``written`` is the target's ``facet:DateTimeOriginalWritten``. Older versions wrote only the marker,
    which then has to do: without a record the date counts as Facet's. So does the same walltime
    with a zone or a fraction another tool added: taking that for a new date would lose the replaced one.
    """
    return bool(existing and written) and not is_same_walltime(existing, written)


def _owns_date_created(existing: str | None, written: str | None) -> bool:
    """Whether a target's ``photoshop:DateCreated`` is the value Facet itself wrote there.

    ``written`` is the target's ``facet:DateCreatedWritten``. Only the same full walltime
    proves it: a value with a fraction, a zone or no time was not written by Facet, and
    ``facet:DateState`` proves nothing (it marks ``exif:DateTimeOriginal`` only).
    """
    date = parse_capture_date(existing)
    return date is not None and date == parse_capture_date(written)


class TargetDates(NamedTuple):
    """The capture-time fields a target holds before the write (as ExifTool prints them, or as in the XML)."""
    # ``photoshop:DateCreated`` and ``facet:DateCreatedWritten`` (_owns_date_created).
    created: str | None = None
    created_written: str | None = None
    # ``exif:DateTimeOriginal``, the other tool's value Facet's own replaced there, and
    # ``facet:DateTimeOriginalWritten`` (_is_edited_date).
    taken: str | None = None
    taken_replaced: str | None = None
    taken_written: str | None = None
    # ``facet:CameraDateTimeOriginal`` and ``facet:TimeCorrection``.
    camera: str | None = None
    correction: str | None = None
    # ``facet:DateState``: ``set`` marks ``exif:DateTimeOriginal`` as Facet's.
    state: str | None = None
    # The IPTC date and time created, which an image can hold and a sidecar cannot. Only read.
    iptc: str | None = None


# The ExifTool tag of each TargetDates field, in its order.
_TARGET_DATE_TAGS = (
    "XMP-photoshop:DateCreated", "XMP-facet:DateCreatedWritten",
    "XMP-exif:DateTimeOriginal", "XMP-facet:DateTimeOriginalReplaced", "XMP-facet:DateTimeOriginalWritten",
    "XMP-facet:CameraDateTimeOriginal", "XMP-facet:TimeCorrection", "XMP-facet:DateState",
    "Composite:FacetIPTCDateCreated")

_XML_NAMESPACES = {"XMP-photoshop": NS_PHOTOSHOP, "XMP-exif": NS_EXIF, "XMP-facet": NS_FACET}


def _target_dates(record: dict) -> TargetDates:
    values = (record.get(tag.partition(":")[2], "") for tag in _TARGET_DATE_TAGS)
    return TargetDates(*(str(value).strip() or None for value in values))  # ExifTool's JSON shows "False" as false


def _xml_name(tag: str) -> str | None:
    """The XML name of an ExifTool XMP tag, or ``None`` for a tag no sidecar holds."""
    group, _, name = tag.partition(":")
    return f"{{{_XML_NAMESPACES[group]}}}{name}" if group in _XML_NAMESPACES else None


def _is_past_correction(rating: XmpRating, dates: TargetDates) -> bool:
    """Whether this library had the correction the target carries, so that its absence now is a reset.

    A rebuilt or a second library has no such record. For an undated scan the correction can be
    the only date there is, so those fields stay in the file then.
    """
    taken = dates.taken_written or (dates.taken if dates.state == "set" else None)
    return any(is_same_walltime(past, held) for held in (taken, dates.created_written) if held
               for past in rating.past_corrections)


def _is_other_iptc_date(iptc: str | None, date: str) -> bool:
    """Whether an IPTC date created disagrees with ``date`` (ISO); one without a time is compared by day."""
    return bool(iptc) and iptc != date[:10].replace("-", ":") and not is_same_walltime(iptc, date)


def _date_changes(rating: XmpRating, dates: TargetDates) -> dict[str, str | None]:
    """The capture-time fields of a target to set or to remove (``None``), by TargetDates name.

    Shared by the ExifTool and the plain-XML writer. A field that is not named stays as it is.
    """
    date = rating.manual_date()
    if date is None and not _is_past_correction(rating, dates):
        return {}
    changes: dict[str, str | None] = {"state": "set" if date else None}
    # The marker records that the target's date is Facet's, so a reset to the file date takes
    # it out -- never a capture time another tool wrote. One that Facet's date replaces is kept
    # in facet:DateTimeOriginalReplaced and put back by that reset: in a file without an EXIF
    # date it can be the only one there is.
    owns_taken = dates.state == "set"
    if owns_taken and _is_edited_date(dates.taken, dates.taken_written):
        # Another editor's date by now: a new correction replaces and keeps it, a reset leaves it.
        owns_taken = False
        if date is None and dates.taken_replaced:
            changes["taken_replaced"] = None
    if date is not None:
        changes["taken"] = changes["taken_written"] = date
        # A correction another library wrote is kept like another tool's date: for an undated
        # scan it can be the only one. A date replaced before it is the older one and stays.
        known = any(is_same_walltime(own, dates.taken) for own in (date, *rating.past_corrections))
        if dates.taken and (not owns_taken or not (known or dates.taken_replaced)):
            changes["taken_replaced"] = dates.taken
    elif owns_taken:
        changes["taken"] = dates.taken_replaced
        if dates.taken_replaced:
            changes["taken_replaced"] = None
    if date is None and dates.taken_written:
        changes["taken_written"] = None
    # photoshop:DateCreated carries the same full date and time (MWG pairs the two), but
    # only where there is none or the target holds Facet's own: another tool's value may be
    # the only true date a scan has, so it is neither replaced nor removed. MWG readers also
    # prefer it to the IPTC date, so it is not added beside a different one.
    owned_created = _owns_date_created(dates.created, dates.created_written)
    if date is not None and (owned_created or not dates.created) and not _is_other_iptc_date(dates.iptc, date):
        changes["created"] = changes["created_written"] = date
    else:
        if owned_created:
            changes["created"] = None
        if dates.created_written:
            changes["created_written"] = None
    # Camera time and correction describe a corrected photo. A camera time this library does
    # not know stays, and so does one that is not the photo's date after the reset.
    if date is not None:
        camera = rating.camera_date() or dates.camera
        correction = time_correction(camera, date)
        if camera:
            changes["camera"] = camera
        if correction or dates.correction:
            changes["correction"] = correction
    else:
        if dates.camera and (dates.camera == rating.date_taken or is_same_walltime(dates.camera, rating.date_taken)):
            changes["camera"] = None
        if dates.correction:
            changes["correction"] = None
    return changes


class TargetGps(NamedTuple):
    """The location fields a sidecar holds before the write."""
    # ``exif:GPSLatitude`` and ``exif:GPSLongitude`` as they were read, and the valid pair they make.
    latitude: str | None = None
    longitude: str | None = None
    place: tuple[float, float] | None = None
    # ``facet:GPSWritten`` and ``facet:GPSReplaced``.
    written: tuple[float, float] | None = None
    replaced: tuple[float, float] | None = None
    # ``facet:GPSState``.
    state: str | None = None


_TARGET_GPS_TAGS = ("XMP-exif:GPSLatitude", "XMP-exif:GPSLongitude",
                    "XMP-facet:GPSWritten", "XMP-facet:GPSReplaced", "XMP-facet:GPSState")


def _coordinate_pair(latitude: float | None, longitude: float | None) -> tuple[float, float] | None:
    if latitude is None or longitude is None or not valid_coordinate_pair(latitude, longitude):
        return None
    return latitude, longitude


def _degrees(text: str | None, _axis: str = "") -> float | None:
    """A signed coordinate as ExifTool prints it."""
    number = _as_number(text)
    return number if isinstance(number, float) else None


def _target_gps(values: list[str | None], coordinate: Callable[[str | None, str], float | None]) -> TargetGps:
    """``values`` are those of ``_TARGET_GPS_TAGS``; ``coordinate(text, "NS" or "EW")`` reads one in degrees."""
    latitude, longitude, written, replaced, state = values

    def copied(text: str | None) -> tuple[float, float] | None:
        latitude, _, longitude = (text or "").partition(",")
        return _coordinate_pair(_degrees(latitude), _degrees(longitude))
    return TargetGps(latitude, longitude, _coordinate_pair(coordinate(latitude, "NS"), coordinate(longitude, "EW")),
                     copied(written), copied(replaced), state)


def _gps_text(place: tuple[float, float]) -> str:
    return ",".join(str(float(value)) for value in place)


def _same_place(one: tuple[float | None, float | None], other: tuple[float | None, float | None]) -> bool:
    """Whether two locations are one, as far as a file keeps them; ``(None, None)`` is a cleared one."""
    return all(a is b is None or a is not None and b is not None and abs(a - b) <= _COORDINATE_TOLERANCE
               for a, b in zip(one, other))


def _gps_changes(rating: XmpRating, held: TargetGps) -> dict[str, tuple[float, float] | None] | None:
    """The location fields of a sidecar to set or to remove (``None``), by TargetGps name.

    Shared by the ExifTool and the plain-XML writer. A field that is not named stays as it is.
    ``facet:GPSState`` always becomes ``rating.gps_state()``, except for a ``None`` answer: the sidecar
    holds no location that this library had, and nothing in it changes.
    """
    def known(place: tuple[float | None, float | None]) -> bool:
        return any(_same_place(place, past) for past in rating.past_locations)
    state = rating.gps_state()
    facets_own = held.place is not None and held.written is not None and _same_place(held.place, held.written)
    # An earlier version left the marker without a copy.
    uncopied = held.state == "set" and held.written is None
    changes: dict[str, tuple[float, float] | None] = {}
    if state is None:
        left = held.written or (held.place if uncopied else None)
        if not (known(left) if left else held.state == "cleared" and known((None, None))):
            return None
        # The coordinates of another program stay, and so do those without a copy.
        still_cleared = held.state == "cleared" and held.latitude is None and held.longitude is None
        if facets_own or still_cleared and held.replaced:
            changes["place"] = held.replaced
        changes.update({name: None for name in ("written", "replaced") if getattr(held, name)})
        return changes
    place = _coordinate_pair(rating.gps_latitude, rating.gps_longitude)
    changes["place"] = place
    if place or held.written:
        changes["written"] = place
    # A location another library wrote is kept like another program's; one replaced before it stays instead.
    if held.place and (not (facets_own or uncopied) or not (
            held.replaced or known(held.place) or place and _same_place(held.place, place))):
        changes["replaced"] = held.place
    elif held.replaced and held.state == "set" and not held.place:
        # Another program removed the location since: the one before it must not come back.
        changes["replaced"] = None
    return changes


def _gps_args(changes: dict[str, tuple[float, float] | None]) -> list[str]:
    """The ExifTool arguments for :func:`_gps_changes`."""
    args = []
    if "place" in changes:
        latitude, longitude = changes["place"] or ("", "")
        args += [f"-XMP-exif:GPSLatitude={latitude}", f"-XMP-exif:GPSLongitude={longitude}"]
    for name, tag in (("written", "GPSWritten"), ("replaced", "GPSReplaced")):
        if name in changes:
            place = changes[name]
            args.append(f"-XMP-facet:{tag}={_gps_text(place) if place else ''}")
    return args


# The dates ExifTool writes back exactly as it read them: a year, a month, a day or a walltime
# to the minute or second, with an optional zone; the seconds with an optional fraction.
_EXACT_DATE = re.compile(
    r"[0-9]{4}(?:([:-])(?:0[1-9]|1[0-2])(?:\1(?:0[1-9]|[12][0-9]|3[01])"
    r"(?:[ T](?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9](?:\.[0-9]+)?)?(?:Z|[+-][0-9]{2}:[0-9]{2})?)?)?)?")


def _date_args(rating: XmpRating, dates: TargetDates) -> list[str]:
    """The ExifTool arguments for :func:`_date_changes`.

    ExifTool cuts or rejects a date in a form it does not know ("circa 1950" becomes "1950"), so
    another tool's date in such a form could never be put back: the export is refused instead.
    """
    changes = _date_changes(rating, dates)
    # The value a correction is about to replace, or the one a reset is about to put back.
    replaced = changes.get("taken_replaced") if changes.get("state") else changes.get("taken")
    if replaced and not _EXACT_DATE.fullmatch(replaced):
        raise UnrestorableDateError(replaced)
    tags = dict(zip(TargetDates._fields, _TARGET_DATE_TAGS))
    return [f"-{tags[name]}={value or ''}" for name, value in changes.items()]


def _sidecar_values(sidecar: str, tags: tuple[str, ...]) -> list[str | None]:
    """The photo's own values of ``tags`` in a sidecar about to be rebuilt.

    For the plain-XML writer, which replaces the whole file and must carry them over. Only a
    missing sidecar has none: one that cannot be opened or parsed may hold another tool's date
    (a single bare ``&`` in a hand-edited file is enough), so it is refused.
    """
    try:
        root = _read_xmp(sidecar)
    except FileNotFoundError:
        return [None] * len(tags)
    except (OSError, ET.ParseError, LookupError, ValueError) as ex:  # the last two: an encoding the parser cannot decode
        raise MetadataPreconditionError(f"Cannot read {sidecar}; make it readable before exporting") from ex
    # Only the photo's own fields: a composite also lists its ingredients, each with a date, further down.
    packet = next(root.iter(f"{{{NS_RDF}}}RDF"), None)
    own = [] if packet is None else packet.findall(f"{{{NS_RDF}}}Description")

    def value(name: str) -> str | None:
        """Written as an attribute (darktable) or as a child element (exiftool), as the import reads it."""
        found = [node.get(name) for node in own] + [child.text for node in own for child in node.findall(name)]
        return next((text.strip() for text in found if text and text.strip()), None)
    return [value(name) if name else None for name in map(_xml_name, tags)]


def _sidecar_held(sidecar: str) -> tuple[TargetDates, TargetGps]:
    """The capture-time and location fields of a sidecar about to be rebuilt."""
    values = _sidecar_values(sidecar, _TARGET_DATE_TAGS + _TARGET_GPS_TAGS)
    dates = len(_TARGET_DATE_TAGS)
    return TargetDates(*values[:dates]), _target_gps(values[dates:], coordinate_degrees)


def _apply_facet_nodes(desc, rating: XmpRating, held: TargetDates = TargetDates(),
                       held_gps: TargetGps = TargetGps()) -> None:
    """Populate Facet's fields onto a fresh ``rdf:Description`` element.

    Used only by the pure-Python fallback writer (``build_xmp``). The exiftool
    path upserts into an existing sidecar / embeds in-file instead, so this never
    has to merge with foreign nodes.
    """
    _, keyword_state = merge_keyword_state([], rating.all_keywords(), ai=rating.ai_tags,
                                          manual=[*rating.manual_tags, *rating.hierarchy_paths])
    desc.set(f"{{{NS_FACET}}}KeywordState", serialize_keyword_state(keyword_state))
    _, hierarchy_state = merge_keyword_state([], _hierarchical_paths(rating),
                                            ai=_generated_hierarchy_paths(rating), manual=rating.hierarchy_paths)
    desc.set(f"{{{NS_FACET}}}HierarchyState", serialize_keyword_state(hierarchy_state))
    desc.set(f"{{{NS_XMP}}}MetadataDate", _utc_now())
    for review_tag, text in rating.review_fields().items():
        if text:
            desc.set(f"{{{NS_FACET if review_tag in _FACET_REVIEW_TAGS else NS_XMP}}}{review_tag}", text)
    for tag, date in zip(_TARGET_DATE_TAGS, held._replace(**_date_changes(rating, held))):
        xml_name = _xml_name(tag)
        if xml_name and date:
            desc.set(xml_name, date)
    gps_changes = _gps_changes(rating, held_gps)
    state = held_gps.state if gps_changes is None else rating.gps_state()
    if state:
        desc.set(f"{{{NS_FACET}}}GPSState", state)
    gps_changes = gps_changes or {}
    if "place" not in gps_changes:
        for name, held_text in zip(_COORDINATE_TAGS, (held_gps.latitude, held_gps.longitude)):
            if held_text:
                desc.set(f"{{{NS_EXIF}}}{name}", held_text)
    for name, copied in (("GPSWritten", gps_changes.get("written", held_gps.written)),
                         ("GPSReplaced", gps_changes.get("replaced", held_gps.replaced))):
        if copied:
            desc.set(f"{{{NS_FACET}}}{name}", _gps_text(copied))
    if place := gps_changes.get("place"):
        for name, value, directions in zip(_COORDINATE_TAGS, place, ("NS", "EW")):
            magnitude, reference = _gps_ref(value, directions)
            # Rounded first: 47.99999999999999 is 48 degrees, not 47 degrees and 60 minutes, which nothing reads.
            degrees, minutes = divmod(round(magnitude * 60, 10), 60)
            desc.set(f"{{{NS_EXIF}}}{name}", f"{int(degrees)},{minutes:.10f}{reference}")

    keywords = rating.all_keywords()
    if keywords:
        _rdf_bag(desc, f"{{{NS_DC}}}subject", keywords)

    if rating.caption:
        node = ET.SubElement(desc, f"{{{NS_DC}}}description")
        alt = ET.SubElement(node, f"{{{NS_RDF}}}Alt")
        li = ET.SubElement(alt, f"{{{NS_RDF}}}li")
        li.set(f"{{{NS_XML}}}lang", "x-default")
        li.text = rating.caption

    hierarchical = _hierarchical_paths(rating)
    if hierarchical:
        _rdf_bag(desc, f"{{{NS_LR}}}hierarchicalSubject", hierarchical)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_description():
    """Build an empty ``x:xmpmeta`` tree; return ``(xmpmeta, rdf:Description)``."""
    xmpmeta = ET.Element(f"{{{NS_X}}}xmpmeta")
    xmpmeta.set(f"{{{NS_X}}}xmptk", "Facet")
    rdf = ET.SubElement(xmpmeta, f"{{{NS_RDF}}}RDF")
    desc = ET.SubElement(rdf, f"{{{NS_RDF}}}Description")
    desc.set(f"{{{NS_RDF}}}about", "")
    return xmpmeta, desc


def _serialize(xmpmeta) -> str:
    """Render an ``x:xmpmeta`` element as a wrapped, indented XMP packet."""
    ET.indent(xmpmeta, space="  ")
    body = ET.tostring(xmpmeta, encoding="unicode")
    return _XPACKET_HEADER + body + _XPACKET_FOOTER


def build_xmp(rating: XmpRating, held: TargetDates = TargetDates(), held_gps: TargetGps = TargetGps()) -> str:
    """Render the XMP packet for ``rating`` as a UTF-8 XML string.

    ``held`` and ``held_gps`` are the capture-time and location fields of the sidecar it replaces.
    """
    xmpmeta, desc = _new_description()
    _apply_facet_nodes(desc, rating, held, held_gps)
    return _serialize(xmpmeta)


def _holds_packet(path: str, xml: str) -> bool:
    """Whether ``path`` is this packet of the writer without ExifTool, from any day."""
    try:
        with open(path, encoding="utf-8") as handle:
            held = handle.read()
    except (OSError, UnicodeError):
        return False
    return _PACKET_DATE.sub("", held, count=1) == _PACKET_DATE.sub("", xml, count=1)


def newest_sidecar(image_path: str) -> str | None:
    """The sidecar named after the photo that an import reads: the one changed last, ``<image>.xmp`` on a tie."""
    found = [path for suffix in (".xmp", ".facet.xmp") if os.path.exists(path := image_path + suffix)]
    return max(found, key=os.path.getmtime) if found else None


def _passed_over(sidecar: str) -> bool:
    """Whether an import would read the photo's other sidecar, so not what an export left in this one."""
    return newest_sidecar(sidecar.removesuffix(".xmp").removesuffix(".facet")) != sidecar


def let_an_import_read(sidecar: str) -> None:
    """Make ``sidecar``, just exported with ExifTool, the one an import reads.

    An older export without ExifTool can have left a newer ``<image>.facet.xmp``. That file
    gets the time of ``sidecar``: a newer time for ``sidecar`` would make the undated review
    of somebody else in it look new.
    """
    if not _passed_over(sidecar):
        return
    own = sidecar.removesuffix(".xmp") + ".facet.xmp"
    try:
        os.utime(own, ns=(os.stat(own).st_atime_ns, os.stat(sidecar).st_mtime_ns))
    except OSError as ex:
        logger.warning("An import reads the older data of %s before %s: %s", own, sidecar, ex)


def _xml_target(image_path: str, rating: XmpRating, *, overwrite: bool) -> tuple[str, str, bool]:
    """The sidecar the writer without ExifTool writes, its packet, and whether it can stay as it is."""
    target = sidecar_path(image_path, overwrite=overwrite)
    _refuse_lone_temp(target)
    xml = build_xmp(rating, *_sidecar_held(target))
    primary = _contained_sidecar(image_path, ".xmp")
    holder = target if os.path.exists(target) else primary
    unchanged = _holds_packet(holder, xml) and not _passed_over(holder)
    return holder if unchanged else target, xml, unchanged


def write_sidecar(image_path: str, rating: XmpRating, *, overwrite: bool = False) -> dict:
    """Write an XMP sidecar for ``image_path``.

    Returns a status dict::

        {"ok": True, "sidecar": "<path>", "skipped": False, "unchanged": bool, "overwrote": bool}

    When a darktable-authored ``<image>.xmp`` already exists and ``overwrite``
    is False, the data is written to ``<image>.facet.xmp`` instead (and
    ``"sidecar"`` reflects that). A sidecar that holds the same data already is left
    as it is (``"unchanged"``), unless an import would pass it over. The original image is
    never touched.
    """
    target, xml, unchanged = _xml_target(image_path, rating, overwrite=overwrite)
    if unchanged:
        return {"ok": True, "sidecar": target, "skipped": False, "unchanged": True, "overwrote": False}
    overwrote = os.path.exists(target)
    # Atomic-ish write: write to a temp file in the same dir then replace, so a
    # crash mid-write can't leave a half-written sidecar that an editor reads.
    tmp = target + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(xml)
        os.replace(tmp, target)
    except OSError:
        # Don't leave a half-written .tmp sidecar littering the photo tree.
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return {
        "ok": True,
        "sidecar": target,
        "skipped": False,
        "unchanged": False,
        "overwrote": overwrote,
    }


# --- exiftool writer: embed in-file + write/merge the sidecar -----------------
#
# exiftool surgically updates only the named tags and preserves every other node
# — crucially darktable's ``darktable:history`` / ``masks_history`` block. It is
# therefore the safe channel both for embedding metadata into the image file (so
# Lightroom / digiKam / immich / Apple / Synology Photos see it) and for merging
# into an existing darktable-authored ``<img>.xmp`` sidecar. When exiftool is not
# installed, ``write_metadata`` falls back to the dependency-free ``write_sidecar``.

# Formats where embedding metadata in-file is safe and standard. Derived from
# the shared extension tables (see utils/image_loading.py) rather than
# hand-maintained, so a format Facet newly scans (e.g. Canon .hif) is not
# silently excluded from embedding while a byte-identical container under a
# different extension (e.g. .heic) is embedded. KNOWN_HEIF_EXTENSIONS (the
# container set), not the decoder-gated HEIF_EXTENSIONS: exiftool needs no
# pillow-heif to write a sidecar or embed into a HEIF container.
SAFE_EMBED_EXTS = frozenset(
    {ext.lstrip(".") for ext in JPEG_EXTENSIONS | KNOWN_HEIF_EXTENSIONS}
) | {"tif", "tiff", "png", "dng"}


def exiftool_available() -> bool:
    """Return True if an exiftool binary is reachable.

    Checks the repo-root ``exiftool.exe`` first (Windows bundle), then PATH.
    """
    return _resolve_exiftool() is not None


def _resolve_exiftool():
    """Locate an exiftool executable, or None."""
    import shutil

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bundled = os.path.join(project_root, "exiftool.exe")
    if os.path.isfile(bundled):
        return bundled
    return shutil.which("exiftool") or shutil.which("exiftool.exe")


# exiftool 13.23 - 13.27 mis-parse an XMP attribute whose value ends in "="
# when another attribute follows (darktable writes ``darktable:params="...=="
# darktable:multi_name="..."``) and emit malformed XML while exiting 0.
_DEFECTIVE_EXIFTOOL_MIN = (13, 23)
_DEFECTIVE_EXIFTOOL_FIXED = (13, 28)
_JSON_REGION_MIN = (12, 65)


@functools.lru_cache(maxsize=8)
def _cached_exiftool_version(exe: str) -> tuple[int, int]:
    """Cache successful version probes only; exceptions are never cached."""
    result = subprocess.run([exe, "-ver"], capture_output=True, text=True,
                            encoding='utf-8', timeout=15)
    match = re.match(r"\s*(\d+)\.(\d+)", result.stdout or "")
    if result.returncode != 0 or match is None:
        raise ValueError("ExifTool version probe failed")
    return int(match.group(1)), int(match.group(2))


def _exiftool_version(exe: str) -> tuple[int, int] | None:
    """Return a known version, retrying unavailable probes on the next call."""
    try:
        return _cached_exiftool_version(exe)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None


def exiftool_defective_version() -> tuple[int, int] | None:
    """The resolved exiftool's version when it is 13.23 - 13.27, else None."""
    exe = _resolve_exiftool()
    version = _exiftool_version(exe) if exe else None
    if version is not None and _DEFECTIVE_EXIFTOOL_MIN <= version < _DEFECTIVE_EXIFTOOL_FIXED:
        return version
    return None


class DefectiveExifToolError(RuntimeError):
    """The installed ExifTool is a release known to corrupt XMP sidecars."""


def _refuse_defective_exiftool_version(version: tuple[int, int] | None) -> None:
    if version is not None and _DEFECTIVE_EXIFTOOL_MIN <= version < _DEFECTIVE_EXIFTOOL_FIXED:
        label = ".".join(map(str, version))
        raise DefectiveExifToolError(
            f"exiftool {label} corrupts XMP sidecars that contain darktable edit "
            "history (bug in 13.23-13.27); upgrade to 13.28 or newer"
        )


def _parse_xmp(data: bytes) -> ET.Element:
    """Parse XMP bytes, rejecting any ``DOCTYPE`` declaration.

    A standard XMP packet never declares a DTD, so refusing one closes the
    entity-expansion ("billion laughs") DoS class without adding a third-party
    parser. Returns the root element.
    """
    if b"<!DOCTYPE" in data.upper():
        raise ET.ParseError("DOCTYPE declarations are not allowed in XMP sidecars")
    return ET.fromstring(data)


def _read_xmp(path: str) -> ET.Element:
    """The root element of the sidecar ``path``."""
    with open(path, "rb") as handle:
        return _parse_xmp(handle.read())


def _assert_well_formed_xmp(path: str) -> None:
    """Raise ``ET.ParseError`` unless ``path`` parses."""
    _read_xmp(path)


class MetadataPreconditionError(RuntimeError):
    """Existing metadata cannot safely be inspected or modified."""
    # The photo's file, set by a caller that checks many of them.
    photo = ""


class UnrestorableDateError(MetadataPreconditionError):
    """Another program's capture date has a form ExifTool could not write back after a correction.

    Unlike its parent's, this message is safe to show: a fixed sentence and the value, no path.
    """
    MESSAGE = ('Another program wrote the capture date "{value}", which Facet could not put back later; '
               "change or remove it in that program, then export again")
    MAX_VALUE = 60

    def __init__(self, value: str):
        shown = "".join(char if char.isprintable() else " " for char in value)
        self.value = shown if len(shown) <= self.MAX_VALUE else shown[:self.MAX_VALUE - 1] + "…"
        super().__init__(self.MESSAGE.format(value=self.value))


class OnlyCopyLeftError(MetadataPreconditionError):
    """ExifTool was stopped between removing a file and renaming its temporary one."""


def _refuse_lone_temp(target: str) -> None:
    """Refuse a missing ``target`` whose ExifTool temporary file is still there.

    ExifTool writes a new sidecar directly, so that file replaced an existing one
    and now holds the only copy of it. A new sidecar would hide it, and the export
    after that one would remove it (``_remove_stale_temp``).
    """
    temp = target + _EXIFTOOL_TEMP_SUFFIX
    if os.path.lexists(target) or os.path.islink(temp) or not os.path.isfile(temp):
        return
    raise OnlyCopyLeftError(
        f"{target} is missing, and {temp} is the only copy left of it because ExifTool was stopped while "
        f"writing; rename it to {os.path.basename(target)}, then export again")


def _region_list(info: dict) -> list[dict]:
    regions = info.get("RegionList", [])
    if not isinstance(regions, list) or any(not isinstance(region, dict) for region in regions):
        raise MetadataPreconditionError("Invalid MWG region list; repair existing face metadata before exporting")
    return regions


def _region_is_owned(region: dict) -> bool:
    return (isinstance(region.get("Extensions"), dict)
            and region["Extensions"].get("XMP-facet:RegionOwner") == "Facet")


def _pixel_dimensions(value) -> tuple[float, float] | None:
    if not isinstance(value, dict) or value.get("Unit") != "pixel":
        return None
    try:
        dimensions = (float(value["W"]), float(value["H"]))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if any(not math.isfinite(size) or size <= 0 for size in dimensions):
        return None
    return dimensions


def _region_dimensions_allow_update(regions: list[FaceRegion], info: dict, foreign: list[dict]) -> bool:
    """True unless the current or foreign regions' image dimensions make a region write unsafe."""
    if not regions:
        return True
    dimensions = {"W": regions[0].image_width, "H": regions[0].image_height, "Unit": "pixel"}
    mixed = any(r.image_width != dimensions["W"] or r.image_height != dimensions["H"] for r in regions)
    incompatible = foreign and _pixel_dimensions(info.get("AppliedToDimensions")) != _pixel_dimensions(dimensions)
    if mixed or _pixel_dimensions(dimensions) is None or incompatible:
        logger.warning("Skipping face regions: current faces have different image dimensions or "
                       "foreign regions use different or unknown dimensions; other metadata will be exported")
        return False
    return True


def _comparable_regions(regions: list[dict]) -> list[str]:
    """Regions in one order and with their areas as numbers: ExifTool returns those as written."""
    return sorted(json.dumps({**region, "Area": {name: _as_number(str(value)) for name, value in region["Area"].items()}},
                             sort_keys=True) if isinstance(region.get("Area"), dict) else "" for region in regions)


def _region_args(regions: list[FaceRegion], existing: dict | None = None) -> list[str]:
    """Replace explicitly Facet-owned regions, preserving every unmarked region.

    No arguments when the file holds exactly these regions already.

    MWG Extensions carry ownership per rectangle: names and geometry are not
    identity. Legacy unmarked Facet exports are preserved too, since they cannot
    be distinguished safely from another editor's annotations.
    """
    info = dict(existing or {})
    old_regions = _region_list(info)
    foreign = [region for region in old_regions if not _region_is_owned(region)]
    owned = [region for region in old_regions if _region_is_owned(region)]
    if not regions and not owned:
        return []
    if not _region_dimensions_allow_update(regions, info, foreign):
        return []
    wanted = [{"Name": r.name, "Type": "Face",
               "Area": {"X": round(r.x, 6), "Y": round(r.y, 6),
                        "W": round(r.w, 6), "H": round(r.h, 6), "Unit": "normalized"},
               "Extensions": {"XMP-facet:RegionOwner": "Facet"}} for r in regions]
    if regions and _comparable_regions(owned) == _comparable_regions(wanted) and _pixel_dimensions(
            info.get("AppliedToDimensions")) == (regions[0].image_width, regions[0].image_height):
        return []
    # Modify individual list entries rather than rewriting the foreign structs:
    # unknown extension namespaces must survive even if ExifTool cannot expose
    # or serialize their fields in JSON.
    args = ["-api", "StructFormat=JSON"]
    for region in owned:
        args.append("-XMP-mwg-rs:RegionList-=" + json.dumps(region, ensure_ascii=False))
    if regions and not foreign:
        args.extend([f"-XMP-mwg-rs:RegionAppliedToDimensionsW={regions[0].image_width}",
                     f"-XMP-mwg-rs:RegionAppliedToDimensionsH={regions[0].image_height}",
                     "-XMP-mwg-rs:RegionAppliedToDimensionsUnit=pixel"])
    for region in wanted:
        # Literal Unicode avoids ExifTool's handling of JSON unicode escapes.
        args.append("-XMP-mwg-rs:RegionList+=" + json.dumps(region, ensure_ascii=False))
    return args


def _raw_json_literals(value):
    """ExifTool emits numeric/boolean-looking XMP strings as JSON literals."""
    if isinstance(value, dict):
        return {key: _raw_json_literals(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_raw_json_literals(item) for item in value]
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "null" if value is None else value


def _has_boolean(value):
    if type(value) is bool:
        return True
    if isinstance(value, dict):
        return any(_has_boolean(child) for child in value.values())
    return isinstance(value, list) and any(_has_boolean(child) for child in value)


def _restore_region_boolean_case(value, node):
    """Restore only coerced leaves; all other JSON values keep their raw form."""
    if not _has_boolean(value):
        return value
    if type(value) is bool:
        if len(node) or node.text is None or node.text.casefold() != ('true' if value else 'false'):
            raise ValueError('invalid literal region value')
        return node.text
    if isinstance(value, list):
        members = node.findall(f'./{{{NS_RDF}}}Bag/{{{NS_RDF}}}li')
        if len(members) != len(value):
            raise ValueError('region list differs between reads')
        return [_restore_region_boolean_case(child, member) for child, member in zip(value, members)]
    restored = value.copy()
    for key, child in value.items():
        if _has_boolean(child):
            prefix, _, local = key.rpartition(':')
            matches = [member for member in node if member.tag.rsplit('}', 1)[-1] == (local or key)
                       and (not prefix or '/' + prefix + '/' in member.tag)]
            if len(matches) != 1:
                raise ValueError('region field differs between reads')
            restored[key] = _restore_region_boolean_case(child, matches[0])
    return restored


def _exiftool_config() -> str:
    """Require the shipped private-tag definitions before inspecting or writing metadata."""
    config = os.path.join(os.path.dirname(__file__), "facet_exiftool.config")
    try:
        with open(config, "rb") as handle:
            handle.read(1)
    except OSError as ex:
        raise RuntimeError("Facet ExifTool configuration is unavailable; reinstall Facet before exporting metadata") from ex
    return config


def _regions_from_record(record: dict, target: str, exe: str, *, timeout: int,
                         config: str | None = None) -> dict:
    """Validate the RegionInfo of a parsed record; booleans need lossless readback."""
    info = record.get("RegionInfo", {})
    if not isinstance(info, dict):
        raise ValueError("invalid MWG structure")
    if _has_boolean(info):
        exact = run_exiftool_process(
            [exe, '-config', config or _exiftool_config(), '-X', '-struct', '-XMP-mwg-rs:RegionInfo', target],
            timeout=timeout)
        root = ET.fromstring(exact.stdout)
        nodes = root.findall('.//{http://ns.exiftool.org/XMP/XMP-mwg-rs/1.0/}RegionInfo')
        if (exact.returncode or root.tag != f'{{{NS_RDF}}}RDF'
                or len(root.findall(f'{{{NS_RDF}}}Description')) != 1 or len(nodes) != 1
                or any(node.tag.rsplit('}', 1)[-1] == 'Error' for node in root.iter())):
            raise ValueError('cannot read exact region literals')
        info = _restore_region_boolean_case(info, nodes[0])
    return _raw_json_literals(info)


def _read_existing_regions(target: str, exe: str, *, timeout: int) -> dict:
    """Read structured MWG metadata before writing; fail closed on read errors."""
    if not os.path.exists(target):
        return {}
    config = _exiftool_config()
    try:
        if target.lower().endswith(".xmp"):
            _assert_well_formed_xmp(target)
        result = run_exiftool_process(
            [exe, "-config", config, "-struct", "-json", "-XMP-mwg-rs:RegionInfo", target],
            timeout=timeout,
        )
        # ExifTool emits numeric-looking strings as unquoted JSON numbers.
        # Subtraction matches their lexical value, so 1.50 must not become 1.5.
        records = (json.loads(result.stdout, parse_int=str, parse_float=str)
                   if result.returncode == 0 else None)
        if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
            raise ValueError("invalid metadata response")
        if 'Error' in records[0]:
            raise ValueError("metadata read failed")
        return _regions_from_record(records[0], target, exe, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, AttributeError, ET.ParseError) as ex:
        raise MetadataPreconditionError(f"Cannot read face metadata for {target}; repair it before exporting") from ex


def _union(*lists: list[str]) -> list[str]:
    """Order-preserving union of several keyword lists (first occurrence wins)."""
    seen: set[str] = set()
    merged: list[str] = []
    for item in (item for sub in lists for item in sub):
        if item and item not in seen:
            seen.add(item)
            merged.append(item)
    return merged


def _as_number(raw: str | None) -> float | str | None:
    try:
        return float(raw) if raw else None
    except (TypeError, ValueError):  # no number, or a list from a malformed file
        return raw


def is_score_rating(rating: str | None, score_rating: str | None) -> bool:
    """Whether a file's ``xmp:Rating`` is still the one ``facet:ScoreRating`` marks as made from the score."""
    return _as_number(score_rating) is not None and _as_number(rating) == _as_number(score_rating)


FAVORITE_TAKEN_BACK = "0"
_FACET_REVIEW_TAGS = ("ReviewDecision", "ScoreRating", "Favorite")
_IPTC_ARG = "-IPTC:"
# ExifTool's default for an IPTC block that declares no character set.
_IPTC_LATIN = "cp1252"
_IPTC_UTF8 = "UTF8"
_EXIFTOOL_TEMP_SUFFIX = "_exiftool_tmp"
_KEYWORD_TAGS = ("XMP:Subject", "IPTC:Keywords", "XMP:HierarchicalSubject")
# What only a photo holds of the values an export writes.
_EMBEDDED_READS = ("-IPTC:Caption-Abstract", "-IPTC:CodedCharacterSet",
                   "-EXIF:GPSLatitude#", "-EXIF:GPSLatitudeRef#", "-EXIF:GPSLongitude#", "-EXIF:GPSLongitudeRef#")
_COORDINATE_TAGS = ("GPSLatitude", "GPSLongitude")
# Less than a millimetre: what is lost between a coordinate and its degrees and minutes in a file.
_COORDINATE_TOLERANCE = 1e-8


class FileReview(NamedTuple):
    """What a file holds of a review: its rating, the mark of score stars, its label, ``facet:Favorite``.

    ``other_rated``: the photo beside this sidecar, or the sidecar of this photo, keeps
    score stars out of both.
    """
    rating: str | None = None
    score_rating: str | None = None
    label: str | None = None
    other_rated: bool = False
    favorite: str | None = None


def _takes_reject_back(rating: XmpRating, held: FileReview) -> bool:
    """Whether the file holds a reject that the account's review contradicts."""
    return _as_number(held.rating) == RATING_REJECTED and rating.contradicts_reject()


def _planned_review(rating: XmpRating, held: FileReview) -> dict[str, str]:
    """The review values one write changes in a file that holds ``held``.

    An empty value removes the field, an absent one leaves it. A reject in the file
    goes when the account's review contradicts it. ``held.score_rating`` is what an
    earlier export left with stars made from the score. For a photo the account never
    rated, such stars go only where the file holds no rating, a 0 or the marked stars,
    and neither does its other file: any other rating was given by somebody.
    ``only_when_unrated: false`` lets them replace that one too. When this export
    writes none the marker goes, and the stars it marks go with it unless the photo's
    review or another program has replaced them since.
    """
    fields = rating.review_fields()
    facets_own = is_score_rating(held.rating, held.score_rating)
    reject_goes = _takes_reject_back(rating, held)
    if "ScoreRating" in fields and rating.score_yields() and (
            held.other_rated or _as_number(held.rating) and not (facets_own or reject_goes)):
        del fields["Rating"], fields["ScoreRating"]
    if reject_goes:
        fields.setdefault("Rating", "0")
    if held.label == LABEL_REJECTED and rating.contradicts_reject():
        fields.setdefault("Label", "")
    if held.favorite is not None and fields.get("Label"):
        fields["Favorite"] = ""
    if held.score_rating is not None and "ScoreRating" not in fields:
        fields["ScoreRating"] = ""
        if "Rating" not in fields and facets_own:
            fields["Rating"] = ""
    return fields


def _review_args(rating: XmpRating, held: FileReview) -> list[str]:
    """The review arguments of one write (``_planned_review``)."""
    return _format_review(_planned_review(rating, held))


def _format_review(planned: dict[str, str]) -> list[str]:
    return [f"-XMP{'-facet' if name in _FACET_REVIEW_TAGS else ''}:{name}={value}" for name, value in planned.items()]


def _exiftool_tag_args(rating: XmpRating, existing_flat: list[str],
                       existing_hier: list[str], *,
                       keyword_state=None, hierarchy_state=None, reconcile=False,
                       held: FileReview = FileReview(), dates: TargetDates = TargetDates(),
                       gps: TargetGps | None = None) -> list[str]:
    """Build the exiftool ``-Tag=value`` args for ``rating`` (no exe, no target).

    Keyword lists are cleared then rewritten additively by default. Explicit
    reconciliation removes only stale Facet-owned flat keywords; foreign values
    in both flat and hierarchy fields remain preserved, and repeated exports do not
    accumulate duplicates. Face regions are merged separately using explicit
    per-region ownership. ``xmp:Label`` belongs to Facet once favourite or reject was
    reviewed, so it is emitted like ``xmp:Rating`` -- an empty value clears the exiftool tag,
    which is what un-favouriting must do; see ``XmpRating.review_fields`` for a field
    nobody reviewed. Caption is set only when present, so an
    external value is not wiped when Facet has none. Only the default caption
    language is edited; all other language alternatives are preserved.
    ``gps`` is what a sidecar holds of the location. ``None`` is an original: its EXIF location was
    overwritten by the embed, so it gets no copy and a reset leaves its coordinates alone.
    """
    args = _review_args(rating, held) + _date_args(rating, dates)
    state = rating.gps_state()
    gps_changes: dict[str, tuple[float, float] | None] | None
    if gps is None:
        gps_changes = {"place": _coordinate_pair(rating.gps_latitude, rating.gps_longitude)} if state else {}
    else:
        gps_changes = _gps_changes(rating, gps)
    if gps_changes is not None:
        # A reset to file GPS must drop the marker an earlier export left in the
        # sidecar, or the next import restores the reverted manual location.
        args += [f"-XMP-facet:GPSState={state or ''}", *_gps_args(gps_changes)]
    if rating.caption:
        # An unqualified lang-alt write deletes every other language.
        args.append(f"-XMP-dc:Description-x-default={rating.caption}")
        args.append(f"{_IPTC_ARG}Caption-Abstract={rating.caption}")
    # Flat keywords (mirrored to IPTC for legacy tools): clear then replace with
    # the merged list -- existing names plus Facet's, minus the stale Facet-owned
    # names a ``reconcile`` run removes.
    args += ["-XMP-dc:Subject=", f"{_IPTC_ARG}Keywords="]
    flat, marker = merge_keyword_state(existing_flat, rating.all_keywords(), keyword_state,
                                      reconcile=reconcile, ai=rating.ai_tags,
                                      manual=[*rating.manual_tags, *rating.hierarchy_paths])
    args.append(f"-XMP-facet:KeywordState={serialize_keyword_state(marker)}")
    for keyword in flat:
        args.append(f"-XMP-dc:Subject={keyword}")
        args.append(f"{_IPTC_ARG}Keywords={keyword}")
    # Each field has separate ownership. Never infer authority from a flat name
    # or a generated Category/People prefix in an unmarked foreign packet.
    args.append("-XMP-lr:HierarchicalSubject=")
    hierarchical, marker = merge_keyword_state(existing_hier, _hierarchical_paths(rating), hierarchy_state,
                                               reconcile=reconcile, ai=_generated_hierarchy_paths(rating),
                                               manual=rating.hierarchy_paths)
    args.append(f"-XMP-facet:HierarchyState={serialize_keyword_state(marker)}")
    for path in hierarchical:
        args.append(f"-XMP-lr:HierarchicalSubject={path}")
    return args


def _as_iptc_latin(text: str) -> str:
    """The text as ExifTool stores it in IPTC without a declared character set: one ``?`` per other letter."""
    return text.encode(_IPTC_LATIN, 'replace').decode(_IPTC_LATIN)


def _undamaged_iptc(keywords: list[str], subject: list[str]) -> list[str]:
    """IPTC names, minus the damaged copies of ``dc:subject`` names.

    An export before 1.34.0 wrote ``Москва`` to IPTC as ``??????``. Read back as
    a name of another program, it joined ``dc:subject``, which was right until then.
    """
    damaged = {_as_iptc_latin(name) for name in subject} - set(subject)
    return [name for name in keywords if name not in damaged]


def _listify(value) -> list[str]:
    """Stringify scalar names (including ExifTool JSON numbers) into a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return [name for v in value for name in _listify(v)]
    # The caller must recover literal spelling before normalizing names.
    if type(value) is bool:
        raise RuntimeError('Boolean keyword needs lossless readback before export')
    return [str(value)] if str(value) else []



def _exiftool_record(raw: str) -> dict:
    """A successful process can still return an Error record or invalid shape."""
    try:
        # Numeric-looking keyword names must keep their exact spelling:
        # 1.50 and 1e3 are names, not values to round/expand. This reader is
        # shared by keywords and the separately JSON-encoded private marker.
        records = json.loads(raw, parse_int=str, parse_float=str)
    except (ValueError, TypeError) as ex:
        raise RuntimeError('Cannot read existing metadata: invalid ExifTool JSON; export refused') from ex
    if (not isinstance(records, list) or len(records) != 1
            or not isinstance(records[0], dict) or 'Error' in records[0]):
        raise RuntimeError('Cannot read existing metadata: invalid/Error ExifTool record; export refused')
    return records[0]


def _read_exact_boolean_names(target: str, exe: str, fields: list[str], *, timeout: int) -> dict[str, list[str]]:
    """JSON booleans erase original case; RDF/XML retains the literal names."""
    result = run_exiftool_process(
        [exe, '-config', _exiftool_config(), '-q', '-m', '-X', '-XMP-dc:Subject', '-IPTC:Keywords',
         '-XMP-lr:HierarchicalSubject', target], timeout=timeout)
    if result.returncode:
        raise RuntimeError('Cannot read exact keyword names; export refused')
    try:
        root = ET.fromstring(result.stdout)
        if root.tag != f'{{{NS_RDF}}}RDF' or len(root.findall(f'{{{NS_RDF}}}Description')) != 1:
            raise ValueError('invalid keyword RDF record')
        if any(node.tag.rsplit('}', 1)[-1] == 'Error' for node in root.iter()):
            raise ValueError('keyword metadata read failed')
        exact = {}

        def literal(node):
            # -X base64-encodes a value XML cannot carry (control characters).
            if node.get(f'{{{NS_RDF}}}datatype', '').endswith('#base64Binary'):
                return base64.b64decode(node.text or '', validate=False).decode('utf-8', 'surrogateescape')
            return node.text or ''
        namespaces = {'Subject': 'XMP/XMP-dc', 'Keywords': 'IPTC/IPTC',
                      'HierarchicalSubject': 'XMP/XMP-lr'}
        for key in fields:
            qualified = f'{{http://ns.exiftool.org/{namespaces[key]}/1.0/}}{key}'
            nodes = list(root.iter(qualified))
            if len(nodes) != 1:
                raise ValueError('missing or ambiguous keyword field')
            members = nodes[0].findall(f'.//{{{NS_RDF}}}li')
            if members:
                if any(len(member) for member in members):
                    raise ValueError('invalid keyword list')
                exact[key] = [literal(member) for member in members]
            elif len(nodes[0]):
                raise ValueError('invalid keyword scalar')
            else:
                exact[key] = [literal(nodes[0])]
        return exact
    except (ET.ParseError, ValueError, binascii.Error) as ex:
        raise RuntimeError('Cannot read exact keyword names; export refused') from ex


def _keywords_from_record(record: dict, target: str, exe: str, *, timeout: int) -> tuple[list[str], list[str]]:
    """Validate the keyword-family fields of a parsed record and normalise them."""
    for key in ('Subject', 'Keywords', 'HierarchicalSubject'):
        value = record.get(key)
        # ExifTool emits numeric and true/false tokens for literal names.
        # Numbers retain lexical spelling in _exiftool_record; booleans
        # need lossless XML readback below. Null/nested containers stay invalid.
        if key in record and not (type(value) in (str, bool)
                or isinstance(value, list) and all(type(item) in (str, bool) for item in value)):
            raise RuntimeError('Cannot read existing keywords: malformed list; export refused')
    boolean_fields = [key for key in ('Subject', 'Keywords', 'HierarchicalSubject')
                      if type(record.get(key)) is bool or isinstance(record.get(key), list)
                      and any(type(value) is bool for value in record[key])]
    if boolean_fields:
        record.update(_read_exact_boolean_names(target, exe, boolean_fields, timeout=timeout))
    subject = _listify(record.get('Subject'))
    flat = _union(subject, _undamaged_iptc(_listify(record.get('Keywords')), subject))
    return flat, _listify(record.get('HierarchicalSubject'))


def _read_existing_metadata(target: str, exe: str, *, timeout: int, strict=False) -> tuple[list[str], list[str]]:
    """Read flat/hierarchical names; existing-file failures must not clear them."""
    try:
        result = run_exiftool_process(
            [exe, "-config", _exiftool_config(),
             "-q", "-m", "-json", "-XMP-dc:Subject", "-IPTC:Keywords",
             "-XMP-lr:HierarchicalSubject", target],
            timeout=timeout,
        )
        if result.returncode != 0:
            raise RuntimeError('Cannot read existing keywords; export refused')
        return _keywords_from_record(_exiftool_record(result.stdout), target, exe, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError, RuntimeError) as ex:
        if strict:
            raise RuntimeError('Cannot read existing keywords; export refused before clearing metadata') from ex
        return [], []


def _keyword_state_from_record(record: dict, marker_name: str = 'KeywordState') -> dict | None:
    """Validate a private ownership marker; absent markers grant no ownership."""
    raw = record.get(marker_name)
    if marker_name in record and not isinstance(raw, str):
        raise RuntimeError('Unsupported or invalid Facet keyword ownership; export refused')
    state = parse_keyword_state(raw)
    if raw is not None and state is None:
        raise RuntimeError('Unsupported or invalid Facet keyword ownership; export refused')
    return state


def _read_keyword_states(target: str, exe: str, *, timeout: int) -> tuple[dict | None, dict | None]:
    """Read both field ownership markers in one ExifTool invocation."""
    if not os.path.exists(target):
        return None, None
    try:
        result = run_exiftool_process([exe, '-config', _exiftool_config(), '-json',
                                      '-XMP-facet:KeywordState', '-XMP-facet:HierarchyState', target],
                                     timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as ex:
        raise RuntimeError('Cannot read keyword ownership before export') from ex
    if result.returncode:
        raise RuntimeError('Cannot read keyword ownership before export')
    record = _exiftool_record(result.stdout)
    return (_keyword_state_from_record(record),
            _keyword_state_from_record(record, 'HierarchyState'))


class ExportState(NamedTuple):
    """Everything one pre-write state read yields, from a single ExifTool command.

    ``regions`` and both ownership markers fail closed (a precondition error / an
    ownership refusal); ``flat``/``hier`` follow the keyword
    read's own contract — an existing file whose keywords cannot be read never
    gets them cleared, so non-strict callers receive empty lists instead.
    """
    regions: dict
    flat: list[str]
    hier: list[str]
    keyword_state: dict | None
    hierarchy_state: dict | None = None
    review: FileReview = FileReview()
    dates: TargetDates = TargetDates()
    gps: TargetGps = TargetGps()
    # Every value read, as ``Group:Name``: what a write is compared with.
    tags: dict = {}


def _read_export_state(target: str, exe: str, *, timeout: int,
                       strict_keywords: bool) -> ExportState:
    """Read every family the pre-write merge needs in ONE ExifTool command.

    Replaces the three per-family reads (regions, keywords, keyword state),
    each a round trip to ExifTool per photo; the per-family error
    contracts are unchanged and enforced on the shared record. A file-level
    failure answers with the strictest of them (the face precondition), which
    is what the separate reads converged on for unreadable files anyway.
    """
    _refuse_lone_temp(target)
    if not os.path.exists(target):
        return ExportState({}, [], [], None)
    config = _exiftool_config()
    try:
        if target.lower().endswith(".xmp"):
            _assert_well_formed_xmp(target)
        result = run_exiftool_process(
            [exe, "-config", config, "-q", "-m", "-struct", "-G0", "-json",
             "-XMP-mwg-rs:RegionInfo", "-XMP-dc:Subject", "-IPTC:Keywords",
             "-XMP-lr:HierarchicalSubject",
             "-XMP-facet:KeywordState", "-XMP-facet:HierarchyState",
             "-XMP-xmp:Rating", "-XMP-facet:ScoreRating", "-XMP-xmp:Label", "-XMP-facet:Favorite",
             "-XMP-facet:ReviewDecision", "-XMP-xmp:MetadataDate", "-XMP-dc:Description",
             "-XMP-facet:GPSState", "-XMP-facet:GPSWritten", "-XMP-facet:GPSReplaced",
             "-XMP-exif:GPSLatitude#", "-XMP-exif:GPSLongitude#",
             *(f"-{tag}" for tag in _TARGET_DATE_TAGS),
             *(() if target.lower().endswith(".xmp") else _EMBEDDED_READS), target],
            timeout=timeout,
        )
        if result.returncode != 0:
            raise MetadataPreconditionError(f"Cannot read face metadata for {target}; repair it before exporting")
        records = json.loads(result.stdout, parse_int=str, parse_float=str)
        if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
            raise MetadataPreconditionError(f"Cannot read face metadata for {target}; repair it before exporting")
        tags = records[0]
        # Only the coordinates are in several groups, and nothing below reads those by name.
        record = {name.rpartition(':')[2]: value for name, value in tags.items()}
        if 'Error' in record:
            raise MetadataPreconditionError(f"Cannot read face metadata for {target}; repair it before exporting")
        try:
            regions = _regions_from_record(record, target, exe, timeout=timeout, config=config)
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, AttributeError, ET.ParseError) as ex:
            raise MetadataPreconditionError(f"Cannot read face metadata for {target}; repair it before exporting") from ex
        try:
            flat, hier = _keywords_from_record(record, target, exe, timeout=timeout)
        except (subprocess.TimeoutExpired, OSError, RuntimeError) as ex:
            if strict_keywords:
                raise RuntimeError('Cannot read existing keywords; export refused before clearing metadata') from ex
            flat, hier = [], []
        state = _keyword_state_from_record(record)
        hierarchy_state = _keyword_state_from_record(record, 'HierarchyState')
        return ExportState(regions, flat, hier, state, hierarchy_state,
                           FileReview(record.get('Rating'), record.get('ScoreRating'), record.get('Label'),
                                      favorite=record.get('Favorite')),
                           _target_dates(record),
                           _target_gps([str(tags.get(f"XMP:{tag.partition(':')[2]}", "")).strip() or None
                                        for tag in _TARGET_GPS_TAGS], _degrees),
                           # The exact spelling of keywords that ExifTool returns as true or false.
                           {name: record.get(name.rpartition(':')[2]) if name in _KEYWORD_TAGS else value
                            for name, value in tags.items()})
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, AttributeError, ET.ParseError,
            LookupError) as ex:  # LookupError: an encoding the parser does not know
        raise MetadataPreconditionError(f"Cannot read face metadata for {target}; repair it before exporting") from ex


def _try_read_record(target: str, exe: str, *tags: str, timeout: int) -> dict | None:
    """What ``target`` holds of ``tags``, or None where ExifTool cannot read it."""
    try:
        result = run_exiftool_process([exe, "-config", _exiftool_config(), "-q", "-m", "-json", *tags, target],
                                      timeout=timeout)
        return _exiftool_record(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, RuntimeError):
        return None


def _photo_is_rated(photo: str, exe: str, *, timeout: int) -> bool:
    """Whether the photo itself holds a rating that somebody gave; one ExifTool cannot read tells of none."""
    record = _try_read_record(photo, exe, "-XMP-xmp:Rating", "-XMP-facet:ScoreRating", timeout=timeout) or {}
    rating = record.get('Rating')
    return bool(_as_number(rating)) and not is_score_rating(rating, record.get('ScoreRating'))


def _held_review(target: str, rating: XmpRating, state: ExportState, exe: str, *, timeout: int) -> FileReview:
    """The review a write into ``target`` meets.

    The photo beside a sidecar is read only when score stars that give way to a
    rating would go into the sidecar.
    """
    held = state.review
    if (target.lower().endswith(".xmp") and rating.score_yields()
            and _planned_review(rating, held).get("ScoreRating")):
        return held._replace(other_rated=_photo_is_rated(target[:-4], exe, timeout=timeout))
    return held


def _same_value(name: str, wanted: list[str], held: list[str]) -> bool:
    """Whether a file that holds ``held`` in the tag ``name`` would read the same after writing ``wanted``."""
    if wanted == held:
        return True
    if name in ("KeywordState", "HierarchyState") and not held:
        return not any(json.loads(wanted[0])[names] for names in ("owned", "deleted", "ai", "manual"))
    if len(wanted) != 1 or len(held) != 1:
        return False
    if name in ("DateTimeOriginal", "DateCreated"):
        return wanted[0].replace("-", ":").replace("T", " ") == held[0]
    if name in _COORDINATE_TAGS:
        new, old = _as_number(wanted[0]), _as_number(held[0])
        return isinstance(new, float) and isinstance(old, float) and abs(new - old) <= _COORDINATE_TOLERANCE
    return False


def _holds_all(target: str, tag_args: list[str], tags: dict) -> bool:
    """Whether ``target``, which holds ``tags``, has every value of ``tag_args`` already."""
    has_iptc = os.path.splitext(target)[1].lower() not in {".xmp", *KNOWN_HEIF_EXTENSIONS}
    wanted: dict[tuple[str, str], list[str]] = {}
    for argument in tag_args:
        tag, _, value = argument.partition("=")
        group, _, name = tag.removeprefix("-").removesuffix("-x-default").partition(":")
        values = wanted.setdefault((group.partition("-")[0], name), [])
        if value:
            values.append(value)
    for (group, name), values in wanted.items():
        if group == "IPTC" and not has_iptc:
            continue
        held = tags.get(f"{group}:{name}", [])
        if isinstance(held, bool):  # how ExifTool returns the text "true" or "false", in any case
            values, held = [value.lower() for value in values], str(held).lower()
        if not _same_value(name, values, [str(item) for item in (held if isinstance(held, list) else [held])]):
            return False
    return True


def _review_time_args(target: str, rating: XmpRating, held: FileReview, tags: dict, *, confirms: bool) -> list[str]:
    """Keep the time an import takes as that of the review the time the review was changed.

    That is ``xmp:MetadataDate``, else the time of the file. A date is renewed where one
    is and the review changes, and never added: darktable leaves it as it is when it
    writes, so its own later edits would carry the date of an export. A sidecar without
    one keeps its file time when somebody's review in it stays as it is. Stars made from
    the score are nobody's review, and neither is taking them or their marker back. They
    can take the place of a reject the account took back, though, and that is a review.
    ``confirms``: the export confirms a review that an import would pass over (``_passed_over``).
    """
    planned = _planned_review(rating, held)
    if planned.pop("ScoreRating", "") or planned.get("Rating") == "":  # emptied only where score stars go
        planned.pop("Rating", None)
    review_stays = (not confirms and not _takes_reject_back(rating, held)
                    and _holds_all(target, _format_review(planned), tags))
    if tags.get("XMP:MetadataDate"):
        return [] if review_stays else [f"-XMP-xmp:MetadataDate={_utc_now()}"]
    reviewed = (held.label is not None or held.favorite is not None or tags.get("XMP:ReviewDecision") is not None
                or held.rating is not None and not is_score_rating(held.rating, held.score_rating))
    return ["-P"] if review_stays and reviewed and target.lower().endswith(".xmp") else []


def _exiftool_write_args(target: str, rating: XmpRating, exe: str, *, timeout: int,
                         reconcile: bool = False, state: ExportState | None = None,
                         held: FileReview | None = None) -> list[str] | None:
    """Inspect a target and build its write without changing either file.

    None: the file holds all of it already and can stay as it is. ``state`` and ``held`` are what the caller
    already read for this target.
    """
    config = _exiftool_config()
    # Validate structural metadata first so malformed existing packets retain
    # the metadata-precondition contract before any original/companion write.
    # Read all families together while preserving both ownership markers.
    if state is None:
        state = _read_export_state(target, exe, timeout=timeout,
                                   strict_keywords=os.path.exists(target))
    if held is None:
        held = _held_review(target, rating, state, exe, timeout=timeout)
    existing_regions = state.regions
    existing_flat, existing_hier = state.flat, state.hier
    keyword_state, hierarchy_state = state.keyword_state, state.hierarchy_state
    tag_args = _exiftool_tag_args(rating, existing_flat, existing_hier,
                                  keyword_state=keyword_state, hierarchy_state=hierarchy_state, reconcile=reconcile,
                                  held=held, dates=state.dates,
                                  gps=state.gps if target.lower().endswith(".xmp") else None)
    version = _exiftool_version(exe)
    _refuse_defective_exiftool_version(version)
    region_args: list[str] = []
    if version is not None and version >= _JSON_REGION_MIN:
        region_args = _region_args(rating.regions, existing_regions)
    elif rating.regions or existing_regions:
        logger.warning("Skipping face regions: JSON region writes require ExifTool 12.65 or newer; "
                       "other metadata will be exported")
    # The original's EXIF DateTimeOriginal is the camera's time and is never written: a
    # corrected time goes to its XMP packet only (``exif:DateTimeOriginal`` with
    # ``facet:DateState``), so the camera time on disk survives and "Use file date" still
    # finds it (exiftool_batch.without_facet_date leaves Facet's XMP date out).
    gps_state = rating.gps_state()
    if not target.lower().endswith(".xmp") and gps_state:
        for axis, value, directions in (("Latitude", rating.gps_latitude, "NS"),
                                         ("Longitude", rating.gps_longitude, "EW")):
            coordinate, reference = "", ""
            if gps_state == "set":
                assert value is not None
                magnitude, reference = _gps_ref(value, directions)
                coordinate = str(magnitude)
            tag_args += [f"-EXIF:GPS{axis}={coordinate}", f"-EXIF:GPS{axis}Ref={reference}"]
    if not target.lower().endswith(".xmp") and os.path.exists(target):
        tag_args = _iptc_text_args(tag_args, target, exe, timeout=timeout,
                                   declared=state.tags.get("IPTC:CodedCharacterSet") == _IPTC_UTF8)
    if os.path.exists(target):
        # An account that reviewed nothing confirms nothing: ``let_an_import_read`` is enough for it.
        confirms = bool(rating.reviewed_fields) and target.lower().endswith(".xmp") and _passed_over(target)
        if not region_args and not confirms and _holds_all(target, tag_args, state.tags):
            return None
        tag_args += _review_time_args(target, rating, held, state.tags, confirms=confirms)
    return [exe, "-config", config, "-q", "-m", "-overwrite_original", *tag_args, *region_args, target]


def _iptc_takes_any_text(target: str, exe: str, *, replaced: set[str], timeout: int) -> bool:
    """Whether the file's IPTC block, which does not declare UTF-8, can.

    Declaring it changes how every text already in the block is read, so it is
    safe only while that text is plain ASCII, the same bytes either way. The
    fields in ``replaced`` are written anew: what they hold now does not count.
    """
    record = _try_read_record(target, exe, "-IPTC:all", timeout=timeout)
    if record is None:
        return False
    staying = [value for name, value in record.items() if name != 'SourceFile' and name not in replaced]
    return json.dumps(staying, ensure_ascii=False).isascii()


def _iptc_text_args(tag_args: list[str], target: str, exe: str, *, timeout: int, declared: bool) -> list[str]:
    """Keep IPTC text readable when it holds letters outside Western European.

    ExifTool writes IPTC as Latin unless the block declares UTF-8, and turns
    every other letter into ``?``. Such a value is written only where UTF-8 is
    (``declared``) or can be declared; elsewhere it stays in XMP and its IPTC field is emptied,
    so no older value of that field contradicts XMP.
    """
    beyond = [arg for arg in tag_args
              if arg.startswith(_IPTC_ARG) and _as_iptc_latin(arg) != arg]
    if not beyond:
        return tag_args
    replaced = {arg[len(_IPTC_ARG):].partition("=")[0] for arg in tag_args if arg.startswith(_IPTC_ARG)}
    if declared or _iptc_takes_any_text(target, exe, replaced=replaced, timeout=timeout):
        return [*tag_args, f"{_IPTC_ARG}CodedCharacterSet={_IPTC_UTF8}"]
    kept: list[str] = []
    for arg in tag_args:
        emptied = arg.partition("=")[0] + "="
        if arg not in beyond:
            kept.append(arg)
        elif emptied not in tag_args and emptied not in kept:
            kept.append(emptied)
    return kept


def _remove_stale_temp(target: str, timeout: int) -> None:
    """Remove the temporary file a killed ExifTool left beside its target.

    ExifTool refuses a target whose ``_exiftool_tmp`` file exists, so every later
    export of that photo failed. A run of ours is stopped after ``timeout``
    seconds: an older file belongs to no running one. Without its target it is
    the only copy ExifTool left, so it stays; ``_refuse_lone_temp`` refuses that
    export before it gets here.
    """
    temp = target + _EXIFTOOL_TEMP_SUFFIX
    if not os.path.lexists(target):
        return
    try:
        status = os.lstat(temp)
        if stat.S_ISREG(status.st_mode) and time.time() - status.st_mtime > timeout:
            os.remove(temp)
            logger.warning("Removed a leftover ExifTool temporary file: %s", temp)
    except OSError:
        pass


def _require_exiftool() -> str:
    exe = _resolve_exiftool()
    if not exe:
        raise RuntimeError("exiftool binary not available")
    return exe


def _run_exiftool(target: str, rating: XmpRating, *, timeout: int, reconcile=False,
                  precomputed_args: list[str] | None = None) -> bool:
    """Re-read a target immediately before its write, preserving foreign state.

    Returns whether the target was left alone because it holds everything already.
    ``precomputed_args`` supplies the merge plan when the caller already read
    this exact target's state (the embed path reads the sidecar once as its
    precondition and reuses that read for the sidecar write)."""
    exe = _require_exiftool()
    sidecar = (_contained_sidecar(target[:-4], target[-4:])
               if target.lower().endswith(".xmp") else None)
    args = precomputed_args if precomputed_args is not None else \
        _exiftool_write_args(target, rating, exe, timeout=timeout, reconcile=reconcile)
    if args is None:
        if sidecar:
            let_an_import_read(sidecar)
        return True
    snapshot = None
    if sidecar and os.path.exists(sidecar):
        with open(sidecar, "rb") as handle:
            snapshot = handle.read()
    _remove_stale_temp(target, timeout)
    try:
        result = run_exiftool_process(args, timeout=timeout)
    except subprocess.TimeoutExpired as ex:
        raise RuntimeError(f"exiftool timed out after {timeout}s on {target}") from ex
    if result.returncode != 0:
        raise RuntimeError(
            f"exiftool failed (exit {result.returncode}): "
            f"{(result.stderr or result.stdout)[:300]}"
        )
    if sidecar:
        try:
            _assert_well_formed_xmp(sidecar)
        except (ET.ParseError, OSError) as ex:
            if snapshot is None:
                if os.path.exists(sidecar):
                    os.remove(sidecar)
            else:
                with open(sidecar, "wb") as handle:
                    handle.write(snapshot)
            raise RuntimeError(
                f"exiftool produced malformed XMP for {target} ({ex}); original restored"
            ) from ex
        let_an_import_read(sidecar)
    return False


def _preview_packet_identity(path: str):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise MetadataPreconditionError('Metadata target must be an ordinary file')
    if info.st_size > 16 * 1024 * 1024:
        raise MetadataPreconditionError('Existing metadata is too large to preview')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def preview_metadata_write(image_path: str, rating: XmpRating, *, overwrite: bool = False,
                           timeout: int = 60) -> dict:
    """Validate the actual serializer/merge without writing an export target.

    This is not an apply token: the caller must bind/recheck file identities,
    metadata and tool policy before writing. Private ExifTool configuration may
    be prepared just as for a normal metadata read. ``review`` in the answer is
    what the write changes of the file's review (``_planned_review``); the writer
    without ExifTool replaces the whole file, so there it also removes what it does
    not write. ``unchanged``: the file holds everything already and stays as it is.
    """
    try:
        ET.fromstring(build_xmp(rating))
    except (ET.ParseError, UnicodeError):
        raise MetadataPreconditionError('Metadata contains unsupported XML characters') from None
    if exiftool_available():
        _refuse_defective_exiftool_version(exiftool_defective_version())
        target = _contained_sidecar(image_path, '.xmp')
        before = _preview_packet_identity(target)
        exe = _require_exiftool()
        tool_stat = os.stat(exe)
        tool = (tool_stat.st_dev, tool_stat.st_ino, tool_stat.st_size, tool_stat.st_mtime_ns, tool_stat.st_ctime_ns)
        state = _read_export_state(target, exe, timeout=timeout, strict_keywords=before is not None)
        held = _held_review(target, rating, state, exe, timeout=timeout)
        args = _exiftool_write_args(target, rating, exe, timeout=timeout, state=state, held=held)
        after = os.stat(exe)
        if (before != _preview_packet_identity(target)
                or tool != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            raise MetadataPreconditionError('Metadata changed during preview')
        return {'sidecar': target, 'writer': 'exiftool',
                'tool_identity': [exe, *tool],
                'review': _planned_review(rating, held), 'unchanged': args is None,
                'face_regions': (_exiftool_version(exe) or (0, 0)) >= _JSON_REGION_MIN}
    _preview_packet_identity(sidecar_path(image_path, overwrite=overwrite))  # before anything reads it
    target, _, unchanged = _xml_target(image_path, rating, overwrite=overwrite)
    if os.path.islink(target) or os.path.lexists(target + '.tmp'):
        raise MetadataPreconditionError('Metadata target needs inspection before writing')
    # Refuses a non-regular or oversized target; None is a new file.
    replaced = _preview_packet_identity(target) is not None
    removed = dict.fromkeys(('Rating', 'Label', 'ReviewDecision'), '') if replaced else {}
    return {'sidecar': target, 'writer': 'xml', 'face_regions': False, 'unchanged': unchanged,
            'review': {**removed, **rating.review_fields()}}


def write_confirmed_metadata(image_path: str, rating: XmpRating, *, target: str, writer: str,
                             expected_identity: list[int] | None, timeout: int = 60) -> None:
    """Write the approved sidecar name without switching writer or fallback.

    Rechecks are not filesystem compare-and-swap: an external writer can still
    race the final replace/tool invocation. No originals are embedded here.
    """
    if target not in {_contained_sidecar(image_path, '.xmp'), _contained_sidecar(image_path, '.facet.xmp')}:
        raise MetadataPreconditionError('Metadata destination changed')
    expected = tuple(expected_identity) if expected_identity is not None else None
    if _preview_packet_identity(target) != expected:
        raise MetadataPreconditionError('Metadata destination changed')
    if writer == 'exiftool':
        if not exiftool_available():
            raise MetadataPreconditionError('Metadata writer changed')
        _refuse_defective_exiftool_version(exiftool_defective_version())
        _run_exiftool(target, rating, timeout=timeout)
        return
    if writer != 'xml' or exiftool_available():
        raise MetadataPreconditionError('Metadata writer changed')
    xml = build_xmp(rating, *_sidecar_held(target))
    ET.fromstring(xml)
    descriptor, temporary = tempfile.mkstemp(prefix='.facet-export-', suffix='.xmp.tmp', dir=os.path.dirname(target))
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(xml)
            handle.flush()
            os.fsync(handle.fileno())
        mode_source = target if expected is not None else image_path
        os.chmod(temporary, os.stat(mode_source).st_mode & 0o666)
        if _preview_packet_identity(target) != expected:
            raise MetadataPreconditionError('Metadata destination changed')
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_metadata(image_path: str, rating: XmpRating, *, overwrite: bool = False,
                   embed_original: bool = False, timeout: int = 60,
                   reconcile_keywords: bool = False) -> dict:
    """Write Facet metadata for the whole photo ecosystem.

    With exiftool present: writes/merges the ``<img>.xmp`` sidecar — the only
    channel darktable reads after import, and the only safe channel for
    proprietary RAW (whose originals are never modified). When ``embed_original``
    is True it ALSO embeds in-file for safe formats (JPEG/HEIC/TIFF/PNG/DNG) so
    the whole ecosystem (Lightroom / digiKam / immich / Apple / Synology Photos)
    sees it. ``embed_original`` defaults to False, so the original file is never
    modified unless the caller explicitly opts in. Without exiftool: falls back to
    the dependency-free pure-XML ``write_sidecar`` (``overwrite`` then governs the
    ``.facet.xmp`` no-clobber divert); the original is never touched.

    A file that holds everything already is not written again; the top of this module names the
    one exception. ``embedded`` names the original only if it was written, and ``unchanged``
    says that no file was.
    """
    if not exiftool_available():
        if reconcile_keywords:
            raise RuntimeError("Keyword reconciliation requires ExifTool; no sidecar was changed")
        result = write_sidecar(image_path, rating, overwrite=overwrite)
        result["embedded"] = None
        return result
    _refuse_defective_exiftool_version(exiftool_defective_version())

    ext = os.path.splitext(image_path)[1].lower().lstrip(".")
    sidecar = _contained_sidecar(image_path, ".xmp")
    embedded = None
    if embed_original and ext in SAFE_EMBED_EXTS:
        # Validate all companion fields, including keyword ownership and face
        # structures, before embedding into the original. Re-read before writes:
        # the sidecar read doubles as the precondition and the sidecar write's
        # merge plan (the image write cannot change the sidecar in between).
        exe = _require_exiftool()
        state = _read_export_state(sidecar, exe, timeout=timeout, strict_keywords=os.path.exists(sidecar))
        held = _held_review(sidecar, rating, state, exe, timeout=timeout)
        sidecar_args = _exiftool_write_args(sidecar, rating, exe, timeout=timeout, reconcile=reconcile_keywords,
                                            state=state, held=held)
        image_args = None
        # Score stars that stay out of the sidecar stay out of the photo too.
        kept_out = rating.score_yields() and not _planned_review(rating, held).get("ScoreRating")
        if kept_out:
            state = _read_export_state(image_path, exe, timeout=timeout, strict_keywords=True)
            image_args = _exiftool_write_args(image_path, rating, exe, timeout=timeout, reconcile=reconcile_keywords,
                                              state=state, held=state.review._replace(other_rated=True))
        image_stays = kept_out and image_args is None
        if not image_stays:
            image_stays = _run_exiftool(image_path, rating, timeout=timeout, reconcile=reconcile_keywords,
                                        precomputed_args=image_args)
        if not image_stays:
            embedded = image_path
        unchanged = sidecar_args is None
        if unchanged:
            let_an_import_read(sidecar)
        else:
            unchanged = _run_exiftool(sidecar, rating, timeout=timeout, reconcile=reconcile_keywords,
                                      precomputed_args=sidecar_args)
    else:
        unchanged = _run_exiftool(sidecar, rating, timeout=timeout, reconcile=reconcile_keywords)
    return {"ok": True, "embedded": embedded, "sidecar": sidecar, "skipped": False,
            "unchanged": unchanged and embedded is None}


def build_root_filter(root: str) -> tuple[str, list]:
    """Build a ``(where, params)`` pair selecting photos at or under ``root``.

    LIKE wildcards (``%`` ``_`` ``\\``) in the resolved root are escaped so a
    literal wildcard in a directory name matches literally, not as a pattern.
    Shared by the sidecar import and export so both filter identically.
    """
    abs_root = os.path.abspath(root)
    prefix = os.path.join(abs_root, "")
    like_prefix = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "WHERE path = ? OR path LIKE ? ESCAPE '\\'", [abs_root, like_prefix + "%"]


def sidecar_scope(root: str | None, user_id: str | None) -> tuple[str, list]:
    """Intersect CLI root selection with a named user's viewer visibility."""
    where, params = build_root_filter(root) if root else ("", [])
    if user_id:
        from api.db_helpers import get_visibility_clause
        visibility, visibility_params = get_visibility_clause(user_id)
        root_condition = where.removeprefix("WHERE ") or "1=1"
        where = f"WHERE ({root_condition}) AND ({visibility})"
        params += visibility_params
    return where, params


class RatingColumns(NamedTuple):
    """SQL fragments that select one photo's ratings for an export query.

    ``columns`` is spliced into the SELECT list, ``join`` right after
    ``FROM photos``, and ``params`` bind the join — so they come BEFORE
    :func:`build_root_filter`'s own params in the argument list. ``scope`` is the
    account whose review the columns hold, ``''`` for the shared one: the edit
    clocks to read with them.
    """

    columns: str
    join: str
    params: list
    scope: str


def rating_columns(user_id: str | None) -> RatingColumns:
    """Rating-column SQL for an export, per-user when the install is multi-user.

    In multi-user mode the viewer writes ratings to ``user_preferences`` and
    leaves ``photos.star_rating`` / ``is_favorite`` / ``is_rejected`` at 0, so an
    exporter that reads the ``photos`` columns for a named user exports nothing
    but zeros (CLAUDE.md: ``user_preferences`` holds the per-user ratings, the
    ``photos`` columns are the single-user/global fallback). Shared by
    :func:`export_sidecars` and ``facet.py --export-manifest`` so the two
    exporters cannot drift apart.

    Both branches emit the SAME column ALIASES, so every caller reads
    ``row["star_rating"]`` / ``["is_favorite"]`` / ``["is_rejected"]`` without
    knowing which source it got. Without ``user_id`` nothing is imported from
    ``api.config`` at all, keeping a global export free of the viewer's config
    (and secret) bootstrap.
    """
    if user_id:
        from api.config import is_multi_user_enabled
        if is_multi_user_enabled():
            return RatingColumns(
                "COALESCE(up.star_rating, 0) AS star_rating, "
                "COALESCE(up.is_favorite, 0) AS is_favorite, "
                "COALESCE(up.is_rejected, 0) AS is_rejected, COALESCE(up.is_kept, 0) AS is_kept",
                "LEFT JOIN user_preferences up "
                "ON up.photo_path = photos.path AND up.user_id = ?",
                [user_id], user_id,
            )
    return RatingColumns("star_rating, is_favorite, is_rejected, is_kept", "", [], "")


def _cli_face_regions(conn, path: str, width, height) -> list[FaceRegion]:
    """Named face regions for one photo (CLI export; single-user, no visibility)."""
    rows = conn.execute(
        "SELECT pe.name AS name, f.bbox_x1, f.bbox_y1, f.bbox_x2, f.bbox_y2, "
        "f.photo_path,f.is_manual,f.manual_source,f.manual_width,f.manual_height "
        "FROM faces f JOIN persons pe ON f.person_id = pe.id "
        "WHERE f.photo_path = ? AND pe.name IS NOT NULL AND f.bbox_x1 IS NOT NULL",
        (path,),
    ).fetchall()
    from db.manual_faces import export_dimensions
    return [FaceRegion.from_bbox(r['name'], r['bbox_x1'], r['bbox_y1'], r['bbox_x2'], r['bbox_y2'], *dimensions)
            for r in rows if (dimensions := export_dimensions(r, width, height))]


# Chunked IN clauses stay far below SQLite's variable limit (the codebase's
# other batched reads use the same margin).
_REGION_BATCH = 450


def _cli_face_regions_bulk(conn, paths: list[str], dims: dict[str, tuple],
                           *, failures: dict[str, Exception] | None = None) -> dict[str, list[FaceRegion]]:
    """Named face regions for a whole export batch in one query per chunk.

    The per-photo query made a 10k-photo export pay 10k indexed lookups; one
    chunked IN (...) per 450 paths collapses that to ~22 queries total."""
    by_path: dict[str, list[FaceRegion]] = {path: [] for path in paths}
    from db.manual_faces import export_dimensions
    for start in range(0, len(paths), _REGION_BATCH):
        chunk = paths[start:start + _REGION_BATCH]
        placeholders = ','.join('?' * len(chunk))
        rows = conn.execute(
            "SELECT pe.name AS name, f.bbox_x1, f.bbox_y1, f.bbox_x2, f.bbox_y2, "
            "f.photo_path,f.is_manual,f.manual_source,f.manual_width,f.manual_height "
            "FROM faces f JOIN persons pe ON f.person_id = pe.id "
            f"WHERE f.photo_path IN ({placeholders}) AND pe.name IS NOT NULL AND f.bbox_x1 IS NOT NULL",
            chunk,
        ).fetchall()
        for r in rows:
            path = r['photo_path']
            width, height = dims.get(path, (None, None))
            try:
                if (dimensions := export_dimensions(r, width, height)) is not None:
                    by_path[path].append(
                        FaceRegion.from_bbox(r['name'], r['bbox_x1'], r['bbox_y1'], r['bbox_x2'], r['bbox_y2'], *dimensions))
            except (ValueError, TypeError, OverflowError) as ex:
                if failures is None:
                    raise
                failures[path] = ex
    return by_path


def export_sidecars(conn, root: str | None = None, *, embed_original: bool = False,
                    timeout: int = 60, user_id: str | None = None,
                    xmp_export_cfg: dict | None = None, derive_stars: bool = False,
                    reconcile_keywords: bool = False) -> dict:
    """Write/merge ``<image>.xmp`` sidecars from the DB for all photos (or a subtree).

    By default operates on the global rating columns (``photos.star_rating`` /
    ``is_favorite`` / ``is_rejected``). When ``user_id`` is given and multi-user
    mode is enabled, the user's own ratings from ``user_preferences`` are exported
    instead (joined and ``COALESCE``-d to 0). With ``embed_original`` it also
    embeds metadata into the original image files for safe formats (proprietary
    RAW is never modified). Returns counts of photos: ``written`` (a file was) /
    ``unchanged`` (its files hold everything already) / ``embedded`` (the original was
    written) / ``missing`` (file gone from disk) / ``errors``.
    """
    ratings = rating_columns(user_id)
    where, params = sidecar_scope(root, user_id)
    rows = conn.execute(
        f"SELECT photos.path AS path, tags, caption, category, {ratings.columns}, "
        f"aggregate, image_width, image_height, gps_latitude, gps_longitude, gps_manually_set, date_taken, date_manually_set FROM photos {ratings.join} {where}",
        ratings.params + params,
    ).fetchall()
    rows = [dict(row) for row in rows]
    attach_capture_times(conn, rows)
    attach_past_locations(conn, rows)
    cfg = dict(xmp_export_cfg or {})
    if derive_stars:
        sr = dict(cfg.get("score_to_rating", {}))
        sr["enabled"] = True
        cfg["score_to_rating"] = sr
    manual_map = load_manual_tags_map(conn, [r["path"] for r in rows])
    reviewed = reviewed_fields(conn, rows, ratings.scope)
    on_disk = [r["path"] for r in rows if os.path.exists(r["path"])]
    dims = {r["path"]: (r["image_width"], r["image_height"]) for r in rows}
    region_failures: dict[str, Exception] = {}
    regions_by_path = _cli_face_regions_bulk(conn, on_disk, dims, failures=region_failures)
    written = unchanged = embedded = missing = errors = 0
    hierarchy_map = None
    for index, row in enumerate(rows):
        if index % 500 == 0:
            try:
                hierarchy_map = load_hierarchy_map(conn, [item['path'] for item in rows[index:index + 500]], max_bytes=None)
            except HierarchyError:
                # Isolate damaged metadata to its photo, preserving the CLI's
                # existing per-file error boundary instead of exporting less.
                hierarchy_map = None
        path = row["path"]
        if not os.path.exists(path):
            missing += 1
            continue
        try:
            if path in region_failures:
                raise RuntimeError('Invalid face metadata; export refused') from region_failures[path]
            assigned = hierarchy_map if hierarchy_map is not None else load_hierarchy_map(conn, [path])
            data = dict(row)
            data['hierarchy_paths'] = [item['exported_path'] for item in assigned.get(path, [])]
            data['reviewed_fields'] = reviewed[path]
            rating = XmpRating.from_row(enrich_effective_tags(data, manual_map))
            rating.apply_score_mapping(cfg)
            rating.regions = regions_by_path.get(path, [])
            rating.person_names = person_names_from_regions(rating.regions)
            result = write_metadata(path, rating, embed_original=embed_original, timeout=timeout,
                                    reconcile_keywords=reconcile_keywords)
            if result.get("unchanged"):
                unchanged += 1
            else:
                written += 1
            if result.get("embedded"):
                embedded += 1
        except (OSError, RuntimeError, HierarchyError) as ex:
            errors += 1
            # A lone temporary file is named every time: only a person can rename it.
            if errors == 1 or isinstance(ex, OnlyCopyLeftError):
                logger.warning("sidecar export failed for %s: %s", path, ex)
            else:
                logger.debug("sidecar export failed for %s: %s", path, ex)
    return {"written": written, "unchanged": unchanged, "embedded": embedded, "missing": missing, "errors": errors}


# SQLite variable-limit chunk size passed to select_in_chunks for the
# ``paths`` IN-query below, matching the caller's own chunking
# (api.routers.lightroom._SQLITE_VAR_LIMIT). Kept as its own module constant
# (rather than relying on select_in_chunks's default) so a test can shrink it
# to force the chunk loop below the SQLite variable limit.
_MANIFEST_PATH_CHUNK = 900
_MANIFEST_EXTENDED_QUALITY = ('qrealign_score', 'aesthetic_v25', 'deqa_score')


def build_manifest(db_path, root=None, paths=None, score_to_rating=None, user=None) -> dict:
    """Build the compact JSON manifest fed to an external tool (Lightroom plug-in).

    Used identically by ``facet.py --export-manifest`` and the viewer's
    ``POST /api/lightroom/manifest`` route, so the two callers cannot drift
    apart (CLAUDE.md: one writer, one source of truth).

    Scope is either ``root`` (a path-subtree prefix, the CLI's own idiom, via
    :func:`build_root_filter`) or an already-resolved ``paths`` list (the
    viewer resolves its own scope -- explicit paths, a filter, an album --
    server-side and hands this function the final list). Passing both is not
    supported; ``paths`` takes precedence when both are given by mistake, but
    callers should only ever pass one.

    ``score_to_rating`` is the ``xmp_export.score_to_rating`` config block
    (already resolved by the caller -- this function never constructs a
    ``ScoringConfig`` and never touches ``api.config``, so it cannot become a
    bare-``ScoringConfig``-inside-``api/`` violation regardless of caller).
    ``score_stars`` is always computed with ``enabled`` forced True on a COPY
    of that block (mirrors ``export_sidecars``'s ``derive_stars`` idiom), so
    the CLI and the viewer route (which never set that flag themselves) agree
    on a default install rather than the viewer always reporting 0 (I1).
    ``user`` reaches :func:`rating_columns` exactly like ``--user`` reaches
    ``--export-sidecars``.

    Returns the same dict shape the CLI has always written (``version``,
    ``generated_at``, ``photos[...]``) plus ``pending_corrections`` (an int,
    counting *groups* -- see ``db.sequence_overrides.count_pending_groups``).
    Extended quality columns present in the database are included in ``scores``
    verbatim: NULL means uncomputed, while zero is a measured score. Columns
    absent from older schemas are omitted, not fabricated as NULL or zero.
    """
    from db.connection import get_connection
    from db.sequence_overrides import count_pending_groups

    ratings = rating_columns(user)

    params: list
    if paths is not None:
        # Only read for an empty list: a non-empty one takes the chunked
        # IN-query below instead.
        where, params = "WHERE 0", []
    elif root:
        where, params = build_root_filter(root)
    else:
        where, params = "", []

    sr_cfg = dict(score_to_rating or {})
    sr_cfg['enabled'] = True

    select = f"""
        SELECT photos.path AS path, filename, date_taken, category,
               aggregate, aesthetic, comp_score, face_quality,
               tech_sharpness, exposure_score, color_score, tags,
               camera_model, lens_model, {ratings.columns}, is_burst_lead,
               burst_group_id, sequence_kind, sequence_group_id
    """

    def row_to_photo(row):
        return {
            'path': row['path'],
            'filename': row['filename'],
            'date_taken': row['date_taken'],
            'category': row['category'],
            'scores': {
                'aggregate': row['aggregate'],
                'aesthetic': row['aesthetic'],
                'comp_score': row['comp_score'],
                'face_quality': row['face_quality'],
                'tech_sharpness': row['tech_sharpness'],
                'exposure_score': row['exposure_score'],
                'color_score': row['color_score'],
                **{column: row[column] for column in extended_quality},
            },
            'tags': row['tags'],
            'camera_model': row['camera_model'],
            'lens_model': row['lens_model'],
            'star_rating': int(row['star_rating'] or 0),
            'is_favorite': bool(row['is_favorite']),
            'is_rejected': bool(row['is_rejected']),
            'is_burst_lead': bool(row['is_burst_lead']),
            # burst_group_id may legitimately be 0 (a row id / group
            # counter, not a boolean) - keep it as-is, never coerce
            # through bool()/truthiness.
            'burst_group_id': row['burst_group_id'],
            'sequence_kind': row['sequence_kind'],
            'sequence_group_id': row['sequence_group_id'],
            'score_stars': score_to_stars(row['aggregate'], sr_cfg)[0],
        }

    with get_connection(db_path) as conn:
        existing = {row[1] for row in conn.execute('PRAGMA table_info(photos)')}
        extended_quality = [column for column in _MANIFEST_EXTENDED_QUALITY if column in existing]
        if extended_quality:
            select += ', ' + ', '.join(extended_quality)
        select += f' FROM photos {ratings.join}'
        photos: list[dict] = []
        if paths:
            # Chunked at the same _SQLITE_VAR_LIMIT the caller uses to expand
            # sets (api.routers.lightroom._expand_to_full_sets) -- an
            # unchunked IN list here fails with "too many SQL variables" on
            # any SQLite build with the default variable limit once a
            # whole-view manifest expands past it. No ORDER BY per chunk;
            # sorted once in Python below to match the single-query
            # ORDER BY aggregate DESC (SQLite sorts NULLs last on DESC).
            query = f"{select} WHERE photos.path IN ({{placeholders}})"
            photos = [
                row_to_photo(row)
                for row in select_in_chunks(
                    conn, query, paths, before=ratings.params, chunk=_MANIFEST_PATH_CHUNK,
                )
            ]
            photos.sort(key=lambda p: (
                p['scores']['aggregate'] is None,
                -(p['scores']['aggregate'] or 0),
            ))
        else:
            cursor = conn.execute(
                f"{select} {where} ORDER BY aggregate DESC", ratings.params + params,
            )
            photos = [row_to_photo(row) for row in cursor]

        manual_map = load_manual_tags_map(conn, [p['path'] for p in photos])
        for photo in photos:
            photo['tags'] = merge_effective_tags(photo['tags'], manual_map.get(photo['path'], ()))

        if paths is not None:
            pending_corrections = count_pending_groups(paths=paths, conn=conn)
        else:
            pending_corrections = count_pending_groups(root=root, conn=conn)

    return {
        'version': 2,
        'generated_at': _utc_now(),
        'photos': photos,
        'pending_corrections': pending_corrections,
    }
