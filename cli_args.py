"""Facet CLI argument parser — extracted from facet.py's main() for readability."""

import argparse

from db import DEFAULT_DB_PATH
from processing.xmp_import import SIDECAR_FIELDS

# Refreshing thumbnails is bound by storage round-trips, not by CPU: each file
# is a small read at the far end of whatever mount the library lives on. The
# default is therefore wider than the scan's decode concurrency, which is sized
# as a memory governor for full demosaics, while still bounding the demosaics a
# preview-less RAW falls back to.
DEFAULT_REFRESH_THUMBNAIL_WORKERS = 8

DEFAULT_CHECK_RAW_SAMPLE = 20

DEFAULT_DRY_RUN_COUNT = 10


def validate_face_labels(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """``--face-labels`` only means something for ``--evaluate-models faces-detect``."""
    if args.face_labels and args.evaluate_models != 'faces-detect':
        parser.error('--face-labels requires --evaluate-models faces-detect')


def validate_evaluate_models_positionals(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """``--evaluate-models`` takes no photo paths; a stray one means ``--candidates a b`` was split."""
    if args.evaluate_models and args.photo_paths:
        parser.error(f"unexpected extra argument(s) with --evaluate-models: {' '.join(map(str, args.photo_paths))}; "
                     '--candidates takes ONE comma-separated value (e.g. --candidates a.json,b.json)')


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Facet: AI-powered photo quality assessment',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  python facet.py /path/to/photos              # Score photos (auto multi-pass mode)
  python facet.py /path/to/photos --single-pass  # Force single-pass (all models at once; legacy/8gb profiles)
  python facet.py /path/to/photos --force      # Re-scan already processed files
  python facet.py --recompute-average          # Recalculate scores with current config

Single-Pass Modes:
  python facet.py /path --pass quality         # Run quality scoring pass only
  python facet.py /path --pass tags            # Run tagging pass only
  python facet.py /path --pass composition     # Run SAMP-Net composition pass only
  python facet.py /path --pass faces           # Run face detection pass only

Recompute Operations:
  python facet.py --recompute-tags             # Re-tag photos using configured model
  python facet.py --recompute-composition-cpu  # Rule-based composition; replaces the SAMP-Net scores
  python facet.py --recompute-composition-gpu  # SAMP-Net composition (brings its scores back)

Preview Mode:
  python facet.py /path/to/photos --dry-run              # Preview scoring (default: 10 photos)
  python facet.py /path/to/photos --dry-run --dry-run-count 20

Database:
  python facet.py --compute-recommendations    # Analyze database for scoring recommendations
  python facet.py --compute-recommendations --apply-recommendations
  python facet.py --compute-recommendations --simulate  # Preview projected score changes

Face Recognition:
  python facet.py --extract-faces-gpu-incremental  # Extract faces for new photos only (requires GPU)
  python facet.py --extract-faces-gpu-force        # Re-extract all faces (requires GPU)
  python facet.py --cluster-faces-incremental      # Cluster preserving the existing persons
  python facet.py --cluster-faces-incremental-named  # Cluster preserving only named persons and those with a manually added face
  python facet.py --cluster-faces-force            # Full re-cluster, deletes every person without a manually added face
  python facet.py --refill-face-thumbnails-incremental  # Generate missing thumbnails
  python facet.py --refill-face-thumbnails-force   # Regenerate ALL face thumbnails
  python facet.py --recompute-blinks               # Recompute blink detection
  python facet.py --recompute-burst                # Recompute burst detection
  python facet.py --detect-duplicates              # Detect duplicate photos via pHash

Export:
  python facet.py --export-csv                 # Export to CSV (auto-named with timestamp)
  python facet.py --export-json output.json    # Export to JSON with specific filename

Model Information:
  python facet.py --list-models                # Show available models and requirements

Configuration:
  python facet.py --validate-categories        # Validate category configurations
  python facet.py --config my_config.json /path/to/photos  # Use custom config
        '''
    )

    # Positional arguments
    parser.add_argument('photo_paths', nargs='*', help='Folders to scan for photos')

    # Scanning options
    scan_group = parser.add_argument_group('Scanning options')
    scan_group.add_argument('--force', action='store_true',
                        help='Re-scan already processed files (ignores existing DB entries)')
    scan_group.add_argument('--ai-edit', action='store_true',
                        help='Scan only the given new files: score and caption them, put an imported AI '
                             "edit in its original's burst, leave a photo an add-on made from others on "
                             'its own, and skip the library-wide passes (bursts, sequences, tagging, '
                             'moments, junk). Used by the AI-edit import and link_made_from')
    scan_group.add_argument('--single-pass', action='store_true',
                        help='Force single-pass mode (load all models at once, requires more VRAM). '
                             'Applies to profiles scored with the CLIP+MLP head (legacy, 8gb); '
                             'on 12gb/16gb/24gb it logs a warning and runs multi-pass, except in '
                             'commercial mode (Q-ReAlign scores the aesthetic there)')
    scan_group.add_argument('--pass', type=str, dest='single_pass_name', metavar='NAME',
                        choices=['quality', 'tags', 'composition', 'faces', 'embeddings',
                                 'quality-iaa', 'quality-face', 'quality-liqe', 'saliency'],
                        help='Run specific pass only: quality, tags, composition, faces, embeddings, '
                             'quality-iaa, quality-face, quality-liqe, saliency')
    scan_group.add_argument('--dry-run', action='store_true',
                        help='Preview scans, sidecar imports, moments, junk, silhouette flags or Immich rating sync without changing library data. '
                             'Other writing commands reject --dry-run. '
                             'Outside commercial mode, on 12gb/16gb/24gb the aesthetic column shows n/a '
                             '(TOPIQ runs only in a real scan; commercial mode shows the Q-ReAlign score)')
    scan_group.add_argument('--dry-run-count', type=int, default=DEFAULT_DRY_RUN_COUNT,
                        help=f'Number of sample photos to score in scan dry-run mode (default: '
                             f'{DEFAULT_DRY_RUN_COUNT}, requires --dry-run; does not limit sidecar-import preview)')
    scan_group.add_argument('--resume', action='store_true',
                        help='Resume an interrupted/failed scan run (without paths, use the latest run '
                             'with reusable directories; with --force, skip files already re-scored since '
                             'that run started, or with --pass only the photos it added)')
    from processing.scan_retry import retry_scope
    scan_group.add_argument('--retry-failed', nargs='?', const='last', type=retry_scope, metavar='last|all|RUN_ID',
                        help='Re-process failed files from the last run, all runs, or an exact run ID; '
                             'then run the normal library-wide finalization')
    scan_group.add_argument('--retry-plan', type=str, metavar='PATH',
                        help='Process a captured failed-file manifest without library-wide finalization; '
                             'requires --retry-plan-sha256 and cannot combine with other commands')
    scan_group.add_argument('--retry-plan-sha256', type=str, metavar='SHA256',
                        help='Expected SHA-256 of the private captured retry manifest')
    scan_group.add_argument('--force-since', type=str, metavar='YYYY-MM-DD',
                        help='Like --force, but only re-process photos last scanned before this date')
    scan_group.add_argument('--watch', action='store_true',
                        help='Stay running and re-scan whenever new photos appear in the given '
                             'directories (noticed at once with the optional watchdog package, '
                             'otherwise at the next --watch-poll)')
    scan_group.add_argument('--watch-debounce', type=int, default=30, metavar='SECONDS',
                        help='Quiet period before a watch-mode scan fires (default: 30)')
    scan_group.add_argument('--watch-poll', type=int, default=600, metavar='SECONDS',
                        help='How often watch mode also lists the directories for new photos, because '
                             'network drives do not report what another machine writes '
                             '(default: 600; 0 = never, which requires the watchdog package)')
    scan_group.add_argument('--force-low-space', action='store_true',
                        help='Proceed with a scan even when the volume looks too small for '
                             'the thumbnails/embeddings it will write (overrides the guard)')

    # Database operations
    db_group = parser.add_argument_group('Database operations')
    db_group.add_argument('--recompute-average', action='store_true',
                        help='Update scores based on current config (uses stored embeddings)')
    db_group.add_argument('--recompute-category', type=str, metavar='CATEGORY',
                        help='Recompute aggregate scores for a single category only')
    db_group.add_argument('--detect-duplicates', action='store_true',
                        help='Detect duplicate photos using pHash comparison')
    db_group.add_argument('--detect-sequences', action='store_true',
                        help='Detect deliberate multi-frame sets: exposure brackets from stored '
                             'EXIF, then panoramas from thumbnail geometry (whole library)')
    db_group.add_argument('--detect-panoramas', action='store_true',
                        help='Detect panorama sets by matching stored thumbnails geometrically. '
                             'Runs the bracket pass first, as --detect-sequences does: an HDR '
                             'panorama is bracketed at every position, so the two must stay in step')
    db_group.add_argument('--sweep-dedup-thresholds', nargs='?', const='', metavar='LABELS_JSON',
                        help='Evaluate near-dup cosine thresholds. With a labels JSON, prints a '
                             'precision/recall table; without, prints the candidate-cosine distribution.')
    db_group.add_argument('--recompute-embeddings', action='store_true',
                        help='Recompute CLIP/SigLIP embeddings for all photos (required after model switch)')
    db_group.add_argument('--tag-untagged', action='store_true',
                        help='Tag only photos that have no tags yet, from stored embeddings '
                             '(no image reads). Same work the scan does at the end; use it to '
                             'fill gaps without re-tagging what is already labelled. On the '
                             '12gb/16gb/24gb profiles it also sorts, best first, the tags a '
                             'vision model wrote before Facet sorted them; run '
                             '--recompute-average afterwards to update the categories')
    db_group.add_argument('--recompute-tags', action='store_true',
                        help='Re-tag all photos using configured tagging model')
    db_group.add_argument('--recompute-tags-vlm', action='store_true',
                        help='Re-tag all photos using VLM model (loads images from disk, defaults to qwen3-vl-2b)')
    db_group.add_argument('--detect-moments', action='store_true',
                        help='Label each photo with its narrative moment (zero-shot CLIP + temporal smoothing); skips already-labeled photos')
    db_group.add_argument('--recompute-moments', action='store_true',
                        help='Re-label narrative moments for the whole library (re-smooths the full timeline)')
    db_group.add_argument('--detect-junk', action='store_true',
                        help='Flag non-photo junk (screenshots, documents, receipts, memes, slides) via zero-shot CLIP over stored embeddings; skips already-evaluated photos')
    db_group.add_argument('--recompute-junk', action='store_true',
                        help='Re-evaluate junk_kind for the whole library')
    db_group.add_argument('--limit', type=int, default=None, metavar='N',
                        help='Cap --detect-moments / --recompute-moments to the first N photos (verification / incremental), or the sample size of --evaluate-models faces-detect (photos) / faces-recognize (faces)')
    db_group.add_argument('--discover-moments', action='store_true',
                        help='Propose a library-specific moment vocabulary by clustering the stored '
                             'caption embeddings (writes scoring_config.discovered.json for review; '
                             'never rewrites the active config). Run --detect-moments first to populate caption_embedding.')
    db_group.add_argument('--discover-min-cluster-size', type=int, default=30, metavar='N',
                        help='HDBSCAN granularity for --discover-moments (smaller = more, finer moments; default 30)')
    db_group.add_argument('--refresh-thumbnails', action='store_true',
                        help='Rebuild stored thumbnails for RAW photos: from the camera-embedded '
                             'preview for an ordinary photo, or the uncorrected faithful demosaic '
                             'for a bracketed frame (CPU only, no models, no scoring column '
                             'touched). Bound by storage throughput, so the cost scales with '
                             'library size and link speed. Resumable: re-run it after an '
                             'interrupt to continue.')
    db_group.add_argument('--refresh-thumbnails-workers', type=int, metavar='N',
                        default=DEFAULT_REFRESH_THUMBNAIL_WORKERS,
                        help=f'Parallel reads for --refresh-thumbnails (default '
                             f'{DEFAULT_REFRESH_THUMBNAIL_WORKERS}). The work is storage-bound; '
                             'raise it for a fast network mount, lower it for a slow disk')
    db_group.add_argument('--check-raw-rendering', type=int, nargs='?', metavar='N',
                        const=DEFAULT_CHECK_RAW_SAMPLE, default=None,
                        help=f'Render N sampled RAW photos (default {DEFAULT_CHECK_RAW_SAMPLE}) '
                             'under the pre-fix and current decode settings and print the '
                             'mean-luminance deltas. Read-only — validate settings before a rescan')
    db_group.add_argument('--backfill-focal-35mm', action='store_true',
                        help='Backfill focal_length_35mm from EXIF for photos missing it')
    db_group.add_argument('--backfill-exif-meta', action='store_true',
                        help='Backfill file size, exposure compensation, flash, white balance, '
                             'metering mode, exposure mode, artist and copyright from EXIF for photos not read yet '
                             '(needs exiftool; resumable)')
    db_group.add_argument('--backfill-clipping', action='store_true',
                        help='Derive per-channel clipping percentages from stored histograms. '
                             'Database-only (no image decode) and resumable; photos whose '
                             'histogram predates the RGB format stay unknown')
    db_group.add_argument('--backfill-raw-companions', nargs='?', const=True, default=None,
                        metavar='PATH', dest='backfill_raw_companions',
                        help='Record which JPEG/HEIF photos have a same-stem RAW beside them '
                             '(the "Has RAW companion" gallery filter). Lists each folder once; '
                             'no image decode (optional: limit to photos at or under this folder; '
                             'default: all photos). A scan records it for the folders it walks')
    db_group.add_argument('--recompute-silhouette', action='store_true',
                        help='Re-derive is_silhouette with the face-aware rule (the largest face '
                             'is a dark patch against a brighter surround) from the stored '
                             'thumbnails and face boxes. Database-only (no source image decode) '
                             'and resumable; photos with an unknown face count or no stored '
                             'thumbnail keep their flag; honours --dry-run. Run '
                             '--recompute-average afterwards')
    db_group.add_argument('--repair-int-columns', action='store_true', dest='repair_int_columns',
                        help='Repair INTEGER columns whose stored value is a REAL (e.g. a '
                             'fractional EXIF ISO). Database-only, no image decode')
    db_group.add_argument('--repair-neutral-iqa', action='store_true', dest='repair_neutral_iqa',
                        help='Clear the neutral 5.0 that versions before 1.20 stored in '
                             'aesthetic_iaa, face_quality_iqa and liqe_score for photos a model '
                             'could not score, then run --recompute-iqa to refill them. Does not '
                             'touch the primary aesthetic columns. Database-only, no dry-run')
    db_group.add_argument('--score-topiq', action='store_true',
                        help='Re-score TOPIQ quality (topiq_score) for every photo with a stored '
                             'thumbnail (requires GPU); a photo TOPIQ cannot score keeps its stored value')
    db_group.add_argument('--recompute-iqa', action='store_true',
                        help='Recompute supplementary IQA metrics (TOPIQ IAA, NR-Face, LIQE) from stored thumbnails')
    db_group.add_argument('--detect-text', action='store_true',
                        help='Extract in-image text (signs, documents, posters) into ocr_text via OCR '
                             'over stored thumbnails, then search it from the gallery; skips '
                             'already-evaluated photos. Requires "ocr".enabled in scoring_config.json.')
    db_group.add_argument('--recompute-text', action='store_true',
                        help='Re-run OCR over the whole library (re-reads photos already evaluated by --detect-text)')
    db_group.add_argument('--recompute-colors', action='store_true',
                        help='Extract dominant hue + warm/cool colour temperature from stored thumbnails '
                             '(CPU only, fast) into dominant_hue / color_temp')
    db_group.add_argument('--recompute-form', action='store_true',
                        help='Recompute form facet metrics (symmetry, balance, edge entropy, fractal '
                             'dimension) + Matsuda colour harmony from stored thumbnails (CPU only)')
    db_group.add_argument('--recompute-distortions', action='store_true',
                        help='Zero-shot ExIQA-style distortion attributes from stored CLIP/SigLIP '
                             'embeddings (advisory JSON column + liqe/noise correlation validation report)')
    db_group.add_argument('--recompute-skin-tone', action='store_true',
                        help='Skin-tone naturalness from stored face thumbnails + landmarks '
                             '(cheek CIELAB vs skin locus, CIEDE2000; CPU, no model)')
    db_group.add_argument('--upgrade-db', action='store_true',
                        help='Migrate schema + run the full backfill chain '
                             '(extract-gps, recompute-iqa, recompute-saliency, '
                             'backfill-composition, recompute-face-signals, recompute-blinks, '
                             'recompute-eyes-expression, recompute-burst, detect-sequences, '
                             'recompute-average, detect-duplicates). '
                             'Idempotent — re-runs are safe. '
                             'Does NOT run heavy steps like --generate-captions.')
    db_group.add_argument('--compute-recommendations', action='store_true',
                        help='Analyze database and show scoring recommendations')
    db_group.add_argument('--apply-recommendations', action='store_true',
                        help='Apply scoring recommendations to config, except those that are information only, such as '
                             'the category averages (requires --compute-recommendations)')
    db_group.add_argument('--simulate', action='store_true',
                        help='Preview projected score changes without modifying config (use with --compute-recommendations)')
    db_group.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed statistics (use with --compute-recommendations)')
    db_group.add_argument('--mine-insights', nargs='?', const='stdout', metavar='REPORT.json',
                        help='Data-mining report: label inventory, metric-label correlations, '
                             'category distribution, percentile drift, comparison health '
                             '(optionally writes the full report as JSON)')
    db_group.add_argument('--sync-label-comparisons', action='store_true',
                        help='Rebuild rating-derived comparison pairs (source=rating) from '
                             'star ratings, favorites and rejections')
    db_group.add_argument('--optimize-sources', type=str, metavar='vote,culling,rating',
                        help='Restrict --optimize-weights training data to these comparison '
                             'sources (default: all, with per-source reliability weighting)')
    db_group.add_argument('--optimize-category', type=str, metavar='CATEGORY',
                        help='Category for --optimize-weights: trains only on that category\'s '
                             'comparisons and writes the result into the v4 categories[].weights '
                             'block (default: pool all comparisons and write to the legacy '
                             "'others' block, which the v4 config does not read)")

    # Face recognition
    face_group = parser.add_argument_group('Face recognition')
    face_group.add_argument('--update-faces-job', metavar='JOB_ID',
                        help='Run a captured viewer face-update job with existing assignments protected; no clustering')
    face_group.add_argument('--extract-faces-gpu-incremental', action='store_true',
                        help='Extract faces only for photos not yet processed (requires GPU)')
    face_group.add_argument('--extract-faces-gpu-force', action='store_true',
                        help="Re-extract every photo's faces with the active face model; a photo's faces "
                             "are replaced only after its new detection succeeded. The model is "
                             "InsightFace, or the permissive YuNet+SFace pipeline in commercial mode; "
                             "named persons are carried over")
    face_group.add_argument('--cluster-faces-incremental', action='store_true',
                        help='Run HDBSCAN clustering preserving the existing persons')
    face_group.add_argument('--cluster-faces-incremental-named', action='store_true',
                        help='Run HDBSCAN clustering preserving only named persons and those with a manually '
                             'added face')
    face_group.add_argument('--cluster-faces-force', action='store_true',
                        help='Full re-clustering, deleting the existing persons including named ones '
                             '(manually added faces and their persons stay)')
    face_group.add_argument('--refill-face-thumbnails-incremental', action='store_true',
                        help='Generate thumbnails only for faces missing them')
    face_group.add_argument('--refill-face-thumbnails-force', action='store_true',
                        help='Regenerate ALL face thumbnails from original images')
    face_group.add_argument('--recompute-blinks', action='store_true',
                        help='Recompute blink detection using stored landmarks (CPU only, fast)')
    face_group.add_argument('--recompute-eyes-expression', action='store_true',
                        help='Recompute the photo-level eyes-open score (main faces) and expression score '
                             'from the stored faces (CPU only, fast)')
    face_group.add_argument('--recompute-face-signals', action='store_true',
                        help='Backfill per-face eyes-open and smile scores from stored landmarks for '
                             'faces still missing them (CPU only, fast); add --force to rewrite every '
                             'face from geometry, overwriting stored MediaPipe blendshape values')
    face_group.add_argument('--recompute-burst', action='store_true',
                        help='Recompute burst detection groups')
    face_group.add_argument('--suggest-person-merges', action='store_true',
                        help='Analyze persons and suggest potential merges based on centroid similarity')
    face_group.add_argument('--merge-threshold', type=float, default=None,
                        help='Similarity threshold for merge suggestions (default: the active '
                             "embedding model's face_clustering.thresholds_by_model merge_threshold)")

    # Thumbnail management
    thumb_group = parser.add_argument_group('Thumbnail management')
    thumb_group.add_argument('--fix-thumbnail-rotation', action='store_true',
                        help='Fix rotation of existing thumbnails using EXIF orientation data')

    # Composition analysis
    comp_group = parser.add_argument_group('Composition analysis')
    comp_group.add_argument('--recompute-composition-cpu', action='store_true',
                        help='Recompute composition, leading lines and power points of every photo with '
                             'simple rules on the stored thumbnails (CPU only). Replaces the SAMP-Net '
                             "scores and follows people's ratings less well; on libraries scored with "
                             'SAMP-Net use --recompute-composition-gpu')
    comp_group.add_argument('--recompute-composition-gpu', action='store_true',
                        help='Recompute the composition score and pattern of every photo with SAMP-Net '
                             'from the stored thumbnails (faster on a GPU, works without)')
    comp_group.add_argument('--backfill-composition', action='store_true',
                        help='Fill missing composition values from the stored thumbnails and clear old '
                             'power-point placeholders; measured values are kept (part of --upgrade-db)')
    comp_group.add_argument('--recompute-saliency', action='store_true',
                        help='Recompute subject saliency metrics using BiRefNet from stored thumbnails '
                             '(requires GPU; skips photos that already have subject_bbox unless --force)')

    # Weight optimization
    weight_group = parser.add_argument_group('Weight optimization')
    weight_group.add_argument('--comparison-stats', action='store_true',
                        help='Show pairwise comparison statistics')
    weight_group.add_argument('--optimize-weights', action='store_true',
                        help='Optimize and save scoring weights based on pairwise comparisons '
                             '(applied only if held-out k-fold accuracy beats current weights)')
    weight_group.add_argument('--optimize-force', action='store_true',
                        help='Apply optimized weights even if the held-out accuracy gate is not met')
    weight_group.add_argument('--auto-tune-categories', action='store_true',
                        help='Superadmin only (pass --user in multi-user mode): report per-category '
                             'comparison-label readiness for auto-tuning the SHARED global weights. '
                             'Stub — reports readiness only; the auto-apply loop is deferred pending labels')
    weight_group.add_argument('--train-ranker', action='store_true',
                        help='Train the personal ranker over [embedding + scores] and write '
                             'learned_scores (gated on held-out k-fold accuracy vs the aggregate '
                             'baseline; use --train-ranker-force to write regardless; pass --user '
                             'in multi-user mode to scope to one user)')
    weight_group.add_argument('--train-ranker-force', action='store_true',
                        help='Write learned_scores even if the ranker accuracy gate is not met')
    weight_group.add_argument('--ranker-category', type=str, metavar='CATEGORY',
                        help='Restrict --train-ranker / --train-keeper to one category (default: pool all)')
    weight_group.add_argument('--train-keeper', action='store_true',
                        help='Train the keeper-ranking head over culling decisions '
                             '(source=culling pairs) and persist it only if it beats the '
                             'auto-cull heuristic on held-out k-fold accuracy; use '
                             '--train-keeper-force to persist regardless; pass --user in '
                             'multi-user mode to scope to one user')
    weight_group.add_argument('--train-keeper-force', action='store_true',
                        help='Persist the keeper head even if its accuracy gate is not met')
    weight_group.add_argument('--report-unreviewed-bursts', action='store_true',
                        help='Report how many burst groups remain unreviewed (read-only)')
    weight_group.add_argument('--eval-iqa-srcc', action='store_true',
                        help='Report Spearman SRCC of each IQA/aesthetic metric vs star ratings (read-only)')
    weight_group.add_argument('--evaluate-models', type=str, default=None, metavar='SLOT',
                        choices=['aesthetic', 'quality', 'faces-detect', 'faces-recognize', 'faces-centroid', 'blink',
                                 'face-quality', 'end-to-end', 'weights'],
                        help='Rank candidate models for a slot by agreement with your pairwise '
                             'picks in the comparisons table (read-only)')
    weight_group.add_argument('--candidates', type=str, default=None, metavar='A,B,...',
                        help='Comma-separated candidates for --evaluate-models '
                             '(stored:<column> or a registered name; for weights, config override JSON files with the '
                             'full categories list, with no default so the files are required; default: all registered, except faces-detect: '
                             'yunet,blazeface, or with --face-labels the insightface/yunet-tiled reference set; '
                             'insightface* variants apply the --config face_detection filters)')
    weight_group.add_argument('--face-labels', type=str, default=None, metavar='PATH',
                        help='Hand-labelled ground truth (python -m optimization.face_labels import) for '
                             '--evaluate-models faces-detect; replaces the stored-faces reference and '
                             'adds the downstream cannot-link check')
    weight_group.add_argument('--eval-out', type=str, default=None, metavar='PATH',
                        help='JSON report path for --evaluate-models '
                             '(default: .facet_cache/eval/<slot>-<timestamp>.json)')

    # Model information
    model_group = parser.add_argument_group('Model information')
    model_group.add_argument('--list-models', action='store_true',
                        help='Show available models and their VRAM requirements')
    model_group.add_argument('--doctor', action='store_true',
                        help='Run diagnostic checks (Python, GPU, dependencies, config)')
    model_group.add_argument('--simulate-gpu', type=str, default=None, metavar='NAME',
                        help='Simulate GPU for --doctor (e.g., "RTX 5070 Ti")')
    model_group.add_argument('--simulate-vram', type=float, default=None, metavar='GB',
                        help='Simulate VRAM in GB for --doctor (e.g., 16)')

    # Export
    export_group = parser.add_argument_group('Export')
    export_group.add_argument('--export-csv', type=str, nargs='?', const='auto',
                        help='Export database to CSV file (optional: specify filename)')
    export_group.add_argument('--export-json', type=str, nargs='?', const='auto',
                        help='Export database to JSON file (optional: specify filename)')
    export_group.add_argument('--export-manifest', type=str, nargs='?', const='all', metavar='PATH',
                        help='Export a compact JSON manifest (path, category, scores, tags, ratings) '
                             'for external tools such as a Lightroom Classic plugin feed (optional: '
                             'limit to a path subtree; default: all photos). Writes facet_manifest.json '
                             'in the current directory, overwriting any previous manifest there. Defaults '
                             'to the global rating columns; pass --user for per-user ratings in multi-user mode')
    export_group.add_argument('--import-sidecars', type=str, nargs='?', const='all', metavar='PATH',
                        help='Import ratings/labels/tags, Facet decisions and manual GPS from XMP sidecars back into the DB '
                             '(optional: limit to a path subtree; default: all photos). Add --dry-run for a read-only '
                             'JSON preview using an existing database')
    export_group.add_argument('--sidecar-naming', choices=('full', 'basename', 'auto'), default=None,
                        help='With --import-sidecars (apply or preview): full (default) reads <image.ext>.xmp or '
                             '<image.ext>.facet.xmp; basename reads <image>.xmp; auto refuses '
                             'both-present naming families. Shared or other-image sidecars are refused')

    export_group.add_argument('--sidecar-fields', type=str, metavar='FIELDS',
                        help='With --import-sidecars (apply or preview): comma-separated '
                             + ','.join(SIDECAR_FIELDS) + ' (default: all)')
    export_group.add_argument('--overwrite-sidecar-review', action='store_true',
                        help='With --import-sidecars (apply or preview): explicitly allow an older packet to replace newer review edits')
    export_group.add_argument('--overwrite-manual-gps', action='store_true',
                        help='With --import-sidecars (apply or preview): replace existing manual GPS, including cleared locations')
    export_group.add_argument('--import-lightroom', type=str, default=None, metavar='FILE',
                        help='Import Lightroom\'s own rating/pick/reject state from a file '
                             'exported by the facet.lrplugin plug-in (Lightroom wins). Requires '
                             '--user in multi-user mode. Reports matched/unmatched/changed counts')
    export_group.add_argument('--export-sidecars', type=str, nargs='?', const='all', metavar='PATH',
                        help='Write/merge <image>.xmp sidecars from the DB ratings/labels/tags/caption '
                             '(optional: limit to a path subtree; default: all photos). Defaults to the '
                             'global rating columns; pass --user for per-user ratings in multi-user mode')
    export_group.add_argument('--reconcile-keywords', action='store_true',
                        help='With --export-sidecars: remove only previously Facet-owned keywords no longer present; requires ExifTool')
    export_group.add_argument('--embed-originals', action='store_true',
                        help='With --export-sidecars: also embed metadata into the original image files '
                             '(JPEG/HEIC/TIFF/PNG/DNG via exiftool); RAW originals are never modified')
    export_group.add_argument('--score-to-stars', action='store_true',
                        help='With --export-sidecars: derive xmp:Rating from the aggregate score for '
                             'photos the user has not rated and whose file holds no rating of its own '
                             '(overrides xmp_export config for this run)')
    export_group.add_argument('--user', type=str, default=None, metavar='USERNAME',
                        help='With --import-sidecars/--export-sidecars/--export-manifest/'
                             '--import-lightroom/--immich-sync/--auto-cull in '
                             'multi-user mode: '
                             "read/write that user's ratings (user_preferences) instead of the global columns. "
                             'With --train-ranker: scope the personal ranker to that user (own + legacy '
                             'comparisons -> per-user learned_scores)')
    export_group.add_argument('--immich-sync', action='store_true',
                        help='Push ratings/favorites to the configured Immich server via its REST API '
                             '(one-way; needs the "immich" config block; honors --user and --dry-run)')
    export_group.add_argument('--immich-test', action='store_true',
                        help='Test connectivity and authentication against the configured Immich server')

    stacks_mode = export_group.add_mutually_exclusive_group()
    stacks_mode.add_argument('--immich-stacks-plan', choices=('import', 'push'),
                             help='Preview stack exchange; never changes local or remote groups')
    stacks_mode.add_argument('--immich-stacks-apply', metavar='PLAN_JSON',
                             help='Apply an explicit stack plan; requires --ack-stack-plan')
    export_group.add_argument('--stack-plan-out', metavar='NEW_JSON',
                              help='With --immich-stacks-plan: save a new private plan file')
    export_group.add_argument('--ack-stack-plan', metavar='SHA256',
                              help='With --immich-stacks-apply: acknowledge the exact plan digest')
    export_group.add_argument('--stack-id', action='append', dest='immich_stack_ids', metavar='UUID',
                              help='With --immich-stacks-plan: restrict to explicit local(push) or remote(import) IDs')

    # Culling
    cull_group = parser.add_argument_group('Culling')
    cull_group.add_argument('--auto-cull', type=str, nargs='?', const='all', metavar='PATH',
                        help='Headless auto-cull: run the /culling auto-cull rules over photos already '
                             'in the DB (optional: limit to a directory or file; default: all). Dry run '
                             'unless --apply. With a positional scan path (facet.py /photos --auto-cull) '
                             'it scans first, then culls that path. Multi-user installs require --user')
    cull_group.add_argument('--apply', action='store_true',
                        help='With --auto-cull: write the rejects (default is a dry run that changes nothing)')
    cull_group.add_argument('--copy-keepers', type=str, default=None, metavar='DIR',
                        help='With --auto-cull: copy every non-rejected in-scope photo (plus same-stem '
                             'RAW and sidecar companions) into DIR on --apply; originals are never moved or deleted')
    cull_group.add_argument('--cull-strictness', type=int, default=None, metavar='0-100',
                        help='With --auto-cull: keeper budget (100 keeps only the best of a group; '
                             'default: auto_cull.default_strictness)')
    cull_group.add_argument('--cull-min-keep', type=int, default=1, metavar='N',
                        help='With --auto-cull: minimum photos kept per group (default: 1)')
    cull_group.add_argument('--cull-group-by', choices=['all', 'burst', 'similar', 'scene'], default='all',
                        help='With --auto-cull: which groups to cull (default: all = bursts + similar)')
    cull_group.add_argument('--cull-min-score', type=float, default=None, metavar='X',
                        help='With --auto-cull: also reject standalone photos (in no group, no set, not '
                             'favourited or star-rated) whose aggregate score is below X')
    cull_group.add_argument('--cull-trim-brackets', action='store_true',
                        help='With --auto-cull: also trim exposure brackets whose base frame clips nothing')
    cull_group.add_argument('--cull-reconsider-existing', action='store_true',
                        help='With --auto-cull: include existing Keep/Reject, rated and favourite photos '
                             'in the group decision plan. Stars and favourites are retained. '
                             'Default: preserve those photos unchanged')

    # AI features
    ai_group = parser.add_argument_group('AI features')
    ai_group.add_argument('--generate-captions', action='store_true',
                        help='Generate AI captions for photos without one (requires VLM)')
    ai_group.add_argument('--translate-captions', action='store_true',
                        help='Translate English captions to the configured target language (CPU, MarianMT)')
    ai_group.add_argument('--extract-gps', action='store_true',
                        help='Backfill GPS coordinates from EXIF data for photos missing GPS '
                             '(photos whose location was set in the viewer are skipped)')
    ai_group.add_argument('--rescan-gps', action='store_true',
                        help='Re-extract GPS coordinates from EXIF for all photos, overwriting existing ones '
                             '(photos whose location was set in the viewer are skipped)')

    # Configuration
    config_group = parser.add_argument_group('Configuration')
    config_group.add_argument('--config', type=str, default=None,
                        help='Path to custom scoring config JSON file')
    config_group.add_argument('--db', type=str, default=DEFAULT_DB_PATH,
                        help=f'Path to database file (default: {DEFAULT_DB_PATH})')
    config_group.add_argument('--validate-categories', action='store_true',
                        help='Validate category configurations')
    config_group.add_argument('--force-library-lock', action='store_true',
                        help='Run even if another library job holds the lock (unsafe)')

    return parser
