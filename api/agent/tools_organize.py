"""Organize tools: where and when photos were taken, album details, and undoing organization changes.

Places and dates are the viewer's own batch actions: a preview, then an apply that the route refuses when
the photos changed in between. The preview's token never reaches the assistant; it is bound into the
single-use ``confirm`` of the dry run instead. Both land in the account's history, which ``undo_change`` reverts.
"""

from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult
from pydantic import Field

from api.agent.bridge import TabRegistry
from api.agent.internal_client import InternalClient, err, ok
from api.agent.requirements import destructive_allowed
from api.agent.runtime import run_tool
from api.agent.target import SELECTION_RULE, with_target
from api.agent.tools_common import RowId, reads_photos
from api.agent.tools_write import (
    BATCH_CAP, GATED_NOTE, Target, _too_large, add_write_tool, confirm_step, confirmed_write, destructive_note,
    resolve_target,
)
from api.models.albums import AlbumName
from api.models.common import SQLITE_MAX_INT
from api.routers.places import Latitude, Longitude
from db.organization_history import FIELDS, MAX_ENTRIES, MAX_PHOTOS, STACK_FIELDS

ALBUM_DESCRIPTION_MAX = 2000
SAMPLE_PATHS = 3
PhotoPath = Annotated[str, Field(min_length=1, max_length=4096)]
HISTORY_FIELDS = {**FIELDS, "logical_review": FIELDS["review"], "stack": STACK_FIELDS}
RESET_ROUTES = {"location": "reset_location", "capture_date": "reset_capture_date"}


async def _named_place(client: InternalClient, grant: Any, name: str, timeout: float) -> dict:
    """``ok`` with the saved place called ``name`` (any letter case), or ``invalid_input`` listing the names."""
    listed = await client.call(grant, "saved_places", timeout=timeout)
    if not listed["ok"]:
        return listed
    places = (listed["data"] or {}).get("places", [])
    wanted = name.strip().casefold()
    found = [place for place in places if place["name"].strip().casefold() == wanted]
    if len(found) == 1:
        return ok(found[0])
    return err("invalid_input", f"{len(found) or 'No'} saved place{'s' if len(found) > 1 else ''} named \"{name}\"",
               saved_places=[place["name"] for place in places])


def _addon_refusal(resolved: Any, place: Optional[str], filters: Any, target: Target) -> Optional[dict]:
    """What an add-on may not ask ``set_location`` for, refused before anything is looked up.

    Saved places are the user's own and no permission covers them. Filters and the tab's selection find
    photos, and the count alone would answer any question about the library, so they need ``photos.read``.
    """
    if not resolved.is_addon:
        return None
    if place is not None:
        return err("invalid_input", "An add-on cannot use saved places: give `latitude` and `longitude`")
    if (filters is not None or target is not None) and not reads_photos(resolved):
        return err("invalid_input", "This add-on may not read photos: name them by `paths`")
    return None


def _album(album: dict) -> dict:
    return {"id": album["id"], "name": album.get("name"), "description": album.get("description"),
            "cover_path": album.get("cover_photo_path"), "is_smart": bool(album.get("is_smart")),
            "photo_count": album.get("photo_count")}


def _history_row(entry: dict) -> dict:
    changes = entry["changes"]
    fields = HISTORY_FIELDS[entry["kind"]]
    # No photo of the entry is left to show: they were all deleted or are hidden from the account.
    first = changes[0] if changes else {"before": (), "after": ()}
    return {"entry_id": entry["id"], "kind": entry["kind"], "created_at": entry["created_at"],
            "part": entry["part"], "parts": entry["parts"], "photos": entry["photos"], "unavailable": entry["unavailable"],
            "sample_paths": [change["path"] for change in changes],
            "before": dict(zip(fields, first["before"])), "after": dict(zip(fields, first["after"])),
            "reverted": entry["reverted"], "superseded": entry["superseded"],
            "undoable": entry["restorable"], "stays_reviewed": entry["stays_reviewed"]}


# A shifted photo can enter the next part's dates; that part would then move it again.
SPLIT_A_SHIFT = ("split by `path_prefix` or `camera`, which a shift does not change. By dates, each day in "
                 "one part only (`date_from` and `date_to` both count), each part once and in this order: the latest "
                 "part first when `offset_seconds` is positive, the earliest first when it is negative; otherwise a "
                 "photo is shifted twice")


def register_organize_tools(server: MCPServer, client: InternalClient, registry: TabRegistry) -> None:
    async def previewed(grant, resolved, settings, tool: str, change: dict, scope: dict, *, dry_run: bool,
                        confirm: Optional[str], preview_flag: Optional[dict] = None, split_how: str = "") -> dict:
        """The dry run or the confirmed real run of one of the viewer's preview-then-apply batch routes."""
        refusal, body, meta = await resolve_target(client, registry, grant, resolved, settings, path_cap=BATCH_CAP, **scope)
        if refusal is not None:
            return refusal
        # At least this many photos; the route counts exactly when `exclude` names photos outside the filters.
        chosen = (scope["expected_count"] - len(set(scope["exclude"] or ())) if scope["filters"] is not None
                  else (meta or {}).get("count"))
        if isinstance(chosen, int) and chosen > BATCH_CAP:
            return _too_large(chosen, BATCH_CAP, split_how)
        timeout = settings["call_timeout_s"]
        body = {**body, **change}
        preview = await client.call(grant, f"{tool}.preview", json={**body, **(preview_flag or {})}, timeout=timeout)
        if not preview["ok"]:
            return preview
        data = dict(preview["data"] or {})
        token = data.pop("preview_token")
        if not reads_photos(resolved):
            data.pop("samples", None)  # paths, and the location each photo had
        shown = {"would_change": data.pop("changed"), **data}
        if not shown["would_change"]:
            return with_target(ok({"dry_run": dry_run, "affected": 0, **shown, "note": "nothing to change"}), meta)
        answer = confirm_step(grant, tool, shown, [token], change, dry_run=dry_run, confirm=confirm,
                              unchanged="the photos")
        if answer is not None:
            return with_target(answer, meta)
        applied = await client.call(grant, tool, json={**body, "preview_token": token}, timeout=timeout)
        if not applied["ok"]:
            return applied
        done = applied["data"] or {}
        return with_target(ok({"affected": done.get("changed", 0), "skipped": done.get("skipped", 0)}), meta)

    async def set_location(
        ctx: Context, latitude: Optional[Latitude] = None, longitude: Optional[Longitude] = None,
        place: Annotated[Optional[str], Field(min_length=1, max_length=200)] = None,
        paths: Optional[list[str]] = None, filters: Optional[Any] = None, exclude: Optional[list[str]] = None,
        expected_count: Optional[int] = None, target: Target = None, only_missing: bool = True,
        dry_run: bool = True, confirm: Optional[str] = None, tab_id: Optional[str] = None,
    ) -> CallToolResult:
        async def handler(grant, resolved, settings):
            refusal = _addon_refusal(resolved, place, filters, target)
            if refusal is not None:
                return refusal
            point = (latitude, longitude)
            if (place is None) == (point == (None, None)) or (place is None and None in point):
                return err("invalid_input", "Give either `latitude` and `longitude`, or `place` (a saved place's name)")
            change: dict[str, Any] = {"gps_latitude": latitude, "gps_longitude": longitude, "only_missing": only_missing}
            if place is not None:
                found = await _named_place(client, grant, place, settings["call_timeout_s"])
                if not found["ok"]:
                    return found
                saved = found["data"]
                change.update(gps_latitude=saved["latitude"], gps_longitude=saved["longitude"], saved_place_id=saved["id"])
            return await previewed(
                grant, resolved, settings, "set_location", change,
                {"paths": paths, "filters": filters, "exclude": exclude, "expected_count": expected_count,
                 "target": target, "tab_id": tab_id},
                dry_run=dry_run, confirm=confirm, preview_flag={"preview": True})
        return await run_tool(ctx, "set_location", handler, write=True)

    async def set_capture_dates(
        ctx: Context,
        offset_seconds: Annotated[Optional[int], Field(ge=-31622400, le=31622400)] = None,
        set_date: Annotated[Optional[str], Field(max_length=32)] = None,
        paths: Optional[list[str]] = None, filters: Optional[Any] = None, exclude: Optional[list[str]] = None,
        expected_count: Optional[int] = None, target: Target = None,
        dry_run: bool = True, confirm: Optional[str] = None, tab_id: Optional[str] = None,
    ) -> CallToolResult:
        async def handler(grant, resolved, settings):
            if (offset_seconds is None) == (set_date is None):
                return err("invalid_input", "Give exactly one of `offset_seconds` or `set_date`")
            change = {"offset_seconds": offset_seconds} if set_date is None else {"set_date": set_date}
            return await previewed(
                grant, resolved, settings, "set_capture_dates", change,
                {"paths": paths, "filters": filters, "exclude": exclude, "expected_count": expected_count,
                 "target": target, "tab_id": tab_id},
                dry_run=dry_run, confirm=confirm, split_how=f": {SPLIT_A_SHIFT}" if set_date is None else "")
        return await run_tool(ctx, "set_capture_dates", handler, write=True)

    async def reset_from_file(ctx: Context, path: PhotoPath,
                              field: Literal["location", "capture_date"]) -> CallToolResult:
        async def handler(grant, resolved, settings):
            restored = await client.call(grant, RESET_ROUTES[field], query={"path": path},
                                         timeout=settings["call_timeout_s"])
            return ok({"affected": 1, "path": path, **(restored["data"] or {})}) if restored["ok"] else restored
        return await run_tool(ctx, "reset_from_file", handler, write=True)

    async def update_album(
        ctx: Context, album_id: RowId, name: Optional[AlbumName] = None,
        description: Annotated[Optional[str], Field(max_length=ALBUM_DESCRIPTION_MAX)] = None,
        cover_path: Optional[PhotoPath] = None,
    ) -> CallToolResult:
        async def handler(grant, resolved, settings):
            changes = {key: value for key, value in (
                ("name", name), ("description", description), ("cover_photo_path", cover_path)) if value is not None}
            if not changes:
                return err("invalid_input", "Give at least one of `name`, `description` or `cover_path`")
            timeout = settings["call_timeout_s"]
            before = await client.call(grant, "get_album", path_args={"album_id": album_id}, timeout=timeout)
            if not before["ok"]:
                return before
            if cover_path is not None:
                photo = await client.call(grant, "get_photo", query={"path": cover_path}, timeout=timeout)
                if not photo["ok"]:
                    return photo
            after = await client.call(grant, "update_album", path_args={"album_id": album_id}, json=changes,
                                      timeout=timeout)
            return ok({"album": _album(after["data"]), "previous": _album(before["data"])}) if after["ok"] else after
        return await run_tool(ctx, "update_album", handler, write=True)

    async def delete_album(ctx: Context, album_id: RowId, dry_run: bool = True,
                           confirm: Optional[str] = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            timeout = settings["call_timeout_s"]
            found = await client.call(grant, "get_album", path_args={"album_id": album_id},
                                      query={"include_digest": True}, timeout=timeout)
            if not found["ok"]:
                return found
            picks = await client.call(grant, "album_picks", path_args={"album_id": album_id}, timeout=timeout)
            if not picks["ok"]:
                return picks
            stored, chosen = found["data"], (picks["data"] or {}).get("picks", [])
            album = {**_album(stored), "is_shared": stored["is_shared"], "scoring_context": stored["scoring_context"],
                     "client_picks": (picks["data"] or {}).get("count", 0),
                     "client_comments": sum(1 for pick in chosen if pick["comment"])}
            # What the user is shown does not tell one photo from another, or one filter from another.
            answer = confirm_step(grant, "delete_album", {"album": album}, [album_id], {"digest": stored["digest"]},
                                  dry_run=dry_run, confirm=confirm, unchanged="the album")
            if answer is not None:
                return answer
            gone = confirmed_write(await client.call(
                grant, "delete_album", path_args={"album_id": album_id}, query={"expected_digest": stored["digest"]},
                timeout=timeout), "delete_album", "the album")
            return ok({"deleted_album": album}) if gone["ok"] else gone
        return await run_tool(ctx, "delete_album", handler, write=True)

    async def list_changes(ctx: Context, limit: Annotated[int, Field(ge=1, le=MAX_ENTRIES)] = 20) -> CallToolResult:
        async def handler(grant, resolved, settings):
            listed = await client.call(grant, "list_changes", query={"max_changes": SAMPLE_PATHS},
                                       timeout=settings["call_timeout_s"])
            if not listed["ok"]:
                return listed
            entries = (listed["data"] or {}).get("entries", [])
            return ok({"rows": [_history_row(entry) for entry in entries[:limit]], "total": len(entries)})
        return await run_tool(ctx, "list_changes", handler)

    async def undo_change(ctx: Context, entry_id: Annotated[int, Field(strict=True, gt=0, le=SQLITE_MAX_INT)],
                          ) -> CallToolResult:
        async def handler(grant, resolved, settings):
            undone = await client.call(grant, "undo_change", path_args={"entry_id": entry_id},
                                       timeout=settings["call_timeout_s"])
            if not undone["ok"]:
                return undone
            data = undone["data"] or {}
            return ok({"affected": data.get("changed", 0), "unavailable": data.get("unavailable", 0),
                       "stays_reviewed": data.get("stays_reviewed", False)})
        return await run_tool(ctx, "undo_change", handler, write=True)

    scope = (f" Target <={BATCH_CAP} photos, EITHER by `paths` OR by `filters` (+ required `expected_count`); `exclude` "
             "removes paths. " + SELECTION_RULE)
    undo = " list_changes and undo_change take it back."
    add_write_tool(server, set_location, "set_location",
                   "Set where photos were taken: `latitude` and `longitude`, or `place`, the name of one of the "
                   "user's saved places. Photos that have a location keep it unless `only_missing: false`; the dry "
                   "run counts those as `overwritten`. The image files are not touched." + undo + scope
                   + destructive_note("the counts and `samples`", "the photos change"), filtered=True)
    add_write_tool(server, set_capture_dates, "set_capture_dates",
                   "Correct when photos were taken. `offset_seconds` shifts every dated photo (a camera clock one "
                   "hour slow: 3600). `set_date` (YYYY-MM-DD HH:MM:SS) fills photos with no usable date and never "
                   "replaces one. The image files are not touched. More photos than one call takes: " + SPLIT_A_SHIFT + "."
                   + undo + scope
                   + destructive_note("the counts and `samples`", "the photos change"), filtered=True)
    add_write_tool(server, reset_from_file, "reset_from_file",
                   "Drop one photo's hand-set `location` or `capture_date` and read it from the image file again; a "
                   "file without one leaves the photo without one." + undo)
    add_write_tool(server, update_album, "update_album",
                   "Change an album's `name`, `description` (an empty text clears it) or `cover_path` (a photo of the "
                   "library). `previous` holds what it was: there is no undo. Photos go in and out with "
                   "album_add_photos and album_remove_photos.")
    add_write_tool(server, delete_album, "delete_album",
                   "Delete an album. Its photos stay in the library, but its public link stops working, the "
                   "clients' picks and comments on it are lost, and photos scored with the album's scoring context go "
                   "back to the usual rules. It cannot be undone." + destructive_note("the album", "the album changes") + GATED_NOTE,
                   destructive=True, requires=destructive_allowed)
    add_write_tool(server, list_changes, "list_changes",
                   "The account's latest organization changes, newest first: locations (`gps`), capture dates "
                   "(`date`), ratings and flags (`review`, `logical_review`) and photo stacks (`stack`), made by the "
                   f"user in Facet or by an assistant. Facet keeps {MAX_ENTRIES}. `before` and `after` are the first "
                   f"photo's values. A change of more than {MAX_PHOTOS} photos has several `parts`, one row each. "
                   "`unavailable` counts its photos since deleted or hidden from the account. `undoable` is false once "
                   "undone, when none of its photos is left, or while a later change to the same photos still stands. "
                   "`stays_reviewed`: a culling decision whose undo restores the flags, while the group stays marked "
                   "as reviewed and does not come back to the culling page.", read_only=True)
    add_write_tool(server, undo_change, "undo_change",
                   "Undo one entry of list_changes, or the `undo.entry_id` a stack tool returned. It may be the "
                   "user's own change: name its kind and photo count and ask first. Every photo still available goes back "
                   "or none: `conflict` when one changed since. `unavailable` counts the photos left out. Undo each of the `parts` of a large change. The undo is a new "
                   "entry, so it can be undone too. People, albums, tags and captions have no history.")
