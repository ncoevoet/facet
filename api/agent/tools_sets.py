"""Set tools: which brackets and panoramas detection found, and the frames of one. An add-on that merges them reads both."""

from typing import Annotated, Optional

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult
from pydantic import Field

from api.agent.internal_client import InternalClient, ok
from api.agent.limits import whole_page
from api.agent.runtime import run_tool
from api.agent.tools_common import READ_ANNOTATIONS, register_tool
from api.models.sets import SetKind

PAGE_LIMIT = 200


def register_set_tools(server: MCPServer, client: InternalClient) -> None:
    async def list_sets(
        ctx: Context,
        kind: Optional[SetKind] = None,
        path_prefix: Annotated[Optional[str], Field(max_length=4096)] = None,
        cursor: Annotated[str, Field(max_length=4096)] = "",
        limit: Annotated[int, Field(ge=1, le=PAGE_LIMIT)] = 50,
    ) -> CallToolResult:
        async def handler(grant, resolved, settings):
            async def fetch(size: int) -> dict:
                upstream = await client.call(
                    grant, "sets.list", timeout=settings["call_timeout_s"],
                    query={"kind": kind, "path_prefix": path_prefix, "cursor": cursor, "limit": size})
                if not upstream["ok"]:
                    return upstream
                body = upstream["data"]
                return ok({"rows": body["sets"], "total": body["total"], "next_cursor": body["next_cursor"],
                           "has_more": body["next_cursor"] is not None})
            return await whole_page(fetch, limit, settings)
        return await run_tool(ctx, "list_sets", handler)

    async def get_set(
        ctx: Context,
        path: Annotated[str, Field(min_length=1, max_length=4096)],
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=PAGE_LIMIT)] = 100,
    ) -> CallToolResult:
        async def handler(grant, resolved, settings):
            size = min(limit, settings["max_rows"])
            upstream = await client.call(grant, "sets.frames", timeout=settings["call_timeout_s"],
                                         query={"path": path, "offset": offset, "limit": size})
            if not upstream["ok"]:
                return upstream
            body = upstream["data"]
            return ok({"kind": body["kind"], "rows": body["frames"], "total": body["total"], "offset": offset,
                       "has_more": offset + len(body["frames"]) < body["total"]})
        return await run_tool(ctx, "get_set", handler)

    register_tool(
        server, list_sets, "list_sets",
        "The exposure brackets, panoramas and HDR panoramas Facet detected, one row per set: `kind`, `lead_path` (the "
        "bracket's exposure nearest 0 EV, the panorama's middle frame), `frame_count` and `photos_made` (the photos in the "
        "library made from most of its frames, as link_made_from recorded them). `path_prefix` keeps the sets "
        "with a frame in that folder, always whole. Photos whose file is gone are not counted. Next page: the same "
        "arguments with `cursor` set to `next_cursor`, until that is null; if `total` changes, start again. Read the "
        "frames of one with get_set.",
        READ_ANNOTATIONS)
    register_tool(
        server, get_set, "get_set",
        "Every frame of the bracket, panorama or HDR panorama that holds `path`, in capture order: path, capture date, "
        "`ev_offset` (brackets only: -2 is dark, +2 is bright), aperture, shutter and ISO. `kind` is null for a photo in "
        "no set. When `has_more` is true, call again with `offset` moved on by the number of rows you got; if `total` "
        "changes, start again.",
        READ_ANNOTATIONS)
