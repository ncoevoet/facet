from typing import Literal

from pydantic import BaseModel, Field

OrganizationKind = Literal['gps', 'date', 'review', 'stack', 'logical_review']


class OrganizationChange(BaseModel):
    path: str
    before: list[str | int | float | None]
    after: list[str | int | float | None]
    revision: int


class OrganizationEntry(BaseModel):
    id: int
    kind: OrganizationKind
    created_at: str
    part: int
    parts: int
    reverted: bool
    # 'undo' when a revert of an action (or a redo) recorded it, 'redo' when a revert of an undo did.
    origin: Literal['action', 'undo', 'redo']
    superseded: bool = Field(description='The entry was restored, or a later change to one of its photos still stands.')
    restorable: bool = Field(description='Whether the history knows of nothing that refuses a restore; the restore checks again.')
    photos: int = Field(description='How many photos the entry changed, whatever `changes` lists of them.')
    unavailable: int = Field(description='How many of those photos were deleted or are hidden from the account, or were a grouped photo since split up.')
    stays_reviewed: bool = Field(description='Whether undoing the entry leaves culling groups marked as reviewed, so that they do not come back to the culling feed.')
    changes: list[OrganizationChange]


class OrganizationHistory(BaseModel):
    entries: list[OrganizationEntry]


class OrganizationRevert(BaseModel):
    changed: int
    paths: list[str] = Field(description='The restored photos; a visible member for each grouped photo.')
    unavailable: int = Field(description='How many photos of the entry were not restored, for the reasons `unavailable` of a listed entry counts.')
    stays_reviewed: bool = Field(description='Whether this undo left culling groups marked as reviewed.')


class OrganizationStep(OrganizationRevert):
    id: int
    kind: OrganizationKind
    remaining: int = Field(description='How many photos of the same action the next presses still restore, when it was recorded in parts.')
