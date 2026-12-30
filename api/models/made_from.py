"""Request and response models for photos made from other photos (``api/routers/made_from.py``)."""

from typing import Annotated, Optional

from pydantic import BaseModel, Field

from api.models.ai_edits import AiEditPath, AiEditScan

MAX_SOURCES = 500


class MadeFromLink(BaseModel):
    """Link the file ``name``, which lies in the folder of the first source, to the photos it was made from."""

    sources: list[Annotated[str, AiEditPath]] = Field(min_length=1, max_length=MAX_SOURCES)
    name: str = Field(min_length=1, max_length=255)
    remove: bool = False


class MadeFromLinkResponse(BaseModel):
    """``in_library``: the photo was scanned before, so no scan is needed. Otherwise ``scan`` tells whether one started."""

    path: str
    in_library: bool
    scan: AiEditScan


class MadeFromPhoto(BaseModel):
    path: str
    preview_revision: Optional[str] = None


class MadeFromResponse(BaseModel):
    """For one photo: the photos it was made from, in capture order, and the photos made from it."""

    made_from: list[MadeFromPhoto]
    used_in: list[MadeFromPhoto]
