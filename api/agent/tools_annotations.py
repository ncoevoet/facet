"""Photo annotation tools: read, store and remove a plugin's overlay for one photo.

``get_annotations`` reads the overlays stored for one photo, as a summary without geometry unless
the caller asks for the payloads (``summary: false``); ``set_annotations`` and ``clear_annotations``
write one source's.
The caller names the source: the plugin id the overlay belongs to. An add-on reaches the overlays
stored under its own id only, so its token names the source for it.
"""

import asyncio
from typing import Annotated, Any, Optional

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult
from pydantic import Field

from api.agent.internal_client import InternalClient, err, ok
from api.agent.limits import encoded_size
from api.agent.runtime import run_tool
from api.agent.tools_common import READ_ANNOTATIONS, WRITE_ANNOTATIONS, register_tool
from api.agent.tools_write import WRITE_TOOL_LEVELS
from db.annotations import MAX_ITEMS, MAX_PAYLOAD_BYTES, AnnotationError, validate_payload

Path = Annotated[str, Field(min_length=1, max_length=4096)]
Source = Annotated[Optional[str], Field(min_length=1, max_length=64)]
SOURCE_REQUIRED = "Pass source: the plugin id the overlay belongs to"


def _source_for(resolved: Any, source: Optional[str], required: bool = False) -> tuple[Optional[dict], Optional[str]]:
    """``(refusal, source)``: an add-on's own id, whether it names it or not; any other caller's as given,
    refused when it is ``required`` and left out."""
    if not resolved.is_addon:
        return (err("invalid_input", SOURCE_REQUIRED) if required and not source else None), source
    if source is None or source == resolved.addon_id:
        return None, resolved.addon_id
    return err("invalid_input", f"An add-on reaches only its own overlays: leave `source` out, or pass {resolved.addon_id}"), None


# What a summary quotes of a plugin's own metadata: characters per text, then groups and metrics listed.
# A later step is for an answer that is over the result cap.
SUMMARY_STEPS = ((200, 30), (60, 10), (60, 0))


def _brief(value: Any, chars: int) -> Any:
    """A plain value for a summary: long text cut, anything nested left out."""
    if isinstance(value, str):
        return value if len(value) <= chars else value[:chars] + "..."
    return value if isinstance(value, (int, float)) else None


def _pick(node: Any, keys: tuple[str, ...], chars: int) -> Optional[dict]:
    """The payload v1 ``keys`` that ``node`` has, brief; None when it is not an object."""
    return {k: _brief(node[k], chars) for k in keys if k in node} if isinstance(node, dict) else None


def _summary(annotation: dict, chars: int, rows: int) -> dict:
    """One overlay without geometry: its source, title, legend, frame, ranges and item counts per group."""
    payload = annotation.get("payload") or {}
    items = payload.get("items") or []
    counts: dict[Any, int] = {}
    for item in items:
        group = item.get("group")
        counts[group] = counts.get(group, 0) + 1
    groups, metrics = payload.get("groups") or [], payload.get("metrics") or []
    out = {"source": annotation.get("source"), "version": payload.get("version"),
           "title": _brief(payload.get("title"), chars), "legend": _brief(payload.get("legend"), chars),
           "image": _pick(payload.get("image"), ("width", "height"), chars),
           "groups": [{**(_pick(g, ("id", "label", "default"), chars) or {}), "count": counts.get(g.get("id"), 0)}
                      for g in groups[:rows]],
           "metrics": [_pick(m, ("key", "label", "min", "max", "step", "default", "direction"), chars)
                       for m in metrics[:rows]],
           "score": _pick(payload.get("score"), ("label", "min", "max", "default"), chars), "items": len(items)}
    if len(groups) > rows or len(metrics) > rows:
        out["group_total"], out["metric_total"] = len(groups), len(metrics)
    return out


def _summary_answer(path: str, annotations: list, max_bytes: int) -> dict:
    """The summary of every overlay, in ``max_bytes``: shorter texts and lists first, then fewer sources."""
    answer: dict = {}
    for step, (chars, rows) in enumerate(SUMMARY_STEPS):
        answer = ok({"path": path, "summary": [_summary(a, chars, rows) for a in annotations]},
                    **({"truncated": True} if step else {}))
        if encoded_size(answer) <= max_bytes:
            return answer
    listed = answer["data"]["summary"]
    answer["data"]["source_total"] = len(listed)
    while listed and encoded_size(answer) > max_bytes:
        del listed[len(listed) // 2 if len(listed) > 8 else -1:]
    return answer


def register_annotation_tools(server: MCPServer, client: InternalClient) -> None:
    async def get_annotations(ctx: Context, path: Path, source: Source = None,
                              summary: bool = True) -> CallToolResult:
        async def handler(grant, resolved, settings):
            refusal, own = _source_for(resolved, source)
            if refusal is not None:
                return refusal
            query = {"path": path, **({"source": own} if own is not None else {})}
            r = await client.call(grant, "annotations.get", query=query, timeout=settings["call_timeout_s"])
            if not r["ok"]:
                return r
            annotations = (r["data"] or {}).get("annotations") or []
            if summary:
                return _summary_answer(path, annotations, settings["max_bytes"])
            return ok({"path": path, "annotations": annotations})
        return await run_tool(ctx, "get_annotations", handler)

    register_tool(
        server, get_annotations, "get_annotations",
        "The plugin overlays stored for one photo, every source unless `source` names one (an add-on: its own only). By default a summary "
        "with no geometry, long texts cut and at most 30 groups and metrics listed: `summary: [{source, version, title, legend, image, groups "
        "(with item counts), metrics, score, items}]`. A summary over the result cap is shortened further and says "
        "`truncated: true`: shorter texts, fewer groups and metrics (`group_total`, `metric_total`), then fewer sources "
        "(`source_total`); name the `source` to read more of it. `summary: false` answers `annotations: [{source, payload}]` "
        "instead (payload v1, see docs/API.md); payloads over viewer.mcp.max_bytes (60000 by default) are refused as "
        "`too_large`, so name the `source`. A single larger overlay can only be read through "
        "GET /api/photo/annotations. Empty for a photo the caller cannot see.",
        READ_ANNOTATIONS, WRITE_TOOL_LEVELS["get_annotations"])

    async def set_annotations(ctx: Context, path: Path, payload: dict[str, Any], source: Source = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            refusal, own = _source_for(resolved, source, required=True)
            if refusal is not None:
                return refusal
            # Checked here too: a NaN or an infinite number cannot be sent on, so the route would never see it.
            try:
                await asyncio.to_thread(validate_payload, payload, own)
            except AnnotationError as ex:
                return err("invalid_input", str(ex))
            r = await client.call(grant, "annotations.set", json={"path": path, "source": own, "payload": payload},
                                  timeout=settings["call_timeout_s"])
            if not r["ok"]:
                return r
            return ok({"path": path, "source": own, "items": len(payload["items"])})
        return await run_tool(ctx, "set_annotations", handler, write=True)

    register_tool(
        server, set_annotations, "set_annotations",
        "Store one plugin's overlay for one photo. Replaces that source's earlier overlay. `source` is the plugin id "
        "and is required, except from an add-on, which stores under its own id. `payload` needs `version: 1`, `image: {width, height}` and `items`; coordinates are pixels of "
        "`image`. Each item needs an `id` used once, a `label`, a `group` and a `shape`: `point` (`x`, `y`, optional "
        "`r`), `circle` (`x`, `y`, `r`) or `lines` (`segments: [[[x1, y1], [x2, y2]]]`). Optional: `groups: [{id}]` (then "
        "every item's `group` is one of these ids), `metrics: [{key, min, max, direction}]` (`direction` is `max` or "
        "`min`) and `score: {min, max}`. At most "
        f"{MAX_ITEMS} items and {MAX_PAYLOAD_BYTES // 1024} KB. The photo page can draw it over the photo.",
        WRITE_ANNOTATIONS, WRITE_TOOL_LEVELS["set_annotations"])

    async def clear_annotations(ctx: Context, path: Path, source: Source = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            refusal, own = _source_for(resolved, source, required=True)
            if refusal is not None:
                return refusal
            r = await client.call(grant, "annotations.clear", query={"path": path, "source": own},
                                  timeout=settings["call_timeout_s"])
            if not r["ok"]:
                return r
            return ok({"path": path, "source": own, "removed": bool((r["data"] or {}).get("removed"))})
        return await run_tool(ctx, "clear_annotations", handler, write=True)

    register_tool(
        server, clear_annotations, "clear_annotations",
        "Remove one plugin's overlay from one photo (`removed: false` when there was none). `source` is required, except "
        "from an add-on.",
        WRITE_ANNOTATIONS, WRITE_TOOL_LEVELS["clear_annotations"])
