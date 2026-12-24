"""People tools: look at faces, name, hide, split, merge and delete the people Facet recognised.

Every call goes through the people page's own ``/api`` routes. Nothing in Facet can undo a merge or a
delete, so both need ``viewer.mcp.allow_destructive`` and the single-use ``confirm`` of a dry run.
"""

from typing import Annotated, Any, Optional

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult
from pydantic import Field

from api.agent.internal_client import InternalClient, err, ok
from api.agent.requirements import destructive_allowed
from api.agent.runtime import run_tool
from api.agent.tools_common import ARG_REQUIRES, RowId
from api.agent.tools_write import (
    FACES_CAP, GATED_NOTE, FaceIds, _too_large, add_write_tool, confirm_step, confirmed_write, destructive_note,
)

PERSON_NAME_MAX = 200


def _shaped(person: dict) -> dict:
    return {"id": person["id"], "name": person.get("name"), "face_count": person.get("face_count") or 0,
            "hidden": bool(person.get("is_hidden"))}


async def _person(client: InternalClient, grant: Any, person_id: int, timeout: float) -> dict:
    """``ok`` with one person, hidden ones included, or ``not_found``: the write routes check that in multi-user mode only.

    ``expected`` is what a confirm holds for, and what the merge and delete routes compare again as they write.
    """
    listed = await client.call(grant, "list_persons", timeout=timeout, query={
        "person_id": person_id, "include_hidden": True})
    if not listed["ok"]:
        return listed
    rows = (listed["data"] or {}).get("persons", [])
    if not rows:
        return err("not_found", f"No person {person_id}")
    person = _shaped(rows[0])
    return {**ok(person), "expected": {"name": person["name"], "is_hidden": person["hidden"],
                                       "faces_digest": rows[0]["faces_digest"]}}


def register_people_tools(server: MCPServer, client: InternalClient) -> None:
    async def list_faces(ctx: Context, path: Annotated[Optional[str], Field(min_length=1, max_length=4096)] = None,
                         person_id: Optional[RowId] = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            if (path is None) == (person_id is None):
                return err("invalid_input", "Give exactly one of `path` or `person_id`")
            timeout = settings["call_timeout_s"]
            if path is not None:
                photo = await client.call(grant, "get_photo", query={"path": path}, timeout=timeout)
                if not photo["ok"]:
                    return photo
                listed = await client.call(grant, "photo_faces", query={"path": path}, timeout=timeout)
                if not listed["ok"]:
                    return listed
                return ok({"rows": [{"face_id": f["id"], "person_id": f.get("person_id"),
                                     "person_name": f.get("person_name"), "box": f.get("box")}
                                    for f in (listed["data"] or {}).get("faces", [])]})
            person = await _person(client, grant, person_id, timeout)
            if not person["ok"]:
                return person
            listed = await client.call(grant, "person_faces", path_args={"person_id": person_id}, timeout=timeout)
            if not listed["ok"]:
                return listed
            return ok({"person": person["data"], "rows": [{"face_id": f["id"], "photo_path": f.get("photo_path")}
                                                          for f in (listed["data"] or {}).get("faces", [])]})
        return await run_tool(ctx, "list_faces", handler)

    async def update_person(ctx: Context, person_id: RowId,
                            name: Annotated[Optional[str], Field(max_length=PERSON_NAME_MAX)] = None,
                            hidden: Optional[bool] = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            if name is None and hidden is None:
                return err("invalid_input", "Give `name`, `hidden` or both")
            timeout = settings["call_timeout_s"]
            before = await _person(client, grant, person_id, timeout)
            if not before["ok"]:
                return before
            result: dict[str, Any] = {"affected": before["data"]["face_count"], "person_id": person_id,
                                      "previous": before["data"]}
            if name is not None:
                renamed = await client.call(grant, "rename_person", path_args={"person_id": person_id},
                                            json={"name": name}, timeout=timeout)
                if not renamed["ok"]:
                    return renamed
                result.update(name=name.strip() or None,
                              same_name_persons=(renamed["data"] or {}).get("same_name_persons", []))
            if hidden is not None:
                changed = await client.call(grant, "hide_person" if hidden else "unhide_person",
                                            path_args={"person_id": person_id}, timeout=timeout)
                if not changed["ok"]:
                    return err(changed["error"], changed["message"], **({"done": result} if name is not None else {}))
                result["hidden"] = hidden
            return ok(result)
        return await run_tool(ctx, "update_person", handler, write=True)

    async def create_person(ctx: Context, name: Annotated[str, Field(min_length=1, max_length=PERSON_NAME_MAX)],
                            face_ids: FaceIds) -> CallToolResult:
        async def handler(grant, resolved, settings):
            if len(face_ids) > FACES_CAP:
                return _too_large(len(face_ids), FACES_CAP)
            created = await client.call(grant, "create_person", timeout=settings["call_timeout_s"],
                                        json={"name": name, "face_ids": face_ids, "only_unassigned": True})
            return ok({"affected": created["data"]["face_count"], **created["data"]}) if created["ok"] else created
        return await run_tool(ctx, "create_person", handler, write=True)

    async def unassign_faces(ctx: Context, face_ids: FaceIds, allow_delete_person: bool = False) -> CallToolResult:
        async def handler(grant, resolved, settings):
            faces = list(dict.fromkeys(face_ids))
            if len(faces) > FACES_CAP:
                return _too_large(len(faces), FACES_CAP)
            return await client.call(grant, "unassign_faces", timeout=settings["call_timeout_s"],
                                     json={"face_ids": faces, "refuse_last_face": not allow_delete_person})
        return await run_tool(ctx, "unassign_faces", handler, write=True,
                              args={"allow_delete_person": allow_delete_person})

    async def merge_persons(ctx: Context, source_id: RowId, target_id: RowId, dry_run: bool = True,
                            confirm: Optional[str] = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            if source_id == target_id:
                return err("invalid_input", "`source_id` and `target_id` are the same person")
            timeout = settings["call_timeout_s"]
            people, expected = {}, {}
            for role, person_id in (("source", source_id), ("target", target_id)):
                found = await _person(client, grant, person_id, timeout)
                if not found["ok"]:
                    return found
                people[role], expected[role] = found["data"], found["expected"]
            source, kept = people["source"], people["target"]
            shown = {**people, "faces_after": source["face_count"] + kept["face_count"]}
            warnings = []
            if source["name"] and kept["name"] and source["name"] != kept["name"]:
                warnings.append(f"The name \"{source['name']}\" is lost: the target keeps its own name. Merge the "
                                "other way round to keep it.")
            if kept["hidden"] and not source["hidden"]:
                warnings.append("The target is hidden, so the merged person will be hidden.")
            if warnings:
                shown["warning"] = " ".join(warnings)
            answer = confirm_step(grant, "merge_persons", shown, [source_id, target_id],
                                  {"source_id": source_id, **expected}, dry_run=dry_run,
                                  confirm=confirm, unchanged="the two people")
            if answer is not None:
                return answer
            merged = confirmed_write(await client.call(grant, "merge_persons", timeout=timeout, json={
                "source_id": source_id, "target_id": target_id,
                "expected_source": expected["source"], "expected_target": expected["target"]}),
                "merge_persons", "the two people")
            if not merged["ok"]:
                return merged
            after = merged["data"] or {}
            return ok({"affected": source["face_count"], "person_id": target_id, "name": after.get("name"),
                       "face_count": after.get("new_count"), "deleted_person": source})
        return await run_tool(ctx, "merge_persons", handler, write=True)

    async def delete_person(ctx: Context, person_id: RowId, dry_run: bool = True,
                            confirm: Optional[str] = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            timeout = settings["call_timeout_s"]
            found = await _person(client, grant, person_id, timeout)
            if not found["ok"]:
                return found
            person = found["data"]
            answer = confirm_step(grant, "delete_person", {"person": person}, [person_id], found["expected"],
                                  dry_run=dry_run, confirm=confirm, unchanged="the person")
            if answer is not None:
                return answer
            gone = confirmed_write(await client.call(
                grant, "delete_person", path_args={"person_id": person_id}, json={"expected": found["expected"]},
                timeout=timeout), "delete_person", "the person")
            return ok({"affected": person["face_count"], "deleted_person": person}) if gone["ok"] else gone
        return await run_tool(ctx, "delete_person", handler, write=True)

    add_write_tool(server, list_faces, "list_faces",
                   "The faces in one photo (`path`: who each one is and its `box`, x1 y1 x2 y2 from 0 to 1) or one "
                   "person's best 36 faces (`person_id`). Exactly one of the two. The `face_id` values are what "
                   "assign_faces, unassign_faces and create_person take.", read_only=True)
    add_write_tool(server, update_person, "update_person",
                   "Name a person and/or hide them from the people lists (`hidden: false` shows them again; "
                   "list_persons finds hidden people with include_hidden). An empty `name` clears it. `previous` holds "
                   "what it was: there is no undo, so ask before replacing a name the user typed. "
                   "`same_name_persons` lists others with that name, maybe the same person: offer merge_persons.")
    add_write_tool(server, create_person, "create_person",
                   f"Create a named person from faces that belong to nobody (<={FACES_CAP} ids, e.g. just taken off "
                   "someone else with unassign_faces). A face that has a person refuses the call (`conflict`). Not "
                   "idempotent. `same_name_persons` lists others with that name.", idempotent=False)
    add_write_tool(server, unassign_faces, "unassign_faces",
                   f"Take wrong faces off the person they were matched to (<={FACES_CAP} ids from list_faces). Each "
                   "answers `unassigned`, `already` (had no person), `last_face` or `not_found`. `last_face` means "
                   "that face stays: a person with no face is deleted for good, name included. "
                   "`allow_delete_person: true` accepts that (it needs viewer.mcp.allow_destructive): ask the user first.")
    ARG_REQUIRES["unassign_faces"] = ("allow_delete_person", {True: destructive_allowed})
    add_write_tool(server, merge_persons, "merge_persons",
                   "Merge two people who are the same: `source_id`'s faces move to `target_id` and the source is "
                   "deleted. A target without a name takes the source's; one with a name keeps its own. It cannot be undone."
                   + destructive_note("the two people", "either person changes") + GATED_NOTE,
                   destructive=True, requires=destructive_allowed)
    add_write_tool(server, delete_person, "delete_person",
                   "Delete a person: their faces belong to nobody and the photos stay. It cannot be undone; to only "
                   "get someone out of the lists, use update_person with `hidden: true`."
                   + destructive_note("the person", "the person changes") + GATED_NOTE,
                   destructive=True, requires=destructive_allowed)
