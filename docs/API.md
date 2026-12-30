# API Reference

The viewer's HTTP API, grouped by area. For using the gallery, see [Viewer](VIEWER.md).

Interactive documentation (Swagger UI, `/api/docs`) and the OpenAPI schema (`/api/openapi.json`) are served only when the viewer starts with `FACET_ENABLE_API_DOCS=1` (also `true`, `yes`, `on`); otherwise both answer 404, so a reachable server does not hand out its route inventory.

Developers: `cd client && npm run gen:api` regenerates the client types in `client/src/app/core/api/schema.d.ts` from that schema; CI fails if the committed file is stale.

`[Edition]` (or "edition-gated") marks an endpoint that needs an unlocked edition session.

**Contents:** [Conventions](#conventions) · [Gallery](#gallery) · [Authentication](#authentication) · [Thumbnails and Images](#thumbnails-and-images) · [Filter Options](#filter-options) · [Batch Operations](#batch-operations) · [Persons](#persons) · [Albums](#albums) · [Memories, Timeline, Map & Captions](#memories-timeline-map--captions) · [Capsules](#capsules) · [Statistics](#statistics) · [Comparison Mode](#comparison-mode) · [Burst Culling](#burst-culling) · [Scan](#scan) · [Face Management](#face-management) · [Photo Actions](#photo-actions) · [Config Management](#config-management) · [Merge Suggestions](#merge-suggestions) · [Folders](#folders) · [Download](#download) · [Editor Export](#editor-export) · [Plugins](#plugins) · [Immich](#immich) · [Health](#health) · [Internationalization](#internationalization) · [Filter Options (additional)](#filter-options-additional)

## Conventions

- **`hide_*` toggles** (`hide_blinks`, `hide_bursts`, `hide_duplicates`, `hide_brackets`, `hide_panoramas`): an omitted toggle falls back to `viewer.defaults`, not "off". Send `hide_bursts=0` etc. explicitly to count everything.
- **Batch target contract** (used by `batch_favorite` and the endpoints that reference it): the body holds exactly one of `{photo_paths}` (max 1000) or `{filters}` (same query params as `GET /api/photos`, as strings, no cap). Optional `exclude` (max 1000) only narrows the target. Neither or both: `422`. A `filters` set naming an album: `404` if the album does not exist, `403` if it belongs to another user on an access-controlled install. Response `{success, count}`, `count` = rows actually written.
- **Date parameters** `date_from` / `date_to` accept an ISO date (`2026-06-01`), an ISO datetime or the EXIF form; an unparseable value is `400`.
- **Whole numbers** (IDs, pages, filters) beyond the signed 64-bit range answer `422`.

## Gallery

| Endpoint | Description |
|----------|-------------|
| `GET /api/photos` | Paginated photo list with filters. Params: `semantic_q`, `semantic_threshold` (0 to 1), `sort=relevance` combine a [semantic query](VIEWER.md#semantic-search) with other filters; `blinks_only` / `duplicates_only` (`1`/`true`) keep only blink-flagged photos or duplicate-group members (leads included) and ignore `hide_*`; `file_state` (`gone` \| `all`) shows photos whose file Facet trashed or moved or that were marked missing (default: only photos on disk; `gone` ignores `hide_*`, `all` ignores `hide_rejected`); `album_tags` (comma list) keeps photos that carry every listed [album tag](VIEWER.md#album-tags); a tag that is not marked as one, and any share link, matches nothing; `collapse_stacks` controls representative paging; `stack_id` opens permitted members without content/hide filters. `/api/photos/count`, `/api/photos/paths` and `/api/photos/review_progress` take the same `file_state`. Response: `total` = display items, `photo_total` = matching originals; each photo carries `file_state` (`trashed` \| `moved` \| `missing`, `null` while its file is on disk, absent on a database that predates `photo_file_state`), and its typed tags in two lists: `album_tags` has the ones marked as album tags and `manual_tags` has the others, so the full list is both together. Errors: `400` if `sort=relevance` without `semantic_q`; `503` when the model is busy or fails to load. |
| `GET /api/photos/count` | `{ total }`: photos matching the current gallery filters |
| `GET /api/photos/review_progress` | `{ total, undecided, kept, rejected }` for the whole scope behind the current filters, beyond the loaded page. Takes gallery params but ignores `review_status`, `hide_rejected`, `show_rejected`; `scope_review_status` keeps a smart album's own decision criterion. Errors with `semantic_q`: `400` when semantic search is disabled, `503` when the model is busy or fails |
| `GET /api/photos/paths` | `{ total, paths }`: every matching path, unordered, for actions that need filenames (download, copy). Limits: max 10000; above it, `412` naming the count and cap (never truncated). Select-all and filter-scoped actions use `GET /api/photos/count` and are not bound by this cap |
| `POST /api/photos/by_paths` | Named photos in the requested order, through gallery visibility and `filters` (gallery keys; paging/sort keys dropped). Viewer default type and hide toggles are not applied. Body `{paths (1–500), filters}`; response `{photos, total, missing}` (`missing`: up to 200 unknown, invisible or filtered-out paths). Errors: `422` on unknown filter keys |
| `GET /api/photo` | Single photo details. `date_taken` is the effective capture time (hand-corrected when `date_manually_set` is 1); `date_taken_camera` is the camera's own time (equal to `date_taken` when not corrected, null when a correction predates the record and no rescan has filled it), `time_correction` the correction, corrected minus camera, as text (`+3m`, `-9h41m`, `+1d2h`) and `time_correction_seconds` the same as an integer (both null when not corrected or the camera time is unknown). A photo with `date_manually_set` 0 whose `date_taken` is an earlier correction, read back from its file after **Write metadata to file**, also gives the recorded camera time and the correction (null when no camera time was recorded). All are local walltimes, zone unknown. Every route returning photo rows carries them too (gallery, `by_paths`, albums, search, timeline, memories, capsules, similar photos with `full=1`); a share request, this route with a share `token` included, never receives them or `date_manually_set`. |
| `PUT /api/photo/manual_tags` | Add a [manual tag](VIEWER.md#manual-tags) to one photo (edition-gated). Body `{path, tag}`. A tag equal to an AI tag: `200` with `skipped_existing: true`. `album_tag` says whether the tag is an [album tag](VIEWER.md#album-tags). Errors: `404` unknown/invisible path; `422` invalid tag or photo already at 50 tags |
| `DELETE /api/photo/manual_tags` | Remove a manual tag from one photo (edition-gated). Body `{path, tag}` |
| `GET /api/album_tags` | The [album tags](VIEWER.md#album-tags) with the number of photos you can see that carry each. On a single-user install editors also get marked tags no photo carries (count 0) |
| `GET /api/album_tags/facets` | Album tags of one gallery view with counts. Takes the parameters of `GET /api/photos`, `semantic_q` included, and counts photos as `/api/photos/count` does; `album_tags` is ignored |
| `PUT /api/album_tags` | Mark a tag as an album tag, for the whole library (edition-gated). Body `{tag}`. `changed` is `false` when it already was. `409` when the name is also an AI tag |
| `DELETE /api/album_tags` | Make an album tag a normal manual tag again (edition-gated). Body `{tag}`. The photos keep the tag |
| `GET /api/photo/objects?path=` | Objects marked on one photo: `{objects: [{id, label, box}]}`, `box` = `[x1, y1, x2, y2]` normalised to the upright frame. Empty for a photo the caller cannot see |
| `POST /api/photo/objects` | Mark an object (edition-gated). Body `{path, label, box}`; the label is normalised like a manual tag; at most 50 per photo (409) |
| `DELETE /api/photo/objects/{id}` | Remove a marked object (edition-gated) |
| `GET /api/photo/annotations?path=&source=` | [Plugin annotations](../plugins/examples/README.md#photo-annotations) of one photo: `{annotations: [{source, payload}]}`, one entry per plugin (only `source`'s when given), `payload` the stored v1 object (`image`, `groups`, `metrics`, `score`, `items`). Rows that cannot be read as v1 (another `version`, unreadable JSON) are left out. Empty for a photo the caller cannot see |
| `DELETE /api/photo/annotations?path=&source=` | Remove one plugin's annotations from a photo (edition-gated); `{success, removed}`. `404` for an unknown or invisible photo |
| `PUT /api/photo/annotations` | Store or replace one plugin's annotations for a photo (edition-gated). Body `{path, source, payload}`: `source` is the plugin id (1-64 characters: lowercase letters, digits, `.`, `_`, `-`), `payload` the v1 object, at most 512 KB as compact JSON. `{success}`; `422` for a payload or source that fails validation, `404` for an unknown or invisible photo. An in-process plugin can call `db.annotations.upsert_annotation` instead |
| `GET /api/photo/set?path=` | The bracket/panorama/hdr_panorama/burst/duplicate set a photo belongs to (sequence over burst, burst over duplicate). Keyed on `path`, not a group id (ids are renumbered every run). Each member carries `is_blink`, so a client can say why a gallery view under `hide_blinks` lists fewer frames than `count`, and `ai_edit_of` (the original's path) when it is an AI edit |
| `GET /api/sets?kind=&path_prefix=&cursor=&limit=` | The detected brackets, panoramas and HDR panoramas, `limit` (1 to 200, default 50) rows a page: `{sets: [{kind, lead_path, frame_count, photos_made}], total, next_cursor}`. `photos_made` are the photos in the library made from most of its frames (see `POST /api/photo/made_from`). `kind` is `bracket`, `panorama` or `hdr_panorama`. `path_prefix` keeps the sets with a frame in that folder, always whole. `next_cursor` is `null` on the last page. When photos are added or removed while you read the pages, a set can come twice or be missed: start again if `total` changes. A set of which one frame is left on disk is not listed |
| `GET /api/sets/frames?path=&offset=&limit=` | The frames of the set that holds a photo, in capture order: `{kind, total, frames: [{path, date_taken, ev_offset, f_stop, shutter_speed, iso}]}`, at most 200 per call. Start again if `total` changes between two calls. `kind` is `null` for a photo in no set, `total` is 1 when one frame of the set is left, `404` for an unknown or invisible one |
| `POST /api/photo/ai_edits/import` | `[Edition]` Bring an AI edit of a library photo into the library. Body `{original_path, tool, model?, note?}` plus exactly one of `image_data` (the image, base64) or `source_file` (a file inside `ai_edits.drop_dir`, judged by its resolved path, refused when it is a symlink out of the folder, has more than one hard link, or lies in a scanned folder); `tool` must be a key of `ai_edits.tool_suffixes`. The server never deletes or changes the file it reads. It decodes the bytes, checks them with Pillow (the extension follows the format, RAW refused, 50 MB at most) and writes its own copy beside the original as `{stem}_{suffix}_{revision}{ext}` (revisions are shared by all tools; a deleted edit's number can come back, and the new edit gets a fresh `preview_revision` so a cached thumbnail of the old one is not shown): a private temp file published with a hard link, so a taken name moves to the next revision and an existing file is never overwritten. Then it records the link in `photo_ai_edits` (the file is removed again if that fails; once the edit is scanned, its caption becomes the original's caption followed by `AI: <note>`) and scans the one file when the caller may start a scan. Returns `{edit_path, revision, scan: {started, detail, busy}}`; `busy` is true when another job was running, so a scan can start later. `422` for an unknown tool, a missing/unreadable/RAW image, bad base64, both or neither image fields, or a `source_file` outside the drop folder; `413` over the size limit (refused while the body streams in); `412` when the original's folder cannot be read on this server; `409` when `viewer.path_mapping` maps the original (the import runs only where the library was scanned, as relink does); `404` for an unknown original |
| `GET /api/photo/ai_edits?path=` | `{edit_of, edits}`: the original the photo was made from (when it is an AI edit) and its own scanned, visible edits, by revision. `GET /api/photo` and the gallery rows carry `ai_edit_of` (the original's path) on an edit |
| `POST /api/photo/made_from` | `[Edition]` Link a photo to the photos it was made from, such as a merged panorama to its frames. Body `{sources, name, remove?}`: `sources` are 1 to 500 library paths, `name` is the file name of the new photo in the folder of the first source. No image is sent, and no file is written, moved or deleted. Links add up over several calls with the same first source, and the same call again changes nothing. When the library does not hold the photo yet, it scans that one file if the caller may start a scan. `remove: true` takes the named links away and scans nothing. Returns `{path, in_library, scan: {started, detail, busy}}`. `422` when `name` has a folder in it, is not a photo file or is one of the sources; `409` when the photo is an AI edit, a frame of another set, or one of the sources was made from it; `404` when a source is unknown or not yours to change |
| `GET /api/photo/made_from?path=` | `{made_from, used_in}`, each a list of `{path, preview_revision}` in capture order: the photos this one was made from, and the photos made from it. Only photos on disk and visible to the caller |
| `GET /api/photo/albums?path=` | The albums that contain one photo, as `[{id, name, is_smart}]` (manual and smart), limited to albums the caller may open (on a multi-user or password-protected install, only the caller's own). `401` without a login, `404` for a share token or a photo the caller cannot see, `503` if the database cannot be read |
| `GET /api/photo/histogram?path=&bins=` | Draw-ready luminance + R/G/B bins from the full-resolution image at scan time; `bins` ∈ 32/64/128/256, default 64. All channels share one global max. `r`/`g`/`b` are `null` for rows stored before the per-channel format; `404` when the row has no histogram |
| `GET /api/type_counts?hide_blinks=&hide_bursts=&hide_duplicates=&hide_brackets=&hide_panoramas=&path_prefix=` | Photo counts per type for the sidebar chips (`hide_*` fallback applies). `path_prefix` counts one folder and its subfolders |
| `GET /api/similar_photos/{path}` | Similar photos (modes: `visual`, `color`, `person`). Errors: `422` for `limit` outside 1–500, negative `offset`, or `min_similarity` outside 0–1 |
| `GET /api/search?q=&limit=&threshold=&scope=&path_prefix=` | Semantic text-to-image search; `scope=text` = OCR/caption text only. `path_prefix` searches one folder and its subfolders. Omitted `threshold` uses the active encoder's `models.*.search_threshold_percent` (`/api/config`'s `search_threshold_default`); an explicit value, including `0.0`, overrides it. Only used when an embedding search runs (`scope != 'text'`) |
| `GET /api/critique?path=&mode=&lang=` | AI critique (rule-based, or with `mode=vlm` plus the cached VLM critique). Read-only: never generates, translates or writes; `vlm_available` says whether `POST /api/critique/vlm` can produce one for this caller |
| `POST /api/critique/vlm` | Generate and store the VLM critique (edition mode). Body: `path`, `lang`, `refresh` (regenerate a cached one). Concurrent requests for one photo share a single generation |
| `GET /api/ranker/status` | Personal-ranker status for the "My Taste" sort (learned coverage %, held-out accuracy) |
| `GET /api/config` | Viewer configuration |

## Authentication

| Endpoint | Description |
|----------|-------------|
| `POST /api/auth/login` | Authenticate and receive token. `503` when the server's configuration cannot be read |
| `POST /api/auth/edition/login` | Unlock edition mode. `503` when the server's configuration cannot be read (not reported as a wrong password) |
| `POST /api/auth/edition/logout` | Lock edition mode (drop privileges, stay authenticated). `400` in multi-user mode, where edition applies only to single-user auth |
| `POST /api/auth/cookie` | Re-establish the image cookie from the caller's Bearer token. `204`; `401` without a valid Bearer; human sessions only |
| `GET /api/auth/status` | Check authentication status |

## Thumbnails and Images

| Endpoint | Description |
|----------|-------------|
| `GET /thumbnail` | Photo thumbnail. A `size` above 640 renders from the original at up to 1920 px (never upscaled). Falls back to the stored thumbnail when the original is unavailable, the render does not start within 5 s, or the decode is all black. Sent `Cache-Control: private, no-cache, must-revalidate` with `Vary: Authorization, Cookie` and an ETag (revalidated, `304`) |
| `GET /face_thumbnail/{id}` | Face crop thumbnail. Same private, revalidated cache contract as `/thumbnail` |
| `GET /person_thumbnail/{id}` | Person representative thumbnail. Same private, revalidated cache contract as `/thumbnail` |
| `GET /image` | Full-resolution image. Native JPEG, PNG, GIF, WebP, BMP and AVIF are sent as original bytes. A RAW is sent as the camera's stored JPEG, unchanged and with its metadata, when that JPEG passes [`preview_min_sensor_ratio`](CONFIGURATION.md#raw-decode) and a browser shows it like the converted picture; any other RAW is converted to JPEG. `variant=raw` shows the RAW beside a photo of another format the same way, or answers 404 when there is none this account may see. JPEG XL is sent as `.jxl` only if the Accept header lists `image/jxl`, else as JPEG. Same private, revalidated cache contract as `/thumbnail`; a JPEG XL source also varies on `Accept` |

## Filter Options

| Endpoint | Description |
|----------|-------------|
| `GET /api/filter_options/cameras` | Camera models with counts. Optional `path_prefix` counts one folder and its subfolders |
| `GET /api/filter_options/lenses` | Lens models with counts. Optional `path_prefix` counts one folder and its subfolders |
| `GET /api/filter_options/tags` | Tags with counts. Manual tags marked as album tags are left out; an AI tag of the same name stays. Optional `path_prefix` counts one folder and its subfolders |
| `GET /api/filter_options/persons` | Persons with counts. With the optional `path_prefix` the number is the count in that folder and its subfolders; `min_photos_for_person` still applies to the library count, and a person forced with `ids` can show 0 |
| `GET /api/filter_options/patterns` | Composition patterns. Optional `path_prefix` counts one folder and its subfolders |
| `GET /api/filter_options/categories` | Categories with counts |
| `GET /api/filter_options/apertures` | Distinct f-stop values with counts |
| `GET /api/filter_options/focal_lengths` | Distinct focal lengths with counts |
| `GET /api/filter_options/colors` | Color temperature and hue-bucket facets with counts. Optional `path_prefix` counts one folder and its subfolders |
| `GET /api/filter_options/metric_ranges` | Observed min/max and histogram per numeric metric (for slider bounds) |

`cameras`, `lenses`, `tags`, `persons`, `patterns`, `categories` and `narrative_moments` accept an optional `query` (up to 100 characters): a literal, case-insensitive substring that narrows the list in SQL before the dropdown limit, so a filtered read always runs live instead of coming from the stats cache. `/persons` also takes `ids`, a comma list of at most 200 positive person IDs that are always included; anything else in `ids` answers 422.

## Batch Operations

All endpoints here use the [batch target contract](#conventions).

`batch_favorite`, `batch_reject`, `batch_review` and `batch_rating` also return `undo_entry_id`, the [Organization history](VIEWER.md#organization-history) entry the write recorded. `POST /api/organization_history/{entry_id}/revert` undoes the whole batch. The field is absent when nothing changed, when the change was split into several entries, or when it included a grouped photo.

| Endpoint | Description |
|----------|-------------|
| `POST /api/photos/batch_favorite` | Mark photos as favorite (clears rejected). Body `{photo_paths}` or `{filters}`, optional `exclude`; response `{success, count}` |
| `POST /api/photos/batch_reject` | Mark photos as rejected (clears favorite and rating) |
| `POST /api/photos/batch_review` | Set a review decision: `decision: kept \| undecided \| rejected`. Kept clears rejection (keeps stars/favorites); rejected clears Keep, stars and favorites; undecided clears both. The gallery filters on `review_status=undecided\|kept\|rejected`; omit it for the normal library |
| `POST /api/photos/batch_rating` | Set star rating; required `rating` (0–5) |
| `POST /api/photos/batch_manual_tags` | Edit [manual tags](VIEWER.md#manual-tags) (edition-gated): `add`/`delete` requires one `tag`; `replace` requires a non-empty `tags` list of at most 50; `clear` accepts neither. The whole request validates before writing and commits atomically over its authorized captured scope. Replace retains provenance of unchanged manual tags; AI tags are untouched. On `add`, at-cap photos or an existing AI/manual tag are skipped. `count` is changed tag rows, not photos. No Organization history entry is created. |
| `POST /api/photos/capture_date/preview` | `[Edition]` Preview a capture-date shift or exact date; writes nothing. Body: `photo_paths` or `filters`, optional `exclude`, and exactly one of `offset_seconds` (nonzero integer within ±31622400; photos without a parseable date are skipped) or `set_date` (`YYYY:MM:DD HH:MM:SS` or `YYYY-MM-DD[T or space]HH:MM:SS`, set only on target photos without a parseable date; every dated photo is skipped). Neither, both or an unparseable `set_date` is `422`. Returns `{changed, skipped, samples, preview_token}` (`samples`: first 20 old/new dates; `old_date` is null for an undated photo; `camera_date` is the photo's camera time, kept beside the correction, `time_correction` / `time_correction_seconds` the resulting correction as text such as `+3m` and in seconds, null when the camera time is not known, and `already_corrected` true when the photo already carries a correction, which a shift adds to, also one that came back from its file). `already_corrected` at the top level counts those photos among the changed ones; it is 0 for a `set_date`, which only fills undated photos. Limits: more than 1000 photos is `422` |
| `POST /api/photos/capture_date/apply` | `[Edition]` Apply the shift or date. Same body as `preview` plus its `preview_token`, which is bound to the mode and value; same response. Marks dates as manually set and records an [Organization history](VIEWER.md#organization-history) entry. Before a photo's first correction its camera time is copied to `photo_camera_dates`; a later correction never overwrites it. A correction that is replaced, reset or undone is listed in `photo_date_corrections`. `409` if the photos changed since the preview, or the token came from another mode or value |

## Persons

| Endpoint | Description |
|----------|-------------|
| `GET /api/persons` | List all persons. Search also matches ASCII decimal IDs; non-ASCII digits such as `١` or `１２` match names literally. `named_only=true` leaves out unnamed persons (the persons page does this while Needs naming is shown); `hidden_only=true` lists only the ignored (hidden) ones, except under `sort=assignment`, where it is ignored: hidden persons are never assignment candidates. `offset` (≥ 0) starts the page at that row instead of at `page`, for a list patched in place that asks for the row after its last one. `person_id=N` lists that person alone, with the same rules for hidden persons, and adds `faces_digest`, which changes whenever a face joins or leaves them |
| `POST /api/persons` | Create a person, optionally attaching faces (edition-gated). Body `{name, face_ids, only_unassigned?}`; with `only_unassigned: true` a face that already belongs to a person answers `409` and nothing is created. Response `{id, name, face_count, same_name_persons}`, the last one listing the other persons of that name |
| `GET /api/persons/needs_naming?min_faces=N` | Unnamed (no or blank name), non-hidden persons with `face_count >= N`, from clustering or a split (default `viewer.persons.needs_naming_min_faces`), largest first and unpaginated |
| `POST /api/persons/{id}/rename` | Rename a person (edition-gated). Body `{name}`; an empty name clears it. Response `{success, name, face_count, same_name_persons}`, where `face_count` is the renamed person's own stored count (the same measure as each namesake's, so the largest merge target is picked like with like) and `same_name_persons` lists `{id, name, face_count}` for the other visible, non-hidden persons with the same name ignoring case and surrounding spaces, largest first, so the viewer can offer a merge. Nothing is merged |
| `POST /api/persons/{id}/assign_faces` | Bulk-attach faces; emptied old persons are auto-deleted (edition-gated). Body `{face_ids, tolerant?, only_unassigned?}`. `tolerant: true` assigns what it can and reports `missing`, `already`, `skipped_model`, `skipped_hidden`, `skipped_assigned`, `assigned_count`. `only_unassigned: true` skips faces owned by another person and requires `tolerant: true` (else `422`) |
| `POST /api/persons/{id}/split` | Split some faces into a new person (edition-gated). Body `{face_ids, name}` |
| `POST /api/persons/{id}/hide` | Hide a person from the list, filters and merge suggestions |
| `POST /api/persons/{id}/unhide` | Unhide a hidden person |
| `POST /api/persons/merge` | Merge two persons. Body `{source_id, target_id, expected_source?, expected_target?}`. With an expected person (`{name, is_hidden, faces_digest}`, as `GET /api/persons?person_id=` returned it) it answers `409` and merges nothing if that person changed since. An unnamed target takes the name of the source. Response `{success, new_count, name, rejected_ids}`, where `name` is the target's name after the merge and `rejected_ids` lists the persons you can see whose merge with the target was dismissed |
| `POST /api/persons/merge/{source_id}/{target_id}` | Merge source person into target, with the same rule and response |
| `POST /api/persons/merge_batch` | Merge multiple persons at once. An unnamed target takes the name of its source with the most faces. A source listed with several targets goes to the first; its later pairs are left out (`merged_count` tells how many people were merged). A pair naming a person who is gone, or out of your sight, is left out and listed in `skipped`; the other pairs still merge |
| `POST /api/persons/merge_suggestions/reject` | Dismiss a merge suggestion permanently |
| `POST /api/persons/{id}/delete` | Delete a person. Optional body `{expected}`, like `expected_source` of the merge: `409` and nothing deleted if the person changed since |
| `POST /api/persons/delete_batch` | Delete multiple persons at once |

## Albums

| Endpoint | Description |
|----------|-------------|
| `GET /api/albums` | List all albums |
| `POST /api/albums` | Create album. `name` is trimmed and must be 1–200 characters |
| `GET /api/albums/{id}` | Get album details. `include_digest=true` adds `digest`, which changes with the album, its members and its client picks |
| `PUT /api/albums/{id}` | Update album |
| `DELETE /api/albums/{id}` | Delete album. With `expected_digest` (the `digest` above) it answers `409` and deletes nothing if the album changed since |
| `GET /api/albums/{id}/photos` | List photos in album (paginated) |
| `POST /api/albums/{id}/photos` | Add photos to album |
| `DELETE /api/albums/{id}/photos` | Remove photos from a manual album. If the removed photos include its cover, use the first remaining member as the cover, or clear it when the album is empty. No-op on smart albums |
| `PUT /api/albums/{id}/scoring_context` | `[Edition]` Set the album's scoring context and apply it to matching members now, skipping manual overrides (smart albums resolve `smart_filter_json` live). Returns `{updated, conflicts, manual_skipped}` |
| `DELETE /api/albums/{id}/scoring_context` | `[Edition]` Clear the album's scoring context from the members it set. Returns `{ok, cleared}` |
| `GET /api/albums/{id}/suggested_context` | Suggest a scoring context from the album's dominant `narrative_moment` (writes nothing) |
| `POST /api/albums/{id}/share` | Generate share token |
| `DELETE /api/albums/{id}/share` | Revoke share token |
| `GET /api/shared/album/{id}?token=` | View shared album (no auth) |
| `POST /api/shared/album/{id}/session` | Exchange a share token (+ optional PIN) for a client proofing session (rate-limited) |
| `PUT /api/shared/album/{id}/picks` | Client upserts a heart/comment on a photo (proofing session) |
| `GET /api/shared/album/{id}/picks` | Client reads their own picks (proofing session) |
| `GET /api/albums/{id}/picks` | `[Edition]` Owner reads all client picks for the album |

**Shared-album client migration.** Shared photo responses and client picks use opaque
`asset_id` values instead of filesystem `path` values. Fetch the current shared album
and send its `asset_id` in `PUT /api/shared/album/{id}/picks`; do not construct an ID
from a filename or reuse a path-based request. The client picks response also returns
`asset_id`. Owner-only album APIs retain their existing path-based contracts.
Album covers use `cover_asset_id`. Fetch photo metadata at
`GET /api/shared/album/{id}/photo` and image bytes at
`GET /api/shared/album/{id}/media/{thumbnail,image,download}`, passing `token` and
`asset_id` as query parameters.

Proofing sessions issued before this change must be exchanged again through
`POST /api/shared/album/{id}/session`, using the current share token and PIN if required.
Sessions are bound to the share-token generation; rotating or revoking the share
invalidates them. Reload the shared album after rotation to obtain current asset IDs.

## Memories, Timeline, Map & Captions

| Endpoint | Description |
|----------|-------------|
| `GET /api/memories?date=` | Photos taken on this date in previous years |
| `GET /api/memories/check` | Check if memories exist for a date |
| `GET /api/caption?path=&lang=` | Get the stored AI caption (or stored translation). Read-only: never generates, translates or writes; `source: "none"` when nothing is stored |
| `POST /api/caption` | Generate, translate and store the AI caption (edition mode). Body: `path`, `lang`. Concurrent requests for one photo share a single generation |
| `PUT /api/caption` | Update photo caption (edition mode) |
| `GET /api/timeline?cursor=&limit=&direction=&hide_blinks=&hide_bursts=&hide_duplicates=&hide_brackets=&hide_panoramas=&path_prefix=` | Paginated timeline photos (`hide_*` fallback applies). `path_prefix` keeps one folder and its subfolders, here and in the three routes below |
| `GET /api/timeline/dates?year=&month=&hide_blinks=&hide_bursts=&hide_duplicates=&hide_brackets=&hide_panoramas=&path_prefix=` | Available dates for navigation |
| `GET /api/timeline/years?hide_blinks=&hide_bursts=&hide_duplicates=&hide_brackets=&hide_panoramas=&path_prefix=` | Available years with photo counts |
| `GET /api/timeline/months?hide_blinks=&hide_bursts=&hide_duplicates=&hide_brackets=&hide_panoramas=&path_prefix=` | Available months for a year |
| `GET /api/photos/map?bounds=&zoom=&limit=&path_prefix=` | Geotagged photos within bounds. Optional `path_prefix` keeps one folder and its subfolders |
| `GET /api/photos/map/count?path_prefix=` | Count of geotagged photos. Optional `path_prefix` counts one folder and its subfolders |
| `PUT /api/photo/gps` | `[Edition]` Set or clear a photo's GPS. Body `{path, gps_latitude, gps_longitude, saved_place_id?}`; both coordinates null, or finite within latitude ±90 / longitude ±180. Returns the saved coordinates |
| `POST /api/photos/batch_gps` | `[Edition]` Preview, then apply, a location for up to 1000 visible photos; no file writes. Body `{photo_paths}` or `{filters, exclude?}`, paired finite coordinates, optional `saved_place_id`, `only_missing` (default true; false replaces existing locations). Send `preview: true` first, then apply with the returned `preview_token` (detects stale inputs; does not authorize). Returns `changed`, `skipped`, `overwritten` (changed photos that already had a location), `samples` (up to 20 changed photos with the location each one had) and `preview_token`. Errors: `409` stale preview; `412` oversized scope |
| `DELETE /api/photo/gps?path=` | `[Edition]` Drop a hand-set location and re-read the file's GPS (NULL if none). Returns the stored coordinates |
| `GET /api/places/search?q=` | `[Edition]` Bounded Photon place lookup; changes no photos. Errors: `422` invalid query (validation-detail array); `429` with `Retry-After` when throttled; `502` provider failure; `503` lookup disabled |
| `POST /api/geo/resolve_maps_link` | `[Edition]` Body `{url}`: a Google Maps link (short `maps.app.goo.gl` / `goo.gl/maps` links are followed). Returns `{latitude, longitude}`; stores and assigns nothing. Requests only `maps.app.goo.gl`, `goo.gl`, `maps.google.com`, `www.google.com`, `google.com` over HTTPS at public addresses, at most 5 redirects within 5 s, never reads a body. Errors: `422` with `detail` `invalid_link` (including a link carrying control characters), `unsupported_host` (no request made), `no_coordinates`, `unreachable` or `too_many_redirects`; an empty or over-2048-character `url` answers `422` with the validation-detail array |
| `GET /api/places` | `[Edition]` Current editor’s saved places and 20 recent assigned points |
| `POST /api/places` | `[Edition]` Save `{name, latitude, longitude}` as a private named pin. Limits: 100 places; name 1–120 characters |
| `PUT /api/places/{id}` | `[Edition]` Update an owned pin; photos keep their coordinates |
| `DELETE /api/places/{id}` | `[Edition]` Delete an owned pin; photos keep their coordinates |

Timeline routes return 503 when the query fails. Week keys use ISO 8601 week years (`YYYY-Www`), so keys and cursors from the previous week format are not comparable. Date bounds cover complete calendar days at every granularity; with `sort_by=date_taken`, photos within each group follow the requested direction.

## Capsules

| Endpoint | Description |
|----------|-------------|
| `GET /api/capsules` | Paginated capsule list (cached) |
| `GET /api/capsules/{id}/photos` | Photos for a specific capsule |
| `POST /api/capsules/{id}/save-album` | Save capsule as album (edition mode). Body: `{"name": "…", "description": "…"}`; `name` is required (1–200 characters), `description` defaults to empty |

## Statistics

`overview`, `score_distribution`, `top_cameras`, `categories`, `gear`, `settings`, `timeline` and `correlations` take the optional filters `date_from`, `date_to`, `category` and `path_prefix` (one folder and its subfolders).

| Endpoint | Description |
|----------|-------------|
| `GET /api/stats/overview` | Overall scoring statistics summary |
| `GET /api/stats/score_distribution` | Score distribution histogram data |
| `GET /api/stats/metric_distribution?column=aesthetic&category=portrait` | Authenticated reader’s visible-library histogram for one registered metric; optional category scope, finite values only, current read snapshot, cached for the stats-cache TTL (5 min) per metric, category and visibility scope; returns `{distribution, count}`. `distribution` is `{column, min, max, buckets}` (32 buckets across min–max, or a single bucket when every value is equal) and is `null` with `count: 0` when no photo in scope has a value. `422` for an unknown metric, including `star_rating` (ratings are per account and not a computed metric) |
| `GET /api/stats/top_cameras` | Top cameras by photo count |
| `GET /api/stats/categories` | Category counts and averages |
| `GET /api/stats/gear` | Camera/lens/combo counts |
| `GET /api/stats/settings` | Shooting settings distributions |
| `GET /api/stats/timeline` | Timeline data |
| `GET /api/stats/correlations` | Custom metric correlations |
| `GET /api/stats/categories/breakdown` | Per-category photo counts and score distributions |
| `GET /api/stats/categories/weights` | Category weights and modifiers from config |
| `GET /api/stats/categories/correlations` | Pearson r correlation per dimension per category |
| `GET /api/stats/categories/overlap` | Filter overlap analysis between categories |
| `POST /api/stats/categories/update` | Update category weights/modifiers (edition mode) |
| `POST /api/stats/categories/recompute` | Recompute scores for a category (edition mode) |

## Comparison Mode

| Endpoint | Description |
|----------|-------------|
| `GET /api/comparison/next_pair` | `[Edition]` Get next photo pair for comparison |
| `POST /api/comparison/submit` | Submit comparison result |
| `POST /api/comparison/reset` | Reset comparison data |
| `GET /api/comparison/stats` | `[Edition]` Comparison session statistics |
| `GET /api/comparison/history` | `[Edition]` List past comparisons |
| `POST /api/comparison/edit` | Edit a comparison result |
| `POST /api/comparison/delete` | Delete a comparison |
| `GET /api/comparison/coverage` | `[Edition]` Category coverage of comparisons |
| `GET /api/comparison/confidence` | `[Edition]` Confidence metrics for learned scores |
| `GET /api/comparison/photo_metrics` | Raw metrics for photos |
| `GET /api/comparison/category_weights` | `[Edition]` Category weights/filters |
| `GET /api/comparison/learned_weights` | `[Edition]` Suggested weights from comparisons; `suggest_changes` is true when they pass the held-out test of `--optimize-weights` |
| `POST /api/comparison/preview_score` | Preview with custom weights |
| `POST /api/comparison/suggest_filters` | Analyze filter conflicts |
| `POST /api/comparison/override_category` | `[Edition]` Set a sticky per-photo category override (must be a configured category; survives recompute) |
| `POST /api/comparison/clear_category_override` | `[Edition]` Remove a photo's category override; filters decide again on the next recompute |
| `POST /api/recalculate` | Recalculate scores with current weights |

## Burst Culling

| Endpoint | Description |
|----------|-------------|
| `GET /api/burst-groups` | List burst groups for culling |
| `POST /api/burst-groups/select` | Select keepers from a burst group |
| `GET /api/similar-groups?threshold=&page=&per_page=` | Groups of visually similar photos |
| `POST /api/similar-groups/select` | Select keepers from a similar group |
| `GET /api/culling-groups?group_by=all\|burst\|similar\|lookalike\|scene\|bracket\|panorama\|hdr_panorama&exclude_rejected=true&similarity_threshold=&cursor=&per_page=&date_from=&date_to=` | Groups for culling. `group_by` (default `all` = burst+similar merged): `burst`, `similar`, `lookalike` (two-photo pairs ranked by match strength, adds `lookalike` evidence, ignores `sort`, `seed`, `similarity_threshold` and `exclude_rejected`; rejected photos are never paired), `scene` (chronological; adds `type`/`start`/`end`/`moment`/`moment_confidence`, ignores `sort`), or one sequence kind (`bracket`, `panorama`, `hdr_panorama`, never merged into `all`). A bracket or panorama frame is never in an `all`, `burst`, `similar` or `scene` group. `exclude_rejected` (default `true`) hides `is_rejected=1`; groups left with fewer than 2 photos are dropped. With a trained keeper-ranking head, photos carry `keeper_prob` and groups `keeper_best_path`. A date-only `date_to` covers the whole day. Next page: the same parameters with `cursor` set to the answer's `next_cursor` (`null` on the last page; a cursor of other parameters is a `400`). Confirming groups between two pages does not skip any; when the list had to be computed again (another worker, a scan, always for `scene`, and after any confirm in a library whose RAW and JPEG files are grouped as one photo), a group can have moved before the cursor, so read once more from the start. `total_groups` counts the list the page was read from |
| `POST /api/culling-groups/confirm` | Confirm culling selections. Body `{group_id, type, paths, keep_paths}`; `type` is `burst \| similar \| lookalike \| scene \| bracket \| panorama \| hdr_panorama`. `type:'scene'` records scene-cull comparison rows; sequence kinds record no comparison pairs. For `burst`, only members listed in `paths` are rejected or marked reviewed. For `burst`, `similar`, `lookalike` and `scene`, a bracket or panorama frame named in `paths` is left untouched: neither kept, rejected nor counted |
| `POST /api/culling/auto` | `[Edition]` One-button auto-cull for a scope. Body `{group_by, album_id?, date_from?, date_to?, strictness?, min_keep_per_group, highlights_album, dry_run, profile?, trim_brackets, decision_policy?, cursor?, keep_paths?, remove_paths?, expected_digest?, expected_state_digest?}`. Details below |
| `POST /api/culling/plan` | `[Edition]` The assistant's auto-cull plan as culling groups, for `/culling` plan mode; writes nothing. Body: the `POST /api/culling/auto` plan inputs (`group_by, album_id?, date_from?, date_to?, strictness?, min_keep_per_group, highlights_album, profile?, trim_brackets, decision_policy?, keep_paths?, remove_paths?`) plus optional `expected_digest` (`412` if the plan's digest differs). Returns `{groups, total_groups, plan_digest, truncated, oversize_groups}`; each group adds `plan: {number, keep_paths, group_reason}`, keepers first. `truncated`: list hit the group/photo cap; `oversize_groups`: groups over the confirm route's per-group cap |
| `GET /api/culling/suggest_profile?album_id=&date_from=&date_to=` | Name the `cull_profiles` preset that fits the scope's dominant shoot type, with confidence and evidence counts; cached per scope. `profile` is `null` below the dominance floor or when the preset isn't configured |
| `POST /api/culling-groups/override_sequence` | `[Edition]` Record a sticky correction of what a set of frames is. Body `{paths, kind?}`; `kind` is `panorama \| hdr_panorama \| bracket`, or omitted for "none of these". A `bracket` needs ≥2 frames, all with usable exposure metadata, no two at the same exposure value (else `400`). Stored in `photo_sequence_overrides` (survives the detector rewriting `photos.sequence_*`); applies on the next `POST /api/scan/detect_panoramas` |
| `POST /api/culling-groups/clear_sequence_override` | `[Edition]` Drop a manual sequence correction, handing the frames back to the detector. Body `{paths}` |
| `POST /api/culling-group/faces` | Per-face badges (eyes open/closed, expression, confidence) for a group, in one batch |
| `POST /api/culling-group/subjects` | Subject close-up crops (from the stored BiRefNet subject box) + group-normalized sharpness for a non-face group, in one batch. `has_subject:false` when there is no box or a near-full-frame box |
| `GET /api/photo/key_subject?path=` | What a photo is about: its best-ranked face, else its stored saliency box, as a `normalized_frame_xyxy` box + centre. No model run; `kind:"none"` when neither exists |
| `POST /api/photos/key_subjects` | The same for up to 1000 paths (`key_subjects_by_path`). Every path is present; unknown or invisible ones return `kind:"none"` |
| `POST /api/photos/keeper_hints` | Per-photo "a better shot exists in this group" hints, grouped by `burst_group_id`. Body `{paths}`; returns `{path: {has_better, best_path, keeper_prob}}`, or `{}` when no keeper-ranking head is trained |
| `GET /api/photo/cull_preview?path=&style=` | `[Edition]` Render the original through a configured darktable style (`--style`, bounded to `preview_max_edge`); disk-cached. Errors: `400` unknown style; `503` darktable-cli unavailable; `502` render failure/timeout |
| `GET /api/scenes` | Chronological scenes of burst-lead photos (read-only) |
| `GET /api/filter_options/junk_kinds` | Remaining Junk Sweep candidates per detected kind for the Junk Sweep chips: `{junk_kinds: [[kind, count], …], cached}`, most frequent first. Excludes `not_junk`, photos the reader has rejected and kinds with no remaining candidate; bursts, duplicates and stacks are not collapsed. Counted for the requesting reader on every call, so `cached` is always `false` and a decision shows in the next read |
| `POST /api/photo/clear_junk` | `[Edition]` Keep a junk candidate: sets its `junk_kind` to `not_junk` so it leaves the queue. Body `{photo_path}` |

**`POST /api/culling/auto` details:**

- `group_by`: `all \| burst \| similar \| scene` (sequence kinds are not valid here).
- `profile` names a `cull_profiles` preset that supplies `strictness`/`min_keep_per_group` when omitted.
- `dry_run` (default `true`) returns the per-group keep/reject preview; an apply rejects the rest and records culling pairs.
- `trim_brackets` (default `false`) trims brackets whose base exposure clips neither shadows nor highlights down to that base frame. It is the only auto-cull path that reduces a sequence set.
- Paging: the whole scope is planned on every call and returned in pages of whole groups (`cursor` in, `next_cursor` out, `null` when complete; 200 photos per page, a larger single group gets its own page), with totals and a `plan_digest`.
- `keep_paths` / `remove_paths` (up to 1000 each) override single frames; stale paths return as `ignored_overrides`. Removing a frame the plan keeps in a bracket, panorama or HDR panorama set is `400`; restating a planned removal is a no-op.
- `expected_digest` on an apply: `412` before any write when the plan changed.
- `decision_policy` defaults to `preserve`: existing ratings, favorites, Keep and Reject decisions constrain the plan. Set `replace` to reconsider those decisions explicitly. The CLI uses `preserve` unless `--cull-reconsider-existing` is supplied.
- The preview returns `decision_state_digest` alongside `plan_digest`. Send it as `expected_state_digest` on apply to refuse changed review decisions with `412` before writing, even when the planned keep/reject sets have not changed. Both digests belong to the captured scope and policy; preview again after changing either.
- MCP `auto_cull` exposes the same `decision_policy`. Its confirmation binds both digests and sends both apply guards automatically; a stale preview requires a new confirmation.

## Scan

**Access rule** for `/start`, `/status`, `/stream_token` and `/directories`: `superadmin` role (multi-user), or an edition session on a locked single-user install (`viewer.edition_password` set). An open single-user install (`viewer.edition_password` empty, the shipped default) answers `403` to every caller, even one holding a valid edition-generation JWT.

| Endpoint | Description |
|----------|-------------|
| `POST /api/scan/start` | Start a scoring scan (access rule above) |
| `GET /api/scan/status` | Scan progress; structured `progress`: `{phase, current, total, eta_seconds}`. While a default multi-pass scan scores it also carries `step` (`decode`, `models`, `analyze`, `save`), `detail` (the model an `analyze` step runs) and `fraction` (0–1, moves within a chunk); a single-pass scan sends none of these. The final `done` event carries `saved`, except after a `--pass` run. A scan that fails (exit code `1`) sends no `done` event. One that could save none of its photos (exit code `4`) sends none either, or one without `saved` when it finished an earlier scan's library-wide steps |
| `GET /api/scan/stream?token=<jwt>` | Real-time progress via Server-Sent Events. Get the token from `GET /api/scan/stream_token` and pass it as a query param (`EventSource` can't set headers), with automatic fallback to polling `/status` |
| `GET /api/scan/directories` | List configured scan directories |
| `POST /api/scan/recompute` | `[Edition]` Run a full-library aggregate recompute (`--recompute-average`) as a background job. Takes only `confirm` and optional `category` (runs `--recompute-category`: that category only, burst and sequence detection skipped). Not bound by the access rule above. Errors: `409` naming the holder when a scan or recompute already runs (viewer or terminal, via `facet.LibraryLock`); `400` unknown category |
| `GET /api/scan/recompute_status` | `[Edition]` Recompute progress: `{running, kind, scope, started_at, progress, exit_code}`; `scope` is `all` or `category:<name>`, `started_at` identifies the job. Omits the `output_lines` log that `/status` returns |

## Face Management

| Endpoint | Description |
|----------|-------------|
| `GET /api/person/{id}/faces` | List faces for a person |
| `GET /api/person/{id}/possible_faces` | Faces closest to the person's centroid, best first (same embedding model only). Query: `scope` (`unassigned` (default), `unnamed`, `other_persons`, `all`; `unnamed` adds faces in clusters nobody has named yet to the unassigned ones, and only `unassigned` is answered from an index), `owners` (optional comma list drawn from `ungrouped`, `unnamed_group`, `named`: keep only faces with such an owner, applied before `limit`; any other token is `422`), `min_similarity`, `limit` (≤ 100), `per_owner` (default `false`; when `true`, `limit` applies to each owner class separately, so up to `limit` faces of each of `ungrouped`, `unnamed_group` and `named`, and `faces` is all of them sorted by similarity, descending; `owners` still selects the classes; `counts`, `best_similarity` and `similar_groups` are unchanged), `path_prefix`, `date_from`, `date_to`. Response `{faces, faces_scanned, candidates, counts, best_similarity, similar_groups}`: each face carries `owner` (`ungrouped` in no person, `unnamed_group` in a person with no or a blank name, `named` otherwise); `counts` is `{ungrouped, unnamed_group, named}`, the scanned faces at or above `min_similarity` per owner, whatever `owners` and `limit` say; `best_similarity` is the highest similarity of every scanned face, the ones below the threshold included (`null` when nothing was scanned), so an empty list can say how close the closest face came; `similar_groups` lists up to 10 `{person_id, name, face_count, similarity}`: other visible, non-hidden persons whose centroid, of the same embedding model, is at least `min_similarity` alike, best first (`name` is `null` for an unnamed group; computed from `persons` alone, for every scope). Errors: `404` unknown/invisible person; `412` no usable centroid, or scan over the server's face ceiling (narrow with `scope`, `path_prefix` or dates; `owners` filters the results, not the scan); `422` bad `owners` |
| `POST /api/person/{id}/avatar` | Set person avatar face |
| `POST /api/person/{id}/face_boxes` | The person's face boxes for a batch of photos, so a gallery filtered to one person outlines every tile in one call. Body `{paths}` (1 to 200, else `422`). Response `{boxes: {path: [[x1, y1, x2, y2], ...]}}`, each box normalised to the frame (0..1). Only faces assigned to that person; a path the caller cannot see, an unknown one, and a photo with no trustworthy box are all omitted |
| `GET /api/photo/faces` | List faces detected in a photo, each with `box` normalised to the frame (0..1), or `null` when the stored dimensions cannot be trusted for it |
| `POST /api/face/{id}/assign` | Assign a face to a person |
| `POST /api/face/{id}/unassign` | Detach that one face from its person (edition-gated); other faces of the person in the same photo are kept. The person's face count and picture are repaired, and a person left with no face is deleted, as `unassign_person` does. Response `{success, face_id, person_id}`, `person_id` being the former owner (even when deleted) or `null`. `404` for an unknown or invisible face |
| `POST /api/faces/unassign` | Detach up to 500 faces in one transaction (edition-gated). Body `{face_ids, refuse_last_face?}`; `refuse_last_face: true` keeps a person's last face, so nobody is deleted. Response `{affected, results: [{face_id, outcome, person_id, person_name}], deleted_persons: [{person_id, person_name}]}`, `outcome` being `unassigned`, `already` (it had no person), `last_face` (kept) or `not_found` (unknown or invisible) |
| `POST /api/photo/assign_all_faces` | Assign all faces in a photo to a person |
| `POST /api/face/{id}/ignore` | Ignore one automatic detection, for example an advertisement or a false face (edition-gated). Body `{photo_path}`; the face must belong to that photo. Response `{ignore_id}`, the handle for Undo; the correction is stored apart from the detector's own face rows. Repeating the request for a face already ignored returns the same `ignore_id`. `404` for an unknown or invisible face or photo; `409` when the original image is unavailable or changed since it was shown, the face changed meanwhile, or the photo already has 100 active ignored detections |
| `POST /api/ignored-face/{id}/restore` | Undo an ignore using the `ignore_id` it returned (edition-gated). Body `{photo_path}`. Response `{success: true}`. `404` for an unknown or invisible correction; `409` when the original image is unavailable or changed, or the correction changed meanwhile |
| `POST /api/photo/unassign_person` | Unassign a person from every face in a photo; a person left with no face is deleted |

## Photo Actions

| Endpoint | Description |
|----------|-------------|
| `POST /api/photo/set_rating` | Set star rating for a photo |
| `POST /api/photo/toggle_favorite` | Toggle favorite status |
| `POST /api/photo/toggle_rejected` | Toggle rejected status |
| `DELETE /api/photo/capture_date?path=` | `[Edition]` Drop a corrected capture date and re-read the file's own (or clear it if none). Also records the file's date as the camera time. If the file's date is a correction the photo had (metadata was written to the file), the recorded camera time is restored instead and the record stays, and a later refresh or rescan keeps that time; with no recorded camera time the file's date is used and `date_taken_camera` is null. Returns `{date_taken, date_manually_set, date_taken_camera, time_correction, time_correction_seconds}`. On a photo that was not corrected it re-reads the file date and records no camera time. Errors: `409` unsupported file date other than the one the photo had (manual date kept) or photo changed; `404` file unreadable |
| `GET /api/stacks/by-photo` | Read the owner-private stack for an exact photo path; permitted members only |
| `GET /api/stacks/{stack_id}` | Read an owner-private stack by UUID; partial visibility is read-only |
| `POST /api/stacks/suggestions` | Read-only stack candidates. Body `{filters, include_photos?}` (gallery filters, ignoring stack collapse and burst/duplicate hiding). Returns `{suggestions: [{key, kind, group_id, paths, cover_path, photos}]}`, omitting this account's skipped ones. `include_photos` defaults to `false` (`photos: null`); `true` includes ordered darkroom rows with the caller's marks (see below). Limits: 20 suggestions / 2000 paths / 1000 per group. Errors: `422` invalid/unknown filters; album access and visibility enforced |
| `POST /api/stacks/suggestions/dismissals` | `[Edition]` Skip a suggestion for this account until its membership changes. Body `{kind, paths}` (exact members). Idempotent; `204` |
| `DELETE /api/stacks/suggestions/dismissals/{key}` | `[Edition]` Restore a skipped suggestion (Undo); `204` |
| `POST /api/stacks/regroup/preview` | Read-only preview. Body `{selected_paths, mode?}`: 2–1000 distinct explicit paths; `mode` is `combine` (default, includes source members) or `selected` (moves only selected members). Returns `{selected_paths, mode, paths, cover_path, source_stacks, unstacked_paths, affected_paths, expected_state}`. The SHA-256 `expected_state` binds apply to the reviewed membership snapshot. Missing/invisible inputs or partially visible sources: `409`; invalid input or over 1000 affected photos: `422`. Never writes |
| `POST /api/stacks/regroup/apply` | `[Edition]` Body requires the preview's `selected_paths` and `expected_state`, the same `mode`, and ordered `paths` (2–1000 distinct members drawn from preview `paths`) and member `cover_path`; `mode` defaults to `combine` if omitted. Returns `{stack, undo, affected_paths, changed}`. Rechecks authorization, source membership and revisions transactionally before writes. `409` unavailable/partially visible sources or stale snapshot; `422` invalid input, limits or unrepresentable history; `403` no edition access. Exact unchanged grouping returns `changed: false, undo: null` without a history entry |
| `POST /api/stacks` | `[Edition]` Create from 2–1000 explicit paths and `cover_path`; returns the stack and `undo.entry_id` |
| `PUT /api/stacks/{stack_id}` | `[Edition]` Replace paths/order and optional `cover_path`, with `expected_revision`; 0 or 1 members dissolves the stack |
| `DELETE /api/stacks/{stack_id}` | `[Edition]` Dissolve, with `expected_revision` query; stale or partially visible stacks are refused |
| `GET /api/organization_history` | `[Edition]` The caller's latest 50 [Organization history](VIEWER.md#organization-history) entries, newest first: `{entries: [{id, kind (gps, date, review, stack or logical_review), created_at, part, parts, reverted, superseded, restorable, stays_reviewed, origin (action, undo or redo), photos, unavailable, changes: [{path, before, after, revision}]}]}`. `photos` counts the entry's photos and `unavailable` those of them that were deleted or are not visible to the caller; `changes` lists the others, with `null` for the cover path of a stack whose cover is one of those photos. A photo whose file was moved or trashed counts as available: its row still trains My Taste, so a restore puts its values back too. `max_changes=N` (≥ 1) returns at most N `changes` per entry. `superseded` is true when the entry was already restored, or a later change of the same kind to one of its photos still stands; a later change that was itself undone does not count. `restorable` is false for a superseded entry, for one with no photo left, and for a stack or grouped photo that lost a photo; the viewer disables Restore for it. `stays_reviewed` is true for a confirmed culling group that restoring the entry leaves reviewed: a burst or similar group, or a sweep with one. It does not return to the culling feed; a scene, bracket or panorama does. The comparison pairs of a confirmation stay in every case. A write the history did not record is only found by the restore, which then answers `409`. `origin` tells a change (`action`) from an entry added by an undo or a redo. The contents of `before` and `after` depend on the kind. Logical-review entries project a currently visible member path and omit internal identities and tokens. Never cached |
| `POST /api/organization_history/{entry_id}/revert` | `[Edition]` Restore an entry's recorded values, for the photos still available; returns `{changed, unavailable, stays_reviewed, paths}`: how many photos it restored, how many it left out, whether culling groups stay reviewed, and the photos restored (one visible member for each grouped photo). Errors, with nothing written: `404` unknown entry, or none of its photos left; `409` already reverted, a photo changed since and that change was not undone, a stack or grouped photo lost a photo, or `detail: "too_large"` when the restore would not fit in one entry |
| `POST /api/organization_history/undo` | `[Edition]` Undo the newest change still in place, a redone one included; no body. This is what `Ctrl+Z` calls. Returns the fields of `revert` with `{id, kind, remaining}`: the entry restored, and how many photos of the same action further calls still reach. Each call adds an entry, so parts that leave the latest 50 before their turn are not counted. A change that cannot be restored is never skipped for an older one; only an entry with no photo left is. Errors, with nothing written: `404` nothing to undo; `409` as for `revert`; `412` with `detail: "too_old"` when that change is older than 12 hours by the server's clock or was recorded by an older version of Facet (`revert` still takes it) |
| `POST /api/organization_history/redo` | `[Edition]` Redo the newest undo; same response and errors. `404` also when something was changed since the undo |

With `include_photos: true`, each suggestion's `photos` follows its `paths` order, without re-sorting by `burst_score`. Each row declares exactly these 16 fields: `path`, `filename`, `aggregate`, `aesthetic`, `tech_sharpness`, `is_blink`, `is_burst_lead`, `date_taken`, `burst_score`, `eyes_open_score`, `expression_score`, `is_rejected`, `is_kept`, `is_favorite`, `star_rating`, `preview_revision`. Rows use current caller visibility and per-user marks; no shared private-row cache is used. `group_id` identifies the existing detector group; `key` identifies the membership-specific suggestion/dismissal. This read API remains available without edition access; the full-page stack-review UI requires edition access.

Regrouping bounds both the result and the complete affected preview to 1000 photos, including members left in source stacks. A result may exclude previewed members and reorder the remaining ones. Contributing source stacks retain a remainder of two or more photos; a single remainder becomes unstacked. Wholly excluded source stacks keep their membership and revisions. Undo restores the complete recorded change while current revisions still match. These operations change manual organization only, never originals, metadata, ratings, Keep/Reject decisions or culling comparisons.

## Config Management

| Endpoint | Description |
|----------|-------------|
| `POST /api/config/update_weights` | Update scoring weights (used by **Apply** in the Weight Suggestions tab; does not re-centre the category bonus) |
| `GET /api/config/weight_snapshots` | `[Edition]` List saved weight snapshots |
| `POST /api/config/save_snapshot` | Save current weights as snapshot |
| `POST /api/config/restore_weights` | Restore weights from snapshot (and the category bonus, if recorded) |
| `GET /api/config/category_priorities` | `[Edition]` List categories in current priority (evaluation) order |
| `POST /api/config/category_priorities` | `[Edition]` Reorder category evaluation priority (permutes existing priority values, no renumbering) |
| `GET /api/config/scoring_contexts` | List scoring contexts, each with its resolved category order |
| `PUT /api/config/scoring_contexts/{name}` | `[Edition]` Rewrite one context's `promote`/`excluded` delta. Body `{promote, excluded}`. Rejects an unknown context, unknown categories, `default` in either list, and duplicates in `promote` (400); a name in both lists is accepted and `excluded` wins |

## Merge Suggestions

| Endpoint | Description |
|----------|-------------|
| `GET /api/merge_suggestions` | Up to 200 visible, undismissed pairs by descending face similarity; `truncated` is true when more pairs matched |

## Folders

| Endpoint | Description |
|----------|-------------|
| `GET /api/folders?hide_blinks=&hide_bursts=&hide_duplicates=&hide_brackets=&hide_panoramas=` | Photo folder structure (`hide_*` fallback applies) |

## Download

| Endpoint | Description |
|----------|-------------|
| `GET /api/download/options` | Download types available for a photo (`path`, optional `is_shared`), including companion RAW and configured darktable profiles |
| `GET /api/download` | Download a photo (`path`, `type=original\|darktable\|raw`, optional `profile`). RAW and darktable requests return the original when no RAW companion exists; inaccessible companions return 404. |
| `GET /api/photo/social_crop` | `[Edition]` Full-resolution JPEG cropped to a social aspect preset (`path`, `preset`) |
| `GET /api/photo/social_crop/preview` | `[Edition]` Only the normalized crop rectangle and framing source for a preset (`path`, `preset`); no original decode |

**Download types:**

- `original`: the file as-is (JPG/HEIF), or RAW converted to JPEG with the viewer's rendering. A bracketed frame downloads with no camera preview and no exposure gain; see [CONFIGURATION.md](CONFIGURATION.md#bracketed-frames-render-uncorrected).
- `darktable`: the companion RAW converted with a named darktable profile (requires `profile`). Falls back to `original` without a companion RAW.
- `raw`: the companion RAW as-is (not available in shared albums).

**Social crop.** Needs `viewer.features.show_social_export` (default `true`) and an unlocked edition. Presets come from `social_export.presets` (square 1:1, portrait 4:5, story 9:16 by default). The crop is the largest rectangle of the target aspect that fits the image, centred on the subject. The `preview` endpoint's framing source is `saliency` (stored BiRefNet box, `photos.subject_bbox`, from the saliency pass or `--recompute-saliency`), `faces` (union of face boxes) or `center`. EXIF orientation is applied before cropping.

## Editor Export

| Endpoint | Description |
|----------|-------------|
| `POST /api/photo/export_xmp` | `[Edition]` Write one XMP sidecar |
| `POST /api/export/sidecars` | `[Edition]` Write sidecars for explicit paths or a filter set. Body `{paths?, filters?, exclude?, overwrite}`; one photo's failure does not stop the others (details in the server log). Limits/errors: see [path-or-filter target](#path-or-filter-target) |
| `POST /api/export/sidecar_jobs` | `[Edition]` Start a bounded background sidecar export (paths or filters, exclude, overwrite); returns a private progress receipt (`202`). Errors: `503 library_busy` with `Retry-After: 5` when the library lock is held; `503` without retry hint when lock or receipt storage is unusable (check logs and library cache permissions); `409` when retrying a still-running export |
| `GET /api/export/sidecar_jobs` | `[Edition]` Up to 20 recent receipts of the caller. One that another program holds open is left out |
| `GET /api/export/sidecar_jobs/{id}` | `[Edition]` One caller-owned progress receipt. `503 library_busy` with `Retry-After` while another program holds it open |
| `POST /api/export/sidecar_jobs/{id}/cancel` | `[Edition]` Request stop between files; completed writes remain |
| `POST /api/export/sidecar_jobs/{id}/retry` | `[Edition]` New job for failed/skipped/unfinished files with current metadata and visibility (`202`) |
| `POST /api/photo/embed_metadata` | `[Edition]` Embed metadata into the original (JPEG/HEIC/TIFF/PNG/DNG; RAW never modified) and write the sidecar. `embedded` is the original's path if it was written, and `null` if not: its format cannot be embedded, ExifTool is missing, or it holds everything already. `unchanged` is `true` when neither the original nor the sidecar needed a write |
| `POST /api/lightroom/manifest` | `[Edition]` Build the `facet_manifest.json` that `--export-manifest` writes, scoped by `{paths?, filters?, exclude?}`; returned as an attachment with the caller's own ratings. Expands to full burst/sequence sets, then applies `exclude` (excluded frames are not re-added). Multi-user: photos outside the caller's visible directories are dropped. Limits: 10000 before expansion, 50000 after (`POST /api/lightroom/import`'s cap); `412` naming count and cap |
| `POST /api/lightroom/import` | `[Edition]` Import the plug-in's Lightroom state (raw JSON body, no multipart) via `processing.lightroom_sync.import_lightroom_state`; Lightroom wins for `rating`/`pick`. Multi-user: records outside the caller's visible directories count as `unmatched`. Response `{matched, unmatched, changed}`. Limits/errors: `413` above 20 MB or 50000 photos (photo count checked after `json.loads`; chunked bodies without `Content-Length` refused once past 20 MB); `400` before any write if the body is not `{"format":"facet-lightroom-state","version":1,...}` |
| `POST /api/albums/{id}/export` | `[Edition]` Album export as sidecars, copy, or symlink |
| `POST /api/cull/apply` | `[Edition]` Copy keeps or move/trash rejects to a folder (see [Cull to folder](VIEWER.md#cull-to-folder)). Body `{paths?, filters?, exclude?, action, target_dir?, include_companions, include_sequence_siblings, dry_run, preview_digest?}`. Details below |
| `POST /api/photos/refresh` | `[Edition]` Refresh metadata and preview. Body `{paths: string[]}` (1–100); returns `{refreshed: string[], failed: [{path, reason}]}`, `reason` ∈ `unavailable`, `changed`, `busy`, `failed`. Errors: `404` (nothing refreshed) a path is unknown or not writable for you; `422` count outside 1–100 or invalid path; `503` another library job runs or storage is unavailable |
| `POST /api/photos/mark_missing` | `[Edition]` Mark photos whose file is already gone from disk, so the gallery and culling stop showing them. Rows and decisions stay. Body `{paths}` (1–10000). Only a visible path with no recorded state, whose file is missing while the scan directory it lives under exists and is not empty (or, with no scan directory configured, its own folder), is marked. Response `{marked, already_marked, unconfirmed}`. Errors: `412` when the database predates `photo_file_state` (run `python database.py`). |
| `POST /api/photo/delete` | `[Edition]` Send photos to the OS trash (recoverable; see [Delete](VIEWER.md#delete)). Body `{paths, include_companions, include_sequence_siblings, remove_missing, dry_run}`. Details below |

### Path-or-filter target

Shared by `POST /api/export/sidecars`, `POST /api/lightroom/manifest` and `POST /api/cull/apply`:

- Exactly one of `paths` (max 10000) or a gallery `filters` set. Both: `422`; neither: `400`.
- `exclude` (optional, max 1000) only narrows the target.
- `filters` resolves like `GET /api/photos` (viewer defaults plus `type` preset expansion).
- A `filters` set naming an album: `404` if it does not exist, `403` if it is another user's on an access-controlled install.
- A `filters` set matching more than 10000 photos: `412` naming the count and the cap, never truncated (also on a dry run).

**`POST /api/cull/apply` details:**

- With a `filters` body, `filters.hide_brackets` / `filters.hide_panoramas` decide the scope, not `viewer.defaults`.
- `action`: `copy_keeps \| trash_rejects \| move_rejects`.
- `include_companions` (default `false`): add each file's same-stem companion RAW and its sidecar files (`.xmp`, `.acr`, `.dtdata`). Before preview or apply, all companion bundles must be accessible to the account and have a checked, unambiguous inventory; hidden indexed aliases return `403`, and linked/unavailable/ambiguous inventories return `409`, before any file or catalog changes.
- `include_sequence_siblings` (default `false`): add every other frame sharing a matched photo's `(sequence_kind, sequence_group_id)` **whose own reject state matches the action**. Excluded paths are never re-added as siblings.
- `dry_run` (default `true`) returns `preview_digest`, a 64-character digest of the resolved files and settings. Send it with Apply: `409` before any write if the preview changed.
- A dry run also returns `items`, one per photo, newest `date_taken` first and undated photos last: `{path, files, size_bytes, date_taken, aggregate, category}`, where `files` lists the photo's own file first, then its companions.
- Move and trash keep each photo's row and record it in `photo_file_state` (`moved` with its destination, or `trashed`), which takes it out of the default gallery and culling. A rescan that finds the file again, or a relink, clears it.
- When a photo cannot be copied, moved or trashed, its sidecars stay with it and are counted neither as done nor as errors.
- Response adds `matched` and `sequence_siblings` (count, reported even when the flag is off) to `skipped` / `excluded_by_state` / `not_visible`.

**`POST /api/photo/delete` details:**

- Needs `viewer.cull.allow_trash` (same flag as `/api/cull/apply`): `403` when off; `400` when `send2trash` is not installed.
- `paths` only (max 10000); no `filters`/`exclude`, so select-all-in-view cannot use it. Default scope is the named file only.
- `include_companions` (default `false`): add the same-stem RAW and the sidecar files (`.xmp`, `.acr`, `.dtdata`); a companion with its own `photos` row is removed once it trashes. Before preview or apply, all companion bundles must be accessible to the account and have a checked, unambiguous inventory; hidden indexed aliases return `403`, and linked/unavailable/ambiguous inventories return `409`, before any file or catalog changes.
- `include_sequence_siblings` (default `false`): widen to every frame sharing `(sequence_kind, sequence_group_id)`, as on `/api/cull/apply`.
- A bracket's base exposure (`sequence_ev_offset = 0`) is refused (`refused_bracket_lead`) unless `include_sequence_siblings` deletes the whole bracket. A panorama lead deleted alone hands the lead to a surviving sibling. A burst left without a lead gets one again: the best remaining frame by the burst pass's rule (`pick_lead`), so the burst stays visible under Hide bursts.
- A trashed file's row is deleted at once (no `--cleanup-missing-photos` needed).
- `skipped` (file already missing) keeps its row (`--cleanup-missing-photos` marks such photos gone library-wide, `--purge` removes them); with `remove_missing` (default `false`) the row is removed and listed in `removed_missing`, not `deleted`. Paths refused by the scan-directory allowlist, or in a missing or empty folder, stay in `skipped`.
- `errors` (trash failed) keep their row.
- When a photo cannot be trashed, its sidecars stay with it and are counted neither as done nor as errors.
- `dry_run` defaults to `true`. Per-path response: `{dry_run, would_trash, deleted, not_found, not_visible, refused_bracket_lead, sequence_siblings, skipped, removed_missing, trashed, errors}`.

## Plugins

| Endpoint | Description |
|----------|-------------|
| `GET /api/plugins` | `[Edition]` List configured plugins |
| `POST /api/plugins/test-webhook` | `[Edition]` Test a webhook plugin |

## Immich

| Endpoint | Description |
|----------|-------------|
| `POST /api/immich/webhook` | Receive an Immich workflow webhook and mirror the rating at once; unscored assets wait for the next `--immich-sync`. Never triggers a scan. Static-token auth (`immich.webhook.token_env`; unset: `404`). See [docs/IMMICH.md](IMMICH.md) |
| `GET /api/immich/diagnostics` | Administrator-only status; `check_connection=true` tests connectivity with read-only remote requests |

## Health

| Endpoint | Description |
|----------|-------------|
| `GET /health` | Server health check |
| `GET /ready` | Server readiness check. The vector check reports `unpopulated` for an empty library, `not_indexed` when photos exist without vector index entries, and `unavailable` for extension or query failures. The latter two are listed as degraded. |
| `GET /metrics` | Prometheus-format metrics: photo counts, embedding coverage, DB size, process memory |

## Internationalization

| Endpoint | Description |
|----------|-------------|
| `GET /api/i18n/languages` | List available languages |
| `GET /api/i18n/{lang}` | Get translations for a language |

## Filter Options (additional)

| Endpoint | Description |
|----------|-------------|
| `GET /api/filter_options/location_name?lat=&lng=` | Reverse geocode coordinates to place name |
