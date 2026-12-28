"""Request/response models for the agent token routes."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.models.addons import AddonId

TokenLevel = Literal['readonly', 'user', 'edition']


class McpTokenCreate(BaseModel):
    # A misspelled ``addon_id`` must not mint a token with no permission limit.
    model_config = ConfigDict(extra='forbid')

    name: str = Field(..., min_length=1, max_length=100)
    level: TokenLevel = 'readonly'
    addon_id: Optional[AddonId] = Field(None, description="Mint it for this add-on, held to its manifest's permissions.")

    @field_validator('name')
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('name must not be blank')
        return value


class McpTokenItem(BaseModel):
    """Token metadata. Never carries the secret or its hash.

    ``revoked`` is int-typed because SQLite has no boolean: the wire carries 0/1.
    """

    id: int
    user_id: str
    name: str
    token_prefix: str
    level: TokenLevel
    created_at: str
    last_used_at: Optional[str] = None
    revoked: int
    revoked_at: Optional[str] = None
    # The add-on the token was minted for; null for an assistant's.
    addon_id: Optional[str] = None
    # What the add-on token was minted with; null for an assistant's. Plain text, so that a permission this
    # version does not know cannot break the list an owner revokes from.
    addon_permissions: Optional[list[str]] = None


class McpTokenCreated(McpTokenItem):
    """The one response that carries the plaintext token."""

    token: str


class McpTokenList(BaseModel):
    tokens: list[McpTokenItem]


class McpAccess(BaseModel):
    """The account's assistant access and what this session may do with it."""

    enabled: bool
    assistants: int = Field(..., description="Tokens that work now, add-ons left out; 0 where this session may not manage tokens.")
    can_turn_off: bool
    can_turn_on: bool


class McpAccessUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')

    enabled: bool


class McpTokenRevoked(BaseModel):
    ok: bool
    id: int
