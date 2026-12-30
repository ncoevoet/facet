"""The tool an add-on calls after it has saved a photo it made from other photos (a merged panorama, a fused bracket)."""

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult
from pydantic import Field

from api.agent.internal_client import InternalClient
from api.agent.runtime import run_tool
from api.agent.tools_common import WRITE_ANNOTATIONS, register_tool
from api.agent.tools_write import WRITE_TOOL_LEVELS
from api.models.made_from import MAX_SOURCES

Source = Annotated[str, Field(min_length=1, max_length=4096)]


def register_made_from_tools(server: MCPServer, client: InternalClient) -> None:
    async def link_made_from(
        ctx: Context,
        sources: Annotated[list[Source], Field(min_length=1, max_length=MAX_SOURCES)],
        name: Annotated[str, Field(min_length=1, max_length=255)],
        remove: bool = False,
    ) -> CallToolResult:
        async def handler(grant, resolved, settings):
            return await client.call(grant, "made_from.link", json={"sources": sources, "name": name, "remove": remove},
                                     timeout=settings["call_timeout_s"])
        return await run_tool(ctx, "link_made_from", handler, write=True)

    register_tool(
        server, link_made_from, "link_made_from",
        "Link a photo that was made from other photos (a merged panorama, a fused bracket) to them, after you have saved it. "
        "`sources` are the library paths of the photos it was made from, `name` is the file name of the new photo, which must "
        "lie in the folder of the first source. Facet then scans that one file when the library does not hold it yet "
        "(`in_library: false`), shows on the photo page what was made from what, and never groups the photo with its "
        "sources. `scan.started: false` with a `detail` means no scan started, but the link is kept. With `scan.busy: true` "
        "another job was running, so the same call a little later starts it. "
        f"At most {MAX_SOURCES} sources a call; send the rest with the same first source. `remove: true` takes "
        "the named links away.",
        WRITE_ANNOTATIONS, WRITE_TOOL_LEVELS["link_made_from"])
