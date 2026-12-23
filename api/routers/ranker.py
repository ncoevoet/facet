"""Personal ranker ("My Taste") status — surfaces training confidence + coverage.

Reads the metrics snapshot written by ``optimization.personal_ranker.train_ranker``
to ``stats_cache`` and pairs it with live coverage (how many embedded photos have
a global-scope ``learned_score``). Powers the gallery's "My Taste" confidence
indicator; the model, training and auto-retrain all live elsewhere.
"""

import json
import logging
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import CurrentUser, get_optional_user
from api.database import get_db
from api.models.scan import RankerStatusResponse
from db.embedding_revision import tracked_generation
from db.stats_cache import cache_stats_best_effort
from optimization.personal_ranker import ranker_metrics_key

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ranker"])

# stats_cache row holding the last count of embedded photos and the generation it was made at.
EMBEDDED_COUNT_KEY = "ranker_embedded_count"


def _embedded_photo_count(conn) -> int:
    """How many photos have an embedding, counted again only after one changed.

    The count reads every row of ``photos``. The generation is read before it, so a write landing
    in between stores the count under an outdated generation and the next request counts again.
    """
    generation = tracked_generation(conn)
    if generation is not None:
        row = conn.execute("SELECT value FROM stats_cache WHERE key = ?", (EMBEDDED_COUNT_KEY,)).fetchone()
        try:
            cached = json.loads(row[0]) if row else {}
            if cached.get("generation") == generation:
                return int(cached["count"])
        except (ValueError, TypeError, AttributeError, KeyError):
            logger.debug("Ignoring an unreadable %s cache row", EMBEDDED_COUNT_KEY)
    count = conn.execute("SELECT COUNT(*) FROM photos WHERE clip_embedding IS NOT NULL").fetchone()[0]
    if generation is not None:
        try:
            cache_stats_best_effort(
                conn, [(EMBEDDED_COUNT_KEY, json.dumps({"generation": generation, "count": count}))])
        except sqlite3.OperationalError as ex:
            # A read-only library: the answer is still right, it is only counted every time.
            logger.debug("Could not cache the embedded photo count: %s", ex)
    return count


@router.get("/api/ranker/status", response_model=RankerStatusResponse, response_model_exclude_unset=True)
def api_ranker_status(
    user: Optional[CurrentUser] = Depends(get_optional_user),
    scope: Optional[str] = Query(None, alias="user"),
):
    """Training status for the personal ranker ("My Taste").

    The global pooled scope is deliberately open to any caller; only an explicit
    ``?user=<id>`` scope is gated (403 unless it is the caller's own id or a
    superadmin). Pass ``?user=<id>`` to read a user's per-user snapshot instead. ``coverage`` is the share of embedded photos that
    carry a ``learned_score`` in the requested scope (the sort the gallery
    exposes). The accuracy fields come from the last train's ``stats_cache``
    snapshot and are ``null`` until the ranker has trained at least once,
    and when it had too few choices to measure them.
    """
    scope = scope or None
    if scope is not None and not (user and (user.is_superadmin or scope == user.user_id)):
        raise HTTPException(
            status_code=403, detail="Cannot read another user's ranker status"
        )
    with get_db() as conn:
        row = conn.execute(
            "SELECT value FROM stats_cache WHERE key = ?",
            (ranker_metrics_key(scope, None),),
        ).fetchone()
        if scope is None:
            scored = conn.execute(
                "SELECT COUNT(*) FROM learned_scores WHERE user_id IS NULL AND category IS NULL"
            ).fetchone()[0]
        else:
            scored = conn.execute(
                "SELECT COUNT(*) FROM learned_scores WHERE user_id = ? AND category IS NULL",
                (scope,),
            ).fetchone()[0]
        embedded = _embedded_photo_count(conn)

    coverage = round(scored / embedded, 4) if embedded else 0.0
    metrics = {}
    if row and row[0]:
        try:
            metrics = json.loads(row[0])
        except (ValueError, TypeError):
            metrics = {}

    return {
        'trained': bool(metrics.get('trained')) and scored > 0,
        'gated': bool(metrics.get('gated')),
        'comparison_count': int(metrics.get('comparison_count') or 0),
        'coverage': coverage,
        'scored': scored,
        'embedded': embedded,
        'cv_accuracy': metrics.get('cv_accuracy'),
        'baseline_accuracy': metrics.get('baseline_accuracy'),
        'improvement_pp': metrics.get('improvement_pp'),
        'updated_at': metrics.get('updated_at'),
    }
