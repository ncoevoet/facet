# Face Recognition

> 🌐 **English** · [Français](fr/FACE_RECOGNITION.md) · [Deutsch](de/FACE_RECOGNITION.md) · [Italiano](it/FACE_RECOGNITION.md) · [Español](es/FACE_RECOGNITION.md) · [Português](pt/FACE_RECOGNITION.md) · [简体中文](zh/FACE_RECOGNITION.md)

Facet uses InsightFace for face detection and HDBSCAN for clustering faces into persons.

## Overview

1. **Detection** - InsightFace buffalo_l model detects faces and extracts 512-dim embeddings
2. **Clustering** - HDBSCAN groups similar embeddings into person clusters
3. **Management** - Web viewer for merging, renaming, and organizing persons

## Complete Workflow

### Step 1: Extract Faces

During photo scanning, faces are automatically extracted:

```bash
python facet.py /path/to/photos
```

For existing photos without faces:

```bash
python facet.py --extract-faces-gpu-incremental  # New photos only
python facet.py --extract-faces-gpu-force        # All photos (replaces faces photo by photo)
```

### Step 2: Cluster Faces

Group similar faces into persons:

```bash
python facet.py --cluster-faces-incremental  # Preserves existing persons
```

**Clustering modes:**

| Command | Behavior |
|---------|----------|
| `--cluster-faces-incremental` | Preserves the existing persons, groups all faces again and matches the groups to them |
| `--cluster-faces-incremental-named` | Preserves only named persons and those with a manually added face |
| `--cluster-faces-force` | Deletes every person except those with a manually added face, full re-cluster |

### Step 3: Review and Merge

Find duplicate person clusters:

```bash
python facet.py --suggest-person-merges
python facet.py --suggest-person-merges --merge-threshold 0.7  # Stricter
```

This opens the merge-suggestions page in the browser.

### Step 4: Manage in the Viewer

The remaining work happens in the web viewer, following the pipeline **Extract → Cluster → Merge → Manage**:

- **Merge** duplicate clusters on the Merge Suggestions page.
- **Manage** persons (merge, batch merge, split, hide, rename, delete) on the Manage Persons page.

See [Viewer Integration](#viewer-integration) for the full UI reference.

## Configuration

### Face Detection

```json
{
  "face_detection": {
    "min_confidence_percent": 65,
    "min_face_size": 20,
    "blink_ear_threshold": 0.28
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `min_confidence_percent` | `65` | Minimum detection confidence |
| `min_face_size` | `20` | Minimum face size in pixels (InsightFace only, see note) |
| `blink_ear_threshold` | `0.28` | Eye Aspect Ratio for blink detection |

In commercial mode the YuNet detector uses fixed values (0.7 confidence, 30 px) and ignores `min_confidence_percent` and `min_face_size`.

**Faces that fill the frame.** The normal search misses a face longer than about two thirds of the photo's long side. When it leaves a photo without a face, Facet searches a small copy of the photo once more, with the same limits, also in commercial mode. A photo that already has a face keeps the result of the first search. New scans do this by themselves. For photos scanned with 1.34.0 or earlier, first scan the folder as usual: the first command below stores only the faces of a photo that was never scanned, and later scans then skip it. Then run:

```bash
python facet.py /path/to/photos --pass faces --force
python facet.py --recompute-average
python facet.py --cluster-faces-incremental
```

The first command reads every photo in the folder again and searches all of them for faces; a face that is found again keeps its name. It also updates the silhouette flag. The second one updates categories and scores, the third one groups the new faces. `--extract-faces-gpu-incremental` also finds these faces, but it leaves the photo's face count, category and score as they are.

### Face Clustering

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
| `min_faces_per_person` | `2` | Minimum photos to create a person |
| `min_samples` | `2` | HDBSCAN min_samples parameter |
| `thresholds_by_model` | see JSON | Per model: `auto_merge_distance_percent` and `merge_threshold` (ArcFace `15` / `0.6`, SFace `27.5` / `0.65`) |
| `use_gpu` | `"auto"` | GPU mode: `auto`, `always`, `never` |

### Face Processing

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
    "refill_batch_size": 100
  }
}
```

## Clustering Algorithms

`clustering_algorithm` sets how the CPU groups the faces. Keep the default, `best`:

| Algorithm | Persons | How it works |
|---|---|---|
| `best` | Exact | Compares many faces at once, on all CPU cores |
| `prims_kdtree`, `prims_balltree` | The same as `best` | One pair of faces at a time, on one core: much slower |
| `boruvka_balltree`, `boruvka_kdtree` | Can differ from `best` | An approximate search |

**How long it takes:** on a 6-core desktop processor (Ryzen 5 7600X), `best` grouped the 145,791 faces of a real library in about 8 minutes and 20,000 of them in about 15 seconds. Twice as many faces take up to four times as long. `prims_kdtree` took about 3.5 minutes for the same 20,000 and would need hours for 145,791. If `best` fails, for example for lack of memory, a warning is logged and the slower method of `prims_kdtree` takes over.

## GPU Clustering (cuML)

Facet groups faces on the processor, also in its Docker images, which do not contain cuML. If you install RAPIDS cuML yourself (NVIDIA GPU, conda), Facet uses it for this step. Whether that is faster than the processor has not been measured.

### Installation

```bash
# Conda
conda install -c rapidsai -c conda-forge -c nvidia cuml cuda-version=12.0

# Pip
pip install --extra-index-url https://pypi.nvidia.com/ "cuml-cu12"
```

### Configuration

```json
{
  "face_clustering": {
    "use_gpu": "auto"
  }
}
```

| Mode | Behavior |
|------|----------|
| `"auto"` | Use GPU if cuML available, fallback to CPU |
| `"always"` | Try GPU, warn and fallback if unavailable |
| `"never"` | Always use CPU |

**Note:** cuML uses its own HDBSCAN implementation. The `algorithm` and `leaf_size` parameters only apply to CPU clustering.

### GPU and CPU do not produce identical clusters

On the same faces and parameters, cuML makes slightly more, smaller clusters than CPU clustering (about 1.1–1.2× as many). Who is grouped with whom stays about the same, but cluster *counts* differ between a GPU and a CPU run. The first run on the processor therefore changes some of the groups cuML made. To keep the persons you already have, use `--cluster-faces-incremental`; `--cluster-faces-incremental-named` deletes those without a name, and `--cluster-faces-force` deletes all of them. Both keep a person that has a manually added face.

**cuML is also not deterministic.** Two GPU runs on the same faces give near-identical cluster counts but different labels.

- **Person IDs are not reproducible across runs.** Name the people you care about; named persons stay stable.
- **Do not diff two clustering runs by label.** Compare face membership instead.

CPU clustering with a fixed `algorithm` is deterministic for the same input.

### Re-clustering and curated people

`--cluster-faces-incremental` keeps the existing person records, except an unnamed one left without faces; `--cluster-faces-incremental-named` keeps only those with a name; `--cluster-faces-force` keeps none. Every mode keeps a person that has a manually added face. All three recompute the person of every face except the manually added ones.

- **Nothing new, nothing to do.** `--cluster-faces-incremental` and `--cluster-faces-incremental-named` stop at once when the last completed run used the same command and no face, person, correction or clustering setting changed since. They then only make the person pictures that are still missing. `--cluster-faces-force` always groups all faces again.
- **Interruptions are safe.** Changes are written in one step at the end; a run stopped before then changes nothing.
- **Viewer edits during a run.** A face you reassign while the run is writing its results (the last few seconds) keeps your choice, and the run logs how many it skipped. A save sent then waits for the run; one that waits more than 5 s is refused with "library busy" and must be repeated. An edit made earlier, while faces are still being clustered, is overwritten.

A rebuilt cluster goes back to an existing person when either:

1. its mean embedding is within `merge_threshold` (default 0.6 cosine for ArcFace, 0.65 for SFace) of that person's stored centroid, **or**
2. at least half of its faces belonged to that person before the run.

Rule 2 matters for people photographed over many years: their faces split into tight sub-clusters that sit far from the single averaged centroid. Without it, most faces of named people would not be returned to them.

Because rule 2 follows the previous assignment, an earlier mistake is carried forward. Use `--cluster-faces-force` to start from scratch. When a cluster's faces split evenly between two people, the person who owns its lowest-numbered previously assigned face wins.

## Blink Detection

Uses Eye Aspect Ratio (EAR) from InsightFace 106-point landmarks.

### How It Works

EAR measures the ratio of eye height to width. When eyes close, EAR drops below the threshold.

### Configuration

```json
{
  "face_detection": {
    "blink_ear_threshold": 0.28
  }
}
```

Lower threshold = stricter detection (more photos flagged as blinks).

### Recompute After Threshold Change

```bash
python facet.py --recompute-blinks
```

Only processes photos with faces, no GPU needed.

## Optional OFIQ face quality (commercial mode)

In commercial mode the restricted face-quality model is unavailable. As an optional replacement, install `python-ofiq` (UNICEF's bindings over BSI's OFIQ, ISO/IEC 29794-5; MIT):

```bash
pip install python-ofiq
```

- Wheels exist for Linux x86-64 and macOS arm64 only (on Windows, use WSL2 or Docker). It works with numpy 2 and OpenCV 4.8+.
- On first use Facet downloads the OFIQ models (about 400 MB, MIT/Apache-2.0, SHA-256 pinned) into `pretrained_models/ofiq/`.
- OFIQ's score (0-100) is divided by 10 and stored in `face_quality_iqa`. A photo's value is 0.7 x its worst face + 0.3 x the mean.
- Without `python-ofiq` the column stays NULL and its weight is spread over the other metrics.

## Per-face Expression Signals (eyes-open + smile)

Each face stores two 0-10 scores, used by the culling face panel and photo-level scores: `eyes_open_score` (10 = wide open, 0 = fully closed) and `smile_score` (5 = neutral, 10 = broad smile, 0 = frown).

A photo's own eyes-open score is the lowest one of its main faces, those at least 80% as tall as the tallest face. A scan stores it, and choosing a burst's best frame uses it. For photos scanned earlier, run `python facet.py --recompute-eyes-expression`, then `python facet.py --recompute-burst`. If you have already run duplicate detection, also run `python facet.py --detect-duplicates` again, which picks its best frame the same way among the full-size copies. If they were scanned without MediaPipe, run `python facet.py --recompute-face-signals --force` first: it recalculates each face's scores from the stored landmarks, and also replaces MediaPipe scores.

Two backends produce them on the same scale:

1. **Geometry (always available).** Computed from the stored InsightFace 106-point
   landmarks: Eye Aspect Ratio for eyes, mouth-corner lift for smile.
   `--recompute-face-signals` can backfill them with no GPU and no image reads.
2. **MediaPipe blendshapes (optional).** During scanning and face extraction, each
   face crop runs through the MediaPipe Face Landmarker, whose blendshapes
   (`eyeBlink*`, `mouthSmile*`, `mouthFrown*`) map to the same scales. It reads
   closed eyes, subtle smiles and turned heads better, so its value **replaces**
   the geometric one. If MediaPipe or its model is missing, or the crop is too
   small, the geometric value is kept. The scan log says so once: an info line when MediaPipe
   is not installed, a warning when it is installed but fails to load.

### Installing MediaPipe

MediaPipe is optional, and the macOS app does not include it.

Facet pins 0.10.33 because newer wheels (Windows, macOS and Linux) send usage statistics to Google and cannot be told not to ([MediaPipe issue 6291](https://github.com/google-ai-edge/mediapipe/issues/6291)), so do not upgrade it.

**Docker.** Every x86_64 image published after v1.33.1 ships MediaPipe 0.10.33 with the GLES/EGL libraries it needs. Nothing to install.

**Native install.** Install it **without** its bundled `opencv-contrib-python`,
which would clash with Facet's `opencv-python` (both provide `cv2`):

```bash
pip install mediapipe==0.10.33 --no-deps
pip install absl-py flatbuffers matplotlib
```

Never run a plain `pip install mediapipe`.

Where 0.10.33 has no wheel (ARM Windows or Linux, Intel Macs), run `pip uninstall mediapipe` instead and do not install matplotlib for it.

On Linux, MediaPipe also needs the GLES and EGL system libraries. On Debian or Ubuntu:

```bash
sudo apt-get install libgles2 libegl1
```

Without them the import works but the face landmarker fails with `libGLESv2.so.2: cannot open shared object file`, and Facet falls back to geometry.

**Check it.** Run `python facet.py --doctor` (Docker: `docker compose exec -u facet facet python facet.py --doctor`) and read the `MediaPipe runtime` line:

- `[OK]`: the face landmarker loads. If the model bundle is not downloaded yet, the line says the native library loads and the bundle follows on the first face pass.
- `[!!]`: MediaPipe is installed but cannot run, or is newer than the pinned 0.10.33 and so not known to be free of the usage-statistics uploader. The line says which and gives the fix.
- info: MediaPipe is not installed, or `face_detection.blendshapes.enabled` is `false` (a newer version still gets `[!!]`).

The `MediaPipe face_landmarker` line next to the model licences only checks the licence. It does not load anything.

### Model bundle

The `face_landmarker.task` bundle (~3.6 MiB, Apache-2.0) downloads on first use
to `pretrained_models/face_landmarker.task`. Offline, download it from
`https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`
and place it there. If the download fails, Facet warns once and uses geometry.

### Configuration

```json
{
  "face_detection": {
    "blendshapes": {
      "enabled": true,
      "min_crop_size": 192,
      "blink_pose_gate_deg": null
    }
  }
}
```

- `enabled` (default `true`): use blendshapes when MediaPipe and the model are
  available. Set `false` to force geometry only.
- `min_crop_size` (default `192`): faces whose padded crop is smaller than this
  (px, shorter side) use geometry instead of an upscaled crop.
- `blink_pose_gate_deg` (default `null` = off): commercial-mode (MediaPipe) analyzer only. A face turned by more than this many degrees (|yaw| or |pitch|) gets no blink verdict and no eyes-open / smile score, since a turned head looks like closed eyes. Testing found no cutoff between 20° and 45° that helped, so it ships off; set it only if your library has many strongly turned faces. It must be a positive number. It applies to newly scanned photos; existing `is_blink` values change only on rescan.

### Recompute

`--recompute-face-signals` uses stored landmarks only: it is **geometry-only** and
does not run MediaPipe. To refresh the MediaPipe scores, re-extract faces with
`--extract-faces-gpu-force`. Both change the faces only: run
`--recompute-eyes-expression` afterwards for the photos' own eyes-open scores.

## Face Thumbnails

Thumbnails are stored in the database for fast display.

### Storage

- Generated during scanning from full-resolution images
- Stored in `faces.face_thumbnail` column as JPEG BLOBs (~5-10KB each)
- Used by clustering and viewer instead of regenerating

### Regeneration

```bash
# Generate missing thumbnails
python facet.py --refill-face-thumbnails-incremental

# Regenerate ALL thumbnails
python facet.py --refill-face-thumbnails-force
```

Both commands use parallel processing for speed. Face extraction and thumbnail regeneration both save results in batches. A database write error stops the job and rolls back the failing batch, while earlier committed batches remain in the library. To resume, re-run the extraction command you used, or `--refill-face-thumbnails-incremental` for missing thumbnails. `--refill-face-thumbnails-force` starts again from the beginning; a face whose photo cannot be read keeps its current thumbnail. A RAW file that is clearly smaller than when it was scanned, such as a half-finished copy, counts as unreadable.

`--extract-faces-gpu-force` replaces a photo's faces, in one transaction, only after its new detection succeeded, also when it finds no face. A stopped run therefore leaves every photo with either its old or its new faces; running it again starts from the first photo. A photo that cannot be read or analysed (offline drive, damaged file, a RAW file cut as above, an all-black decode) keeps its faces and is counted and named at the end of the run. Photos that Facet trashed or moved, or that are marked missing, are left out and keep their faces.

## Database Schema

### faces Table

| Column | Type | Description |
|--------|------|-------------|
| `id` | INTEGER | Primary key |
| `photo_path` | TEXT | Foreign key to photos |
| `face_index` | INTEGER | Index within photo |
| `embedding` | BLOB | 512-dim face embedding |
| `bbox_x1`, `bbox_y1`, `bbox_x2`, `bbox_y2` | INTEGER | Bounding box corners |
| `confidence` | REAL | Detection confidence |
| `person_id` | INTEGER | Foreign key to persons |
| `face_thumbnail` | BLOB | JPEG thumbnail |
| `landmark_2d_106` | BLOB | 106-point landmarks (blink detection) |
| `embedding_model` | TEXT | Recognition model tag (default `arcface_buffalo_l`) |

### persons Table

| Column | Type | Description |
|--------|------|-------------|
| `id` | INTEGER | Primary key |
| `name` | TEXT | Person name (NULL = auto-clustered) |
| `representative_face_id` | INTEGER | Best face for avatar |
| `face_count` | INTEGER | Number of faces |
| `centroid` | BLOB | Cluster centroid embedding |
| `auto_clustered` | INTEGER | 1 if auto-generated |
| `face_thumbnail` | BLOB | Person avatar thumbnail |
| `is_hidden` | INTEGER | 1 = excluded from filters/suggestions |

## Incremental vs Force Modes

### Incremental Clustering

- Keeps the existing persons, except an unnamed one left without faces
- Clusters all faces again, except manually added ones
- Matches new clusters to existing persons via centroid similarity
- Updates centroids after merging

**Use when:** Adding new photos to existing collection

### Force Clustering

- Deletes every person, named ones included, except those with a manually added face
- Full re-cluster from scratch

**Use when:** Starting fresh or major algorithm changes

### Incremental-Named Clustering

- Keeps only the persons with a name or a manually added face
- Deletes the other persons
- Clusters all faces again, except manually added ones

**Use when:** Maintaining curated names while refreshing auto-detected clusters

## Viewer Integration

### Person Filter

- Dropdown shows persons with face thumbnails
- Filter gallery by person

### Person Gallery

- Click person in dropdown to view all their photos
- Clicking a person applies a `person_id` filter on the gallery (no dedicated per-person route)

### Manage Persons Page

Access via header button or `/persons`:

- **Grid View** - All recognized persons
- **Merge** - Select source, click target, confirm
- **Batch Merge** - Select multiple persons and merge into one target
- **Split** - Move selected faces into a new person
- **Hide** - Exclude a cluster from the list, filters, and merge suggestions
- **Delete** - Remove person cluster
- **Rename** - Click name to edit inline

### Create a Person

You can name a face the clusterer missed straight from the gallery:

1. On a photo card, open the person actions and pick an unassigned face.
2. In the person picker, choose **Create new person** and type a name.
3. The face is attached to the new person (`auto_clustered = 0`).

A face that already belongs to another person is moved, and a person left with no
faces is deleted. In multi-user mode you can only attach faces from photos in your
own or shared directories. API: `POST /api/persons` (see [API.md](API.md)).

### Needs Naming

The Manage Persons page lists large unnamed clusters in a **Needs naming**
tab, each with a name field. A cluster appears there when it has at least
`viewer.persons.needs_naming_min_faces` faces (default `5`).

Unnamed means no name or a blank one, whether the cluster came from clustering or a split; hidden (ignored) persons are left out. The tab is shown in edition mode only, beside **Named**, which lists named persons only, so each person appears once; **Named** is the tab the page opens on.

### Merge Suggestions Page

Access via `/merge-suggestions` or the "Merge Suggestions" button on the Manage Persons page:

- Shows pairs of persons whose faces look alike
- **Threshold slider** — similarity cutoff (lower = more suggestions)
- **One-click merge** — merge a suggested pair
- **Batch merge** — merge several suggestions at once. A named person is kept over an unnamed one, otherwise the one with more faces. After a single merge, the other pairs show the person kept. A pair naming a person who is already gone is left out of a batch merge, and the number left out is shown

### Photo Cards

- Small face thumbnails (avatars) shown for recognized people
- Configurable via `viewer.face_thumbnails.output_size_px`

## Embedding-space marker (recognition-model safety)

Each face stores the recognition model that produced it in `embedding_model` (default `arcface_buffalo_l`, the InsightFace `buffalo_l` / ArcFace `w600k_r50` model). Embeddings from different models cannot be compared, so clustering uses only the **active** model's faces. A `NULL` tag counts as ArcFace. If faces from another model are present, Facet excludes them and logs a warning.

### Swapping the recognition model (e.g. AdaFace) — deferred plan

AdaFace (better clustering of blurry or candid faces) is **not implemented yet**. Adopting it would need a full re-extraction and re-cluster (`--extract-faces-gpu-force` then `--cluster-faces-force`), because ArcFace and AdaFace embeddings are not comparable.

### Mixed libraries, re-extraction and unknown values

- **Mixed libraries.** A library can hold ArcFace (512-d) and SFace (128-d) faces at once. Clustering, merge suggestions, similar-person search and centroids each use one model at a time (`persons.centroid_model` records it).
  - The incremental and named-only modes leave the other model's faces and persons alone.
  - `--cluster-faces-force` clears every face assignment and deletes every person, named ones included, whatever the model. Only manually added faces and their persons stay.
  - To move a library to the active model, run `--extract-faces-gpu-force` (permissive extractor in commercial mode; named persons are kept), then `--cluster-faces-incremental`.
- **Warnings.** A scan warns when stored faces use a model other than the active one, and `--doctor` reports it too. In commercial mode `--doctor` lists what a scan actually loads (YuNet, SFace, Q-ReAlign, plus OFIQ when `python-ofiq` is installed). On CUDA, a scan warns once when InsightFace runs on the CPU; see the `--doctor` ONNX Runtime section and [Installation › ONNX Runtime for face detection](INSTALLATION.md#onnx-runtime-for-face-detection).
- **Named persons survive re-extraction.** `--extract-faces-gpu-force` gives each re-detected face back to the named person whose old face box overlaps it (IoU >= 0.5, one-to-one). Unmatched faces wait for the next clustering run. The assignment moves in the same transaction as the faces, so a stopped run loses none. Rescanning a photo keeps its named persons the same way. On a photo whose picture was edited or replaced (the file has another size than the stored one and shows something else), both compare the faces themselves instead of their place, and a face without a clear match waits for the next clustering run. The suggestions you refused in **Review matches** (**Not** *name*) and the picture you chose for a person move to the new face by the same rules; without a match they are dropped. After a change of the face model, a group without a name does not keep its picture, even when its face is found again.
- **Unknown is not zero.** Without MediaPipe, the permissive analyzer cannot measure eyes, smile or blinks, so they are stored as NULL; blink filters and penalties treat NULL as "not a blink". If a photo's face pass fails, `face_count`, `face_ratio` and `is_group_portrait` are NULL and its stored faces are kept, without their place in the picture if that was edited or replaced; it scores as having no face until rescanned.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Clustering takes hours | Set `clustering_algorithm` to `best` (the default) |
| Too many small clusters | Increase `min_faces_per_person` |
| Faces not grouping | Decrease `merge_threshold` |
| GPU clustering fails | Check cuML installation, use `"never"` to force CPU |
| Thumbnails missing | Run `--refill-face-thumbnails-incremental` |
| Wrong blink detection | Adjust `blink_ear_threshold`, run `--recompute-blinks` |
| "Excluded N faces from non-active embedding space" warning | A recognition-model change left mixed embeddings — run `--extract-faces-gpu-force` then `--cluster-faces-incremental` |
