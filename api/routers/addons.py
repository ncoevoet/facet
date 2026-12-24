"""The add-ons installed on this machine, read-only.

A manifest is placed on disk by the operator, never declared or edited from a browser. An add-on's token is
minted, listed and revoked with every other one, on ``/api/mcp/tokens``; this route sits behind the same gates.
"""

from fastapi import APIRouter, Depends, HTTPException

from api import addons
from api.auth import CurrentUser, require_human_session
from api.models.addons import AddonList
from api.routers.mcp_tokens import TOKEN_ROUTE_GATES


def _require_addons_enabled() -> None:
    if not addons.addons_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(prefix="/api/addons", tags=["addons"],
                   dependencies=[Depends(_require_addons_enabled), *TOKEN_ROUTE_GATES])


@router.get(
    "",
    response_model=AddonList,
    responses={
        401: {"description": "Authentication required."},
        403: {"description": "An agent credential was used, or the install is open and the request is not local."},
        404: {"description": "Add-ons (addons.enabled) or the agent endpoint (viewer.mcp.enabled) are disabled."},
    },
)
def list_addons(_user: CurrentUser = Depends(require_human_session)):
    """The usable add-ons, and the folders whose manifest was refused with the reason."""
    usable, refused = addons.list_addons()
    return {"addons": usable, "refused": refused}
