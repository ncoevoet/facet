# Commands Reference

> 🌐 **English** · [Français](fr/COMMANDS.md) · [Deutsch](de/COMMANDS.md) · [Italiano](it/COMMANDS.md) · [Español](es/COMMANDS.md) · [Português](pt/COMMANDS.md) · [简体中文](zh/COMMANDS.md)

[Exit codes](#exit-codes) · [Scanning](#scanning) · [Preview & Export](#preview--export) · [Recompute Operations](#recompute-operations) · [Face Recognition](#face-recognition) · [Thumbnail Management](#thumbnail-management) · [Diagnostics](#diagnostics) · [Model Information](#model-information) · [Weight Optimization](#weight-optimization-pairwise-comparison) · [Configuration](#configuration) · [Tagging](#tagging) · [Database Validation](#database-validation) · [Database Maintenance](#database-maintenance) · [Web Viewer](#web-viewer) · [Common Workflows](#common-workflows)

> Requirement tags used below: `[GPU]` · `[8gb/12gb/16gb/24gb]` / `[12gb/16gb/24gb]` / `[24gb]` (VRAM profile). See the [feature matrix](INSTALLATION.md#feature-requirements).

> **Running in Docker?** Every `python facet.py …` and `python database.py …` command below becomes `docker compose exec -u facet facet python facet.py …`. Give paths as the container sees them (`/data/photos/...`), not the host path. See [Everyday commands](INSTALLATION.md#everyday-commands).

## Exit codes

Supervisors should interpret the status together with the command that ran.

| Code | Meaning |
|------|---------|
| `0` | Success, including a scan with nothing new to process. |
| `1` | A precondition or runtime failure, including an unusable lock file. |
| `2` | Invalid arguments rejected by the command-line parser, or an invalid retry plan. For `validate_db.py --auto-fix`, a repair failed. |
| `3` | With `--copy-keepers`, a copy failed or every keeper was skipped, including in preview. With `validate_db.py`, issues remain. |
| `4` | The scan had photos to process but saved none: every file failed or a required model never loaded. A scan whose GPU thread died, or a `--pass` the commercial licence refuses, exits `1` instead. |
| `5` | The scan could not read any of the supplied roots. |
| `75` | Another job holds the library lock. Retry later. |
| `130` | A scan, thumbnail refresh or Immich stack exchange was interrupted. |

## Scanning

| Command | Description |
|---------|-------------|
| `python facet.py /path` | Scan a directory (multi-pass, auto VRAM detection) |
| `python facet.py /path --force` | Score every file again, also unchanged ones and a RAW scanned before a JPEG or HEIF of the same name lay beside it |
| `python facet.py <file> --ai-edit` | Score and caption only these new files: an imported AI edit goes in its original's burst, a photo an add-on made from others stays on its own; skips the library-wide passes (the AI-edit import and `link_made_from` run this) |
| `python facet.py /path --single-pass` | Load all models at once; `legacy`/`8gb` only (see [Processing Modes](#processing-modes)) |
| `python facet.py /path --pass quality` | Run TOPIQ quality scoring only |
| `python facet.py /path --pass quality-iaa` | Run TOPIQ IAA aesthetic merit scoring only |
| `python facet.py /path --pass quality-face` | Run TOPIQ NR-Face quality scoring only |
| `python facet.py /path --pass quality-liqe` | Run LIQE quality + distortion diagnosis only |
| `python facet.py /path --pass tags` | Run tagging only (model depends on VRAM profile) |
| `python facet.py /path --pass composition` | Run SAMP-Net composition pattern detection only |
| `python facet.py /path --pass faces` | Run InsightFace face detection only |
| `python facet.py /path --pass embeddings` | Run CLIP/SigLIP embedding extraction only (writes no tags) |
| `python facet.py /path --pass saliency` | Run BiRefNet subject saliency detection only |
| `python facet.py /path --db custom.db` | Use a custom database file |
| `python facet.py /path --config my.json` | Use a custom scoring config |
| `python facet.py --resume` | Resume the last interrupted, failed or crashed scan |
| `python facet.py --retry-failed` | Re-process files that failed in the last scan (`--retry-failed all` for every run) |
| `python facet.py /path --force-since 2026-01-01` | Like `--force`, only for photos last scanned before the date |
| `python facet.py /path --watch` | Re-scan when new photos appear, after 30 s of quiet (`--watch-debounce N`). Also lists the folders every 600 s for photos written on another machine (`--watch-poll N`, `0` = off). `pip install watchdog` to notice local changes at once |
| `python facet.py /path --force-low-space` | Skip the free-space check before the scan |
| `python facet.py /path --force-library-lock` | Run even though another job holds the library lock. Unsafe: two jobs writing at once can lose results |

During continuous imports, a path that has been quiet for a full debounce interval can trigger a scan after four intervals (120 seconds by default). A failed change-triggered scan retries without new events, after one and then two debounce intervals, up to the existing three-failure limit. Every photo that still waits when a scan starts is left out of it and scanned later; this also holds for the first scan and its retries. A failed initial scan is retried the same way and keeps its initial flags, including `--force`.

**Edited and replaced photos.** A scan compares the size of each known file with the stored one. Where it differs, Facet opens the file and compares the picture with the stored thumbnail. If only the metadata changed (ratings or keywords written by Lightroom, digiKam or Facet), the scores stay and only the new size is stored. If the picture changed, the photo is scored again; ratings, favorites, albums, manual tags, captions, manual places and dates and category overrides stay. A file that cannot be read, or that changed in the last 10 seconds, waits for the next scan. After a program wrote metadata into thousands of files, the next scan opens each of them once; you can stop it and scan again later. Not noticed: another picture of exactly the same size in bytes, and photos without a stored size (`--backfill-exif-meta` stores it, which makes only later edits noticeable; for photos edited before that, scan their folder with `--force`). A RAW file counts as changed only when it shows another scene or grew by more than 32 KB, as when a scan met a half-finished copy. A RAW file that lost more than 8 KB and still shows the same scene was cut short: it keeps its scores, and each scan checks it again. If a program made the complete file smaller, scan its folder with `--force`. `--pass`, `--force-since` and `--retry-failed` skip this check; `--dry-run` only counts the files. On a drive that answers slowly, such as a network folder or a Windows drive used from Linux or Docker, the scan can skip this check for all files and says so; scan the folder with `--force` after editing.

**`--resume`** also recovers a scan killed by a crash, out-of-memory or power loss: a run still marked `running` whose heartbeat is older than `processing.scan_stale_seconds` (default 120). It reuses that run's directories. With `--force`, it skips files already re-scored since the run started (with `--pass`, only the photos that run added). It refuses to start if another scan looks live.

Without explicit paths, `--resume` skips runs without reusable scan directories, including worklist retries. If no resumable directory scan remains, supply the directories explicitly or use `--retry-failed` to retry individual files.

**Sleep.** While a scan or another command that takes the library lock runs, Facet keeps a Windows PC or a Mac from going to sleep by itself; the display may still switch off. This applies only if the computer is on mains power when the command starts. While `--watch` waits for new photos, the computer may sleep. On Linux and in Docker, Facet does not change when the computer sleeps.

**Exit codes for supervisors.** `0` means the scan ran (or found nothing new); `4` means it had photos to process and saved none of them; `5` means it never saw the library at all — every scan root is missing or unreadable (a dead network mount), so a scheduled scan fails loudly instead of reporting "no new files"; `1` also covers a mid-scan crash of the scoring worker — the photos it never reached are recorded as scan failures, so `--retry-failed` finishes them; `75` the library lock is held by another job. `--watch` treats `4` as neither success nor failure, and every other non-zero exit except `75` counts toward its consecutive-failure give-up. A change-triggered scan that outlives a generous 6-hour timeout is killed and counts as one failure, so a hung subprocess cannot stop the watcher from ever giving up; the initial scan is exempt, since a first watch over a large library (or an initial `--force`) legitimately runs longer. `--watch` forwards `--force-since`, `--single-pass` and `--pass` to every scan it spawns, and `--force` to its initial scan only (forcing every change-triggered scan would re-score the whole library each time); the one-shot worklists `--retry-failed` and `--retry-plan` are refused with `--watch`, which also needs at least one path to watch. Path resolution and permission errors mark only the affected root as unavailable. If the initial watch scan meets a busy library lock, it retries after the debounce interval without waiting for a file event and keeps its initial flags, including `--force`; later event-driven scans remain incremental.

Watch mode notices new photos in two ways. With the optional `watchdog` package, the system reports each change as it happens. A network drive (SMB, NFS, or a Windows drive in WSL) does not report what another machine writes, so watch mode also lists the folders every 10 minutes: such a photo is found within that time. Every new photo is scanned once its size and date have stayed the same for the quiet period. `--watch-poll SECONDS` changes the interval; `0` turns the listing off and needs `watchdog`. A short interval asks the server more often and can keep a sleeping disk awake. After one complete scan, each further scan looks only into the folders that hold new or changed photos; the steps after it still cover the whole library. A new or changed photo starts a scan of all folders again when the last complete scan is more than a day old, after a scan that failed or saved nothing, and after a watched folder, or a folder with photos seen before, could not be read. A photo edited on another machine without any new photo in its folder can therefore wait for that scan. With `--watch-poll 0`, every scan looks into all folders.

Without `watchdog`, as in the Docker image, watch mode works by listing alone and says so at the start. A folder whose watch cannot start (for example at the system's inotify limit) or stops later is reported by path, and the listing takes over; with `--watch-poll 0`, restart watch mode to watch that folder again. The listing also picks up a folder that goes away and comes back, and its old photos do not count as new; a new photo missed meanwhile is read by the next scan that starts. A photo that is still being copied when watch mode starts counts as already there, so the first scan may read it incomplete. A network drive that hangs holds up all folders until it answers. Watch mode exits with code `1` when no folder can be read at the start; with `--watch-poll 0`, also when no watched folder is left.

### Scan Bookkeeping

Facet records every scan (status, mode, directories, counters) and every per-file error. Ctrl+C marks the run `interrupted`, so `--resume` can continue it. An interrupted scan exits with code 130. Failed files are listed and retried only with `--retry-failed`. A photo that a later full scan saves leaves that list when the scan ends. The viewer shows scan progress from the CLI's `@FACET_PROGRESS` lines. A scan that saved none of its photos exits with code 4 (every file failed, for example a required model that would not load); a scan with nothing to do exits 0 unless every scan root is missing or unreadable (code 5, see above), and `--watch` keeps watching after a code 4. A scan skipped because another job holds the library lock exits 75; `--watch` does not count it as a failure and retries the batch after the next quiet period. After 3 consecutive failed scans, the initial scan included, `--watch` stops and exits 1.

**When a scan stops after its photos are saved.** The library-wide steps (bursts, brackets and panoramas, tags, moments, junk, vectors) run after the last photo. If a scan is stopped or crashes before they are done, the next scan runs them, even when it finds no new photos or can save none of them (it then still exits `4`). That run is listed as `post-scan` in the viewer's recorded scans. If that run itself fails (exit code 1) or crashes, later scans that save no new photo only log a warning: fix the cause, then run `python facet.py <folders> --resume` once. A scan that saves new photos also runs the steps. `--dry-run`, `--ai-edit` and the viewer's retry of failed files never run them.

**During a very long scan.** The gallery does not have to wait for the last photo to show bursts and brackets as groups: Facet also groups them between two chunks, for the first time after 2 hours and then at most every 2 hours. The pause grows with the time the last grouping took, which keeps it under about 1 % of the scan, and the log has one line each time. The steps at the end still run and settle everything, so until then a group can gain photos and get another best photo. Panoramas are marked only at the end: do not cull their photos before that. Facet leaves all grouping to the end when memory is short, in a library that already has panoramas, in a single-pass scan, and on a Mac.

### Processing Modes

**Multi-pass (default):** detects VRAM and loads models one at a time. Each pass loads its model, processes all photos, then unloads it, so high-quality models run even with limited VRAM. On a CUDA GPU with enough free memory, small models such as InsightFace, or all models of a scan that needs one pass, stay loaded between chunks (`keep_loaded`, see [CONFIGURATION.md](CONFIGURATION.md)).

**Single-pass (`--single-pass`):** loads all models at once. Faster, but needs more VRAM.

- It scores aesthetics with the CLIP+MLP head, so it applies to the `legacy` and `8gb` profiles.
- On `12gb`, `16gb` and `24gb` the aesthetic model is TOPIQ, which only multi-pass runs. A single-pass request (`--single-pass` or `processing.mode: "single-pass"`) logs a warning and runs multi-pass.
- `--pass NAME` and `--dry-run` skip that check.
- Commercial mode keeps single-pass, because native Q-ReAlign scores the aesthetic there.

**Upgrade note:** earlier versions saved a neutral 5.0 aesthetic for every photo of a single-pass scan on `12gb`/`16gb`/`24gb`. Re-scan those folders with `--force` in multi-pass. To find them: `SELECT path FROM photos WHERE scoring_model = 'topiq' AND aesthetic = 5.0 AND topiq_score IS NULL`.

**Specific pass (`--pass NAME`):** runs one pass only, to update some metrics without full reprocessing.

| Pass | Model | Output | VRAM |
|------|-------|--------|------|
| `quality` | TOPIQ | `aesthetic` score (0-10) | ~3.5 GB |
| `quality-iaa` | TOPIQ IAA | `aesthetic_iaa` (artistic merit, AVA-trained) | ~1.4 GB |
| `quality-face` | TOPIQ NR-Face | `face_quality_iqa` (face quality) | ~1 GB |
| `quality-liqe` | LIQE | `liqe_score` + distortion diagnosis (blur, overexposure, noise) | ~1.8 GB |
| `tags` | CLIP / Qwen VLM | Semantic tags from the configured vocabulary | 0-18 GB |
| `composition` | SAMP-Net | `composition_pattern` (8 patterns) + `comp_score` | ~0.8 GB |
| `faces` | InsightFace buffalo_l | Faces, landmarks, blinks, recognition embeddings | ~1 GB |
| `embeddings` | CLIP ViT-L-14 or SigLIP 2 NaFlex | `clip_embedding` for similarity and tagging | 3.5-4.3 GB |
| `saliency` | BiRefNet_dynamic | `subject_sharpness`, `subject_prominence`, `subject_placement`, `bg_separation` | ~3 GB |

Multi-pass phase measurements use monotonic wall clocks. EXIF batch time is exiftool execution seconds, mostly on a background thread that reads the next chunk's EXIF while the current chunk is processed (chunk 0 and any path a prefetch missed are read synchronously), so it is not part of decode wall time; EXIF wait is the time the decode was blocked collecting EXIF, a part of decode wall time that is also counted in the EXIF batch seconds. Summed fallback worker-seconds are included in decode wall time; parallel fallbacks can overlap. Aggregate and save are separate scan-thread intervals; save includes result preparation and commit, not just SQL. A full scan makes each photo's thumbnail where it decodes the photo, from the same open of the file (a RAW is opened once), so thumbnail time is decode-pool worker-seconds (the resize and JPEG encode), not a scan-thread interval, and the embedded-preview read that used to happen on the scan thread is now part of decode time. Restricted passes skip aggregation and photo thumbnails. Existing decode/model overlap and nested plane rebuild timings remain unchanged: do not sum every reported timer or interpret EXIF worker-seconds as a wall-time percentage. Single-pass scans are outside this instrumentation. To collect a baseline, scan a fixed 500-photo RAW/JPEG copy into a scratch database, retain the final summary, and record the revision, profile, workers, chunk size, storage and cache conditions. Repeat under identical conditions for comparisons. No reference collection or before/after benchmark is supplied; no speedup is claimed.

The scan summary also prints seconds per model (inference, and model load for the loads that did not run beside the decode, with the overlapped loads listed apart) and a `Stages` block: one `busy / wait / occupancy` line for the scan thread (`scan`, summing its serial stages, which are already in the time breakdown, plus its one wait, on the decode) and one per decode-pool stage (`decode` is the image load, including a RAW's embedded-preview read, `thumbnail` the stored thumbnail's resize and JPEG encode, `analyze` the rest of a photo's worker body, `exif_fallback`, and `exif_batch`, the batched exiftool calls, which run beside the previous chunk), followed by the time no timer covers. Pool stages are in worker-seconds, so occupancy is worker-seconds over pool size times decode wall, except `exif_batch`, whose occupancy is its exiftool seconds over the whole scan wall. `facet.py` also logs a `Post-scan <step>: N.Ns` line for each post-scan step that completes, even when the run is then interrupted or fails, and, once the whole post-scan part has finished and before any `--auto-cull`, a `Process wall:` line splitting the whole process into startup, scoring, post-scan and other. These are measurements only; they change nothing a scan scores.

On a CUDA GPU, once a chunk is decoded the same decode worker starts on the first photos of the next chunk while the current chunk's models run, as many as free memory, Windows commit headroom and the memory monitor's growth threshold allow (none for the first chunk, with auto-tuning on after a chunk shorter than the memory-monitor interval, or with `keep_in_ram: "never"`; the RAM cache keeps the models it keeps without the decode-ahead). The chunk boundaries are not affected and the remaining photos are decoded as before; auto-tuning is given the bytes the early decode holds and subtracts them from the readings it judges, so near the growth threshold a growth step can come a chunk later. A photo whose early decode failed (a failed load, an out-of-memory error included) is decoded again once when its chunk starts and is reported only if that fails too; a photo whose early decode raised a timeout error is reported once and not decoded again (a RAW decode the loader abandoned on timeout counts as a timeout). The chunk's EXIF is read when it starts, as without it. `Decode-ahead: X photos in Y chunks (Z re-decoded)` in the summary, printed only when a decode-ahead was submitted, says how many were decoded this way. Their decode wall overlaps the previous chunk's inference, so `Decode wall` is no longer a part of the scan thread's wait (that is `I/O wait`). Results are identical.

## Preview & Export

| Command | Description |
|---------|-------------|
| `python facet.py /path --dry-run` | Score 10 sample photos without saving |
| `python facet.py /path --dry-run --dry-run-count 20` | Score 20 sample photos |
| `python facet.py --export-csv` | Export all scores to a timestamped CSV |
| `python facet.py --export-csv output.csv` | Export to a specific CSV file |
| `python facet.py --export-json` | Export every stored metric to a timestamped JSON |
| `python facet.py --export-json output.json` | Export to a specific JSON file |
| `python facet.py --export-manifest` | Write `facet_manifest.json` for external tools such as the Lightroom Classic plug-in |
| `python facet.py --export-manifest /path` | Limit the manifest to photos under a path |
| `python facet.py --export-manifest --user alice` | Multi-user mode: use Alice's ratings (tags and scores stay global) |
| `python facet.py --import-lightroom FILE` | Import the plug-in's ratings, picks and rejects; Lightroom wins |
| `python facet.py --import-lightroom FILE --user alice` | Multi-user mode: write Alice's ratings; **required** on a multi-user install |
| `python facet.py --import-sidecars` | Import ratings, labels, Keep/Reject, manual GPS and keywords from XMP sidecars |
| `python facet.py --import-sidecars /path` | Import only for photos under a path |
| `python facet.py --import-sidecars /path --dry-run` | Print a JSON plan of changes and conflicts; writes nothing |
| `python facet.py --import-sidecars /path --sidecar-fields keywords,gps` | Import only these groups: `review` (stars, favorite, reject, Keep), `gps`, `keywords` (default: all) |
| `python facet.py --import-sidecars /path --overwrite-sidecar-review` | Apply review fields even over a newer local edit (`newer_local_edit`); preview with `--dry-run` first |
| `python facet.py --import-sidecars --user alice` | Multi-user mode: import ratings and Keep/Reject into Alice's account, for photos she can see |
| `python facet.py --import-sidecars --sidecar-naming full` | Read `<image.ext>.xmp` / `<image.ext>.facet.xmp` (default); the newer file wins, but stars, label and decision come from `<image.ext>.xmp` if that `.facet.xmp` holds no review |
| `python facet.py --import-sidecars --sidecar-naming basename` | Read `<image>.xmp` (extension removed); refuse shared basenames |
| `python facet.py --import-sidecars --sidecar-naming auto` | Accept either naming; skip a photo that has both |
| `python facet.py --import-sidecars --overwrite-manual-gps` | Replace manual GPS already set in Facet with the sidecar's |
| `python facet.py --export-sidecars` | Write or merge `<image>.xmp` sidecars for all photos |
| `python facet.py --export-sidecars /path --reconcile-keywords` | Also remove Facet-owned keywords no longer present (needs ExifTool) |
| `python facet.py --export-sidecars /path` | Export sidecars only for photos under a path |
| `python facet.py --export-sidecars --user alice` | Multi-user mode: export Alice's ratings and Keep/Reject, for photos she can see |
| `python facet.py --export-sidecars --embed-originals` | Also write metadata **into** JPEG/HEIC/TIFF/PNG/DNG originals |
| `python facet.py --export-sidecars --score-to-stars` | Set `xmp:Rating` from the score for photos you have not rated and whose file holds no rating of its own, and for photos whose rating you reset in Facet |

If a selected XMP sidecar disappears or changes while it is being read, the import skips that photo and continues. Re-run the import when the sidecar is stable.

**Dry run.** On `12gb`/`16gb`/`24gb` the aesthetic column shows `n/a`, because TOPIQ runs only in a real scan (commercial mode shows the Q-ReAlign score). The aggregate counts it as a neutral 5.0.

**CSV and JSON.** The `tags` column holds AI tags only; [manual tags](VIEWER.md#manual-tags) are not included. In JSON, each photo's `scores` object holds every stored metric; NULL, non-finite numbers and BLOBs become `null`. The JSON export refuses to write over the database or its `-wal`/`-shm`/`-journal` files.

**Manifest.**

- The optional argument limits *which photos* are exported. The file is always `facet_manifest.json` in the working directory.
- It carries `star_rating`/`is_favorite`/`is_rejected` (global, or the `--user`'s), `is_burst_lead`, AI plus manual tags, and a `pending_corrections` count. A non-zero count prints a warning pointing to `--detect-panoramas`.
- _manifest version 2_ adds `burst_group_id`, `sequence_kind`, `sequence_group_id` and `score_stars` (the score mapped through `xmp_export.score_to_rating`). A plug-in built for it refuses an older manifest: re-export. See [the Facet plug-in](INTEROP.md#the-facet-plug-in-star-ratings-pick-flags-metadata-fields-and-keywords).

**`--import-lightroom`** reads the plug-in's own export, `facet_lightroom_state.json` (`{"format":"facet-lightroom-state","version":1,"photos":[...]}`), not the manifest. A file in the wrong format is refused before any write. Lightroom's value wins for every field the file carries; omitted fields keep Facet's value. It prints `matched=… unmatched=… changed=…`. See [Lightroom → Facet](INTEROP.md#lightroom--facet).

**Two-way metadata sync.** Facet writes ratings, color labels, keywords, captions and named-face regions to a standard `<image>.xmp` sidecar that Lightroom, darktable, digiKam, immich and others read.

- Originals are never modified unless you add `--embed-originals` (JPEG/HEIC/TIFF/PNG/DNG only; RAW is never touched).
- A file that already holds everything the export would write is left as it is, with its file time, and counts as `unchanged`, with [one exception](INTEROP.md#what-travels). This also covers the originals with `--embed-originals`.
- Keywords are the AI tags plus your [manual tags](VIEWER.md#manual-tags). They are only added, unless `--reconcile-keywords` removes ones Facet wrote before; foreign keywords are kept. See [Manual tags and XMP keywords](INTEROP.md#manual-tags-and-xmp-keywords).
- Embedding and keyword merging need **exiftool**. Without it, Facet writes a plain XML sidecar.
- The summary counts written, unchanged, embedded, missing and failed files. Any write error exits 1, including a partially successful export; completed files remain written. Missing originals are skipped and counted, and do not alone make the command fail. An empty selection exits 0.

**Sidecar import.**

- Imported keywords become [manual tags](INTEROP.md#manual-tags-and-xmp-keywords); no `--migrate-tags` is needed.
- A Facet decision (Keep, Reject or undecided) follows the same newest-wins check, also with no standard rating or label beside it.
- With `--user`, keywords and GPS stay global. With `--export-sidecars --user`, keywords, GPS and capture date stay global.
- How a sidecar is weighed against local edits: [Sidecar import preview and review conflicts](INTEROP.md#sidecar-import-preview-and-review-conflicts).

### Immich Sync

Push Facet ratings and favorites to an [Immich](https://immich.app/) server (one-way, Facet → Immich, REST API only). Assets are matched by `originalPath` through the path-prefix mappings in the `immich` config block.

| Command | Description |
|---------|-------------|
| `python facet.py --immich-test` | Check the connection and API key (`immich.url` + `immich.api_key`, sent as `x-api-key`) |
| `python facet.py --immich-sync` | Push star ratings (1–5) and favorites; honors `--dry-run` and `--user` |
| `python facet.py --immich-sync --dry-run` | Report what would change without writing |

Only ratings 1–5 are sent (never 0/−1). An optional top-picks album collects photos above a rating threshold. See [Configuration — Immich Sync](CONFIGURATION.md#immich-sync).

### Immich stack plans

These accept `--config`, `--db` and `--user`; multi-user mode needs an existing owner. Preview never writes. Apply needs the reviewed plan digest.

| CLI | |
|---|---|
| `python facet.py --immich-stacks-plan import --stack-plan-out NEW_JSON` | Preview remote stacks for local import |
| `python facet.py --immich-stacks-plan push --stack-id UUID --stack-plan-out NEW_JSON` | Preview local stacks for remote creation |
| `python facet.py --immich-stacks-apply PLAN_JSON --ack-stack-plan SHA256` | Apply the reviewed plan |

- Repeat `--stack-id UUID` to choose source groups.
- `--stack-plan-out NEW_JSON` writes a new private file (POSIX `0600`) and never overwrites one. On Windows, pick a folder whose ACL restricts access to your account.
- Limits: 1000 groups, 1000 members per group, 20000 members in total, 16 MiB.
- Incomplete mappings and overlaps skip the whole group. Existing groups are never updated.

See [permissions, conflicts and remote race limits](IMMICH.md#manual-stack-import-and-push).

## Recompute Operations

These update metrics or derive new data without re-running the full scoring pipeline. Most reuse stored thumbnails and landmarks and are light on CPU; the AI rows (such as `--generate-captions`) need a GPU.

| Command | Description |
|---------|-------------|
| `python facet.py --recompute-average` | Recompute aggregate scores and categories from stored metrics (no image is re-read) |
| `python facet.py --recompute-category portrait` | Recompute scores for one category only |
| `python facet.py --tag-untagged` | Tag only photos with no tags yet, from stored embeddings. On `12gb`/`16gb`/`24gb` it also sorts the tags a vision model wrote before Facet sorted them; run `--recompute-average` afterwards |
| `python facet.py --recompute-tags` | Re-tag all photos with the configured model |
| `python facet.py --recompute-tags-vlm` | Re-tag all photos with the VLM tagger |
| `python facet.py --detect-moments` | Label new photos with their narrative moment (runs after every scan) |
| `python facet.py --recompute-moments` | Re-label narrative moments for the whole library |
| `python facet.py --discover-moments` | Propose a moment vocabulary from your captions into `scoring_config.discovered.json` |
| `python facet.py --detect-junk` | Flag screenshots, documents, receipts, memes and slides (runs after every scan) |
| `python facet.py --recompute-junk` | Re-evaluate `junk_kind` for the whole library |
| `python facet.py --recompute-saliency [paths]` | `[GPU]` Recompute subject saliency from stored thumbnails; `--force` redoes all. Paths (files or folders) limit the recompute to the photos stored under them |
| `python facet.py --recompute-composition-cpu` | Recompute the composition score, leading lines and power points of every photo from the stored thumbnails, rule-based (CPU, any profile). **Replaces the SAMP-Net composition scores**; `--recompute-composition-gpu` brings them back |
| `python facet.py --recompute-composition-gpu` | `[GPU]` Recompute the composition score and pattern of every photo with SAMP-Net from the stored thumbnails; also runs on the CPU, slower. Leading lines and power points stay as they are |
| `python facet.py --backfill-composition` | Fill missing composition values from the stored thumbnails; a value a scan measured is never replaced. Runs in `--upgrade-db` |
| `python facet.py --recompute-iqa` | `[GPU]` Fill missing TOPIQ IAA, NR-Face and LIQE scores from stored thumbnails. Runs on every profile; on CPU (`legacy`) it is much slower. Streams in batches, so memory stays flat on large libraries; safe to interrupt and re-run. Also fills Q-ReAlign when [`iqa_extended.qrealign` resolves on](CONFIGURATION.md#extended-iqa-tier-optional). |
| `python facet.py --detect-text` | Read in-image text into `ocr_text` so search finds it (opt-in, see note) |
| `python facet.py --recompute-text` | Re-run OCR over the whole library |
| `python facet.py --recompute-colors` | Extract dominant hue and warm/cool temperature into `dominant_hue` / `color_temp` (CPU, fast) |
| `python facet.py --recompute-form` | Recompute symmetry, balance, edge entropy, fractal complexity and color harmony (CPU) |
| `python facet.py --recompute-skin-tone` | Recompute portrait skin-tone naturalness (CPU; advisory critique note only) |
| `python facet.py --recompute-distortions` | Label likely distortions (motion blur, color cast, …) and correlate them with `liqe_score` / `noise_sigma` (advisory) |
| `python facet.py --upgrade-db` | Migrate the schema and run the full backfill chain (see note) |
| `python facet.py --recompute-blinks` | Recompute blink detection from stored landmarks (CPU, fast) |
| `python facet.py --recompute-eyes-expression` | Recompute the photo-level eyes-open score (main faces) and expression score from the stored faces (CPU, fast; writes only the photos that change) |
| `python facet.py --recompute-face-signals` | Backfill per-face eyes-open + smile scores from stored landmarks (CPU, fast) |
| `python facet.py --recompute-burst` | Recompute burst groups (logs `Burst state: N rows changed`) |
| `python facet.py --detect-sequences` | Detect exposure brackets and panoramas (runs after every scan; see note) |
| `python facet.py --detect-panoramas` | Detect panorama sets from stored thumbnails (runs the bracket pass first; CPU) |
| `python facet.py --detect-duplicates` | Detect duplicate photos via pHash (logs `Duplicate state: N rows changed`) |
| `python facet.py --sweep-dedup-thresholds [labels.json]` | Evaluate near-duplicate cosine thresholds (precision/recall with labels) |
| `python facet.py --generate-captions` | `[GPU]` `[12gb/16gb/24gb]` Generate AI captions with the VLM |
| `python facet.py --translate-captions` | Translate English captions to the configured language (CPU, MarianMT) |
| `python facet.py --extract-gps` | Copy EXIF GPS into the database; skips locations set in the viewer |
| `python facet.py --rescan-gps` | Re-extract EXIF GPS for all photos (overwrites); skips locations set in the viewer |
| `python facet.py --recompute-embeddings` | Recompute CLIP/SigLIP embeddings for all photos (needed after a model switch) |
| `python facet.py --score-topiq` | `[GPU]` Re-score `topiq_score` for every photo with a thumbnail (overwrites) |
| `python facet.py --backfill-exif-meta` | Re-read file size, exposure compensation, flash, white balance, metering mode, exposure mode, artist and copyright with exiftool for photos whose file size is still empty, without rescoring. Requires exiftool; resumable (commits every 500 photos); files exiftool cannot read stay empty and are counted (see `python database.py --cleanup-missing-photos`) |
| `python facet.py --backfill-focal-35mm` | Backfill 35mm-equivalent focal length from EXIF where missing |
| `python facet.py --backfill-clipping` | Derive per-channel clipping percentages from stored histograms (resumable) |
| `python facet.py --backfill-raw-companions [PATH]` | Record which JPEG/HEIF photos have a same-stem RAW beside them (the gallery's *Has RAW companion* filter). Lists each folder once and decodes no image. With PATH, only photos at or under that folder (a relative path works). An existing library needs one scan or this command before the filter matches anything |
| `python facet.py --recompute-silhouette` | Re-derive `is_silhouette` with the face-aware rule (see note) |
| `python facet.py --repair-int-columns` | Round fractional values that an external EXIF writer stored in integer columns (such as ISO) |
| `python facet.py --repair-neutral-iqa` | Clear the fake neutral 5.0 IQA scores stored before 1.20 (see note) |
| `python facet.py --compute-recommendations` | Analyze the database and show a scoring summary |
| `python facet.py --compute-recommendations --verbose` | Show detailed statistics |
| `python facet.py --compute-recommendations --apply-recommendations` | Auto-apply scoring fixes; what is information only, such as the category averages, is not applied |
| `python facet.py --compute-recommendations --simulate` | Preview projected changes |

**`--dry-run`** previews scans, `--import-sidecars`, `--detect-moments` / `--recompute-moments`, `--detect-junk` / `--recompute-junk`, `--recompute-silhouette` and `--immich-sync`. Stored-data previews open the existing database read-only and do not migrate its schema or change its journal mode. Other commands that write the database, config, exports or reports refuse `--dry-run` with exit code 2 before dispatch; this includes GPS extraction/rescanning, model recomputation/training, face clustering, recommendations and sidecar exports. Run those commands without `--dry-run` only when you intend to apply them. `--auto-cull` has its own preview-by-default workflow below.

**`--recompute-average`** keeps no snapshot: to roll back, restore a weight snapshot and recompute. After upgrading from 1.20 or earlier, run `--recompute-silhouette` first, then `--recompute-average` twice. The first pass stores new percentiles, so the second still changes some rows.

**Moments.**

- `--detect-moments` encodes each new caption once into `caption_embedding`. The first backfill of an existing library is best done on a GPU; add `--limit N` to try it on a sample.
- Add `--dry-run --verbose` to `--recompute-moments` (or `--detect-junk`) to preview without writing.
- `narrative_moments.vlm_tiebreak` (12gb/16gb/24gb): when `narrative_moments.vlm_tiebreak.enabled` is set, the profile VLM re-classifies low-confidence frames.
- `--discover-moments` clusters stored caption embeddings and names each cluster. It never rewrites the active config. Run `--detect-moments` first; tune it with `--discover-min-cluster-size N`.
- `--generate-captions` skips unlabelled, `other` and low-confidence photos when `narrative_moments.caption_min_confidence > 0`.

**Junk.** Clean photos are marked `not_junk`, so later runs only check new ones.

**`--detect-text`** is opt-in: it needs `ocr.enabled` in `scoring_config.json` and `pip install easyocr`. See [Configuration — OCR](CONFIGURATION.md#ocr).

**`--detect-sequences`** finds exposure brackets from EXIF, then panoramas from thumbnail geometry, and moves each burst's lead onto its base exposure. It also runs in `--upgrade-db`. The viewer's **Exposure brackets** / **Panoramas** / **HDR panoramas** culling views and the `hide_brackets` / `hide_panoramas` toggles do nothing until it has run. Each run relabels the whole library, so re-running it (or `--detect-panoramas`) picks a new representative frame after you cull the old one.

**`--upgrade-db`** migrates the schema and runs: extract-gps, recompute-iqa, saliency, backfill-composition, face-signals, blinks, eyes-expression, burst, detect-sequences, average, detect-duplicates. It keeps the eyes-open score a face already has: for photos an older version scanned without MediaPipe, run `--recompute-face-signals --force` first; it recalculates every face and also replaces MediaPipe scores. It is safe to re-run, never replaces a composition value a scan measured, and skips heavy steps like captioning. It also turns back HEIF thumbnails left sideways by pillow-heif 1.6, with their faces, and sets their composition scores again with simple rules (`--recompute-composition-gpu` brings SAMP-Net's back); original files are never written. HEIF files it cannot read are retried on the next run.

**`--recompute-composition-cpu`** replaces SAMP-Net's scores by simple rules that follow people's ratings less well. On a library scored with SAMP-Net, use `--recompute-composition-gpu`. It and `--backfill-composition` save every 500 photos: a save in the viewer no longer waits for the whole run, and an interrupted run keeps what it saved. To finish, run the same command again; `--backfill-composition` does only the photos that are left, `--recompute-composition-cpu` starts over.

**`--recompute-silhouette`** reads only the database, commits per batch and honours `--dry-run`.

- The report groups photos by how their face boxes match the thumbnail: `exact`, `scaled`, `count_mismatch` (matching not validated), `other`.
- A photo with no faces, or whose boxes cannot be placed, is set to 0.
- Photos with a NULL `face_count`, or faces but no thumbnail, are left alone (`skipped_face_count_null` / `skipped_no_thumbnail`).
- Run `--recompute-average` afterwards. See [SCORING.md](SCORING.md).

**`--repair-int-columns`** reads only the database. The gallery shows them correctly without it, but range filters and sorts use the stored value, so a photo shown as ISO 63 can be missed. Values that cannot be integers become NULL.

**`--repair-neutral-iqa`** sets to NULL every value exactly 5.0 in `aesthetic_iaa`, `face_quality_iqa` and `liqe_score`, and prints the count per column.

- It leaves `aesthetic`, `topiq_score`, `aesthetic_v25` and `quality_score` alone.
- A real score of exactly 5.00 is cleared too; `--recompute-iqa` refills it, possibly slightly different.
- Then run `--recompute-iqa` and `--recompute-average`.
- Refused with `--dry-run` (exit code 2). Not part of `--upgrade-db`. Reload open gallery pages to see the new filter ranges.

### Supplementary Quality Models

Three PyIQA models score beyond the main TOPIQ aesthetic. They share VRAM with TOPIQ and run in the default multi-pass scan.

- **TOPIQ IAA** (`--pass quality-iaa`): AVA-trained artistic merit, separate from technical quality. Stored as `aesthetic_iaa`.
- **TOPIQ NR-Face** (`--pass quality-face`): face-region quality. Stored as `face_quality_iqa`.
- **LIQE** (`--pass quality-liqe`): quality score plus a distortion diagnosis (motion blur, overexposure, noise). Stored as `liqe_score`.

When a model cannot score a photo:

- It stores NULL, not a neutral 5.0. A GPU out-of-memory error is first retried at half the batch size, down to one image.
- LIQE skips thumbnails whose short side is under 224 px (after bounding the long edge to 1024 px).
- NR-Face skips photos with `face_count` 0. A photo where it finds no face is remembered in `iqa_declined` until a rescan (`--force`), `--refresh-thumbnails` or `--fix-thumbnail-rotation`. Upgrading pyiqa does not clear it.
- Other failures are not stored; the next `--recompute-iqa` tries again.
- Under `--pass quality`, `quality-iaa`, `quality-face` and `quality-liqe`, a failed photo keeps its stored value.
- A full scan records a photo whose TOPIQ model fails, for `--retry-failed`; `--pass quality` does not.

`--recompute-iqa` fills only NULL columns and never replaces a stored value, including a neutral 5.0 from an earlier version. Clear those with `--repair-neutral-iqa`, then run `--recompute-iqa` and `--recompute-average`, or rescan with `--force`. See [Supplementary IQA Dimensions](SCORING.md#supplementary-iqa-dimensions).

### Benchmarks & supplementary scores

| Command | Description |
|---------|-------------|
| `python scripts/compute_aesthetic_clip.py --db <path>` | Fill `aesthetic_clip` from cached embeddings (no image inference; not in the default `aggregate`). See [SCORING.md](SCORING.md#supplementary-signals-not-in-default-aggregate) |
| `python scripts/benchmark_aesthetic.py --db <path> --ava AVA.txt --photo-dir <dir>` | Compute SRCC + PLCC against AVA ground truth for every score column |

### Subject Saliency

`--pass saliency` and `--recompute-saliency` use BiRefNet-dynamic (`ZhengPeng7/BiRefNet_dynamic`, via `transformers`, ~3 GB VRAM) to find the subject, then derive four metrics:

- **Subject Sharpness**: is the subject in focus (Laplacian variance, subject vs background).
- **Subject Prominence**: subject area / frame area. High for a dominant subject (e.g. macro).
- **Subject Placement**: rule-of-thirds score for the subject centroid.
- **Background Separation**: edge contrast between subject and background (bokeh quality).

Saliency runs on every profile; `legacy` runs it on CPU, slower. `--recompute-saliency` works with the library volume offline and is resumable. Graphics cards (CUDA) and the CPU take one photo at a time: on a 16 GB card, over 96 photos, one at a time took 0.21 s per photo with a 2.32 GiB reserved VRAM peak, and four at a time 0.20 s with 8.06 GiB. Apple computers take at most two; a pair that runs out of memory is redone one photo at a time.

**Without a graphics card**, on an x86-64 Windows or Linux PC with AVX2 and Python 3.11 or newer, the model runs on OpenVINO (`requirements.cpu.txt`, part of every CPU install). The first run converts it once (within about 20 seconds on the PC below; Facet then uses up to 4.7 GiB of memory in total) and keeps the copy (467 MB for each size) in `pretrained_models/openvino`; a new model revision, OpenVINO or PyTorch version converts it again. There a scan reads the photo at 768 pixels instead of 1024, which takes half the time and finds the subject just as well (288 public photos, compared with masks made by people): on a 6-core Ryzen 5 7600X with Windows, 2.1 s per photo instead of 4.3 s (14 photos, with other programs running). `--recompute-saliency` only has the small stored thumbnails, where 768 did a little worse, so it keeps 1024 and converts its own copy. A number in `models.saliency.resolution` applies to both. A second file beside the copy (up to 593 MB) keeps the model prepared for the processor, so a later start loads it in 2.9 s instead of 7.9 s on that PC (at 1024 pixels). The file is checked at every load, made again if it is damaged or the processor changes, and only written when at least 2 GiB are free on the disk. If OpenVINO is missing or reports an error, a warning says why and PyTorch does the work: 3.9 s per photo at 768 pixels on Windows (5 photos), with the same values. Macs always use PyTorch.

- **A failed photo** is logged as an ERROR and nothing is written. A never-scored photo stays NULL and is picked up by the next `--recompute-saliency`; one that already had saliency keeps its values, even under `--recompute-saliency --force`. A full rescan (for example `python facet.py --force`) stores NULL for it.
- **A photo with no subject** stores NULL sharpness, placement and separation, prominence 0.0, and a NULL `subject_bbox` (and NULL `power_point_score` from the composition step). This is final; it is not measured again.
- **Older rows** stored a neutral 5.0 instead. `--recompute-saliency` rewrites them, and `--backfill-composition` clears the power-point one, except in a photo that a `--pass` run has updated since: it keeps it until a full rescan. `--recompute-saliency` also picks up photos scored before `subject_bbox` existed.
- A NULL optional metric is left out of the aggregate and its weight is redistributed over the metrics that are present; only when all of them are missing does the aggregate fall back to a neutral 5.0. See [Scoring System](SCORING.md).

### Tagging Models

The tagging model depends on the VRAM profile:

| Profile | Model | How it works |
|---------|-------|-------------|
| `legacy` | CLIP similarity | Cosine similarity between image and tag-text embeddings. No extra model. |
| `8gb` | CLIP similarity | Same as legacy, on stored CLIP ViT-L-14 embeddings. |
| `12gb` | Qwen3.5-2B | Multimodal model for scene tagging. |
| `16gb` | Qwen3.5-2B | Multimodal model for scene tagging. |
| `24gb` | Qwen3.5-4B | Larger multimodal model. |

All taggers map their output to the configured tag vocabulary. A VLM word outside it becomes a tag only when it is that tag written differently (separators, singular/plural); otherwise it is kept as written, or dropped when it is the prompt heading "weather" or "other". Use `--recompute-tags` to re-tag with the profile's model, or `--recompute-tags-vlm` for the VLM.

**When tags are written.** On CLIP-similarity profiles (`legacy`/`8gb`, and `12gb`/`16gb`/`24gb` when the VLM pass is not scheduled), a multi-pass scan tags during the embeddings pass, so the scan's category and aggregate already use them. On `12gb`, `16gb` and `24gb`, when a vision model writes the tags, SigLIP 2 sorts them by how well they fit the photo and the first two decide the category (see [Scoring](SCORING.md#the-missing-tag-trap)); `--pass tags`, `--recompute-tags` and `--recompute-tags-vlm` sort them too. Any other single `--pass` run (for example `--pass embeddings`) writes no tags. `--pass tags` on a CLIP profile stops and points to `--recompute-tags`. Existing rows keep their category until `--recompute-average`.

### Embedding Models

Two embedding models, selected per VRAM profile via `clip_config`:

| Config | Model | Dimensions | Used By |
|--------|-------|-----------|---------|
| `clip` | SigLIP 2 NaFlex SO400M | 1152 | 12gb, 16gb, 24gb profiles |
| `clip_legacy` | CLIP ViT-L-14 | 768 | legacy, 8gb profiles |

Embeddings power tagging, duplicate detection, similar-photo search and the CLIP+MLP aesthetic (legacy/8gb). Switching models requires re-embedding all photos (`--force`, `--pass embeddings`, or `--recompute-embeddings`).

## Face Recognition

| Command | Description |
|---------|-------------|
| `python facet.py --extract-faces-gpu-incremental` | Extract faces for new photos (GPU, parallel) |
| `python facet.py --extract-faces-gpu-force` | Re-extract every photo's faces; each photo's faces are replaced only once its new detection succeeded (GPU; named persons are kept; permissive extractor in commercial mode) |
| `python facet.py --cluster-faces-incremental` | HDBSCAN clustering, keeps the existing persons (CPU) |
| `python facet.py --cluster-faces-incremental-named` | Clustering, keeps only named persons and those with a manually added face (CPU) |
| `python facet.py --cluster-faces-force` | Full re-clustering, deletes every person except those with a manually added face (CPU) |
| `python facet.py --suggest-person-merges` | Suggest possible person merges |
| `python facet.py --suggest-person-merges --merge-threshold 0.7` | Use a stricter threshold |
| `python facet.py --refill-face-thumbnails-incremental` | Generate missing face thumbnails (CPU, parallel) |
| `python facet.py --refill-face-thumbnails-force` | Regenerate ALL face thumbnails (CPU, parallel); a face whose photo cannot be read keeps its current one |

## Thumbnail Management

| Command | Description |
|---------|-------------|
| `python facet.py --fix-thumbnail-rotation` | Rotate stored thumbnails to match EXIF orientation |
| `python facet.py --refresh-thumbnails` | Rebuild RAW thumbnails from the camera-embedded preview |
| `python facet.py --refresh-thumbnails --refresh-thumbnails-workers 16` | Same, with more parallel reads |

**`--fix-thumbnail-rotation`** is for photos processed before EXIF orientation was handled. It reads only the EXIF header and the stored thumbnail.

**`--refresh-thumbnails`** re-renders every RAW photo's stored thumbnail through the display profile (camera preview first, demosaic as fallback; see [CONFIGURATION.md](CONFIGURATION.md#raw-decode)). Use it on a library scanned before that profile existed: older thumbnails flatten the exposure differences between bracketed frames. It loads no model and changes no score.

- **Speed** depends on disk or network throughput, not CPU. `--refresh-thumbnails-workers` (default 8) sets how many files are read at once: raise it on a fast network mount, lower it on a slow local disk. Very high values cost memory.
- **Resumable.** Stop it with Ctrl-C and the next run continues where it left off. A completed run starts over next time.
- **Black renders** (for example from a truncated RAW) are discarded: the photo keeps its old thumbnail, is logged by name and is retried next run.
- **Bracketed frames** are rendered without the camera preview or exposure gain, so each tile shows what the sensor recorded (see [CONFIGURATION.md](CONFIGURATION.md#bracketed-frames-render-uncorrected)). Run it after `--detect-sequences`.

### What updates a stored thumbnail

Thumbnails are made at scan time, so a library scanned before the display profile existed keeps the old rendering in the gallery grid. Two things update them:

| Path | Covers | Cost |
|------|--------|------|
| A rescan (`python facet.py <dir>`) | Everything it scans, thumbnail and histogram | Full scoring run |
| `--refresh-thumbnails` | Every RAW row's thumbnail | Storage-bound, hours on a large library |

**Nothing happens on its own.** The detail view always renders fresh, but the gallery grid shows the stored thumbnail. A dismissible banner counts the rows still waiting. Its count can lag up to an hour after a rescan; `--refresh-thumbnails` and `python database.py --refresh-stats` update it.

## Diagnostics

| Command | Description |
|---------|-------------|
| `python facet.py --doctor` | Run diagnostic checks (Python, SQLite, GPU, ONNX Runtime, dependencies, config, database) |
| `python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16` | Simulate GPU hardware for diagnostics |

`--doctor` reports the Python and SQLite versions, PyTorch/CUDA build, GPU and driver, ONNX Runtime build and providers, recommended VRAM profile, optional dependencies, and config/database status. On CUDA it also test-loads ONNX Runtime on the GPU. When PyTorch or ONNX Runtime is the wrong build, it prints the `pip install` command that fixes it (see [ONNX Runtime for face detection](INSTALLATION.md#onnx-runtime-for-face-detection)).

SQLite 3.7.0 to 3.51.2 has a [rare fault](https://www.sqlite.org/wal.html#walresetbug) that can damage a database when two programs write to it at the same moment. It is fixed in 3.51.3, 3.50.7 and 3.44.6. For an older version, `--doctor` prints a hint with the way to a newer one: conda, the Python 3.12 from uv, or the updates of your Linux distribution, which may fix it without changing the number. With Homebrew, run `brew upgrade`. In Docker, SQLite comes with the image.

`--simulate-gpu NAME` and `--simulate-vram GB` require `--doctor`; `--simulate-vram` also requires `--simulate-gpu`.

| Command | Description |
|---------|-------------|
| `python facet.py --check-raw-rendering` | Render 20 sampled RAW photos under the old and current decode settings |
| `python facet.py --check-raw-rendering 50` | Sample 50 photos instead |

Read-only. It prints the mean brightness of each rendering: LibRaw auto-brightness, the fixed-gain demosaic, and the camera preview. Use it to check `raw_decode.bright` on your files before a scan or `--refresh-thumbnails`. The fixed and preview columns keep a bracket's exposure steps; auto-brightness flattens them.

## Model Information

| Command | Description |
|---------|-------------|
| `python facet.py --list-models` | Show available models and VRAM requirements |

## Weight Optimization (Pairwise Comparison)

| Command | Description |
|---------|-------------|
| `python facet.py --comparison-stats` | Show pairwise comparison statistics |
| `python facet.py --optimize-weights` | Optimize weights from your comparisons; applied only if they pass a held-out test (see note) |
| `python facet.py --optimize-weights --optimize-force` | Apply optimized weights even if they fail the test |
| `python facet.py --optimize-weights --optimize-sources vote,culling` | Train only on these comparison sources |
| `python facet.py --optimize-weights --optimize-category portrait` | Train one category and write its v4 `categories[].weights` block |
| `python facet.py --auto-tune-categories` | **Superadmin only** (`--user` in multi-user mode): report per-category label readiness (report only) |
| `python facet.py --sync-label-comparisons` | Rebuild rating-derived pairs (source=rating) from stars, favorites and rejections |
| `python facet.py --train-ranker` | Train the personal ranker and write learned_scores if it beats the aggregate |
| `python facet.py --train-ranker --ranker-category portrait` | Train the ranker on one category |
| `python facet.py --train-ranker --train-ranker-force` | Write learned_scores even if the accuracy gate fails |
| `python facet.py --train-ranker --user alice` | Train on that user's comparisons and write their learned_scores (multi-user mode) |
| `python facet.py --train-keeper` | Train the **keeper-ranking head** from your culling decisions (see note) |
| `python facet.py --train-keeper --train-keeper-force` | Keep the head even if its gate fails (also honors `--ranker-category` and `--user`) |
| `python facet.py --report-unreviewed-bursts` | Count burst groups not yet reviewed (read-only) |
| `python facet.py --eval-iqa-srcc` | Report how well each IQA/aesthetic metric matches your star ratings (SRCC; read-only) |
| `python facet.py --evaluate-models SLOT` | Rank candidate models for a slot by agreement with your picks (read-only; see note) |
| `python facet.py --mine-insights` | Report on labels, metric correlations, categories, percentile drift and comparisons |
| `python facet.py --mine-insights report.json` | Same, and write the full report as JSON |
| `python calibrate.py --db <path> --ava-annotations AVA.txt` | Calibrate category weights against the [AVA dataset](https://github.com/imfing/ava_downloader) (read-only; prints proposals) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --categories landscape,portrait --apply` | Limit to these categories and write the weights to `scoring_config.json` |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --method nelder-mead` | Choose the optimizer (`de` = differential evolution, default; `nelder-mead` = local simplex) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --ava-tags` | Also use AVA tags (`--ava-tags-only` for tags only; `--apply-filters` to tune filter thresholds) |

**`--optimize-weights`** trains on all comparison sources, weighted by reliability. New weights are applied only if they beat the current ones on held-out comparisons (5-fold cross-validation, one-sided McNemar test, p < 0.05, gain of at least 2 percentage points). Applying also re-centres the category's `modifiers.bonus`, so its photos are reordered rather than all shifted. See [SCORING.md](SCORING.md).

**`--train-keeper`** learns from `source='culling'` pairs and is kept only if it beats the auto-cull heuristic on held-out data. It powers auto-cull picks and the "a better shot exists in this group" badge. Until there are enough culling pairs, the heuristic is used. It retrains on the same trigger as `--train-ranker`. Both `--train-ranker` and `--train-keeper` are tested only on photos and bursts left out of the training. They stop with "not enough choices yet" when your choices cover fewer than five separate groups of photos or leave fewer than 30 pairs to test; scores and a head saved earlier are kept. From 150 pairs on, if they cover enough separate photos to test it, each `--train-ranker` run also chooses how closely it follows your choices and how much the look of a photo counts beside its scores.

**`--evaluate-models SLOT`** slots: `aesthetic`, `quality`, `faces-detect`, `faces-recognize`, `faces-centroid`, `blink`, `face-quality`, `end-to-end`, `weights`.

- `--candidates a,b` picks candidates (`stored:<column>` or a registered name).
- `--eval-out PATH` sets the output (default `.facet_cache/eval/<slot>-<timestamp>.json`).
- The face slots compare against the stored InsightFace faces instead of your picks, so they suit default-mode libraries only: `faces-detect` (`yunet`, `yunet@<conf>`, `blazeface` by default; with `--face-labels` also `insightface@640`, `insightface@1024`, `insightface@1280`, `insightface-tiled`, `insightface-tiled-cond`, `yunet-tiled`; `insightface-tiled-cond` tiles only when the full-frame pass finds a face shorter than 80 px, and `insightface-tiled-cond@<px>` also tiles images whose longer side exceeds `<px>`), `faces-recognize` (`sface`, `sface@<threshold>`), `faces-centroid` (tunes SFace `merge_threshold` / auto-merge), `blink` (sweeps the permissive blink threshold).
- `--face-labels PATH` (`faces-detect` only) scores against hand-labelled boxes from `python -m optimization.face_labels import` instead of the stored faces, so it works on any library. The report adds recall per face size (area buckets `<0.1% / 0.1-0.5% / 0.5-1% / 1-5% / >5%`, shorter-side buckets `<20 / 20-40 / >40 px`) with bootstrap CIs, false positives per no-face photo, mean and median seconds per photo (after one untimed warm-up call per candidate; `detector_time_ratio` uses the median), peak VRAM (device-wide) and a downstream cannot-link section. Without `--candidates` it runs the full reference set listed above; `vs_baseline` deltas and the ship-rule checks appear only when `insightface@640` is among the candidates. `--limit` is ignored. Under the default `min_face_size` of 20 the `<20 px` bucket is still reported but its recall is about 0, because every such detection is filtered out; pass a `--config` with `face_detection.min_face_size` set to 0 to measure the unfiltered detector. Read-only; nothing in the database changes. Labelling workflow: [testdb/README.md](../testdb/README.md).
- `weights` re-scores every photo under the baseline (`--config`) and under each candidate, a config override JSON file that must carry the full `categories` list (lists are replaced wholesale, so one category's weights cannot travel alone; only each category's `weights` and `modifiers` may differ): `python facet.py --evaluate-models weights --candidates a.json,b.json`. `--candidates` is required and `--limit` is ignored. Both licence modes are always reported, each with its unavailable metrics (in `commercial`, weight on an unavailable metric is renormalised away). Per category and overall, the report gives agreement with your decisive picks (CI, `n_pairs`, `coverage`; votes from all users are pooled and a vote repeated on the same pair counts each time toward the 30-pair minimum and the bootstrap; a vote across two categories goes to `mixed`), the paired-bootstrap CI of candidate minus baseline agreement, the score-distribution shift over all photos and a report-only `ship_check`. A bucket with fewer than 30 decisive pairs is marked `insufficient_pairs`. When the baseline config is itself commercial, the `default` block is flagged `meaningful: false` and ignored by `ship_check`. Read-only: nothing is applied and no default weight changes.
- `--limit N` caps the photos (default 600) or reference faces (default 1200).

## Configuration

`scoring_config.json` is an **override**: it holds only the settings you changed, on top of `config/scoring_config.default.json`. With no config file, Facet runs on the defaults. See [Configuration](CONFIGURATION.md#defaults-and-your-override).

Which file is read:

1. `--config` always wins.
2. Otherwise `FACET_CONFIG`, if set. It applies to `facet.py`, `database.py`, `tag_existing.py`, `diagnostics.py`, `calibrate.py` and `viewer.py`. `viewer.py` has no `--config`, so this is its only override.
3. Otherwise, for the CLI tools (not `viewer.py`), a `scoring_config.json` in the **working directory**, so a library can carry its own config.
4. Otherwise the file beside the install. If that is absent, the shipped defaults apply.

A path named by `--config` or `FACET_CONFIG` that does not exist is an error, not "use defaults". The viewer logs the missing path and refuses to start in open mode.

Related environment variables:

- `FACET_MODELS_DIR`: where auto-downloaded model weights live. Default `<install>/pretrained_models`; set it when the install folder is read-only.
- `FACET_PLUGINS_DIR`: the folder scanned for plugin modules. Default `<install>/plugins`.
- `FACET_HOME`: the macOS app's launcher puts its data, config, caches and logs in this one folder instead of `~/Library/Application Support/Facet`, `~/Library/Caches/Facet`, `~/Library/Logs/Facet` (for tests and CI).
- `FACET_ACCESS_KEY`: set by the macOS app's launcher. The viewer then refuses every request, except `/mcp`, that carries neither the `facet_access` cookie nor the `X-Facet-Access-Key` header with this key; opening `/api/access?access_key=<key>` once sets the cookie.

> **Warning:** `viewer.py` never reads a `scoring_config.json` from the directory you start it in. If you start it from a library and the install root has no config, it runs on the defaults: an empty `viewer.edition_password` and no viewer password, so anyone can browse.

```bash
# 1. --config wins over everything. A missing file is an error.
python facet.py --config /srv/facet/wedding.json /photos/wedding

# 2. $FACET_CONFIG supplies the default when --config is omitted (Docker sets this).
export FACET_CONFIG=/config/scoring_config.json
python facet.py /photos            # reads /config/scoring_config.json
python facet.py --config other.json /photos   # --config still overrides it

# 3. Neither set: a config in the WORKING DIRECTORY wins for the CLI tools.
cd /photos/client-shoot          # holds its own scoring_config.json
python /opt/facet/facet.py .     # scored by /photos/client-shoot/scoring_config.json

# 4. Neither set and nothing here: falls back to the config beside the install.
cd /tmp
python /opt/facet/facet.py /photos   # reads /opt/facet/scoring_config.json
                                     # absent there = running on the shipped defaults

# 5. viewer.py never takes the working-directory step.
cd /photos/client-shoot          # holds its own scoring_config.json -- irrelevant here
python /opt/facet/viewer.py      # still reads /opt/facet/scoring_config.json (or $FACET_CONFIG)
```

| Command | Description |
|---------|-------------|
| `python facet.py --validate-categories` | Validate category configurations |

## Tagging

| Command | Description |
|---------|-------------|
| `python tag_existing.py` | Tag untagged photos from stored CLIP embeddings |
| `python tag_existing.py --dry-run` | Preview tags without saving |
| `python tag_existing.py --threshold 0.25` | Custom similarity threshold (default: the profile's `tag_threshold_percent`, shipped as 8, i.e. 0.08) |
| `python tag_existing.py --max-tags 3` | Limit tags per photo (default: 5) |
| `python tag_existing.py --force` | Re-tag all photos |
| `python tag_existing.py --db custom.db` | Use a custom database |
| `python tag_existing.py --config my.json` | Use a custom config |

On CUDA, the SigLIP profiles (`12gb`, `16gb`, `24gb`) now encode the tag vocabulary in fp16, which changes the tags of a few photos. Run `python tag_existing.py --force` to re-tag photos tagged earlier. CPU and the `legacy`/`8gb` profiles are unchanged.

The tagging step at the end of a scan is skipped when `tagging.enabled` is `false` or no photo is waiting for tags.

This step, `python facet.py --tag-untagged` and `python tag_existing.py` read stored embeddings and save tags in batches. If interrupted, completed batches stay saved. Run `python facet.py --tag-untagged` to process photos still missing tags. If you were replacing existing tags with `python tag_existing.py --force`, repeat that command to re-tag all photos with embeddings.

## Database Validation

| Command | Description |
|---------|-------------|
| `python validate_db.py` | Validate database consistency (interactive) |
| `python validate_db.py --auto-fix` | Fix all issues automatically |
| `python validate_db.py --report-only` | Report without prompting |
| `python validate_db.py --db custom.db` | Validate a custom database |

Checks: score ranges, face metrics, BLOB corruption, embedding sizes, orphaned faces, rows whose foreign key points at a missing row, statistical outliers. The viewer DB export refuses a database with such rows. This check lists each such row and deletes none; only orphaned faces, which the orphaned-faces check covers too, are removed by `--auto-fix`. Most of those tables hold ratings, comparisons or albums, which a path correction can reconnect and a deletion would lose.

Both interactive repairs and `--auto-fix` take the library lock and check the issues again before writing. Interactive mode waits for your initial confirmation before taking the lock. A busy library exits 75; an unusable lock exits 1. `--report-only` and declining repairs do not need the repair lock. Otherwise `validate_db.py` exits 0 only when nothing actionable was found or every issue was fixed, 3 when issues remain for a human (report only, declined or skipped repairs, unfixable issues), and 2 when an `--auto-fix` repair failed. Exit 1 remains reserved for runtime errors. After a successful repair batch, validation runs again while the library lock is still held. Its fresh findings determine exit 0 or 3, including issues exposed by a repair and findings that another repair cleared.

## Database Maintenance

| Command | Description |
|---------|-------------|
| `python database.py` | Initialize or upgrade the schema and build missing indexes (see note) |
| `python database.py --info` | Show schema information |
| `python database.py --migrate-tags` | One-time setup of the tag lookup table (10-50x faster tag filters) |
| `python database.py --rebuild-fts` | Rebuild the full-text search index from captions and tags |
| `python database.py --populate-vec` | Fill the sqlite-vec vector search table from embeddings |
| `python database.py --refresh-stats` | Refresh the statistics cache |
| `python database.py --compact-config` | Drop every value equal to the shipped default from `scoring_config.json` (takes a `0600` backup first) |
| `python database.py --stats-info` | Show cache status and age |
| `python database.py --vacuum` | Reclaim space, defragment. Needs free space on the database’s drive: about 2.2 times the data’s size |
| `python database.py --analyze` | Update query planner statistics |
| `python database.py --optimize` | Run VACUUM and ANALYZE (same free space as `--vacuum`) |
| `python database.py --backup` | Write a timestamped, WAL-safe snapshot (keeps `--keep N`, default 3) |
| `python database.py --export-viewer-db` | Export a lightweight viewer database (no BLOBs, smaller thumbnails; incremental) |
| `python database.py --export-viewer-db --force-export` | Force a full re-export |
| `python database.py --shrink-face-thumbnails` | Shrink stored face crops that older scans enlarged (`--dry-run` counts them first) |
| `python database.py --cleanup-orphaned-persons` | Remove persons with no faces |
| `python database.py --cleanup-missing-photos` | Mark photos no longer on disk as gone: they leave the gallery and counts, but their rows and decisions stay for My Taste |
| `python database.py --cleanup-missing-photos --purge` | Delete those photos instead, with their tags, faces, decisions and album entries |
| `python database.py --cleanup-missing-photos --dry-run` | List missing files without changing anything |
| `python database.py --cleanup-missing-photos --force` | Proceed even when every photo looks missing (see warning) |
| `python database.py --relink-photos` | Update paths of photos you moved yourself (preview by default). See [Relink moved photos](#relink-moved-photos) |
| `python database.py --migrate-storage-fs` | Move thumbnails and embeddings from the database to the filesystem |
| `python database.py --migrate-storage-db` | Move thumbnails and embeddings from the filesystem back to the database |
| `python database.py --add-user alice --role admin` | Add a user (prompts for password) |
| `python database.py --add-user alice --role user --display-name "Alice"` | Add a user with a display name |
| `python database.py --migrate-user-preferences --user alice` | Copy ratings from photos to user_preferences (exits 1 when the `user_preferences` table is missing) |

Choose one primary `database.py` command per invocation; conflicting commands and orphan modifiers exit 2 before initialization or lock checks. `--dry-run` belongs to `--cleanup-missing-photos` and `--shrink-face-thumbnails`, `--force` and `--purge` to `--cleanup-missing-photos`, `--force-export` to `--export-viewer-db`, `--role` / `--display-name` to `--add-user`, `--user` to `--migrate-user-preferences`, and `--keep` to `--backup`. Spell option names in full. With no primary command, the normal schema initialization still runs.

Backups treat `--db` as a literal filesystem path, including spaces, Unicode and URI-reserved characters such as `#`, `?` and `%` where supported by the OS. The old comparisons-table upgrade is transactional: a failed or interrupted rebuild preserves the original votes. If initialization reports an existing `comparisons_new` recovery table, stop the viewer, take a backup and inspect both comparison tables before recovery; initialization deliberately preserves them instead of deleting potentially recoverable votes.

**`python database.py`** also builds missing gallery indexes (see [VIEWER.md](VIEWER.md#gallery-indexes-and-the-count-cache)). On a large library, run it once before starting the viewer; it can take about a minute. Otherwise the viewer builds them in the background and refuses saves meanwhile.

**`--backup`** publishes a completed snapshot under a unique timestamped name before rotating old snapshots. Runs in the same second keep separate snapshots; a failed copy leaves earlier backups intact. The destination filesystem must support hard links. The new snapshot always counts as one of the retained copies; overlapping writes can temporarily leave extra copies until the next backup. The `-wal` and `-shm` files of a backup that no longer exists are removed. A copy you named yourself is never removed. A backup that was killed leaves a hidden folder `.<database>.backup-<time>.pending-<id>`, which can be as large as the library; the next backup removes it, and never the folder of a backup that still runs on the same system. Do not back up a library from Windows and WSL2, or from two computers, at the same time: one of the two can fail. A folder left by an earlier version of Facet is only named in the output: delete it when no backup is running. Without enough free space the command says how much is needed and how much is free, and copies nothing. After a backup it prints what all backups take together; `--keep N` sets how many are kept.

**`--export-viewer-db`** keeps these edits made in the viewer during incremental sync: ratings, favorites, keep/reject decisions, albums, stacks, manual tags, hand-drawn face and object marks, locations and dates set by hand, and private places. It overwrites these with the scoring database, so change them there: people (names, hidden people, merges, who a detected face is), captions the scoring database has too, categories set by hand, photos kept in Junk Sweep, and which culling groups are reviewed. An incremental export usually forgets the merges refused in the viewer, and it does not copy those refused in the scoring database. Links between a photo and the photos it was made from are only added: one removed in the scoring database stays on the viewer. A photo marked as trashed, moved or gone on either side stays hidden on the viewer. Full exports omit source saved/recent places. See [export completion and retry](DEPLOYMENT.md#export-lightweight-database) for publication, schema upgrades and recovery after an error. An export copies the file state and its timestamp. The source's move destination and operator stay on the source, and incremental exports preserve the viewer's own marks. A source mark follows the scan database: when a scan or relink brings the file back there, the next incremental export clears its mark on the viewer. Marks made on the viewer stay in place.

**`--shrink-face-thumbnails`** converts the face crops already in the database, without the original photos. A crop that was enlarged goes back to its source size, worked out from the stored face box; it is re-encoded at `face_thumbnail_quality`, and so are the person thumbnails. A manual face, or a crop whose shape does not match its box, keeps its pixel size. A crop is never replaced by a larger one, and boxes, landmarks and recognition data are not touched. The crop does not record its padding, so it is taken as 0.3, or `crop_padding` if that is larger: if crops were made with a larger `crop_padding` than the current one (for example 0.5), set it back before running this, or they come out smaller than their source (80% of it for 0.5 against 0.3). `--dry-run` reports how many crops would change and the space saved. Work is committed in batches, so it can be interrupted and run again, and a second run changes nothing. The viewer can stay open. Run `--vacuum` afterwards to return the space to the disk; it needs about 2.2 times the size of the data free on the database's drive. Before the work starts, the log names the newest `--backup` copy beside the database, or says that there is none.

**`--migrate-tags`** is needed once. After that, scans, `--recompute-tags`, `--recompute-tags-vlm` and `tag_existing.py` keep the table current. Until it is populated, tag filters use a slower `LIKE` search.

**`--cleanup-missing-photos`** skips photos already recorded as trashed, moved or gone; a scan or relink that finds the file again clears the mark. With `--purge` it also clears the vector index and resets the auto-retrain comparison counters. Library state such as trained models, Immich sync state and the percentile snapshot is kept.

> **Warning:** without `--force`, `--cleanup-missing-photos` stops when every photo appears missing, which usually means a volume is unmounted. Check the mount before adding `--force`.

**Performance tip:** for large databases (50k+ photos), run `--migrate-tags`, `--rebuild-fts` and `--populate-vec` once, then `--optimize` from time to time.

## Web Viewer

| Command | Description |
|---------|-------------|
| `python viewer.py` | Start server on http://localhost:5000 (API + Angular SPA) |
| `python viewer.py --port 5001` | Bind a different port (or set the `PORT` env var; default 5000) |
| `python viewer.py --host 127.0.0.1` | Bind a specific interface (default `0.0.0.0`) |
| `python viewer.py --workers 4` | Serve from N processes (default 1) |
| `python viewer.py --reload` | For developers: restart the server when a `.py` file changes. It checks every `.py` file in the Facet folder all the time, which can keep a processor core busy. Not with `--workers` |
| `python viewer.py --production` | The same as `python viewer.py`; accepted for existing service files |

## Culling

Headless auto-cull: the terminal version of the viewer's [Auto-cull](VIEWER.md#auto-cull). Rejects are written to the database. Originals are never moved or deleted; `--copy-keepers` copies the survivors to a folder.

| Command | Description |
|---------|-------------|
| `python facet.py --auto-cull [PATH]` | Cull photos already in the database under `PATH` (folder or file; none or `all` = whole library). **Dry run by default** |
| `python facet.py /path --auto-cull` | Scan `/path`, then cull the photos under it |
| `--apply` | Write the cull: rejections, reviewed-group marks and `source='culling'` comparison pairs |
| `--copy-keepers DIR` | Copy every non-rejected photo in scope, with its same-stem RAW / `.xmp` / `.acr` / `.dtdata`, into `DIR` |
| `--cull-strictness N` | Keeper budget 0–100, higher keeps fewer per group (default: `auto_cull.default_strictness`) |
| `--cull-min-keep N` | Minimum photos kept per group (default `1`) |
| `--cull-reconsider-existing` | Reconsider photos with existing ratings, favorites, keep or reject decisions (preserved by default). |
| `--cull-group-by {all,burst,similar,scene}` | Which groups to cull (default `all`) |
| `--cull-min-score X` | Also reject standalone photos with an aggregate score below `X` |
| `--cull-trim-brackets` | Also reject redundant exposure-bracket frames (the viewer's `trim_brackets`) |
| `--user NAME` | Whose ratings and rejections to use; **required** on a multi-user install |

- **Dry run.** Without `--apply` nothing is written and the `--copy-keepers` folder is not created. The summary lists `groups`, `kept`, `rejected_by_groups`, `rejected_by_score`, `spanning_skipped` and, with `--copy-keepers`, `keepers`, `copied`, `already_present`, `skipped`, `errors` (`would_reject_*` / `would_copy` in a dry run). `--dry-run` itself is refused. If a trained keeper model needs its weights corrected, loading it may still rewrite `scoring_config.json`.
- **Scan-then-cull** always scans for real; the cull runs only if the scan completed. It cannot be combined with `--auto-cull PATH`, `--resume`, `--retry-failed` or `--watch`.
- **Rules.** Same as the [viewer's Auto-cull](VIEWER.md#auto-cull): each group keeps its best photo plus all within the strictness margin, at least `--cull-min-keep`. Brackets, panoramas and HDR panoramas are kept whole. `--apply` marks kept photos **Kept** and records comparison pairs as `POST /api/culling/auto` does; no Highlights album is filled.
- **Config.** The [`auto_cull`](CONFIGURATION.md#auto-cull), `burst_scoring` and `similarity_groups` settings come from the **server** config (`FACET_CONFIG` or the default path), not `--config`. If the two disagree on multi-user mode, it exits 1.
- **Scope** matches local real paths, so rows stored before a `path_mapping` was set cannot be scoped by folder: use `all` or re-scan. A burst, bracket or panorama partly outside the scope is skipped whole (`spanning_skipped`). Similar and scene groups are computed inside the scope.
- **`--cull-min-score`** (CLI only) never rejects bracket or panorama frames, unscored photos, favourites, rated or **Keep** photos, or photos an earlier cull already judged, so a second run rejects nothing new. It always spares burst members. It spares similar-group members when the grouping found them (it reads the newest `similarity_groups.max_photos` photos in scope, default `10000`, and splits a group over `similarity_groups.max_group_size`, default `50`, into pieces at a stricter threshold, each culled as its own group, so a long scene no longer escapes the cull). It spares scene-group members only under `--cull-group-by scene`.
- **Copy.** Rejected photos and their companions are never copied. Same-named files from different folders get a `_1` suffix; a re-run skips a photo when it and all its companions are already there unchanged (`already_present`); if one of them has changed, all of them are copied again under a new number. `DIR` must not be, contain or sit inside the scope, the library or any folder Facet has scanned (exit 1, checked in a dry run too). Files must be inside the scan-directory allow-list (`users.*.directories` / `viewer.scan_directories`); if every photo is skipped because of it, the command exits 3.
- **Users.** On a multi-user install `--user` is required (exit 1 without it, or for an unknown user). On a single-user install `--user` is ignored with a warning, and the command sees every photo even when a viewer password is set. `--apply` takes the library lock; a dry run does not.
- **Usage errors (exit 2).** `--apply`, `--copy-keepers` or any `--cull-*` without `--auto-cull`; `--dry-run`, `--resume`, `--retry-failed` or `--watch` with `--auto-cull`; `--auto-cull PATH` with positional folders; strictness outside 0–100; `--cull-min-keep` below 1. `--apply` must be typed in full (it no longer abbreviates `--apply-recommendations`).
- **Exit codes.** `0` success (including a dry run or zero groups); `1` precondition, config or database failure; `2` usage error; `75` the library lock is held by another job; `3` the cull worked but the copy had errors or copied nothing (a dry run where every keeper would be skipped also exits `3`).
- **Retraining** does not run inside the CLI. The comparison counter persists, and the retrain runs on the next viewer action or `--train-*` command. The first run may create `.facet_secret`.

## Common Workflows

### Initial Setup
```bash
python facet.py /path/to/photos     # Score all photos (auto multi-pass)
python facet.py --cluster-faces-incremental # Cluster faces
python database.py --migrate-tags    # Enable fast tag queries
python viewer.py                    # View results
```

### After Config Changes
```bash
python facet.py --recompute-average                # Update all scores with new weights
python facet.py --recompute-category portrait      # Update only one category (faster)
```

### Face Recognition Setup
```bash
python facet.py /path               # Extract faces during scan
python facet.py --cluster-faces-incremental     # Group into persons
python facet.py --suggest-person-merges         # Find duplicates
# Use /persons in viewer to merge/rename
```

### Cull a Shoot from the Terminal
```bash
python facet.py --auto-cull /photos/wedding                     # Preview the plan, nothing written
python facet.py --auto-cull /photos/wedding --apply \
    --copy-keepers ~/wedding-keepers                             # Reject, then copy the survivors
python facet.py /photos/new-shoot --auto-cull --apply --cull-min-score 5   # Scan, then cull
```

### Multi-User Setup
```bash
# Add users (prompts for password)
python database.py --add-user alice --role superadmin --display-name "Alice"
python database.py --add-user bob --role user --display-name "Bob"
# Edit scoring_config.json to set directories and shared_directories
# Migrate existing ratings to a user
python database.py --migrate-user-preferences --user alice
```

### Switch Tagging Model
```bash
# Edit scoring_config.json: "tagging": {"model": "clip"}
python facet.py --recompute-tags     # Re-tag with new model
```

### Switch VRAM Profile
```bash
# Edit scoring_config.json: "vram_profile": "auto"
# Or use specific: "vram_profile": "8gb"
python facet.py --compute-recommendations  # Check distributions
python facet.py --recompute-average        # Apply new weights
```

## Relink moved photos

After moving files yourself, `python database.py --relink-photos` previews the old → new path mappings and keeps each photo's database data. Preview is the default.

- **Apply** needs the saved plan ID and `--acknowledge-unverified-identity`, because Facet cannot prove the new file is the original. Stop viewers and scanners and review the plan first.
- **Refused:** paths outside your configured roots or user visibility, copies, ambiguous names, stale plans and path mappings.
- **Companions** must be listed explicitly; kinds include `sidecar_facet` for `photo.ext.facet.xmp`. Manual rectangles need editor review. Immich state is unchanged.
- **Plans** are saved privately (0600 on POSIX).
- **Mounts:** a readable folder does not prove a volume is mounted, so `source_mount_status` stays `not_verified`. Confirm the original was moved, not offline.
- **Exit codes:** 75 means another job holds the library lock; 1 means the lock is unusable. Preview takes no lock.

See [Relink a missing photo](RELINK.md) for the full contract and examples.
