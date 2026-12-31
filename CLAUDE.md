# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Rules

- **No backward-compatibility fallbacks.** When renaming or restructuring config keys, methods, or APIs, do NOT add legacy aliases, fallback lookups, or shims for old names. Update all references to use the new names directly. Old names should be removed completely.
- **No custom CSS classes in Angular components.** Use plain Tailwind CSS utilities exclusively. Never define custom CSS classes in component `styles`. Use Angular `host` property for `:host` styling (e.g., `host: { class: 'block h-full' }`). All styling must be done via Tailwind utility classes in templates.
- **Use pipes instead of method calls in Angular templates.** Never call component methods from template expressions (e.g., `{{ method(value) }}`). Use Angular pipes for data transformation in templates to avoid unnecessary change detection cycles.
- **No `mock.patch` on FastAPI auth dependencies.** Use `app.dependency_overrides[require_edition] = ...` or the shared `edition_client` / `regular_client` / `superadmin_client` / `anonymous_client` fixtures in `tests/conftest.py`. FastAPI captures dependency callables inside `Depends()` at app creation, so module-level `mock.patch` rebinds the symbol but not the captured reference — the mock is silently inert and tests pass-by-accident.

## Code Review

Run `/review-all:review-all` to review commits and changes — it takes a target (`last commit`, `--staged`, `PR #N`, `vs <branch>`, paths) and runs parallel agents across standards, bugs, security, DRY, performance, tests, API contracts and a11y/i18n, verifying each finding before reporting.

## Available Skills

| Skill | Triggers | Purpose |
|-------|----------|---------|
| `signal-patterns` | signal, computed, effect, UI not updating, array mutation, object mutation, zoneless, change detection | Signal-based state management for Angular 20 |
| `effect-safety-validator` | infinite loop, NG0101, Maximum call stack, ObjectUnsubscribedError, effect safety, form patchValue | Detect unsafe effect patterns in Angular signals |
| `test-creation` | create tests, fix test, TS2345, NullInjectorError, fakeAsync, flushEffects, test coverage | Test suites for Angular 20 zoneless signal components |
| `code-quality-analyzer` | duplicate code, DRY, refactor, code smell | Code smells and refactoring opportunities |
| `css-layout-patterns` | @apply, flex layout, overflow, dark theme, responsive | CSS/Tailwind v4 layout patterns |
| `chrome-devtools-debugging` | UI issue, button not working, network request, console error, 422 error, screenshot | Browser debugging with Chrome DevTools MCP |
| `/reflexion` | audit .claude, ecosystem health | Audit .claude/ ecosystem for quality and coherence |
| `/adaptive` | complex task, multi-step, orchestrate agents | Autonomous multi-agent workflow orchestrator |

## Patterns (`.claude/patterns/`)

Checklists for recurring multi-file changes — consult before starting:

| Pattern | When to use |
|---------|-------------|
| [`new-metric-checklist.md`](.claude/patterns/new-metric-checklist.md) | Adding a new scoring metric (schema, scorer, config validator, API, client) |
| [`i18n-sync.md`](.claude/patterns/i18n-sync.md) | Adding or renaming user-facing strings across all 9 languages |
| [`vlm-model-change-checklist.md`](.claude/patterns/vlm-model-change-checklist.md) | Adding/upgrading/renaming/removing a VLM tagging or caption model (config, loaders, all routing sites, docs) |
| [`panorama-detection.md`](.claude/patterns/panorama-detection.md) | Touching panorama detection, the sequence override table, or any "pending correction" surface |
| [`test-fixtures.md`](.claude/patterns/test-fixtures.md) | Writing a test that needs photo rows — schema, the shared seeder, wire types, BLOBs, sequence sets |

## Project Overview

Facet is a multi-dimensional photo analysis engine that examines every facet of an image — from aesthetic appeal and composition to facial detail and technical precision — using an ensemble of vision models to surface the photos that truly shine.

**Documentation:** See `docs/` for detailed documentation:
- [docs/CONFIGURATION.md](docs/CONFIGURATION.md) - Full `scoring_config.json` reference with correct defaults
- [docs/COMMANDS.md](docs/COMMANDS.md) - All CLI commands
- [docs/SCORING.md](docs/SCORING.md) - Category system and weight tuning
- [docs/FACE_RECOGNITION.md](docs/FACE_RECOGNITION.md) - Face workflow and clustering
- [docs/VIEWER.md](docs/VIEWER.md) - Web gallery features
- [docs/INTEROP.md](docs/INTEROP.md) - Round-tripping ratings/tags with Lightroom, Capture One, digiKam, darktable
- [docs/IMMICH.md](docs/IMMICH.md) - Syncing ratings/favorites with an Immich server, plus the inbound webhook
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) - Production deployment (Synology NAS, Linux, Docker)

## Commands

Every CLI flag lives in [docs/COMMANDS.md](docs/COMMANDS.md) — it is the complete
reference and a superset of anything listed here. Only the handful used in almost
every session are repeated below.

```bash
# Scan / score a directory (auto multi-pass, VRAM auto-detection)
python facet.py /path/to/photos

# Run the viewer (FastAPI + Angular on localhost:5000); add --reload while you edit .py files
python viewer.py

# Recompute aggregates after a weight, category or scoring-context change
python facet.py --recompute-average

# Schema init / upgrade
python database.py

# Tests and lint — ALWAYS the venv interpreter, never system Python
venv/bin/python -m pytest tests/ -q
venv/bin/python -m ruff check .
cd client && npm run test          # Vitest builder, not `ng test`
cd client && FACET_E2E_PYTHON=../venv/bin/python npm run e2e
                                  # browser flows (Playwright, installed Chrome) on a seeded
                                  # library; needs `ng build` first, see client/e2e/README.md
cd client && npx tsc --noEmit -p tsconfig.app.json && npx tsc --noEmit -p tsconfig.spec.json
cd client && npx ng lint          # NOT covered by tsc: a `type` alias where the
                                  # rule wants `interface` type-checks clean and fails lint
cd client && npm run gen:api      # regenerate src/app/core/api/schema.d.ts from the
                                  # FastAPI OpenAPI schema; CI fails if it is stale
```

Typecheck the two leaf projects, never the root `tsconfig.json`: it carries
`"files": []` plus `references`, so `tsc -p tsconfig.json` compiles **nothing** and
exits 0 no matter how broken the tree is. That is why a missing import once passed
this gate and was caught only by `ng build`.

A gate that ran through a pipe reports the pipe's exit code, not the command's —
use `${PIPESTATUS[0]}` or redirect to a file before calling a suite green.

**A behaviour change updates its own documentation, in the same change.** Prose has no
gate: the description of `include_sequence_siblings` was accurate when it was committed
and false three hours later, when a review found the endpoint was destroying frames the
user had kept and the fix narrowed it. Nothing in CI can catch that, and the docs are
translated into six languages, so the drift multiplies by seven.

**When you inject a fault to prove a test can fail, confirm the restore.** Retype the
original by hand — never `git checkout`, which would discard concurrent work — and then
assert `git status --porcelain <file>` is empty. A `replace()` whose anchor silently did
not match leaves the fault in the tree; that happened twice here, once with a
destructive endpoint's guard removed.

## Dependencies

Python packages: `torch`, `torchvision`, `open-clip-torch`, `opencv-python`, `pillow`, `pillow-heif`, `imagehash`, `rawpy`, `fastapi`, `uvicorn`, `pyjwt`, `numpy`, `tqdm`, `exifread`, `insightface`, `scipy`, `scikit-learn`, `hdbscan`, `pyiqa`, `psutil`, `transformers>=5.3.0,<5.26`, `accelerate>=0.25.0`, `jinja2>=3.1.6`, `reverse_geocoder`, `tifffile`, `imagecodecs` (JPEG XL photos and previews of Lightroom Classic 13+ merged DNGs)

For GPU face clustering (optional): `cuml`, `cupy` (requires conda + CUDA; a user's own install, no Docker image contains them)

For vector search (optional): `sqlite-vec>=0.1.7` (enables KNN search in SQLite, replaces in-memory NumPy cache)

For the extended IQA tier (optional, `scoring_config.json` `iqa_extended`): `qrealign` loads natively via `transformers` in both modes (no `pyiqa` needed) and defaults to `"auto"`: off for `legacy`/CPU, and on the `8gb`/`12gb`/`16gb`/`24gb` profiles on only where the score is needed (commercial licensing mode, or a category with `qrealign_percent` above 0); `config.scoring_config.resolve_qrealign` is the one statement of that rule. `aesthetic-predictor-v2-5` (for `aesthetic_v25`, **deprecated**: AGPL-3.0-licensed, unmaintained upstream since 2024-12-18, prefer `qrealign`) is the tier's only remaining optional package, installed via `pip install -e .[iqa-extended]`. DeQA-Score loads via `transformers`.

For appearance-based per-face eyes/smile (optional, `scoring_config.json` `face_detection.blendshapes`, ON when installed): `mediapipe==0.10.33`. MUST be installed as `pip install mediapipe==0.10.33 --no-deps` then `pip install absl-py flatbuffers matplotlib` — NEVER a plain `pip install mediapipe`, whose bundled `opencv-contrib-python` would double-install the `cv2` namespace against Facet's `opencv-python`. Never raise the pin: newer wheels, on all three OSes, send usage statistics to Google with no opt-out (google-ai-edge/mediapipe#6291). Degrades silently to the landmark-geometry scores when absent. Model bundle `face_landmarker.task` (~3.6 MiB) auto-downloads to `pretrained_models/`. See [docs/FACE_RECOGNITION.md](docs/FACE_RECOGNITION.md).

For subject detection on the CPU (`requirements.cpu.txt`, installed along with every CPU build of PyTorch; x86-64 Windows and Linux, Python 3.11+, never macOS): `openvino` and `openvino-telemetry`, both pinned exactly. `models/saliency_openvino.py` converts BiRefNet once into `pretrained_models/openvino` and falls back to PyTorch with one warning. Two traps when raising the pins: keep `INFERENCE_PRECISION_HINT` at `f32` (OpenVINO's own bf16 moves the scores), and never go below `openvino-telemetry` 2026.5.0, the first release that honours `OPENVINO_TELEMETRY_OPTOUT` (set in `library_telemetry.py`): `import openvino` alone already reports to Google Analytics.

JPEG XL stills use the existing core `imagecodecs` dependency, including in Docker; no extra package is needed. `utils/jpegxl.py` registers a Pillow opener when `imagecodecs.JPEGXL.available`, checking dimensions before decoding. If that codec is unavailable, `.jxl` drops out of `SCANNABLE_IMAGE_EXTENSIONS` but stays in `WATCHABLE_IMAGE_EXTENSIONS`. Native JXL array decoding does not expose embedded ICC profiles or color encoding; only reconstructed JPEGs currently retain ICC color management for generated previews.

External tool: `exiftool` >= 13.28 (command-line, optional — `exifread` fallback handles all RAW formats; 13.23–13.27 corrupt darktable XMP sidecars so Facet refuses to write with them; the Docker image pins 13.69)

## Architecture

### Core Components

**facet.py** - Main scoring engine with model management:
- `ModelManager` - Loads models based on VRAM profile (legacy/8gb/12gb/16gb/24gb)
- `Facet` - Orchestrator for SQLite DB and scoring coordination
- `BatchProcessor` - Continuous streaming producer-consumer pattern for batched GPU inference

**config/** - Configuration package (`config/scoring_config.py`, `config/category_filter.py`, `config/percentile_normalizer.py`):
- `ScoringConfig` - Loads weights from JSON, provides `get_weights()`, `get_category_tags()`, `get_tag_vocabulary()`
- `CategoryFilter` - Evaluates category membership rules (numeric ranges, booleans, tags)
- `determine_category(photo_data, context=None)` - Config-driven category determination; `context` selects a scoring context's evaluation order
- `get_categories(context=None)` - Categories sorted by `priority` ascending, or delta-adjusted for a named scoring context
- `get_scoring_contexts()` / `resolve_context_order(context)` - Scoring-context presets and their memoized, delta-adjusted `[(name, CategoryFilter)]` evaluation order
- `PercentileNormalizer` - Dataset-aware normalization using percentile values

**tagger.py** - CLIP-based semantic tagging with configurable vocabulary

**viewer.py** - FastAPI server entry point (API + Angular SPA on port 5000)

**scoring_config.json** - All configurable weights, thresholds, and model settings

### VRAM Profiles

| Profile | Embeddings | Aesthetic | Tagger | Use Case |
|---------|------------|-----------|--------|----------|
| `legacy` | CLIP ViT-L-14 | CLIP+MLP | CLIP similarity | No GPU, 8GB+ RAM |
| `8gb` | CLIP ViT-L-14 | CLIP+MLP | CLIP similarity | 6-11.5GB VRAM |
| `12gb` | SigLIP 2 NaFlex SO400M | TOPIQ | Qwen3.5-2B | Same models as `16gb`, 3 passes (auto-picked 11.5 to under 14 GiB) |
| `16gb` | SigLIP 2 NaFlex SO400M | TOPIQ | Qwen3.5-2B | Best accuracy (~14GB) |
| `24gb` | SigLIP 2 NaFlex SO400M | TOPIQ | Qwen3.5-4B | Largest models (~18GB) |

All profiles additionally run: SAMP-Net (composition), InsightFace (faces), supplementary PyIQA models (TOPIQ IAA, TOPIQ NR-Face, LIQE), and optionally BiRefNet (subject saliency).

### Data Flow

1. `facet.py` scans directories for JPG/JPEG, HEIF/HEIC/HIF, and RAW files (CR2, CR3, NEF, ARW, RAF, RW2, DNG, ORF, SRW, PEF). A `.hif`/`.heic`/`.heif` carrying NCLX `transfer_characteristics = 16` is HDR PQ and is tone-mapped to SDR sRGB by the shared loader; `.HIF` implies neither Canon nor HDR (Sony writes SDR under it), so nothing may gate on the extension
2. BatchProcessor processes images with continuous GPU batching (no inter-batch gaps)
3. Each image gets: CLIP/SigLIP embedding + tags, aesthetic scores (TOPIQ + IAA + LIQE), face analysis, technical metrics, composition pattern, subject saliency
4. Results stored in SQLite, the 640x640 thumbnails in their own table (`photo_thumbnails`)
5. Post-processing groups images into bursts, flags best-of-burst
6. `viewer.py` serves the API and Angular SPA with filtering by tag, person, camera, score

### Scoring Algorithm

Photos are categorized by content and scored with specialized weights:

**Face-based categories** (determined by face_ratio):
- `portrait` - face > 5% of frame
- `portrait_bw` - B&W portrait
- `group_portrait` - multiple faces
- `silhouette` - backlit faces

**Tag-based categories** (determined by CLIP similarity):
- `art`, `macro`, `astro`, `street`, `aerial`, `concert`, `night`, `wildlife`, `architecture`, `food`, `landscape`

Each category has configurable weights in `scoring_config.json` using `_percent` suffix (e.g., `face_quality_percent: 30`).

### Category Filters & Modifiers

Each category in `scoring_config.json` has `filters` (numeric ranges, booleans, tags) and `modifiers` (bonus, penalty scaling). Evaluated by `CategoryFilter` in `config/category_filter.py`. See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the full filter and modifier reference. A `scoring_contexts` block can reorder/exclude categories per album or photo without touching this global priority — see [Viewer API Routes](#viewer-api-routes) below and [docs/SCORING.md](docs/SCORING.md#scoring-contexts).

### Top Picks

The "Top Picks" filter in the viewer uses a custom weighted score computed on-the-fly:

```json
"photo_types": {
  "top_picks_min_score": 6.5,
  "top_picks_min_face_ratio": 0.20,
  "top_picks_weights": {
    "aggregate_percent": 30,
    "aesthetic_percent": 28,
    "composition_percent": 18,
    "face_quality_percent": 24
  }
}
```

**Score computation:**
- With significant face (face_ratio >= 20%): `aggregate * 0.30 + aesthetic * 0.28 + comp_score * 0.18 + face_quality * 0.24`
- Without significant face: `aggregate * 0.30 + aesthetic * 0.40 + comp_score * 0.30` (face_quality weight split evenly between aesthetic and composition)

The `top_picks_score` is computed in SQL via `get_top_picks_score_sql()` in `api/top_picks.py`.

**Note:** Default weights are optimized for TOPIQ (0.93 SRCC), which is the aesthetic model for all profiles.

### Category Tags

Tags are defined per weight category with synonyms for CLIP matching:
```json
"landscape": {
  "tags": {
    "landscape": ["landscape", "scenic view", "nature scene"],
    "mountain": ["mountain", "alpine", "peaks"],
    "beach": ["beach", "ocean", "seaside", "coastal"]
  },
  "aesthetic_percent": 35,
  "bonus": 0.5
}
```

Use `ScoringConfig.get_category_tags(category)` to get tag names or `get_tag_vocabulary()` for full vocabulary with synonyms.

### Database Schema

Column and table definitions live in `db/schema.py` (`PHOTOS_COLUMNS`, the `*_COLUMNS`
lists and `init_database`), which is the only source that cannot drift. Read it rather
than a copy. The semantics you cannot read off a column name:

- **`photos` is rewritten on rescan** (an UPSERT that overwrites every column the scorer saves,
  bar the exceptions in the invariant list), so anything the user
  set by hand belongs in a side table — see the invariant list under Viewer API Routes.
- **Sentinels are meaningful:** `junk_kind='not_junk'` and `narrative_moment='other'` mean
  *evaluated and clean*, NULL means *never evaluated*. The detect passes scope on that
  difference.
- **`sequence_*` columns are shared by two passes** — always filter by `sequence_kind`
  before grouping by `sequence_group_id`.
- **`is_sequence_lead`** marks the frame that stands for a **panorama** set (its middle
  frame) so the gallery's hide clause is an indexed equality rather than a window
  function per query. A bracket is never flagged — the bracket pass writes `0` on every
  row — and is represented by its `sequence_ev_offset = 0` frame instead. Reading the
  flag for a bracket silently matches nothing; that once left the photo-delete guard
  for a bracket's base exposure dead.
- **`sequence_ev_offset`** is signed the way a camera labels an AEB set: `-2` dark, `+2`
  bright. NULL for panoramas, which have no base exposure. One exception: when the `0` frame
  goes from disk, the surviving frame nearest it is relabelled `0` so the set stays visible. Only
  a bracket pass recomputes the offsets (then `reassign_gone_leads` relabels again if the frame is
  still gone), so a frame brought back by a relink leaves the set with two `0` frames until then.
- **`render_version`** marks WHICH RAW display render baked a row's stored thumbnail,
  not merely how current it is: `NULL` predates the stamp, `1` is the camera-preview
  render every scan bakes, `2` is the uncorrected render only `--refresh-thumbnails`
  bakes for a bracketed frame. Read it against `sequence_kind`, never alone — a `1` is
  current for an ordinary photo and stale for one a later pass groups into a bracket.
  See `db/render_version.py`.
- **`date_added`** is set on INSERT and only ever filled afterwards (`DATE_ADDED_KEEP_SET` in
  `processing/scorer.py`), so it survives `--force`, unlike `scanned_at`. NULL means the row
  predates the column and no scan has rewritten it since. There is deliberately no upgrade
  backfill: any UPDATE of a `photos` row rewrites its inline embeddings, so a one-column backfill
  rewrites the whole table.
- **`channel_clip_shadow_pct` / `channel_clip_highlight_pct`** are per-channel clipping
  percentages (worst of R/G/B), `NULL` until `--backfill-clipping` or a rescan derives
  them from a stored histogram — `NULL` means *unknown*, never *clean*, so the row
  carries no clipping badge and matches neither side of the gallery's clipping filter.
  Distinct from the binary `shadow_clipped`/`highlight_clipped` flags, which cover
  luminance bands 0–29/225–255 and feed `exposure_score`.
- **`raw_companion`** is the file name of a same-stem RAW beside a JPEG/HEIF row (the scan scored the
  JPEG/HEIF and skipped that RAW): `''` = checked, none; `NULL` = unknown (never checked, folder
  unreachable) or not a JPEG/HEIF row, matching neither side of the gallery filter. Derived from
  disk, so it lives on `photos`: every scan of the folder updates it (`_record_scan_raw_companions`
  writes the existing rows that differ, the upsert writes new ones), and `--backfill-raw-companions`
  fills an existing library. A folder that cannot be listed, or lists without the photo itself (an
  empty mount point), never writes `''`. See `utils/file_types.py`.
  In multi-user mode the photo payload says `'yes'` instead of the name (`RAW_COMPANION_PRESENCE_SELECT`), and a share link gets no `raw_companion` and cannot filter by it.
- **Thumbnails live in `photo_thumbnails`** (`db/thumbnails.py`). Read them with `get_thumbnail` or
  `thumbnail_sql()`, write them with `save_thumbnails`, after the photo row and never with `REPLACE`:
  triggers keep `photos.thumbnail_bytes` (their size, NULL without one) and `preview_revision`
  current. `photos.thumbnail` stays, always NULL, and two triggers refuse a value in it, which is what
  stops an older Facet from scanning an upgraded library. `upgrade_library` moves the thumbnails of an
  older library once, renames its old composition patterns (`db/pattern_names.py`) and recalculates
  `dynamic_range_stops` from `histogram_data` (linear light since `PRAGMA user_version` 2, which only it
  stamps on a library with photos), under the library lock and in steps it can go on from after a stop: a command
  runs it when it takes the lock, the viewer in the background, where `api/library_upgrade.py` answers
  a progress page and 503s until it is done. A command that takes no lock calls `require_moved`.
- **BLOB columns** (`clip_embedding`, `caption_embedding`, `face_embedding`)
  must be excluded from any bulk scan — the ranker's inference pass and the viewer DB
  export both do this deliberately. `histogram_data` is the one exception: the viewer DB
  export keeps it (unlike the ranker's inference scan, which still excludes it) because
  `/api/photo/histogram` serves it to the viewer's RGB histogram widget.
- **Library-wide passes read through covering indexes.** `photos` stores its
  embeddings inline, so any full-table read reads about 10 KB per photo. `idx_post_scan` (bursts, duplicates) and `idx_date_asc_cover`
  (the gallery's date-ascending page, bracket and panorama candidate reads, panorama
  signatures) and `idx_burst_members` (the burst feed's count and the similar feed's
  unscoped lone-frame pass; an album or date scope reads rows) and `idx_exposure_mode` (the bracket pass's read of the frames a camera marked as auto bracket) and `idx_file_size` (the size check of every
  scan) and `idx_gallery_raw_companion` (its RAW companion check, and the gallery filter) exist for
  that; their column lists in `db/schema.py` are the contract, and a
  test plans each production SELECT (skipped below the SQLite floor: 3.31.1, or 3.41.2 for
  the panorama read). A new library-wide read must be covered
  by one of them or justify itself. Face clustering deliberately has no covering index (a
  671 MB index made every person assignment costlier).
- **`user_preferences` holds per-user ratings** in multi-user mode; the `photos` rating
  columns are the single-user/global fallback. A feature that reads one must know which.

**Test fixtures must build the schema with `db.schema.init_database`, never a
hand-rolled `CREATE TABLE photos`.** `build_photo_select_columns` intersects
`PHOTO_OPTIONAL_COLS` with the columns the database actually has, so a fixture that
omits one makes the endpoint legitimately drop the field and the assertion pass — the
test does not fail, it stops testing. Three separate suites had silently done this
(one omitted 39 of 50 optional columns; two more raised `OperationalError` the moment
a query touched a missing column). `tests/conftest.py` exposes `seeded_photos` /
`seed_photos_prefix`, which write into the shared session DB and clean up by path
prefix — use them rather than a fourth private copy of the idiom.

**What SQLite actually puts on the wire**, which the TypeScript side has twice been
wrong about:
- there is no boolean type, so every flag column arrives as `0`/`1`. The client
  coerces at ingest (`normalisePhotoFlags`) rather than changing the wire, and
  **preserves `null`** — `is_favorite`/`is_rejected` are NULL on almost every row of a
  real library, because the per-user values live in `user_preferences`.
- TEXT affinity stringifies what you store: the scanner writes `shutter_speed` as a
  float and reads it back as `'0.0125'`. A column typed `TEXT` sends a string even
  when every value looks numeric.
- **affinity is not a constraint**: a column declared `INTEGER` still stores whatever
  storage class was written to it, so a fractional REAL written by an external EXIF
  writer stays REAL on read-back. That is why the int fields of `api/models/gallery.py`'s
  `Photo` are `CoercedInt` (`api/models/common.py`) rather than `Optional[int]`: a strict
  `int` rejected one such `iso` with `int_from_float` and, because `response_model`
  validates the whole page at once, answered 500 for every row on it. The coercion keeps
  the declared wire type instead of changing it; `--repair-int-columns` rewrites the
  stored values.
`tests/test_api_contract.py` now asserts wire types, so a declaration that lies about
any of these fails there. The response models enforce the same facts server-side:
`shutter_speed` is declared `Optional[str]` because the column is TEXT, and the flags are
int-typed because SQLite has no boolean — Pydantic **coerces**, so declaring either
as what it means rather than what it is silently rewrites the wire.

Lookup and side tables: `photo_thumbnails`, `photo_tags`, `faces`, `persons`, `albums`, `album_photos`,
`album_client_picks`, `photo_scoring_overrides`, `photo_sequence_overrides`,
`photo_metadata_edits` (database-local per-account review edit clocks and XMP source receipts; scanner receipts are not copied into viewer databases), `photo_manual_tags`, `album_tags` (one row per manual tag marked as organisation, library-wide, merged additively into viewer databases), `photo_annotations` (plugin-written overlay payloads, one JSON row per photo and source, validated by `db/annotations.py`; kept with the photo by FK cascade plus delete and path-update triggers, merged into viewer exports), `photo_camera_dates` (the camera's own capture time of a hand-corrected photo; delete and path-update triggers; an incremental viewer export replaces the viewer's row with the source's when the viewer's photo has no correction, and otherwise only fills a missing one), `photo_date_corrections` (the hand corrections a photo no longer has, filled by a trigger on `photos` and merged additively into viewer exports, together with the source's present corrections; a date in it is never recorded as a camera time), `photo_past_locations` (the same list for manual locations, NULL for a cleared one; filled, moved and merged like it), `photo_stacks` and `photo_stack_members` (an account's private manual stacks: one cover and ordered members per stack, never rewritten by a rescan), `stack_suggestion_dismissals` (an account's skipped stack suggestions: one row per member of the skipped group, matched against the group's exact scoped membership so a skip lifts when the group gains or loses a photo; kept with the photo by the delete and path-update triggers, never exported), `photo_made_from` (which photos a photo was made from, written by an add-on through `link_made_from`, one row per source; the four grouping passes and the culling feeds leave such a photo and its AI edits on their own; kept with the photo by triggers, merged into viewer exports), `immich_stack_links`, `immich_stack_receipts` and `immich_stack_send_claims` (the durable Immich stack pairing and its per-operation write receipts and admission claims), `saved_places` and `recent_places` (a viewer editor's private named pins and last-assigned points), `photo_file_state` (a photo whose file Facet trashed or moved, or that was marked missing: hidden from the default gallery and culling, row kept so its decisions keep training My Taste; a scan that finds the file again clears it), `panorama_run_cache` (derived data, rebuilt by one panorama pass, not
merged or exported), `embedding_cache_revision` (derived singleton revision row kept current by triggers on `photos`; see NumPy fallback cache), `location_names`, `comparisons`, `learned_scores`, `weight_optimization_runs`,
`weight_config_snapshots`, `recommendation_history`, `user_preferences`, `scan_runs`,
`scan_failures`, `iqa_declined`, `stats_cache`, `organization_history` (the viewer's capped per-account undo
log of organization changes, never exported), `organization_revisions` and `organization_clock`
(trigger-maintained change counters), `mcp_access` (an account's assistant switch, `db.schema`; no row means on, sign-out writes off, never exported), plus the virtual tables `photos_fts` (FTS5) and
`photos_vec` (sqlite-vec).

### Performance Optimizations

For large databases (50k+ photos), the following optimizations are available:

**Statistics Cache** - Run `python database.py --refresh-stats` to precompute expensive aggregations:
- Total photo counts
- Camera/lens model counts for dropdowns
- Person counts for face recognition filter
- Category and composition pattern counts
- Filtered counts (hide blinks, hide bursts)
- Gallery filter-sidebar metric ranges and sparkline histograms (`metric_ranges`, 1h TTL)

The cache is stored in the `stats_cache` table with a 5-minute TTL. Run `--stats-info` to check cache freshness.

**Tag Lookup Table** - Run `python database.py --migrate-tags` to populate the `photo_tags` table. This enables 10-50x faster tag filtering by replacing slow `LIKE '%tag%'` scans with indexed exact-match queries.

**FTS5 Full-Text Search** - Run `python database.py --rebuild-fts` to build the `photos_fts` index from captions and tags. Enables BM25-ranked text search on AI-generated captions without loading the CLIP model. Sync triggers keep the index updated automatically.

**NumPy fallback cache** - Without sqlite-vec, one matrix is retained for the requested encoder width and effective visible photo set. Accounts with equal visible sets share it; switching between distinct scopes replaces it. Restricted searches read only permitted vector rows, and empty scopes allocate no matrix. `embedding_cache_revision` is derived, database-local state: its random revision changes transactionally on photo insertion, vector changes and relevant path changes. It carries no user/edit authority and may travel with a viewer export; stripping vectors advances the destination revision. Search reads revision, schema version, vectors and fresh visibility in one read-only snapshot, and disables reuse if tracking is missing. A single build lock bounds peak matrix memory; rating/favorite changes do not rebuild vectors.

**Vector Search (sqlite-vec)** - Install `sqlite-vec` and run `python database.py --populate-vec` to populate the `photos_vec` table from existing embeddings. Replaces the in-memory NumPy embedding cache (~440MB for 100k photos) with on-disk KNN search. Falls back to NumPy if sqlite-vec is not installed.

**Query Optimizations in api/:**
- COUNT result caching (5 minute TTL) to avoid repeated full-table scans
- Lazy-loaded filter dropdowns via `/api/filter_options/*` endpoints
- EXISTS subqueries instead of IN for person filters
- Conditional use of photo_tags table when available

**Configuration (in scoring_config.json):**
```json
"performance": {
  "mmap_size_mb": 2048,
  "cache_size_mb": 128,
  "slow_request_ms": 1000,
  "viewer_model_idle_minutes": 30
}
```

### Composition Analysis

Two approaches: `--recompute-composition-cpu` (rule-based, fast) and `--recompute-composition-gpu` (SAMP-Net, 8 patterns). After either, run `--recompute-average` to update aggregate scores.

### Face Recognition

**face_clustering.py** - HDBSCAN-based clustering of face embeddings into persons. Key classes: `FaceProcessor`, `FaceClusterer`, `FaceResourceMonitor`.

**Database tables:** `faces` (embeddings, thumbnails, bbox) and `persons` (clusters, centroids, names).

**Clustering modes:** `--cluster-faces-incremental` (preserves existing persons) vs `--cluster-faces-force` (full re-cluster). `clustering_algorithm: "best"` runs `faces/blocked_hdbscan.py` on the CPU, which must give exactly the labels of the `hdbscan` package. A self-installed cuML runs on the GPU instead, with other groups.

See [docs/FACE_RECOGNITION.md](docs/FACE_RECOGNITION.md) for the complete workflow, thumbnail storage, blink detection, and viewer integration.

### Viewer API Routes

The route catalogue lives in [docs/VIEWER.md](docs/VIEWER.md) and the handlers in
`api/routers/` — both stay current on their own, so it is not repeated here. What follows is
only what reading those two will NOT tell you.

#### Invariants that will bite you

- **A sequence set's identity is the pair `(sequence_kind, sequence_group_id)`.** The bracket
  and panorama passes share those columns, own disjoint rows, and each renumbers its sets from
  1 every run — so **every reader must filter by kind before grouping by id**. See
  [.claude/patterns/panorama-detection.md](.claude/patterns/panorama-detection.md).
- **Panorama group ids are canonical** (numbered by each set's smallest member path, one
  counter across kinds), so two passes over the same library number it identically; ids are
  still renumbered on every run, and the cluster owner write is compare-and-set: a face
  changed in the viewer while the database phase is writing keeps the viewer's value, but an
  edit made earlier in the run, while clustering computes, is still overwritten.
- **`sequence_override` means a correction exists; `sequence_override_pending` means it has not
  been applied.** Never drive a "pending" badge off the first — an override row persists for as
  long as the correction applies.
- **Sticky per-photo state goes in a side table, never a new column on `photos`.**
  `save_photo` / `save_photos_batch` write through `_photos_upsert` (`processing/scorer.py`), whose
  `DO UPDATE SET` covers every column in the save's INSERT list, so a hand-set value in such a
  column is silently overwritten on the next rescan. This is why `photo_scoring_overrides`, `photo_sequence_overrides` and
  `photo_manual_tags` (user-typed tags, kept apart from the tagger-owned `photos.tags`) exist. For the same reason `POST /api/comparison/override_category` records an override rather
  than writing `photos.category`, which `--recompute-average` would discard. The two accepted
  exceptions are `photos.gps_manually_set`: `PUT /api/photo/gps` sets it and `DELETE /api/photo/gps`
  clears it, and it is honoured by `_photos_upsert`, `_photos_partial_upsert`, the incremental
  viewer-DB export (`db/maintenance.py`) and `--extract-gps` / `--rescan-gps`; and
  `photos.date_manually_set`, set by `POST /api/photos/capture_date/apply`, cleared by
  `DELETE /api/photo/capture_date` and honoured by the same two upserts and the viewer-DB export.
  The camera's own time of a corrected photo lives in the `photo_camera_dates` side table
  (`db/camera_dates.py`): written before the first correction, never by a later one (a rescan
  only fills a missing row); the correction is derived on read, never stored, so a history undo
  cannot leave it stale. **Write metadata to file** can put a correction in the file, so an
  uncorrected photo's file date may be one it had before: **any writer that stores a file's date in
  `date_taken` must pass it through `dates_after_reset` first**, and any reader showing the camera
  time goes through `capture_records` / `row_capture_times`, never `date_manually_set` alone.
  An export never writes an original's EXIF `DateTimeOriginal`. It changes or removes
  `photoshop:DateCreated` only while it equals `facet:DateCreatedWritten`, and keeps an
  `exif:DateTimeOriginal` it replaces in `facet:DateTimeOriginalReplaced` until the reset; a value
  ExifTool could not write back exactly (`_EXACT_DATE`) refuses the export. An uncorrected photo's export
  touches these fields only when `photo_date_corrections` has the correction in the file.
  A sidecar's location works alike: `facet:GPSWritten` repeats the coordinates Facet wrote, `facet:GPSReplaced`
  keeps those they replaced, and a photo without a manual location touches them only when
  `photo_past_locations` has the location in the file.
  `photos.date_added` is kept across rescans too, though nobody sets it by hand: the scanner
  stamps it on insert and both upserts only ever fill it (`DATE_ADDED_KEEP_SET`).
  `photos.qrealign_score` is kept by `_photos_upsert` alone, and only when Q-ReAlign was not planned for the
  run and the photo's `phash` and `file_size` are unchanged (`QREALIGN_KEEP_SET`; a stored row without a
  `file_size` is compared by `phash` only).
  **Any new writer of `gps_latitude` / `gps_longitude` or `date_taken` must skip or preserve rows
  where the matching flag is 1.**
- **Review-field writes stamp their own edit clock.** The `metadata_review_*` triggers
  (`db/metadata_edits.py`) record a `photo_metadata_edits` row on every changed `photos`
  review field and every `user_preferences` insert, update or delete of one, so a new
  review writer is covered without extra code. What the trigger cannot know is the source:
  a sidecar import must call `record_sidecar_receipt` after its write, or the change reads
  as a local edit and later sidecar imports treat it as newer than the file.
- **`photos.file_size` is what tells a scan that a file was edited or replaced** (`processing/edited_photos.py`).
  The scan drops the check for all files when a drive takes too long to tell the sizes (`SIZE_SECONDS_PER_FILE`).
  A file of another size is compared with its stored thumbnail: the same picture (a metadata write) only gets its
  size stored, another one is scored again, and a RAW of the same scene that lost more than 8 KB (`raw_is_cut_short`)
  was cut by a copy that stopped: it keeps its larger stored size, which keeps a face extraction off it. So a new writer must not store the size of a file whose picture was not
  scored. One that stores the new thumbnail of such a file, like `POST /api/photos/refresh` and `--refresh-thumbnails`,
  asks `same_picture` first and stores `file_size = 0`, which tells the next scan to score it; `phash` stays, or the burst pass would leave the
  photo in a renumbered group. A new column derived from the
  picture that a rescan does not write belongs in `_FORGET_SQL`. Which photos a scan scores has no part in
  how names return to new faces: each caller of `replace_photo_faces` (full save, face pass, forced extraction) asks
  `shows_another_picture` before the row is overwritten, and names, refused suggestions
  and the chosen picture of a person go back by face embedding instead of by box if so.
  A full save whose face pass failed keeps the faces of the old picture beside the new size and thumbnail, so it clears
  their boxes (`forget_face_places`): a detected face without a box is always compared by embedding.
- **A photo with a `photo_file_state` row is gone** (trashed, moved or missing): its row stays for
  the taste model, but library-wide reads leave it out. A new count, listing or search goes through
  `api.db_helpers.get_on_disk_visibility_clause`, not bare `get_visibility_clause`.
- **`iqa_declined` rows are valid only while `scan_fingerprint` equals the photo's current
  `scanned_at || '|' || thumbnail_bytes`.** The full-row save is an UPSERT, which never cascades, so
  a decline row survives a rescan; the rescan rewrites both fingerprint inputs and so silently
  invalidates every decline for that photo. `--refresh-thumbnails` and `--fix-thumbnail-rotation`
  rewrite the thumbnail but not `scanned_at`, so they delete the photo's rows explicitly. Only
  TOPIQ NR-Face's "No face detected" is recorded; an out-of-memory or unexpected failure is never
  stored and is retried.
- **A scoring context is a *delta* over the global priority order**, never a standalone
  ordering — so a category added later cannot go missing from six separate lists. `PUT` requires
  both `promote` and `excluded`; a partial body 422s rather than silently clearing one.
- **Every writer of `scoring_config.json` shares `api.config.CONFIG_WRITE_LOCK`** — priorities,
  weights, contexts, panorama thresholds, the share-secret eviction and the plaintext-password
  upgrade. They rewrite different parts of one file, and two locks lost whole updates. A writer
  outside the viewer process cannot take that in-process lock: the CLI tools (`database.py`,
  `calibrate.py`, the weight optimizer) and the macOS app's `facet_mac.py add-folder`. The app
  restarts the viewer right after an add-folder, or, when a scan is running, once that scan
  finishes. Every viewer writer re-reads the file under the lock, so only
  a viewer save made in the same instant as the add-folder write can be lost.
- **Under the macOS app, `api/access_key.py` gates every route but `/mcp`.** With `FACET_ACCESS_KEY`
  set it is the outermost middleware, so a new route, WebSocket or static mount is refused unless the
  browser holds the `facet_access` cookie or the app sends `X-Facet-Access-Key`; `/mcp` keeps its own
  bearer gate. The MCP tools reach the API through an in-process ASGI request that passes the gate
  again, so `InternalClient._send` sends the key header too; any other in-process caller must do the same. It is what stops other accounts on the Mac and DNS-rebinding pages, which
  `request_is_local` cannot tell from the user's browser for reads.
- **The config writer has two commit routes.** The default is an atomic rename over the
  destination; when the destination's owner cannot be adopted (a rootless container, most
  commonly), it falls back to an inode-preserving in-place rewrite instead — same inode, owner
  and mode, and the only non-atomic write in the project. That route refuses a symlinked
  destination via `O_NOFOLLOW`. A crash inside either route leaves the complete replacement in a
  `.scoring_config.tmp*.json` beside the config, which is reported and never adopted
  automatically.
- **Every `ScoringConfig` built inside `api/` goes through `api.config.server_scoring_config()`**,
  never a bare `ScoringConfig()`. The bare form resolves through
  `config.scoring_config.resolve_scoring_config_path`, which prefers a `scoring_config.json` in
  the process WORKING DIRECTORY — a real CLI workflow, and a divergence in the server, which
  reads `default_config_path()` for auth. Start the viewer from a library carrying its own
  config and the bare form scored with that file while `VIEWER_CONFIG` came from the absent
  install-root path, resolved to the shipped defaults, and reported empty passwords — so
  `_is_open_install` said yes and every route went anonymous. A bare call that also omits
  `validate=False` is worse: it can WRITE that file from a request handler, outside
  `CONFIG_WRITE_LOCK`.
- **`scoring_config.json` is an OVERRIDE, resolved over `config/scoring_config.default.json`.**
  Never read it with a bare `json.load` — use `config_resolve.load_resolved`, or you get the
  operator's three keys instead of the config. Never write it with the resolved dict either:
  writers go through `api.config.write_user_config` (or `config_resolve.delta_for_write` in the
  CLI tools), which subtracts the defaults again. The file is untracked and absent from a clean
  clone; the defaults file is the tracked, shipped one, and tests wanting "the real config"
  must name it. The resolver is a stdlib-only TOP-LEVEL module, not part of the `config`
  package, because `db.connection` and `viewer` cannot import that package — `config/__init__`
  pulls `percentile_normalizer` → `db`, and `db/__init__` imports `db.connection` first.
- **Merging is dict-by-key; every LIST replaces wholesale.** `categories` is first-match-wins
  over a priority sort that breaks ties on array position, and `scoring_contexts.*.promote` is
  read in the order given, so an element-wise merge would silently reorder scoring — and would
  resurrect a category the operator deleted. A merge can only ADD keys, so `delta_for_write`
  promises the file RESOLVES the same, not that it holds the same bytes.
- **An absent config means two different things.** Absent at the inherited default path is an
  install running on defaults. Absent at a path someone NAMED (`$FACET_CONFIG`, `--config`)
  raises, and `api/config.py`'s named branch returns `{}` rather than the defaults — those carry
  an empty `viewer.edition_password` AND an empty `viewer.password`, so handing them over would rebuild
  an install anyone can read in full — what `viewer.password` controls — that branch exists to refuse.
- **`facet.LibraryLock` is per host.** `flock` is host-local on SMB/CIFS, so two machines sharing
  an SMB-mounted DB directory would each believe they hold it (the acquire warns once on such a
  mount; NFS between Linux clients is fine). The mutex is the OS lock, not the file's existence,
  so a leftover file can never wedge a later job.
  Holding it also keeps a Windows PC or Mac on mains power awake (`utils/keep_awake.py`), so a process that only
  waits, like watch mode, must not hold it.
- **Auto-retrain arms on a counter but fires on idle.** Crossing `auto_retrain.threshold` starts
  an idle timer that each later action pushes back, so the write never lands mid-rating-burst
  where it would contend with the user's own saves.
- **Destructive endpoints are bounded server-side, not by the client.** `POST /api/cull/apply`
  re-derives the target set from the user's own `is_rejected` state and reports the mismatch as
  `excluded_by_state`; `include_companions` is opt-in because a rejected JPEG must not silently
  destroy its untouched companion RAW.
- **Facet has two features named "cull" and they default to opposite rules about multi-frame
  sets.** `POST /api/cull/apply` (gallery "Cull to folder" / "Keep top N%") starts from the
  gallery selection, which under the default `hide_brackets` / `hide_panoramas` (both `true`)
  contains only a bracket's base exposure or a panorama's marked middle frame — so by default,
  acting on a set touches that ONE file. `include_companions` only ever reaches the SAME frame's
  same-stem RAW and sidecars (`.xmp` / `.acr` / `.dtdata`); the separate `include_sequence_siblings` opt-in is what reaches the rest
  of the set (every other row sharing `(sequence_kind, sequence_group_id)`), and moving/trashing
  a set's lead re-picks a surviving sibling as the new `is_sequence_lead` so the set stays visible
  under the default hide toggles. Its DB writes are the `photo_file_state` rows of the photos it
  moved or trashed, the eviction of the derived `stats_cache` rows, and the lead hand-over of
  `reassign_removed_leads` (`db/file_state.py`): that `is_sequence_lead` re-pick, a gone burst or
  duplicate lead's `is_burst_lead` / `is_duplicate_lead` (a new duplicate lead also takes the
  `is_burst_lead` of a copy it now hides in its burst), and, for a gone bracket base, the
  surviving frame nearest it relabelled `sequence_ev_offset = 0`. The
  `/culling` darkroom is set-aware unconditionally: `KEEP_WHOLE_SET_KINDS` (`bracket` / `panorama` /
  `hdr_panorama`) starts every frame of a set kept and records no comparison pairs on confirm, and
  its feeds ignore the `hide_*` toggles entirely — the opposite of the gallery's default.
  The burst, similar and scene feeds (so `All`) never contain a set frame
  (`NOT_IN_KEEP_WHOLE_SET_SQL` in `api/db_helpers.py`), and their confirms drop `_sequence_members`
  from the decision, so an ordinary group can neither keep nor reject one frame of a set.
  `facet.py --auto-cull` is the `/culling` side headless: the same set-aware rules (sets kept whole,
  spanning groups skipped as `spanning_skipped`), dry run unless `--apply`, with the rules read from
  the SERVER config (`api.config`), not `--config`. Its `--cull-min-score` is CLI-only and skips set
  frames, burst members (similar / scene members only when grouped, best effort; scene only under
  `--cull-group-by scene`), earlier-culled and favourited / star-rated / kept photos; `--copy-keepers` copies every
  non-rejected in-scope frame with its same-stem RAW / sidecar companions, never a rejected one's.
- **The lead of a burst or duplicate group follows what was decided about its photos.**
  `utils/selection.py` prefers kept photos, then unrejected ones, then the score; every pass and join picks
  through it. `decisions_sql(accounts)` says whose decisions count: with user accounts a photo that one of them
  kept, and no rejection; without them only the marks of the photo's own row. The names come from
  `accounts_in_use()` in a pass and `get_account_names()` in the viewer, so the marks that removed accounts left
  behind count nowhere. A new writer of culling decisions ends with
  `follow_decisions` (`api/db_helpers.py`), once for the whole action, as the confirms, the sweep and undo do:
  the gallery hides rejected photos and all but the leads, so a rejected lead hides its group.
- **ExifTool options can run commands, so a photo must never supply one.** A file name reaches ExifTool only
  through `run_exiftool_process`, `run_exiftool_once` (`utils/exiftool_process.py`) or, where
  `fits_argument_line` allows it, the running reader of `ExifToolBatch`. On Windows it must never be on a
  command line, not even after `--`: full-width quotes and spaces become real ones there. Text read from a
  file (a tag or group name) becomes an option only after a check for plain ASCII, and never says which photo
  a result belongs to.
- **Every model the viewer runs on MPS takes `api.model_cache.accelerator_lock(device)`** around
  both its load and its inference. PyTorch's MPS backend is not thread-safe and all models share the
  one device, so two unlocked ones running together (two searches, a search and a saliency overlay)
  abort the whole viewer inside Metal with no Python traceback. Take a model's own lock first and
  this one second; on CUDA and CPU it is a no-op.
- **Every model the viewer loads or runs with torch, on any device, does so inside `model_load()` or
  `model_run()`** (`api/model_cache.py`), taken after `accelerator_lock`. While transformers builds a
  model it changes the default number type, `torch.linspace` and `tie_weights` for the whole process: a
  model loading or computing at that moment gives garbled captions and wrong masks, and two overlapping
  loads leave the change in place until the viewer stops. Nothing inside `model_run()` may load a model
  (the overlay leaves it when OpenVINO fails, and then loads PyTorch) or take one of these locks.
- **A cached viewer model is loaded and run inside its `IdleModel.use()`** (`api/model_cache.py`).
  A timer (`performance.viewer_model_idle_minutes`) and every scan started from the viewer drop the
  models nobody is using, so code that keeps a model past its `use()` block keeps its memory too, and
  a new cached model must be registered with `register_idle_model`. The caption translator, which
  runs on the CPU, is the one exception.
- **`/api/frame/*` ids are signed rowids, never filesystem paths**, and `/dav` authenticates with
  HTTP Basic against `upload.*` — never a user session or JWT — with every path realpath-contained
  to `upload.inbox_dir`.
- **`not_junk` and `other` are stored sentinels, not absences.** They mark a photo as *evaluated
  and clean*, which is what lets `--detect-junk` / `--detect-moments` scope to genuinely
  unevaluated rows instead of re-reading the whole library each run.
- **Known limitation — `path_prefix` does not scope everything.** The sidebar sliders (apertures,
  focal lengths, metric ranges), `/api/stats/metric_distribution` and `/api/stats/categories/*`
  (breakdown, weights, correlations, overlap) stay library-wide. A new read that answers from an
  index without the path takes `path_prefix` through `folder_scope` (`api/db_helpers.py`), the
  others through `folder_filter_clause`.
- **Known limitation — `api/types.py` builds the gallery type dropdown at import time**, so a
  category-priority reorder only restyles its ordering after a server restart. Filtering itself
  is unaffected.

### Key Implementation Details

- **Embeddings:** SigLIP 2 NaFlex SO400M (1152-dim, 12gb/16gb/24gb, native aspect ratio via `transformers`) or CLIP ViT-L-14 (768-dim, legacy/8gb via `open_clip`)
- **Quality:** TOPIQ (0.93 SRCC), HyperIQA (0.90), DBCNN (0.90), MUSIQ (0.87)
- **Supplementary PyIQA:** TOPIQ IAA (aesthetic merit), TOPIQ NR-Face (face quality), LIQE (quality + distortion diagnosis)
- **Composition:** SAMP-Net for pattern detection (8 patterns: top_bottom, left_right, diagonal_down, diagonal_up, surround, quarter, cross, rule_of_thirds)
- **Subject saliency:** BiRefNet_dynamic (`ZhengPeng7/BiRefNet_dynamic`) via `transformers` — subject sharpness, prominence, placement, background separation
- **Faces:** InsightFace buffalo_l for detection with 106-point landmarks and recognition embeddings
- **Tagging:** CLIP similarity (legacy/8gb), Qwen3.5-2B (12gb/16gb), Qwen3.5-4B (24gb)
- Face recognition uses HDBSCAN clustering on embeddings (standalone hdbscan library)
- Percentile normalization: scales metrics so 90th percentile maps to 10.0
- Burst detection groups similar photos within configurable time windows

### Key Configuration Defaults

Every key and its default is in [docs/CONFIGURATION.md](docs/CONFIGURATION.md) — do not
duplicate the table here; it drifted from the shipped defaults twice before it was removed.
Only the defaults that routinely surprise are worth carrying:

| Key | Default | Why it surprises |
|-----|---------|------------------|
| `viewer.defaults.hide_bursts` / `hide_duplicates` / `hide_brackets` / `hide_panoramas` | `true` | The gallery hides most of a set **by default**, so a bug in a hide clause makes photos vanish rather than duplicate |
| `viewer.edition_password` | `""` | Empty means every edition-gated write and on-demand generation is refused — the shipped config is read-only until a password is set |
| `narrative_moments.caption_min_confidence` | `0` | `0` means *no* gate, not "reject everything" |
| `viewer.moment_confidence_min` | `0` | Same inversion: `0` = never dim |
| `piaa_prior.enabled` | `false` | Validation-gated; the 2026-07-07 experiment failed the ship criterion — keep it off |
| `frame.tokens` / `upload.username` | `[]` / `""` | Empty means the whole feature 404s, not that it is unauthenticated |
| `auto_retrain.idle_seconds` | `60` | The retrain is *armed* at `threshold` but only fires after this much quiet, so it never lands mid-rating-burst |
| `panorama_detection.min_frames` | `8` | The strongest discriminator — every confirmed non-panorama was ≤ 6 frames |
