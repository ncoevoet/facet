# Configuration Reference

> 🌐 **English** · [Français](fr/CONFIGURATION.md) · [Deutsch](de/CONFIGURATION.md) · [Italiano](it/CONFIGURATION.md) · [Español](es/CONFIGURATION.md) · [Português](pt/CONFIGURATION.md) · [简体中文](zh/CONFIGURATION.md)

Every setting ships in `config/scoring_config.default.json`. Your own `scoring_config.json` overrides it key by key — see [Defaults and your override](#defaults-and-your-override). After a change, run `python facet.py --recompute-average` to update scores (no GPU needed).

## Table of Contents

- [Defaults and your override](#defaults-and-your-override)
- [Users](#users)
- [Scanning](#scanning)
- [Categories](#categories)
- [Scoring Contexts](#scoring-contexts)
- [Scoring](#scoring)
- [Thresholds](#thresholds)
- [Composition](#composition)
- [EXIF Adjustments](#exif-adjustments)
- [Exposure](#exposure)
- [Penalties](#penalties)
- [Normalization](#normalization)
- [Models](#models)
- [Quality Assessment Models](#quality-assessment-models)
- [Processing](#processing)
- [RAW Decode](#raw-decode)
- [HDR PQ Tone Mapping](#hdr-pq-tone-mapping)
- [Burst Detection](#burst-detection)
- [Usage Statistics](#usage-statistics)
- [Burst Scoring](#burst-scoring)
- [Duplicate Detection](#duplicate-detection)
- [Face Detection](#face-detection)
- [Face Clustering](#face-clustering)
- [Face Processing](#face-processing)
- [Monochrome Detection](#monochrome-detection)
- [Tagging](#tagging)
- [Standalone Tags](#standalone-tags)
- [Analysis](#analysis)
- [Viewer](#viewer)
- [Performance](#performance)
- [Storage](#storage)
- [Plugins](#plugins)
- [Add-ons](#add-ons)
- [Capsules](#capsules)
- [Similarity Groups](#similarity-groups)
- [Scenes](#scenes)
- [OCR](#ocr)
- [Timeline](#timeline)
- [Map](#map)
- [Translation](#translation)

---

## Defaults and your override

`scoring_config.json` holds **only what you changed**. Facet resolves it on top of `config/scoring_config.default.json`, so anything you leave out keeps the shipped value. A new install has no `scoring_config.json` and runs on the defaults.

### Where the file lives

- **Docker:** `./facet-config/scoring_config.json` on the host, `/config/scoring_config.json` in the container (`FACET_CONFIG`). The entrypoint creates it on the first `docker compose up`. See [Docker settings you can change](INSTALLATION.md#docker-settings-you-can-change).
- **Native:** the viewer reads `$FACET_CONFIG`, or `scoring_config.json` in the install root. The CLI looks at `--config`, then `$FACET_CONFIG`, then `scoring_config.json` in the working directory, then the install root.
- The file does not exist until the first config write. You can create it yourself with only the keys you change, for example just the `immich` block ([Immich setup](IMMICH.md#where-the-config-lives)).
- Never edit `config/scoring_config.default.json`. Upgrades replace it, and your edits there would be lost.

The viewer reads the file when it starts and again only after its own saves. After a hand edit, restart it (Docker: `docker compose restart facet`). Each CLI command reads the file when it runs, so it needs no restart.

To raise the aesthetic weight for portraits and set an edition password, the whole file is:

```json
{
  "viewer": { "edition_password": "your-password" },
  "categories": [ ... ]
}
```

How the two files combine:

- **Objects merge key by key.** `{"performance": {"mmap_size_mb": 4096}}` changes that one setting; `cache_size_mb` and every other `performance` key keep their shipped values.
- **Arrays replace wholesale.** A `categories` array in your file replaces the shipped one entirely. Order matters (`categories` is first-match-wins, `scoring_contexts.*.promote` is read in order), and leaving a category out of your array deletes it.

To change one weight in one category, copy the whole `categories` array from `config/scoring_config.default.json`, edit it, and keep it in your file.

### Upgrading an existing install

Nothing to do: a full `scoring_config.json` from an earlier release still works. Any Facet write to the file (saving weights or priorities in the viewer, a panorama-threshold change, the first login that upgrades a plaintext password, a scan where `validate_weights` corrects weights) rewrites it as an override and drops every key that matches the shipped default.

To compact it on demand, with a `0600` backup copy taken first:

```bash
python database.py --compact-config
```

The result resolves to exactly the same configuration.

> **Note:** A value equal to the shipped default does not stay in your file. If a later release changes that default, your behaviour changes too. To pin a value, it must differ from the default.


## Users

Optional multi-user mode. When the `users` key holds at least one user, per-user login replaces single-password auth.

```json
{
  "users": {
    "alice": {
      "password_hash": "salt_hex:dk_hex",
      "display_name": "Alice",
      "role": "superadmin",
      "directories": ["/volume1/Photos/Alice"]
    },
    "bob": {
      "password_hash": "salt_hex:dk_hex",
      "display_name": "Bob",
      "role": "user",
      "directories": ["/volume1/Photos/Bob"]
    },
    "shared_directories": [
      "/volume1/Photos/Family",
      "/volume1/Photos/Vacations"
    ]
  }
}
```

### User fields

| Field | Type | Description |
|-------|------|-------------|
| `password_hash` | string | PBKDF2-HMAC-SHA256 hash (`salt_hex:dk_hex`), generated by `--add-user` |
| `display_name` | string | Shown in the UI header |
| `role` | string | `user`, `admin`, or `superadmin` |
| `directories` | array | This user's private photo directories (matching: see [Shared directories](#shared-directories)) |

### Shared directories

`shared_directories` (a sibling of the user objects) lists directories every user can see. Entries in `directories` and `shared_directories` are compared with the paths the scanner stored:

- ASCII case is ignored on Windows and macOS, and for UNC or drive-letter entries on any host.
- Elsewhere (Linux, for example) case matters: write each entry exactly as the scanner stored it.
- Not handled: non-ASCII case differences, and a mapped drive the host cannot resolve.
- A blank entry grants nothing.

### Roles

| Role | View own + shared | Rate/favorite | Manage persons/faces | Trigger scans |
|------|:-:|:-:|:-:|:-:|
| `user` | yes | yes | no | no |
| `admin` | yes | yes | yes | no |
| `superadmin` | yes | yes | yes | yes |

### Adding users

Users are created from the CLI only; there is no registration UI or API:

```bash
python database.py --add-user alice --role superadmin --display-name "Alice"
# Prompts for password, writes hash to scoring_config.json
```

Then edit `scoring_config.json` to set their `directories`.

### Backward compatibility

- No `users` key = single-user mode (unchanged behavior).
- `viewer.password` and `viewer.edition_password` are ignored in multi-user mode.
- Existing ratings in the `photos` table stay for single-user mode; `--migrate-user-preferences` copies them.

---

## Scanning

Controls which directories the scan visits.

```json
{
  "scanning": {
    "skip_hidden_directories": true,
    "skip_directories": ["@eaDir", "#recycle", "#snapshot", "@Recycle", "*.photoslibrary"],
    "skip_raw": false
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `skip_hidden_directories` | `true` | Skip directories whose name starts with `.` |
| `skip_directories` | `["@eaDir", "#recycle", "#snapshot", "@Recycle", "*.photoslibrary"]` | Folder-name globs skipped at any depth |
| `skip_raw` | `false` | Skip camera RAW files during directory scans |

Notes on `skip_directories`:
- Globs use `fnmatch`, are case-sensitive and match the folder name only.
- Defaults cover Synology `@eaDir` (its `SYNOPHOTO_THUMB_*.jpg` thumbnails), `#recycle`, `#snapshot`, QNAP `@Recycle`, and Apple Photos libraries (`*.photoslibrary`), whose originals and derivatives would otherwise be scanned as duplicates of photos you keep elsewhere.
- Your list replaces the default; `[]` disables name skipping. The scan root is never skipped.
- Photos already indexed from these folders stay in the database.

---

## Categories

Array of category definitions. See [Scoring](SCORING.md) for the full category guide.

Each category has:
- `name` - Category identifier
- `priority` - Lower = higher priority (evaluated first)
- `filters` - Conditions for matching
- `weights` - Scoring metric weights (must sum to 100)
- `modifiers` - Behavior adjustments
- `tags` - CLIP vocabulary for tag-based matching

> **Form & color-harmony weights.** Every category's `weights` has five keys filled by `--recompute-form`: `symmetry_percent`, `balance_percent`, `edge_entropy_percent`, `fractal_percent` and `color_harmony_percent`. They ship at `0`, so scores do not change until you weight one (then run `--recompute-average`). Weights still sum to 100.

> **`quality_percent` counts toward `aesthetic`.** Quality has no score of its own, so `quality_percent` is added to `aesthetic_percent` before scoring. See [SCORING.md](SCORING.md).

> **The shipped `astro` category needs a dark frame.** Besides one of its tags, it requires `luminance_max: 0.30` (mean luminance at most 0.30), so a bright scene tagged `aurora` or `stars` is not `astro`. If your `scoring_config.json` has its own `categories` array, its `astro` entry does not get this filter: add `"luminance_max": 0.30` under `astro.filters`, or delete the array. `python facet.py --doctor` prints a "Config notice" when `astro` has no `luminance_max`. Then run `--recompute-average` (after an upgrade: `--recompute-silhouette` first, then `--recompute-average` twice; see [COMMANDS.md](COMMANDS.md)).

---

## Scoring Contexts

A scoring context changes which category wins for one album or photo. It promotes a few categories to the front of the global `categories` order and excludes others; the rest keep their priority order. Use it when the global order picks the wrong category for a shoot: a backlit dance frame tagged `sports` is caught by `silhouette` (priority 42) before `sports` (priority 71). Weight sliders cannot fix this, because they only change how the selected category scores.

```json
{
  "scoring_contexts": {
    "default": {
      "label_key": "comparison.context.default",
      "promote": [],
      "excluded": [],
      "suggest_from_moments": []
    },
    "action_stage": {
      "label_key": "comparison.context.action_stage",
      "promote": ["sports", "concert", "candid"],
      "excluded": ["silhouette"],
      "suggest_from_moments": ["sports", "concert", "nightlife"]
    }
  }
}
```

| Field | Description |
|-------|-------------|
| `label_key` | i18n key for the context's display name |
| `promote` | Categories moved to the front of the evaluation order, in the order given |
| `excluded` | Categories never matched under this context |
| `suggest_from_moments` | `narrative_moment` values that suggest this context for an album (`GET /api/albums/{id}/suggested_context`, see [VIEWER.md](VIEWER.md)) |

**Effective order** = `promote` (in order) → the global priority order without promoted and excluded names → `default` (the catch-all, priority 999) last.

- A name in both `promote` and `excluded` is excluded.
- `default` can never be promoted or excluded.
- No context, or an unknown name, uses the plain global order (an unknown name logs a warning).
- `python facet.py --validate-categories` reports unknown category names, names in both lists, and `suggest_from_moments` entries that are not keys of `narrative_moments.event_types.<default_event_type>`. Typos are otherwise silent.

Shipped presets (`default` is empty, so nothing changes until you assign a context):

| Context | Promotes | Excludes | Suggested from moments |
|---------|----------|----------|------------------------|
| `default` | — | — | — |
| `action_stage` | `sports`, `concert`, `candid` | `silhouette` | `sports`, `concert`, `nightlife` |
| `party_event` | `group_portrait`, `candid`, `food` | — | `celebration`, `group_gathering`, `dining` |
| `portrait_session` | `portrait`, `portrait_bw`, `fashion` | — | `portrait`, `children` |
| `wildlife` | `wildlife` | — | `nature_wildlife`, `pets` |
| `landscape` | `landscape`, `golden_hour`, `blue_hour` | — | `scenic_landscape`, `mountains`, `snow_winter` |
| `motorsport` | `sports`, `vehicle` | `silhouette` | `sports`, `road_vehicle` |

### Adding your own context

Add a key under `scoring_contexts` and it works like a shipped preset: you can assign it to an album and edit it in the **Scoring Context** tab.

```json
{
  "scoring_contexts": {
    "dance_comp": {
      "label_key": "comparison.context.dance_comp",
      "promote": ["sports", "concert"],
      "excluded": ["silhouette", "fashion"],
      "suggest_from_moments": ["sports"]
    }
  }
}
```

If `label_key` has no translation, the picker shows the context's **`name`** (e.g. `dance_comp`). Add the key to every `i18n/translations/*.json` bundle for a localized label.

### Editing a context

In the viewer's **Scoring Context** tab (edition-gated, `PUT /api/config/scoring_contexts/{name}`), drag or move categories into the promoted list, click a category to toggle its exclusion, then save.

- Only `promote` and `excluded` are editable; `label_key`, `suggest_from_moments` and other contexts are left as they were.
- A save is refused when the context doesn't exist, when an entry isn't an existing category, when `default` is in either list, or when `promote` repeats a name. A name in both lists is accepted (`excluded` wins); a repeat inside `excluded` is collapsed.
- Each save keeps a timestamped `.backup.<timestamp>` copy of the config.
- Editing a context does not re-categorize photos: run a recompute afterward (see [Changing priorities requires a recompute](#reordering-the-global-priority)). The tab has a **Recompute now** button.

### Assigning a context

Assign a context **per album** with `PUT /api/albums/{id}/scoring_context` (edition-gated).

- It applies to every photo in the album at that moment, except photos whose context you set by hand.
- A photo added to a manual album later inherits the context. A new photo matching a smart album's filter does not; call `PUT` again to re-apply.
- A smart album uses its saved filter, not the gallery's hide toggles, so it can cover more photos than its gallery view shows.
- `DELETE /api/albums/{id}/scoring_context` removes the context from the photos this album set. Manual choices stay.
- Removing photos from an album (`DELETE /api/albums/{id}/photos`) removes this album's context from them. A photo still in another album with a context takes that album's context.
- `GET /api/albums/{id}/suggested_context` proposes a context from the album's dominant `narrative_moment`, through `suggest_from_moments`. It changes nothing.

For one stubborn photo, use a **category override**: `POST /api/comparison/override_category` (edition-gated) sets the category directly, and `POST /api/comparison/clear_category_override` removes it. An override wins over any context.

Overrides and contexts survive rescans. A numeric filter still fails when its EXIF value is missing, whatever the context — see [Scoring — the missing-EXIF trap](SCORING.md#the-missing-exif-trap).

### Reordering the global priority

`GET|POST /api/config/category_priorities` (edition-gated) reads and saves the global order that every context starts from. The viewer reorders the existing priority numbers rather than renumbering them.

- `default` (priority 999) stays last and cannot be moved.
- A category with a missing or duplicate priority gets a fresh value past the current maximum on save.
- Each save keeps a timestamped `.backup.<timestamp>` copy of `scoring_config.json`; the 20 most recent are kept.

**Changing priorities requires a recompute.** A reorder does not change any photo's stored `category`. Run `python facet.py --recompute-average`, or start `POST /api/scan/recompute` from the viewer (edition-gated) and follow `GET /api/scan/recompute_status`.

- A recompute and a scan cannot run at the same time: the CLI refuses, and the viewer reports which job holds the library.
- Two scans started from a terminal only get a warning (`--resume` refuses).
- With `normalization.per_category` enabled, a recompute may need to run twice — see [Normalization](#normalization).

---

## Scoring

```json
{
  "scoring": {
    "score_min": 0.0,
    "score_max": 10.0,
    "score_precision": 2
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `score_min` | `0.0` | Minimum possible score |
| `score_max` | `10.0` | Maximum possible score |
| `score_precision` | `2` | Decimal places for scores |

---

## Thresholds

Scoring thresholds. Only `blink_penalty_percent` is left. Whether a photo is a portrait, a night shot or a long exposure is decided by each category's `filters` (see [Categories](#categories)), not by this block.

```json
{
  "thresholds": {
    "blink_penalty_percent": 50
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `blink_penalty_percent` | `50` | Score multiplier when blink detected (0.5x) |

---

## Composition

Rule-based composition scoring (used when SAMP-Net is not active).

```json
{
  "composition": {
    "power_point_weight": 2.0,
    "line_weight": 1.0
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `power_point_weight` | `2.0` | Weight for rule-of-thirds placement |
| `line_weight` | `1.0` | Weight for leading lines |

---

## EXIF Adjustments

Automatic scoring adjustments based on camera settings.

```json
{
  "exif_adjustments": {
    "iso_sharpness_compensation": false,
    "aperture_isolation_boost": true
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `iso_sharpness_compensation` | `false` | Adds 0.5 points of technical sharpness for each doubling of the ISO above 800. Off by default: noise already raises the measured sharpness, so the addition can put a noisy, soft photo above a clean, sharp one. After a change, run `python facet.py --recompute-average`; the original files are not needed |
| `aperture_isolation_boost` | `true` | Boost isolation for wide apertures (f/1.4-f/2.8) |

---

## Exposure

Controls exposure analysis and clipping detection.

```json
{
  "exposure": {
    "shadow_clip_threshold_percent": 15,
    "highlight_clip_threshold_percent": 10,
    "silhouette_detection": true
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `shadow_clip_threshold_percent` | `15` | Flag if > 15% of the pixels are very dark (luminance below 30 on the 0–255 scale) |
| `highlight_clip_threshold_percent` | `10` | Flag if > 10% of the pixels are very bright (luminance 225 or above) |
| `silhouette_detection` | `true` | When `true`, a photo flagged `is_silhouette` skips the clipping penalty in its aggregate score. The flag itself is not configurable: it comes from a fixed, face-aware rule (see [SCORING.md](SCORING.md)) |

---

## Penalties

Score penalties for technical issues.

```json
{
  "penalties": {
    "noise_sigma_threshold": 4.0,
    "noise_max_penalty_points": 1.5,
    "noise_penalty_per_sigma": 0.3,
    "oversaturation_threshold": 0.9,
    "oversaturation_penalty_points": 0.5
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `noise_sigma_threshold` | `4.0` | Noise above this triggers penalty |
| `noise_max_penalty_points` | `1.5` | Maximum noise penalty |
| `noise_penalty_per_sigma` | `0.3` | Points per sigma above threshold |
| `oversaturation_threshold` | `0.9` | Mean saturation threshold |
| `oversaturation_penalty_points` | `0.5` | Oversaturation penalty |

**Noise penalty formula:**
```
penalty = min(noise_max_penalty_points, (noise_sigma - threshold) * noise_penalty_per_sigma)
```

---

## Normalization

Controls how raw metrics are scaled to 0-10 scores.

```json
{
  "normalization": {
    "method": "percentile",
    "percentile_target": 90,
    "per_category": true,
    "category_min_samples": 50
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `method` | `"percentile"` | Normalization method |
| `percentile_target` | `90` | 90th percentile = score of 10.0 |
| `per_category` | `true` | Category-specific normalization |
| `category_min_samples` | `50` | Minimum photos for per-category |


> **Note:** With `per_category` enabled, one recompute does not settle. Percentiles are grouped by each photo's *stored* category before the recompute re-assigns it. After a change that moves photos between categories (priorities, a scoring context, a category override), run `--recompute-average` twice.

---

## Models

Selects which models are used per VRAM profile.

```json
{
  "models": {
    "vram_profile": "auto",
    "keep_in_ram": "auto",
    "profiles": {
      "legacy": {
        "aesthetic_model": "clip-mlp",
        "clip_config": "clip_legacy",
        "composition_model": "samp-net",
        "tagging_model": "clip",
        "supplementary_pyiqa": ["topiq_iaa", "topiq_nr_face", "liqe"],
        "saliency_enabled": true,
        "description": "CPU: CLIP-MLP aesthetic + SAMP-Net composition + CLIP tagging + TOPIQ IAA/NR-Face/LIQE + BiRefNet saliency (8GB+ RAM; saliency/IQA are slower on CPU)"
      },
      "8gb": {
        "aesthetic_model": "clip-mlp",
        "clip_config": "clip_legacy",
        "composition_model": "samp-net",
        "tagging_model": "clip",
        "supplementary_pyiqa": ["topiq_iaa", "topiq_nr_face", "liqe"],
        "saliency_enabled": true,
        "keep_loaded": ["insightface"],
        "description": "CLIP-MLP aesthetic + SAMP-Net composition + CLIP tagging + TOPIQ IAA/NR-Face/LIQE + BiRefNet saliency (6-11.5GB VRAM)"
      },
      "12gb": {
        "aesthetic_model": "topiq",
        "clip_config": "clip",
        "composition_model": "samp-net",
        "tagging_model": "qwen3.5-2b",
        "supplementary_pyiqa": ["topiq_iaa", "topiq_nr_face", "liqe"],
        "saliency_enabled": true,
        "keep_loaded": ["samp_net", "insightface"],
        "description": "Same models as 16gb (TOPIQ aesthetic + SigLIP 2 embeddings + Qwen3.5-2B tagging), planned as 3 passes by default for 11.5-14GB VRAM"
      },
      "16gb": {
        "aesthetic_model": "topiq",
        "clip_config": "clip",
        "composition_model": "samp-net",
        "tagging_model": "qwen3.5-2b",
        "supplementary_pyiqa": ["topiq_iaa", "topiq_nr_face", "liqe"],
        "saliency_enabled": true,
        "keep_loaded": ["samp_net", "insightface"],
        "description": "TOPIQ aesthetic + SigLIP 2 embeddings + Qwen3.5-2B tagging (~14GB VRAM)"
      },
      "24gb": {
        "aesthetic_model": "topiq",
        "clip_config": "clip",
        "composition_model": "samp-net",
        "tagging_model": "qwen3.5-4b",
        "supplementary_pyiqa": ["topiq_iaa", "topiq_nr_face", "liqe"],
        "saliency_enabled": true,
        "keep_loaded": ["samp_net", "insightface"],
        "description": "TOPIQ aesthetic + SigLIP 2 embeddings + Qwen3.5-4B tagging (~18GB VRAM)"
      }
    },
    "clip": {
      "model_name": "google/siglip2-so400m-patch16-naflex",
      "backend": "transformers",
      "embedding_dim": 1152,
      "tag_threshold_percent": 8,
      "search_threshold_percent": 5
    },
    "clip_legacy": {
      "model_name": "ViT-L-14",
      "pretrained": "laion2b_s32b_b82k",
      "embedding_dim": 768,
      "tag_threshold_percent": 8,
      "search_threshold_percent": 15
    },
    "qwen2_vl": {
      "model_path": "Qwen/Qwen2-VL-2B-Instruct",
      "torch_dtype": "bfloat16",
      "max_new_tokens": 256
    },
    "qwen3_5_2b": {
      "model_path": "Qwen/Qwen3.5-2B",
      "torch_dtype": "bfloat16",
      "max_new_tokens": 100,
      "vlm_batch_size": 4
    },
    "qwen3_5_4b": {
      "model_path": "Qwen/Qwen3.5-4B",
      "torch_dtype": "bfloat16",
      "max_new_tokens": 100,
      "vlm_batch_size": 2
    },
    "saliency": {
      "model": "ZhengPeng7/BiRefNet_dynamic",
      "resolution": "auto",
      "mask_threshold": 0.3,
      "min_subject_pixels": 50
    },
    "samp_net": {
      "model_path": "pretrained_models/samp_net.pth"
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `vram_profile` | `"auto"` | Active profile (`auto`, `legacy`, `8gb`, `12gb`, `16gb`, `24gb`); `FACET_VRAM_PROFILE` overrides it (see below) |
| `keep_in_ram` | `"auto"` | Keep models in RAM between multi-pass chunks (`"auto"`, `"always"`, `"never"`); `auto` checks free RAM first |
| `ram_cache_reserve_gb` | `4.0` (optional, not in the shipped file) | RAM (GB) to leave free beside a cached model under `"auto"` |
| `profiles.*.supplementary_pyiqa` | `["topiq_iaa", "topiq_nr_face", "liqe"]` | PyIQA models to run for this profile (all four profiles run the full set) |
| `profiles.*.saliency_enabled` | `true` (all profiles) | Run BiRefNet subject saliency for this profile |
| `profiles.*.keep_loaded` | `["samp_net", "insightface"]` (12gb, 16gb, 24gb), `["insightface"]` (8gb); absent in legacy | Small models that stay on a CUDA card between chunks; `[]` switches it off (see the notes) |
| `clip.model_name` | `"google/siglip2-so400m-patch16-naflex"` | SigLIP 2 NaFlex embedding model (12gb/16gb/24gb) |
| `clip.backend` | `"transformers"` | `"transformers"` (SigLIP 2 NaFlex) or `"open_clip"` (legacy) |
| `clip.embedding_dim` | `1152` | Embedding dimensions (1152 for SigLIP 2) |
| `clip.tag_threshold_percent` | `8` | Minimum similarity for a **tag** match with the 12gb/16gb/24gb SigLIP 2 tagger (replaces `similarity_threshold_percent`) |
| `clip.search_threshold_percent` | `5` | Minimum similarity for semantic search (`GET /api/search`); whole number `0-50` |
| `clip_legacy.model_name` | `"ViT-L-14"` | Legacy CLIP model (legacy/8gb profiles) |
| `clip_legacy.pretrained` | `"laion2b_s32b_b82k"` | Legacy pre-trained weights |
| `clip_legacy.embedding_dim` | `768` | Legacy embedding dimensions |
| `clip_legacy.tag_threshold_percent` | `8` | Same tag gate for the legacy/8gb CLIP tagger; `tagging.max_tags` caps the count |
| `clip_legacy.search_threshold_percent` | `15` | Semantic-search gate on the legacy/8gb profile; whole number `0-50` |
| `qwen2_vl.model_path` | `"Qwen/Qwen2-VL-2B-Instruct"` | Model for the manual `composition_model: "qwen2-vl-2b"` opt-in (no profile uses it) |
| `qwen3_5_2b.model_path` | `"Qwen/Qwen3.5-2B"` | Tagging model for 12gb/16gb profiles |
| `qwen3_5_2b.vlm_batch_size` | `4` | Images per VLM inference batch |
| `qwen3_5_4b.model_path` | `"Qwen/Qwen3.5-4B"` | Tagging model for 24gb profile |
| `qwen3_5_4b.vlm_batch_size` | `2` | Images per VLM inference batch |
| `qwen2_5_vl_7b.model_path` | `"Qwen/Qwen2.5-VL-7B-Instruct"` | Older tagging model, used only when a profile sets `tagging_model: "qwen2.5-vl-7b"` (`vlm_batch_size` `2`). Deprecated: prefer `qwen3.5-2b` or `qwen3.5-4b` |
| `qwen3_vl_2b.model_path` | `"Qwen/Qwen3-VL-2B-Instruct"` | Older tagging model, used when a profile sets `tagging_model: "qwen3-vl-2b"`, and by `--recompute-tags-vlm` on the profiles that tag with CLIP (`legacy`, `8gb`); `vlm_batch_size` `4`. Deprecated as well |
| `saliency.model` | `"ZhengPeng7/BiRefNet_dynamic"` | BiRefNet saliency model |
| `saliency.resolution` | `"auto"` | Side in pixels of the square in which the model reads the photo. `"auto"`: `1024`, and `768` on the processor of an x86-64 Windows or Linux PC. `--recompute-saliency` reads stored thumbnails, always at `1024`. A number applies everywhere |
| `saliency.mask_threshold` | `0.3` | Sigmoid threshold for the binary subject mask |
| `saliency.min_subject_pixels` | `50` | Minimum subject pixels to count a subject as detected |
| `samp_net.model_path` | `"pretrained_models/samp_net.pth"` | SAMP-Net weights. A value starting with `pretrained_models/` names the models folder (`FACET_MODELS_DIR`, default `<install>/pretrained_models`); absolute paths are used as is |

Notes:
- **`ram_cache_reserve_gb`:** a model is kept only while free RAM exceeds its size plus this reserve. On a CUDA GPU that size is the weights it held on the card; on CPU and Apple MPS it is the RAM the model needs to run there. Q-ReAlign is kept on a CUDA GPU; on CPU and MPS only in commercial licensing mode. `"always"` skips the check; `"never"` caches nothing. It must be a number >= 0, or the scan stops at startup. Under memory pressure the cache releases the model needed farthest in the future first (see [How Multi-Pass Works](#how-multi-pass-works)).
- **`keep_loaded`:** CUDA only. These models stay on the card between chunks instead of being loaded for each one. Only models of the last pass can stay: `samp_net`, `insightface`, `saliency`, `topiq_iaa`, `topiq_nr_face`, `liqe`. When the whole scan is planned as one pass, all of its models stay, the tagger too, unless the list is empty. The first chunk loads everything as usual and shows what each pass needs. The models stay only while every pass leaves a tenth of the card free beside them, at least 1.5 GiB, and a sixteenth of the card more to begin with. `nvidia-smi` is asked after every pass, so memory used by other programs counts. With too little room, without an answer from `nvidia-smi`, after any out-of-memory error or when a model does not load, they are unloaded and every chunk loads its models again for the rest of the scan; the log says why, once. A scan planned as one pass goes on with several passes in these cases, and also when there is too little room before its first load; there the listed models may stay loaded, except after an out-of-memory error or a failed load. An optional model that does not load alone on the card either is skipped and does not change the plan. Cards under 7 GB, the CPU and Apple MPS never keep a model on the card this way. A step that runs out of memory starts again without the other models in two cases: in a scan planned as one pass, and beside the kept models in any pass but the last. Scores are the same either way.
- **Tag vs search thresholds:** `tag_threshold_percent` gates tagging (scan, `--recompute-tags`, `tag_existing.py`). `search_threshold_percent` is the default of the gallery's 0-50% search slider (`search_threshold_default` in `/api/config`). The SigLIP default `5` favours recall: on a 34-photo sample it kept all 21 true matches and let 3 of 13 non-matches through.

**Semantic search and a library embedded under a different profile:** `GET /api/search` picks the text encoder and its `search_threshold_percent` from whichever of `clip` / `clip_legacy` matches the *stored* embedding dimension, not the active `vram_profile`. A library embedded with 768-dim CLIP and browsed on a 16gb box therefore searches with `clip_legacy`. If the stored dimension matches neither block, the active profile's block is used.

### VRAM Auto-Detection

When `vram_profile` is `"auto"` (default), Facet detects GPU VRAM at startup and picks the largest profile that fits:

| Detected VRAM | Selected Profile |
|---------------|------------------|
| ≥ 20GB | `24gb` |
| ≥ 14GB | `16gb` |
| ≥ 11.5GB | `12gb` |
| ≥ 6GB | `8gb` |
| No GPU | `legacy` (uses system RAM) |

A CUDA GPU counts only when PyTorch can see it. With no visible device (for example `CUDA_VISIBLE_DEVICES=''`), the scan runs on the CPU, reports 0 GB of VRAM and selects `legacy`. `FACET_DEVICE=cuda` with no visible device stops with "FACET_DEVICE=cuda was requested, but that device is not available".

**A 12GB card is picked automatically.** From 11.5GB up to (not including) 14GB, auto-detect selects `12gb`, which runs the same models as `16gb` (SigLIP 2, TOPIQ, Qwen3.5-2B tagging and saliency), so a library stays interchangeable between a 12GB and a 16GB machine. Cards below 11.5GB, such as an 11.0GB GTX 1080 Ti or a 10GB card, stay on `8gb`. The models run in three passes by default (see [Dynamic Pass Grouping](#dynamic-pass-grouping)). A photo saliency still cannot score stores NULL and logs an ERROR.

> **Warning:** Switching an existing `8gb` library to `12gb` / `16gb` changes the embedding model (CLIP ViT-L-14 768-dim → SigLIP 2 1152-dim). Rescan or run `--recompute-embeddings`, or the library mixes two embedding sizes. Until then, search behaves as described under *Semantic search and a library embedded under a different profile* in [Models](#models).

### `FACET_VRAM_PROFILE` environment override

`FACET_VRAM_PROFILE` overrides `models.vram_profile` at load time, so one mounted config can serve every Docker profile. Accepted values: `auto`, `legacy`, `8gb`, `12gb`, `16gb`, `24gb`; anything else is ignored with a warning. The Docker Compose overlays (`docker-compose.{legacy,8gb,12gb,16gb,24gb}.yml`) set it for you.

The override is never written back to `scoring_config.json`. A `vram_profile` you set in the file still applies when the variable is unset.

```bash
FACET_VRAM_PROFILE=8gb python facet.py /path/to/photos
```

---

## Quality Assessment Models

Selects the model that scores image quality/aesthetics, via the [pyiqa](https://github.com/chaofengc/IQA-PyTorch) library.

```json
{
  "quality": {
    "model": "auto",
    "prefer_llm": false
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `model` | `"auto"` | Quality model: `auto`, `topiq`, `hyperiqa`, `dbcnn`, `musiq`, `clip-mlp`. `auto` uses `topiq`. |
| `prefer_llm` | `false` | Prefer an LLM-based scorer when one is available |

### Available Quality Models

SRCC = Spearman Rank Correlation Coefficient on the KonIQ-10k benchmark (1.0 = perfect).

| Model | SRCC | VRAM | Notes |
|-------|------|------|-------|
| `topiq` | 0.93 | ~3.5GB | Default (`auto`); ResNet50 backbone with top-down attention |
| `hyperiqa` | 0.90 | ~2.2GB | Hyper-network, content-adaptive |
| `dbcnn` | 0.90 | ~3.7GB | Dual-branch CNN (synthetic + authentic distortions) |
| `musiq` | 0.87 | ~0.8GB | Multi-scale transformer; handles any resolution |
| `clipiqa+` | 0.86 | ~2.1GB | CLIP with learned quality prompts |
| `clip-mlp` | 0.76 | ~4.3GB | Legacy CLIP ViT-L-14 + MLP head |

### Switching Quality Models

1. Edit `scoring_config.json`:
   ```json
   "quality": {
     "model": "topiq"
   }
   ```

2. Re-score existing photos (optional):
   ```bash
   python facet.py /path --pass quality
   python facet.py --recompute-average
   ```

---

## Processing

GPU batching and multi-pass settings.

```json
{
  "processing": {
    "mode": "auto",
    "gpu_batch_size": 16,
    "ram_chunk_size": 32,
    "num_workers": 4,
    "auto_tuning": {
      "enabled": true,
      "monitor_interval_seconds": 5,
      "tuning_interval_images": 32,
      "min_processing_workers": 1,
      "max_processing_workers": 32,
      "min_gpu_batch_size": 2,
      "max_gpu_batch_size": 32,
      "min_ram_chunk_size": 10,
      "max_ram_chunk_size": 128,
      "memory_limit_percent": 85,
      "cpu_target_percent": 85,
      "metrics_print_interval_seconds": 30
    },
    "thumbnails": {
      "photo_size": 640,
      "photo_quality": 80,
      "face_padding_ratio": 0.3
    }
  }
}
```

### Key Concepts

- **`gpu_batch_size`**: images processed together in one GPU forward pass. Limited by VRAM; auto-tuning lowers it when GPU memory runs over the limit.
- **`ram_chunk_size`**: images held in RAM between model passes (multi-pass only), so each image is read from disk once per chunk. Limited by `memory_limit_percent`. Auto-tuning lowers it at once when memory runs over the limit, and raises it only after a chunk whose *peak* usage stayed below the limit. On macOS, a chunk during which swap use grew by more than 256 MB also lowers it, and it is not raised again for the rest of the scan.

### Settings Reference

| Setting | Default | Description |
|---------|---------|-------------|
| `mode` | `"auto"` | Processing mode: `auto`, `multi-pass`, `single-pass`. Only `single-pass` selects single-pass; `auto` always runs multi-pass |
| `gpu_batch_size` | `16` | Images per GPU batch (VRAM-limited) |
| `ram_chunk_size` | `32` | Images per RAM chunk (multi-pass) |
| `num_workers` | `4` | Image loader threads |
| `load_workers` | `num_workers` | Multi-pass chunk loader threads (capped at 8, `1` = sequential) |
| `raw_decode_concurrency` | `0` (auto) | Max simultaneous RAW decodes; auto-sized from CPU/RAM (1-4), `1` = fully serialized |
| `raw_decode_timeout_seconds` | `120` | Abandon a hung RAW decode after this delay (`0` = disabled); scan fails fast after repeated hangs |
| `exif_prefetch` | `true` | Single-pass mode: prefetch EXIF in background instead of blocking the GPU thread |
| `bytes_per_photo_estimate` | `256000` | Disk space a scan reserves per new photo. A scan refuses to start when the drive of the database has less free; `--force-low-space` skips the check |
| `disk_safety_margin` | `1.2` | Factor applied to that estimate |
| `scan_stale_seconds` | `120` | A recorded scan that has given no sign of life for this long counts as crashed, so `--resume` may take it over |
| **auto_tuning** | | |
| `enabled` | `true` | Enable auto-tuning |
| `monitor_interval_seconds` | `5` | Resource check interval |
| `tuning_interval_images` | `32` | Re-tune every N images |
| `min_processing_workers` | `1` | Minimum loader threads |
| `max_processing_workers` | `32` | Maximum loader threads |
| `min_gpu_batch_size` | `2` | Minimum GPU batch size |
| `max_gpu_batch_size` | `32` | Maximum GPU batch size |
| `min_ram_chunk_size` | `10` | Minimum RAM chunk size |
| `max_ram_chunk_size` | `128` | Maximum RAM chunk size |
| `memory_limit_percent` | `85` | Percentage of the effective memory limit (cgroup limit under a container cap, else host RAM) |
| `cpu_target_percent` | `85` | CPU usage target |
| `metrics_print_interval_seconds` | `30` | Stats print interval |
| **thumbnails** | | |
| `photo_size` | `640` | Stored thumbnail size (pixels) |
| `photo_quality` | `80` | Thumbnail JPEG quality |
| `face_padding_ratio` | `0.3` | Padding around face crops |

### Processing Modes

| Mode | Description |
|------|-------------|
| `auto` | Always runs multi-pass (the default); only `single-pass` selects single-pass |
| `multi-pass` | Sequential model loading (works with limited VRAM) |
| `single-pass` | All models loaded at once (high VRAM); `legacy`/`8gb` profiles only |

On `12gb`/`16gb`/`24gb` (TOPIQ aesthetic), `single-pass` logs a warning and runs multi-pass, except in commercial mode (see [Licensing](#licensing)).

### How Multi-Pass Works

Instead of loading all models at once, multi-pass:

1. Loads images in RAM chunks (default `ram_chunk_size`: 32)
2. For each chunk, runs models sequentially: load model → process chunk → unload model (on a CUDA GPU with enough free memory, the models in [`keep_loaded`](#models) stay loaded)
3. Combines results in a final aggregation pass

Each image is decoded once per chunk and shared by all passes. Passes are grouped to fit the available VRAM, so the larger VLMs run even on small cards.

- Loader threads also compute EXIF, technical metrics, rule-based composition, the perceptual hash and a shared 1024 px copy for the pyiqa models and Q-ReAlign.
- A composition error fails only that photo. It is recorded in `scan_failures` under stage `composition`; retry with `--retry-failed`.
- On a CUDA GPU, a chunk is decoded while the next models load, when free host memory allows and `keep_in_ram` is not `"never"`. Otherwise (and always on CPU and Apple MPS) it is decoded first. Results are identical either way. Once a chunk is decoded, the worker also decodes the first photos of the next chunk while this chunk's models run, as many as free memory, Windows commit headroom and the growth threshold allow (none for the first chunk, with auto-tuning on after a chunk shorter than the memory-monitor interval, with `keep_in_ram: "never"`, or when the RAM cache could not keep the chunk's models); see [COMMANDS.md](COMMANDS.md).
- When memory runs short before a chunk, the RAM cache releases the model needed farthest in the future first, and keeps `ram_cache_reserve_gb` free.
- On a CUDA GPU, the Qwen3-VL and Qwen3.5 taggers and subject saliency prepare the next batch of photos on a background thread while the GPU works on the current one, with at most 512 MiB of RAM beyond `ram_cache_reserve_gb`. A batch with a very large photo (about 77 MP or more, or about 20 MP for a PNG with a transparent colour) is not prepared ahead. When less RAM is free, after an out-of-memory error, or when a model fails to load, the rest of the scan prepares one batch at a time. CPU, Apple MPS and `keep_in_ram: "never"` always do. Results are identical either way.
- On a CUDA GPU, when the photos are on a network drive (SMB or NFS), a background thread reads the next chunk's files while this chunk's models run, at most 1 GB per chunk, and keeps each file open until its photo is decoded. Until then, Windows lets another program write into such a file, but not rename, delete or replace it: a save by ExifTool, or by an editor that replaces the file, fails and the photo stays as it was. The data is in the system's file cache, not in Facet's own memory. Nothing is read ahead from a local drive, with less than 2 GB of memory available, or with `keep_in_ram: "never"`. Results are identical either way.
- The scan summary reports `Plane rebuilds`, `I/O wait (scan thread blocked on decode)` and `Decode wall`.

### Auto-Tuning Behavior

Facet monitors resource usage and adjusts as follows. `memory_limit_percent` is measured against the *effective* memory limit: the cgroup limit under a container cap (Docker `mem_limit`, Podman `--memory`, Kubernetes `resources.limits.memory`), otherwise host RAM. So `85` against an 8GB cap is ~6.8GB.

| Metric | Action |
|--------|--------|
| GPU memory > limit | Reduce `gpu_batch_size` by 25% |
| Memory usage > limit | Reduce `ram_chunk_size` by 25% (immediately) |
| A finished chunk whose peak usage stayed < (limit - 20%) | Increase `ram_chunk_size` by 25% |
| macOS: swap use grew by more than 256 MB during a chunk | Reduce `ram_chunk_size` by 25%, with no further increase for the rest of the scan |
| CPU > target | Suggest fewer workers |
| Queue timeouts > 5% | Suggest more workers |

### Dynamic Pass Grouping

When VRAM allows, several models run in the same pass:

| VRAM | Pass 1 | Pass 2 | Pass 3 |
|---|---|---|---|
| 8GB (`8gb` profile) | CLIP | saliency + TOPIQ IAA + LIQE | TOPIQ NR-Face + SAMP-Net + InsightFace |
| 12GB (`12gb` profile) | Qwen3.5 tagger | SigLIP + saliency + TOPIQ + TOPIQ NR-Face | TOPIQ IAA + LIQE + SAMP-Net + InsightFace |
| 16GB (`16gb` profile) | All models together, and they stay loaded | - | - |
| 24GB (`24gb` profile) | All models together, and they stay loaded | - | - |

The rows are the plans for cards reporting 8.0, 11.7, 15.99 and 23.99 GiB of total VRAM. Models of a pass run one after another, so a pass needs the weights of all its models and the working memory of one. When all models fit, the scan is one pass: from 10.6 GiB with the `8gb` profile, 15.3 GiB with `16gb` and 20.1 GiB with `24gb`. Otherwise no pass takes more than the heaviest model needs alone, in as few passes as that allows: cards from 14 to under 15.3 GiB run the passes of the 12GB row, and cards under 6.4 GiB need four or more. The planner keeps 3 GiB free for CUDA, ONNX Runtime, the desktop and other programs. Before a one-pass scan loads its first model, Facet asks `nvidia-smi` how much card memory is free. If less than a tenth of the card (at least 1.5 GiB) would stay free, or if memory runs out later, the scan goes on with several passes: three on a 16GB card, two on a 24GB card. The log says why. A card reporting 11.5 to under 14 GiB is selected as `12gb` automatically (see [VRAM Auto-Detection](#vram-auto-detection)). The rows leave Q-ReAlign out, as by default; [switched on](#extended-iqa-tier-optional) it adds a model to the plan, and a 16GB card then needs four passes.

### CLI Options

```bash
# Default: auto multi-pass with optimal grouping
python facet.py /path/to/photos

# Force single-pass (all models loaded at once; legacy/8gb profiles only, 12gb/16gb/24gb warn and run multi-pass)
python facet.py /path --single-pass

# Run specific pass only
python facet.py /path --pass quality       # TOPIQ only
python facet.py /path --pass quality-iaa   # TOPIQ IAA (aesthetic merit)
python facet.py /path --pass quality-face  # TOPIQ NR-Face
python facet.py /path --pass quality-liqe  # LIQE (quality + distortion)
python facet.py /path --pass tags          # Configured tagger only
python facet.py /path --pass composition   # SAMP-Net only
python facet.py /path --pass faces         # InsightFace only
python facet.py /path --pass embeddings    # CLIP/SigLIP embeddings only
python facet.py /path --pass saliency      # BiRefNet subject saliency

# List available models
python facet.py --list-models
```

---

## RAW Decode

How RAW files are turned into pixels. Facet uses two profiles:

- **Metrics profile**: the demosaic every score is computed from (and the pixel space of face boxes and `image_width`/`image_height`). One fixed exposure gain for the whole library, no per-frame adaptation.
- **Display profile**: what the stored thumbnail, the gallery and `/image` show. It prefers the camera-embedded preview (the camera's own tone curve and exposure), and falls back to the metrics demosaic.

```json
"raw_decode": {
  "bright": 1.62,
  "prefer_embedded_preview": true,
  "preview_min_sensor_ratio": 0.5,
  "viewer_concurrency": 3,
  "faithful_bracket_render": true
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `bright` | `1.62` | Fixed exposure gain for every demosaic (`1.0` = LibRaw's own level; `1.62` ≈ darktable's +0.7 EV) |
| `prefer_embedded_preview` | `true` | Show the camera preview when there is one; `false` demosaics everything (slower, no camera tone curve) |
| `preview_min_sensor_ratio` | `0.5` | Share of the sensor a preview must cover for `/image` and the 1920 px `/thumbnail` to use it instead of demosaicing; stored thumbnails ignore it. When a JPEG preview passes and a browser shows it like the picture Facet would encode, `/image` sends the camera's file unchanged, with its metadata; shared albums are always re-encoded |
| `viewer_concurrency` | `3` | Max simultaneous RAW demosaics for the viewer's `/image` and `/thumbnail`, separate from `processing.raw_decode_concurrency`. The same number of full-size `/image` conversions of RAW files runs at once, those made from the embedded preview included |
| `faithful_bracket_render` | `true` | Show bracketed frames with no correction (no preview, no `bright` gain); see [below](#bracketed-frames-render-uncorrected) |

Notes:
- `bright` is the one arbitrary constant here. Check it on your library with `--check-raw-rendering` before a large scan.
- Nikon, Pentax, Samsung and Canon CR3 embed a near-full-size preview (0.98-0.99). Panasonic sits at 0.52. Olympus, Fuji, Sony and DNG embed a small one (0.29-0.49), so they demosaic.

### Memory tradeoff

`viewer_concurrency` and `processing.raw_decode_concurrency` are separate budgets. In the worst case both run at once, and each demosaic peaks at roughly 200-400MB. Lower `viewer_concurrency` on a memory-constrained host. In practice only Sony, Fuji, Olympus and DNG files are demosaiced, because the others have a large enough preview: for those the limit only counts when `/image` converts that preview in full size.

### Why there is no auto-brightness

LibRaw's auto-brightness adapts to each frame, so a bracket comes out with every frame at about the same brightness. The fixed gain keeps the real exposure ladder between frames.

Raising `bright` brightens every rendering. Exposure metrics move with it: re-run `--recompute-average` after changing it, and re-scan to rewrite the metrics themselves.

### Bracketed frames render uncorrected

A photo whose `sequence_kind` is `bracket` or `hdr_panorama` is shown with no camera preview and no `bright` gain. Both would clip the highlights you are judging in a bracket. A plain `panorama` is not affected.

Where it applies:
- `/image` (detail view when enlarged, comparison loupe, culling loupe) and `/thumbnail?size=1920` (detail view at Fit), rendered on the fly.
- Gallery tiles and the comparison grid, after `--refresh-thumbnails`.
- `GET /api/download` with `type=original`.

Not affected: `type=raw` (the untouched RAW), `type=darktable` (the edited-look export), `GET /api/photo/cull_preview` (rendered by darktable-cli), and scoring.

Sequence detection runs after a scan, so run `--detect-sequences` first, then `--refresh-thumbnails`, for the tiles to follow.

Set `faithful_bracket_render` to `false` to render brackets like any other photo.

### Migrating a library scanned before this profile

Thumbnails and histograms are stored at scan time, so changing the profile does not change already-scanned photos. `photos.render_version` records which rendering made each stored thumbnail:

- `NULL`: older than the stamp
- `1`: camera preview first, `bright` gain on the demosaic fallback (what every scan stores)
- `2`: no preview and no gain, for a bracketed frame (only `--refresh-thumbnails` stores it)

Only two things update stored thumbnails:
- **A rescan** rewrites the thumbnail and histogram, and always stamps `1`.
- **`--refresh-thumbnails`** rewrites RAW thumbnails and stamps `1` or `2` from the current `sequence_kind`. It rebuilds every row, so re-run it after a `bright` change or a `--detect-sequences` pass.

The detail view is always current; the gallery grid only changes after one of the two above.

The gallery shows a dismissible banner counting photos still on the old rendering. It can lag up to an hour; `python database.py --refresh-stats` updates it at once.

A render that comes back entirely black (for example a truncated Panasonic RW2) is refused, logged with the file name, and retried on a later run.

---

## HDR PQ Tone Mapping

Canon HDR PQ stills (`.HIF`) carry the PQ transfer function (SMPTE ST 2084) over BT.2020 primaries, up to 10,000 nits. The quality models and thumbnails need 8-bit SDR sRGB, so Facet decodes a PQ image at the camera's native bit depth, converts it to sRGB and tone-maps it. This block controls that tone map.

It applies **only** to images whose NCLX colour profile declares the PQ transfer (characteristic 16). SDR HEIF, HLG and JPEG pass through untouched, whatever `enabled` says. Rotated frames (EXIF Orientation other than 1) come out upright, including on the native-depth path: with pillow-heif 1.6 and newer the plane is turned before the tone map.

```json
"hdr_pq_tonemap": {
  "enabled": true,
  "method": "hable",
  "white_point": {
    "mode": "percentile",
    "percentile": 99.99,
    "min_nits": 100.0,
    "max_nits": 1200.0,
    "fixed_nits": 1000.0
  },
  "chroma_preserve": "per_channel"
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Tone-map PQ images to SDR; `false` leaves them dark and washed out (debugging only) |
| `method` | `hable` | Tone curve: `hable` (filmic, as in ffmpeg's `tonemap` filter) or `clip` (linear with hard clip, reference only) |
| `white_point.mode` | `percentile` | How the per-image white point is picked: `percentile`, `max` (brightest pixel) or `fixed` (`fixed_nits`) |
| `white_point.percentile` | `99.99` | Percentile used by `percentile` mode |
| `white_point.min_nits` | `100.0` | Floor for the white point; a dark frame is never normalised below the SDR reference white |
| `white_point.max_nits` | `1200.0` | Ceiling for `percentile` mode; caps how far an unusually bright frame pulls the curve down |
| `white_point.fixed_nits` | `1000.0` | White point used by `fixed` mode |
| `chroma_preserve` | `per_channel` | `per_channel` (brighter, slight hue shift in highlights) or `max_channel` (preserves hue, slightly darker) |

`max` mode lets one hot pixel in a night scene darken the whole frame; `percentile` avoids that.

### Why the white point is per-image

A fixed 100-nit white point clips everything brighter to pure white, and real HDR stills peak at hundreds to thousands of nits. Facet normalises at a per-image white point instead, like ffmpeg (`vf_tonemap.c`). The default p99.99, clamped to 100-1200 nits, keeps highlight texture and ignores isolated hot pixels.

### Why the decode is at the camera's native bit depth

Decoding PQ to 8 bits before tone mapping posterises smooth gradients. Facet asks the HEIF decoder for the file's own depth (10-bit on current cameras) and narrows to 8 bits only after the tone curve. The gain shows on smooth content (clear skies, studio backdrops, heavy bokeh); clipping flags and `exposure_score` are unchanged on real photos. A decoder that cannot supply the native depth falls back to 8 bits.

**References.** PQ EOTF: SMPTE ST 2084:2014. Hable curve and per-frame peak:
ffmpeg `vf_tonemap.c` (John Hable, "Filmic Tonemapping Operators", 2010).
BT.2020 to sRGB matrix: BT.2020-2 / IEC 61966-2-1 with D65. sRGB OETF:
IEC 61966-2-1. NCLX transfer characteristic 16: ISO/IEC 23001-8 / ITU-T H.273.

## Burst Detection

Groups similar photos taken in quick succession.

```json
{
  "burst_detection": {
    "similarity_threshold_percent": 70,
    "time_window_minutes": 0.8,
    "rapid_burst_seconds": 0.4
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `similarity_threshold_percent` | `70` | Image hash similarity threshold |
| `time_window_minutes` | `0.8` | Maximum time between photos |
| `rapid_burst_seconds` | `0.4` | Photos within this auto-grouped |
| `embedding_cosine_threshold` | `0.0` | Optional (not in the shipped file). A burst candidate only joins when the CLIP/SigLIP cosine of the pair is >= this (`0.0` = disabled). A pair where either photo has no embedding, or the two differ in width, is grouped on pHash alone. Loads every embedding into memory while grouping (about `4 x dim` bytes per photo, roughly 460 MB at 100k photos with SigLIP) |

A series goes on after up to two photos that do not match it, so one odd frame does not split it and two subjects photographed in turn give two groups. The next scan that saves new photos also applies this to photos already in the library; `python facet.py --recompute-burst` does so at any time, without the originals.

---

## Update Notifications

Tells edition users when a newer Facet release exists. This is separate from the browser's "a new version is available — Reload" prompt.

- The running version is shown at the bottom of the user menu for everyone who can open the viewer. Clicking it copies the version and build line, for a bug report.
- An image built with `--build-arg FACET_BUILD=<branch>@<commit>` also shows that build line, and so does a Windows MSI install, with the `<branch>@<commit>` it was built from. `/api/config` returns both as `version` and `build`, only to callers who can read the library.
- The server asks GitHub at most once per `interval_days`, with no token or library data. A failed check shows as "no update known".
- Only edition users see the notice, at most once a week per browser.

```json
{
  "updates": {
    "enabled": true,
    "check_url": "https://api.github.com/repos/ncoevoet/facet/releases/latest",
    "interval_days": 7
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | `false` disables the check; nothing is ever requested |
| `check_url` | GitHub latest-release API | Where to look for the newest published release |
| `interval_days` | `7` | How long a result is cached before asking again |

---

## Usage Statistics

Facet switches off the usage statistics of the Hugging Face libraries, of ONNX Runtime, of OpenVINO and of the Angular CLI (used to build the web client). A value you set yourself is kept only if it allows the statistics: `0`, `false`, `no` or `off` for `HF_HUB_DISABLE_TELEMETRY` and `ORT_DISABLE_TELEMETRY`, only `0` for `OPENVINO_TELEMETRY_OPTOUT`. On Windows, ONNX Runtime only lets Facet suppress its non-essential events: a start-up event may still be written, and your Windows diagnostic data setting decides whether it is sent. Facet still connects to Hugging Face, GitHub, Google and other hosts to download models, and may contact Hugging Face again when loading one.

---

## Sequence Detection

Labels exposure brackets so they are not treated as competing takes. The exposure of each frame comes from the stored `f_stop` / `shutter_speed` / `ISO` (`EV = log2(N^2 / t) - log2(ISO / 100)`), so an existing library is labelled without a rescan.

A run is a bracket when its frames:
- come from the same camera, each within `max_gap_seconds` of the previous one;
- keep the same framing (`max_hamming` on the pHash), unless the camera marked both frames as auto bracket (see below);
- form an evenly spaced ladder of distinct exposures in any capture order (base-first `0, -, +` works like dark-to-bright) spanning `min_span_stops`, over at least `min_frames` frames.

Each frame gets `sequence_ev_offset`, its exposure relative to the base frame, signed like a camera's AEB labels (`-2` dark, `+2` bright). The base is the middle rung. With an even frame count, the base is the middle frame that clips fewer ends of its histogram (the earlier one on a tie); an odd set such as `(-2, 0, +2)` always uses its middle frame. When a burst group is exactly one bracket, the gallery shows its base frame.

Run via `--detect-sequences`; it also runs at the end of every scan, after burst grouping.

**The camera's own bracket flag.** A scan stores the EXIF `ExposureMode` of each photo. The pHash of a frame several stops over is as far from the base frame's as an unrelated photo's, so a wide set (±3 or ±6 stops) used to lose its bright frames. When two neighbouring frames both carry `Auto bracket`, the second may match any marked frame of the run. It passes the framing test without a match in two cases: it has blown highlights (by default, more than 10% of its pixels are near white) and is brighter than every marked frame before it; or it is darker than all of them and they all have blown highlights (a set shot bright-first). The time, camera and ladder tests still apply, and a marked frame less than `min_step_stops` from a marked frame already shot starts the next set. Photos scanned before this was stored have no flag until they are scanned again with `--force`; `--backfill-exif-meta` fills it only for photos whose file size is still empty.

**Manual corrections cover brackets too.** Mark a missed bracket by hand from the gallery or the culling darkroom (*Mark as bracket*). It needs ≥2 frames, each with usable exposure data, no two at the same exposure. See [docs/VIEWER.md — Panoramas and exposure brackets](VIEWER.md#panoramas-and-exposure-brackets).

```json
{
  "sequence_detection": {
    "enabled": true,
    "max_gap_seconds": 3.0,
    "max_hamming": 10,
    "min_frames": 3,
    "min_step_stops": 0.5,
    "min_span_stops": 1.0,
    "step_tolerance_stops": 0.34
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Turn bracket detection off entirely |
| `max_gap_seconds` | `3.0` | Longest gap between consecutive frames of one set |
| `max_hamming` | `10` | pHash distance allowed between frames (same framing) |
| `min_frames` | `3` | Shortest run treated as a bracket. `2` is opt-in — see the caveat below |
| `min_step_stops` | `0.5` | Smallest EV step that counts as a deliberate change |
| `min_span_stops` | `1.0` | Smallest total spread from darkest to brightest frame |
| `step_tolerance_stops` | `0.34` | How uneven the steps may be (a third of a stop) |

**Why `min_frames` ships at `3`.** Two frames a stop apart look the same whether they are a two-shot AEB set or a quick exposure correction. With `2`, most extra sets found on a test library were not brackets. A pair can also be what remains of a three-shot set, and then the base (`sequence_ev_offset` `0`) may land on the wrong frame while `hide_brackets` (on by default) hides the other. Set `2` only if you shoot two-frame AEB and accept some false positives.

---

## Panorama Detection

Labels panorama source frames, which burst detection would otherwise hide as competing takes. Detection matches SIFT features between consecutive stored 640px thumbnails; it needs no original decode, model or extra dependency.

- A sweep moves steadily in one direction; a burst wobbles around one spot. Plain and HDR sweeps are separate kinds, split on exposure spread.
- Precision measured ~96% on a test library. Some vertical or few-position panoramas are missed.
- You can correct either way with the per-set override.

```json
{
  "panorama_detection": {
    "enabled": true,
    "max_gap_seconds": 30.0,
    "min_frames": 8,
    "min_drift": 0.43,
    "min_inliers": 25,
    "hdr_min_span_stops": 1.5,
    "sift_features": 400
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Turn panorama detection off entirely |
| `max_gap_seconds` | `30.0` | Longest gap between consecutive frames of one sweep |
| `min_frames` | `8` | Shortest run treated as a panorama (strongest filter; non-panoramas were 6 frames or fewer) |
| `min_drift` | `0.43` | Total sweep, in frame widths, before a run counts |
| `min_inliers` | `25` | RANSAC inliers needed for a pair to count as matched |
| `max_step` | `0.9` | Largest single step, in frame widths — beyond this it is a scene cut |
| `back_tolerance` | `0.02` | How far a step may move against the sweep before it ends the run |
| `max_ortho` | `0.15` | Sideways wander allowed across the whole sweep |
| `ortho_ratio` | `0.25` | Extra sideways budget as a fraction of drift, so long sweeps are not penalised |
| `step_ortho_abs` | `0.02` | Sideways movement allowed in a single step before it reads as a recomposition |
| `step_ortho_ratio` | `0.5` | The same limit as a fraction of the step's own size |
| `hdr_min_span_stops` | `1.5` | Exposure spread above which a sweep is an HDR panorama |
| `sift_features` | `400` | Features per thumbnail; cost grows with the square of this value |
| `match_ratio` | `0.75` | Lowe ratio a feature match must beat to be kept |
| `workers` | `0` | Parallel worker processes; `0` picks from the core count |
| `probe_stride` | `8` | Frames between the cheap static-run probes that skip ordinary bursts |
| `probe_min_drift` | `0.05` | Movement at a probe below which the run is abandoned as static |
| `max_run_frames` | `500` | Longest candidate run measured (bounds memory, ~220 KB per frame per worker) |

Notes:
- `sift_features` takes about 2.3 ms per frame pair at 400, and about 0.12 s at 3000.
- Changing a setting does nothing until detection re-runs: use `--detect-panoramas` (or the viewer's re-run action), which re-measures the whole library.
- On large libraries, sorting candidates and queuing unmeasured runs can use temporary disk space. The queue holds paths and exposure values only and is removed when detection finishes or fails.
- The panorama step after a scan, `--recompute-average` or `--recompute-burst` re-measures only changed runs. Editing any setting other than `enabled` and `workers` makes it re-measure everything.
- Your corrections apply on the next pass. Two passes over an unchanged library find the same sets with the same group numbers.

---

## Burst Scoring

Weights used by burst culling to pick the best shot in each burst group. Weights should sum to 1.0.

```json
{
  "burst_scoring": {
    "weight_aggregate": 0.4,
    "weight_aesthetic": 0.25,
    "weight_sharpness": 0.2,
    "weight_blink": 0.15
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `weight_aggregate` | `0.4` | Weight of the overall aggregate score |
| `weight_aesthetic` | `0.25` | Weight of the aesthetic quality score |
| `weight_sharpness` | `0.2` | Weight of the technical sharpness score |
| `weight_blink` | `0.15` | Penalty weight for detected blinks (higher = stronger penalty) |

---

## AI edits

Which AI tools may import an edit with `import_ai_edit` (see [AI Agents](AGENTS.md)), and the tag each puts in the file name: an edit of `IMG_3533.JPG` by `antigravity-gemini` is saved as `IMG_3533_agy_1.JPG`. A tool not listed is refused.

```json
{
  "ai_edits": {
    "tool_suffixes": { "antigravity-gemini": "agy", "openai-chatgpt": "gpt", "anthropic-claude": "ant" },
    "drop_dir": ""
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `tool_suffixes` | `{"antigravity-gemini": "agy", "openai-chatgpt": "gpt", "anthropic-claude": "ant"}` | Tool name → file-name tag |
| `drop_dir` | `""` | A folder on the Facet server where an assistant on the same computer saves its edit and passes the file name as `source_file`. Facet reads the file and writes its own copy; it never deletes or changes it. Keep it outside the scanned folders (a file there is refused). Empty: assistants send the image as `image_data` |

---

## Duplicate Detection

Finds duplicate photos across the whole library: photos with nearly the same pHash are candidates, and an embedding similarity check rejects those that look different.

```json
{
  "duplicate_detection": {
    "similarity_threshold_percent": 90,
    "prefilter_hamming": 6,
    "embedding_cosine_threshold": 0.90
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `false` | Optional (not in the shipped file). Run global near-duplicate detection at the end of each scan. Off by default: the pass reads every pHash and embedding in the library, and `hide_duplicates` is on by default, so enabling it hides photos on the next scan. `--detect-duplicates` runs it on demand |
| `similarity_threshold_percent` | `90` | Strict pHash gate (90% = Hamming distance <= 6 of 64 bits); the only test when either photo lacks an embedding |
| `prefilter_hamming` | `6` | Optional (not in the shipped file). Hamming gate for candidates when both photos have embeddings (at least the strict gate). A copy that was saved again, resized or converted differs by 0 to 2 bits from its original. A higher value also finds more cropped or framed versions, but hides different photos of one series |
| `embedding_cosine_threshold` | `0.90` | Optional (not in the shipped file). A candidate merges only when SigLIP/CLIP cosine >= this |

- `python facet.py --detect-duplicates` detects and groups duplicates. The photo that stays visible is the best-scored one among those with at least 90 % of the pixels of the largest, so a small copy does not hide its original. A copy you kept in Culling goes first, and a rejected one comes last (with user accounts, only kept copies count). A stored size of at most 640 pixels on the long side counts as unknown and excludes no photo. The marks in your library stay as they are until it runs again.
- `python facet.py --sweep-dedup-thresholds [labels.json]` evaluates the cosine gate: with a labels JSON it prints precision/recall, otherwise the candidate-cosine distribution and how many strict-pHash matches the gate rejects.

---

## Extended IQA tier (optional)

Extra quality scorers that write their own columns; they never replace TOPIQ. They run during a normal scan. A load or VRAM failure is logged and leaves the column `NULL`; the scan carries on.

- `qrealign` defaults to `"auto"`: on the `8gb`/`12gb`/`16gb`/`24gb` profiles it is **on only where something needs the score** (`licensing.mode: "commercial"`, or a category with `qrealign_percent` above 0) and **off** otherwise; `auto` is always off on `legacy`. `true` / `false` override it. Commercial mode without `allow_unclear` uses Q-ReAlign for its aesthetic score even with `false`.
- **Photos scanned without it:** switch it on with `"iqa_extended": {"qrealign": true}` (or, with `"auto"` on any profile but `legacy`, weight it), then run `python facet.py --recompute-iqa`, and `--recompute-average` if weighted. Until then a weighted photo without a score counts as a neutral 5.0. A rescan with Q-ReAlign off keeps the stored score of an unchanged file; a file whose picture or size changed loses it, and so does a photo whose Q-ReAlign run failed. With Q-ReAlign on, or where it gives the aesthetic score (commercial mode), a single-pass rescan clears it.
- `aesthetic_v25` and `deqa` are **OFF by default**.

```json
{
  "iqa_extended": {
    "qrealign": "auto",
    "qrealign_size": "mini",
    "aesthetic_v25": false,
    "deqa": false
  }
}
```

| Setting | Default | Accepted values | Column | Description |
|---------|---------|-----------------|--------|-------------|
| `qrealign` | `"auto"` | `"auto"` · `true` · `false` | `qrealign_score` | Q-ReAlign-Mini 0.8B aesthetic IQA (Apache-2.0, ~3.4GB VRAM, ~5GB RAM, no pyiqa) |
| `qrealign_size` | `"mini"` | `"mini"` · `"lite"` | - | `mini` (0.8B) or `lite` (4B); also the primary model in `licensing.mode: "commercial"` |
| `aesthetic_v25` | `false` | `true` / `false` | `aesthetic_v25` | Aesthetic Predictor V2.5 (SigLIP head, ~2GB); **deprecated**, prefer `qrealign` |
| `deqa` | `false` | `true` / `false` | `deqa_score` | DeQA-Score VLM IQA (16GB+ GPU; skipped & left NULL otherwise) |

Notes:
- **Sorting:** each metric appears in the viewer's sort menu once at least one photo has a score (**Q-ReAlign (Aesthetic)**, **Aesthetic v2.5**, **DeQA**). Unscored photos sort last.
- `qrealign_score` holds the aesthetic task; quality uses `quality_score`.
- `aesthetic_v25` needs the `aesthetic-predictor-v2-5` package. It is AGPL-3.0-licensed and unmaintained upstream since 2024-12-18.

**Install the optional dependencies** for whatever you enable: `pip install -e .[iqa-extended]` (adds `aesthetic-predictor-v2-5`), or uncomment the matching line in `requirements.txt`. DeQA-Score downloads via `transformers`.

Each metric is available to the weighted aggregate at weight 0, so `--recompute-average` changes nothing until you weight it. `python facet.py --eval-iqa-srcc` measures how well each metric matches your own star ratings.

**Viewer surfacing.** Populated values show in the photo-detail **Quality** panel (`Q-ReAlign`, `Aesthetic V2.5`, `DeQA`), with range sliders under **Extended Quality** in the gallery filters (`min_qrealign`/`max_qrealign`, `min_aesthetic_v25`/`max_aesthetic_v25`, `min_deqa`/`max_deqa`).

> **Warning:** Photos scanned before you enabled a metric have `NULL` there, and any min or max on its slider hides them. Rescan before filtering on a newly enabled metric.

**Robustness.** DeQA-Score runs remote model code (`trust_remote_code`). If it fails on an image (signature change, odd output, OOM), that image's `deqa_score` stays `NULL` and the scan continues.

---

## Licensing

Controls which model components Facet may load. See [THIRD_PARTY_MODELS.md](THIRD_PARTY_MODELS.md) for the per-component licence table.

```json
{
  "licensing": {
    "mode": "default",
    "allow_unclear": false
  }
}
```

| Setting | Default | Accepted values | Description |
|---------|---------|-----------------|-------------|
| `mode` | `"default"` | `"default"` · `"commercial"` | `"default"` loads every model; `"commercial"` loads only commercial-safe components |
| `allow_unclear` | `false` | `true` / `false` | In commercial mode, also allow *unclear*-licence components (SAMP-Net, the LAION CLIP-MLP aesthetic head); must be a JSON boolean |

In `"commercial"` mode:
- `pyiqa` (TOPIQ, HyperIQA, LIQE, ...) and InsightFace are never imported or downloaded.
- Aesthetic and quality come from Q-ReAlign, composition from the rule-based analyser.
- Faces use YuNet detection, SFace 128-d embeddings, and optional MediaPipe eyes/smile and OFIQ face quality.
- `liqe` and `aesthetic_iaa` stay `NULL`. `deqa` (licence *unclear*) needs `allow_unclear`. `aesthetic_v25` (AGPL) is never available.
- A refused component stops the scan at startup with a `LicenceError` naming it and its replacement.
- `--score-topiq`, `--recompute-iqa` (pyiqa models) and `--recompute-composition-gpu` exit with that message.
- Components with a non-commercial licence stay refused even with `allow_unclear`.

Nothing here is legal advice.

Environment overrides (they can only tighten; an invalid value stops startup):

| Variable | Effect |
|----------|--------|
| `FACET_LICENSING_MODE` | `commercial` forces commercial mode; `default` or empty = no override |
| `FACET_LICENSING_ALLOW_UNCLEAR` | `0`, `false`, `no`, `off` force `allow_unclear` off; `1`, `true`, `yes`, `on` or empty = no override |

The viewer passes `FACET_LICENSING_MODE=commercial` and, when its policy forbids unclear components, `FACET_LICENSING_ALLOW_UNCLEAR=0` to every `facet.py` process it starts. A string such as `"false"` for `licensing.allow_unclear` is rejected at startup.

---

## Face Detection

InsightFace face detection settings.

```json
{
  "face_detection": {
    "min_confidence_percent": 65,
    "min_face_size": 20,
    "blink_ear_threshold": 0.28,
    "min_faces_for_group": 4,
    "enable_3d_landmarks": false,
    "eyes_closed_max": 4.0,
    "poor_expression_min": 4.0,
    "blendshapes": {
      "enabled": true,
      "min_crop_size": 192,
      "blink_pose_gate_deg": null
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `min_confidence_percent` | `65` | Minimum detection confidence (InsightFace only) |
| `min_face_size` | `20` | Minimum face size in pixels (InsightFace only) |
| `blink_ear_threshold` | `0.28` | Eye Aspect Ratio for blink detection |
| `min_faces_for_group` | `4` | Minimum faces to classify as group portrait (recomputed on `--recompute-average`) |
| `enable_3d_landmarks` | `false` | Optional (not in the shipped file). Load InsightFace `landmark_3d_68` for head pose (yaw/pitch/roll); ~144 MB, informational only |
| `eyes_closed_max` | `4.0` | Eyes-open score (0–10) at or below which the culling darkroom flags a blink (face rings, eyes slider) |
| `poor_expression_min` | `4.0` | Smile/expression score (0–10) below which the darkroom flags a weak expression |
| `blendshapes.enabled` | `true` | Use MediaPipe blendshapes for `eyes_open_score` / `smile_score` when installed, else landmark geometry |
| `blendshapes.min_crop_size` | `192` | Faces whose padded crop is smaller than this (px, shorter side) use the geometric score |
| `blendshapes.blink_pose_gate_deg` | `null` | Commercial mode (MediaPipe) only: head-pose cutoff in degrees; `null` = off |

Notes:
- The commercial-mode YuNet detector uses fixed values (0.7 confidence, 30 px) and ignores `min_confidence_percent` and `min_face_size`.
- MediaPipe needs the `face_landmarker.task` bundle. Install it with `pip install mediapipe==0.10.33 --no-deps`, never a plain `pip install mediapipe`. See [FACE_RECOGNITION.md](FACE_RECOGNITION.md#per-face-expression-signals-eyes-open--smile).
- `blink_pose_gate_deg`: a face whose |yaw| or |pitch| exceeds it gets no blink verdict and no eyes-open / smile score (NULL), because a turned head reads as closed eyes. No cutoff between 20° and 45° improved blink detection on a test library, so it ships off. It must be a positive number; it applies to newly scanned photos (`is_blink` changes on rescan).

---

## Face Clustering

HDBSCAN clustering for face recognition.

```json
{
  "face_clustering": {
    "enabled": true,
    "min_faces_per_person": 2,
    "min_samples": 2,
    "clustering_algorithm": "best",
    "leaf_size": 40,
    "use_gpu": "auto",
    "thresholds_by_model": {
      "arcface_buffalo_l": { "auto_merge_distance_percent": 15, "merge_threshold": 0.6 },
      "sface": { "auto_merge_distance_percent": 27.5, "merge_threshold": 0.65 }
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Enable face clustering |
| `min_faces_per_person` | `2` | Minimum photos per person |
| `min_samples` | `2` | HDBSCAN min_samples parameter |
| `clustering_algorithm` | `"best"` | How the CPU groups the faces, see below |
| `leaf_size` | `40` | Tree leaf size of the `prims_*` and `boruvka_*` algorithms |
| `use_gpu` | `"auto"` | GPU mode: `auto`, `always`, `never` (see notes below) |
| `thresholds_by_model` | see JSON | Per recognition model: `auto_merge_distance_percent` and `merge_threshold`. Defaults: ArcFace `15` / `0.6`, SFace `27.5` / `0.65` |

`merge_threshold` (centroid similarity for matching) and `auto_merge_distance_percent` (auto-merge distance) are read from `thresholds_by_model` for the **active** recognition model (ArcFace by default, SFace in commercial mode). A model with no entry is an error. The same keys set directly under `face_clustering` are no longer read.

**GPU clustering notes (`use_gpu`):**

- Requires the optional `cuml` + `cupy` packages, which you install yourself. Without them, as in the Docker images, faces are grouped on the processor.
- The `legacy` profile always clusters on CPU, whatever `use_gpu` says.
- Without a usable CUDA device, clustering falls back to CPU HDBSCAN.
- `always` warns and uses CPU if cuML is missing; a GPU error during clustering also falls back to CPU.

**Clustering algorithms:**

| Algorithm | Persons | How it works |
|---|---|---|
| `best` | Exact | Compares many faces at once, on all CPU cores |
| `prims_kdtree`, `prims_balltree` | The same as `best` | One pair of faces at a time, on one core: much slower |
| `boruvka_balltree`, `boruvka_kdtree` | Can differ from `best` | An approximate search |

How long it takes: [Face recognition](FACE_RECOGNITION.md#clustering-algorithms).

---

## Face Processing

Controls face extraction and thumbnail generation.

```json
{
  "face_processing": {
    "crop_padding": 0.3,
    "use_db_thumbnails": true,
    "face_thumbnail_size": 640,
    "face_thumbnail_quality": 80,
    "extract_workers": 2,
    "extract_batch_size": 16,
    "refill_workers": 4,
    "refill_batch_size": 100,
    "auto_tuning": {
      "enabled": true,
      "memory_limit_percent": 80,
      "min_batch_size": 8,
      "monitor_interval_seconds": 5
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `crop_padding` | `0.3` | Padding ratio for face crops |
| `use_db_thumbnails` | `true` | Use stored thumbnails |
| `face_thumbnail_size` | `640` | Maximum side of a face thumbnail in pixels; a smaller face is not enlarged |
| `face_thumbnail_quality` | `80` | JPEG quality |
| `extract_workers` | `2` | Parallel extraction workers |
| `extract_batch_size` | `16` | Extraction batch size |
| `refill_workers` | `4` | Thumbnail refill workers |
| `refill_batch_size` | `100` | Refill batch size |
| **auto_tuning** | | |
| `enabled` | `true` | Enable memory-based tuning |
| `memory_limit_percent` | `80` | Percentage of the effective memory limit (cgroup limit under a container cap, else host RAM) |
| `min_batch_size` | `8` | Minimum batch size |
| `monitor_interval_seconds` | `5` | Check interval |

---

## Monochrome Detection

Black & white photo detection.

```json
{
  "monochrome_detection": {
    "saturation_threshold_percent": 5
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `saturation_threshold_percent` | `5` | Mean saturation < 5% = monochrome |

---

## Tagging

General tagging settings. The tagging model is configured per-profile in `models.profiles.*.tagging_model`.

```json
{
  "tagging": {
    "enabled": true,
    "max_tags": 5
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Enable tagging |
| `max_tags` | `5` | Maximum tags per photo |

The text vectors of the tag vocabulary and of the moment, junk and distortion prompts are kept in `pretrained_models/` (`tag_vectors_*.pt`, `moment_vectors_*.pt`, `junk_vectors_*.pt`, `distortion_vectors_*.pt`) and reused by later scans (the distortion vectors by later runs of `--recompute-distortions`) on the CPU and on CUDA GPUs (not on Apple MPS). Facet encodes them again when the vocabulary, prompts, tokenizer, model, device type or `torch`, `open_clip` or `transformers` version (for SigLIP 2 also `tokenizers`) changes, or a file is damaged; deleting the files is safe. A changed SigLIP 2 model is told by the path, size and time of its files, so sorting the tags of a vision model loads the text encoder of SigLIP 2 only when these vectors must be made.


**Note:** The CLIP/SigLIP tag threshold is `tag_threshold_percent` in the active profile's block: `models.clip` for `12gb`/`16gb`/`24gb`, `models.clip_legacy` for `legacy`/`8gb`. The old `similarity_threshold_percent` key is no longer read. If you customised it, copy the value to `tag_threshold_percent`; the config load and `python facet.py --doctor` flag the old key.

At the end of a scan, the tagging step is skipped (with a log line) when `enabled` is `false` or no photo has both an embedding and an empty tag list. Photos no tag ever matches stay pending, so the model still loads on every scan. `python tag_existing.py` (with or without `--force`) and `python facet.py --tag-untagged` always run.

### Available Tagging Models

Configured via `models.profiles.*.tagging_model`:

| Model | VRAM | Tag Style | Notes |
|-------|------|-----------|-------|
| `clip` | 0 (reuses embeddings) | Mood/atmosphere (dramatic, golden_hour, vintage) | No extra model load; less literal object detection |
| `qwen3.5-2b` | ~5.3GB | Structured scenes (landscape, architecture, reflection) | Requires transformers + extra VRAM |
| `qwen3.5-4b` | ~10.3GB | Detailed scenes with nuance | Higher VRAM; slower inference |

### Default Tagging Models per Profile

| Profile | Tagging Model | Embedding Model |
|---------|---------------|-----------------|
| `legacy` | `clip` | CLIP ViT-L-14 (768-dim) |
| `8gb` | `clip` | CLIP ViT-L-14 (768-dim) |
| `12gb` | `qwen3.5-2b` | SigLIP 2 NaFlex SO400M (1152-dim) |
| `16gb` | `qwen3.5-2b` | SigLIP 2 NaFlex SO400M (1152-dim) |
| `24gb` | `qwen3.5-4b` | SigLIP 2 NaFlex SO400M (1152-dim) |

### Re-tagging Photos

```bash
python facet.py --recompute-tags       # Re-tag using configured model per profile
python facet.py --recompute-tags-vlm   # Re-tag using VLM tagger
```

---

## Standalone Tags

Tags with synonym lists that are not tied to any specific category. These are available for all photos regardless of category assignment. Each key is the tag name; the value is a list of synonyms for CLIP/VLM matching.

```json
{
  "standalone_tags": {
    "bokeh": ["bokeh", "shallow depth of field", "background blur", "out of focus"],
    "surreal": ["surreal", "dreamlike", "fantasy", "composite", "double exposure"],
    "flat_lay": ["flat lay", "overhead shot", "top down", "bird's eye product"],
    "golden_hour": ["golden hour", "magic hour", "warm light", "sunset light"],
    "portrait_tag": ["portrait", "headshot", "face portrait", "close-up portrait"]
  }
}
```

Add new standalone tags by providing a key and a list of synonyms. Tags defined here are merged with category-specific tags to form the full tag vocabulary.

---

## Analysis

Thresholds for `--compute-recommendations`.

```json
{
  "analysis": {
    "aesthetic_max_threshold": 9.0,
    "aesthetic_target": 9.5,
    "quality_avg_threshold": 7.5,
    "quality_weight_threshold_percent": 10,
    "correlation_dominant_threshold": 0.5,
    "category_min_samples": 50,
    "category_imbalance_threshold": 0.5,
    "score_clustering_std_threshold": 1.0,
    "top_score_threshold": 8.5,
    "exposure_avg_threshold": 8.0
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `aesthetic_max_threshold` | `9.0` | Warn if max aesthetic below this |
| `aesthetic_target` | `9.5` | Target for aesthetic_scale |
| `quality_avg_threshold` | `7.5` | "High value" quality threshold |
| `quality_weight_threshold_percent` | `10` | Warn if quality weight ≤ this |
| `correlation_dominant_threshold` | `0.5` | "Dominant signal" warning |
| `category_min_samples` | `50` | Minimum photos per category |
| `category_imbalance_threshold` | `0.5` | List the categories whose average score is further than this from the mean (information only, never applied) |
| `score_clustering_std_threshold` | `1.0` | Warn if std dev < this |
| `top_score_threshold` | `8.5` | Warn if max aggregate < this |
| `exposure_avg_threshold` | `8.0` | Warn if avg exposure > this |

---

## Viewer

Web gallery display and behavior.

```json
{
  "viewer": {
    "default_category": "",
    "edition_password": "",
    "comparison_mode": {
      "min_comparisons_for_optimization": 50,
      "pair_selection_strategy": "learning",
      "candidate_pool_size": 200,
      "show_current_scores": true
    },
    "sort_options": { ... },
    "pagination": {
      "default_per_page": 64
    },
    "dropdowns": {
      "max_cameras": 50,
      "max_lenses": 50,
      "max_persons": 50,
      "max_tags": 20,
      "min_photos_for_person": 10
    },
    "persons": {
      "needs_naming_min_faces": 5
    },
    "raw_processor": {
      "backend": "rawpy",
      "darktable": {
        "executable": "darktable-cli",
        "hq": true,
        "width": null,
        "height": null,
        "extra_args": [],
        "cull_styles": [],
        "preview_max_edge": 1440,
        "preview_timeout_seconds": 60
      }
    },
    "display": {
      "tags_per_photo": 4,
      "card_width_px": 168,
      "image_width_px": 160,
      "image_jpeg_quality": 96,
      "thumbnail_slider": {
        "min_px": 120,
        "max_px": 400,
        "default_px": 168,
        "step_px": 8
      }
    },
    "face_thumbnails": {
      "output_size_px": 64,
      "jpeg_quality": 80,
      "crop_padding_ratio": 0.2,
      "min_crop_size_px": 20
    },
    "quality_thresholds": {
      "good": 6,
      "great": 7,
      "excellent": 8,
      "best": 9
    },
    "photo_types": {
      "top_picks_min_score": 6.5,
      "top_picks_min_face_ratio": 0.2,
      "top_picks_weights": {
        "aggregate_percent": 30,
        "aesthetic_percent": 28,
        "composition_percent": 18,
        "face_quality_percent": 24
      },
      "low_light_max_luminance": 0.2
    },
    "defaults": {
      "hide_blinks": true,
      "hide_bursts": true,
      "hide_duplicates": true,
      "hide_brackets": true,
      "hide_panoramas": true,
      "hide_details": true,
      "tooltip_mode": "panel",
      "hide_rejected": true,
      "sort": "aggregate",
      "sort_direction": "DESC",
      "type": "",
      "gallery_mode": "mosaic"
    },
    "cache_ttl_seconds": 3600,
    "notification_duration_ms": 2000,
    "moment_confidence_min": 0,
    "path_mapping": {}
  }
}
```

> **Note:** `sort_options` (elided as `{ ... }` above) maps DB columns to dropdown labels and is rarely edited. The **Content** group includes a `{ "column": "narrative_moment_confidence", "label": "Moment Confidence" }` sort (NULLs sink last).

| Setting | Default | Description |
|---------|---------|-------------|
| `default_category` | `""` | Default category filter |
| `edition_password` | `""` | Password to unlock edition mode; empty = read-only (except under `trusted_local_editing`) |
| `trusted_local_editing` | `false` | Grant edition rights to a browser on the same computer, without a password. See [Trusted Local Editing](#trusted-local-editing) |
| `place_search_url` | `"https://photon.komoot.io/api"` | Photon endpoint for the gallery's **Search online** lookup; `""` disables it. See [Online place search](#online-place-search) |
| `map_tile_url` | `""` | Self-hosted basemap tiles for the map surfaces; `""` keeps the OpenStreetMap default. Same-origin path (e.g. `/tiles/{z}/{x}/{y}.png`) or `https://` — `http://` is refused, the CSP only permits 'self' and https images |
| `map_tile_attribution` | `""` | Attribution line shown for the custom tiles (HTML allowed; operator-configured, so trusted). Empty shows a generic self-hosted label |
| `map_tile_max_zoom` | `19` | Maximum zoom level the custom tile server serves |
| **comparison_mode** | | |
| `min_comparisons_for_optimization` | `50` | Decisive comparisons (ties excluded) needed in a category before weights are suggested |
| `pair_selection_strategy` | `"learning"` | Pair strategy: `learning`, `uncertainty`, `boundary`, `active`, `random` |
| `candidate_pool_size` | `200` | Random candidate pool the `learning` strategy samples pairs within |
| `show_current_scores` | `true` | Show scores during comparison |
| **pagination** | | |
| `default_per_page` | `64` | Photos per page |
| **dropdowns** | | |
| `max_cameras` | `50` | Max cameras in dropdown |
| `max_lenses` | `50` | Max lenses |
| `max_persons` | `50` | Max persons |
| `max_tags` | `20` | Max tags |
| `min_photos_for_person` | `10` | Hide persons with fewer photos from dropdown |
| **persons** | | |
| `needs_naming_min_faces` | `5` | Minimum faces for a cluster to appear under "Needs naming" in `/persons`; `1` lists every unnamed person |
| **raw_processor** | | |
| `darktable.executable` | `"darktable-cli"` | darktable-cli binary name or absolute path |
| `darktable.profiles` | `[]` | Array of named darktable export profiles (see below) |
| `darktable.profiles[].name` | *(required)* | Profile display name (used in download menu and API `profile` param) |
| `darktable.profiles[].hq` | `true` | Pass `--hq true` for high-quality export |
| `darktable.profiles[].width` | *(omit)* | Max output width (omit for full resolution) |
| `darktable.profiles[].height` | *(omit)* | Max output height (omit for full resolution) |
| `darktable.profiles[].style` | *(omit)* | darktable style name applied during export (`--style`) |
| `darktable.profiles[].apply_custom_presets` | `true` | `false` passes `--apply-custom-presets false`, so only the explicit `style` applies |
| `darktable.profiles[].extra_args` | `[]` | Additional CLI arguments (e.g., `["--style-overwrite"]`) |
| `darktable.cull_styles` | `[]` | darktable styles offered as edited-look previews in the culling darkroom; empty hides the selector |
| `darktable.cull_styles[].name` | *(required)* | darktable style name (passed to `--style`) |
| `darktable.cull_styles[].label_key` | *(name)* | Optional i18n key for the menu label; defaults to the style name |
| `darktable.preview_max_edge` | `1440` | Max edge (px) the cull preview is rendered to |
| `darktable.preview_timeout_seconds` | `60` | Per-render darktable-cli timeout for a cull preview |
| **display** | | |
| `tags_per_photo` | `4` | Tags shown on cards |
| `card_width_px` | `168` | Card width |
| `image_width_px` | `160` | Image width |
| `image_jpeg_quality` | `96` | JPEG quality for RAW/HEIF conversion in `/api/download` and `/image` (1–100). It does not apply when `/image` sends a RAW file's camera preview unchanged (see `preview_min_sensor_ratio`) |
| `thumbnail_slider.min_px` | `120` | Minimum thumbnail size (px) |
| `thumbnail_slider.max_px` | `400` | Maximum thumbnail size (px) |
| `thumbnail_slider.default_px` | `168` | Default thumbnail size (px) |
| `thumbnail_slider.step_px` | `8` | Slider step increment (px) |
| **face_thumbnails** | | |
| `output_size_px` | `64` | Thumbnail size |
| `jpeg_quality` | `80` | JPEG quality |
| `crop_padding_ratio` | `0.2` | Face padding |
| `min_crop_size_px` | `20` | Minimum crop size |
| **quality_thresholds** | | |
| `good` | `6` | Good threshold |
| `great` | `7` | Great threshold |
| `excellent` | `8` | Excellent threshold |
| `best` | `9` | Best threshold |
| **photo_types** | | |
| `top_picks_min_score` | `6.5` | Top Picks minimum |
| `top_picks_min_face_ratio` | `0.2` | Face ratio for weights |
| `low_light_max_luminance` | `0.2` | Low light threshold |
| **defaults** | | |
| `type` | `""` | Default photo type filter (e.g., `"portraits"`, `"landscapes"`, or `""` for All) |
| `sort` | `"aggregate"` | Default sort column (a sort remembered by the browser wins; see [Sorting](VIEWER.md#sorting)) |
| `sort_direction` | `"DESC"` | Default sort direction (`"ASC"` or `"DESC"`) |
| `hide_blinks` | `true` | Hide blink photos by default |
| `hide_bursts` | `true` | Show only best of burst by default |
| `hide_duplicates` | `true` | Hide non-lead duplicate photos by default |
| `hide_brackets` | `true` | Show only a bracket's base exposure by default |
| `hide_panoramas` | `true` | Show only one representative frame per panorama by default |
| `hide_details` | `true` | Hide photo details on cards by default |
| `tooltip_mode` | `"panel"` | Tooltip trigger: `"hover"`, `"click"`, `"off"`, or `"panel"` (docked rail); replaces `hide_tooltip`; `"click"` applies only in Select mode (a click outside it opens the photo), so it is unavailable on phones, where tooltips are off while selecting |
| `panel_activation` | `"both"` | Gesture that changes the docked rail's photo in `"panel"` mode: `"hover"`, `"click"` or `"both"`; the click part applies only in Select mode |
| `hide_rejected` | `true` | Hide rejected photos by default |
| `gallery_mode` | `"mosaic"` | Default gallery layout (`"grid"` or `"mosaic"`) |
| **allowed_origins** | | |
| `allowed_origins` | `["http://localhost:4200", "http://localhost:5000"]` | CORS allowed origins; add your domain or reverse proxy URL when hosting remotely |
| **security_headers** | | |
| `security_headers.content_security_policy` | _(SPA-safe default)_ | Content-Security-Policy header; `""` disables it, or supply a stricter policy |
| `security_headers.hsts` | `false` | Send `Strict-Transport-Security`. Enable only when the viewer is served over HTTPS. |
| **Other** | | |
| `scan_directories` | `[]` | Folders the browser can scan, and the roots exports may write into. Once set, the viewer answers 404 for a photo outside it. Use container paths in Docker. In multi-user mode, every `users.<name>.directories` and `users.shared_directories` are added to this list. See [Scan Trigger](VIEWER.md#scan-trigger) |
| `cache_ttl_seconds` | `3600` | TTL of the in-memory stats/query caches; keep it longer than a full stats computation (can take minutes); an unparseable or non-finite value falls back to `3600` with a warning, `0` or a negative value expires entries at once |
| `notification_duration_ms` | `2000` | Toast duration |
| `moment_confidence_min` | `0` | Moment labels below this confidence (0–1) render dimmed with "(uncertain)"; `0` = never dim |

Notes:
- **`trusted_local_editing`** applies only while both `password` and `edition_password` are empty on a single-user install. It covers every edition-gated route, scans included, and lets the Connect dialog create a Full-editing assistant token for same-machine `/mcp` requests.

> **Warning:** Never enable `trusted_local_editing` behind a reverse proxy on the same host.

- **`pair_selection_strategy`:** `learning` picks diverse pairs at first, then pairs the model ranks inconsistently.
- **`darktable.cull_styles`** feed `GET /api/photo/cull_preview`. Each style **must already exist** in the darktable configuration of the user running the viewer.
- The default Content-Security-Policy allows the SPA's own resources: inline theme script/style, Google Fonts, OpenStreetMap tiles and the same-origin API.
- `moment_confidence_min` dims labels in the Scenes header, the Culling scene-group header and the gallery tooltip.

### Card badges and clipping

`viewer.badges` turns individual gallery-card badges on and off. Older badges default to `true`, so leaving the block out changes nothing.

```json
{
  "viewer": {
    "badges": {
      "favorite": true,
      "star_rating": true,
      "rejected": true,
      "sequence_kind": true,
      "sequence_override_pending": true,
      "stack": true,
      "keeper_hint": true,
      "best_of_burst": true,
      "clipping_highlight": true,
      "clipping_shadow": false
    },
    "clipping": {
      "badge_percent": 5,
      "indicator_percent": 1,
      "histogram_mode": "rgb",
      "tooltip_histogram_mode": "luma"
    }
  }
}
```

| Key | Default | Description |
|-----|---------|-------------|
| `badges.favorite` | `true` | Heart badge on a favourited photo (edition mode) |
| `badges.star_rating` | `true` | Star + count badge on a rated photo (edition mode) |
| `badges.rejected` | `true` | Thumb-down badge on a rejected photo (edition mode) |
| `badges.sequence_kind` | `true` | Set badge (burst/bracket/panorama/duplicate), shown while the matching hide toggle collapses the set |
| `badges.sequence_override_pending` | `true` | Clock badge for a panorama correction awaiting the next detection run |
| `badges.stack` | `true` | Layers + member-count badge on a manual photo stack's cards; click opens the stack |
| `badges.keeper_hint` | `true` | "A better shot exists in this group" arrow from the learned keeper head |
| `badges.best_of_burst` | `true` | "Best" badge on a burst lead, shown only when `hide_bursts` is off |
| `badges.clipping_highlight` | `true` | Badge a photo whose highlights clip past `clipping.badge_percent` |
| `badges.clipping_shadow` | `false` | Same for crushed shadows (off: often intentional in silhouettes, night, low-key) |

Turning `badges.stack` off hides only the badge; the "Open photo stack" card button still works.

`viewer.clipping` defines "clipped" once for the card badge, the histogram markers and the gallery filter.

| Key | Default | Description |
|-----|---------|-------------|
| `badge_percent` | `5` | Percent of pixels, in the worst of R/G/B, above which the card is badged (about 1 photo in 25 on a sample) |
| `indicator_percent` | `1` | Threshold for the histogram's own R/G/B end markers |
| `histogram_mode` | `"rgb"` | Default for the **detail panel's** histogram: `"luma"`, `"rgb"`, `"r"`, `"g"` or `"b"` |
| `tooltip_histogram_mode` | `"luma"` | Default for the **side panel's** Histogram tab (`tooltip_mode: "panel"`), same five values |

Notes:
- A user's own histogram choice is stored in `localStorage` (`facet_histogram_mode`, `facet_histogram_mode_tooltip`) and wins over these defaults. The two settings are independent.
- The **Hover** and **Click** bubbles show no histogram.

**Clipping is measured per channel, at exactly bin 0 and bin 255.** It is stored in `photos.channel_clip_shadow_pct` / `channel_clip_highlight_pct` as the worst channel's share of pixels. This differs from the `shadow_clipped` / `highlight_clipped` flags, which cover luminance bands 0–29 and 225–255 and feed `exposure_score`.

**`NULL` means unknown, never clean.** A photo with an older stored histogram has no channel data, so it gets no badge and matches neither side of the gallery filter. `python facet.py --backfill-clipping` fills the columns from the stored histograms; it decodes no images and can be resumed.

### Features

Toggle optional features to reduce memory usage or simplify the UI:

```json
{
  "viewer": {
    "features": {
      "show_similar_button": true,
      "show_merge_suggestions": true,
      "show_rating_controls": true,
      "show_memories": true,
      "show_captions": true,
      "show_timeline": true,
      "show_map": true,
      "show_scenes": true,
      "show_my_taste": true
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `show_similar_button` | `true` | Show "Find Similar" button on photo cards (uses numpy for CLIP similarity) |
| `show_merge_suggestions` | `true` | Enable merge suggestions feature on manage persons page |
| `show_rating_controls` | `true` | Show star rating and favorite controls |
| `show_scan_button` | `false` | Show the scan trigger button (no GPU needed; see notes) |
| `metrics_enabled` | `false` | Enable the public `GET /metrics` Prometheus endpoint (see warning below) |
| `show_semantic_search` | `true` | Show semantic search bar (text-to-image search using CLIP/SigLIP embeddings) |
| `show_albums` | `true` | Show albums feature (create, manage, and browse photo albums) |
| `show_critique` | `true` | Show AI critique button on photo cards (rule-based score breakdown) |
| `show_vlm_critique` | `true` | Enable VLM critique (12gb/16gb/24gb profile); `false` when the key is absent |
| `show_embed_metadata` | `true` | Show "Write metadata to file" in edition mode (embeds ratings/keywords via exiftool) |
| `show_memories` | `true` | Show "On This Day" memories dialog (photos taken on the same date in previous years) |
| `show_captions` | `true` | Show AI-generated captions on photo cards |
| `show_timeline` | `true` | Show timeline view for chronological browsing with date navigation |
| `show_map` | `true` | Show the GPS map view (requires Leaflet); `false` when the key is absent |
| `show_capsules` | `true` | Show the Capsules view (curated photo diaporamas grouped by theme) |
| `show_folders` | `true` | Show folder-based browsing of the photo directory structure |
| `show_scenes` | `true` | Show the Scenes view (`/scenes`), burst leads grouped into chronological scenes |
| `show_my_taste` | `true` | Show the "My Taste" sort from the personal ranker, with a confidence badge |
| `show_social_export` | `true` | Show the edition-only **Social crop** download menu. See [Social Export](#social-export) |
| `show_portfolio_export` | `true` | Show the edition-only **Export portfolio** album action. See [Portfolio Export](#portfolio-export) |
| `show_proofing` | `false` | Enable client proofing on shared albums. See [Client Proofing](#client-proofing) |

Notes:
- **`show_scan_button`:** visible to the superadmin in multi-user mode, or to an unlocked edition session in single-user mode. Scans run CPU-only on the `legacy` profile. A trusted-local session (`trusted_local_editing`) can scan without it.
- **Memory optimization:** `show_similar_button: false` keeps numpy from loading, which lowers viewer memory.

> **Warning:** `metrics_enabled` exposes photo/person/face counts, DB size and process memory. Enable it only where the scraper network can reach it, never the public internet.

### Client Proofing

`viewer.features.show_proofing` (default `false`) turns any shared album into a client-proofing page. A client with the share link (and the optional `viewer.proofing.pin`) can heart photos and leave comments without an account. The owner reviews them from an edition-gated dialog on the album card. Client picks never touch the owner's ratings or train the personal ranker.

```json
{
  "viewer": {
    "features": { "show_proofing": false },
    "proofing": {
      "pin": "",
      "session_minutes": 1440
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `features.show_proofing` | `false` | Master switch for client proofing on shared albums |
| `proofing.pin` | `""` | Optional PIN a client must enter with the share link; empty = no PIN (attempts are rate-limited) |
| `proofing.session_minutes` | `1440` | Client session lifetime in minutes (24h), clamped to at most a week; an unparseable or non-positive value falls back to the default; ends at once if the album is unshared or proofing is off |

### Path Mapping

Map database paths to local paths, for when photos were scored on one machine (e.g. Windows with UNC paths) and the viewer runs on another (e.g. a Linux NAS).

```json
{
  "viewer": {
    "path_mapping": {
      "\\\\NAS\\Photos": "/mnt/photos",
      "D:\\Pictures": "/volume1/pictures"
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `path_mapping` | `{}` | Source prefix → destination prefix, applied when reading files from disk |

**How it works:**
- Applies only when **reading files from disk** (full-size images, downloads, VLM critique). Database paths are never changed.
- Backslashes and forward slashes are normalized: `\\NAS\Photos\img.jpg` and `//NAS/Photos/img.jpg` both match.
- Mappings are evaluated in order; the first matching prefix wins.
- Mapping targets are added to the multi-user directory allowlist automatically.

**Example:** A database populated on Windows stores paths like `\\NAS\Photos\2024\IMG_001.jpg`. On Linux, the same share is mounted at `/mnt/nas/Photos`. Configure:

```json
"path_mapping": {"\\\\NAS\\Photos": "/mnt/nas/Photos"}
```

### Password Protection

Optional password protection for the viewer:

```json
{
  "viewer": {
    "password": "your-password-here"
  }
}
```

When set, users must sign in before using the viewer.

### Trusted Local Editing

Lets a single-user viewer, used only from a browser on the same computer, edit without an edition password:

```json
{
  "viewer": {
    "trusted_local_editing": true
  }
}
```

It applies only while **both** `viewer.password` and `viewer.edition_password` are empty, multi-user mode is off, and the config loaded cleanly. Setting an edition password turns it off. It does not set or reveal a password, change tokens, or enable multi-user administration.

Facet checks every request. A request is trusted only when all of these hold:

- the TCP peer is a loopback address (an IPv4-mapped peer such as `::ffff:127.0.0.1` counts by its IPv4 address);
- there is exactly one `Host` header, and it is `localhost`, `127.0.0.1` or `[::1]`, with an optional port;
- the request carries no `Forwarded`, `Via`, `X-Real-IP`, `X-Client-IP`, `True-Client-IP`, `CF-Connecting-IP`, `X-Original-Forwarded-For` or `X-Forwarded-*` header;
- an `Origin` or `Referer`, if present, names the exact scheme, host and port, without credentials (an `Origin` with a path, query or fragment is refused); a `Sec-Fetch-Site`, if present, is `same-origin` or `none`.

Any other request is treated as if the option were off, GET requests included.

A trusted request has full edition rights on every edition-gated route: ratings, comparisons, culling (including **Cull to folder**, which moves or trashes files, and per-photo delete), albums, persons and faces, weights, priorities and scoring contexts, metadata embedding and exports, recompute and panorama jobs, and caption and critique generation. It can also scan without `viewer.features.show_scan_button`. The scan progress stream accepts a trusted-local stream token only from the same local machine.

**Assistants.** The Connect dialog can then create a **Full editing** token (still needs `viewer.mcp.enabled`).

- The token acts as `edition` only for `/mcp` requests that pass the checks above: `http://localhost:<port>` or `127.0.0.1`, on `:5000` or the `ng serve` dev proxy `:4200`.
- From a LAN client, a hostname or `0.0.0.0` URL, or a Docker deployment, it acts as `readonly`. Setting any password also makes it `readonly`; clearing it restores it.
- Delete and merge tools still need `viewer.mcp.allow_destructive`. See [AI Agents (MCP)](AGENTS.md).
- On an open install, creating, listing and revoking assistant tokens works only from a request that passes these checks (or an edition session when `viewer.edition_password` is set), whatever `trusted_local_editing` says.
- `ng serve --host 0.0.0.0`, or a same-host proxy that adds no forwarding header, lets a LAN client pass with `Host: localhost`. A reverse proxy must send `X-Forwarded-For` or `Forwarded`.

> **Warning:** Only the loopback check is a real boundary; the other headers come from the client. A reverse proxy, tunnel or port forward on the same host that adds none of the headers above looks exactly like your browser. Never enable this option behind any reverse proxy on the same host. While it is on, every local process and account on the computer can edit.

### Online place search

`viewer.place_search_url` defaults to `https://photon.komoot.io/api`.

- Set `""` to disable address/business lookup, or point it at a self-hosted Photon HTTP(S) endpoint (no credentials, query parameters or fragments).
- The browser only learns `place_search_enabled`, never the URL.
- Searches need edition access and an explicit **Search online** click. There are no retries or redirects.
- A request times out after five seconds; DNS resolution follows the OS resolver and can take longer.

See [Online place search](VIEWER.md#online-place-search) for privacy, caching and limits. The [Photon demo policy](https://github.com/komoot/photon#demo-server) allows reasonable project use with no availability guarantee; the [Photon API documentation](https://github.com/komoot/photon/blob/master/docs/api-v1.md) defines its GeoJSON format.

### Viewer Performance

Override the global `performance` settings for the viewer only, e.g. on a low-memory NAS.

```json
{
  "viewer": {
    "performance": {
      "mmap_size_mb": 0,
      "cache_size_mb": 4,
      "thumbnail_cache_size": 200
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `mmap_size_mb` | *(global)* | SQLite mmap size override for viewer connections. `0` disables mmap. |
| `cache_size_mb` | *(global)* | SQLite cache size override for viewer connections |
| `thumbnail_cache_size` | `2000` | Max entries in the in-memory thumbnail resize cache |

When not set, the viewer uses the global `performance` values. See [Deployment](DEPLOYMENT.md) for recommended NAS settings. Thumbnails are always read without mmap and with SQLite's default 2 MB cache.

---

## Performance

Database performance settings.

```json
{
  "performance": {
    "mmap_size_mb": 2048,
    "cache_size_mb": 128,
    "slow_request_ms": 1000,
    "viewer_model_idle_minutes": 30
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `mmap_size_mb` | `2048` | SQLite memory-mapped I/O size |
| `cache_size_mb` | `128` | SQLite cache size |
| `wal_checkpoint_minutes` | `30` | Optional (not in the shipped file). Minutes between the viewer's background WAL checkpoints; `0` disables them |
| `slow_request_ms` | `1000` | Log viewer API requests slower than this (WARNING, `SLOW` marker); `0` disables |
| `viewer_model_idle_minutes` | `30` | Minutes without use after which the viewer drops a model it loaded for search, captions, critiques or the subject overlay, and frees its memory. Starting a scan from the viewer drops the unused ones at once. The next use loads the model again (a few seconds). `0` keeps every model loaded, also when a scan starts. With several `--workers`, each process holds its own models and a scan only frees those of the process that starts it |

The periodic checkpoint (`PRAGMA wal_checkpoint(TRUNCATE)`) keeps the WAL file small on long-running installs; a checkpoint also runs on clean shutdown.

---

## Storage

Where thumbnails and embeddings are stored: BLOB columns in the SQLite database (default), or files on disk to keep the database smaller.

```json
{
  "storage": {
    "mode": "database",
    "filesystem_path": "./storage"
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `mode` | `"database"` | Storage backend: `"database"` (SQLite BLOBs) or `"filesystem"` (files on disk) |
| `filesystem_path` | `"./storage"` | Base directory for filesystem mode (`<path>/thumbnails/` and `<path>/embeddings/`) |

**Filesystem mode details:**
- Files are named by the SHA-256 hash of the photo path, in two-character subdirectories (e.g., `thumbnails/a3/a3f8..._640.jpg`).
- Deleting a photo removes all its thumbnail sizes and embedding files.
- The directory is created automatically on first use.

---

## Plugins

Event-driven plugin system for reacting to scoring events. Plugins can be Python modules, webhooks, or built-in actions.

### Configuration

```json
{
  "plugins": {
    "enabled": true,
    "high_score_threshold": 8.0,
    "webhooks": [
      {
        "url": "https://example.com/hook",
        "events": ["on_score_complete", "on_high_score"],
        "min_score": 8.0
      }
    ],
    "actions": {
      "copy_high_scores": {
        "event": "on_high_score",
        "action": "copy_to_folder",
        "folder": "/path/to/best-photos",
        "min_score": 9.0
      }
    }
  }
}
```

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `false` | Master switch — when false, no events are emitted |
| `high_score_threshold` | `8.0` | Minimum aggregate score to trigger `on_high_score` events |
| `webhooks` | `[]` | List of webhook endpoints to receive JSON POST payloads |
| `actions` | `{}` | Named built-in actions triggered by events |

### Supported Events

| Event | Trigger | Payload |
|-------|---------|---------|
| `on_score_complete` | After each photo is scored | `path`, `filename`, `aggregate`, `aesthetic`, `comp_score`, `category`, `tags` |
| `on_new_photo` | When a photo enters the database | Same as `on_score_complete` |
| `on_high_score` | When aggregate ≥ `high_score_threshold` | Same as `on_score_complete` |
| `on_burst_detected` | When a burst group is identified | `burst_group_id`, `photo_count`, `best_path`, `paths` |

### Writing a Plugin

Place a `.py` file in the `plugins/` directory, or in the folder named by the `FACET_PLUGINS_DIR` environment variable. Define functions named after the events you want to handle:

```python
def on_score_complete(data: dict) -> None:
    print(f"Scored: {data['path']} — {data['aggregate']:.1f}")

def on_high_score(data: dict) -> None:
    print(f"High score! {data['path']} — {data['aggregate']:.1f}")
```

Facet loads `my_hook.py` as `plugins.my_hook`. If that name already refers to the same path, Facet reuses the loaded module. Avoid names that Facet uses itself, such as `json.py`: `import plugins.json` would not return your plugin, and the log shows a warning. See the [plugin examples](../plugins/examples/README.md).

### Webhooks

Each webhook receives a JSON POST. Private and loopback addresses are blocked:

```json
{
  "event": "on_high_score",
  "data": {
    "path": "/photos/IMG_001.jpg",
    "aggregate": 9.2,
    "aesthetic": 9.5,
    "comp_score": 8.8,
    "category": "portrait",
    "tags": "person, outdoor"
  }
}
```

Webhook options: `url` (required), `events` (list of event names), `min_score` (minimum aggregate to trigger).

Webhooks and built-in actions compare `min_score` with `aggregate`, including a score of zero. They use `score` only when `aggregate` is missing or null.

### Built-in Actions

| Action | Description | Options |
|--------|-------------|---------|
| `copy_to_folder` | Copy photo to a folder | `folder`, `min_score` |
| `send_notification` | Log a notification | `min_score` |

### API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/plugins` | List loaded plugins, webhooks, and actions |
| `POST` | `/api/plugins/test-webhook` | Send a test payload to a webhook URL |

---

## Add-ons

Programs of their own that work with the library through `/mcp`, each with a token limited to the permissions in its manifest. See [Add-ons](ADDONS.md).

```json
{
  "addons": {
    "enabled": false
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `false` | Accept the add-ons in the `addons` folder beside the database. `viewer.mcp.enabled` must be on too. Restart the viewer after a change |

---

## Capsules

Curated slideshows grouped by theme, generated from your library and cached for `freshness_hours`.

```json
{
  "capsules": {
    "min_aggregate": 6.0,
    "max_photos_per_capsule": 40,
    "max_photo_overlap": 0.2,
    "mmr_lambda": 0.5,
    "mmr_moment_weight": 0.0,
    "freshness_hours": 168,
    "reverse_geocoding": true,
    "max_dimension_capsules": 1000,
    "journey": {
      "min_distance_km": 50,
      "min_photos": 8,
      "time_gap_hours": 24
    },
    "faces_of": { "min_photos": 10 },
    "seasonal": { "min_photos": 10 },
    "golden": { "percentile": 99, "max_photos": 50 },
    "color_story": { "embedding_threshold": 0.75, "min_group_size": 8, "max_groups": 5 },
    "this_week_years_ago": { "min_photos_per_year": 3 },
    "monthly": { "min_photos": 8 },
    "yearly": { "min_photos": 20, "max_photos": 60 },
    "camera": { "min_photos": 15 },
    "tag_collection": { "min_photos": 15 },
    "seeded": {
      "num_seeds": 10,
      "min_photos": 8,
      "time_window_days": 7,
      "embedding_threshold": 0.7,
      "location_radius_km": 30
    },
    "progress": { "min_improvement_pct": 5, "min_photos": 10, "period_months": 3 },
    "color_palette": { "min_photos": 8 },
    "rare_pair": { "max_shared_photos": 5, "min_score": 7.0, "min_photos": 3 }
  }
}
```

### Global Settings

| Setting | Default | Description |
|---------|---------|-------------|
| `min_aggregate` | `6.0` | Minimum aggregate score for photos to be included in capsules |
| `max_photos_per_capsule` | `40` | Maximum photos per capsule (MMR diversity applied above 5) |
| `max_photo_overlap` | `0.2` | Maximum fraction of shared photos between two capsules before dedup removes one |
| `mmr_lambda` | `0.5` | MMR diversity weight: 0=maximize diversity, 1=maximize quality |
| `mmr_moment_weight` | `0.0` | Optional weight blending each photo's `narrative_moment_confidence` into capsule MMR selection. `0.0` = unchanged behaviour |
| `freshness_hours` | `168` | Cache TTL and rotation period for cover photos and seeded capsules. The finished list is kept in memory, so it is also rebuilt when the viewer starts; new photos join at the next rebuild or with the page's refresh button. Weekly rotations turn on Monday 00:00, server time, and the list is never kept into a new week. An empty list is kept for 5 minutes only |
| `reverse_geocoding` | `true` | Enable offline reverse geocoding for location/journey capsule titles (requires `reverse_geocoder` package) |
| `max_dimension_capsules` | `1000` | Maximum number of capsules built from database columns (year, camera, lens, tag, ... and their combinations) |

### Capsule Types

| Type | Description |
|------|-------------|
| `journey` | Trips detected via GPS clustering + temporal gaps. Titles include destination name when geocoding is enabled. |
| `faces_of` | Best photos of each recognized person |
| `seasonal` | Photos grouped by season + year |
| `golden` | Top 1% by aggregate score |
| `color_story` | Visually similar groups via CLIP embedding clustering |
| `this_week` | "This Week, Years Ago" — On This Day extended to the Monday-to-Sunday calendar week |
| `location` | Geotagged photo clusters with reverse-geocoded place names |
| `person_pair` | Pairs of named persons appearing together |
| `seeded` | Seed-based discovery via time, similarity, person, tag, location, mood |
| `progress` | "Your Photography is Improving" from quarterly score trends |
| `color_palette` | "Color of the Month" from saturation/monochrome profiles |
| `rare_pair` | Infrequent person pairs in high-scoring photos |
| `favorites` | Favorited photos grouped by year and season |

### Dimension-Based Capsules

Automatically generated from database columns:

| Dimension | Groups By |
|-----------|-----------|
| `year` | Year extracted from date_taken |
| `month` | Year-month extracted from date_taken |
| `week` | Year-week extracted from date_taken |
| `camera` | Camera model |
| `lens` | Lens model |
| `tag` | Photo tags (requires `photo_tags` table) |
| `day_of_week` | Day of week (Sunday–Saturday) |
| `composition` | SAMP-Net composition pattern (rule_of_thirds, left_right, etc.) |
| `focal_range` | Focal length bins: ultra wide (<24mm), wide (24–35mm), standard (36–70mm), portrait (71–135mm), telephoto (136–300mm), super telephoto (300mm+) |
| `category` | Photo content category (portrait, landscape, street, etc.) |
| `time_of_day` | Time bins: golden morning, morning, midday, afternoon, golden evening, night |
| `star_rating` | User star ratings (1–5 stars) |

Cross-dimensional combos are also generated (e.g., camera × year, focal_range × category, category × year).

### Slideshow Transitions

Each capsule type maps to a themed slide transition:

| Transition | Used By | Effect |
|-----------|---------|--------|
| `crossfade` | Default | 300ms opacity swap |
| `slide` | journey, location, this_week | Slide in from right (500ms) |
| `zoom` | faces_of, color_story | Scale 1.05→1.0 with fade (400ms) |
| `kenburns` | golden, seasonal, star_rating, favorites | Slow zoom 1.0→1.08 over slide duration |

### Reverse Geocoding

Location and journey capsules use offline reverse geocoding via the `reverse_geocoder` package (local GeoNames dataset, ~30MB, no API calls). Results are cached at 0.1° grid resolution (~11km).

Install: `pip install reverse_geocoder`

Set `"reverse_geocoding": false` to disable and fall back to coordinate display.

## Similarity Groups

Settings for similar-photo culling, which groups visually similar photos by CLIP/SigLIP embedding:

```json
{
  "similarity_groups": {
    "default_threshold": 0.85,
    "min_group_size": 2,
    "max_photos": 10000,
    "max_group_size": 50
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `default_threshold` | `0.85` | Minimum cosine similarity (0.0–1.0) for two photos to count as similar; lower = larger, looser groups |
| `min_group_size` | `2` | Minimum number of photos required to form a similarity group |
| `max_photos` | `10000` | Maximum photos loaded for the comparison (cost grows as O(n²)) |
| `max_group_size` | `50` | Maximum photos per group; larger groups are split |

## Auto-Cull

One-button auto-cull for the culling darkroom (`POST /api/culling/auto`, edition-gated). It culls a whole scope in one pass: all groups, or only bursts / similars / scenes, optionally limited to an album or date window. Each group keeps its best photo plus everything within a margin set by strictness (as with the darkroom slider), at least a per-group minimum, and rejects the rest.

```json
{
  "auto_cull": {
    "default_strictness": 50,
    "highlights_min": 8.0
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `default_strictness` | `50` | Keeper budget (0–100) when the request omits `strictness`; higher keeps fewer photos per group |
| `highlights_min` | `8.0` | Minimum aggregate for a group's best photo to join the optional **Highlights** album on apply |

- `dry_run` is on by default and returns a per-group keep/reject preview.
- Applying records `source='culling'` comparisons and counts toward one auto-retrain. See [Web Viewer — Auto-cull](VIEWER.md#auto-cull).
- The same settings feed `python facet.py --auto-cull` (see [Culling](COMMANDS.md#culling)); its rules come from the server config, not `--config`.

## Auto-Retrain

Controls when the personal ranker ("My Taste") retrains. Every culling confirm and rating change adds to a per-user counter. Crossing `threshold` arms the retrain, which starts once you have been inactive for `idle_seconds`, so it does not slow down your rating.

```json
{
  "auto_retrain": {
    "threshold": 25,
    "idle_seconds": 60,
    "backend": "native"
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `threshold` | `25` | New comparisons needed before a retrain is armed; raise it if you rate very large batches |
| `idle_seconds` | `60` | Seconds of no rating/culling activity before the armed retrain starts; `0` starts it at once |
| `backend` | `"native"` | `"native"` trains locally; `"external"` only keeps preferences and counts. See [External learning backend](#external-learning-backend) |

Environment variables override `threshold` and `idle_seconds` (handy for Docker):

```bash
FACET_RETRAIN_THRESHOLD=100 FACET_RETRAIN_IDLE_S=300 python viewer.py
```

| Variable | Overrides |
|----------|-----------|
| `FACET_RETRAIN_THRESHOLD` | `auto_retrain.threshold` |
| `FACET_RETRAIN_IDLE_S` | `auto_retrain.idle_seconds` |

- An invalid `threshold` or `idle_seconds` falls back to the JSON value, then to the built-in default. Both are read at startup; changes need a restart.
- An invalid `auto_retrain.backend` falls back to `"external"` (see below).
- A retrain that does not beat the current scoring by at least 2 percentage points on held-out choices keeps the My Taste scores you have and only updates the accuracy shown.

### External learning backend

`"backend": "external"` keeps ratings, comparisons and pending counts, but never trains or evaluates the personal ranker, keeper head or learned weights locally. Use it when a separate, operator-run workflow trains and publishes the scores. Facet does not start any external worker.

In external mode:
- Manual personal-ranker, keeper-head and weight-learning commands report that training is deferred.
- Keeper probabilities are unavailable; the Compare learned-weights and confidence responses report `available: false`.
- Normal photo scoring and votes are unaffected.

A malformed `auto_retrain` block, a `backend` other than `"native"` or `"external"`, or an unreadable config selects external mode and logs a warning. A valid config with no `backend` key uses native mode.

### Starting point for My Taste

`piaa_prior` starts My Taste from a taste model trained on many people instead of from nothing. It is off: in our test it did not predict better than starting from your own choices.

| Setting | Default | Description |
|---------|---------|-------------|
| `piaa_prior.enabled` | `false` | Use the starting model |
| `piaa_prior.shrinkage_k` | `10` | With this many comparisons, your choices and the starting model count equally |
| `piaa_prior.models_dir` | `"pretrained_models"` | Folder holding `piaa_prior_<dim>.npz` |

## Genre-Aware Culling Profiles

Genre presets that set every culling knob in one click, from a selector in the culling darkroom. Sports keeps only the sharpest frame of a long burst; weddings keep more variants and require open eyes; concerts relax the eye/expression gates; wildlife drops the face gate.

```json
{
  "cull_profiles": {
    "default": "balanced",
    "profiles": {
      "balanced": { "label_key": "culling.profiles.balanced", "strictness": 50, "eyes_closed_max": 4.0, "poor_expression_min": 4.0, "keep_min_per_group": 1, "similarity_threshold": 85 },
      "wedding":  { "label_key": "culling.profiles.wedding",  "strictness": 35, "eyes_closed_max": 5.0, "poor_expression_min": 5.0, "keep_min_per_group": 2, "similarity_threshold": 90 },
      "sports":   { "label_key": "culling.profiles.sports",   "strictness": 85, "eyes_closed_max": 2.0, "poor_expression_min": 0.0, "keep_min_per_group": 1, "similarity_threshold": 80 },
      "concert":  { "label_key": "culling.profiles.concert",  "strictness": 55, "eyes_closed_max": 2.0, "poor_expression_min": 0.0, "keep_min_per_group": 1, "similarity_threshold": 85 },
      "wildlife": { "label_key": "culling.profiles.wildlife", "strictness": 70, "eyes_closed_max": 0.0, "poor_expression_min": 0.0, "keep_min_per_group": 1, "similarity_threshold": 82 }
    }
  }
}
```

| Setting | Description |
|---------|-------------|
| `default` | Profile id applied when none is stored client-side |
| `profiles.<id>.label_key` | i18n dot-path for the preset's display name (`culling.profiles.*`) |
| `profiles.<id>.strictness` | Keeper budget (0–100) for auto-cull with this preset |
| `profiles.<id>.eyes_closed_max` | Eyes-open score (0–10) at/below which a face counts as closed (overrides `face_detection.eyes_closed_max`) |
| `profiles.<id>.poor_expression_min` | Expression/smile score (0–10) below which a face counts as poor (overrides `face_detection.poor_expression_min`) |
| `profiles.<id>.keep_min_per_group` | Per-group floor on the auto-cull keep set for this preset |
| `profiles.<id>.similarity_threshold` | Similarity-grouping threshold (percent) the darkroom applies when the preset is selected |

`GET /api/culling/profiles` returns the ordered preset list and the default. `POST /api/culling/auto` and `POST /api/culling-group/faces` accept an optional `profile` id; an explicit `strictness`/`min_keep_per_group` in the request wins over the preset.

## Scenes

Settings for the Scenes view, which groups burst-lead photos into chronological scenes (split on gaps in capture time) for story-order culling:

```json
{
  "scenes": {
    "gap_minutes": 20.0,
    "min_size": 2,
    "max_photos": 5000,
    "max_scene_size": 60,
    "adaptive": true,
    "adaptive_k": 6.0
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `gap_minutes` | `20.0` | Gap between consecutive burst leads that starts a new scene (the floor when `adaptive` is on) |
| `min_size` | `2` | Minimum photos for a scene to be shown |
| `max_photos` | `5000` | Maximum burst-lead photos loaded for scene grouping |
| `max_scene_size` | `60` | Larger scenes are split again at their largest internal gaps |
| `adaptive` | `true` | Widen the gap to `adaptive_k × median` of the shoot's gaps (tighter for rapid shooting, looser for sparse trips) |
| `adaptive_k` | `6.0` | Multiplier applied to the median gap when `adaptive` is on |
| `split_on_moment_change` | `false` | With narrative moments computed, also split where the dominant moment changes for `moment_split_min_run` frames |
| `moment_split_min_run` | `4` | Consecutive frames a new moment must last to force a scene boundary |

## Narrative Moments

Labels each photo's scene or activity "moment" without training. The default **general** vocabulary covers `celebration`, `dining`, `beach`, `water_activity`, `mountains`, `nature_wildlife`, `cityscape`, `travel_landmark`, `concert`, `sports`, `group_gathering`, `portrait`, `children`, `pets`, `nightlife`, `ceremony`, `scenic_landscape`, `snow_winter`, `home_indoor`, `road_vehicle`, or `other`. `wedding` ships as an opt-in genre. `--detect-moments` fills them (it also runs at the end of every scan); they show as scene names and a gallery filter.

Facet compares each photo's AI caption, encoded once and stored (`caption_embedding`), with text prompts for each moment, and keeps the best match. Without a caption it uses the image embedding. Captions match more cleanly, so the `caption` signal has higher thresholds than the `image` fallback, tuned per backend. The `transformers` (SigLIP) values are conservative defaults; re-tune them if you run a SigLIP profile.

```json
{
  "narrative_moments": {
    "enabled": true,
    "prompt_template": "a photo of {desc}",
    "default_event_type": "general",
    "pooling": "max",
    "caption_min_confidence": 0,
    "thresholds": {
      "caption": {
        "open_clip": { "min_confidence": 0.30, "min_margin": 0.02 },
        "transformers": { "min_confidence": 0.12, "min_margin": 0.01 }
      },
      "image": {
        "open_clip": { "min_confidence": 0.20, "min_margin": 0.01 },
        "transformers": { "min_confidence": 0.10, "min_margin": 0.01 }
      }
    },
    "priors": {
      "enabled": true, "weight": 0.04, "caption_tag_scale": 0.25,
      "rules": [
        { "kind": "structural", "when": { "is_group_portrait": true, "face_count_min": 4 }, "boost": { "group_gathering": 1.0 } },
        { "kind": "tag", "when": { "tags_any": ["beach", "ocean", "sand"] }, "boost": { "beach": 0.8 } }
      ],
      "event_types": { "wedding": { "rules": [ { "kind": "tag", "when": { "tags_any": ["cake"] }, "boost": { "cake_cutting": 1.0 } } ] } }
    },
    "vlm_tiebreak": { "enabled": false, "min_confidence": 0.0, "min_margin": 0.04 },
    "transitions": { "stay_prob": 0.7, "forward_bias": 0.0, "weight": 0.3 },
    "event_types": { "general": { "beach": ["people at a sandy beach by the sea", "..."], "...": [] }, "wedding": { "vows": ["the couple exchanging vows at the altar", "..."] } }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Master switch; when off, `--detect-moments` and the scan hook do nothing |
| `prompt_template` | `"a photo of {desc}"` | Wrapper applied to every prompt before encoding |
| `default_event_type` | `"general"` | Active `event_types` vocabulary (`general` = 20 moments; `wedding` opt-in) |
| `pooling` | `"max"` | Per-moment score = the best single prompt match |
| `caption_min_confidence` | `0` | When > 0, caption generation skips photos that are unlabelled, `other`, or below this confidence; `0` = no gate |
| `thresholds.<signal>.<backend>.min_confidence` | caption `0.30`/`0.12`, image `0.20`/`0.10` | Below this top-1 cosine a photo is `other` (keyed by signal, then backend) |
| `thresholds.<signal>.<backend>.min_margin` | caption `0.02`/`0.01`, image `0.01`/`0.01` | Minimum top-1/top-2 cosine gap; below it the frame is `other` |
| `priors.enabled` / `priors.weight` | `true` / `0.04` | Small face/tag nudges that only break near-ties; `weight` caps each boost |
| `priors.caption_tag_scale` | `0.25` | Scales **tag** rules down on the caption signal; structural rules keep full weight |
| `priors.rules` | (general set) | List of `{kind, when, boost}` rules (see below) |
| `priors.event_types.<et>.rules` | `wedding` override | Rules that **replace** the global `rules` when that vocabulary is active |
| `transitions.stay_prob` / `forward_bias` / `weight` | `0.7` / `0.0` / `0.3` | Timeline smoothing between neighbouring frames (`weight=0` = none) |
| `vlm_tiebreak.enabled` / `min_confidence` / `min_margin` | `false` / `0.0` / `0.04` | On 12gb/16gb/24gb, re-classify only low-confidence or low-margin frames with the profile VLM |
| `event_types` | `general` + `wedding` | Per-event-type `{moment: [prompt synonyms]}`; set `default_event_type` to switch genre or add your own |

`priors.rules` format:
- `kind`: `structural` (face geometry) or `tag`.
- `when` (all must match): `is_group_portrait`, `face_count_min`/`face_count_max`, `face_ratio_min`/`face_ratio_max`, `tags_any`, `tags_all`.
- `boost`: `{moment: amount}`. A moment missing from the active vocabulary is skipped.

The VLM tie-break runs during `--detect-moments` / `--recompute-moments`.

Each scan labels only its new photos. The smoothing also looks at up to 24 photos before and after them, and at those in between, and uses the ones that already have a label, so the new photos of an event imported in two scans normally get the labels that one scan would give them. The labels of earlier photos, also of those next to the new ones, change only with `--recompute-moments`. Photos without a readable date are smoothed only among themselves, within one run.

> **Caption backfill cost.** Caption embeddings are computed once and stored. A scan encodes only its new captions, but the first pass over an existing library encodes every caption: fast on GPU, hours on CPU. Run `python facet.py --detect-moments` once (GPU recommended); add `--limit N` to try a sample first.

**Discovering a library-specific vocabulary.** `python facet.py --discover-moments` clusters the stored `caption_embedding` vectors, names each cluster from its captions, and writes an `event_types.discovered` block to `scoring_config.discovered.json`. It never changes the active config. To adopt it, copy `discovered` into `event_types`, set `default_event_type` to `discovered`, and run `--recompute-moments`. `--discover-min-cluster-size N` controls granularity (smaller = more, finer moments).

## OCR

In-photo text search: reads words *inside* your photos (street signs, shop fronts, race bibs, book spines, slides, whiteboards, scanned documents) into `photos.ocr_text`. That text is then searchable from the gallery search box like any caption or tag; `GET /api/search?scope=text` searches text fields only.

**Off by default**, and it needs an engine installed:

```bash
pip install easyocr           # or: pip install -e .[ocr]
```

Then enable it and run the pass:

```json
{
  "ocr": {
    "enabled": false,
    "languages": ["en", "fr"],
    "min_confidence": 0.4,
    "full_resolution": false
  }
}
```

```bash
python facet.py --detect-text      # only photos never evaluated
python facet.py --recompute-text   # re-read the whole library
```

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `false` | Master switch; `--detect-text` refuses to run while it is `false` |
| `languages` | `["en", "fr"]` | Language codes passed to the engine; one script family per run (easyocr rejects e.g. `en` + `ja`) |
| `min_confidence` | `0.4` | Drop detections scored below this (0–1); raise it against noise, lower it for faint text |
| `full_resolution` | `false` | OCR the original instead of the 640px thumbnail (much slower; falls back to the thumbnail when offline) |

Notes:
- `ocr_text` is `NULL` until a photo is evaluated, and `''` when it has no text. `--detect-text` reads only `NULL` photos; `--recompute-text` re-reads everything.
- **No `--rebuild-fts` needed:** the pass updates the search index as it writes. `python database.py --rebuild-fts` is only for a database created before OCR existed, and `init_database` handles that for you.
- The 640px thumbnail already resolves signs, posters and document headings.

**Engines.** `easyocr` (Apache-2.0, PyTorch) is the default and reuses Facet's existing stack. Its weights (~113MB) download from the project's GitHub releases on first run. The `tesseract` binary plus `pytesseract` is used when easyocr is absent, but reads scene text less well. With neither installed, the pass exits with an error.

**Cost.** About 0.4s per thumbnail on CPU, so a 50k-photo library is an overnight one-time job; later scans only add new photos. A GPU is used automatically when torch reports one.

## Export and Cull Destinations

Album export (`POST /api/albums/{id}/export`, modes `copy`/`symlink`) and cull-to-folder (`POST /api/cull/apply`, actions `copy_keeps` / `move_rejects`) write to a `target_dir`. It must resolve under an allowed root, or the request is refused before any file is touched.

```json
{
  "viewer": {
    "export": {
      "allowed_target_dirs": ["/data/exports"]
    },
    "cull": {
      "allow_trash": false
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `allowed_target_dirs` | *(key absent)* | Extra roots export and cull-to-folder may write into, besides the scan directories (always allowed) |
| `cull.allow_trash` | `false` | Allow cull-to-folder's `trash_rejects` action (OS trash via `send2trash`, recoverable); off hides the option |

**Multi-frame sets and bulk actions.** With `hide_brackets` / `hide_panoramas` on (the default, see [Web Viewer — Default Filters](VIEWER.md#default-filters)), a selection holds only each set's representative frame, so bulk actions act on that frame only. Cull-to-folder's `include_sequence_siblings` opt-in extends a matched photo to its whole set; see [Web Viewer — Cull to folder § Multi-frame sets](VIEWER.md#cull-to-folder).

**Resolution order.** Allowed roots are `allowed_target_dirs`, then every scan directory (per-user, shared, and `path_mapping` targets). Exporting inside your photo tree needs no setup; a destination outside it needs an entry here. Symlinks and `..` are resolved before the check (`os.path.realpath()`), so a link pointing outside an allowed root is refused.

**Fail-closed by design.** With no `allowed_target_dirs` and no scan directories, copy/symlink/move export is refused.

**Troubleshooting "access denied."** The web UI shows a generic "Access denied" toast. To see why, open the browser's Network tab, find the failed `/api/cull/apply` or `/api/albums/{id}/export` request and read the `detail` field: either this allow-list, or an expired edition session. A real filesystem permission error looks different: the request succeeds, the response's `errors` count is nonzero, and the server log has a traceback per file. See [Deployment — Container Path Semantics](DEPLOYMENT.md#container-path-semantics) for the container case.

See [Web Viewer — Cull to folder](VIEWER.md#cull-to-folder) and [Web Viewer — Editor Export](VIEWER.md#editor-export).

## Score to Stars

Sidecar export can turn a photo's score into stars. Off by default: only the ratings you gave are written. The Lightroom manifest always carries the computed stars, in a separate `score_stars` field beside your rating, and uses only `thresholds`.

```json
{
  "xmp_export": {
    "score_to_rating": {
      "enabled": false,
      "thresholds": [9.0, 8.0, 7.0, 5.5],
      "only_when_unrated": true
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `false` | Write stars computed from the `aggregate` score |
| `thresholds` | `[9.0, 8.0, 7.0, 5.5]` | Lowest score for 5, 4, 3 and 2 stars. Below the last one the photo stays unrated |
| `only_when_unrated` | `true` | Skip a photo you rated, favorited, kept or rejected, and keep a rating another program wrote in the file (unless you reset your own in Facet); `false` lets the score replace your stars and that rating |

## Social Export

Crop presets for social aspect ratios, framed on the subject (`GET /api/photo/social_crop`, edition-gated). Each preset crops the full-resolution original to the largest rectangle of that aspect, centered on the subject. The subject is the BiRefNet subject box (`photos.subject_bbox`), else the union of face boxes, else the image center. See [Web Viewer — Download](VIEWER.md#download).

```json
{
  "social_export": {
    "presets": {
      "square":       { "label_key": "social_export.presets.square",       "aspect": "1:1" },
      "portrait_4x5": { "label_key": "social_export.presets.portrait_4x5", "aspect": "4:5" },
      "story_9x16":   { "label_key": "social_export.presets.story_9x16",   "aspect": "9:16" }
    },
    "jpeg_quality": 92
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `presets.<id>.label_key` | — | i18n dot-path for the preset's display name (`social_export.presets.*`) |
| `presets.<id>.aspect` | — | Target aspect as `"w:h"` (e.g. `1:1`, `4:5`, `9:16`) |
| `jpeg_quality` | `92` | JPEG quality of the exported crop |

Gated by `viewer.features.show_social_export` (default `true`). The subject box is written by the saliency pass at scan time and by `--recompute-saliency`; older photos use the face or center crop.

## Portfolio Export

Exports an album as a self-contained static HTML gallery you can upload to any web host (`POST /api/albums/{album_id}/export-portfolio`, edition-gated).

- The output folder holds `index.html` (thumbnail grid and lightbox, no external or CDN references), an `assets/` folder of sequentially named JPEGs (no library paths) and a `manifest.json`.
- Each photo uses the **original**, downscaled to `max_edge`, or the stored 640px thumbnail when the original is unreachable. The manifest records which.
- Re-exporting rewrites only its own files.

```json
{
  "portfolio": {
    "max_photos": 500,
    "max_edge": 2048,
    "jpeg_quality": 88
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `max_photos` | `500` | Larger albums are refused (the export runs synchronously) |
| `max_edge` | `2048` | Long-edge cap (px) for exported originals; the request may override it (clamped 256–8000) |
| `jpeg_quality` | `88` | JPEG quality of the exported images |

The `target_dir` uses the same allow-list as the other exports (`viewer.export.allowed_target_dirs` plus the scan directories — see [Export and Cull Destinations](#export-and-cull-destinations)). Gated by `viewer.features.show_portfolio_export` (default `true`). See [Web Viewer — Portfolio export](VIEWER.md#portfolio-export).

## Agent Endpoint (MCP)

Exposes the tools described in [AI Agents (MCP)](AGENTS.md) at `POST /mcp`: reading, driving your open tab and, depending on the token's level, changing ratings, tags and albums, culling and deleting. It is on by default.

On an open install (no `viewer.password`):
- `/mcp` serves only a read-only anonymous key, which shows nothing the open `/api` does not.
- A new token is `readonly`, unless `viewer.trusted_local_editing` is on or the session is logged in with `viewer.edition_password`: either can mint a Full-editing token, which edits only for same-machine requests.
- Tokens can be created, listed and revoked only from the computer running Facet (or in an edition session when `viewer.edition_password` is set).

```json
{
  "viewer": {
    "mcp": {
      "enabled": true,
      "bridge": true,
      "max_rows": 100,
      "max_bytes": 60000,
      "max_image_bytes": 262144,
      "call_timeout_s": 30,
      "semantic_timeout_s": 120,
      "rate_per_min": 120,
      "write_rate_per_min": 30,
      "tool_profile": "full",
      "allow_destructive": false,
      "inpage_tools": true,
      "allowed_origins": []
    }
  }
}
```

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` | Master switch for `/mcp` and `/api/mcp/*` |
| `bridge` | `true` | Allow the browser-tab bridge (`/api/mcp/bridge`) so `ui_*` tools can reach a tab; needs a single worker |
| `max_rows` | `100` | Maximum rows in one tool result (1 to 500); extra rows set `truncated: true` |
| `max_bytes` | `60000` | Maximum serialized size of one tool result in bytes (4000 to 500000). |
| `max_image_bytes` | `262144` | Maximum image size from `get_thumbnail` or `contact_sheet` (32768 to 2097152); not counted in `max_bytes` |
| `call_timeout_s` | `30` | Timeout for one tool call in seconds (1 to 300), also the `ui_*` wait for the tab (`tab_timeout`) |
| `semantic_timeout_s` | `120` | Timeout for `semantic_search` in seconds (1 to 300); it loads the embedding model, so it needs more. |
| `rate_per_min` | `120` | Tool calls per minute per token (minimum 1). |
| `write_rate_per_min` | `30` | Write calls per minute per token (minimum 1), separate so reads cannot starve writes |
| `tool_profile` | `"full"` | `"full"` lists every allowed tool; `"core"` lists an 11-tool set for small models |
| `allow_destructive` | `false` | Allow `delete_photos`, `delete_album`, `delete_person`, `merge_persons`, `cull_apply`'s `move_rejects`/`trash_rejects`, `assign_faces` with `allow_reassign`, and `unassign_faces` with `allow_delete_person` |
| `inpage_tools` | `true` | Let a signed-in tab call the server's tools from the page (`GET /api/mcp/inpage_tools`, `POST /api/mcp/call`) |
| `allowed_origins` | `[]` | Extra browser origins (e.g. `["https://photos.example.com"]`) allowed to open the tab bridge behind a `Host`-rewriting proxy; not the CORS key `viewer.allowed_origins` |

Notes:
- **`enabled: false`** turns off `/mcp` and `/api/mcp/*` (the bridge closes with code 4404). **`bridge: false`** refuses the bridge and makes `ui_*` tools return an error.
- **`write_rate_per_min`** covers the write tools, their dry runs included; see [AI Agents](AGENTS.md#changing-things).
- **`"core"`** lists `status`, `search_photos`, `semantic_search`, `get_photo`, `filter_options`, `library_stats`, `ui_show_photos`, `set_rating`, `set_favorite`, `set_rejected`, `album_add_photos`. Only the listing changes; other tools can still be called if the key's level allows. Any other value means `"full"`. See [AI Agents](AGENTS.md#permission-levels).
- **`allow_destructive: false`** hides `delete_photos`, `delete_album`, `delete_person` and `merge_persons`; the others answer `feature_disabled` naming this key. See [AI Agents](AGENTS.md#destructive-actions-preview-then-confirm).
- **`inpage_tools`** runs tools as the session, at its current level. Off, `features.mcp_inpage` is false in `/api/auth/status`. See [AI Agents](AGENTS.md#in-page-webmcp-browser-agents).
- Out-of-range numbers are clamped; a value of the wrong type uses the default. Changes apply on config reload, without a restart.

## Photo Frame / Kiosk

Serves curated best shots to kiosk devices without a login: smart photo frames, Home Assistant dashboards, ImmichFrame / Immich-Kiosk style displays. Three endpoints use a static token: `GET /api/frame/photos`, `GET /api/frame/image/{id}`, `GET /api/frame/next`. An empty `tokens` list disables the feature (the endpoints answer 404). Responses never contain file paths; photos are addressed by a signed id.

```json
{
  "frame": {
    "tokens": [],
    "count": 20,
    "max_count": 100,
    "min_aggregate": 7.0,
    "max_edge": 1920,
    "favorites_only": false,
    "categories": []
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `tokens` | `[]` | Frame tokens, one long random string per device; remove one to revoke it. **Empty = feature disabled.** |
| `count` | `20` | Default number of photos returned by `/api/frame/photos` |
| `max_count` | `100` | Hard cap on the `count` query parameter |
| `min_aggregate` | `7.0` | Minimum aggregate score for a photo to be curated |
| `max_edge` | `1920` | Long-edge cap (px) for served JPEGs; the `max_edge` query parameter can only lower it. Minted photo ids carry the cap: raising it reaches displays on their next poll, lowering it applies at once |
| `favorites_only` | `false` | When `true`, only favorited photos are curated |
| `categories` | `[]` | Allow-list of category names (empty = all categories) |

Generate a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

Curation skips rejected, junk (`junk_kind`) and blink photos and those trashed, moved or gone, applies the score, favorites and category filters, then picks a score-weighted random sample. See [Web Viewer — Photo Frame / Kiosk Endpoint](VIEWER.md#photo-frame--kiosk-endpoint) for the Home Assistant recipe.

> **Warning:** A frame token is not a user login. In [multi-user mode](#users) it ignores each user's private `directories` and can read every user's photos, not just `shared_directories`. Issue frame tokens only where every user accepts that.

## Phone Auto-Upload

A minimal **WebDAV** endpoint at `/dav` lets phone auto-upload apps (PhotoSync and similar) push photos into an **inbox directory**, which `facet.py --watch` then scores. Access uses HTTP Basic with **shared device credentials** (`username` / `password`), not a user account.

- `/dav` returns **404** until `username`, `password` and `inbox_dir` are all set.
- Every operation stays inside `inbox_dir`; path traversal, absolute-path and symlink escapes are refused.
- Uploads are written atomically and capped at `max_file_mb`.

```json
{
  "upload": {
    "username": "",
    "password": "",
    "inbox_dir": "",
    "max_file_mb": 500
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `username` | `""` | HTTP Basic username (shared device credential). **Empty = feature disabled.** |
| `password` | `""` | HTTP Basic password; use a long random string. **Empty = feature disabled.** |
| `inbox_dir` | `""` | Absolute path of the upload inbox, created on demand. **Empty = feature disabled.** |
| `max_file_mb` | `500` | Per-file size cap (MB); a larger upload is aborted and leaves no partial file |

Point `inbox_dir` at a scanned directory (or a subdirectory) so `facet.py --watch` scores uploads as they land.

Supported methods: `OPTIONS`, `PROPFIND` (depth 0/1), `MKCOL`, `PUT`, `MOVE`, `DELETE`, `GET`, `HEAD` (no `LOCK`/`UNLOCK`). A missing or wrong `Authorization` header gets `WWW-Authenticate: Basic realm="Facet upload"`. See [Web Viewer — Phone Auto-Upload](VIEWER.md#phone-auto-upload) for the PhotoSync recipe and a `curl` smoke test.

## Junk Sweep

Flags non-photo "junk" (screenshots, scanned documents, receipts, memes, presentation slides) from the **stored image embedding**, with no image decode. Each kind has a list of text prompts, and the best-matching prompt counts for that kind.

- A photo is flagged only when its best junk kind reaches `min_confidence` **and** beats the best `not_junk` prompt by `min_margin`.
- Otherwise it is stored as `not_junk` (evaluated, clean). `NULL` means not evaluated yet.
- `--detect-junk` labels only `NULL` photos (it also runs at scan end); `--recompute-junk` re-checks the whole library.
- Results go to `photos.junk_kind`, reviewed in the viewer's **Junk Sweep** queue ([VIEWER.md](VIEWER.md#junk-sweep)).

```json
{
  "junk_sweep": {
    "enabled": true,
    "prompt_template": "{desc}",
    "pooling": "max",
    "thresholds": {
      "open_clip": { "min_confidence": 0.2, "min_margin": 0.06 },
      "transformers": { "min_confidence": 0.1, "min_margin": 0.02 }
    },
    "kinds": {
      "screenshot": ["a screenshot of a phone user interface", "..."],
      "document": ["a scanned document", "..."],
      "receipt": ["a close-up photo of a paper receipt", "..."],
      "meme": ["a meme with overlaid text", "..."],
      "slide": ["a presentation slide", "..."]
    },
    "not_junk_prompts": ["a natural photograph", "a candid photo of people", "..."]
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Run junk detection during `--detect-junk` / `--recompute-junk` and at scan end |
| `prompt_template` | `"{desc}"` | Format string applied to every prompt (`{desc}` = the prompt); unchanged by default |
| `pooling` | `"max"` | Combine prompt scores per kind by `max` (best single prompt) or `mean` |
| `thresholds.<backend>.min_confidence` | open_clip `0.2`, transformers `0.1` | Minimum score for the best junk kind (per backend; CLIP/`open_clip` scores run lower than SigLIP/`transformers`) |
| `thresholds.<backend>.min_margin` | open_clip `0.06`, transformers `0.02` | How far the best junk kind must beat the best `not_junk` contrast prompt before the photo is flagged |
| `kinds` | screenshot/document/receipt/meme/slide | `{kind: [prompt synonyms]}`; add, remove or rename kinds freely |
| `not_junk_prompts` | 8 photograph prompts | Prompts describing real photographs, which keep genuine photos out of the queue |

## AI Critique

Prompt settings for the VLM critique (12gb/16gb/24gb profiles). The critique feeds the score breakdown, penalties and EXIF to the VLM and shows its reply as Observation / Assessment / Suggestions.

- The Assessment covers composition, color & light, focus/DOF & technical execution, and subject & moment, checked against the metrics.
- It is cached per photo (`photos.vlm_critique`, translations in `vlm_critique_translated`); `refresh` regenerates it.
- It runs on the stored thumbnail, so RAW files work.

```json
{
  "critique": {
    "vlm": {
      "max_new_tokens": 320
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `critique.vlm.max_new_tokens` | `320` | Token budget for the structured VLM critique generation |

See [Web Viewer — AI Critique](VIEWER.md#ai-critique).

## VLM Backend

Selects where the caption/tag vision-language model runs. `local` (default) uses the built-in Qwen model of the 12gb/16gb/24gb profiles. The two remote backends use an external server, so captions and VLM tagging also work on the **legacy/8gb profiles that ship no local VLM**.

```json
{
  "vlm_backend": {
    "type": "local",
    "ollama": {
      "base_url": "http://localhost:11434",
      "model": "qwen2.5vl:7b",
      "timeout_seconds": 120
    },
    "openai_compatible": {
      "base_url": "http://localhost:1234/v1",
      "api_key": "",
      "model": "qwen2.5-vl-7b",
      "timeout_seconds": 120
    }
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `type` | `"local"` | `local` (built-in Qwen), `ollama` (Ollama REST API) or `openai_compatible` (LM Studio, vLLM, OpenRouter, …) |
| `ollama.base_url` | `"http://localhost:11434"` | Ollama server base URL (images go to `POST /api/generate`) |
| `ollama.model` | `"qwen2.5vl:7b"` | Ollama model tag (must be a vision model already pulled on the server) |
| `ollama.timeout_seconds` | `120` | Per-request timeout for Ollama calls |
| `openai_compatible.base_url` | `"http://localhost:1234/v1"` | Base URL **including the `/v1` suffix** (requests go to `{base_url}/chat/completions`, image as an `image_url` data URI) |
| `openai_compatible.api_key` | `""` | Sent as `Authorization: Bearer <key>`; leave empty for keyless local servers |
| `openai_compatible.model` | `"qwen2.5-vl-7b"` | Model name passed to the endpoint |
| `openai_compatible.timeout_seconds` | `120` | Per-request timeout for OpenAI-compatible calls |

The backend drives captions (`--generate-captions` and `/api/caption`), the VLM critique (`/api/critique?mode=vlm`), VLM re-tagging (`--recompute-tags-vlm`) and the narrative-moment tie-break. A failed remote request fails only that photo (logged, no tags or caption). In-scan tagging still uses the profile's tagger; run `--recompute-tags-vlm` to apply a remote backend to an existing library.

Photos are reduced to about 0.4 megapixels before they are sent, the same limit as for the built-in Qwen3 and Qwen3.5 models. For Ollama, Facet also switches off the model's thinking, which would use up the short answer. The `openai_compatible` servers have no common field for this, so switch thinking off on the server if the model has it on by default (vLLM: `--default-chat-template-kwargs '{"enable_thinking": false}'`).

## Distortion Attributes

Advisory distortion labels. `--recompute-distortions` compares each photo's stored CLIP/SigLIP embedding with prompts for common defects (motion blur, color cast, oversharpening, …) and stores the likely ones. They never affect the score; they show as warning chips in the critique dialog.

```json
{
  "distortion_attributes": {
    "enabled": true,
    "top_n": 5,
    "thresholds": {
      "open_clip":    { "temperature": 0.02, "min_confidence": 0.6 },
      "transformers": { "temperature": 0.05, "min_confidence": 0.6 }
    },
    "vocabulary": {}
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `true` | Compute distortion attributes during `--recompute-distortions` |
| `top_n` | `5` | Maximum number of distortion labels kept per photo |
| `thresholds.<backend>.temperature` | open_clip `0.02`, transformers `0.05` | Softmax temperature over the prompt scores, per embedding backend (scales differ, as in `narrative_moments`) |
| `thresholds.<backend>.min_confidence` | `0.6` | Minimum probability for a distortion label to be kept |
| `vocabulary` | `{}` | Optional override of the built-in prompts (`{attribute: [prompt synonyms]}`); empty = defaults |

## Skin Tone

Advisory check of portrait skin tone. `--recompute-skin-tone` measures cheek colour on the stored face thumbnails and flags portraits whose skin drifts green, magenta, blue or yellow. It never affects the score; the result shows as a note in the critique dialog.

```json
{
  "skin_tone": {
    "cast_delta_threshold": 12.0
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `cast_delta_threshold` | `12.0` | Minimum CIEDE2000 distance from natural skin tones before a color cast is flagged |

## Immich Sync

One-way sync of Facet star ratings and favorites to an [Immich](https://immich.app/) server over its REST API. Assets are matched by `originalPath` through `path_map`. Run `--immich-sync` (test first with `--immich-test`); see [Commands — Immich Sync](COMMANDS.md#immich-sync).

```json
{
  "immich": {
    "url": "",
    "api_key": "",
    "path_map": [
      { "facet_prefix": "", "immich_prefix": "" }
    ],
    "push": {
      "ratings": true,
      "favorites": true,
      "rejected": false,
      "top_picks_album": "",
      "top_picks_min_rating": 4
    },
    "webhook": {
      "token_env": "",
      "header": "x-facet-token",
      "max_pending": 500
    },
    "timeout_seconds": 30
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `url` | `""` | Base URL of the Immich server (e.g. `http://nas:2283`) |
| `api_key` | `""` | Immich API key, sent as the `x-api-key` header |
| `owner_id` | `""` | Optional exact owner ID; assets without it or owned by someone else are skipped |
| `library_id` | `""` | Optional exact library ID; empty = no library filter |
| `path_map` | `[{facet_prefix, immich_prefix}]` | Prefix rewrites from Facet paths to Immich `originalPath`; the first matching `facet_prefix` wins |
| `push.ratings` | `true` | Push star ratings (only 1–5 are written, never 0/−1) |
| `push.favorites` | `true` | Push the favorite flag |
| `push.rejected` | `false` | Push `rating: -1` for photos rejected in Facet's culling darkroom. Requires `push.ratings` |
| `push.top_picks_album` | `""` | Optional Immich album name that collects pushed photos above the rating threshold. Empty = no album |
| `push.top_picks_min_rating` | `4` | Minimum star rating for a photo to be added to `top_picks_album` |
| `webhook.token_env` | `""` | Environment variable holding the inbound webhook's shared secret; empty or unset disables the webhook |
| `webhook.header` | `"x-facet-token"` | Header Immich's workflow sends the token in |
| `webhook.max_pending` | `500` | Cap on the remembered-but-unscored path list reported by the next sync |
| `timeout_seconds` | `30` | Per-request REST timeout |

`--immich-sync` supports `--dry-run` (matches every asset, writes nothing) and `--user` (pushes that user's `user_preferences` ratings in multi-user mode). Facet uses the REST API only and never touches the Immich database.

## Timeline

Settings for the chronological timeline view:

```json
{
  "timeline": {
    "photos_per_group": 30
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `photos_per_group` | `30` | Photos loaded per date group; higher shows more per date but makes pages heavier |

## Map

Settings for the interactive map view:

```json
{
  "map": {
    "cluster_zoom_threshold": 10
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `cluster_zoom_threshold` | `10` | Zoom level where single markers replace clusters; 1 (world) to 18 (street) |

## Translation

Settings for AI caption translation via MarianMT:

```json
{
  "translation": {
    "target_language": "fr"
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `target_language` | `"fr"` | Target language for `--translate-captions`: `fr`, `de`, `es`, `it`, `pt` (Brazilian Portuguese) |

Translation uses Helsinki-NLP MarianMT models on the CPU; no GPU is needed.

## Aesthetic CLIP (R2)

An extra aesthetic score computed from the cached CLIP/SigLIP embeddings and text prompts. Use `scripts/benchmark_aesthetic.py` to measure the effect of a prompt change on AVA.

```json
{
  "aesthetic_clip": {
    "positive_prompts": [
      "a professional, high-quality photograph",
      "an aesthetically beautiful image",
      "a masterful, award-winning photograph",
      "a sharp, well-composed photograph",
      "a stunning, visually striking image"
    ],
    "negative_prompts": [
      "a low-quality, amateur photograph",
      "a blurry, poorly composed photograph",
      "an unattractive, mundane snapshot",
      "a noisy, badly lit photograph",
      "a boring, forgettable image"
    ]
  }
}
```

Empty arrays use the defaults in `analyzers/aesthetic_clip.py`. Re-run the AVA benchmark before changing them: the defaults score SRCC ~0.52 on `ava_test/`, and edits easily drop it to ~0.30.

## Adding alternative VLM tagger / critique models (R3)

Each profile's `tagging_model` (e.g. `qwen3.5-2b`) names a model entry in the same `models` section. To try another VLM (Pixtral-12B, InternVL-2.5, etc.):

1. Add a model entry under `models`:
   ```json
   "pixtral_12b": {
     "model_path": "mistralai/Pixtral-12B-2409",
     "torch_dtype": "bfloat16",
     "max_new_tokens": 100,
     "vlm_batch_size": 1
   }
   ```
2. Point a profile at it:
   ```json
   "profiles": {
     "24gb": { "tagging_model": "pixtral_12b", ... }
   }
   ```
3. Run `python facet.py --recompute-tags-vlm` to re-tag.

No code changes needed. Spot-check ~30 photos side by side before making it the default.

## Server Secret

The secret that signs session tokens and photo-frame links is **not** a key in this file. It lives in `.facet_secret` beside `scoring_config.json` (mode `0600`, gitignored) and is generated on first run.

- Override: the `FACET_JWT_SECRET` environment variable.
- Rotate: `python database.py --rotate-secret`.

A `share_secret` from an older install is moved into that file on the next start and removed from `scoring_config.json`. See [Secret storage and rotation](DEPLOYMENT.md#secret-storage-and-rotation).
