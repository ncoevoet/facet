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
    superseded: bool
    photos: int = Field(description='How many photos the entry changed, whatever `max_changes` returns of them.')
    changes: list[OrganizationChange]


class OrganizationHistory(BaseModel):
    entries: list[OrganizationEntry]


class OrganizationRevert(BaseModel):
    changed: int
