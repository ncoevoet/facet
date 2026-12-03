"""Export router — write Facet ratings/picks out to editors and export selects.

Edition-gated export endpoints:

* ``POST /api/photo/export_xmp``      — write one XMP sidecar.
* ``POST /api/export/sidecars``       — write sidecars for many photos
                                        (explicit ``paths`` or a gallery filter set).
* ``POST /api/albums/{id}/export``    — "basket" export: an album's photos either
                                        as in-place sidecars, or copied / symlinked
                                        into a target folder.

Effective (per-user-resolved) ratings are read via ``build_photo_select_columns``
+ ``get_photos_from_clause`` so multi-user star/favorite/reject overrides are
honored. Background sidecar jobs add bounded progress, cancellation and recovery.
Disk paths are resolved through ``resolve_photo_disk_path`` (scan-dir
allowlist) before any file is written. The original image files are never
modified — only ``.xmp`` sidecars are written, or copies/symlinks created.
"""

from contextlib import contextmanager
import functools
import hashlib
import json
import logging
import os
import shutil
import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, ValidationError, model_validator

from api import sidecar_jobs
from api.auth import CurrentUser, require_edition
from api.config import VIEWER_CONFIG, cull_allow_trash, get_all_scan_directories, invalidate_stats_cache
from api.database import get_db
from api.db_helpers import (
    LIBRARY_BUSY_DETAIL,
    LIBRARY_BUSY_RETRY_AFTER_SECONDS,
    PANORAMA_KINDS_SQL,
    get_photos_from_clause,
    get_preference_columns,
    get_visibility_clause,
)
from api.models.scan import CullApplyResponse, MarkMissingResponse, PhotoDeleteResponse
from api.models.sidecar_jobs import SidecarJobStatus
from api.models.export_preview import ExportApplyRequest, ExportPreviewRequest, ExportPreviewResponse
from api.path_validation import PhotoFileMissing, resolve_photo_disk_path
from api.raw_processing import find_companion_raw, windows_entry_path
from comparison.training_scope import read_snapshot
from db.file_state import FileState, on_disk_sql, record as record_file_state
from db.maintenance import delete_photo_rows
from processing.xmp_export import (
    FaceRegion,
    XmpRating,
    person_names_from_regions,
    write_metadata,
    DefectiveExifToolError,
    MetadataPreconditionError,
)
from utils.sequence import BRACKET as BRACKET_KIND

logger = logging.getLogger(__name__)

router = APIRouter(tags=["export"])


@router.post('/api/export/preview', response_model=ExportPreviewResponse)
def api_export_preview(body: ExportPreviewRequest, response: Response, user: CurrentUser = Depends(require_edition)):
    """Inspect exact export membership, filenames and effective metadata without target writes."""
    return _export_preview_response(body, response, user.user_id)


def _export_preview_response(body, response, user_id):
    from api.export_preview import export_preview
    response.headers['Cache-Control'] = 'no-store'
    try:
        with get_db() as conn:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            return export_preview(conn, body, user_id)
    except (MetadataPreconditionError, DefectiveExifToolError):
        raise HTTPException(409, 'Metadata needs inspection or a supported ExifTool before export') from None
    except OSError:
        logger.exception('Export preview filesystem inspection failed')
        raise HTTPException(503, 'Export files could not be inspected; no export was started') from None
    except sqlite3.Error:
        logger.exception('Export preview database inspection failed')
        raise HTTPException(503, 'Export scope could not be read; no export was started') from None
    except (ValueError, RuntimeError):
        logger.exception('Export metadata preview failed')
        raise HTTPException(422, 'Export metadata could not be validated; no export was started') from None


@router.post('/api/export/apply', status_code=202, response_model=SidecarJobStatus)
def api_apply_export(body: ExportApplyRequest, response: Response, user: CurrentUser = Depends(require_edition)):
    """Admit the exact confirmation; read its receipt for validation/write results."""
    from api.export_execution import start_confirmed_export
    from facet import LibraryLockError, LibraryLockUnusableError
    with _sidecar_job_request(response) as db_path:
        try:
            return start_confirmed_export(db_path, body, user.user_id)
        except LibraryLockUnusableError:
            raise HTTPException(503, 'Library lock is unavailable') from None
        except LibraryLockError:
            raise HTTPException(503, LIBRARY_BUSY_DETAIL,
                                headers={'Retry-After': str(LIBRARY_BUSY_RETRY_AFTER_SECONDS)}) from None

# Cap the placeholders in a single IN (...) query so a large selection (paths is
# bounded at 10000) can never exceed legacy SQLite's SQLITE_MAX_VARIABLE_NUMBER
# (999). Matches the chunked-fetch size used in gallery.py.
_PATH_QUERY_CHUNK = 500

# Explicit lists and filter-resolved sidecar exports share a 10,000-photo cap.
# Filters are counted before materializing paths, and oversized scopes are
# refused rather than truncated. This also bounds background job plans and
# external metadata work (up to four ExifTool commands per photo, sent to one
# persistent process).
_SIDECAR_FILTER_MAX = 10000

# Same shape of problem, for POST /api/cull/apply's filter branch: `_selected_paths`
# was called with no cap there at all, so a whole-library filter set resolved to
# every path the library holds. Kept as its OWN constant rather than reusing
# _SIDECAR_FILTER_MAX, even though both are 10000 today: that value is shared
# only because both this field and ExportSidecarsRequest.paths cap their
# explicit-list branch at max_length=10000 via the common _PathsOrFiltersRequest
# base, so all four ways of naming a set on either endpoint end up bounded
# identically. The per-photo COST that motivates a cap is not the same one --
# sidecar export sends up to four ExifTool commands per photo to a persistent
# process (a few ms each since #478; the cap predates that and was sized when
# every command spawned a process); cull does a single shutil.move/copy2 or
# send2trash call per photo -- so a future retune of either ceiling should not have to
# touch the other. Refused (412) rather than truncated, exactly like the sidecar
# cap, and applies to a dry run too: a preview must not be usable to do the
# unbounded work the real run would be refused for.
_CULL_FILTER_MAX = 10000


# --- Request models ---

class ExportXmpRequest(BaseModel):
    path: str
    overwrite: bool = False


class EmbedMetadataRequest(BaseModel):
    path: str


# The set a filter-scoped destructive request acts on: named paths, or the
# gallery view itself. Shared by sidecar export and cull so the two cannot
# disagree about how a selection is named -- and so the both-are-set rejection
# below is written once rather than per endpoint. No docstring: these fields
# are inlined into each endpoint's generated OpenAPI model, which carried no
# description before this base existed.
class _PathsOrFiltersRequest(BaseModel):
    paths: Optional[list[str]] = Field(default=None, max_length=10000)
    filters: Optional[dict] = None
    # Paths to drop from whichever target is sent. The client's "whole view
    # selected, minus these few" state, sent as the exceptions rather than as
    # the whole selection. Capped well below SQLITE_MAX_VARIABLE_NUMBER because
    # on the filter branch it binds one placeholder each into a single
    # NOT IN (...). Only ever narrows, so it can never widen a destructive
    # action.
    exclude: Optional[list[str]] = Field(
        default=None, max_length=1000,
        description="Paths to drop from whichever target is sent: subtracted from "
                    "`paths`, or bound out of the `filters` scope. Only ever narrows.",
    )

    @model_validator(mode='after')
    def _reject_both_targets(self):
        """``paths`` and ``filters`` name the same set two ways; never both.

        Sending both was silently resolved in ``paths``' favour:
        :func:`_selected_paths` returns the path list before ``filters`` is
        ever read, so a client that sent a whole-view filter set alongside a
        stale path list had its scope dropped without a word -- on endpoints
        that move and trash files. 422 like
        ``BatchPhotoRequest._exactly_one_target``, its twin in
        ``api/routers/faces.py``. (``exclude`` is no longer part of that
        failure: it narrows whichever target is sent, so it survives either
        branch.)

        The "neither" case stays a 400 in the handlers rather than joining this
        validator: that is the status this pair of endpoints has always
        returned for a request with no target at all.
        """
        if self.paths is not None and self.filters is not None:
            raise ValueError("paths and filters are mutually exclusive — send one, not both")
        return self


class ExportSidecarsRequest(_PathsOrFiltersRequest):
    overwrite: bool = False


class AlbumExportRequest(BaseModel):
    mode: Literal["sidecars", "copy", "symlink"] = "sidecars"
    target_dir: Optional[str] = None
    overwrite: bool = False


class CullApplyRequest(_PathsOrFiltersRequest):
    action: Literal["copy_keeps", "trash_rejects", "move_rejects"]
    target_dir: Optional[str] = None
    # Off by default: rejecting a derived JPEG must not silently trash/move its
    # untouched companion RAW or darktable .xmp. Opt in to keep a shot whole.
    include_companions: bool = False
    # Off by default too, for the same reason: a bracket/panorama sibling is a
    # separate photo row that the gallery hides by default, so silently
    # widening a destructive move/trash to cover it needs explicit consent.
    # Unlike include_companions this is DB-derived (sequence_kind +
    # sequence_group_id), not a same-stem disk lookup.
    include_sequence_siblings: bool = False
    dry_run: bool = True
    # Optional optimistic precondition: clients can bind Apply to a dry-run's
    # resolved files/options. This is not a filesystem identity or lock token.
    preview_digest: Optional[str] = Field(default=None, min_length=64, max_length=64,
                                          pattern=r'^[a-f0-9]{64}$')


# POST /api/photo/delete's request. Deliberately does NOT subclass
# _PathsOrFiltersRequest: unlike cull, delete removes the DB row immediately,
# so a filter-driven request is the one shape that could trash an unbounded
# set with no server-side cap on the resolved target (decision 8). Explicit
# paths only, capped like every other paths-bearing request in this module.
class PhotoDeleteRequest(BaseModel):
    paths: list[str] = Field(max_length=10000)
    # Explicit catalog erasure, independent of file availability or OS trash.
    # Never widens membership or touches originals/companions on disk.
    catalog_only: bool = False
    # Off by default: deleting a derived JPEG must not silently trash its
    # untouched companion RAW or darktable .xmp. Opt in to remove a shot whole.
    include_companions: bool = False
    # Off by default too, for the same reason: a bracket/panorama sibling is a
    # separate photo row that the gallery hides by default, so silently
    # widening a destructive delete to cover it needs explicit consent.
    # Matches CullApplyRequest's field of the same name: EVERY visible
    # requested path widens to every frame sharing its (sequence_kind,
    # sequence_group_id) -- panoramas, brackets, and any other kind alike.
    # It is also what unblocks a refused bracket-lead delete (decision 7),
    # since that refusal now simply falls out of the general widening.
    include_sequence_siblings: bool = False
    # Off by default: a file that no longer resolves on disk keeps its row,
    # because "every file missing" is exactly what a disconnected library
    # volume looks like and sweeping those rows away would delete the whole
    # library's index over a dropped mount. Opt in to reconcile such rows
    # in the same call -- reported in the response's `removed_missing`,
    # never folded into `deleted` (no file was trashed).
    remove_missing: bool = False
    dry_run: bool = True


# --- Helpers ---

def _fetch_rating_rows(conn, paths, user_id, *, include_metadata=True):
    # Full-group authorization and inherited review inputs share one read snapshot,
    # including legacy direct export callers that did not open a transaction.
    with read_snapshot(conn):
        rows = _fetch_file_rating_rows(conn, paths, user_id, include_metadata=include_metadata)
        if include_metadata:
            from api.logical_export import attach
            attach(conn, rows, user_id)
        return rows


def _fetch_file_rating_rows(conn, paths, user_id, *, include_metadata=True):
    """Fetch effective-rating rows (per-user resolved) for ``paths``.

    Returns a dict keyed by db photo path. Only paths visible to the user and
    present in the DB are returned. ``get_preference_columns`` resolves
    star_rating/is_favorite/is_rejected to the user_preferences COALESCE
    expressions in multi-user mode, so per-user overrides are honored. Byte-copy
    delivery needs only the authorized path projection, not metadata to rewrite.
    """
    if not paths:
        return {}
    pref_cols = get_preference_columns(user_id)
    from_clause, from_params = get_photos_from_clause(user_id)
    vis_sql, vis_params = get_visibility_clause(user_id)
    select = (
        "photos.path as path, photos.tags as tags, "
        "photos.caption as caption, photos.category as category, "
        "photos.aggregate as aggregate, photos.gps_latitude, photos.gps_longitude, photos.gps_manually_set, photos.date_taken, photos.date_manually_set, "
        f"{pref_cols['star_rating']} as star_rating, "
        f"{pref_cols['is_favorite']} as is_favorite, "
        f"{pref_cols['is_rejected']} as is_rejected, {pref_cols['is_kept']} as is_kept"
    )
    if not include_metadata:
        select = 'photos.path as path'
    placeholders = ",".join("?" * len(paths))
    query = (
        f"SELECT {select} FROM {from_clause} "
        f"WHERE photos.path IN ({placeholders}) AND {vis_sql}"
    )
    rows = conn.execute(query, from_params + list(paths) + vis_params).fetchall()
    result = {row["path"]: dict(row) for row in rows}
    if not include_metadata:
        return result
    from db.manual_tags import enrich_effective_tags, load_manual_tags_map
    from db.keyword_hierarchy import HierarchyError, load_hierarchy_map
    manual = load_manual_tags_map(conn, list(result))
    try:
        hierarchy = load_hierarchy_map(conn, list(result))
    except HierarchyError as exc:
        raise HTTPException(409, 'Keyword hierarchy metadata cannot be exported safely') from exc
    for data in result.values():
        enrich_effective_tags(data, manual)
        data['hierarchy_paths'] = [item['exported_path'] for item in hierarchy.get(data['path'], [])]
    return result


def _resolve_filter_paths(conn, filters, user_id, exclude=None, max_paths=None,
                          filter_label="this action", *, logical=False):
    """Resolve a gallery filter set to a list of photo paths.

    ``gallery_scope_sql`` is the gallery's own definition of "the current
    view", normalization included, so a filter set that renders one grid
    resolves here to exactly the rows that grid shows — ``exclude`` aside. It
    also applies the album access check, so a filter set naming an album this
    caller cannot open raises 403/404 here exactly as the gallery GET does.
    Parameterized: only the fixed from-clause and the generated placeholder run
    are interpolated, every user value stays a ``?`` bind.

    ``max_paths`` bounds the resolved set. The count is a ``COUNT(*)`` over the
    same scope, taken BEFORE the path list is materialised, so an oversized
    view is refused without ever building the list it would have exported.
    ``filter_label`` names the caller in the 412 (e.g. "sidecar export", "cull")
    since this resolver is shared by more than one capped endpoint.
    """
    from api.routers.gallery import gallery_scope_sql

    from_clause, where_str, params = gallery_scope_sql(conn, filters, user_id, exclude, logical=logical)
    if max_paths is not None:
        total = conn.execute(
            f"SELECT COUNT(*) FROM {from_clause}{where_str}", params
        ).fetchone()[0]
        if total > max_paths:
            raise HTTPException(
                status_code=412,
                detail=(
                    f"This view holds {total} photos and {filter_label} is capped at "
                    f"{max_paths}. Narrow the filters and try again."
                ),
            )
    columns = 'photos.path,photos._logical_asset_id,photos._logical_primary_path' if logical else 'photos.path'
    rows = conn.execute(f"SELECT {columns} FROM {from_clause}{where_str}", params).fetchall()
    if logical:
        if any(row['_logical_asset_id'] is not None and row['_logical_primary_path'] is None for row in rows):
            raise HTTPException(409, 'Choose a primary representation before using this collection')
    return [row["path"] for row in rows]


def _selected_paths(conn, body, user_id, max_filter_paths=None, filter_label="this action", *, logical=False):
    """The paths a ``paths``-or-``filters`` request acts on.

    Explicit paths win; otherwise the filter set is resolved through the
    gallery's own scope builder, which rejects a malformed filter set by
    raising — a 422 here, rather than the 500 an escaping ``ValidationError``
    would turn into. The two are mutually exclusive at validation
    (``_PathsOrFiltersRequest``), so "paths win" is now only the empty-list
    case rather than a silent preference.

    ``max_filter_paths`` bounds the FILTER branch only; the ``paths`` branch is
    already bounded by the field's own ``max_length``. ``filter_label`` is
    forwarded to :func:`_resolve_filter_paths` for its 412 message.

    ``exclude`` narrows WHICHEVER target is sent. On the filter branch the
    scope builder binds it into the query; on the paths branch it is subtracted
    here. It used to be read only on the filter branch, so a request naming
    ``paths`` alongside ``exclude`` moved or OS-trashed the very files it had
    listed as exceptions, without a word -- the same silent-drop failure
    ``_PathsOrFiltersRequest._reject_both_targets`` was written to close for the
    sibling pair. Subtraction preserves the caller's order and leaves an empty
    ``exclude`` a no-op; excluding every named path resolves to an empty set,
    which the handlers already treat as "nothing qualified" rather than as a
    missing target (the no-target 400 is decided on ``body.paths`` before this
    runs).
    """
    if body.paths:
        excluded = set(body.exclude or ())
        return [p for p in body.paths if p not in excluded]
    try:
        return _resolve_filter_paths(conn, body.filters, user_id, body.exclude,
                                     max_paths=max_filter_paths, filter_label=filter_label, logical=logical)
    except ValidationError as e:
        from api.routers.gallery import _raise_422_for_invalid_gallery_params
        _raise_422_for_invalid_gallery_params(e, logger, "Export filter validation failed: %s")


def _fetch_regions_map(conn, paths):
    """Map each path to its named-face regions (for MWG ``mwg-rs`` export).

    Only faces assigned to a named person with a valid bbox and known image
    dimensions are included. Returns ``{path: [FaceRegion, ...]}``.
    """
    if not paths:
        return {}
    placeholders = ",".join("?" * len(paths))
    rows = conn.execute(
        "SELECT f.photo_path AS path, pe.name AS name, "
        "f.bbox_x1, f.bbox_y1, f.bbox_x2, f.bbox_y2, "
        "f.photo_path,f.is_manual,f.manual_source,f.manual_width,f.manual_height, "
        "ph.image_width AS w, ph.image_height AS h "
        "FROM faces f "
        "JOIN persons pe ON f.person_id = pe.id "
        "JOIN photos ph ON ph.path = f.photo_path "
        f"WHERE f.photo_path IN ({placeholders}) AND pe.name IS NOT NULL "
        "AND f.bbox_x1 IS NOT NULL",
        list(paths),
    ).fetchall()
    regions: dict[str, list[FaceRegion]] = {}
    from db.manual_faces import export_dimensions
    for row in rows:
        disk_path = None
        if row['is_manual']:
            try:
                disk_path = resolve_photo_disk_path(row['photo_path'])
            except HTTPException:
                continue
        dimensions = export_dimensions(row, row['w'], row['h'], disk_path=disk_path)
        if dimensions is None:
            continue
        regions.setdefault(row["path"], []).append(
            FaceRegion.from_bbox(
                row["name"], row["bbox_x1"], row["bbox_y1"],
                row["bbox_x2"], row["bbox_y2"], *dimensions,
            )
        )
    return regions


def _rating_from(row, regions_map):
    """Build an ``XmpRating`` for a fetched row with its face regions attached.

    Person names are derived from the regions (deduped, order-preserving) rather
    than a comma-joined SQL aggregate, so names containing commas round-trip.
    """
    from api.config import get_xmp_export_config
    rating = XmpRating.from_row(row)
    rating.apply_score_mapping(get_xmp_export_config())
    rating.regions = regions_map.get(row["path"], [])
    rating.person_names = person_names_from_regions(rating.regions)
    return rating


def _write_sidecars_for_paths(conn, paths, user_id, overwrite):
    """Write metadata (embed + sidecar) for every visible path; return counts."""
    rating_rows = _fetch_rating_rows(conn, paths, user_id)
    regions_map = _fetch_regions_map(conn, list(rating_rows.keys()))
    written = 0
    skipped = 0
    errors = 0
    first_error = None
    sidecars: list[str] = []
    for path in paths:
        row = rating_rows.get(path)
        if row is None:
            skipped += 1
            continue
        try:
            real_disk = resolve_photo_disk_path(path)
        except HTTPException:
            # Path escaped the allowlist or is missing on disk — skip it.
            skipped += 1
            continue
        try:
            result = write_metadata(real_disk, _rating_from(row, regions_map),
                                    overwrite=overwrite, embed_original=False)
            written += 1
            sidecars.append(result["sidecar"])
        except (OSError, RuntimeError) as ex:
            logger.exception("Failed to write metadata for %s", path)
            errors += 1
            if first_error is None:
                if isinstance(ex, MetadataPreconditionError):
                    first_error = sidecar_jobs.METADATA_REPAIR_MESSAGE
                elif isinstance(ex, DefectiveExifToolError):
                    first_error = sidecar_jobs.EXIFTOOL_UPGRADE_MESSAGE
                else:
                    first_error = sidecar_jobs.WRITE_FAILURE_MESSAGE
    return {
        "ok": True,
        "written": written,
        "skipped": skipped,
        "errors": errors,
        "sidecars": sidecars,
        **({"first_error": first_error} if first_error else {}),
    }


def _album_photo_paths(conn, album_id, user_id):
    """Fetch an album's photo paths (reusing the album_photos membership)."""
    album = conn.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
    if not album:
        raise HTTPException(status_code=404, detail="Album not found")
    if album["user_id"] and album["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="Access denied")

    vis_sql, vis_params = get_visibility_clause(user_id)
    rows = conn.execute(
        "SELECT ap.photo_path FROM album_photos ap "
        f"JOIN photos ON photos.path = ap.photo_path "
        f"WHERE ap.album_id = ? AND {vis_sql} "
        "ORDER BY ap.position ASC",
        [album_id] + vis_params,
    ).fetchall()
    return [row["photo_path"] for row in rows]


def _allowed_export_roots():
    """Real-path roots a copy/symlink export may write into.

    Configured ``viewer.export.allowed_target_dirs`` first, then the scan
    directories (so exporting within the photo tree works out of the box).
    """
    roots = []
    export_cfg = VIEWER_CONFIG.get("export", {}) or {}
    for d in (export_cfg.get("allowed_target_dirs") or []):
        if d:
            roots.append(os.path.realpath(d))
    for d in get_all_scan_directories():
        if d:
            roots.append(os.path.realpath(d))
    return roots


def _validate_target_dir(target_dir):
    """Canonicalize ``target_dir`` and require it under an allowed export root.

    Without this an edition user could copy/symlink album photos to an arbitrary
    host location (path traversal / symlink planting). Fail-closed: a target
    outside every configured root (including the case where none are
    configured at all) is refused rather than writing anywhere. The caller is
    already edition-authenticated, so the 403 names the config key and the
    resolved roots — a misconfiguration is otherwise unfixable from the UI.
    """
    real = os.path.realpath(target_dir)
    roots = _allowed_export_roots()
    # Two separate guards rather than any(...) or an or-condition: the direct
    # startswith true-branch is the containment shape static analysis credits
    # as a sanitizer, and the equality case returns the config-derived root
    # itself, so neither return path carries the request-provided string.
    for root in roots:
        if real == root:
            return root
        if real.startswith(root + os.sep):
            return real
    allowed = ", ".join(roots) if roots else "none configured"
    raise HTTPException(
        status_code=403,
        detail=(
            "target_dir is not an allowed export location. Configure "
            f"viewer.export.allowed_target_dirs to add one — allowed roots: {allowed}"
        ),
    )


def _contained_dest(target_dir, filename):
    """Join ``filename`` into ``target_dir`` and confirm it stays inside.

    ``filename`` is always a bare ``os.path.basename`` so it cannot contain a
    separator, but resolving with ``realpath`` and re-asserting containment
    against the (already validated) ``target_dir`` root makes the boundary
    explicit and rejects any residual escape (e.g. a symlinked target).
    """
    real_root = os.path.realpath(target_dir)
    dest = os.path.realpath(os.path.join(real_root, filename))
    if dest != real_root and not dest.startswith(real_root + os.sep):
        raise HTTPException(status_code=400, detail="export destination escapes target_dir")
    return dest


def _copy_or_link_into(paths, target_dir, mode):
    """Copy or symlink each resolved photo into ``target_dir``.

    Filenames that collide get a numeric suffix so selects aren't overwritten.
    ``target_dir`` must already be validated by ``_validate_target_dir``.
    """
    os.makedirs(target_dir, exist_ok=True)
    copied = 0
    skipped = 0
    errors = 0
    for path in paths:
        try:
            real_disk = resolve_photo_disk_path(path)
        except HTTPException:
            skipped += 1
            continue
        dest = _unique_dest(target_dir, os.path.basename(real_disk))
        try:
            if mode == "symlink":
                os.symlink(real_disk, dest)
            else:
                shutil.copy2(real_disk, dest)
            copied += 1
        except OSError:
            logger.exception("Failed to %s %s into %s", mode, path, target_dir)
            errors += 1
    return copied, skipped, errors


def _candidate_dests(target_dir, filename):
    """Yield the destinations a copy of ``filename`` may take: ``name``, ``name_1``, ...

    Each is confined to ``target_dir``; the sequence never ends, so a caller stops
    at the first one that suits it.
    """
    stem, ext = os.path.splitext(filename)
    yield _contained_dest(target_dir, filename)
    i = 1
    while True:
        yield _contained_dest(target_dir, f"{stem}_{i}{ext}")
        i += 1


def _already_copied(target_dir, filename, src):
    """True when ``target_dir`` already holds a copy of ``src`` under ``filename``.

    Walks the same names ``_unique_dest`` would try (``name``, ``name_1``, ...)
    while they exist. ``shutil.copy2`` preserves mtime, so an equal size and
    whole-second mtime identifies the file a previous run put there.
    """
    src_stat = os.stat(src)
    for candidate in _candidate_dests(target_dir, filename):
        if not os.path.exists(candidate):
            return False
        cand_stat = os.stat(candidate)
        if (cand_stat.st_size == src_stat.st_size
                and int(cand_stat.st_mtime) == int(src_stat.st_mtime)):
            return True


def _copy_files_into(files, target_dir, *, skip_identical=False):
    """Copy each file into the (already validated) ``target_dir``.

    Colliding names get a numeric suffix. Returns ``(copied, errors,
    already_present)``. ``skip_identical`` leaves a file alone when a previous
    copy of it is already there, so re-running a copy into the same folder adds
    nothing; it is off by default, which keeps the API's behaviour unchanged.
    """
    os.makedirs(target_dir, exist_ok=True)
    copied = errors = already_present = 0
    for src in files:
        try:
            name = os.path.basename(src)
            if skip_identical and _already_copied(target_dir, name, src):
                already_present += 1
                continue
            shutil.copy2(src, _unique_dest(target_dir, name))
            copied += 1
        except OSError:
            logger.exception("Failed to copy %s into %s", src, target_dir)
            errors += 1
    return copied, errors, already_present


def _companion_files(disk_path):
    """Sibling files that belong with a shot: its companion RAW and .xmp sidecar.

    Keeps a "moved" shot whole rather than orphaning its RAW/metadata. Returns an
    ordered, de-duplicated list of existing paths (never the primary itself).
    """
    out = []
    raw = find_companion_raw(disk_path)
    if raw and raw != disk_path:
        out.append(raw)
    for sidecar in (disk_path + ".xmp", os.path.splitext(disk_path)[0] + ".xmp"):
        if os.path.exists(sidecar):
            try:
                sidecar = windows_entry_path(sidecar)
            except FileNotFoundError:
                continue
            if sidecar not in out:
                out.append(sidecar)
    return out


def _resolve_cull_files(paths, include_companions):
    """Resolve each db path to its on-disk files (+ companions), tracking skips.

    Returns ``(items, skipped)`` where items is a list of ``(db_path, [files])``
    and skipped is the db paths that did not resolve to a disk file.
    """
    items = []
    skipped = []
    for path in paths:
        try:
            real = resolve_photo_disk_path(path)
        except HTTPException:
            skipped.append(path)
            continue
        files = [real]
        if include_companions:
            files.extend(_companion_files(real))
        items.append((path, files))
    return items, skipped


def _cull_item_details(conn, items):
    """One entry per photo in a cull preview: its files, their size, and what the
    user needs to recognise the photo (capture date, score, category), newest
    capture first so a photo is found where the user expects it."""
    rows = {r['path']: r for r in _chunked_path_rows(
        conn, [db_path for db_path, _ in items],
        sql_fn=lambda ph: f"SELECT path, date_taken, aggregate, category FROM photos WHERE path IN ({ph})",
        params_fn=lambda chunk: chunk,
    )}
    details = []
    for db_path, files in items:
        size = 0
        for f in files:
            try:
                size += os.path.getsize(f)
            except OSError:
                pass
        row = rows.get(db_path)
        details.append({
            'path': db_path, 'files': files, 'size_bytes': size,
            'date_taken': row['date_taken'] if row else None,
            'aggregate': row['aggregate'] if row else None,
            'category': row['category'] if row else None,
        })
    # EXIF 'YYYY:MM:DD HH:MM:SS' sorts as text; an undated photo goes last.
    details.sort(key=lambda d: d['date_taken'] or '', reverse=True)
    return details


def _authorize_cull_companions(conn, items, user_id):
    """Validate every bundle before exposing a preview or performing any write.

    CLI copy-keepers retains its operator-owned file scope. HTTP callers must
    authorize companion expansion against the same indexed visibility policy
    as RAW downloads, including aliases introduced by path mappings.

    The visibility check runs as one chunked ``IN`` read over the whole set:
    a whole-view cull apply walks up to 10k paths, and one ``SELECT`` per
    path here is pure round trips (the companion inventory below stays
    per path -- its checks are inherently per file).
    """
    from api.related_files import related_files

    visible = _visible_photo_paths(conn, [path for path, _ in items], user_id)
    for path, files in items:
        if path not in visible:
            raise HTTPException(404, 'Photo not available')
        inventory = related_files(conn, path, user_id)
        if (inventory['inventory_state'] != 'checked' or inventory['multiple_raw_candidates']
                or any(entry['state'] != 'available' for entry in inventory['files'])):
            raise HTTPException(409, 'Companion files could not be verified; inspect the source files')
        permitted = {entry['name'] for entry in inventory['files']}
        if any(os.path.basename(candidate) not in permitted for candidate in files[1:]):
            raise HTTPException(403, 'A companion file is not available to this account')


def _has_entries(directory):
    try:
        with os.scandir(directory) as entries:
            return any(entries)
    except OSError:
        return False


def _missing_files(paths):
    """``(path, real_path)`` for each of ``paths`` whose file is absent from disk.

    Only paths that passed the scan-directory containment check count: a
    containment refusal is the same 404 to every other caller but its file may
    well be on disk.
    """
    for path in paths:
        try:
            resolve_photo_disk_path(path)
        except PhotoFileMissing as ex:
            yield path, ex.real_path
        except HTTPException:
            continue


def _reconcilable_missing(paths):
    """The ``paths`` whose file is genuinely gone, safe for ``remove_missing``.

    The folder that held the file must still be there with something in it.
    An unmounted library volume reads as every file missing; its folders are
    gone or its mount point is empty, so its rows stay ``skipped`` rather than
    lose their ratings, faces and album membership to one delete click.
    """
    return [path for path, real in _missing_files(paths) if _has_entries(os.path.dirname(real))]


def _confirmed_gone(paths):
    """The ``paths`` whose file is gone while the library holding it is still there.

    Looser than ``_reconcilable_missing``, which guards a row delete: marking a
    photo gone keeps its row and the next scan that finds the file clears it,
    so a folder the user emptied or removed must not keep its photos
    unconfirmed forever. What it must not mark is a volume that is unplugged,
    so the scan directory the photo lives under has to exist with something in
    it; with no scan directory configured, the photo's own folder has to.
    """
    roots = [os.path.realpath(d) for d in get_all_scan_directories()]
    has_entries = functools.cache(_has_entries)  # most paths share one scan directory
    gone = []
    for path, real in _missing_files(paths):
        under = [r for r in roots if real.startswith(r + os.sep)]
        if has_entries(max(under, key=len) if under else os.path.dirname(real)):
            gone.append(path)
    return gone


def _chunked_path_rows(conn, paths, sql_fn, params_fn):
    """Run a ``path IN (...)`` query once per ``_PATH_QUERY_CHUNK``-sized chunk
    of ``paths`` and yield every row, so no caller has to re-derive its own
    chunk boundary or SQLite's placeholder limit.

    ``sql_fn(placeholders)`` builds the query text for a chunk's placeholder
    string; ``params_fn(chunk)`` builds that chunk's bound parameters (its own
    prefix/suffix params plus the chunk itself, in bind order).
    """
    paths = list(paths)
    for start in range(0, len(paths), _PATH_QUERY_CHUNK):
        chunk = paths[start:start + _PATH_QUERY_CHUNK]
        yield from conn.execute(sql_fn(",".join("?" * len(chunk))), params_fn(chunk)).fetchall()


def _sequence_group_keys(conn, paths, user_id):
    """Map each of ``paths`` with a sequence group to its ``(kind, group_id)``.

    Ungrouped photos (``sequence_kind IS NULL``) are simply absent from the
    map -- they have no siblings. Visibility-scoped like ``_reject_state_map``.
    """
    if not paths:
        return {}
    vis_sql, vis_params = get_visibility_clause(user_id)
    rows = _chunked_path_rows(
        conn, paths,
        sql_fn=lambda ph: (
            "SELECT path, sequence_kind, sequence_group_id FROM photos "
            f"WHERE path IN ({ph}) AND {vis_sql} "
            "AND sequence_kind IS NOT NULL AND sequence_group_id IS NOT NULL"
        ),
        params_fn=lambda chunk: chunk + vis_params,
    )
    return {r["path"]: (r["sequence_kind"], r["sequence_group_id"]) for r in rows}


def _sequence_siblings(conn, group_keys, exclude_paths, user_id, *, logical=False, require_primary=False,
                       on_disk=False):
    """Every visible sibling sharing a ``(sequence_kind, sequence_group_id)``
    found in ``group_keys``, excluding ``exclude_paths`` and de-duplicated
    across groups.

    ``exclude_paths`` is the already-matched set PLUS the request's own
    ``exclude``: this pass re-derives a group's frames from the database rather
    than from the caller's target set, so subtracting only the matched frames
    handed an excluded frame straight back as a sibling of one that did match
    -- and the caller moved or OS-trashed it. ``exclude`` "only ever narrows"
    has to hold here too, or it holds nowhere.

    A set's identity is the PAIR ``(sequence_kind, sequence_group_id)``: the
    bracket and panorama passes share ``sequence_group_id`` and each renumber
    their own groups from 1, so grouping by id alone would mix two unrelated
    sets that happen to share a number. Both columns are always bound
    together in the WHERE clause below so that can't happen.

    ``on_disk`` leaves out frames whose file is already gone, for a file action.
    """
    if not group_keys:
        return []
    vis_sql, vis_params = get_visibility_clause(user_id)
    exclude = set(exclude_paths)
    from_sql, source_params = 'photos', []
    exclude_sql, exclude_params = '', []
    columns = 'photos.path'
    if logical:
        from api.logical_collection import source, membership, REVIEW_FIELDS
        from api.config import is_multi_user_enabled
        multi_user = is_multi_user_enabled()
        collection = source(['path', *REVIEW_FIELDS, 'sequence_kind', 'sequence_group_id'],
                            owner=(user_id or '') if multi_user else '', multi_user=multi_user,
                            visibility_sql=vis_sql, visibility_params=vis_params)
        from_sql, source_params = collection.sql, collection.params
        excluded = membership('SELECT value AS photo_path FROM json_each(?)', [json.dumps(sorted(exclude))])
        exclude_sql, exclude_params = f' AND NOT ({excluded.sql})', excluded.params
        columns = 'photos.path,photos._logical_asset_id,photos._logical_primary_path'
    seen = set()
    siblings = []
    groups = json.dumps(list(set(group_keys.values())))
    rows = conn.execute(
        f"SELECT {columns} FROM json_each(?) AS requested CROSS JOIN {from_sql} "
        "WHERE sequence_kind = json_extract(requested.value, '$[0]') "
        "AND sequence_group_id = json_extract(requested.value, '$[1]') "
        f"AND {vis_sql}{exclude_sql}{f' AND {on_disk_sql()}' if on_disk else ''}",
        [groups] + source_params + vis_params + exclude_params,
    ).fetchall()
    for r in rows:
        if logical and require_primary and r['_logical_asset_id'] is not None and r['_logical_primary_path'] is None:
            raise HTTPException(409, 'Choose a primary representation before using this collection')
        p = r["path"]
        if p in exclude or p in seen:
            continue
        seen.add(p)
        siblings.append(p)
    return siblings


def _reassign_dead_leads(conn, removed_db_paths, user_id):
    """Re-pick a surviving frame as lead for any panorama-kind sequence group
    whose lead was just moved/trashed, and for any burst left without a lead
    (``_reassign_dead_burst_leads``).

    ``move_rejects``/``trash_rejects`` keep the photo row and only mark it
    gone in ``photo_file_state``, which hides it from the default gallery, so
    a removed panorama lead would leave every surviving frame with
    ``is_sequence_lead = 0`` and the whole set would disappear from it. Scoped by the ``(sequence_kind,
    sequence_group_id)`` pair per the same invariant as ``_sequence_siblings``,
    and confined to the ``is_sequence_lead`` column -- nothing else about the
    row is touched. The demotion is guarded by ``if survivors:`` exactly like
    the promotion, so a whole group removed together (no surviving frame to
    promote) is a true no-op: demoting the dead lead's flag with nothing to
    promote in its place would leave the set with no lead at all, which is
    worse than leaving a stale flag for the next ``--detect-sequences`` run
    to clean up.

    Restricted to ``PANORAMA_KINDS`` (``panorama``/``hdr_panorama``): a
    bracket's representative is its ``sequence_ev_offset = 0`` frame -- a
    physical fact of the exposures, not a mark that can be moved -- so moving
    or trashing a bracket's base exposure leaves the rest of that set hidden
    behind a base row now marked gone, and only re-running
    ``--detect-sequences`` restores it. This scoping also matters beyond
    panoramas: ``is_sequence_lead = 1`` is the one flag ``hide_bursts_sql``
    exempts from its own hide clause (``api/db_helpers.py``), so setting it on
    a bracket frame would grant that frame an unintended hide_bursts exemption.

    Fetches each dead lead's group members by the ``(sequence_kind,
    sequence_group_id)`` key and filters ``removed_db_paths`` out in Python,
    rather than binding the whole removed-path list into a ``NOT IN`` per dead
    lead -- O(D) group queries instead of O(D x R) binds, so the write
    transaction holding the DB lock stays short even when R (every path
    touched by this request) is large. Both queries are visibility-scoped
    like every sibling helper in this file, and the dead-lead lookup is
    chunked at ``_PATH_QUERY_CHUNK`` since ``removed_db_paths`` is unbounded.

    Never commits: each caller commits the re-pick together with its own
    write on the SAME connection -- ``delete_photo_rows`` for
    ``POST /api/photo/delete``, the ``photo_file_state`` record for
    ``api_cull_apply`` -- so a crash between them cannot strand a re-picked
    lead beside a photo whose removal was never recorded.
    """
    if not removed_db_paths:
        return
    removed = set(removed_db_paths)
    vis_sql, vis_params = get_visibility_clause(user_id)
    dead_leads = list(_chunked_path_rows(
        conn, list(removed),
        sql_fn=lambda ph: (
            "SELECT path, sequence_kind, sequence_group_id FROM photos "
            f"WHERE path IN ({ph}) AND is_sequence_lead = 1 "
            f"AND sequence_kind IN {PANORAMA_KINDS_SQL} AND {vis_sql}"
        ),
        params_fn=lambda chunk: chunk + vis_params,
    ))
    for lead in dead_leads:
        members = conn.execute(
            "SELECT path FROM photos WHERE sequence_kind = ? AND sequence_group_id = ? "
            f"AND {vis_sql} AND {on_disk_sql()} ORDER BY date_taken, path",
            [lead["sequence_kind"], lead["sequence_group_id"]] + vis_params,
        ).fetchall()
        survivors = [m for m in members if m["path"] not in removed]
        if survivors:
            conn.execute("UPDATE photos SET is_sequence_lead = 0 WHERE path = ?", (lead["path"],))
            # The MIDDLE surviving frame in capture order, matching how the
            # detector chose in the first place (``utils/panorama.py``): a sweep
            # has no best frame, and the middle one is likeliest to hold the
            # subject. Promoting an edge frame would leave the set represented
            # in the gallery by its least representative tile.
            conn.execute(
                "UPDATE photos SET is_sequence_lead = 1 WHERE path = ?",
                (survivors[len(survivors) // 2]["path"],),
            )
    _reassign_dead_burst_leads(conn, removed, vis_sql, vis_params)


def _reassign_dead_burst_leads(conn, removed, vis_sql, vis_params):
    """Re-pick a burst lead when the only lead of a burst was just removed.

    ``hide_bursts`` shows a burst through its lead, so a burst whose every remaining
    frame has ``is_burst_lead = 0`` disappears from the default gallery until the next
    scan. That became common with AI edits: an edit that outscores its original leads the
    burst, and deleting a disappointing edit is a natural move. The new lead is chosen by
    ``pick_lead`` over the surviving phash rows, the rule the burst pass applies. A burst
    that still has a lead (burst culling can keep several) gets no new one, and a burst
    removed whole is left alone. A moved or trashed row stays, marked gone in
    ``photo_file_state``, so a removed lead gives up its flag whenever a frame survives, as a panorama
    lead does: otherwise the burst would show as two tiles under Hide bursts.
    """
    from utils.selection import LEAD_SCORE_COLUMNS_SQL, pick_lead

    dead_leads = {}
    for row in _chunked_path_rows(
        conn, list(removed),
        sql_fn=lambda ph: (
            "SELECT path, burst_group_id FROM photos "
            f"WHERE path IN ({ph}) AND is_burst_lead = 1 AND burst_group_id IS NOT NULL AND {vis_sql}"
        ),
        params_fn=lambda chunk: chunk + vis_params,
    ):
        dead_leads.setdefault(row["burst_group_id"], []).append(row["path"])
    for group, dead_paths in dead_leads.items():
        cur = conn.execute(
            f"SELECT path, is_burst_lead, {LEAD_SCORE_COLUMNS_SQL} FROM photos "
            f"WHERE burst_group_id = ? AND phash IS NOT NULL AND {vis_sql} AND {on_disk_sql()}",
            [group] + vis_params,
        )
        names = [d[0] for d in cur.description]
        survivors = [dict(zip(names, r)) for r in cur.fetchall() if r[0] not in removed]
        if not survivors:
            continue
        conn.executemany("UPDATE photos SET is_burst_lead = 0 WHERE path = ?", [(p,) for p in dead_paths])
        if not any(s["is_burst_lead"] for s in survivors):
            conn.execute("UPDATE photos SET is_burst_lead = 1 WHERE path = ?", (pick_lead(survivors)["path"],))


def _after_files_removed(items, succeeded, user_id, state: FileState):
    """Re-pick leads and record the file state of every photo whose file just left disk.

    ``items`` is the ``(db_path, [files])`` list ``_resolve_cull_files`` built
    for the request and ``succeeded`` maps each source file that moved/trashed
    to its destination (``None`` for the trash). Only the primary file
    (``fs[0]``) decides whether the photo itself is gone; a companion that has
    a ``photos`` row of its own is recorded too. The rows stay, so the
    decisions that train the taste model survive; ``photo_file_state`` is what
    hides them from the default views. Shared by the move and trash branches
    of ``api_cull_apply``, as one transaction.
    """
    removed = {db_path: fs[0] for db_path, fs in items if fs[0] in succeeded}
    companions = [f for _, fs in items for f in fs[1:] if f in succeeded]
    if not removed and not companions:
        return
    try:
        with get_db() as conn:
            conn.execute('BEGIN IMMEDIATE')
            for path in _photo_membership(conn, companions):
                removed.setdefault(path, path)
            _reassign_dead_leads(conn, set(removed), user_id)
            record_file_state(conn, [(path, state, succeeded[src]) for path, src in removed.items()], user_id)
            conn.commit()
    except sqlite3.Error:
        # The files already left disk, so the counts still go back; Mark as gone recovers the state and leads.
        logger.exception("Could not record the file state of %d photos", len(removed))
        return
    _invalidate_file_state_views()


def _invalidate_file_state_views():
    """Counts and the culling feed both leave out photos whose file is gone."""
    from api.routers.burst_culling import _invalidate_culling_groups_cache
    invalidate_stats_cache()
    _invalidate_culling_groups_cache()


def _visible_photo_paths(conn, paths, user_id):
    """The subset of ``paths`` that exist in ``photos`` AND are visible to
    ``user_id``.

    ``POST /api/photo/delete`` calls this FIRST, before ``_resolve_cull_files``
    ever runs: ``_resolve_cull_files`` -> ``resolve_photo_disk_path`` checks
    only scan-dir containment (itself conditional on
    ``is_multi_user_enabled() or scan_dirs``) and ``os.path.isfile`` -- it
    never consults ``photos`` or ``get_visibility_clause``. Calling it
    directly on caller-supplied paths would let a request act on any path
    resolvable on disk, in the DB or not, visible to this user or not.
    """
    if not paths:
        return set()
    vis_sql, vis_params = get_visibility_clause(user_id)
    rows = _chunked_path_rows(
        conn, paths,
        sql_fn=lambda ph: f"SELECT path FROM photos WHERE path IN ({ph}) AND {vis_sql}",
        params_fn=lambda chunk: chunk + vis_params,
    )
    return {r["path"] for r in rows}


def _photo_membership(conn, paths):
    """Which of ``paths`` exist in ``photos`` at all, ignoring visibility.

    Classifies a path ``_visible_photo_paths`` dropped as ``not_found`` (never
    in the DB) vs ``not_visible`` (in the DB, hidden from this user) for
    ``POST /api/photo/delete``'s response, and finds which removed cull
    companions have a row of their own to mark gone.
    """
    if not paths:
        return set()
    rows = _chunked_path_rows(
        conn, paths,
        sql_fn=lambda ph: f"SELECT path FROM photos WHERE path IN ({ph})",
        params_fn=lambda chunk: chunk,
    )
    return {r["path"] for r in rows}


def _bracket_lead_paths(conn, paths, user_id):
    """Visible requested paths that are a BRACKET-kind sequence lead.

    A bracket's representative is its ``sequence_ev_offset = 0`` frame -- a
    physical fact of the exposures, not a movable flag -- so unlike a
    panorama lead there is no re-pick to fall back on once the row is gone.
    ``POST /api/photo/delete`` refuses these outright unless the caller opts
    into ``include_sequence_siblings``, in which case the whole bracket group
    is deleted together with no re-pick attempted (decision 7: the set goes
    entirely or not at all). Visibility-scoped like ``_visible_photo_paths``.
    """
    if not paths:
        return set()
    vis_sql, vis_params = get_visibility_clause(user_id)
    rows = _chunked_path_rows(
        conn, paths,
        sql_fn=lambda ph: (
            f"SELECT path FROM photos WHERE path IN ({ph}) AND sequence_ev_offset = 0 "
            f"AND sequence_kind = ? AND {vis_sql}"
        ),
        params_fn=lambda chunk: chunk + [BRACKET_KIND] + vis_params,
    )
    return {r["path"] for r in rows}


def _reject_state_map(conn, paths, user_id):
    """Map each visible, in-DB path to its per-user ``is_rejected`` bool.

    Used to bound a destructive cull to the user's actual reject set: paths not
    visible / not in the DB, or whose file is already gone, are simply absent
    from the map. Fully visible
    logical groups use their account decision; partially visible groups refuse
    the action rather than falling back to a conflicting physical label.
    """
    if not paths:
        return {}
    pref_cols = get_preference_columns(user_id)
    from_clause, from_params = get_photos_from_clause(user_id)
    vis_sql, vis_params = get_visibility_clause(user_id)
    rows = _chunked_path_rows(
        conn, paths,
        sql_fn=lambda ph: (
            f"SELECT photos.path AS path, {pref_cols['is_rejected']} AS is_rejected "
            f"FROM {from_clause} WHERE photos.path IN ({ph}) AND {vis_sql} AND {on_disk_sql()}"
        ),
        params_fn=lambda chunk: from_params + chunk + vis_params,
    )
    from api import logical_export
    states = {row['path']: dict(row) for row in rows}
    logical_export.attach(conn, states, user_id)
    return {path: bool(row['is_rejected']) for path, row in states.items()}


def _move_into(files, target_dir):
    """Move each file into the (already validated) ``target_dir``.

    Returns ``(moved, errors, succeeded)`` where ``succeeded`` maps each
    source path that moved without error to its destination -- the caller uses
    it to tell which photos' primary file is gone from disk and where it went.
    """
    os.makedirs(target_dir, exist_ok=True)
    moved = errors = 0
    succeeded = {}
    for src in files:
        try:
            dest = _unique_dest(target_dir, os.path.basename(src))
            shutil.move(src, dest)
            moved += 1
            succeeded[src] = dest
        except (OSError, shutil.Error):
            logger.exception("Failed to move %s into %s", src, target_dir)
            errors += 1
    return moved, errors, succeeded


def _unique_dest(target_dir, filename):
    """Return a non-colliding destination path confined to ``target_dir``."""
    return next(c for c in _candidate_dests(target_dir, filename) if not os.path.exists(c))


# --- Endpoints ---

@router.post("/api/photo/export_xmp")
def api_export_xmp(
    body: ExportXmpRequest,
    user: CurrentUser = Depends(require_edition),
):
    """Write a single XMP sidecar next to a photo (the original is never touched).

    ``overwrite`` only governs the dependency-free fallback writer used when
    exiftool is absent (it diverts to ``.facet.xmp`` rather than clobbering a
    darktable sidecar). When exiftool is present the sidecar is merged
    non-destructively regardless, so ``overwrite`` has no effect on that path.
    """
    if not body.path:
        raise HTTPException(status_code=400, detail="path required")

    user_id = user.user_id
    with get_db() as conn:
        rating_rows = _fetch_rating_rows(conn, [body.path], user_id)
        regions_map = _fetch_regions_map(conn, list(rating_rows.keys()))

    row = rating_rows.get(body.path)
    if row is None:
        raise HTTPException(status_code=404, detail="File not found")

    real_disk = resolve_photo_disk_path(body.path)
    try:
        result = write_metadata(real_disk, _rating_from(row, regions_map),
                                overwrite=body.overwrite, embed_original=False)
    except MetadataPreconditionError as ex:
        raise HTTPException(status_code=412, detail="Existing metadata needs repair before exporting") from ex
    except DefectiveExifToolError as ex:
        raise HTTPException(status_code=412, detail=sidecar_jobs.EXIFTOOL_UPGRADE_MESSAGE) from ex
    except (OSError, RuntimeError):
        logger.exception("Failed to write metadata for %s", body.path)
        raise HTTPException(status_code=500, detail="Failed to write metadata")
    return result


@router.post("/api/photo/embed_metadata")
def api_embed_metadata(
    body: EmbedMetadataRequest,
    user: CurrentUser = Depends(require_edition),
):
    """Embed Facet metadata into the original photo file (and write the sidecar).

    Unlike ``/api/photo/export_xmp`` (sidecar-only), this rewrites the original
    image in-place for safe formats (JPEG/HEIC/TIFF/PNG/DNG) so the whole photo
    ecosystem sees the rating/keywords. Proprietary RAW is never modified.
    """
    if not body.path:
        raise HTTPException(status_code=400, detail="path required")

    user_id = user.user_id
    with get_db() as conn:
        rating_rows = _fetch_rating_rows(conn, [body.path], user_id)
        regions_map = _fetch_regions_map(conn, list(rating_rows.keys()))

    row = rating_rows.get(body.path)
    if row is None:
        raise HTTPException(status_code=404, detail="File not found")

    real_disk = resolve_photo_disk_path(body.path)
    try:
        result = write_metadata(real_disk, _rating_from(row, regions_map), embed_original=True)
    except MetadataPreconditionError as ex:
        raise HTTPException(status_code=412, detail="Existing metadata needs repair before exporting") from ex
    except DefectiveExifToolError as ex:
        raise HTTPException(status_code=412, detail=sidecar_jobs.EXIFTOOL_UPGRADE_MESSAGE) from ex
    except (OSError, RuntimeError):
        logger.exception("Failed to embed metadata for %s", body.path)
        raise HTTPException(status_code=500, detail="Failed to embed metadata")
    return result


@router.post("/api/export/sidecars")
def api_export_sidecars(
    body: ExportSidecarsRequest,
    user: CurrentUser = Depends(require_edition),
):
    """Write XMP sidecars for many photos (explicit paths or a filter set)."""
    # Kept a one-liner: FastAPI publishes this docstring as the operation
    # description, and the generated client types (client/src/app/core/api/
    # schema.d.ts) are diffed in CI, so prose here is a cross-project change.
    # Both ways of naming the set are bounded at _SIDECAR_FILTER_MAX; a larger
    # filter set is refused with 412 rather than truncated.
    if not body.paths and body.filters is None:
        raise HTTPException(status_code=400, detail="Either paths or filters is required")

    user_id = user.user_id
    with get_db() as conn:
        paths = _selected_paths(conn, body, user_id, max_filter_paths=_SIDECAR_FILTER_MAX,
                                 filter_label="sidecar export")
        return _write_sidecars_for_paths(conn, paths, user_id, body.overwrite)


@contextmanager
def _sidecar_job_request(response):
    """Private job responses share storage/refusal mapping, including retry reads."""
    from api.database import DEFAULT_DB_PATH
    response.headers["Cache-Control"] = "no-store"
    try:
        yield DEFAULT_DB_PATH
    except sidecar_jobs.JobNotFound as ex:
        raise HTTPException(404, "Export job not found", headers={"Cache-Control": "no-store"}) from ex
    except OSError as ex:
        logger.exception('Sidecar export job storage is unavailable')
        raise HTTPException(503, "Export job storage is unavailable; check server logs and library cache permissions",
                            headers={"Cache-Control": "no-store"}) from ex
    except HTTPException as ex:
        ex.headers = {**(ex.headers or {}), "Cache-Control": "no-store"}
        raise


def _start_sidecar_export_job(db_path, paths, user_id, overwrite):
    from facet import LibraryLockError, LibraryLockUnusableError
    def work(path):
        with get_db() as conn:
            return _write_sidecars_for_paths(conn, [path], user_id, overwrite)
    try:
        return sidecar_jobs.start(db_path, user_id, paths, work, overwrite=overwrite)
    except LibraryLockUnusableError as ex:
        logger.error('Sidecar export library lock is unavailable', exc_info=True)
        raise HTTPException(503, "Library lock is unavailable; check server logs and library cache permissions") from ex
    except LibraryLockError as ex:
        logger.warning('Sidecar export admission refused: %s', LIBRARY_BUSY_DETAIL)
        raise HTTPException(503, LIBRARY_BUSY_DETAIL,
                            headers={"Retry-After": str(LIBRARY_BUSY_RETRY_AFTER_SECONDS)}) from ex


@router.post("/api/export/sidecar_jobs", status_code=202, response_model=SidecarJobStatus)
def api_start_sidecar_job(body: ExportSidecarsRequest, response: Response, user: CurrentUser = Depends(require_edition)):
    """Start a bounded sidecar export; poll its private receipt for progress."""
    with _sidecar_job_request(response) as db_path:
        if not body.paths and body.filters is None:
            raise HTTPException(400, "Either paths or filters is required")
        with get_db() as conn:
            paths = _selected_paths(conn, body, user.user_id, max_filter_paths=_SIDECAR_FILTER_MAX,
                                    filter_label="sidecar export")
        return _start_sidecar_export_job(db_path, paths, user.user_id, body.overwrite)


@router.get("/api/export/sidecar_jobs", response_model=list[SidecarJobStatus])
def api_recent_sidecar_jobs(response: Response, user: CurrentUser = Depends(require_edition)):
    """List this principal's recent export receipts, including interrupted jobs."""
    with _sidecar_job_request(response) as db_path:
        return sidecar_jobs.recent(db_path, user.user_id)


@router.post("/api/export/sidecar_jobs/{job_id}/retry", status_code=202, response_model=SidecarJobStatus)
def api_retry_sidecar_job(job_id: str, response: Response, user: CurrentUser = Depends(require_edition)):
    """Explicitly retry unfinished export files using current visibility and metadata."""
    with _sidecar_job_request(response) as db_path:
        try:
            paths, overwrite = sidecar_jobs.remaining(db_path, job_id, user.user_id)
        except sidecar_jobs.ConfirmationRequired as ex:
            raise HTTPException(409, 'Inspect a fresh export preview before retrying this job') from ex
        except ValueError as ex:
            raise HTTPException(409, "Export is still running") from ex
        return _start_sidecar_export_job(db_path, paths, user.user_id, overwrite)


@router.post('/api/export/sidecar_jobs/{job_id}/preview', response_model=ExportPreviewResponse)
def api_preview_export_retry(job_id: str, response: Response, user: CurrentUser = Depends(require_edition)):
    """Fresh read-only preview of this receipt's exact unfinished file units."""
    with _sidecar_job_request(response) as db_path:
        try:
            scope = sidecar_jobs.retry_preview_scope(db_path, job_id, user.user_id)
        except ValueError as exc:
            raise HTTPException(409, 'Export has no retryable terminal scope') from exc
        body = ExportPreviewRequest.model_validate(scope['request'])
        return _export_preview_response(body, response, user.user_id)


@router.get("/api/export/sidecar_jobs/{job_id}", response_model=SidecarJobStatus)
def api_sidecar_job_status(job_id: str, response: Response, user: CurrentUser = Depends(require_edition)):
    """Read progress for one of this principal's sidecar exports."""
    with _sidecar_job_request(response) as db_path:
        return sidecar_jobs.status(db_path, job_id, user.user_id)


@router.post("/api/export/sidecar_jobs/{job_id}/cancel", response_model=SidecarJobStatus)
def api_cancel_sidecar_job(job_id: str, response: Response, user: CurrentUser = Depends(require_edition)):
    """Stop an export between complete files; completed writes are retained."""
    with _sidecar_job_request(response) as db_path:
        return sidecar_jobs.cancel(db_path, job_id, user.user_id)


def _require_trash_available():
    """Re-derive the OS-trash gate from server state, never trusted from the
    client: off via config (403) or ``send2trash`` missing from the venv
    (400). Shared by ``POST /api/cull/apply``'s ``trash_rejects`` branch and
    ``POST /api/photo/delete`` -- both must refuse identically.

    Returns the imported ``send2trash`` module.
    """
    if not cull_allow_trash(VIEWER_CONFIG):
        raise HTTPException(status_code=403,
                            detail="OS-trash is disabled — set viewer.cull.allow_trash to enable")
    try:
        import send2trash
    except ImportError:
        # This action's own import re-runs every request, so it recovers the
        # moment the package lands in the venv -- but GET /api/config's
        # trash_available flag (api/routers/gallery.py's HAS_SEND2TRASH) is a
        # module-scope constant set once at process start, so the UI keeps
        # hiding this action until the server restarts even though a retry
        # here would now succeed. Tell the operator both things.
        raise HTTPException(status_code=400,
                            detail="send2trash ships with Facet — upgrade the image or run pip install send2trash, "
                                    "then restart the server so the UI stops hiding this option")
    return send2trash


def _check_cull_preview(body: CullApplyRequest, files: list[str], target_dir: Optional[str] = None) -> str:
    """Check the current resolved operation before its first filesystem write.

    A digest binds names and action settings, not file bytes or identities;
    filesystem changes after this preflight are still handled per file.
    """
    operation = {
        'action': body.action, 'files': sorted(files), 'target_dir': target_dir,
        'include_companions': body.include_companions,
        'include_sequence_siblings': body.include_sequence_siblings,
    }
    hasher = hashlib.sha256()
    encoder = json.JSONEncoder(sort_keys=True, ensure_ascii=True, separators=(',', ':'))
    for chunk in encoder.iterencode(operation):
        hasher.update(chunk.encode('utf-8'))
    digest = hasher.hexdigest()
    if body.preview_digest is not None and body.preview_digest != digest:
        raise HTTPException(status_code=409,
                            detail='Culling preview changed. Preview again before applying.')
    return digest


@router.post("/api/cull/apply", response_model=CullApplyResponse, response_model_exclude_unset=True)
def api_cull_apply(
    body: CullApplyRequest,
    user: CurrentUser = Depends(require_edition),
):
    """Physically act on a culling decision: copy keeps, or trash/move rejects.

    Defaults to ``dry_run`` (no I/O — returns the resolved file lists for a
    preview). Copy is purely additive; move/trash are destructive and require an
    explicit ``dry_run=false``. The op is bounded server-side to the action's
    actual set: ``copy_keeps`` acts only on non-rejected photos, ``move_rejects``
    /``trash_rejects`` only on rejected ones (per-user ``is_rejected``), so a
    buggy client can never move/trash a photo the user has not rejected — the
    excess is reported as ``excluded_by_state``. All file writes go through the
    same validated allow-list as album export, and trashing is OS-trash
    (recoverable) gated behind ``viewer.cull.allow_trash`` — never a permanent
    delete.

    Sequence siblings (bracket/panorama frames the gallery hides by default)
    are counted in ``sequence_siblings`` regardless of ``include_sequence_siblings``
    — the count is reported so the user can see a multi-frame set exists even
    when they decline to expand it — and only added to the acted-on files when
    the flag is set AND the sibling's own reject state matches the action,
    exactly like a path the caller named directly: a kept sibling of a
    rejected lead is never moved/trashed just because the flag is on, and a
    rejected sibling of a kept lead is never copied as a keep. A sibling whose
    own state doesn't match folds into ``excluded_by_state`` too. A frame named
    in ``exclude`` is not a sibling of this request at all: it is left out of
    ``sequence_siblings`` and out of the acted-on files, so expanding a set can
    never re-add a frame the caller excluded. ``matched``
    is how many of the request's own paths matched this action's
    reject-state, so a response with ``matched == 0`` reads as "nothing here
    qualified" rather than a silent no-op. Moving/trashing a panorama's lead
    frame re-picks a surviving sibling as the new lead so the set stays
    visible under the default hide toggles.
    """
    # Kept unchanged above: FastAPI publishes this docstring as the operation
    # description, and the generated client types (client/src/app/core/api/
    # schema.d.ts) are diffed in CI, so prose here is a cross-project change.
    # Both ways of naming the set are bounded at _CULL_FILTER_MAX; a larger
    # filter set is refused with 412 rather than truncated, dry run included.
    if not body.paths and body.filters is None:
        raise HTTPException(status_code=400, detail="Either paths or filters is required")

    user_id = user.user_id
    # Bound the action to its semantic reject-state: keeps are non-rejected,
    # rejects are rejected. Photos in the selection that don't match are skipped.
    want_rejected = body.action != "copy_keeps"
    with get_db() as conn:
        conn.execute('BEGIN')
        paths = _selected_paths(conn, body, user_id, max_filter_paths=_CULL_FILTER_MAX,
                                 filter_label="cull", logical=True)
        state = _reject_state_map(conn, paths, user_id)
        matching = [p for p in paths if state.get(p) == want_rejected]
        group_keys = _sequence_group_keys(conn, matching, user_id)
        # The request's own `exclude` is subtracted here too, not just the
        # matched set: the sibling pass reads the group back out of the
        # database, so an excluded frame sharing a bracket/panorama group with
        # a matching one returned as a sibling and was acted on.
        sibling_paths = _sequence_siblings(
            conn, group_keys, set(matching) | set(body.exclude or ()), user_id,
            logical=True, require_primary=body.include_sequence_siblings, on_disk=True)
        # Siblings are auto-added, not requested directly -- bound them to the
        # SAME reject-state check as `matching` (Finding 1, 2026-08-17 review)
        # rather than acting on a whole group regardless of each frame's own
        # state.
        sibling_state = _reject_state_map(conn, sibling_paths, user_id) if body.include_sequence_siblings else {}
    sibling_matching = [p for p in sibling_paths if sibling_state.get(p) == want_rejected]
    excluded_by_state = sum(1 for p in paths if p in state and state[p] != want_rejected)
    if body.include_sequence_siblings:
        excluded_by_state += len(sibling_paths) - len(sibling_matching)
    # Not in state at all: invisible to this user, not in the DB, or its file already gone. Not acted
    # on either way, but distinct from excluded_by_state — surface it so the
    # totals (matching + excluded_by_state + not_visible) reconcile with len(paths).
    not_visible = sum(1 for p in paths if p not in state)
    matched = len(matching)
    sequence_siblings = len(sibling_paths)

    action_paths = matching + sibling_matching if body.include_sequence_siblings else matching
    with get_db() as conn:
        conn.execute('BEGIN')
        items, skipped = _resolve_cull_files(action_paths, body.include_companions)
        if body.include_companions:
            _authorize_cull_companions(conn, items, user_id)
        details = _cull_item_details(conn, items) if body.dry_run else []
    files = [f for _, fs in items for f in fs]

    preview_digest = None

    def respond(dry_run, errors, **verb):
        return {
            **({'preview_digest': preview_digest, 'items': details} if dry_run else {}),
            "action": body.action,
            "dry_run": dry_run,
            **verb,
            "skipped": skipped,
            "excluded_by_state": excluded_by_state,
            "not_visible": not_visible,
            "matched": matched,
            "sequence_siblings": sequence_siblings,
            "errors": errors,
        }

    if body.action == "copy_keeps":
        safe_target = _validate_target_dir_required(body.target_dir)
        preview_digest = _check_cull_preview(body, files, safe_target)
        if body.dry_run:
            return respond(True, [], would_copy=files)
        copied, errors, _ = _copy_files_into(files, safe_target)
        return respond(False, errors, copied=copied)

    if body.action == "move_rejects":
        safe_target = _validate_target_dir_required(body.target_dir)
        preview_digest = _check_cull_preview(body, files, safe_target)
        if body.dry_run:
            return respond(True, [], would_move=files)
        moved, errors, succeeded = _move_into(files, safe_target)
        _after_files_removed(items, succeeded, user_id, FileState.MOVED)
        return respond(False, errors, moved=moved)

    # trash_rejects
    send2trash = _require_trash_available()
    preview_digest = _check_cull_preview(body, files)
    if body.dry_run:
        return respond(True, [], would_trash=files)
    trashed = errors = 0
    succeeded = {}
    for src in files:
        try:
            send2trash.send2trash(src)
            trashed += 1
            succeeded[src] = None
        except OSError:
            logger.exception("Failed to trash %s", src)
            errors += 1
    _after_files_removed(items, succeeded, user_id, FileState.TRASHED)
    return respond(False, errors, trashed=trashed)


class MarkMissingRequest(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=_CULL_FILTER_MAX)


@router.post("/api/photos/mark_missing", response_model=MarkMissingResponse)
def api_mark_missing(body: MarkMissingRequest, user: CurrentUser = Depends(require_edition)):
    """Record photos whose file is gone from disk so the default views stop showing them.

    The rows are kept, unlike ``POST /api/photo/delete``'s ``remove_missing``,
    so their decisions keep training the taste model. A path qualifies only
    when it is visible to the caller, has no recorded state yet, and its file is
    confirmed gone by ``_confirmed_gone`` -- a disconnected library volume
    reads as every file missing, and those rows are left alone. The filesystem
    checks run outside the write transaction. A later scan that finds the file
    again clears the mark.
    """
    paths = list(dict.fromkeys(body.paths))
    with get_db() as conn:
        visible = _visible_photo_paths(conn, paths, user.user_id)
        already = {r['photo_path'] for r in _chunked_path_rows(
            conn, list(visible),
            sql_fn=lambda ph: f"SELECT photo_path FROM photo_file_state WHERE photo_path IN ({ph})",
            params_fn=lambda chunk: chunk,
        )}
    candidates = [p for p in paths if p in visible and p not in already]
    marked = _confirmed_gone(candidates)
    if marked:
        with get_db() as conn:
            conn.execute('BEGIN IMMEDIATE')
            _reassign_dead_leads(conn, set(marked), user.user_id)
            record_file_state(conn, [(p, FileState.MISSING, None) for p in marked], user.user_id)
            conn.commit()
        _invalidate_file_state_views()
    return MarkMissingResponse(marked=marked, already_marked=len(already),
                               unconfirmed=len(paths) - len(already) - len(marked))


def _invalidate_removed_photos(removed_db_paths: set[str]) -> None:
    from api.routers.thumbnails import clear_photo_image_caches
    clear_photo_image_caches(removed_db_paths)
    # The gallery grid must not keep serving pre-delete counts for up to
    # `cache_ttl_seconds` (default 1h) -- unlike the row delete itself,
    # the in-process stats cache has no TTL-independent invalidation of
    # its own.
    invalidate_stats_cache()

    # photos_vec (sqlite-vec) has no FK or trigger. Clean it best-effort
    # OUTSIDE the request transaction -- the vector index is derived and
    # rebuildable, and this must never fail the response for rows already
    # committed gone.
    try:
        from db.connection import HAS_SQLITE_VEC, load_sqlite_vec
        from db.vec import _vec_table_exists
        with get_db() as vec_conn:
            load_sqlite_vec(vec_conn)
            if HAS_SQLITE_VEC and _vec_table_exists(vec_conn):
                placeholders = ",".join("?" * len(removed_db_paths))
                vec_conn.execute(
                    f"DELETE FROM photos_vec WHERE path IN ({placeholders})",
                    list(removed_db_paths),
                )
                vec_conn.commit()
    except Exception:
        logger.exception(
            "Could not clean photos_vec entries after photo delete (rebuild with --populate-vec)"
        )


@router.post("/api/photo/delete", response_model=PhotoDeleteResponse, response_model_exclude_unset=True)
def api_photo_delete(
    body: PhotoDeleteRequest,
    user: CurrentUser = Depends(require_edition),
):
    """Send one or more photos to the OS trash and delete their DB rows
    immediately.

    OS-trash only, exactly like ``POST /api/cull/apply``'s ``trash_rejects``
    action -- never a permanent delete. Gated behind ``viewer.cull.allow_trash``
    (403 when off) and a live ``send2trash`` import (400 when missing), both
    re-derived here rather than trusted from the client, exactly as
    ``api_cull_apply`` does.

    Default scope is the named file only: a companion RAW/XMP is reached only
    with ``include_companions``, and a sequence sibling only with
    ``include_sequence_siblings`` -- which behaves exactly as it does on
    ``POST /api/cull/apply``: every visible requested path widens to every
    frame sharing its ``(sequence_kind, sequence_group_id)``, panoramas,
    brackets and any other kind alike (reported in ``sequence_siblings``).
    Ungrouped photos (``sequence_kind IS NULL``) are unaffected by the flag.
    Bounded server-side to paths this caller may actually see -- a path not
    in ``photos``, or in it but not visible to this user, is reported
    (``not_found`` / ``not_visible``) and never resolved to a disk file. A
    frame carrying ``sequence_ev_offset = 0`` in a BRACKET-kind group is refused
    (``refused_bracket_lead``) unless ``include_sequence_siblings`` is set, in
    which case its whole bracket group is deleted together (as a consequence
    of the general widening above) with no re-pick attempted -- a bracket's
    representative is its ``sequence_ev_offset = 0`` frame, a physical fact of
    the exposures rather than a movable flag, so there is no partial way to
    leave the set intact. A panorama lead instead re-picks a surviving sibling
    as the new lead when it is deleted WITHOUT the flag (a survivor remains to
    promote); with the flag, its whole group goes together and nothing
    survives to promote. Either way the re-pick attempt runs BEFORE the row
    delete (so the still-live rows are there to read) and in the SAME
    transaction as the row delete, so a crash between the two writes can
    never strand a re-picked lead pointing at a photo whose row deletion
    never happened.

    The response is per-path, not all-or-nothing: a partial ``send2trash``
    failure leaves that path's row untouched in ``photos`` -- the row delete
    is restricted to paths whose trash actually succeeded -- with the OS
    error text recorded in ``errors``. If the commit covering the lead re-pick
    and the row delete itself raises, the exception propagates as a 500;
    trash has already succeeded for those paths by that point, so their rows
    become "missing on disk," which the next rescan or
    ``--cleanup-missing-photos`` reconciles -- an accepted edge (expected only
    on a corrupted database), not a silent inconsistency.

    A trashed companion (``include_companions``'s RAW/``.xmp``) that is ITSELF
    a separate authorized ``photos`` row is folded into ``deleted`` too.
    Companion visibility and inventory are checked before any file write;
    hidden, linked, unavailable or ambiguous companions refuse the request.

    ``skipped`` carries a path that was visible, in ``photos``, and never
    refused as a bracket lead, but whose file ``_resolve_cull_files`` could
    not resolve on disk (already missing) -- neither trashed nor
    row-deleted, so it is reported rather than silently dropped from every
    bucket. Reconciling it is ``--cleanup-missing-photos``'s job, same as any
    other missing-on-disk row -- or, with ``remove_missing``, THIS call's:
    the flag moves such paths out of ``skipped`` into ``removed_missing``
    (never ``deleted``, which keeps meaning "row gone via a successful
    trash") and deletes their rows in the same transaction as the trashed
    paths', lead re-pick included. It stays an opt-in because a request
    where EVERY file reads as missing is exactly what a disconnected
    library volume looks like, and even opted in, ``_reconcilable_missing``
    keeps a path ``skipped`` when the allowlist refused it or the folder
    that held it is gone or empty -- the shape of an offline volume.
    """
    if body.catalog_only:
        if body.include_companions or body.include_sequence_siblings:
            raise HTTPException(status_code=422, detail='Catalog removal accepts only the named photos')
        with get_db() as conn:
            paths = list(dict.fromkeys(body.paths))
            visible = _visible_photo_paths(conn, paths, user.user_id)
            removed = [p for p in paths if p in visible]
            bracket_leads = _bracket_lead_paths(conn, removed, user.user_id)
            refused = [p for p in removed if p in bracket_leads]
            removed = [p for p in removed if p not in bracket_leads]
            # Do not reveal whether an unavailable path belongs to another account.
            unavailable = [p for p in paths if p not in visible]
            if not body.dry_run:
                _reassign_dead_leads(conn, set(removed), user.user_id)
                delete_photo_rows(conn, removed, preserve_auto_retrain_counters=True)
                conn.commit()
        if not body.dry_run and removed:
            _invalidate_removed_photos(set(removed))
        return PhotoDeleteResponse(
            dry_run=body.dry_run, would_trash=[], deleted=[], removed_catalog=removed,
            not_found=unavailable, not_visible=[], refused_bracket_lead=refused,
            sequence_siblings=[], skipped=[], removed_missing=[], trashed=0, errors={},
        )

    send2trash = _require_trash_available()

    user_id = user.user_id
    removed_db_paths: set[str] = set()
    with get_db() as conn:
        visible = _visible_photo_paths(conn, body.paths, user_id)
        missing_or_hidden = [p for p in body.paths if p not in visible]
        in_db = _photo_membership(conn, missing_or_hidden)
        not_found = [p for p in missing_or_hidden if p not in in_db]
        not_visible = [p for p in missing_or_hidden if p in in_db]

        visible_ordered = [p for p in body.paths if p in visible]
        bracket_leads = _bracket_lead_paths(conn, visible_ordered, user_id)

        refused_bracket_lead = []
        action_paths = []
        for p in visible_ordered:
            if p in bracket_leads and not body.include_sequence_siblings:
                refused_bracket_lead.append(p)
                continue
            action_paths.append(p)

        # Same widening as CullApplyRequest's field of the same name: every
        # frame sharing a requested path's (sequence_kind, sequence_group_id)
        # -- panoramas, brackets, any other kind. A bracket lead's whole group
        # going together (decision 7) falls out of this rather than being a
        # special case; ungrouped photos are simply absent from group_keys.
        sequence_siblings: list[str] = []
        if body.include_sequence_siblings and action_paths:
            group_keys = _sequence_group_keys(conn, action_paths, user_id)
            sequence_siblings = _sequence_siblings(conn, group_keys, set(action_paths), user_id)
            action_paths.extend(sequence_siblings)

        # Keep visibility checks in one read snapshot, then release it before
        # filesystem work and the later catalog write transaction.
        conn.execute('SAVEPOINT companion_preflight')
        try:
            items, skipped = _resolve_cull_files(action_paths, body.include_companions)
            if body.include_companions:
                _authorize_cull_companions(conn, items, user_id)
        except Exception:
            conn.execute('ROLLBACK TO companion_preflight')
            raise
        finally:
            conn.execute('RELEASE companion_preflight')
        files = [f for _, fs in items for f in fs]

        # With `remove_missing`, a skipped path (visible, in `photos`, file
        # already gone from disk) has its row removed in the same transaction
        # as the trashed paths' rows, and is reported in `removed_missing`
        # rather than `skipped`. Off by default -- see PhotoDeleteRequest.
        removed_missing: list[str] = []
        if body.remove_missing and skipped:
            removed_missing = _reconcilable_missing(skipped)
            reconciled = set(removed_missing)
            skipped = [p for p in skipped if p not in reconciled]

        if body.dry_run:
            return PhotoDeleteResponse(
                dry_run=True, would_trash=files, deleted=[], not_found=not_found,
                not_visible=not_visible, refused_bracket_lead=refused_bracket_lead,
                sequence_siblings=sequence_siblings, skipped=skipped,
                removed_missing=removed_missing, trashed=0, errors={},
            )

        errors: dict[str, str] = {}
        succeeded = set()
        for src in files:
            try:
                send2trash.send2trash(src)
                succeeded.add(src)
            except OSError as ex:
                logger.exception("Failed to trash %s", src)
                errors[src] = str(ex)

        # Restricted to paths whose PRIMARY file actually trashed -- a path
        # whose trash failed keeps its row.
        removed_db_paths = {db_path for db_path, fs in items if fs[0] in succeeded}

        # Authorized companions can have independent catalog rows. Remove
        # those rows only after their file was successfully trashed. All
        # bundles were authorized before the first filesystem write.
        companion_files_trashed = {f for _, fs in items for f in fs[1:] if f in succeeded}
        if companion_files_trashed:
            removed_db_paths |= _photo_membership(conn, list(companion_files_trashed))

        # The reconciled missing rows join the same restricted delete as the
        # trashed paths: one lead re-pick pass, one `delete_photo_rows`, one
        # commit -- a missing row and a trashed row are equally gone.
        removed_db_paths |= set(removed_missing)
        _reassign_dead_leads(conn, removed_db_paths, user_id)
        delete_photo_rows(conn, list(removed_db_paths), preserve_auto_retrain_counters=True)
        conn.commit()

    if removed_db_paths:
        _invalidate_removed_photos(removed_db_paths)

    return PhotoDeleteResponse(
        dry_run=False, deleted=sorted(removed_db_paths - set(removed_missing)),
        not_found=not_found, not_visible=not_visible, refused_bracket_lead=refused_bracket_lead,
        sequence_siblings=sequence_siblings, skipped=skipped,
        removed_missing=removed_missing, trashed=len(succeeded), errors=errors,
    )


def _validate_target_dir_required(target_dir):
    """Like _validate_target_dir but 400s on a missing target_dir first."""
    if not target_dir:
        raise HTTPException(status_code=400, detail="target_dir is required for this action")
    return _validate_target_dir(target_dir)


@router.post("/api/albums/{album_id}/export")
def api_album_export(
    album_id: int,
    body: AlbumExportRequest,
    user: CurrentUser = Depends(require_edition),
):
    """Basket export: an album's photos as sidecars, or copied/symlinked out."""
    if body.mode in ("copy", "symlink") and not body.target_dir:
        raise HTTPException(status_code=400, detail="target_dir is required for copy/symlink mode")

    user_id = user.user_id
    with get_db() as conn:
        paths = _album_photo_paths(conn, album_id, user_id)
        if body.mode == "sidecars":
            result = _write_sidecars_for_paths(conn, paths, user_id, body.overwrite)
            result["mode"] = "sidecars"
            return result

    # copy / symlink: validate the destination, then do file ops outside the DB.
    safe_target = _validate_target_dir(body.target_dir)
    copied, skipped, errors = _copy_or_link_into(paths, safe_target, body.mode)
    return {
        "ok": True,
        "mode": body.mode,
        "target_dir": safe_target,
        "copied": copied,
        "skipped": skipped,
        "errors": errors,
    }
