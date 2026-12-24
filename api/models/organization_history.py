from typing import Literal

from pydantic import BaseModel, Field


class OrganizationChange(BaseModel):
    path: str
    before: list[str | int | float | None]
    after: list[str | int | float | None]
    revision: int


class OrganizationEntry(BaseModel):
    id: int
    kind: Literal['gps', 'date', 'review', 'stack', 'logical_review']
    created_at: str
    part: int
    parts: int
    reverted: bool
    # 'undo' when a revert of an action (or a redo) recorded it, 'redo' when a revert of an undo did.
    origin: Literal['action', 'undo', 'redo']
    superseded: bool
    photos: int = Field(description='How many photos the entry changed, whatever `max_changes` returns of them.')
    changes: list[OrganizationChange]


class OrganizationHistory(BaseModel):
    entries: list[OrganizationEntry]


class OrganizationRevert(BaseModel):
    changed: int
    paths: list[str] = Field(description='The restored photos; a visible member for each grouped photo.')
