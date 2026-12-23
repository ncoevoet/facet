"""Photo annotation tools: read, store and remove a plugin's overlay for one photo.

``get_annotations`` reads the overlays stored for one photo, as a summary without geometry unless
the caller asks for the payloads (``summary: false``); ``set_annotations`` and ``clear_annotations``
write one source's.
The caller names the source: the plugin id the overlay belongs to.
"""

from typing import Annotated, Any, Optional

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult
from pydantic import Field

from api.agent.internal_client import InternalClient, err, ok
from api.agent.runtime import run_tool
from api.agent.tools_common import READ_ANNOTATIONS, WRITE_ANNOTATIONS, register_tool
from api.agent.tools_write import WRITE_TOOL_LEVELS
from db.annotations import MAX_PAYLOAD_BYTES

Path = Annotated[str, Field(min_length=1, max_length=4096)]
Source = Annotated[Optional[str], Field(min_length=1, max_length=64)]


def _source(resolved: Any, source: Optional[str]) -> tuple[Optional[str], Optional[dict]]:
    """The source to write, or a refusal when none is given."""
    if not source:
        return None, err("invalid_input", "Pass source: the plugin id the overlay belongs to")
    return source, None


# A summary quotes at most this much of a plugin's own metadata, so it fits the result cap.
SUMMARY_TEXT_CHARS = 200
SUMMARY_ROWS = 30


def _brief(value: Any) -> Any:
    """A plain value for a summary: long text cut, anything nested left out."""
    if isinstance(value, str):
        return value if len(value) <= SUMMARY_TEXT_CHARS else value[:SUMMARY_TEXT_CHARS] + "..."
    return value if isinstance(value, (int, float)) else None


def _pick(node: Any, keys: tuple[str, ...]) -> Optional[dict]:
    """The payload v1 ``keys`` that ``node`` has, brief; None when it is not an object."""
    return {k: _brief(node[k]) for k in keys if k in node} if isinstance(node, dict) else None


def _summary(annotation: dict) -> dict:
    """One overlay without geometry: its source, title, legend, frame, ranges and item counts per group."""
    payload = annotation.get("payload") or {}
    items = payload.get("items") or []
    counts: dict[Any, int] = {}
    for item in items:
        group = item.get("group")
        counts[group] = counts.get(group, 0) + 1
    groups, metrics = payload.get("groups") or [], payload.get("metrics") or []
    out = {"source": annotation.get("source"), "version": payload.get("version"), "title": _brief(payload.get("title")),
           "legend": _brief(payload.get("legend")), "image": _pick(payload.get("image"), ("width", "height")),
           "groups": [{**(_pick(g, ("id", "label", "default")) or {}), "count": counts.get(g.get("id"), 0)}
                      for g in groups[:SUMMARY_ROWS]],
           "metrics": [_pick(m, ("key", "label", "min", "max", "step", "default", "direction"))
                       for m in metrics[:SUMMARY_ROWS]],
           "score": _pick(payload.get("score"), ("label", "min", "max", "default")), "items": len(items)}
    if len(groups) > SUMMARY_ROWS or len(metrics) > SUMMARY_ROWS:
        out["group_total"], out["metric_total"] = len(groups), len(metrics)
    return out


def register_annotation_tools(server: MCPServer, client: InternalClient) -> None:
    async def get_annotations(ctx: Context, path: Path, source: Source = None,
                              summary: bool = True) -> CallToolResult:
        async def handler(grant, resolved, settings):
            query = {"path": path, **({"source": source} if source is not None else {})}
            r = await client.call(grant, "annotations.get", query=query, timeout=settings["call_timeout_s"])
            if not r["ok"]:
                return r
            annotations = (r["data"] or {}).get("annotations") or []
            if summary:
                return ok({"path": path, "summary": [_summary(a) for a in annotations]})
            return ok({"path": path, "annotations": annotations})
        return await run_tool(ctx, "get_annotations", handler)

    register_tool(
        server, get_annotations, "get_annotations",
        "The plugin overlays stored for one photo, every source unless `source` names one. By default a summary "
        "with no geometry, long texts cut and at most 30 groups and metrics listed: `summary: [{source, version, title, legend, image, groups "
        "(with item counts), metrics, score, items}]`. `summary: false` answers `annotations: [{source, payload}]` "
        "instead (payload v1, see docs/API.md); payloads over viewer.mcp.max_bytes (60000 by default) are refused as "
        "`too_large`, so name the `source`. A single larger overlay can only be read through "
        "GET /api/photo/annotations. Empty for a photo the caller cannot see.",
        READ_ANNOTATIONS, WRITE_TOOL_LEVELS["get_annotations"])

    async def set_annotations(ctx: Context, path: Path, payload: dict[str, Any], source: Source = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            src, refusal = _source(resolved, source)
            if refusal is not None:
                return refusal
            r = await client.call(grant, "annotations.set", json={"path": path, "source": src, "payload": payload},
                                  timeout=settings["call_timeout_s"])
            if not r["ok"]:
                return r
            return ok({"path": path, "source": src, "items": len(payload.get("items") or [])})
        return await run_tool(ctx, "set_annotations", handler, write=True)

    register_tool(
        server, set_annotations, "set_annotations",
        "Store one plugin's overlay for one photo (payload v1: image size, items of point/circle/lines, optional "
        f"groups, metrics and score range; at most {MAX_PAYLOAD_BYTES // 1024} KB). Replaces that source's earlier "
        "overlay. `source` is the plugin id and is required. The viewer does not display stored overlays yet.",
        WRITE_ANNOTATIONS, WRITE_TOOL_LEVELS["set_annotations"])

    async def clear_annotations(ctx: Context, path: Path, source: Source = None) -> CallToolResult:
        async def handler(grant, resolved, settings):
            src, refusal = _source(resolved, source)
            if refusal is not None:
                return refusal
            r = await client.call(grant, "annotations.clear", query={"path": path, "source": src},
                                  timeout=settings["call_timeout_s"])
            if not r["ok"]:
                return r
            return ok({"path": path, "source": src, "removed": bool((r["data"] or {}).get("removed"))})
        return await run_tool(ctx, "clear_annotations", handler, write=True)

    register_tool(
        server, clear_annotations, "clear_annotations",
        "Remove one plugin's overlay from one photo (`removed: false` when there was none). `source` is required.",
        WRITE_ANNOTATIONS, WRITE_TOOL_LEVELS["clear_annotations"])
