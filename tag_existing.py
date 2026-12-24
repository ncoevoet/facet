#!/usr/bin/env python3
"""
Script to add tags to existing photos using stored CLIP embeddings.
This is much faster than rescanning as it doesn't require GPU inference.
"""

import argparse
from contextlib import closing
import logging
import sqlite3

logger = logging.getLogger("facet.tag_existing")

from config.category_filter import SORTED_VISION_TAGS
from models.tagger import CLIPTagger, build_vision_tag_sorter
from processing.routing import TAGGING_MODELS
from utils import tags_to_string, get_tag_params
from db.connection import get_connection
from db.tags import migrate_tags_to_lookup, write_photo_tags

# The ONE definition of "a photo the auto-tag step would tag": it has a stored
# embedding and no tags yet. The tagging query, the CLI's pending count and the
# scan's pre-flight `count_untagged` all interpolate this constant, so the scan
# can never skip a photo the query would have tagged.
UNTAGGED_PREDICATE = "clip_embedding IS NOT NULL AND (tags IS NULL OR tags = '')"
# Tags without a recorded ranking: a vision model wrote them and nothing sorted them. Tags that
# SigLIP 2 chose before 1.34 look the same, nothing in the database tells the two apart. `+` keeps
# the query on the index that holds both columns, instead of reading every tagged photo.
UNSORTED_PREDICATE = "tag_model IS NULL AND +tags != ''"
_TAG_BATCH_SIZE = 500


def count_untagged(db_path):
    """Number of photos `tag_untagged_photos` (non-force) would consider."""
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(
            f"SELECT COUNT(*) FROM photos WHERE {UNTAGGED_PREDICATE}"
        ).fetchone()[0]


def tagging_enabled(config):
    """Whether `tagging.enabled` allows the auto-tag step (default on)."""
    return bool(config.get_tagging_settings().get('enabled', True))


def _pages(conn, columns, listed, predicate, params=()):
    """``columns`` of the photos matching ``predicate``, in pages of up to ``_TAG_BATCH_SIZE``.

    The rowids matching ``listed`` are listed once, then fetched in pages. A rowid
    range plus the predicate is planned on idx_tags with a sort, so each page would
    re-read every remaining row: quadratic overall. Each page checks the predicate
    again.
    """
    rowids = sorted(r[0] for r in conn.execute(f"SELECT rowid FROM photos{listed}"))
    for offset in range(0, len(rowids), _TAG_BATCH_SIZE):
        page = rowids[offset:offset + _TAG_BATCH_SIZE]
        yield conn.execute(
            f"SELECT {columns} FROM photos "
            f"WHERE rowid IN ({','.join('?' * len(page))}) AND {predicate} ORDER BY rowid",
            [*page, *params],
        ).fetchall()


def sort_stored_vision_tags(db_path, config):
    """Sort the tags a vision model wrote before the scan sorted them, from the stored vectors.

    Only for a profile that tags with a vision model and embeds with SigLIP 2. A photo with a
    vector of another model keeps its tags, and no model is loaded when there is nothing to do.

    Returns:
        Number of photos sorted
    """
    clip_config = config.get_clip_config()
    if (clip_config.get('backend') != 'transformers'
            or config.get_model_for_task('tagging') not in TAGGING_MODELS):
        return 0
    sorter = None
    sorted_count = 0
    with get_connection(db_path) as conn:
        for rows in _pages(conn, "path, tags, clip_embedding", f" WHERE {UNSORTED_PREDICATE}",
                           f"{UNSORTED_PREDICATE} AND length(clip_embedding) = ?",
                           [clip_config['embedding_dim'] * 4]):  # float32
            if not rows:
                continue
            if sorter is None:
                from models.model_manager import ModelManager
                sorter = build_vision_tag_sorter(config, ModelManager(config))
                if sorter is None:
                    break
            ranked = [(row['path'], *sorter.sort(row['tags'], row['clip_embedding'])) for row in rows]
            ranked = [(path, tags) for path, tags, tag_model in ranked if tag_model == SORTED_VISION_TAGS]
            write_photo_tags(conn, ranked, SORTED_VISION_TAGS)
            conn.commit()
            sorted_count += len(ranked)
    return sorted_count


def tag_untagged_photos(db_path, tagger, threshold=0.22, max_tags=5, verbose=False, force=False):
    """
    Tag photos that have CLIP embeddings but no tags.

    Args:
        db_path: Path to the SQLite database
        tagger: Initialized CLIPTagger instance
        threshold: Minimum similarity threshold for tags
        max_tags: Maximum tags per image
        verbose: Print each tagged photo
        force: Re-tag all photos, not just untagged ones

    Returns:
        Number of photos tagged
    """
    predicate = "clip_embedding IS NOT NULL" if force else UNTAGGED_PREDICATE
    tagged_count = 0
    with get_connection(db_path) as conn:
        # Force mode lists every rowid from the smallest index, since
        # clip_embedding has none.
        id_filter = "" if force else f" WHERE {UNTAGGED_PREDICATE}"
        for rows in _pages(conn, "path, filename, clip_embedding", id_filter, predicate):
            tagged = []
            for row in rows:
                tag_list = tagger.get_tags_from_embedding(
                    row['clip_embedding'], threshold=threshold, max_tags=max_tags
                )
                if tag_list:
                    tags_str = tags_to_string(tag_list)
                    tagged.append((row['path'], tags_str))
                    if verbose:
                        logger.info("  %s: %s", row['filename'], tags_str)
            del rows

            # Inference runs outside the write transaction. Commit the tags and
            # their lookup entries together before reading the next page.
            write_photo_tags(conn, tagged, tagger.model_name)
            conn.commit()
            tagged_count += len(tagged)

    skipped = getattr(tagger, 'skipped_dim_mismatch', 0)
    if skipped:
        logger.warning(
            "%d photo(s) skipped: their stored embedding does not match this "
            "tagger's text tower. They stay untagged until re-embedded.", skipped)
    return tagged_count


def run_tagging(db_path, tagger, config):
    """
    Run tagging using settings from config.

    Args:
        db_path: Path to SQLite database
        tagger: Initialized CLIPTagger instance
        config: ScoringConfig instance

    Returns:
        Number of photos tagged, or None if disabled
    """
    if not tagging_enabled(config):
        return None

    threshold, max_tags = get_tag_params(config)

    return tag_untagged_photos(db_path, tagger, threshold, max_tags)


def build_clip_tagger(config, device=None):
    """Load the active profile's text encoder and return a ready CLIPTagger.

    The model identity (name + backend) is resolved from the profile via
    ``config.get_clip_config()`` so the tag-vocabulary text is encoded by the
    same model that produced the stored image embeddings. Shared by the
    standalone re-tagging CLI and the scan's finalization auto-tag step.
    """
    clip_cfg = config.get_clip_config()
    clip_model_name = clip_cfg.get('model_name', 'ViT-L-14')
    clip_backend = clip_cfg.get('backend', 'open_clip')

    if device is None:
        from utils.device import get_device
        device = get_device()

    if clip_backend == 'transformers':
        # fp16 on CUDA, fp32 elsewhere; the helper also moves to device + eval().
        from utils.siglip import load_siglip_text_encoder
        model = load_siglip_text_encoder(clip_model_name, device)
    else:
        import open_clip
        clip_pretrained = clip_cfg.get('pretrained', 'laion2b_s32b_b82k')
        model, _, _ = open_clip.create_model_and_transforms(
            clip_model_name, pretrained=clip_pretrained)
        model = model.to(device).eval()

    return CLIPTagger(model, device, config=config,
                      model_name=clip_model_name, backend=clip_backend)


def resolve_scan_tagger(scorer):
    """Pick the tagger for a scan's finalization auto-tag step.

    Single-pass scans keep the embedding model resident on ``scorer.tagger``.
    Multi-pass scans load/release the embedding model per pass, leaving
    ``scorer.tagger`` and ``scorer.model`` as ``None`` — so the profile's
    CLIP/SigLIP model must be reloaded to encode the tag vocabulary. (Building a
    tagger from ``scorer.model is None`` silently yields zero tags.)
    """
    if scorer.tagger:
        return scorer.tagger
    return build_clip_tagger(scorer.config, device=getattr(scorer, 'device', None))


def main():
    from utils.cli_logging import configure_cli_logging
    configure_cli_logging()

    parser = argparse.ArgumentParser(description='Tag existing photos using stored CLIP embeddings')
    parser.add_argument('--db', default='photo_scores_pro.db', help='Database path')
    parser.add_argument('--config', default=None, help='Config file path')
    parser.add_argument('--threshold', type=float, default=None, help='Override similarity threshold')
    parser.add_argument('--max-tags', type=int, default=None, help='Override max tags per image')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be tagged without saving')
    parser.add_argument('--force', action='store_true', help='Re-tag all photos, not just untagged ones')
    args = parser.parse_args()

    if not args.dry_run:
        from facet import LIBRARY_JOB_TAGGING, hold_library_lock_or_exit
        hold_library_lock_or_exit(args.db, LIBRARY_JOB_TAGGING)

    # Load config
    from config import ScoringConfig
    config = ScoringConfig(args.config)
    config_threshold, config_max_tags = get_tag_params(config)
    threshold = args.threshold or config_threshold
    max_tags = args.max_tags or config_max_tags

    logger.info("Loading CLIP model for tagging...")
    logger.info("  Threshold: %s", threshold)
    logger.info("  Max tags: %s", max_tags)

    # Load CLIP model and tagger
    tagger = build_clip_tagger(config)
    logger.info("Tagger initialized with %d tag categories", len(tagger.tag_vocabulary))

    # Count photos to tag
    predicate = "clip_embedding IS NOT NULL" if args.force else UNTAGGED_PREDICATE
    with closing(sqlite3.connect(args.db)) as conn:
        count = conn.execute(f"SELECT COUNT(*) FROM photos WHERE {predicate}").fetchone()[0]

    mode = "[FORCE] Re-tagging all" if args.force else "Found"
    logger.info("%s %d photos to tag", mode, count)

    if args.dry_run:
        logger.info("[DRY RUN] Would tag up to %d photos", count)
    else:
        tagged = tag_untagged_photos(args.db, tagger, threshold, max_tags, verbose=True, force=args.force)
        logger.info("Tagged %d photos", tagged)

        # Update photo_tags lookup table for fast queries
        if tagged > 0:
            logger.info("Updating photo_tags lookup table...")
            migrate_tags_to_lookup(args.db)


if __name__ == '__main__':
    main()
