"""Pydantic models for the sets detection found: brackets, panoramas and HDR panoramas."""

from typing import Literal, Optional

from pydantic import BaseModel

from api.models.common import CoercedInt

SetKind = Literal['bracket', 'panorama', 'hdr_panorama']


class SetSummary(BaseModel):
    """One set, without its frames. ``lead_path`` is the frame that stands for it: the exposure nearest 0 EV of a
    bracket, the middle frame of a panorama. ``photos_made`` are the photos made from most of its frames."""

    kind: SetKind
    lead_path: str
    frame_count: int
    photos_made: list[str]


class SetsResponse(BaseModel):
    sets: list[SetSummary]
    total: int
    next_cursor: Optional[str] = None


class SetFrame(BaseModel):
    """One frame. ``ev_offset`` is signed as the camera labels it (-2 dark, +2 bright), and None in a panorama."""

    path: str
    date_taken: Optional[str] = None
    ev_offset: Optional[float] = None
    f_stop: Optional[float] = None
    shutter_speed: Optional[str] = None
    iso: CoercedInt = None


class SetFramesResponse(BaseModel):
    """A page of the frames of the set that holds a photo; ``kind`` is None for a photo in no set."""

    kind: Optional[SetKind] = None
    total: int
    frames: list[SetFrame]
