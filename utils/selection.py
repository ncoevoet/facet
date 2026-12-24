"""
Best-of-group lead selection (Topic 4 step 6).

Burst and duplicate groups historically picked the lead purely by max(aggregate).
That ignores which frame actually has open eyes / a composed expression / sharper
faces — the things that decide "which of these near-identical shots is the keeper".

``composite_lead_score`` keeps ``aggregate`` as the dominant term and adds a small,
bounded tie-break that nudges selection toward open eyes, a composed expression,
and sharper faces. The tie-break magnitude is small enough that a meaningful
aggregate gap is never overridden — it only decides near-ties (e.g. two burst
frames with equal aggregate where one is mid-blink).

For photos with no faces, the eyes/expression terms are absent (NULL), so the
score degrades to aggregate plus the sharpness nudge.
"""

from utils.detection import DEFAULT_PHOTO_THUMBNAIL_SIZE

# Tie-break weights, centered on a neutral 5.0 so a score equals aggregate when
# the secondary signals are neutral/absent. Bounded swings:
#   eyes:        +/-0.15   (5pts * 0.03)
#   expression:  +/-0.075  (5pts * 0.015)
#   sharpness:   +/-0.05   (5pts * 0.01)
# => a blink (eyes ~1) loses ~0.27 to an open-eyes frame (eyes ~10) of equal aggregate.
_EYES_W = 0.03
_EXPR_W = 0.015
_SHARP_W = 0.01
_LEARNED_W = 0.05   # personal-ranker nudge (Topic 4 step 7); inert when learned_score absent
_NEUTRAL = 5.0


def composite_lead_score(photo):
    """Composite best-of score: aggregate (dominant) + bounded tie-break terms.

    ``photo`` is a mapping with optional keys: aggregate, face_count,
    eyes_open_score, expression_score, tech_sharpness, learned_score.

    The optional ``learned_score`` (personal-ranker output, Topic 4 step 7) only
    contributes when present and non-None — when no learned_scores rows exist it
    is simply absent, so selection is identical to the eyes/expression behavior.
    """
    score = float(photo.get('aggregate') or 0.0)
    face_count = photo.get('face_count') or 0

    if face_count and face_count > 0:
        eyes = photo.get('eyes_open_score')
        expr = photo.get('expression_score')
        if eyes is not None:
            score += (float(eyes) - _NEUTRAL) * _EYES_W
        if expr is not None:
            score += (float(expr) - _NEUTRAL) * _EXPR_W

    sharp = photo.get('tech_sharpness')
    if sharp is not None:
        score += (float(sharp) - _NEUTRAL) * _SHARP_W

    learned = photo.get('learned_score')
    if learned is not None:
        score += (float(learned) - _NEUTRAL) * _LEARNED_W

    return score


# The ``photos`` columns that score a lead, as a SELECT list. The burst and duplicate passes read them
# for the whole library through ``idx_post_scan``, which holds none of the decisions below.
LEAD_SCORE_COLUMNS_SQL = (
    "aggregate, face_count, eyes_open_score, expression_score, tech_sharpness, "
    "duplicate_group_id, is_duplicate_lead, "
    "(SELECT ls.learned_score FROM learned_scores ls "
    " WHERE ls.photo_path = photos.path AND ls.user_id IS NULL "
    " AND ls.category IS NULL) AS learned_score"
)

# The decisions stored for the photo that the file is joined to. Each goes before what its owner decided about the files.
_JOINED_SQL = (
    "logical_asset_members m JOIN logical_review_fields d ON d.asset_id = m.asset_id AND d.field = 'decision' "
    "WHERE m.photo_path = photos.path"
)

_IS_JOINED_SQL = "EXISTS (SELECT 1 FROM logical_asset_members m WHERE m.photo_path = photos.path)"

# The file a joined photo took its review from: its marks count for all files of the photo.
_SEED_SQL = (
    "(SELECT s.photo_path FROM logical_asset_members m JOIN logical_review_seeds s ON s.asset_id = m.asset_id "
    "WHERE m.photo_path = photos.path)"
)


def _by_the_user_sql(decision, mark):
    """Whether the user of a viewer without accounts made this decision: ``mark`` reads it from a photo row."""
    return (
        f"CASE WHEN {_IS_JOINED_SQL} THEN COALESCE((SELECT d.value = {decision} FROM {_JOINED_SQL} AND d.owner = ''), "
        f"(SELECT {mark} FROM photos f WHERE f.path = {_SEED_SQL}), 0) ELSE {mark} END"
    )


def decisions_sql(accounts):
    """The ``kept`` and ``rejected`` columns of a SELECT from ``photos``: what goes before the score of a photo.

    ``accounts`` are the names of the user accounts, if there are any. Then a photo is kept when one of them kept it,
    and never rejected: a rejection hides it from its account only. Decisions made without accounts do not count then,
    nor the other way round. The frames of a bracket or panorama are kept together, not chosen, so they are never
    ``kept`` here.
    """
    if accounts:
        # As hex, because a name may hold a quote, or a brace that ``select_in_chunks`` would fill in.
        names = ", ".join(f"CAST(x'{name.encode().hex()}' AS TEXT)" for name in accounts)
        kept = (
            f"EXISTS (SELECT 1 FROM {_JOINED_SQL} AND d.value = 1 AND d.owner IN ({names})) "
            "OR EXISTS (SELECT 1 FROM user_preferences k WHERE k.is_kept = 1 AND k.is_rejected IS NOT 1 "
            f"AND k.user_id IN ({names}) AND k.photo_path = CASE WHEN {_IS_JOINED_SQL} THEN {_SEED_SQL} ELSE photos.path END "
            f"AND NOT EXISTS (SELECT 1 FROM {_JOINED_SQL} AND d.owner = k.user_id))"
        )
        rejected = "0"
    else:
        kept = _by_the_user_sql(1, "is_kept = 1 AND is_rejected IS NOT 1")
        rejected = _by_the_user_sql(2, "is_rejected = 1")
    return f"(sequence_kind IS NULL AND ({kept})) AS kept, {rejected} AS rejected"


def maybe_decided_sql(accounts):
    """A condition that leaves out photos for which both columns of ``decisions_sql`` are false, most of a library.

    The ``+`` keeps SQLite from looking up the photos one by one instead of reading an index.
    """
    marked = "+path IN (SELECT photo_path FROM user_preferences WHERE is_kept = 1)" if accounts \
        else "is_kept = 1 OR is_rejected = 1"
    return f"({marked} OR +path IN (SELECT photo_path FROM logical_asset_members))"


def lead_columns_sql(accounts):
    """Everything ``pick_burst_leads`` reads, for a viewer with these ``accounts`` or none."""
    return f"{LEAD_SCORE_COLUMNS_SQL}, burst_reviewed, {decisions_sql(accounts)}"


def pick_lead(photos):
    """Return the lead photo (dict) of a group by composite_lead_score, or None."""
    if not photos:
        return None
    return max(photos, key=composite_lead_score)


def _may_lead(photos):
    """The kept photos, else those that are not rejected, else all.

    The gallery hides rejected photos and the other frames of a group, so a rejected lead hides the whole group.
    """
    return ([p for p in photos if p.get('kept')] or [p for p in photos if not p.get('rejected')] or photos)


def pick_burst_leads(photos):
    """All photos kept in a burst that was culled, else the one ``pick_burst_lead`` chooses."""
    return [p for p in photos if p.get('kept') and p.get('burst_reviewed')] or [pick_burst_lead(photos)]


def pick_burst_lead(photos):
    """``pick_lead``, or the lead of its duplicate group when that one hides it and is in ``photos`` too.

    The gallery hides both the other frames of a burst and the other copies of a photo, so with
    two different leads it would show neither. Only photos that ``_may_lead`` allows are considered.
    """
    photos = _may_lead(photos)
    lead = pick_lead(photos)
    if lead and lead.get('duplicate_group_id') is not None and lead.get('is_duplicate_lead') == 0:
        return next((p for p in photos if p.get('is_duplicate_lead') == 1
                     and p.get('duplicate_group_id') == lead['duplicate_group_id']), lead)
    return lead


# A smaller copy of a photo often scores higher than its original (it looks sharper), so it
# may not stand for the group. A RAW and its JPEG differ by a few percent and both may.
_FULL_SIZE_SHARE = 0.9


def _known_pixels(photo):
    """The pixels of ``photo``, 0 when unknown: many older rows hold the size of the thumbnail instead."""
    width, height = photo.get('image_width') or 0, photo.get('image_height') or 0
    return width * height if max(width, height) > DEFAULT_PHOTO_THUMBNAIL_SIZE else 0


def pick_duplicate_lead(photos):
    """``pick_lead`` among the members with at least 90 % of the pixels of the largest that ``_may_lead`` allows.

    Needs ``image_width`` and ``image_height`` besides ``lead_columns_sql``.
    A member of unknown size counts as full size.
    """
    photos = _may_lead(photos)
    pixels = [_known_pixels(p) for p in photos]
    smallest = _FULL_SIZE_SHARE * max(pixels, default=0)
    return pick_lead([p for p, size in zip(photos, pixels) if not size or size >= smallest])
