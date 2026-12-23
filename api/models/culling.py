"""Pydantic response models for burst_culling.py, faces.py and persons.py."""

from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, Field

from api.models.common import CoercedInt


class CullReason(BaseModel):
    """Why a burst-group photo lost to the group's best, keyed for i18n
    translation client-side (``culling.reason.*``). ``value`` is currently
    always None -- every branch of ``_compute_cull_reason`` returns it that
    way -- but stays optional rather than dropped, since the reason a photo
    lost is derived per-branch and a future branch may want to carry one.
    """

    key: str
    value: Optional[float] = None


class BurstGroupPhoto(BaseModel):
    """One photo as ``_format_group`` places it in a burst group."""

    path: str
    filename: Optional[str] = None
    aggregate: Optional[float] = None
    aesthetic: Optional[float] = None
    tech_sharpness: Optional[float] = None
    is_blink: int
    eyes_open_score: Optional[float] = None
    expression_score: Optional[float] = None
    face_count: int
    is_burst_lead: int
    date_taken: Optional[str] = None
    burst_score: float
    sequence_kind: Optional[str] = None
    sequence_ev_offset: Optional[float] = None
    sequence_override: Optional[str] = None
    sequence_override_pending: CoercedInt = None
    cull_reason: CullReason


class BurstGroup(BaseModel):
    burst_id: int
    photos: list[BurstGroupPhoto]
    best_path: Optional[str] = None
    count: int
    category: Optional[str] = None
    sequence_kind: Optional[str] = None


class BurstGroupsResponse(BaseModel):
    """``GET /api/burst-groups``."""

    groups: list[BurstGroup]
    total_groups: int
    page: int
    per_page: int
    total_pages: int


class CullingGroupsResponse(BaseModel):
    """``GET /api/culling-groups``.

    ``groups`` stays a loosely typed passthrough on purpose. The feed merges
    five materially different fetchers -- burst, similar, scene, bracket and
    panorama -- each adding its own keys (``reason``, ``start``, ``end``,
    ``moment``, ``moment_confidence``, ``similarity_percent``,
    ``keeper_best_path`` when a keeper head is trained ...) on top of a shared
    core. A field-by-field union model would either 500 on whichever shape it
    was not built from, or duplicate every fetcher's dict-building logic here
    just to keep it in sync -- exactly the "tidy the handler to fit the model"
    the phase rules out. The outer envelope is still fully typed:
    ``total_groups`` counts the feed the page was read from, and ``next_cursor``
    is null on its last page.

    Every photo in a page also carries the caller's ``is_rejected``, ``is_favorite`` and ``is_kept`` (0/1
    ints, SQLite has no boolean) and ``star_rating`` (0-5), from ``user_preferences`` in multi-user mode and the
    ``photos`` columns otherwise (``attach_user_marks``); ``tests/test_burst_culling.py`` pins the wire types.
    """

    groups: list[dict[str, Any]]
    total_groups: int
    per_page: int
    next_cursor: Optional[str]


class CullPlanRequest(BaseModel):
    """The inputs of one auto-cull plan, shared by every surface that reproduces it.

    ``POST /api/culling/auto`` (as the base of its body), ``POST /api/culling/plan`` and the assistant's
    ``auto_cull`` tool build the same plan from these fields, so the digest one of them reports is the digest
    the others recompute. ``highlights_album`` only feeds the digest; a plan confirmed in the tab never adds
    highlights.
    """

    group_by: Literal['all', 'burst', 'similar', 'scene'] = 'all'
    album_id: Optional[int] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    strictness: Optional[int] = Field(None, ge=0, le=100)
    min_keep_per_group: Optional[int] = Field(None, ge=1)
    profile: Optional[str] = None
    trim_brackets: bool = False
    highlights_album: str = ''
    decision_policy: Literal['preserve', 'replace'] = 'preserve'
    keep_paths: list[str] = Field(default_factory=list, max_length=1000)
    remove_paths: list[str] = Field(default_factory=list, max_length=1000)


class CullingPlanResponse(BaseModel):
    """``POST /api/culling/plan``: the plan as culling groups.

    ``groups`` stays loosely typed like ``CullingGroupsResponse`` (the rows are the feed's group dicts); each
    one adds ``plan: {number, keep_paths, group_reason}`` and its photos are listed keepers first, then rejects.
    ``total_groups`` counts the whole plan; ``truncated`` says ``groups`` stopped at the group or photo cap, and
    ``oversize_groups`` counts groups left out for exceeding the confirm route's per-group photo cap.
    """

    groups: list[dict[str, Any]]
    total_groups: int
    plan_digest: str
    truncated: bool
    oversize_groups: int


class CullProfile(BaseModel):
    id: str
    label_key: str
    strictness: Optional[Union[int, float]] = None
    eyes_closed_max: Optional[float] = None
    poor_expression_min: Optional[float] = None
    keep_min_per_group: Optional[int] = None
    similarity_threshold: Optional[Union[int, float]] = None


class CullProfilesResponse(BaseModel):
    """``GET /api/culling/profiles``."""

    profiles: list[CullProfile]
    default: str


class ShootTypeEvidence(BaseModel):
    """Per-genre photo counts behind a shoot-type suggestion.

    The genre keys mirror ``_SUGGEST_CATEGORIES`` -- a fixed set defined in
    code, not user-configurable -- so they are named fields rather than a
    free-form mapping.
    """

    photos: int
    wedding: int = 0
    sports: int = 0
    concert: int = 0
    wildlife: int = 0

    model_config = {'extra': 'allow'}


class SuggestCullProfileResponse(BaseModel):
    """``GET /api/culling/suggest_profile``."""

    profile: Optional[str] = None
    confidence: float
    evidence: ShootTypeEvidence


class AutoCullGroupReason(BaseModel):
    """A group's reason as a translatable key plus its params."""

    key: str
    params: dict[str, Union[str, int, float]] = {}


class AutoCullCullReason(BaseModel):
    """Why a rejected photo ranks below its group's best (the ``culling.reason.*`` key)."""

    key: str
    value: Optional[float] = None


class AutoCullPreviewItem(BaseModel):
    number: int
    group_id: int
    type: str
    keep_paths: list[str]
    reject_paths: list[str]
    best_path: str
    existing_labels_count: int = 0
    kind: Optional[str] = None
    group_reason: Optional[AutoCullGroupReason] = None
    reasons: dict[str, AutoCullCullReason] = {}


class AutoCullEffectiveOverrides(BaseModel):
    keep: int
    remove: int


class AutoCullExistingLabels(BaseModel):
    path: str
    star_rating: int
    is_favorite: bool
    is_rejected: bool
    is_kept: bool
    proposed: Literal['keep', 'reject', 'unchanged']


class AutoCullResponse(BaseModel):
    """``POST /api/culling/auto``."""

    groups_processed: int
    kept: int
    rejected: int
    highlights_added: int
    dry_run: bool
    preview: list[AutoCullPreviewItem]
    next_cursor: Optional[int] = None
    plan_digest: str
    decision_state_digest: str
    existing_labels: list[AutoCullExistingLabels] = []
    existing_labels_count: int = 0
    existing_labels_truncated: bool = False
    preserved_labels_count: int = 0
    ignored_overrides: list[str] = []
    skipped_user_changed: list[str] = []
    skipped_user_changed_count: int = 0
    skipped_user_changed_groups: int = 0
    state_guard: Optional[Literal['unavailable']] = None
    scope_dependent_kinds: list[str] = []
    rejected_paths: Optional[list[str]] = Field(
        default=None,
        description="Present on an apply only: the photos it rejected; absent (not null) above 200 photos, empty when it rejected none. Feeds \"Show photos\".")
    effective_overrides: Optional[AutoCullEffectiveOverrides] = Field(
        default=None,
        description="Present when keep/remove overrides were sent: how many marks moved a photo away from its "
                    "planned side (a mark restating the plan is not counted).")


class KeeperHint(BaseModel):
    """One entry of ``POST /api/photos/keeper_hints``'s ``{path: hint}`` map."""

    has_better: bool
    best_path: Optional[str] = None
    keeper_prob: float


class PersonFace(BaseModel):
    """A face row as ``GET /api/person/{person_id}/faces`` emits it."""

    id: int
    photo_path: str
    face_index: int
    bbox_x1: Optional[int] = None
    bbox_y1: Optional[int] = None
    bbox_x2: Optional[int] = None
    bbox_y2: Optional[int] = None


class PersonFacesResponse(BaseModel):
    faces: list[PersonFace]


class PossibleFace(BaseModel):
    """One face that looks like the person, with its current owner (if any)."""

    face_id: int
    photo_path: str
    person_id: Optional[int] = None
    person_name: Optional[str] = None
    owner: Literal["ungrouped", "unnamed_group", "named"] = Field(
        description="In no group, in a group nobody has named, or in a named person.")
    similarity: float
    distance: float


class PossibleFaceCounts(BaseModel):
    """Scanned faces at or above ``min_similarity`` per owner class, whatever ``owners`` says."""

    ungrouped: int
    unnamed_group: int
    named: int


class SimilarGroup(BaseModel):
    """Another person whose centroid looks like this person's."""

    person_id: int
    name: Optional[str] = Field(default=None, description="Null for a group nobody has named.")
    face_count: int
    similarity: float


class PossibleFacesResponse(BaseModel):
    faces: list[PossibleFace]
    counts: PossibleFaceCounts
    best_similarity: Optional[float] = Field(
        description="Highest similarity among every scanned face, below the threshold included; "
                    "null when nothing was scanned.")
    similar_groups: list[SimilarGroup] = Field(
        description="Up to 10 visible, non-hidden persons of the same embedding model whose "
                    "centroid is at least min_similarity alike, best first.")
    faces_scanned: int = Field(
        description="Rows actually scored against the centroid (after the embedding-dimension check).")
    candidates: int = Field(
        description="Index count of faces in scope that the caller can see, before the embedding-dimension check.")


class FaceReviewSuggestion(BaseModel):
    person_id: int
    name: str
    similarity: float = Field(description="Cosine similarity, not an identity probability.")


class FaceReviewItem(BaseModel):
    face_id: int
    photo_path: str
    identity_token: str = Field(description="Opaque face geometry/embedding precondition for captured assignment.")
    suggestions: list[FaceReviewSuggestion]
    embedding_state: Literal['ready', 'unavailable', 'incompatible']


class FaceReviewResponse(BaseModel):
    faces: list[FaceReviewItem]
    total_unassigned: int = Field(description="All visible faces without any person assignment, not unnamed clusters.")
    next_after_id: int | None
    model: str
    compared_people: int
    suggestions_requested: bool


class FaceReviewFeedbackRequest(BaseModel):
    face_id: int = Field(ge=1, le=9007199254740991)
    person_id: int = Field(ge=1, le=9007199254740991)
    identity_token: str = Field(pattern=r'^[a-f0-9]{64}$')
    expected_person_name: str = Field(min_length=1, max_length=1000)


class FaceReviewUndoRequest(FaceReviewFeedbackRequest):
    receipt_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class FaceReviewFeedbackResponse(BaseModel):
    receipt_id: str
    rejected: bool


class PhotoFace(BaseModel):
    """A face row as ``GET /api/photo/faces`` emits it, with its assignment."""

    id: int
    face_index: int
    bbox_x1: Optional[int] = None
    bbox_y1: Optional[int] = None
    bbox_x2: Optional[int] = None
    bbox_y2: Optional[int] = None
    person_id: Optional[int] = None
    person_name: Optional[str] = None
    box: Optional[list[float]] = Field(
        default=None,
        description="[x1, y1, x2, y2] normalised to the frame (0..1); null when the stored "
                    "dimensions cannot be trusted for this face.")


class PhotoFacesResponse(BaseModel):
    faces: list[PhotoFace]


class PersonFaceBoxesResponse(BaseModel):
    """``POST /api/person/{person_id}/face_boxes``.

    Keyed by photo path. A path the caller cannot see, an unknown path, and a
    photo where none of the person's faces has a trustworthy box are all absent
    alike, so the map is no existence oracle.
    """

    boxes: dict[str, list[list[float]]] = Field(
        description="Photo path -> the person's faces in it, each [x1, y1, x2, y2] "
                    "normalised to the frame (0..1).")


class UnassignFaceResponse(BaseModel):
    """``POST /api/face/{face_id}/unassign``."""

    success: bool
    face_id: int
    person_id: Optional[int] = Field(
        default=None, description="The person the face was detached from; null when it had none.")


class FaceOwner(BaseModel):
    person_id: Optional[int] = Field(default=None, description="The person the face belonged to; null when it had none.")
    person_name: Optional[str] = Field(default=None, description="That person's name; null when it had none.")


class UnassignedFace(FaceOwner):
    face_id: int
    outcome: Literal['unassigned', 'already', 'last_face', 'not_found'] = Field(
        description="`already`: it had no person. `last_face`: kept, with `refuse_last_face`.")


class UnassignFacesResponse(BaseModel):
    """``POST /api/faces/unassign``."""

    affected: int = Field(description="How many faces were detached.")
    results: list[UnassignedFace]
    deleted_persons: list[FaceOwner] = Field(description="The persons left with no face, deleted by this call.")


class ToggleFavoriteResponse(BaseModel):
    """``POST /api/photo/toggle_favorite``.

    The handler computes real Python booleans (``new_value == 1``), never the
    photo row's raw 0/1 -- this is not the ``Photo`` model's flag convention.
    """

    success: bool
    is_favorite: bool
    is_rejected: Optional[bool] = None


class ToggleRejectedResponse(BaseModel):
    """``POST /api/photo/toggle_rejected``. Same real-boolean convention as
    ``ToggleFavoriteResponse``; ``star_rating`` is a real int the handler
    resets to 0 on rejection, not a photo-row passthrough.
    """

    success: bool
    is_rejected: bool
    is_kept: Optional[bool] = None
    star_rating: Optional[int] = None
    is_favorite: Optional[bool] = None


class PersonListEntry(BaseModel):
    id: int
    name: Optional[str] = None
    representative_face_id: Optional[int] = None
    face_count: Optional[int] = None
    is_hidden: int
    face_thumbnail: int
    rep_quality: float
    faces_digest: Optional[str] = Field(
        default=None, description="Only with `person_id`: changes whenever the person's set of faces does.")


class PersonsListResponse(BaseModel):
    """``GET /api/persons``."""

    persons: list[PersonListEntry]
    total: int
    sort: str


class PersonNeedsNamingEntry(BaseModel):
    id: int
    name: Optional[str] = None
    representative_face_id: Optional[int] = None
    face_count: Optional[int] = None
    face_thumbnail: int


class SameNamePerson(BaseModel):
    id: int
    name: str
    face_count: int


class CreatePersonResponse(BaseModel):
    """``POST /api/persons``."""

    id: int
    name: str
    face_count: int
    same_name_persons: list[SameNamePerson] = Field(
        description="Other visible, non-hidden persons with the same name, as on rename.")


class RenamePersonResponse(BaseModel):
    """``POST /api/persons/{person_id}/rename``."""

    success: bool
    name: str
    face_count: int = Field(description="The renamed person's own stored face count.")
    same_name_persons: list[SameNamePerson] = Field(
        description="Other visible, non-hidden persons with the same name ignoring case "
                    "and surrounding spaces, largest first. Nothing is merged.")


class PersonsNeedsNamingResponse(BaseModel):
    """``GET /api/persons/needs_naming``."""

    persons: list[PersonNeedsNamingEntry]
    min_faces: int
    total: int
