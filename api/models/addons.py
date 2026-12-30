"""Response models for the add-on list."""

from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

from api.addons import ID_RE

AddonId = Annotated[str, Field(pattern=f"^{ID_RE.pattern}$")]
AddonPermission = Literal['photos.read', 'gps.write', 'dates.write', 'ratings.write', 'tags.write', 'annotations.write',
                          'made_from.write', 'captions.write', 'albums.write', 'sets.write']


class AddonItem(BaseModel):
    id: str
    name: str
    version: str
    permissions: list[AddonPermission]
    # Manifest keys this Facet does not know: they have no effect.
    ignored_keys: list[str]
    # The add-on's own page, for the "Open in" links.
    page: Optional[str]


class RefusedAddon(BaseModel):
    folder: str
    reason: str


class AddonList(BaseModel):
    addons: list[AddonItem]
    refused: list[RefusedAddon]
