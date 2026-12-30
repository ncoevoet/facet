# Web Viewer

> 🌐 **English** · [Français](fr/VIEWER.md) · [Deutsch](de/VIEWER.md) · [Italiano](it/VIEWER.md) · [Español](es/VIEWER.md) · [Português](pt/VIEWER.md) · [简体中文](zh/VIEWER.md)

The viewer is a FastAPI + Angular web app for browsing, filtering, culling and managing your photos.

On desktop (1024 px and wider), enabled destinations appear directly in the top bar as space allows. **More** appears only when destinations do not fit and contains the overflow. Resizing, translated labels and account controls are included in the fit calculation. Contextual page actions appear in a row below the destinations. The gallery owns its collection header, which shows the source, query, count, sort and removable active-filter chips. On narrower screens, the menu button opens the same available destinations. On phones the header always shows it, and the title names the current page.

The sticky collection header keeps search, selection and sorting available while scrolling. From 1024 px wide the active criteria row stays with it; on narrower screens that row scrolls away with the photos. **Filters** opens Find, Source, Quality, Technical and Subject; its numeric badge counts active filters and its background shows whether the drawer is open. **Review** opens decision, visibility, rating and favorite controls. **Display** opens layout, thumbnail size, photo-information behavior and slideshow. Each setting has one entry point. On narrow collections, sorting moves into Display. Help opens in anchored popovers without shifting the gallery.

**Header controls.** Search contains only the text query. Photo type is in **Filters**. **Review** contains Suggested stacks and Keep top %; **Display** contains Expand/Collapse stacks. In selection mode, the Select button shows the selected count and a close icon. Narrow phones use two compact rows to keep the collection name and control labels readable.

**Reset display.** Open Display and choose Reset display to restore the configured layout, thumbnail size and inspection mode, and the side and width of both side panels. The query, sort, album, selection and loaded page stay as they are.

**Collection criteria.** Metadata and visual-search criteria now stay below the collection query when the filter panel closes. Each chip has a named Remove action; clearing a range removes both bounds together. Visual search states how similarity candidates combine with metadata filters and the chosen sort. Favorites retains the other criteria. Decision filters leave visual search; Undecided uses capture-date order, oldest first, as explained before choosing. Visibility rules disclose the effective hiding/grouping settings, including best-of-burst and bracket/panorama representatives; rules suppressed by an Only filter are not shown as active. Fixed photo lists explain that you must return to the usual view before changing criteria.

Escape returns from a gallery-opened photo using history, preserving the collection context. A directly opened photo returns to the saved gallery query instead of leaving the app. An open dialog or editor handles Escape first.

## Contents

- [Starting the Viewer](#starting-the-viewer) · [Authentication](#authentication) · [Filtering Options](#filtering-options) · [Sorting](#sorting) · [Review decisions](#review-decisions) · [Gallery Features](#gallery-features)
- [Panoramas and exposure brackets](#panoramas-and-exposure-brackets)
- [Person Management](#person-management) · [Photo annotations](#photo-annotations) · [Scan Trigger](#scan-trigger) · [Semantic Search](#semantic-search) · [Albums](#albums)
- [AI Critique](#ai-critique) · [AI Captioning](#ai-captioning-gpu-12gb16gb24gb-edition) · [Memories ("On This Day")](#memories-on-this-day) · [Timeline View](#timeline-view) · [Map View](#map-view) · [Capsules](#capsules)
- [Folders View](#folders-view) · [GPS Filter Dialog](#gps-filter-dialog) · [Merge Suggestions](#merge-suggestions) · [Editor Export](#editor-export) · [Download](#download) · [Culling](#culling) · [Junk Sweep](#junk-sweep) · [Pairwise Comparison Mode](#pairwise-comparison-mode)
- [EXIF Statistics](#exif-statistics) · [Keyboard Shortcuts](#keyboard-shortcuts-gallery) · [Undo](#undo) · [Progressive Web App](#progressive-web-app) · [Mobile](#mobile) · [Photo Frame / Kiosk Endpoint](#photo-frame--kiosk-endpoint) · [Phone Auto-Upload](#phone-auto-upload)
- [Configuration](#configuration-2) · [Performance](#performance) · [API Endpoints](#api-endpoints) · [JPEG XL photos](#jpeg-xl-photos) · [Troubleshooting](#troubleshooting)

> **Feature requirements** are tagged inline: `[GPU]` · `[12gb/16gb/24gb]` (VRAM profile) · `[Edition]` (edition password) · `[Superadmin]`. See the [feature matrix](INSTALLATION.md#feature-requirements).

> **AI assistants**: Facet can serve its tools to MCP-capable assistants. With the right token level they can search, change and cull the library. See [AI Agents (MCP)](AGENTS.md).

## Starting the Viewer

### Production

```bash
python viewer.py
# Open http://localhost:5000
```

This serves the API and the pre-built Angular app on one port.

For higher throughput, add `--workers N` (default 1):

```bash
python viewer.py --workers 4
```

### Development

Run the API server and the Angular dev server separately:

```bash
# Terminal 1: API server, restarted after every edit of a .py file
python viewer.py --reload
# API available at http://localhost:5000

# Terminal 2: Angular dev server with hot reload
cd client && npx ng serve
# Open http://localhost:4200 (proxies API calls to :5000)
```

## Authentication

### Single-User Mode (Default)

Protect the viewer with an optional password:

```json
{
  "viewer": {
    "password": "your-password-here"
  }
}
```

Two passwords control access:

- **`viewer.password`** decides who may *browse*. Empty means anyone can browse the whole library. Set, users must log in first.
- **`viewer.edition_password`** is required for every edit: ratings, favorites and rejects, culling, albums, person and face management, pairwise training comparisons, weight and priority changes, and exports. Empty (the shipped default) makes the install **read-only**: edits are refused with `403` ("Set viewer.edition_password to enable editing"). The selected-photo comparison workspace is read-only and does not require editing access.

On-demand AI generation (captions, VLM critiques) also needs the edition password. Without it you get only what is already cached (`source: "none"` or `vlm_available: false`). With no edition password, the gallery also hides existing star, favourite and reject badges, as it does for non-edition viewers on a password-protected install.

Restart the viewer after setting `viewer.edition_password`: the config is not hot-reloaded.

> **Warning:** with an empty `viewer.password` (the shipped default), anyone who can reach the viewer's port can browse the library and download the originals. `viewer.py` listens on all interfaces by default (`--host 0.0.0.0`, which the Docker image relies on). Set `viewer.password` before exposing it beyond your own machine, or bind to loopback with `--host 127.0.0.1`. In Docker, publish the port as `127.0.0.1:5000:5000`. The viewer logs a startup warning while `viewer.password` is empty (unless told to bind loopback).

Login also sets the session token in an `HttpOnly` `SameSite=Lax` cookie, so thumbnails and the scan progress stream load on password-protected installs. The cookie is honored for read-only requests (GET/HEAD) only; edits still need the Bearer token. Logging out (`POST /api/auth/logout`) clears it.

Library thumbnails, full images and face/person crops use private HTTP cache headers that require revalidation. They bypass the service worker, which no longer saves an offline thumbnail cache. Image URLs carry a `session` query parameter, which is not a credential and changes when the signed-in account changes, so the viewer does not reuse an earlier account's decoded images. Private photo history snapshots are usable only in their original session; Back after logout/login or a page reload rechecks access before displaying metadata. This does not erase image bytes or history already delivered to the browser. Public album shares and frame kiosks keep their separate access policies. An explicit server refusal of **Lock editing** leaves the current privileges visible and shows an error; an interrupted response must first reconcile its cookie, as described below.

### Multi-User Mode

For a family NAS where each member has private photo folders. Add a `users` section to `scoring_config.json`:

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

Write each `directories` and `shared_directories` entry exactly as the scanner stored the path. Matching ignores ASCII case on Windows, macOS, and for UNC or drive-letter entries. It is case-sensitive everywhere else (Linux, for example). Non-ASCII case differences, and a mapped drive the host cannot resolve, do not match.

Create users from the CLI (there is no registration page):

```bash
python database.py --add-user alice --role superadmin --display-name "Alice"
```

See [Configuration](CONFIGURATION.md#users) for the full reference.

Changing an account's stored password hash or role, or deleting the account, invalidates its existing sessions once the server loads the new configuration. This includes image cookies, scan-stream tokens and the in-page assistant. Log in again after an account change; existing multi-user sessions also need one fresh login after this upgrade. Removing every user does not preserve an old administrator token. Rotating `viewer.password` still invalidates all sessions; rotating `viewer.edition_password` drops edition rights in single-user mode. Edition login/logout applies only to single-user mode; role-based accounts log out or have their role changed instead. Ordinary logout clears this browser's credentials rather than revoking an individual copied token.

Login, edition changes and logout run in order within a tab so their image cookies and Bearer credentials cannot overtake one another; a stalled authentication request is aborted after 15 seconds. Browsers with Web Locks also coordinate these operations across tabs (HTTPS and localhost). On HTTP origins without Web Locks, simultaneous logins in different tabs follow completion order; the last completed login becomes the shared browser account. If a response fails after updating its image cookie, Facet reconciles that cookie with the confirmed Bearer session before showing the account again. If reconciliation and cleanup both fail, the account stays unconfirmed across reloads until a later retry succeeds.


### Roles

| Role | View own + shared | Rate/favorite | Manage persons/faces | Trigger scans |
|------|:-:|:-:|:-:|:-:|
| `user` | yes | yes | no | no |
| `admin` | yes | yes | yes | no |
| `superadmin` | yes | yes | yes | yes |

### Photo Visibility

Each user sees photos from their own directories plus the shared directories. This applies everywhere: gallery, thumbnails, downloads, stats, filter options and person pages.

### Per-User Ratings

In multi-user mode, star ratings, favorites and rejects are stored per user in the `user_preferences` table. Alice's favorites don't affect Bob's view.

To migrate existing single-user ratings:

```bash
python database.py --migrate-user-preferences --user alice
```

## Filtering Options

Gallery text search keeps Unicode words and treats filename punctuation as word boundaries. `IMG_0042.JPG` searches for the prefixes `IMG`, `0042` and `JPG` together. Cyrillic and CJK terms work. FTS operators such as `OR` are treated as literal words.

### Sidebar Tabs

The filter drawer has five tabs: Find, Source, Quality, Technical and Subject. Review and Display are separate toolbar popovers. The drawer remembers its last tab (`facet_sidebar_tab`); a previously stored Review, Display or Browse tab opens Find. Each filter section remembers whether it is expanded. Measurement availability sits below the Quality metrics, with an icon, chevron and active-policy count.

| Tab | Sections |
|-----|----------|
| **Find** | Semantic Search, Content, Tag Rules, Persons, Moments (what to look for) |
| **Source** | Date Range, Location, Folder, Albums, Equipment (where, when and with what) |
| **Quality** | Quality, Extended Quality, Measurement Availability (how good the image is) |
| **Technical** | Technical, Exposure & Range, Color & Quality (sharpness, exposure, color and noise) |
| **Subject** | Face Metrics, Composition (scores and the composition pattern), Subject Saliency (what is in the frame) |

The header, **Find a filter**, the smart-album notice and the filename search stay above the tabs on every tab, so `/` works from any of them. Typing in **Find a filter** hides the tabs and lists the matching sliders from all of them. The **Active filters** icon beside it shows only the sections with an active filter, from every tab, expanded and in tab order; its badge counts those filters, and choosing a tab leaves that view. A section whose filter you clear there stays until you leave the view. With no filter set it reads *No filters applied*; when the only filters in use are outside the tabs, such as in Review, it says that none from these tabs are in use.

**Tag Rules** has one chip row each for *Any of these*, *All of these* and *None of these*; the rows combine with AND, up to 50 names. Type a tag and press Enter, or pick one of the library's tags from the suggestions; a comma is part of the name. The **Tag** select in Content still picks a single tag. Semantic Search, Tag Rules, the pinned controls and the counts each have a ? icon on their header row that opens their help in a popover.

The numeric count beside **Filters** includes every active criterion, including unavailable metrics. A range counts once. **Reset filters** appears beside the collection chips even for a single active criterion; the drawer does not duplicate it. **X** closes the filters. Where they share one drawer with the photo details (in a window under 1280 px, or on a touch device), so does **Escape** with the focus in the filters and, below 768 px, a tap beside it.

In the Review popover, the decision and each set (for example Duplicates) is one row showing its current value (such as Hidden, Shown or Only these) that opens a menu of choices, each with a one-line explanation. A row left on its default value does not count toward the tab or header badge. *Only* and *Hidden* exclude each other. While a decision is chosen, Rejected is locked, and its tooltip says why. A **Star Rating** row opens a menu (Any, 1★ and up through 5★ and up, 0 stars). Below it, the labelled **Favorites Only** and **Monochrome Only** checkboxes have tooltips. On the Quality, Technical and Subject tabs, hovering a setting's name explains what is scored and by which model, and the Review controls have tooltips too. **Files** shows photos still on disk (the default), only the photos whose file Facet trashed or moved or that you marked as gone, or all of them.

### Primary Filters

| Filter | Options |
|--------|---------|
| **Photo Type** | Top Picks, Portraits, People in Scene, Landscapes, Architecture, Nature, Animals, Art & Statues, Black & White, Low Light, Silhouettes, Macro, Astrophotography, Street, Long Exposure, Aerial & Drone, Concerts |
| **Quality Level** | Good (6+), Great (7+), Excellent (8+), Best (9+) |
| **Camera & Lens** | Equipment-based filtering |
| **File Type** | JPEG, RAW, HEIF or other, from the file extension; pick several to show any of them (in the Equipment panel) |
| **Has RAW Companion** | Yes / No: JPEG and HEIF photos with a same-name RAW in the same folder. The scan scores only the JPEG/HEIF and skips that RAW, so this is how to find the shots you also have in RAW. The detail panel's EXIF tab names the RAW file; with several user accounts it only says Yes. A shared link gets neither, and a share link cannot filter by RAW companion. Like the scan's own pairing, the name is compared in any letter case (`img_1.jpg` and `IMG_1.ARW`). On a case-sensitive file system such as Linux, the photo page's RAW download needs the same case in the name, so it can miss such a pair. A photo not yet checked matches neither answer. In a library you already have, the filter matches nothing until you scan your folders again or run `python facet.py --backfill-raw-companions` once |
| **Person** | Filter by recognized person |
| **Category** | Filter by photo category |

### Advanced Filters

| Category | Filters |
|----------|---------|
| **Date** | Start and end date |
| **Scores** | Aggregate, aesthetic, TOPIQ score, quality score |
| **Extended Quality** | Aesthetic IAA (artistic merit), Face Quality IQA, LIQE score |
| **Face Metrics** | Face quality, eye sharpness, face sharpness, face ratio, face confidence, face count |
| **Composition** | Composition score, power points, leading lines, isolation, composition pattern |
| **Subject Saliency** | Subject sharpness, subject prominence, subject placement, background separation |
| **Technical** | Sharpness, contrast, dynamic range, noise level |
| **Color** | Color score, saturation, luminance, histogram spread; color temperature and hue bucket (need `--recompute-colors`) |
| **Exposure** | Exposure score |
| **User Ratings** | Star rating |
| **Camera Settings** | ISO, aperture (f-stop range slider), focal length (range slider) |
| **Content** | Tags, monochrome toggle |
| **Moments** | Narrative moment confidence (0–1 slider: `min_moment_confidence` / `max_moment_confidence`) |

Some range filters match only photos that have a value, so even a filter starting at 0 excludes unscored photos:

- **Aesthetic IAA, Face Quality IQA, LIQE, Aesthetic V2.5, Q-ReAlign, DeQA**: a photo the model could not score has no value. An ascending sort on these lists it last, in the gallery and in albums. See [Supplementary IQA Dimensions](SCORING.md#supplementary-iqa-dimensions).
- **Subject Sharpness, Subject Placement, Background Separation, Power Points**: a photo with no detectable subject has no value, and the detail panel omits the row. Subject Prominence is 0.0 for such a photo. See [SCORING.md](SCORING.md).

### Composition Patterns

Filter by the 8 patterns SAMP-Net detects (from `models/composition_patterns.py`):
- top_bottom, left_right, diagonal_down, diagonal_up
- surround, quarter, cross, rule_of_thirds

## Sorting

The sort button in the header (and mobile toolbar) shows the current sort's icon; its tooltip reads `Sort by: <current sort>`. It opens a grouped menu of every sort. The ascending/descending toggle sits next to it. Alternate scoring models use short labels (IAA, 2.5, Q-R, DeQA, LIQE and IQA).

**Remembered sort.** The gallery opens on the sort you last picked, overriding `viewer.defaults.sort`. The choice is stored per browser in `localStorage`, not per account.

- Only a pick in the sort menu is remembered. A sort from a shared link or an assistant is not, and a link's own `sort` wins.
- Picking the configured default again, or resetting the filters, forgets the choice.
- **Relevance** is never remembered, because it needs a search query.

Shutter speeds sort by duration, so `1/250` and `0.004` are equal. Missing or invalid values sort last in either direction.

**Date Added** sorts by when Facet first scanned a photo, so a new import comes first in descending order whatever its capture date. A rescan, even with `--force`, keeps it. A photo you moved yourself comes back as a new one unless you run [`--relink-photos`](RELINK.md). Photos already in the library when you upgrade have no date until a scan rewrites them (they then take the time of their previous scan), and sort last in either direction. Until at least one photo has a date, the option is left out of the sort menu. Inside an album it reads **Date Added to Library**, because it is not when the photo joined the album. Shared-album links neither show this date nor sort by it. Only list view shows the added date; grid cards keep showing the capture date.

Sortable columns by group (from `viewer.sort_options`):

| Group | Columns |
|-------|---------|
| **General** | Aggregate Score, Aesthetic, Quality Score, Date Taken, Date Added, Star Rating, Aesthetic (IAA), LIQE Score, Q-ReAlign (Aesthetic), DeQA, Aesthetic v2.5 (the last three appear once a photo has that score) |
| **Face Metrics** | Face Quality, Face Quality (IQA), Eye Sharpness, Face Sharpness, Face Ratio, Face Count |
| **Technical** | Tech Sharpness, Contrast, Noise Level |
| **Color** | Color Score, Saturation |
| **Exposure** | Exposure Score, Mean Luminance, Histogram Spread, Dynamic Range |
| **Composition** | Composition Score, Power Point Score, Leading Lines, Isolation Bonus, Composition Pattern |
| **Subject Saliency** | Subject Sharpness, Subject Prominence, Subject Placement, Background Separation |
| **Content** | Moment Confidence (NULLs sink) |

### My Taste

Sorts by the personal ranker's `learned_score`: what it has learned from your A/B comparisons, ratings and culling decisions. A badge next to the sort shows coverage (% of photos with a learned score) and the ranker's held-out accuracy, so you can judge how far to trust it. Train or refresh the ranker with `python facet.py --train-ranker`. The accuracy is measured only on choices whose photos were left out of the training, together with the other frames of their bursts. The badge appears once My Taste scores exist and says when there are too few such choices to measure it. If a retraining does not beat the current scoring by at least 2 percentage points, only this accuracy changes: the My Taste scores you have stay until a later training replaces them.

Controlled by `viewer.features.show_my_taste` (default: `true`). Ranker status: `GET /api/ranker/status`.

### Metrics hidden in commercial mode

With `licensing.mode` set to `commercial`, the viewer hides metrics whose models cannot be used commercially: LIQE, Aesthetic IAA, Face Quality IQA (unless OFIQ is installed), DeQA (unless `licensing.allow_unclear` is set) and Aesthetic V2.5. Their filters, chips and sort options disappear; `/api/config` lists them in `unavailable_metrics`. On the Weight Tuning page their sliders stay visible but disabled, and scoring drops and renormalises those weights. Restart the viewer after changing the licensing mode.

## Review decisions

Use **Review status → Needs review** in the gallery to work through undecided photos. This view sorts by **Date Taken, oldest first**; you can reverse it or narrow it by date, folder or album. Choosing a review status exits semantic and Similar Photos searches.

- **Keep** a photo you want; **Reject** one you don't. Either removes it from Needs review. Find kept photos with the **Kept** status filter.
- Keep is independent of favorites and star ratings.
- Keep and **Reset decision** are in photo detail, the context menu and bulk actions. Press **K** (remappable, see [Keyboard Shortcuts](#keyboard-shortcuts-gallery)) to keep the current photo. In photo detail, Keep toggles.
- **Reset decision** clears Keep and Reject without touching stars or favorite.
- Decisions survive reloads, restarts and rescans. On multi-user installs they belong to the current user.
- Confirming a culling group marks its keepers as Kept. Existing ratings and favorites are not converted into Keep decisions.

**Progress counts.** The gallery shows **undecided**, **kept** and **rejected** counts for the whole visible folder, album or filtered scope, not just the loaded page. The percentage is `(kept + rejected) / total`. The Review status and Hide rejected toggles do not shrink the total; other filters do.

**Resume a queue.** **Review undecided** starts a queue. **Continue reviewing** reopens your most recent Needs review queue on this browser at its first remaining undecided photo.

- The bookmark is per browser and per signed-in identity (up to 20 identities). It does not sync across devices.
- Changing filters does not replace it unless you open another Needs review queue.
- Album queues use the album's current saved criteria.
- Temporary burst/sequence groups are not bookmarked, because a rescan can renumber them.
- Logging out clears every review-queue bookmark on this browser.

**Floating notices.** Review progress, **Continue reviewing**, the hidden-photos notice and the thumbnail-migration notice stack at the bottom right. Below 1024 px wide they collapse into one compact bar at the bottom right, as wide as its text, with the notice count and **Dismiss all**: tap the count to expand them, and the collapse button to fold them back. The bar never folds by itself, and stays as you left it until every notice is gone.

- Each card's × hides it for the current browser tab. It returns in a new tab, or when the notice changes (another scope or a changed hidden count).
- To hide review progress for good, untick **Show review progress** in the gallery's **Review** popover. This is stored per browser and also hides the **Review undecided** button. Ticking it again also brings back a banner you closed with its ×.
- From 1024 px wide, after a few seconds idle the stack folds into a small count pill. Hover or click it to unfold.

**Dismiss all** closes every current notice for this tab without changing filters, review decisions or the saved queue. Cards open and close with a short animation, disabled when reduced motion is requested. A square checkbox and outline identify selected photos; a thin green line along the bottom edge identifies kept photos. Hover it for **Kept**; the same label is available to screen readers.

## Gallery Features

If a dialog or the mobile actions sheet fails to load, try the action again. If the viewer was updated while the tab was open, save any pending edits and reload the page to get the current version.

### Manual photo stacks

Select **2–1000 explicit photos**, then choose **Stack photos** on the selection bar or press **S** to open the full-page editor at `/stacks/edit`. A whole-view selection cannot create a stack. S opens a preview; it never saves directly. User menu → **Customize shortcuts** changes the gallery binding, and the toolbar tooltip, Help and `?` reference show the current key. If an older saved mapping already uses S, that binding is preserved and Stack starts **Unassigned** until you choose a free key. Editing access is required. A photo belongs to one manual stack per owner. The page centers a zoomable preview above a persistent thumbnail strip. Click a thumbnail or use `←`/`→` to focus a photo, then choose its cover, order or remove controls. Use the zoom button, wheel or double-click to inspect details.

Stack Editor keeps help and source details collapsed initially, and Retry restores focus. Culling uses distinct pane letters on narrow screens. In Junk Sweep, a failed decision restores the card in place.

The editor uses one page scroll, with review errors and Retry beside the footer actions. Reject returns keyboard focus to a remaining photo.

In the full-page editor, Tab reaches the image canvas: +/− changes magnification, arrows pan while zoomed, and Home or F restores Fit. The thumbnail strip has one Tab stop; Left/Right and Home/End move focus and open the reached image. The image readout offers Retry for a failed rendition without saving or changing the stack. After Reject removes a focused thumbnail, focus moves to a surviving member.

Use **Cmd+Shift+S** or **Ctrl+Shift+S** to stack explicit unstacked photos immediately in selection order, with the first selected photo as cover. Existing stack members open the editor for review. Success clears the committed selection, and Undo restores it; cancellation or failure retains it. Escape in the editor returns to the originating gallery without saving.

**Reject while stacking.** Focus a photo in the full-page editor or stack editor dialog and use **Reject** or **R**. The focused frame in the Suggested stacks darkroom has the same action; open the darkroom first to choose it. Reject immediately saves the ordinary review decision, clearing Keep, favorite and stars, and excludes only that photo from the proposed stack. It never deletes or writes original files. The count and dimmed darkroom thumbnails show exclusions. Undo restores prior review values and relevant draft membership without replacing later order or cover choices; later review edits can prevent Undo. Already-rejected photos remain until explicitly excluded, without another review decision. Grouping still waits for Save; leaving without saving does not undo Reject.

When selected photos already belong to stacks, **Combine stacks** is the default: the preview includes their other members. **Selected photos only** moves just the explicitly selected photos. The editor shows selected and resulting counts, extra members and a source-effects summary; expand its details to inspect each source stack. Members left behind stay together when at least two remain; a lone remainder becomes unstacked, and an empty source disappears. Excluding a photo from the new stack leaves it in its source under those same rules. The final stack and all affected photos are each limited to 1000; unavailable or partially visible sources are refused. Switching policies preserves surviving order, cover and exclusions.

Review the server-refreshed preview, then choose **Stack photos** to save. The page stays open to inspect the result; the notification offers **Undo** while it remains available and revisions still match. **Continue editing** fetches a fresh preview before another save. **Back to gallery** returns to the originating gallery or album with its exact URL and expires the previous Undo. Leaving without saving discards grouping changes; an explicit Reject persists. A browser reload restores the selection only for the same account, after fresh authorization; opening the URL without valid selection state offers a way back.

Open the count badge or a stacked photo to browse permitted members in the photo viewer. The thumbnail strip, previous/next buttons and position counter follow stored stack order; `←`/`→` continue through the collection at the stack boundaries, while `↑`/`↓` move along the collection directly. **Manage stack** opens a secondary dialog: click a thumbnail or use Left/Right to inspect its large preview, choose **Cover**, reorder with the arrow buttons, or remove members. Opening that editor alone retains ordinary membership editing: removing a member un-stacks it, removing the cover selects the first surviving member, and fewer than two members or **Unstack** dissolves the stack. Explicitly **Add selected photos** from another stack switches to the regroup preview and its two policies. Organization edits preserve files and review values; the separate explicit Reject action changes review values immediately.

- Rating, Keep/Reject, metadata, download, album and delete actions never expand a stack implicitly.

**In the gallery.** A stack folds into one tile; **Expand all stacks** is a remembered preference. Filters and album membership apply to individual photos: the cover shows if it matches, otherwise the first matching member does. Stack browsing bypasses automatic burst/duplicate hiding. Timeline and map show individual photos.

**Selecting.** Selecting a folded tile selects only the displayed photo. Open the stack and use **Select all N members** for all of them. **Select all in view**, percentile selection and assistant `target:view` include every matching photo, folded members too, and whole-view actions show the real photo count first. In API/assistant summaries, `total` counts displayed tiles and `photo_total` counts photos.

**Privacy and persistence.**

- Stacks are private to their owner (the installation, in single-user mode). Editing needs edition access.
- They are absent from public shares and viewer exports. A partially visible stack is read-only.
- Rescans keep cover, order and membership. Ordinary database backups keep stacks.
- Full viewer-database exports omit stacks and smart albums whose filters name a private stack, plus smart albums with unreadable filters (invalid JSON, excessive nesting, or over 1 MiB). Incremental updates keep the destination's own albums and stacks.
- [Immich stack import/push](IMMICH.md#manual-stack-import-and-push) is a separate CLI operation.

**Suggested stacks** opens the full-page review at `/culling?mode=stacks`, with the current gallery filters and a return to the originating gallery or album. Editing access is required. It reviews existing duplicate and burst groups, ignoring burst/duplicate hiding so every member appears.

- In the grid, `↑`/`↓` select a group, **Enter** opens its darkroom and **S** stacks it with the proposed cover. In the darkroom, `←`/`→` focus a frame and **S** or **Enter** stacks with that frame as cover. **X** skips; stacking and skipping offer Undo.
- **Reject** or **R** in the darkroom excludes the focused photo. Stack saves only remaining photos and requires at least two. Skip dismisses the original proposal. With too few photos you can still inspect excluded frames, switch groups, Undo, Skip or go Back. The rejection stays saved after finishing a proposal. Undoing Stack or Skip restores that proposal’s exclusions; a later suggestion starts a fresh draft.
- The darkroom retains a large zoomable preview, loupe, comparison and thumbnail strip. **Z** toggles zoom, **P** focus peaking, **G** cycles the composition grid, **F** fullscreen, and **Escape** returns to the group grid. **Edit members** opens a secondary dialog; reducing a suggestion to one photo offers **Skip this stack**.
- Skips are stored per account until the group's members change. Groups containing already-stacked photos or bracket/panorama frames are skipped; overlapping groups are skipped whole, preferring duplicate groups.
- The header counts loaded suggestions, not the library total. Batches contain at most 20 proposals and 2000 photos (1000 per group). The next batch loads automatically only after every loaded suggestion is stacked or skipped. **Reload suggestions** reloads the same scope; **Back to gallery** returns to the origin.
- Not offered in pinned lists, Similar Photos or semantic search. Stack and Skip never change review decisions or originals. Only the explicit Reject action changes the photo’s review values.

### Photo Cards

- Thumbnail with score badge. Hover it to see where the score sits in your library ("Top 18% of the library").
- Clickable tags for quick filtering
- Person avatars for recognized faces
- Category badge
- Right-click (or Shift+F10) opens the [context menu](#multi-select--bulk-actions)

Photo-detail metrics use EXIF, Quality, Composition, Technical and Histogram tabs. The last tab is remembered. A chart button beside each finite score opens its distribution on demand, marks the current photo, and switches between your visible library and the current category. These scopes ignore gallery filters and exclude photos you cannot access. Failed reads offer Retry. Shared-album viewers do not expose library distribution controls. The EXIF tab also shows the 35 mm equivalent focal length, exposure compensation, flash (fired or did not fire), white balance, metering mode, image dimensions with megapixels, file size, folder, artist and copyright; it appears when the photo has camera EXIF or a recorded file size. The detail page's summary line includes the lens, and its sidebar lists the albums that contain the photo (manual and smart, only those you may open; hidden when albums are disabled). Clicking the folder copies its path. On an existing library the new fields stay empty until `python facet.py --backfill-exif-meta` (or a forced rescan with `--force`) runs. Shared-album links leave out the artist and copyright.

**Collection sidebar.** On wide screens (1280 px and up), a photo that is in the gallery's loaded collection (outside Timeline navigation) shows those photos in a sidebar on its left, in the same filters and sort. Click a thumbnail to open it; with a thumbnail focused, `↑`/`↓` open the previous or next photo (one photo per key, in one or two columns), and Home/End open the first/last photo in the visible section. `←`/`→` there behave as on the rest of the page. **Load more** fetches the next page. Drag the divider, or focus it and use Left/Right, Home and End, to resize it: one photo per row when narrow, two when wide. Double-click it for the default width. The chevron collapses it. The sidebar never changes the gallery's filters, selection or the Back destination. For large loaded collections, use Previous loaded photos and Next loaded photos to move between sections.

Photo-detail sets show and count every file, including both files of a grouped RAW/JPEG pair. The gallery counts that pair as one photo.

### Multi-Select & Bulk Actions

Select photos using the selection controls or Space; Shift+Click selects a range on desktop, in Select mode. On a phone, tap Select before tapping photos, and Cancel to leave selection mode. The contextual bar names its targets and offers Clear and Compare; editing access adds Keep/Reject and other write actions. On desktop, **Actions** opens a menu at most two levels deep: Select all and Invert; then **Review** (favorite, reset decision, 1–5 stars, Clear rating), **Add to Album**, **Mark as a set**, **Edit metadata** (capture date, location, tags) and **Download**, a submenu of download types when darktable profiles exist; then Stack photos, Copy filenames, Export to editor, Cull to folder and refresh; last, Remove from Facet and Delete. Without editing access it holds only selection, download and Copy filenames. A command the selection cannot drive, such as Delete on a whole-view selection, stays listed but disabled, and its tooltip says why. On phones, Actions opens the action sheet. Read-only commands retain their ordinary access controls.

The comparison thumbnail strip identifies the reference and lets you choose a candidate directly. The active pane is highlighted independently. Remove from comparison changes this view only, never Keep/Reject or the gallery selection; Restore returns removed photos. One remaining photo stays inspectable. Grid cards with details fit the entire photo into a uniform 4:3 frame; Mosaic keeps justified aspect-ratio rows.

- **Favorite** — mark all as favorite (clears rejected)
- **Reject** — mark all as rejected (clears favorite and rating)
- **Rate** — set or clear a 1–5 star rating
- **Add to album** — add to an existing or new album
- **Edit tags** — preview Add/Remove of one [manual tag](#manual-tags), Replace with one tag per line, or Clear all manual tags. AI tags are preserved.
- **Select all** — with an empty selection, selects every photo the filters match, not just loaded pages. With photos already selected, it adds the loaded photos and offers to widen to the whole view. Whole-view actions confirm the exact photo count first.
- **Invert** — swap the selection for its complement. From an empty selection that is the whole view. From a non-empty selection it stays within loaded photos: pick keepers, invert, reject.

The selection bar counts selected photos outside the loaded tiles; batch actions still target the entire explicit selection. The status line names whole-view exclusions: “All matching photos, except N”. Compare needs 2–100 explicitly selected, loaded photos and never silently opens only part of a selection.

- **Compare** — open 2–100 explicitly selected, loaded photos, with at most four visible panes in the dedicated `/photo-compare` workspace. Click a pane, then a filmstrip thumbnail, to show that photo in it; the hint under the panes names the pane being replaced. Pin promotes a candidate and swaps the former reference into the candidate slot. Two-up keeps that reference while Previous/Next steps through candidates; turning it off restores all remaining panes. Remove changes this view only; Restore brings removed panes back. Inspection starts linked. Unlink to frame photos independently; relinking preserves those crops and applies subsequent relative zoom/pan to the whole set. Reset fits all photos. Zoom with the wheel, double-click or keyboard, and on touch screens with pinch, drag or each pane's −/Fit/+ buttons; with a mouse those buttons are hidden and the pane's status line shows the zoom level; Z toggles the displayed-pixel loupe. Inspect opens stored face/subject crop choices and assessment details. Linked movement does not align subjects. Back or Escape returns to the captured collection query and selection; Escape closes Inspect first. Membership is kept only in this tab's memory, so a reload or direct URL without a valid session returns to the gallery. This workspace never changes ratings, Keep/Reject or gallery membership.
- **Copy filenames** — copy filenames to the clipboard. A whole-view copy confirms first; over 10 000 photos is refused.
- **Export** — write XMP sidecars next to the files (see [Editor Export](#editor-export))
- **Cull to folder** — copy keeps, or move/trash rejects, to a folder (see [Cull to folder](#cull-to-folder))
- **Delete** — send photos to the OS trash (see [Delete](#delete)). Shown only when `viewer.cull.allow_trash` is on. Disabled for a "select all in view" selection: select photos explicitly.
- **Download** — download the selected photos
- Clear the selection with Escape or the Clear button. Changing the filters, search or album also clears it, with a notice, so no hidden selection stays the target of an action. Changing only the sort keeps it.

Click a photo to open it. To select, press **Select** in the toolbar (or press Space on a focused photo): in Select mode a click toggles a photo and Shift+Click selects a range. Select mode ends when you cancel it, when a batch action (Keep, Reject, rating, album, cull…) finishes and clears the selection, or when the filters, search or album change. A mode started by selecting directly also ends when the last photo is deselected.

**Context menu.** Right-click a photo, or focus it and press Shift+F10 / the Menu key.

- On a photo inside a multi-photo selection, it acts on the whole selection with the bar's actions (except Invert and Select all), including **Edit tags**.
- On any other photo, it acts on that photo only and adds Open photo, Open in… (when an [add-on](#open-a-photo-in-an-add-on) has a page), Find Similar, Why This Score?, Write metadata to file and Assign face to person (when the photo has unassigned faces), subject to their gates.
- Culling one photo from the menu removes only that photo from the selection.
- Not offered on touch-first devices (`hover: none` and `pointer: coarse`); use the Actions sheet there.

The selected-photo comparison workspace keeps pane identity and the replacement hint visible on phones. Long names retain a distinguishing suffix; the filmstrip has one Tab stop, with Left/Right, Home and End moving focus before Enter assigns a photo. Inspect has its own heading and Close control, moves focus into the panel, and returns it to Inspect when closed. Narrow and coarse-pointer controls have at least 44-pixel targets; steady-state Ready is screen-reader text while image source and failures stay visible. Comparison pan is bounded by each fitted image, including linked panes and resized layouts; Fit, a changed frame or lost pointer capture ends the previous drag. These bounds apply to comparison inspection and preserve the culling shared-frame workflow. Comparison remains read-only: Remove and Restore change this workspace, not ratings, Keep/Reject, gallery membership or the captured Back destination. Linked panes stop at their own image edges and can lose relative alignment. Fit centres and realigns them. On narrow panes, image source and recovery have their own row so Retry cannot overlap the zoom controls. Reference replacement remains available in the filmstrip when the pane caption is too narrow for a pin button.

### Captured edits and inspection

Batch previews freeze the target paths before Apply, including matching folded/offscreen members and excluding deselected photos in a whole-view selection. They distinguish loaded observations from unknown values; an oversized scope is refused rather than truncated. A later selection cannot retarget an accepted edit. Requests commit in bounded chunks, not as one transaction across the entire selection.

Rating offers Set or Clear. Manual tags offer Add, Remove, Replace and Clear; unrelated fields and AI tags remain untouched. Replace/Clear cannot be blindly retried after an uncertain response: reload and inspect the result first. Access or account changes stop new chunks. Starting navigation also stops new manual-tag chunks. A request already sent can still finish.

Inspection belongs to the displayed photo, independently of the selected batch. AI assessments, personal stars, Keep/Reject and a group's suggested best are separate. Missing measurements say Unavailable; zero is a valid measurement. Rendition labels report the decoded image and dimensions, with loading, failure and Retry states. Magnification and the loupe inspect displayed pixels, not RAW sensor data. Histogram provenance distinguishes stored renders from thumbnail estimates. Stored face/subject crops can help manual inspection; unavailable or ambiguous correspondence leaves manual framing available. Linking movement is not subject alignment.

In **User menu → Display**, turn off **Show image source information** to hide the source name and pixel dimensions on the photo page. Zoom and Fit remain available as floating controls at the bottom right, without a separate row beneath the image. Loading status, failures and Retry remain visible. This preference is on by default and is saved in this browser.

On the opened-photo page, the inspector starts with the review controls, without a title or a rule above them: Keep/Undecided/Reject, then the rating stars with the favorite button on the same row. The three decision segments have visible labels and indicate the current state. The image readout offers **−**, **Fit** and **+** controls; Fit also ends an active pan. Previous/Next buttons step through the current gallery collection and load another page when needed, including when the current collection entry is a stack cover. The stack strip browses within a stack; `←`/`→` continue into the collection at its boundaries. On phones, the filename can wrap and face-box settings are in **More**.

Collection arrows and the position indicator remain available on every stack member, using the loaded stack cover’s collection position. `←`/`→` browse the stack, then continue through the collection at the first or last member. When the gallery shows one frame of a burst, bracket, panorama or duplicate group, the same keys step through the group's frames in the order of its strip, then continue through the collection; a frame the gallery hides keeps the collection position of the frame it shows. When the gallery lists several frames of the group, or the photo is in a stack, the collection order is used instead. On wide screens (1024 px and up), `↑`/`↓` skip the set and move to the previous or next photo of the collection or Timeline. The Photo details panel is laid out like the gallery's details panel: the review controls, the date line and the description fields, then the EXIF, Quality, Composition, Technical and Histogram tabs; Ready remains available to screen readers without adding visual text.

The image position pill explicitly labels the collection. Inspector disclosures show chevrons that turn when expanded. The review controls stay first and, on wide screens, stay pinned at the top while the panel scrolls. Capture date and category share one line; the line under it always shows the capture settings: camera, focal length, aperture, shutter speed and ISO. Caption, Tags, Location and People follow, then the metric tabs and the set, whose strip shows five thumbnails per row at the panel's width. In edition mode, a missing caption, tag or location is a compact **Caption**, **Tag** or **Location** action rather than an empty field; **Tag** opens the tag field, which Escape closes. Read-only views omit empty fields. **Metadata sources** and **Related files** close the panel as an accordion that opens one section at a time. Metadata sources lists Field, Value and Source in a table; a source shared by every field is stated once below it. Related files lists the RAW, JPEG and sidecar files beside the photo; the photo itself is listed only when its own file is missing, a link or unreadable. The section appears only when there is a file to list, a RAW/JPEG group, a notice or a failed read; it includes the RAW/JPEG photo grouping directly, without a nested disclosure. Help is a ? icon beside what it explains: image sources and magnification beside the bar under the image, the metadata and related-file help beside their content, and the measurement help on the AI score line. Editing and tag controls have at least 44-pixel touch targets on narrow screens and coarse pointers, while desktop controls remain compact.

On phones, the photo filename has its own full-width row, up to two lines. Very long names retain their beginning and distinguishing suffix. Narrow image readouts keep the source label visible; dimensions remain available to screen readers when they cannot fit. Loading and error text stays visible. Favorite, zoom and header icon controls use at least 44-pixel targets with a coarse pointer. Below 1024 px wide, the **Fullscreen** button at the top left of the photo fills the window with it: pinch to zoom, drag to pan and double-tap for actual pixels, without the page scrolling. The same button or **Escape** closes it.

When a comparison image is zoomed in, a small overview shows the whole photo with a red box marking the visible region. The box follows panning and zooming, including linked panes, and disappears at Fit.

The photo page zooms to 400% of the photo's actual pixels (at least 5× the fitted size). The **1:1** button beside Fit, a double-click or `Z` shows actual pixels, one image pixel per screen pixel, and the button is lit while they are shown, except at Fit; a double-click zooms in where you point, and a second double-click or `Z` goes back to Fit. The wheel and a pinch zoom around the cursor or your fingers. In a direction where the photo is smaller than the panel it stays centred until it is large enough to reach that point. A photo that Fit already shows at its full size goes to 2× instead. You can change the key in **Customize shortcuts**.

Focus the photo canvas to inspect it with the keyboard: +/− zoom, arrow keys pan while enlarged, and Home fits the image. At Fit the page shows a render of up to 1920 px; the full-size image loads when you zoom in, or at once on a screen that has room for more pixels and for a GIF, WebP or AVIF, which can be animated. On an HDR screen, the full-size image of a JPEG replaces the render as soon as it has loaded. At Fit, arrows resume photo navigation; Tab leaves the canvas. A single image name is announced while renditions change. Stack thumbnails show the active member and use filenames rather than server paths. The collection thumbnail list has one Tab stop; `↑`/`↓`, Home and End open the photo they reach. On phones the title preserves the start and distinguishing suffix of long filenames. The review controls come first; capture date and category follow them, with an explicit missing-date label. **Analysis** in the header and **Why this score?** on the AI score line both open the score explainer. Long tags wrap within the inspector. Small rendition readouts retain the source label and expose dimensions to screen readers when those dimensions cannot fit visibly.

When a RAW of the same name sits beside a photo of another format (JPEG, HEIF, TIFF, PNG and so on), a switch in the image's top right corner (**JPG | RAW**, with the photo's own format first) shows either file. The RAW looks the way Facet shows any RAW: the camera's own full-size preview when the file holds one, else a conversion, as set under [RAW decode](CONFIGURATION.md#raw-decode). Each photo opens on its own file. Zoomed in, the switch keeps the same part of the picture in view (a photo cropped later, in an editor, can shift), and the zoom limit and **1:1** follow the pixels of the file on screen. Face and object boxes, and a plugin's overlay, hide over a RAW that is framed differently from the photo, for example after an in-camera crop. The photo page's **Download** menu offers the RAW file too. With several accounts the RAW is offered only when it is itself a photo of the library the account can see.

Enlarged inspection reserves touch drags for panning; Fit restores normal page scrolling. Pan bounds follow the fitted image in each direction, so every edge is reachable at high magnification and zooming out keeps the image within bounds. Long captions and person names wrap within the inspector.

### Keep Top N%

The **Keep top %** control in the toolbar (edition mode) culls the whole filtered view in one step. Set a percentage. Facet ranks the view by the **current sort** (aggregate, My Taste, Top Picks, sharpness…), keeps the top share and **selects the rest**. Reject them from the action bar, after deselecting any you want to spare.

- Nothing is moved or deleted; it only fills the selection. Rejects still train My Taste.
- The selection is capped at 5000 photos. On a larger view, narrow the filter (album, date, person…).
- Under the default `hide_brackets` / `hide_panoramas`, a bracket or panorama set counts as **one** photo.

### AI edits

An AI tool can bring an edited copy of a photo into the library through the assistant tool `import_ai_edit` (see [AI Agents](AGENTS.md)). The assistant sends the image itself, and Facet writes its own copy beside the original as `{name}_{suffix}_{revision}{ext}`, for example `IMG_3533_agy_1.JPG`, then scans it on its own. Facet never deletes or overwrites a file during an import.

- The gallery marks an edit with ✨ **AI** at the top of its tile. ✨ is kept for what an AI made or picked.
- An edit always joins its original's burst: the import puts it there and every later scan keeps it there, whatever its capture time. The gallery's Best of Burst shows whichever scores higher, the edit or the original, unless duplicate detection hides that one, you kept or rejected one of the two, or you already culled the burst.
- On the photo page the burst strip lists the frames the gallery keeps first, then the AI edits, labelled ✨ **AI**, then the blinks it drops, labelled **BLINK**.

### Photos made from others

An add-on that merges photos, such as [facet-merge](ADDONS.md#facet-merge), tells Facet which photos it used. The page of the new photo then shows **Made from N photos**, and the page of each of those **Used to make N photos**. Click a picture to open it.

- Such a photo stands alone: Facet does not hide it as a duplicate of the photos it was made from, nor put it in their burst, bracket or panorama, and **Culling** never offers it as a choice against them. If it was already in one of their groups when the add-on links it, it leaves the group at once, except a bracket or panorama you put it in yourself.
- Facet scans the new photo at once when you may start scans from the viewer (`viewer.features.show_scan_button`), otherwise with the next scan.
- Facet itself merges nothing.

### Open a photo in an add-on

**Open in…** hands a photo to an [add-on](ADDONS.md) that has a page of its own, for example to merge it. You find it on the photo page, in the context menu of a photo in the gallery, and on the brackets and panoramas in **Culling**. The page opens in a new tab with the path of the photo (for a set, of one of its photos) and the language of Facet.

- It appears once an installed add-on names a page, and only where the **Add-ons** page in the user menu opens for you too.
- An add-on whose page is on `localhost` opens only in a browser on the computer that runs it.
- Facet starts no add-on: if the page does not load, start the add-on first.

### Assistant-pinned list

When an assistant connected through [AI Agents (MCP)](AGENTS.md) shows you an exact list of photos, the gallery displays it in the assistant's order. A status line says how many photos were chosen; **Show the usual view** restores your filters.

- While the list is shown, the filter bar, tag chips, person avatars, **Find Similar** and filter-scoped actions (such as **Keep top N%**) are hidden. Changing the album still replaces the list.
- Showing a list clears your selection and the side panel.
- The assistant's writes appear without a reload: changed cards refresh and deleted photos leave the list. A photo `cull_apply` moved or trashed stays. One "Assistant changed N photos" notice appears per burst of changes. See [Live updates](AGENTS.md#live-updates).

**Assistant active chip.** While an assistant works in your tab, an **Assistant active** chip shows in the header for a few seconds after each write or command. Click it for **Assistant activity**: the last 50 actions of this session (lost on reload), with tool, photo count and time. Actions that named photos have **Show photos**. When the assistant asks, the tab tells it which photo your cursor is on (`focused`) and what you did since its last look (`user_activity`). Nothing is sent unprompted. See [Control your open tab](AGENTS.md#control-your-open-tab).

**Assistant button.** The robot button in the header (on a phone, a line of the user menu) lets assistants use your account or stops them all with one press. Signing out stops them too. See [Turn access on and off](AGENTS.md#turn-access-on-and-off).

### Cull to folder

**Cull to folder…** on the bulk-action bar (edition mode) copies keeps, or moves/trashes rejects, to a target folder. Trash means the OS trash, never a permanent delete, and needs `viewer.cull.allow_trash`.

- **Every run starts as a dry run.** You see a preview before anything is written; move/trash run only with an explicit `dry_run=false`.
- The preview shows one tile per photo, newest capture first, 24 per page: thumbnail, filename, capture date, AI score, category, size and how many companion files go with it. Above the tiles are the number of photos, the number of files and their total size. Click a photo to enlarge it beside its details and every file the action touches; the arrow buttons or the ←/→ keys step through the photos. On a move or trash, **Undo reject**, on a tile or in the enlarged view, moves that photo back to Undecided and refreshes the preview without it; **Reject again** in the message that follows takes that back. Changing an option requires a new preview. The trash confirmation states the number of files, including enabled companions.
- **Photos already gone from disk** are counted in their own box. **Mark as gone** hides them from the gallery and from later previews; their decisions keep training My Taste. A photo is marked when the library folder it belongs to (its scan directory) is there and not empty, even if you emptied or deleted its own subfolder; a photo on an unplugged drive is left alone.
- **Trashed or moved photos stay in the library.** Their rows and decisions are kept for My Taste, and each card shows **In Trash**, **Moved** or **Gone**. The gallery, smart albums and the culling darkroom leave them out; the **Files** row in the Review tab shows them again (On disk, Gone from disk, All; Gone from disk and All include rejected photos). A scan that finds the file again, or [relinking](RELINK.md) a moved file, clears the mark. Sidebar counts, folders, the timeline, the map, memories, search and statistics leave them out too, so their numbers match the gallery. For a logical RAW/JPEG photo, On disk and Gone from disk each use a matching file when one is available. The chosen primary stays the same.
- **The server picks the files from each photo's own state.** Copy acts only on keeps, move/trash only on rejects. Anything else is reported as `excluded_by_state`. The client cannot hand over a list of files to delete.
- **Companions are opt-in.** Rejecting a JPEG does not take its RAW unless you tick **Include companion RAW and sidecars** (`include_companions`).
- **Companion safety also applies to Delete.** With companions enabled, preview and apply refuse the whole request before any changes if a companion belongs to a hidden indexed photo or the file inventory is unavailable, linked or ambiguous. Inspect the files or disable companions to act only on the selected photos.
- On macOS and Windows, companion RAW files keep their on-disk names, including uppercase extensions; on Windows, `.xmp` sidecars do too.

**Trash rejects availability.** The "Trash rejects" option appears only when `viewer.cull.allow_trash` is on *and* the `send2trash` package is installed (`/api/config` reports `cull.trash_available: true`). Otherwise the dialog says why: "the `send2trash` package is not installed" or "an administrator disabled trashing".

**Multi-frame sets.** With the default `hide_brackets` / `hide_panoramas`, the selection holds only a bracket's base exposure or a panorama's middle frame. So by default, culling a set acts on that **one** file. Two opt-in boxes widen it:

- **Include companion RAW and sidecars** (`include_companions`) adds the same frame's RAW and its sidecar files: `.xmp`, Adobe's `.acr` (Camera Raw and Lightroom: masks and AI edits) and darktable's `.dtdata` (raster masks), also those named after the RAW (`shot.raf.xmp`), and Facet's own `shot.jpg.facet.xmp`.
- **Include sequence siblings** (`include_sequence_siblings`) adds the set's other frames, but only those whose own keep/reject state matches the action. Kept frames are never trashed because a sibling was rejected. A frame you deselected is never pulled back in.
- The preview always reports how many sibling frames exist (`sequence_siblings`). `matched` tells "nothing qualified" apart from an empty result.
- Moving or trashing a set's lead promotes a surviving sibling, so the set stays visible. The same goes for a burst's lead (for example an AI edit that led its burst): the best remaining frame becomes the lead.
- To pick an exact subset of a set, open it with the photo detail's "open this set in the gallery" action first. That view shows every frame the hide toggles leave in (blinks and rejected frames are hidden by default); its bar says how many are hidden and why, and its Show all brings them back until you clear the set, for this view only (the saved display preferences are not changed). The photo detail's set header counts blink frames and labels each one.

A filter-scoped cull follows the same filter rules as the gallery, Photo Type included. A view over 10 000 photos is refused rather than truncated, even for a dry run: narrow it (album, date, person…) and retry. Details: [API.md](API.md).

**Where you can write.** Without `viewer.export.allowed_target_dirs`, Facet writes only inside your scan directories. A subfolder of the photo tree (e.g. `_rejected`) works with no setup. For a folder elsewhere, add it to `viewer.export.allowed_target_dirs`. See [Configuration — Export and Cull Destinations](CONFIGURATION.md#export-and-cull-destinations). In Docker/Podman, paths resolve **inside the container** — see [Deployment — Container Path Semantics](DEPLOYMENT.md#container-path-semantics).

**"Access denied" on every action.** This is a deliberate refusal: the target folder is not allowed, or your edition session expired. Check the failed request's `detail` field in the browser's Network tab. A real filesystem problem looks different: partial success with a nonzero `errors` count, and the OS error in the server log.

### Delete

**Delete** in photo detail and on the selection bar sends files straight to the OS trash (recoverable, via `send2trash`). It is separate from Cull to folder and from the `/culling` darkroom. It uses the same `viewer.cull.allow_trash` flag.

- **The library entry goes at once.** Unlike Cull to folder, the photo's row is removed as soon as its file is trashed; no `--cleanup-missing-photos` needed. A companion RAW pulled in that was scanned as its own photo goes too.
- **Explicit selection only.** Up to 10000 paths; "select all in view" is disabled.
- **Scope.** The named file only by default. **Include companion RAW and sidecars** (`include_companions`) and **Include sequence siblings** (`include_sequence_siblings`) widen it, as in Cull to folder. Both default off.
- **Bracket base exposures are protected.** A bracket's base frame (`sequence_ev_offset = 0`) is refused (`refused_bracket_lead`) unless you include siblings; then the whole bracket goes together. A deleted panorama lead promotes a surviving sibling.
- **Partial results.** Each path is reported separately. A refused bracket lead does not stop the rest. A file whose trash attempt failed (`errors`) keeps its row.
- **Files already missing from disk.** **Also remove library entries whose file is already missing from disk** (on by default) removes those rows too, reported as `removed_missing`. Unchecked, they come back in `skipped` with their rows kept. A path outside the scan directories, or in a missing or empty folder (an offline volume), always stays in `skipped`. Use `--cleanup-missing-photos` to hide every missing photo in the library, or add `--purge` to remove their rows.

Response fields and status codes: [API.md](API.md).

### Display Options

- **Layout Mode** — **Grid** (uniform cards), **Mosaic** (justified aspect-ratio rows), or **List** (metadata rows), at every screen width.
- **Thumbnail Size** — card/row height slider (120–400px, saved in localStorage); the thumbnails resize while you move it
- **Hide Details** — hide metadata on cards (grid mode only)
- **Thumbnail shape** — square crop (the default) or the photo's original ratio for the detail-less tiles; greyed while Mosaic is active, which already keeps the ratio, or while details are shown.
- **Tooltip** — how photo details appear: **Side panel** (default), **Hover**, **Click** or **Off**.
  - The side panel shows full details beside the photos, laid out like photo detail. Under **Panel activation**, choose **Hover**, **Click**, or **Hover or click** (default). Choose a click-enabled option for touch screens; the click applies only in Select mode, outside it a tap opens the photo. The panel opens on the first photo you hover, click or move the keyboard cursor to, so until then the grid keeps the full width. It keeps the last photo when the cursor leaves the grid.
  - In Select mode, clicking a photo holds the panel on it until you press **Deselect** (which also deselects the photo and closes the panel). **Escape** does the same and clears the selection. When its photo leaves the results (a re-sort or a filter), the panel stays open, empty until the next photo enters it. Outside Select mode a click opens the photo and does not move the panel.
  - A **Why this score?** icon button at the end of the panel's AI score line opens the score explainer (the critique dialog) for the photo the panel holds.
  - The panel needs a viewport at least 1280px wide. There, with a mouse or a trackpad, the details and the filters are two panels: opening or closing one does not change the other. Drag the inner edge of a panel, or focus it and use Left/Right, Home and End, to resize it. Double-click it for the default width. The browser remembers the width; a small window makes the panels narrower so the photos keep their room. On a touch device both share one drawer on the right, and opening the filters hides the details. Where the panel cannot dock, a saved **Side panel** setting shows its details in the floating bubble instead, and **Escape** closes it.
  - **Hover** and **Click** show a short bubble: category, aggregate and rank, aesthetic, composition, sharpness, exposure, and the capture settings. Long lists of tags or people wrap inside the bubble. The **Click** bubble appears only in Select mode; on phones, where tooltips are off while selecting, it is unavailable, so use Hover or Panel there.
  - Below 768px, **Hover** is disabled unless already selected; resizing preserves the saved trigger. **Hover** is disabled on touch devices as well, here and under **Panel activation**, since a tap cannot hover. Under **Panel activation**, the click part of **Click** and **Hover or click** applies only in Select mode.
- **Filters position / Photo details position** — the side of the window each panel opens on: **Right** (default) or **Left**. With both on one side, the filters are at the window's edge and the details next to the photos. On the left, the details keep their room until `I` closes them, so the photos never move under the pointer: it is empty before the first photo, and still shows the last one after **Deselect** or **Escape**. Closed with `I`, they come back with `I`, with another side or **Tooltip** choice, after a reload, or after a visit to another page of the main menu. Offered where the two are separate panels, for the details only while **Tooltip** is **Side panel**; saved per browser.
- **Customize card buttons** — reorder and show/hide the buttons on a card's hover row. Nine actions are available: find similar, why-this-score, write metadata, assign a face, open the duplicate group, burst group, bracket/panorama set or photo stack, and open the photo page. Group buttons appear only on photos in such a group. Duplicate-group and photo-stack buttons are on by default; the others are opt-in. Saved per browser.
- **Hide Blinks** — hide photos with detected blinks
- **Blinks Only / Duplicates Only** — show only blinked photos, or every member of each duplicate group. The hide toggles are suspended for that view.
- **Show Rejected Only** — list only your rejected photos. Process them with select-all and **Cull to folder**, or with **Trash all rejects (to OS trash)** in Culling. Both cap filter scope at 10,000 photos; narrow by date or album for more, and turn off the group-hiding filters to include every rejected frame. Disabled while a review status is selected.
- **Best of Burst** — show only the top-scored photo of each burst, or the photos you kept when you culled it. When the photo shown is rejected, another one of the burst or of the duplicates takes its place, unless all are rejected: at once in Culling, otherwise at the next burst or duplicate detection. With user accounts, a photo that somebody kept holds this place even when you reject it (your gallery may then show none of the group), and that detection does not look at rejections. If the top-scored photo is a hidden duplicate, the visible copy takes its place when it is in the same burst. A bracket's base exposure and a panorama's middle frame stay visible too, also with **Hide Duplicates** on.
- **Best of bracket** — show only each bracket's base exposure. **On by default.** Independent of Best of Burst, because a bracket's burst lead is not always its base exposure.
- **Best of panorama** — show only the middle frame of each panorama or HDR-panorama set. **On by default.**
- **Infinite Scroll** — photos load as you scroll
- **Fast Scrolling (virtualized)** — renders only rows near the viewport, so deep scrolling stays fast. On by default. Turn it off in the **Display** popover if you hit layout issues. Grid mode with details shown always renders fully. Saved in localStorage (`facet_virtual_scroll`).

### Similar Photos

Click **Similar** on a photo and choose a mode:

- **Visual** (default) — pHash similarity (30%) + CLIP/SigLIP similarity (70%). When two photos share only one of the two signals, it counts at full weight; photos sharing neither are never listed. All matches above the threshold are returned, page by page. If the photo has neither signal, rescan it with `--force` (a plain `python facet.py <dir>` skips processed files).
- **Color** — histogram intersection (70%) + saturation distance (10%) + luminance distance (10%) + monochrome bonus (10%). Pre-filters by monochrome flag and saturation range.
- **Person** — photos with the same person(s), by `person_id` when available, otherwise face embedding similarity.

The **similarity threshold slider** (0–90%) sets how strict matching is (not in person mode). Results scroll infinitely.

### Filter Chips

Active filters appear as removable chips with counts at the top of the gallery.

### Manual Tags

Manual tags are tags you type yourself, kept next to the AI tags. They are stored apart (`photo_manual_tags`, not the photo's `tags` column), so rescans and retags never wipe them.

- **Where they show.** Photo detail distinguishes manual tags from AI tags. Gallery cards with details and photo tooltips include both kinds in their tag navigation, without duplicate labels.
- **Who can edit.** Edition users. On an install without `viewer.edition_password` they are read-only. AI tags cannot be removed.
- **Bulk editing.** Select photos and use **Edit tags** (**Actions → Edit metadata** on the selection bar, the mobile Actions sheet, or the context menu). Add/Remove changes one tag; Replace takes one tag per line; Clear removes every manual tag. Preview shows the captured targets and known mixed values before Apply, including whole-view selections. Add skips photos already holding 50 manual tags; an invalid Replace is refused before that request writes anything. The API's `count` reports changed tag rows, not photos. AI tags are preserved. Each request is atomic, but a multi-request batch is not; an uncertain Replace/Clear result requires inspection before another attempt.
- **Format.** Tags are trimmed, lowercased and whitespace-collapsed (NFC). Max 64 characters, max 50 per photo. Empty tags, commas and control characters are rejected. A tag equal to one of the photo's AI tags is not stored.
- **Search and filters see them.** The tag filter, text search, semantic search (`/api/search`, except the caption-only text scope), the tag dropdown, statistics and sidecar/embed/Lightroom exports all use AI + manual tags. Text search matches a manual tag as a whole phrase.
- **Exceptions.** Capsules count AI tags only. Manual tags never affect scores, categories or narrative moments.
- **Hidden from share links.** Share-link viewers never see them. A shared smart album still applies the owner's saved filter.
- **Shared by all users.** In multi-user mode any edition user can remove a tag another added.
- **Not undoable.** [Undo](#undo) does not cover them. A removed tag can return from a sidecar; see [Conflict rules](INTEROP.md#conflict-rules).
- **Imported tags.** `--import-sidecars` stores unknown sidecar keywords (not AI tags, not person names) as manual tags with source `xmp`.
- **Tied to the file path.** Moving or renaming a file loses its manual tags.

#### Album tags

A manual tag can say **what the photo shows** (`boat`, `sunset`) or **how your photos are organised**: the event, a part of it, who took it (`club/fair/opening`, `photographer[lee]`). Mark the second kind as an **album tag**, and Facet offers it where you look for photos instead of listing it with the photo's content.

- **Marking.** Select photos, open **Edit tags**, type the tag, tick **Album tag** and choose **Add**; the preview says what will change. **Change only the mark** marks or unmarks a tag without adding it to the selected photos: to undo a mark, type the tag, clear the box and choose it. The mark belongs to the tag, not to the photo: it applies to the whole library, for every user. A name that is also an AI tag cannot be marked. The tag filter, search, sidecars and exports treat an album tag like any manual tag.
- **Photo page.** The photo's tag list, the gallery cards and the hover card leave album tags out. **Edit tags** still lists and removes them.
- **Set and Photographer.** Inside an album, the sidebar's **Content** panel offers two more lists, built from the album tags its photos carry. **Set** has the last level of each tag, for example *opening (100)*, *stalls (400)*, *concert (500)*. **Photographer** has the names written as `photographer[<name>]`. The two combine: *opening* and *lee* shows the photos lee took of the opening. The counts follow the other filters, but not the choice made in the other of these two lists. A list with a single entry is not shown, unless it is filtering. The lists are not shown during a semantic search.
- **Not saved.** Set and Photographer are a view inside the album. They are not saved in a smart album's rules, and opening an album starts without them.
- **Tag list.** The **Tag** filter shows album tags in a group of their own, so they do not take places from the other tags.
- **Naming.** `/` separates levels (`group/event/part`). A tag that has deeper levels in the album, such as the event itself, is not offered as a set, nor is a level under a photographer (`photographer[kim]/phone`).
- **Renaming.** An album tag renamed in the keyword manager stays an album tag. Merged into a name that already exists, it takes that name's kind.

## Panoramas and exposure brackets

A panorama's frames are meant to be stitched and a bracket's to be merged; they are not competing takes. Burst detection alone would group them and hide all but one, so Facet detects these sets separately.

**In the gallery.** `Best of bracket` and `Best of panorama` (both on by default) show one frame per set: a bracket's base exposure, a panorama's middle frame. That frame carries a small icon next to the star and heart: plain sweep, HDR sweep or exposure bracket. The icon appears only while the toggle is hiding the rest of the set.

**In culling.** The granularity menu offers `Exposure brackets`, `Panoramas` and `HDR panoramas` as their own feeds, never merged into `All`. Every frame starts kept, and confirming a set records no comparison pairs, so the ranker is not trained on how a set was shot.

**Correcting a set.** Detection gets about 4% of sets wrong. Corrections are sticky: they survive every later detection run. Both need edition mode, at least two frames, and can be undone from the snackbar.

- **False positive** (not a panorama, or plain vs HDR): use the correction menu on the group's action bar in culling.
- **Missed panorama**: select its frames in the gallery and choose *Actions* → *Mark as a set* → *Mark as one panorama*.

**Marking a missed bracket.** For an exposure ladder detected as an ordinary burst:

- In the darkroom, a plain burst group (no frame already in a bracket or panorama) offers *Mark as bracket*.
- In the gallery selection bar, open *Actions* → *Mark as a set* → *Mark as one bracket*.
- The frames must form a real ladder: at least 2 frames, each with exposure data (f-stop, shutter speed, ISO) and a capture date, and no two at the same exposure value. Otherwise the mark is refused with a message and nothing is saved.
- Marking frames that overlap an existing marked bracket extends it. The combined set must still be a valid ladder.
- The darkroom feed hides rejected frames, so a darkroom mark never includes a rejected rung.
- A `bracket` group offers *Drop the correction* instead.
- If a marked frame disappears or loses its exposure or date data, the whole set waits until every member qualifies again.
- **Marking wins over panorama detection**: a detected panorama containing marked frames is dropped on the next run.

**Corrections apply on the next detection run.** A correction is saved at once and shown as pending: a clock badge on the gallery tile, a *Correction pending* chip in culling. The culling page shows a banner with a **Re-run detection** button. The toolbar's *Panorama corrections* filter (edition only, in Review) lists pending corrections library-wide. *Drop the correction* removes one later.

If a status check fails, Culling retries it. After three consecutive failed checks, or if the server cannot confirm the result of this run, the reminder stays visible. Detection may still be running.

**Tuning it.** The Panoramas tab under Compare holds the calibrated thresholds: minimum frames, minimum sweep, longest gap and HDR exposure spread. Saving them changes nothing until you re-run detection (the button is beside Save). See [CONFIGURATION.md](CONFIGURATION.md#panorama-detection).

## Person Management

> Browsing persons is open to all viewers; renaming, merging, avatar changes and face assignment require `[Edition]`.

### Person Filter

The dropdown lists persons with face thumbnails. Click one to filter the gallery.

### Person Gallery

Click a person's name to see all their photos at `/person/<id>`. On the Manage Persons page, double-clicking a person card (named, unnamed in Needs naming, or ignored) opens the gallery on that person's photos; double-clicks on the name field, checkbox and buttons are left to them.

**Naming from the gallery.** When the gallery is filtered by a person (`?person_id=95`), that person's chip in the active-filter row shows their face and name, or **Unnamed**, outlined as a nudge (on phones the face alone, with the name as its tooltip); its × (**Remove from filter**) takes the person out of the filter. For edition users, two buttons sit before the ×. **Rename** (the pencil) renames the person in place: the name field reads "Who is this? Type or pick a name" for an unnamed person and "Rename or merge into…" for a named one, its suggestions show each person's face, name and photo count, and **Save** or **Cancel** closes it (Escape cancels too). The name is always saved first (`POST /api/persons/{id}/rename`); when other groups already carry it (case and spaces ignored, whether or not they are among the suggestions), the chip then offers the same merge as the Manage Persons page (see **Rename** below), and after a merge the gallery switches to the person kept. **More** (⋮) opens the person menu: **See all photos of {name}**, **Find more faces of {name}** and **Ignore** (**Restore** for an ignored person). When the gallery's hide toggles keep some of the person's photos out of view, the gallery notices give the hidden count, broken down into burst, blink, duplicate, bracket and panorama photos, so you know to show them before naming.

### Manage Persons Page

In edition mode the page has four tabs: **Named (N)**, **Needs naming (N)**, **Review matches** and **Unassigned**. It opens on **Named** unless the link specifies another tab. **Needs naming** lists the unnamed clusters, each with a name field; **Named** holds the named persons, with ignored ones in a collapsible **Ignored** section at its bottom. Read-only users see only the named grid. Name suggestions, here as on the gallery's person chip and the photo's face menu, show each person's face, name and photo count. On **Needs naming** the sort menu offers **Face count** and **Newest**. When nobody is left to name, the tab reads "Everyone is named. New faces that need a name will appear here."

**Review matches** and **Unassigned** show each face as a square tile. Faces are grouped in one panel per suggested person, headed with that person's photo, name and face count; on **Review matches** the faces with **No suggested person** come last. Click a tile to select it; a tile with no person yet opens the person chooser instead. A tile shows its similarity to the suggested person, and a warning icon when its face cannot be compared. Each tile's ⋮ menu holds **Open photo in new tab**, the other suggested people when there are several, **Choose person**, **Not** *name* and **Skip for now**. **Select all** in a group's header selects every face in that group. While faces are selected, a bar at the bottom of the screen shows the count, **Clear** and **Review N assignments**, which opens the confirmation. Scrolling to the end of the list loads the next page; after a failed read, **Retry** resumes from that page.

Open it from the header button or `/persons`:

| Action | How To |
|--------|--------|
| **Merge** | Select source person, click target, confirm |
| **Delete** | **Delete** in the person card's ⋮ menu |
| **Rename** | **Rename** in the person card's ⋮ menu edits the name in place. When other groups already carry the name (case and surrounding spaces ignored), a confirm shows a tile per person (face, name, face count), all selected, with the person that will be kept marked: the largest of the selected, which keeps its spelling. Deselect a namesake, or cancel, to keep it apart. A merge cannot be undone |
| **Split** | **Split** in the person card's ⋮ menu: select a subset of the person's faces and split them into a new person |
| **Find more faces** | **Find more faces** in a person card's ⋮ menu, or **Find more faces of {name}** in a person menu, lists faces that look like that person, best match first, scored against the person's centroid (`GET /api/person/{id}/possible_faces`). Under **Whose faces to include**, three chips each show their count: **Ungrouped** and **Unnamed groups**, on by default, and **Named people**, off. A face that belongs to a named person carries a **from {name}** badge, and ticking one shows a warning that adding moves it to this person. Above the faces, **Groups that look alike** lists other clusters whose centroid looks like this person's (the unnamed ones, plus the named ones while **Named people** is on); each shows its picture, its name or **Unnamed group**, its face count and **{percent}% alike**, with **Merge all** to fold the whole group into this person. Merging a named group asks first, and a merge cannot be undone. Each face is badged **Strong** (50 % alike or more) or **Possible**, with its percentage, and **How close a match** sets the threshold: a signal-bars button showing `≥NN%` that opens the level menu, with five levels, **Very strict** 60 %, **Strict** 50 %, **Normal** 35 % (the default), **Loose** 25 % and **Very loose** 20 %. When no face qualifies, the dialog reads "No faces look like {name} (closest: N%)." and offers **Try Loose** or **Include named people**. When a search would compare too many faces, it searches ungrouped faces only; if that is still too many, it asks for a **Year** to search in. **Select all strong**, Shift-click for a range and Space on a focused face speed up ticking, and the Add button shows how many are ticked. Adding recomputes the centroid, so the next round is ranked against what you just confirmed; faces you leave unticked are not offered again while the dialog is open |
| **Ignore** | Ignore a cluster (staff, strangers): **Ignore** in a card's ⋮ menu, also on Needs naming cards. Ignored persons leave the persons list, Needs naming, filters, merge suggestions and Find more, and are listed in the collapsible **Ignored** section at the bottom of the **Named** tab, with **Restore** (`GET /api/persons?hidden_only=true`). It uses the same `is_hidden` flag as before. Ignoring applies at once and shows a notification with **Undo** for 10 seconds, here and in every person menu. |

### Faces on the photo

In the photo view, a box shows around each detected face while the pointer is over the photo, and hovering a face shows its name (red box: not named yet). Boxes follow zoom and pan, and dragging or double-clicking on a face still pans or zooms. An unnamed face's box is also dashed, so it does not rely on colour, and every box has a dark outline to stay visible on any background. Unless the boxes are **Off**, Tab moves between faces from the keyboard, each announced by its name (or as an unknown face), and Enter or Space opens its menu. On a touch screen a tap opens a face's menu only while the boxes are shown (the boxes are set to **Always**, or, unless they are **Off**, the face belongs to the person the gallery is filtered to); otherwise a tap on the photo does nothing to the face. In edition mode, clicking a face opens a menu: **Change person…** (or **Name this face…**) to pick an existing person or type a new name, **Find more faces of …** for that person (see Find more faces above), and **Not …** to take that one face off that person (`POST /api/face/{id}/unassign`); the person's other faces in the photo stay theirs. Faces whose stored dimensions cannot be trusted are not drawn. The boxes come from `GET /api/photo/faces`, which returns each face's `box` normalised to the frame. Any face that belongs to a person, named or not, also offers **See all photos of …** (or **See all photos of this group**), which opens the gallery filtered to that person; this one works in read-only mode too. A toolbar button cycles the face boxes through three states, remembered per browser: **Off** (no boxes, and faces cannot be clicked or focused), **On hover** (the default, as described above) and **Always** (every box and name stays shown). When the gallery is filtered to a person, that person's faces stay boxed with a thicker line, unless the boxes are **Off**. **Use as …'s picture** makes the clicked face the person's card picture; a person that gains faces without having a picture gets its most confident one automatically. In the gallery, each selected person has a colored chip border and matching face outlines on thumbnails. **Display → Show person face outlines** hides or restores these outlines without changing filters; the preference is remembered in this browser. In the right panel's **Persons** list, clicking a person's avatar opens the same menu as clicking that face's box, even when the boxes are **Off**; **See all photos of …** in that menu opens the gallery.

For an advertisement or a false detection, open the face box menu and choose **Ignore this detection**. Only that detection is removed from face overlays, people and recognition matching; the photo and its quality scores are unchanged. **Undo** is available for 10 seconds. The correction survives extraction while the original image and recognition model match. A replacement image or an unverified relink is not suppressed. Ignoring a person group remains a separate action.

Refreshing a viewer database that contains active detection corrections requires the original photos to be mounted; configured path mappings are respected. If originals are offline, refresh is refused before changing the destination database.

### Mark a missed face

In edition mode, open a photo and choose **Mark a missing face**, even when no faces were detected. Draw a rectangle (or type its coordinates), pick an existing person or enter a new name, then **Save**. Cancel saves nothing.

Saving, editing or removing a manual face updates the photo’s face boxes and people without reopening the photo.

- Use the same editor to adjust, reassign or remove a manual mark.
- Manual marks stay linked to their person through rescans and viewer synchronization. They do not train recognition or change face-quality scores.
- The editor works from the original image, so RAW and rotated photos line up. Without the original you can list and remove marks, but not draw.
- A mark that cannot be verified shows as **Needs review**. Marks from earlier preview builds need one review: open the original, edit and save the mark.
- A replaced picture flags its marks. A subtle retouch or small re-crop of the same size may go unnoticed. Metadata writes, remounts and other hosts keep marks current.
- The editor reuses one decoded frame of up to 128 MiB; larger frames may need another decode. The limit is fixed.
- Deleted marks stay deleted during later synchronization.
- Changes live in the library database; originals and sidecars are not touched.

> **Warning:** a forced viewer database rebuild replaces viewer-only edits, manual marks included, with the source database. Export or back them up first. Incremental synchronization keeps manual marks and most other edits, but takes people (names, merges, hidden people) and captions from the source ([details](COMMANDS.md#database-maintenance)).

The legacy `viewer.performance.face_cache_size` setting is ignored and can be removed.

**Objects.** The same editor can mark an object instead: choose **Object**, draw the box, type a label (for example "birthday cake") and save. Objects show as blue labelled boxes on the photo, the gallery search finds them by label, and assistants can read them (`GET /api/photo/objects`, or the `objects` field of the `get_photo` tool) to know which region is meant. Marks are always drawn by you, never detected automatically: they tell an assistant where to act, for example a box labelled "remove" on one of three bottles in a shot. An object is never a face: it does not touch detection, clustering, people or face scores. If the face and object overlays fail to load, each has its own labeled retry button on the photo. Retrying one does not reload the other; the face retry is hidden when face boxes are **Off**.

## Photo annotations

A plugin can store labels for what is in a photo, for example the stars and planets a plate solver found. When the open photo has some, the photo page can draw them over the picture.

- **Turning them on.** A label button appears in the photo page's toolbar (in the **More** menu on a phone). It shows or hides the overlay. This browser remembers the choice for every annotated photo. The overlay starts hidden.
- **What you see.** Points get a small ring, regions a circle, figures their lines. Each group has its own label colour. The drawing follows zoom and pan. Point at a marker, or tap it on a touch screen, to read its group, score and values. With the keyboard, Tab goes to one marker; from there Left and Right walk every marker across the picture, Up and Down from top to bottom, and Home and End go to the first and the last. The arrow keys step through photos again once you leave the markers. When two labels would overlap, only the one with the higher score is written; the other appears when you point at its marker or move to it with the arrow keys. Annotations made for a picture of another shape are not drawn, and the details panel says so.
- **Filters.** While the overlay is on, the details panel has one block per plugin: a checkbox per group, a slider for the lowest score to show, and a slider for each value the plugin offers (for example the faintest magnitude). An item without that value stays visible. **Show scores** adds the score to every label. **Show members** also shows the parts of a figure, such as the stars of a constellation, which are hidden while the figure itself shows.
- **Defaults.** Each plugin sets the starting values. Your changes apply at once, are remembered per plugin by this browser. The reset button also clears what this browser stored and returns to the plugin's values.

How a plugin stores annotations: [plugins/examples/README.md](../plugins/examples/README.md#photo-annotations).

## Scan Trigger

Start a scan from the browser. The Scan button appears when **both** hold:

- `viewer.features.show_scan_button` is `true` (it ships **`false`**).
- You have scan access: the `superadmin` role in multi-user mode, or an edition session on a single-user install with a non-empty `viewer.edition_password`.

On an open single-user install (empty `viewer.edition_password`, the default), nobody can scan from the browser. Exception: under `viewer.trusted_local_editing`, a trusted-local browser session, or a local assistant with a Full-editing token, can scan without `show_scan_button` or an edition password.

The empty gallery offers **Scan photos to get started**. When this page cannot start a scan, a single-user install shows the command to run instead, for Docker and for an install without it, and a button to unlock editing if that is all that is missing. **Scan for new photos** is also available in the global navigation area at every width. Both open the scan launcher. An empty gallery opened while a scan the viewer started is running (from another tab, or from the macOS app's menu bar) opens it by itself, showing that scan (one run with `facet.py` in a terminal is not shown):

- Pick a folder from the list (its name first, its full path below) and start the scan. When only one folder is configured it is already selected.
- While it runs, the dialog shows the three stages of a scan (**Find**, **Analyze**, **Organize**), what the current step is doing in plain words ("Finding the main subject"), how many photos the scan holds and how many are done, and roughly how long the analysis has left (the Organize stage has no estimate). Above the steps, the photos the scan has added to the library fill a small panel as they arrive, newest first, so a long first scan shows your library taking shape (a rescan of photos already in the library leaves it empty); it steps aside while the technical log is open and holds still when the system asks for reduced motion. The raw output lines are folded under **Technical log**, which keeps the newest line in view and opens by itself when a scan fails.
- **Run in background** closes the dialog without stopping the scan; **Stop scan** stops it.
- The gallery refreshes when the scan ends, and a message says how many new photos were added.
- The scan runs `facet.py` in the background; one scan at a time.
- The directory list combines each user's `directories`, shared directories, `path_mapping` targets and `viewer.scan_directories`. Seed `viewer.scan_directories` (e.g. `/data/photos`) so single-user and Docker installs have a target.

No GPU is required — see [Which profile fits my hardware?](INSTALLATION.md#which-profile-fits-my-hardware) and [No graphics card](INSTALLATION.md#no-graphics-card). The scan runs on the viewer's machine, so it is fastest when that machine has a GPU.

To rescore existing photos without scanning new files, use `POST /api/scan/recompute` (edition only) — see [Category Priority & Scoring Contexts](#category-priority--scoring-contexts).

## Semantic Search

Type a query like "sunset over mountains" and get matching photos. Ranking adds CLIP/SigLIP embedding similarity and FTS5 BM25 text matching (captions, tags, file name, camera and lens). The best text match counts as much as a fixed amount of similarity, set for each model, so a photo that very clearly shows the subject can come before one that only has the word in its file name. When a word of the search looks like a file name, a camera or lens model or a date (`IMG_0412`, `85mm`, `2024`), every text match comes before the picture matches. An exact manual tag always comes first.

- **Requirements.** Photos need stored `clip_embedding` data (computed during scoring). Run `database.py --rebuild-fts` to enable the caption/tag text part.
- **Model.** Uses the active VRAM profile's embedding model (SigLIP 2 for 12gb/16gb/24gb, CLIP ViT-L-14 for legacy/8gb), or whichever of `models.clip`/`clip_legacy` matches the stored embeddings (see [CONFIGURATION.md](CONFIGURATION.md)).
- **Speed.** Installing sqlite-vec speeds up search; otherwise Facet keeps an in-memory matrix. The first query on a large library can take several seconds.
- **Threshold.** The match threshold defaults to `models.clip.search_threshold_percent` (`5%`) or `models.clip_legacy.search_threshold_percent` (15%), separate from `tag_threshold_percent`. The gallery slider spans 0–50%; `/api/config`'s `search_threshold_default` sets its start. Even `0%` rejects negative similarity. The 5% SigLIP default favours recall — see `clip.search_threshold_percent` in [CONFIGURATION.md](CONFIGURATION.md).
- **Text only.** `scope=text` restricts the query to literal FTS5 matches in OCR/caption text.
- **Works with every gallery filter**, including the hide toggles. With the defaults, hidden burst, duplicate, bracket and panorama members, blinks and rejects stay hidden.
- **No result cap.** The gallery pages results and shows the true total.
- **Relevance sort.** With a query active, the sort defaults to **Relevance** (best match first). Clearing the query restores the default sort.
- **Selection.** Select all covers only the loaded photos; whole-view scope is not available here.
- Controlled by `viewer.features.show_semantic_search` (default: `true`).

Results report `similarity` (the ranking score: it orders one result list, can be above 1 and is not comparable between searches or models) and `embedding_similarity` (the closeness of the picture to the search from 0 to 1, the raw cosine tested against the threshold; absent on text-only hits). Gallery parameters `semantic_q`, `semantic_threshold` and `sort=relevance` are documented in [API.md](API.md).

## Albums

Organize photos into named albums at `/albums`. Controlled by `viewer.features.show_albums` (default: `true`).

A failed album list or client-picks read shows an error and Retry; an empty result and a filter with no matches are shown separately. Create, edit and delete failures are reported without discarding your input.

### Manual Albums

Create albums and add photos from the gallery with multi-select. Albums support:
- Name and description
- Custom cover photo
- Custom ordering
- Browse album contents at `/album/:albumId`

The album menus in Scenes and Culling list all your manual albums, most recently updated first. Smart albums stay out of these menus.

### Smart Albums

Save a filter combination (camera, tag, person, dates, score thresholds…) as a smart album. It updates as new photos match. The filters are stored as JSON in `smart_filter_json`.

Filtering an open album changes the working view only. Its rules disclosure distinguishes manual membership, saved smart criteria and temporary refinements. Preview and Save explicitly update supported smart rules; Reset restores saved rules without changing membership. Unsupported criteria are refused rather than silently omitted. Save checks the current server rules first, but is not a server-side compare-and-swap. Read-only viewers can refine and reset the view without saving rules.

### Scoring Context

An album can carry a scoring context that decides which category wins for its photos, independent of the global priority — see [Scoring Contexts](CONFIGURATION.md#scoring-contexts). Set it from the album's dialog (edition mode).

- Setting it stamps the context onto the album's **current** members. A photo with its own manual override is left alone.
- A smart album's members come from its saved filter, ignoring the gallery's hide toggles, so the count can exceed what the album view shows.
- Photos added to a manual album later inherit the context. New matches of a smart album do not; set the context again.
- **Clear context** (not the same as choosing `default`) removes the stamp. A photo still in another album with a context gets that context instead.
- Facet can suggest a context from the album's dominant narrative moment (via each context's `suggest_from_moments`). It writes nothing until you confirm.
- Run a recompute (`POST /api/scan/recompute`) for the new context to change stored categories. Closing the dialog stops its progress checks, not the recompute running on the server.

Endpoints and response counts: [API.md](API.md#albums).

### Portfolio Export

Turn a manual album into a self-contained static HTML gallery. With `viewer.features.show_portfolio_export` on (default `true`) and edition unlocked, each manual album card has **Export portfolio**. Choose a title, target folder and whether to include captions.

- The output holds `index.html` (a thumbnail grid with a built-in lightbox, no external or CDN references, works offline), an `assets/` folder of sequentially named JPEGs (no library paths leaked) and a `manifest.json`.
- Each photo uses the original, downscaled to `portfolio.max_edge`, or the stored 640px thumbnail if the original is unreachable.
- The target folder must be in the export allow-list (`viewer.export.allowed_target_dirs` plus scan directories, see [Configuration — Export and Cull Destinations](CONFIGURATION.md#export-and-cull-destinations)).
- Albums over `portfolio.max_photos` (default 500) are refused.
- Re-exporting rewrites only the export's own files.

See [Portfolio Export configuration](CONFIGURATION.md#portfolio-export). Endpoint: `POST /api/albums/{album_id}/export-portfolio`.

### Photo Sharing

Share albums through tokenized links. Viewing a shared album needs no login. If the browser refuses to copy a link, the dialog reports the failure and leaves the link visible for manual copying.

| Action | How To |
|--------|--------|
| **Share** | Open album, click "Share" button to generate a shareable link |
| **Revoke** | Click "Unshare" to invalidate the share token |
| **View** | Recipients open the link to browse the shared album at `/shared/album/:id` |

### Client Proofing

Let a client pick favorites from a delivery. With `viewer.features.show_proofing` on (default `false`), a share link can run in **proofing mode**: the client opens it, enters a PIN if set (`viewer.proofing.pin`), then **hearts** photos and leaves **comments**.

- If the browser blocks local storage, clients can still pick photos and leave comments. They may need to enter their name again after reloading.
- Client picks are stored apart (`album_client_picks`) and never touch your favorites or ratings, or train the ranker.
- Read the picks from an `[Edition]` dialog on the album card.
- Sessions last `viewer.proofing.session_minutes` (default 24h) and end when the album is unshared or proofing is turned off.

See [Configuration — Client Proofing](CONFIGURATION.md#client-proofing).

## AI Critique

Explains a photo's score as strengths, weaknesses and suggestions. Controlled by `viewer.features.show_critique` (default: `true`).

### Rule-Based Critique

Available on every VRAM profile. Facet recomputes the score from the photo's stored metrics and the current configuration, and shows the calculation.

- **Category** is the one the current formula assigns (honouring a category override and scoring context). It can differ from the stored category until the next `--recompute-average`.
- **Breakdown rows** show each 0–10 input the scorer weights (higher is better, so noise and dynamic range read as quality), with weight and contribution.
- **Net adjustments and rounding** (bonus, blink multiplier, clipping, noise and oversaturation penalties, clamping) reconciles the rows with the **Current calculation** total, shown beside the **Stored score**.
- **Detected conditions** lists blink and a skin-tone cast.
- Sharpness, color and eye sharpness use the percentile snapshot from the last `--recompute-average`. A library that has only been scanned uses the scan's values.
- **Advisory rows**, shown only when computed: form and color harmony (symmetry, balance, edge-orientation entropy, fractal complexity, Matsuda color harmony; `--recompute-form`), distortion chips (motion blur, color cast, oversharpening…; `--recompute-distortions`) and a skin-tone note for portraits (`--recompute-skin-tone`). They explain the photo but do not change the aggregate.

If the calculation is unavailable, only the stored score is shown, with the fix:

| Reason | Fix |
|--------|-----|
| Outdated schema | `python database.py` |
| Normalization snapshot unavailable | Retry, then `python facet.py --recompute-average` |
| Invalid stored metrics | Rescan with `--force` |

The dialog also tells a photo that is *not scored yet* from one whose *stored score is unusable*.

### VLM Critique `[GPU]` `[12gb/16gb/24gb]`

Uses the configured VLM (Qwen3.5-2B or Qwen3.5-4B) for a context-aware critique. Needs the 12gb, 16gb or 24gb profile, `viewer.features.show_vlm_critique` set to `true` (the default) and an edition session to generate. Without edition, only a cached critique is shown and `vlm_available` is `false`. The dialog generates through `POST /api/critique/vlm` (edition only; concurrent requests for one photo share a single generation); `GET /api/critique` only reads what is cached and never generates, translates or writes.

- The prompt (`critique.vlm`) includes the score breakdown, stored and recalculated scores, detected conditions and EXIF.
- The reply reads **Observation / Assessment / Suggestions**. It is cached per photo (`photos.vlm_critique`). Opening the explainer only reads the cached text; an edition session generates it with **Generate AI commentary**, translates a stored critique into the target language with **Translate stored AI commentary** (stored then, and served as stored thereafter), and **Regenerate** recomputes it. Without an edition session you see the untranslated text unless a stored translation already exists.
- It runs on the stored thumbnail, so RAW files work.

**Visual "why this score" overlay.** With `viewer.features.show_saliency_overlay` on (default `true`), the critique dialog has **Show overlay**. It draws the BiRefNet saliency map as a heatmap (`GET /api/saliency_overlay`), plus face boxes and eye markers from stored landmarks (`GET /api/photo/face_markers`). Boxes are green for open eyes, amber for a blink. The heatmap is thumbnail-resolution, so it is approximate. The toggle hides on profiles that cannot produce a saliency mask.

## AI Captioning `[GPU]` `[12gb/16gb/24gb]` `[Edition]`

Get a natural-language caption for any photo. An edition session generates it on first request; it is then cached in the `caption` column. Edit captions in photo detail (edition mode). An open, read-only install never generates one. `POST /api/caption` generates (and translates) it; `GET /api/caption` only returns the stored caption or translation and never generates, translates or writes.

Bulk generation and translation from the CLI:

```bash
python facet.py --generate-captions      # Generate captions for all uncaptioned photos
python facet.py --translate-captions     # Translate captions to configured target language
```

Translation uses MarianMT on CPU (no GPU needed). Set the language with `translation.target_language` (default: `"fr"`). Supported: French, German, Spanish, Italian.

Controlled by `viewer.features.show_captions` (default: `true`). Without the 12gb/16gb/24gb profile or a remote `vlm_backend`, the Generate caption button is hidden and critiques stay rule-based.

## Memories ("On This Day")

See photos taken on today's date in earlier years. Memories opens a randomized full-screen slideshow.

Controlled by `viewer.features.show_memories` (default: `true`).

## Common workflows

- **Cull a vacation** — open Capsules and find the `journey` capsule for the trip. Each capsule can be saved as an album.
- **Review day by day** — open Timeline and drill into years → months → days. Click a day to open the gallery filtered to it.
- **Show what's hidden** — the gallery hides blinks and non-lead bursts and duplicates by default. When something is hidden, a "N photos hidden by current filters · Show all" notice appears at the bottom right.
- **Come back to your filters** — the header's photos icon returns to the gallery with the filters, sort and position you left. Double-tap it, or reset the filters, to start from defaults.

## Timeline View

Browse chronologically: years drill down to months, then to a calendar of days that fills the width and height left under the toolbar. Each tile shows a photo count and a cover photo. Click a day to open the gallery filtered to that date; sort there.

The five gallery hide toggles (`hide_blinks`, `hide_bursts`, `hide_duplicates`, `hide_brackets`, `hide_panoramas`) apply, defaulting to `viewer.defaults`, so tile counts match what the gallery shows. When something is hidden, a `visibility_off` button appears in the toolbar ("Some photos are hidden by your filters"); click it to clear all five. With a [folder](#folder-filter) open in the gallery, counts and photos are those of that folder.

**Toolbar.** The bar under the navigation holds, from the left: the breadcrumb and the photo count of the current scope, the **Photos** / **Calendar** toggle, **Jump to month** and the sort direction (Photos view), **Dates** for a capture-date range, the date-density toggle and, when a range is set, its chip. On small screens the top row keeps the breadcrumb, the count and the range chip, and the other controls move to a bar at the bottom of the screen: Jump to month, the sort direction, **Dates** (marked with a dot while a range is set), the date-density toggle and the **Photos** / **Calendar** toggle. The **Photos** / **Calendar** choice is remembered per browser.

**Date density.** A strip of bars above the photos counts them per year, month or day of the current scope. Click a bar to drill into it. To filter the capture dates to a range, drag across bars, or Shift+click the first and then the last bar; with the keyboard, the left and right arrows move between bars, Shift plus an arrow extends a range, Enter applies it and Escape cancels. Inside a year or a month, **Period** switches between months (days, inside a month) and ISO weeks; the `show_chart` button switches to a log scale. The `bar_chart` button in the toolbar hides the strip, remembered per browser. Below 1024 px wide the strip's controls sit above the bars, and the bars share the width instead of scrolling, with a label every few bars. On a touch screen, slide a finger along the bars to read each count above them and lift it to drill into the bar under it, or lift it off the bars to cancel; hold, then slide, to select a range, applied when you lift.

**Days.** Each day is a card of up to eight previews. From 1280 px wide days sit two side by side, three from 1536 px; a day with more than four previews takes the full width.

Open `/timeline`. Controlled by `viewer.features.show_timeline` (default: `true`).

## Map View

See photos on an interactive Leaflet map, clustered by zoom level, from their EXIF GPS coordinates. With a [folder](#folder-filter) open in the gallery, the map shows only its photos.

### Setup

Extract GPS coordinates from existing photos:

```bash
python facet.py --extract-gps    # Extract GPS lat/lng from EXIF into database
```

New photos get their coordinates during scoring.

Open `/map`. Controlled by `viewer.features.show_map` (default: `true`). The default OpenStreetMap background needs an internet connection, even in the installed app; a same-origin self-hosted source does not. With `viewer.map_tile_url` configured, a **Map source** button on the map switches between OpenStreetMap and your self-hosted tiles (the choice is stored per browser, and the same switch appears above the location dialog's map). OpenStreetMap plots the WGS-84 coordinates EXIF GPS carries exactly, which matters inside mainland China where commercial basemaps shift pins by the GCJ-02 datum. In dark mode the tiles are shown inverted, so the map matches the theme.

### Saved places and manual GPS

**Find photos without a location.** In the filters, open **Location** and enable **No geolocation**. It can be saved in a smart album. It turns off when you start a semantic/similar search or pick a map radius.

**Set one photo's location.** In edition mode, open **Add location** or **Edit location** on a photo. Search **Saved places**, choose a **Recent location**, drop a pin or type coordinates. **Save** applies it.

**Set many at once.** Select photos and choose **Set location** (selection bar, mobile actions or context menu).

- **Only photos missing a location** is on by default; turn it off to replace existing locations.
- **Preview location changes** shows how many will change or be skipped. If anything changes in between, preview again.
- Up to 1000 visible photos per batch, whole-view selections included.

**Saved places.** Pick a point and use **Save this place** with a name (e.g. "Work"), or bookmark a geotagged photo's point. Rename or delete from the list; that does not move photos already assigned. Each editor has a private list: up to 100 saved places and 20 recent points.

**Manual locations stick.** A location set in the viewer survives rescans and EXIF re-extraction, including a cleared one. **Use the file's location** drops the override and re-reads the file's GPS (or clears it if the file has none).

**Writing to files.** Saving never writes the image file. An explicit metadata export writes manual locations (and explicit clears) to the XMP sidecar: in the viewer or with `--export-sidecars`. Embedding (**Write metadata to file**, or `--embed-originals`) also writes EXIF GPS into supported originals. See [INTEROP](INTEROP.md).

### Online place search

Use **Address or business → Search online** to look up a place with Photon (OpenStreetMap data, © OpenStreetMap contributors). The query is sent only when you click **Search online** or press Enter. Choose a result to preview, then **Save**. Saved places and coordinates work offline.

- `viewer.place_search_url` (default `https://photon.komoot.io/api`) points to the provider. Use a self-hosted Photon, or `""` to disable lookup.
- The public demo has no availability guarantee. Use one viewer worker with it, since each worker has its own rate limit.
- Queries take 3–200 Unicode code points and return up to five results within five seconds, in a response of at most 64 KiB. Result labels are capped at 600 Unicode characters.
- A per-process cache holds 128 searches for 15 minutes. In multi-user mode each account sees only its own entries, but the 128-entry capacity and the provider throttle are shared across the process.
- Facet waits at least one second between provider calls and never sends two at once.
- Facet does not log queries. Configure your reverse proxy not to log query strings.

### Google Maps links and coordinates

The location dialog (one photo, or **Set location** for a selection or a whole album view) also takes points from Google Maps. Nothing is saved until you click **Save** (or preview and apply a batch), as with any other point.

- **Pick on Google Maps** opens Google Maps in a new tab at the current pin, else at the first geotagged photo of the selection, else at the map's centre. Find the spot there and copy it.
- **Open in OpenStreetMap** opens openstreetmap.org at the same point, with a marker on the coordinates — the fuller basemap inside mainland China, plotted on the same WGS-84 the GPS coordinates carry.
- **Google Maps link or coordinates**: paste, then press Enter or click **Go to point**. The pin moves to the point for you to check. Accepted:
  - the pair Google copies when you right-click the map, e.g. `32.6064, -116.3239` (a space instead of the comma works too);
  - degrees, minutes, seconds such as `32°36'23.0"N 116°19'26.0"W`;
  - a full Google Maps URL. The dropped pin (`!3d…!4d…`) wins over a `q=`, `query=`, `ll=` or `center=` value, which wins over the `@lat,lon` view centre;
  - a short link (`maps.app.goo.gl/…`, `goo.gl/maps/…`). The browser cannot open these, so the viewer follows the redirect (`POST /api/geo/resolve_maps_link`, edition only).
- The short-link lookup only requests `maps.app.goo.gl`, `goo.gl`, `maps.google.com`, `www.google.com` and `google.com` over HTTPS, at public addresses only, at most 5 redirects within 5 seconds, and never reads a page body. Any other host is refused without a request. Links are not logged.
- Facet uses no Google API, API key or Google map tiles: Google's terms do not allow its tiles inside another map, so the dialog's map is never Google's — it stays OpenStreetMap, or shows the operator's self-hosted tiles when `viewer.map_tile_url` is configured.

## Capsules

Themed slideshows grouped by theme, place, people and time. Open `/capsules` and click a capsule to play it.

### Capsule Types

Facet generates capsules from your library:

- **Journey** — trips detected via GPS clustering, with reverse-geocoded destination names ("Journey to Rome — March 2025")
- **Moments with [Person]** — best photos of each recognized person
- **Seasonal Palette** — photos grouped by season + year
- **Golden Collection** — top 1% by aggregate score
- **Color Story** — visually similar groups via CLIP embedding clustering
- **This Week, Years Ago** — "On This Day" extended to the Monday-to-Sunday calendar week
- **Location** — geotagged photo clusters with place names
- **Favorites** — favorited photos grouped by year and season
- **Dimension-based** — by camera, lens, category, composition pattern, focal length range, time of day, star rating, and combinations

Photos you have rejected never appear in a capsule: not as its cover, not in its slideshow and not in an album saved from it. In multi-user mode, each user's own rejections count.

### Slideshow

Click a capsule card to start a slideshow:
- **Themed transitions** — slide (journeys), zoom (portraits), kenburns (golden/seasonal), crossfade (default)
- **Auto-chaining** — when a capsule ends, a card previews the next one
- **Shuffle & resume** — photos are shuffled; your position is kept per capsule
- **Adaptive grouping** — portrait photos are shown side by side to fit the screen
- **Save as album** — keep any capsule as an album: a dialog asks for its name, filled with the title shown
- **Controls** — Space pauses and resumes, ← → go back or forward, F toggles fullscreen and Esc closes. Move the pointer to show the bottom bar: its slider sets 1–15 seconds per photo (a slide of side-by-side portraits lasts that long per photo). The browser remembers the duration for every slideshow, including the gallery's and shared albums'.

### Freshness

Capsules are rebuilt on a schedule (default: once a week, 168 hours, turning over on Monday) and when the viewer starts. **Regenerate** in the header refreshes them now. Open a capsule again to play its refreshed photos. Photos that were trashed, moved or marked missing never fill a capsule. Between two rebuilds the list's counts and covers follow what you can still open, and a capsule left with fewer photos than it needs is not listed.

### Reverse Geocoding

Location and journey capsules show place names (e.g., "Paris, France") using the offline `reverse_geocoder` package. No API calls; results are cached in the database.

Install: `pip install reverse_geocoder`

### Configuration

See [Configuration — Capsules](CONFIGURATION.md#capsules) for all settings.

## Folders View

Browse by directory at `/folders`.

- Breadcrumbs move up the tree.
- Each folder shows its highest-scoring photo as cover.
- Click a folder to open it, or a photo to open it in the gallery.
- Each folder card has a filter action that opens the gallery restricted to that folder.
- In multi-user mode, you see only your directories.

### Folder Filter

The filter sidebar's **Folder** section has **Choose folder…**, a picker that walks the tree. Applying it restricts the gallery to that folder **and its subfolders**. It shows as a chip, combines with other filters, survives a reload (`path_prefix` URL parameter) and saves into smart albums.

It narrows the photo grid, the type counts and the camera, lens, tag, person, composition pattern and colour lists of the sidebar, which then show what the folder holds. List numbers count all photos of the folder, before the hide toggles, as the library numbers do; type counts follow the hide toggles. A person is offered when you can see enough of their photos in the whole library (`min_photos_for_person`) and at least one is in the folder. The **Statistics**, **Timeline** and **Map** pages follow the folder too: a chip names it, and its cross shows the whole library again. The folder is back after a reload or the next visit to the gallery; to leave it for good, remove it there. The sidebar sliders stay library-wide.

## GPS Filter Dialog

Filter photos by location with a map picker:

- Click the location filter button to open the map.
- Click or drag to set a center point.
- Adjust the radius slider.
- Photos within the radius appear in the gallery.
- Requires GPS coordinates (run `--extract-gps` if photos have EXIF GPS data).

## Merge Suggestions

Find person clusters that may be the same person. Open `/merge-suggestions` or go through the Manage Persons page.

- **Similarity threshold slider** — lower shows more suggestions, higher fewer
- **Merge** — accept a suggestion
- **Batch merge** — merge several suggestions at once
- Dismissed suggestions are not proposed again
- CLI: `python facet.py --suggest-person-merges`

## Editor Export

Write ratings, favorites and rejects to XMP sidecars so darktable, Lightroom and other editors pick them up. Requires edition mode.

- **From the gallery** — select photos, then open **Actions → Export**.
- **From an album** — export the whole album as sidecars, or copy/symlink its files to a folder (same allow-list as [Cull to folder](#cull-to-folder)). Albums use their stored membership, smart albums included.
- **Write metadata to file** — in photo detail, embeds rating and keywords into the original (JPEG/HEIC/TIFF/PNG/DNG via exiftool) as well as writing the sidecar. Proprietary RAW files are never modified. Controlled by `viewer.features.show_embed_metadata` (default: `true`).
- **Lightroom** (edition mode) — **Download Lightroom manifest** saves `facet_manifest.json` for the dialog's selection, for the `facet.lrplugin` **Facet: Apply ratings and flags...** step. **Import Lightroom state…** reads the `facet_lightroom_state.json` from the plug-in's **Facet: Export Lightroom State to Facet...** menu (Lightroom wins for rating and pick/reject) and reports matched/unmatched/changed counts. No `--import-lightroom` run is needed. See [Lightroom Classic](INTEROP.md#lightroom-classic).

**Preview before writing.** Choose the export options, then **Preview export**. Expand the file entries to check destinations and metadata, then choose **Confirm export** to start the job. The preview itself writes no files. If the confirmation response is lost, check its receipt in the dialog before starting another export.

**Limits and progress.**

- Exports are capped at 10,000 photos, for selections, filtered views and albums alike. A larger set is refused before anything is written; narrow the filters and retry.
- Exports run in the background, with progress and written/unchanged/skipped/error counts. A sidecar that already holds everything is left as it is and counts as unchanged, with [one exception](INTEROP.md#what-travels); the preview marks it **Up to date**. **Stop after current file** cancels between files; completed sidecars stay.
- Only one library job runs at a time. While an export runs, scans, recomputes and automatic retraining wait or are refused, and an export is refused while one of them runs.
- Closing the dialog stops watching progress, not the export.
- Reopen Export to editor to see your 20 most recent exports. **Preview unfinished files** previews failed, skipped and unprocessed files. Review that preview and choose **Confirm export** to start a new job. A file interrupted mid-write may be written again.

## Download

Download photos from photo detail or the selection bar. The per-photo download menu lists the types available for that photo, including configured darktable profiles:

- **Original** (`original`) — the file as-is (JPG/HEIF), or a RAW converted to JPEG with the same rendering the viewer shows. A bracketed frame therefore downloads without exposure correction — see [CONFIGURATION.md](CONFIGURATION.md#bracketed-frames-render-uncorrected).
- **darktable** (`darktable`) — the companion RAW converted with a named darktable profile. Falls back to the original if there is no companion RAW.
- **RAW** (`raw`) — the companion RAW file as-is. Not available in shared albums.

A newly added RAW companion can take up to five minutes to appear in this menu, and in the photo page's JPG | RAW switch.

Downloading several selected photos — in the gallery or a shared album — shows a notification with the running count, a progress bar and **Cancel**, then a message once the last file is saved. A photo that fails (a darktable render error, a file gone from disk) is skipped and counted, and the rest still download. A lost connection or session, or three failures in a row (a revoked shared link, a server that is down), stops the batch instead. The final message waits for an **Undo** offer still on screen rather than replacing it.

**Saliency-aware social crop.** With `viewer.features.show_social_export` on (default `true`) and edition unlocked, the photo detail download bar has a **Social crop** menu. It lists `social_export.presets` (square 1:1, portrait 4:5, story 9:16 by default). Choosing one downloads a full-resolution JPEG cropped to that aspect and centered on the subject. The subject comes from the BiRefNet subject box (`photos.subject_bbox`, from `--recompute-saliency`), else the detected faces, else the center. The menu tooltip shows which was used (`saliency` / `faces` / `center`).

Endpoints: [API.md — Download](API.md#download).

## Culling

The darkroom shows the focused filename and offers Keep, Reject and Confirm actions in single view. Keep and Reject update the group draft; Confirm uses the existing deferred confirmation and Undo. Arrow keys and zoom shortcuts remain available after a toolbar button takes focus, while inputs and modified keys retain their native behavior. Narrow and coarse-pointer controls have 44-pixel targets. On phones, Fullscreen is in Inspect.

The countdown Cancel has a touch-sized target and restores focus. Loupe magnification is labeled.

An empty keeper draft disables Confirm in both the contact sheet and darkroom; confirmation shortcuts explain what is missing. Reopening a pending group shows its countdown and Cancel action. After the last darkroom confirmation, focus returns to that countdown. Narrow four-up views use compact headers, and the phone loupe adjustment has its own toolbar row.

During a confirmation countdown, the captured keeper set cannot be edited; Undo restores editing. With no keepers, ordinary Confirm is disabled and explains why. Reject entire group remains a separate confirmation flow.

The culling page (`/culling`, edition mode) groups near-identical shots so you keep the best of each and reject the rest. Pick the keeper(s) in each group; confirming rejects the others. A photo you already kept (**Kept**) starts kept in every group, so confirming never rejects it unless you deselect it. Confirms are deferred and can be undone (see [Undo](#undo)).

**Granularity** (the first toolbar control) chooses how photos are grouped:

- **All** (default) — bursts and similar groups merged. Frames of an exposure bracket or panorama are never in it (see **Keep-whole sets**).
- **Bursts** — photos shot close together in time.
- **Similar** — photos that look alike whatever their time, by CLIP/SigLIP similarity. A slider sets how strict (lower finds looser look-alikes). A scene larger than `similarity_groups.max_group_size` is split at a stricter threshold instead of dropped, and a card that shows fewer photos than its group holds says "N of M photos shown".
- **Look-alikes** — a second look at near-duplicates the other views leave out. Facet scores *pairs* of photos from three signals: how alike they look (the stored image embeddings), near-identical content (the perceptual hash, which catches re-saves and resizes) and how close in time they were taken (on the same camera). It also reads photos that were already reviewed or sit inside a burst, so a new shot that resembles an earlier keeper finally meets it: the earlier keeper starts out kept and the card says "one kept earlier". Each card lists its evidence ("96% alike · 10 s apart · same camera"). A frame of a bracket or panorama set is never paired (those sets are kept whole), and pairs that share a burst or whose photos are both already decided are left out; each photo appears in one pair, strongest match first. Nothing here is automatic: there is no auto-cull, sort or threshold, and confirming a pair works like confirming a similar group.
- **Scenes** — chronological capture-time runs, each headed by its time span and main narrative moment. Needs `viewer.features.show_scenes`.
- **Exposure brackets** — sets found by [`--detect-sequences`](COMMANDS.md), base exposure first, each frame badged with its compensation (`-2 EV` … `+2 EV`).
- **Panoramas** — sweeps found by [`--detect-panoramas`](COMMANDS.md), in capture order, middle frame marked.
- **HDR panoramas** — panorama sweeps with an exposure spread past `hdr_min_span_stops`. A tripod HDR set first appears under **Exposure brackets** and moves here (as `hdr_panorama`) once the panorama pass recognizes the sweep. If it never does, it stays a bracket.

**Keep-whole sets.** Exposure brackets, Panoramas and HDR panoramas have feeds of their own. Their frames never appear in All, Bursts, Similar or Scenes, even when the set was shot in the same burst as other photos, and confirming one of those groups never keeps or rejects a set frame. A photo left alone in such a burst joins **Similar** instead. Every frame starts kept and confirming records no comparison pairs. Double-click ("keep only this one") does nothing there. These feeds ignore the gallery's `hide_*` toggles and show every frame. To drop flanking exposures, use auto-cull's bracket trimming (below).

A group left with fewer than 2 frames after already-rejected photos are removed is dropped from the feed. In **Bursts**, the frame left over joins **Similar** instead, as does the one frame of a burst that falls inside the album you are culling.

**Sorting.** The **sort mode** (easiest first, most redundant, best, most recent, needs comparisons, **oldest first**) sits beside the granularity, with an arrow button that reverses it. Oldest first also orders photos *inside* each group by capture time, which suits brackets and pans.

Granularity, sort and category persist in `localStorage`. Controls that don't apply are hidden (no sort or threshold in scene mode; no scope button without manual albums). Below 1024 px wide the toolbar becomes a bottom bar whose controls wrap onto further rows, with **Confirm all** on the last one.

**Frame size.** Frames are sized to the width available. A group of up to four sits in one row; a larger group flows into a grid of frames at least 224 px wide. On phones the frames stack, one per row. Every frame shows the whole photo, uncropped.

**Trash all rejects (to OS trash).** This toolbar button previews every rejected photo visible to you across the library, hidden frames included. It ignores album, date and gallery filters. **Apply** sends the files to the OS trash on the Facet machine. Unlike **Delete**, library rows and decisions stay, for My Taste; the trashed photos are marked **In Trash** and leave the gallery and the darkroom.

- The preview works like [Cull to folder](#cull-to-folder)'s: **Undo reject** takes a photo back out, and **Mark as gone** hides rejected photos whose file is already missing. **Review all rejects in the gallery** opens the gallery on every rejected photo, frames of sets included.
- Needs edition access, `viewer.cull.allow_trash` and trash support.
- Capped at 10,000 photos. For more, use Show Rejected Only in the gallery, narrow by date or album, and use Cull to folder → Trash rejects in batches. Turn off group-hiding filters to include every rejected frame.
- Companion RAW and sidecar files are opt-in.
- If the resolved files, options or destination changed since the preview, Apply is refused; preview again. The check compares file names and settings, not file contents, and does not lock the files.
- A filesystem failure partway leaves completed files trashed; the dialog stays open for a new preview.
- In containers, trash and recovery depend on the server's filesystem.

> **Warning:** on a shared library, Trash all rejects uses only *your* rejections. It trashes the shared files even if another user kept, favourited or rated them. Check the preview.

**Scoped culling.** Narrow the darkroom with URL parameters: `?group_by=scene` for scenes, `?album=<id>` for an album, `?from=&to=` for a capture-time window (EXIF text or ISO dates such as `2026-06-01`). A banner shows the scope with **Exit scene**. Bursts that cross the window's edge still show all their frames.

**Date range.** The **date range** button (icon `date_range`) offers **Last 7 days**, **Last 30 days**, **This year**, **Last year**, **Custom range...** and **All dates**. Dates are written the way the viewer's language writes them (English `1 Jul 2026`).

- It combines with the album scope. Photos without a capture date drop out of a dated range.
- Presets resolve when picked, so a bookmarked "Last 7 days" is a fixed window.
- The range lives in the URL only (`?from=2026-07-01&to=2026-07-31`), not in `localStorage`.
- Changing it reloads the feed: a pending confirm is committed, unconfirmed selections and skips are dropped.

**My Taste line.** Every confirm records `source='culling'` comparisons that train the personal ranker. The Help dialog (user menu → Help) shows "My Taste · N comparisons" (`GET /api/ranker/status`) and lists the culling shortcuts.

**Genre profiles.** The **Profile** selector applies a genre preset that sets strictness, keeper budget, similarity threshold and the eyes-closed / poor-expression face cutoffs at once. Sports keeps only the sharpest of a burst, weddings keep more eyes-open variants, concerts and wildlife relax the face gates. The choice and the strictness slider persist in `localStorage`. Changing a knob by hand shows "Custom". Presets live in [`cull_profiles`](CONFIGURATION.md#genre-aware-culling-profiles) (`GET /api/culling/profiles`).

### Auto-cull

Existing ratings, favorites, keep and reject decisions are preserved by default. API and MCP callers can set `decision_policy` to `replace` to reconsider them.

**Auto-cull** in the toolbar culls a whole scope in one pass.

1. Pick the scope: all groups, or only bursts / similars / scenes, optionally an album or date window.
2. Set **strictness** (higher keeps fewer per group).
3. Preview. Each group keeps its best photo plus anything within the strictness margin (at least a per-group minimum), and rejects the rest.
4. Confirm. Rejections are recorded, kept photos are marked **Kept**, and My Taste learns from it.

- The preview is a **dry run**: nothing is written.
- An optional **Highlights** album collects each group's best photo scoring at least `auto_cull.highlights_min`.
- A "better photo in this group" badge flags groups where auto-cull would keep a different frame than the current lead.
- When a keeper-ranking head is trained and passes its accuracy gate, it picks the keeper (`keeper_prob`). Otherwise the usual heuristic does.
- The button is hidden in the keep-whole granularities. In a mixed scope, brackets are decided first.
- Configure with the [`auto_cull`](CONFIGURATION.md#auto-cull) block (`POST /api/culling/auto`). Run it from the terminal with `python facet.py --auto-cull` — see [Culling](COMMANDS.md#culling).

**Trimming redundant brackets** (`trim_brackets`, off by default) is the only way auto-cull ever reduces a set. When a bracket's base exposure clips neither shadows nor highlights, the flanking frames add nothing, so only the base frame is kept. Sets whose base clipping was never measured are left alone.

### Assistant plan mode

When an assistant connected through [AI Agents (MCP)](AGENTS.md) previews an auto-cull (`auto_cull`, or `ui_show_culling_plan`), your open tab loads that plan on `/culling`. It is the normal darkroom (loupe `Z`, compare 2-up / 4-up, peaking), with the plan's keepers preselected.

- A banner reads **Assistant plan · x/y confirmed · Exit**.
- Each group has a chip such as **#3 · reason · suggested keep 2 / reject 1**. A blue header chip is the assistant's note on the group.
- A dot on a frame means you changed it from the plan.
- A dashed **Assistant: keep** / **Assistant: reject** badge is the assistant's suggestion, with its reason in the tooltip. Click it (or Enter/Space) to apply it; you still confirm the group.
- Confirm group by group as usual, with the countdown and **Undo**. Plan-mode confirms never add to a highlights album.
- A confirmed burst or similar group leaves the plan. A confirmed scene group is not recorded, so the next preview may propose it again.
- Confirming a burst rejects only the members shown; members outside the album or date window are untouched.
- Sort and threshold are locked. Moving the strictness slider or changing the **date range** re-plans; your flips and confirmed groups carry over. **All dates** may hit the plan cap (`plan_truncated`).
- **Exit**, or changing grouping, scope or sort, leaves plan mode. Leaving `/culling` and coming back restores it; reloading drops it.
- If the library changed since the preview, a notice says the plan is out of date. Oversized groups are left out and counted in a notice.

The assistant reads your progress with `ui_get_context` (`culling`: confirmed, pending and changed groups) and applies nothing from the tab itself. See [Plan mode on `/culling`](AGENTS.md#results-are-shown-in-your-tab).

### Fullscreen

Press **`F`** (or the header toggle) to review full screen with no app chrome. Press `F` or `Esc` to exit.

Press **`S`** (or the header's stack button) to stack the open group with the focused frame as cover. Decisions are untouched and Undo is offered. Not offered for groups with bracket or panorama frames, or with a photo already in a stack.

### Loupe / Z-key zoom

Press **`Z`** in single view to toggle a loupe (fit ↔ 2×; wheel or `+`/`-` up to 800%). Zoomed past fit, the pane loads the full-resolution `/image`, so you judge focus on real pixels. Thumbnails are 640px and the fit view is a render of up to 1920px; the loupe goes beyond that.

- On the Scenes contact strip, `Z` toggles a hover magnifier with a zoom slider.
- Panes show the stored thumbnail first, then swap to the sharp render. The next and previous frames are prefetched (except with Data Saver on).
- A render that cannot start within 5 s is replaced by the thumbnail for 60 seconds.

**Darkroom hover loupe.** A round magnifier follows the cursor over the main frame, each compare pane and the face close-ups, showing full-resolution pixels. A toolbar toggle turns it on or off (on by default, saved per browser). It pauses while the frame is zoomed past fit, works in fullscreen and follows `←`/`→`.

### Per-Face Badges

In the culling lightbox, each face carries its own badges: eyes open/closed, poor expression and detection confidence. You can see which face in a group shot has closed eyes. Fetched per group with `POST /api/culling-group/faces`.

**Face panel.** Face crops are coloured green / orange / red from their eyes-open and smile scores.

- **Eyes** and **smile** sliders tune what counts as a blink or weak expression. They start at `face_detection.eyes_closed_max` and `face_detection.poor_expression_min` (both default `4.0`).
- **Size** (64–256 px, steps of 16, default `112px`) resizes the crops. Slider values are saved per browser.
- After using a slider with the mouse, the arrow keys go back to the darkroom (`←`/`→` frame, `↑`/`↓` keep/reject). Tab onto a slider to adjust it by keyboard.

**Subject close-up strip (non-face groups).** For groups without significant faces (wildlife, macro, products), the darkroom shows each frame's main subject side by side, cropped from the BiRefNet subject box. Each crop has a sharpness badge (10 = sharpest in the group) and a green / amber / red ring. Click a crop to jump to that photo. No model runs (`POST /api/culling-group/subjects`). For an existing library, run `python facet.py --recompute-saliency` (GPU) first; until then the strip does not appear.

**Key subject (zoom target + key person).** Zooming (**`Z`**, double-click or the first wheel step) lands on the frame's key subject instead of the center: its best face, or the subject box if it has none. Once you pan or zoom a frame yourself, Facet stops re-framing it. A named person who wins gets an amber name pill in the face strip. Named people in the middle distance beat bigger strangers; a tiny background face does not win. Nothing is stored. Boxes are fractions of the full frame (`normalized_frame_xyxy`). Endpoints: `POST /api/photos/key_subjects`, `GET /api/photo/key_subject`.

**Synced compare (2-up / 4-up).** The header's Single / Compare 2 / Compare 4 buttons switch views. In compare mode all panes share one pan/zoom, so you compare the identical crop. Double-click toggles fit ↔ zoom. At fit each pane shows `/thumbnail?size=1920`; zoomed, it loads the full-resolution `/image`. Touch pinch is not wired yet; use the mouse wheel.

**Swipe to keep or reject (touch).** On a touch device, drag the frame right to keep or left to reject. It tilts and tints green (KEEP) or red (REJECT).

- Past 35% of the width (at least 48px), releasing commits the same decision as `↑` / `↓` and moves to the next frame. Short of that, it springs back.
- A vertical drag is ignored.
- Each swipe shows **Undo**, which restores the decision and returns to that frame.
- Only in single view, at fit scale, with a finger or stylus. A one-line hint shows until dismissed.

**Edited-look preview.** In single view, the **palette** menu lists "Original" plus each configured darktable style, so you can cull on the developed look.

- Facet renders the original through darktable-cli (`--style`, bounded to `preview_max_edge`). On failure it reverts to Original.
- The style stays for the current group and resets when you reopen the darkroom.
- Shown only when a style is configured **and** darktable-cli is found. Styles must exist in the darktable config of the user running the viewer.
- Renders are cached on disk.
- Endpoint: `GET /api/photo/cull_preview?path=&style=` (edition). Configure via [`raw_processor.darktable.cull_styles`](CONFIGURATION.md#raw-decode).

## Scenes View

A **read-only** view of the library as chronological scenes, in story order with date/moment headers and a hover loupe. Open to **all authenticated users**.

- A new scene starts when more than `scenes.gap_minutes` pass between shots (widened on sparse shoots). Very long runs are split.
- Open **Scenes** in the main nav for the whole library, or an album's **Display scenes of this album** action in the Albums grid; a picker switches albums. The nav item follows `viewer.features.show_scenes`.
- Browser Back and Forward restore the selected album. If the first page fails to load, use **Retry** to fetch it again without changing albums.
- Each scene has an edition-only **Cull this scene** button that opens [Culling](#culling) on that scene (`/culling?group_by=scene&album=&from=&to=`). Once every group of the scene is confirmed, Culling moves on to the next scene in this list and names it; after the last one it returns here. A failed confirm stays on the scene.
- With narrative moments computed, each scene is titled by its main moment, and `scenes.split_on_moment_change` can split a run where the moment changes.
- Scenes smaller than `scenes.min_size` are omitted; at most `scenes.max_photos` photos load.

Controlled by `viewer.features.show_scenes` (default: `true`). See [Configuration — Scenes](CONFIGURATION.md#scenes) for `gap_minutes`, `min_size`, `max_photos`, `max_scene_size`, `adaptive` and `adaptive_k`.

## Narrative Moments

Facet labels each photo with the activity it shows. The default **general** vocabulary: celebration, dining, beach, water activity, mountains, nature & wildlife, cityscape, travel landmark, concert, sports, group gathering, portrait, children, pets, nightlife, ceremony, scenic landscape, snow & winter, home indoor, road & vehicle, or `other`. A `wedding` vocabulary is available as an opt-in genre.

- It runs locally, with no extra model pass: each photo's AI caption is matched against each moment's text prompts (the image embedding is used when there is no caption). Timeline smoothing fixes isolated misreads.
- An optional VLM tie-breaker (12gb/16gb/24gb) re-checks low-confidence frames.
- It **runs automatically at the end of every scan**. The first pass over an existing library encodes every caption (GPU recommended). Relabel everything with `python facet.py --recompute-moments`.
- Moments appear as scene titles and a gallery filter (`GET /api/photos?narrative_moment=beach`, options from `GET /api/filter_options/narrative_moments`).
- The vocabulary is configurable — see [Configuration — Narrative Moments](CONFIGURATION.md#narrative-moments).

**Moment confidence.** Each label has a confidence (`narrative_moment_confidence`). Labels below `viewer.moment_confidence_min` (default `0` = never dim) appear dimmed with "(uncertain)" in the Scenes and Culling headers and the tooltip. Confidence is also a sort (**Moment Confidence**, under Content) and a 0–1 range filter (`min_moment_confidence` / `max_moment_confidence`, sidebar **Moments** section).

## Junk Sweep

A quick review queue for screenshots, scanned documents, receipts, memes and slides. Run `python facet.py --detect-junk` (it also runs after each scan) to fill `junk_kind`. With nothing to review, the page says what the queue collects and gives that command for checking the whole library now. See [Configuration — Junk Sweep](CONFIGURATION.md#junk-sweep).

Open **Junk Sweep** in the nav (`/junk`, edition only):

- **Kind menu** — “All kinds” plus each kind’s remaining candidate count (`GET /api/filter_options/junk_kinds`), excluding this reader’s rejected photos.

The page title, Reject all button and loupe magnification are visible. A failed decision reports that it was not saved; focus returns to the queue after a decision or Retry.

- **Candidate count** — counts down as you decide.
- **Keep** — removes the photo from the queue **for good** (`not_junk`); later `--detect-junk` runs skip it.
- **Reject** — marks the photo rejected (nothing is deleted).
- **Reject all shown** — rejects every loaded candidate, after confirmation.
- **Loupe** — press **`Z`** (or the toolbar toggle) to magnify fine text.

Keep and Reject stay visible with named, touch-sized controls. A failed read shows Retry rather than an empty queue; Load more retries the failed page and accounts for candidates removed by your decisions. While rejecting all shown candidates, conflicting decisions are disabled. Changing the account or leaving the page stops later write batches; a batch already accepted by the server is not undone.

Junk photos stay visible in the normal gallery. Filter for them with `?junk_kind=<kind>` or `?junk_kind=any` (excludes `not_junk`).

Controlled by `viewer.features.show_junk_sweep` (default: `true`).

## Pairwise Comparison Mode

Rank photos by judging two at a time; the votes feed weight tuning. Open `/compare` (Compare button in the header). Requires a non-empty `edition_password` (single-user) or `admin`/`superadmin` role (multi-user). The page opens on the **Weights** tab.

### A/B Compare tab

Pick a winner, mark a tie or skip. A progress bar counts toward 50 votes, with A-wins/B-wins/tie totals. A category filter scopes the session; a strategy dropdown chooses pairs:

| Strategy | Description |
|----------|-------------|
| `learning` | Default. Diverse pairs first, then pairs the personal ranker disagrees on most (most informative) |
| `uncertainty` | Photos with similar scores (most informative) |
| `boundary` | 6–8 score range (ambiguous zone) |
| `active` | Photos with the fewest comparisons (ensures coverage) |
| `random` | Random pairs (baseline) |

**Keyboard shortcuts:**

| Key | Action |
|-----|--------|
| `←` | Left photo wins |
| `→` | Right photo wins |
| `T` | Tie |
| `S` | Skip pair |
| `Escape` | Close category override modal |

### Weight Suggestions tab

Compares the weights learned from your votes with the current ones, with model accuracy before/after and the top 10 photos now vs. after recompute.

- **Apply** writes the suggested weights; **Recompute** rescores the category (both edition mode).
- **Apply** appears only when the suggestion beats the current weights on held-out comparisons (`suggest_changes`, the same test as `--optimize-weights`, see [COMMANDS.md](COMMANDS.md)).
- Unlike `--optimize-weights`, **Apply** does not re-centre the category's bonus, so its mean score can move.

### Weights tab

A slider per metric for the selected category, with a live score preview. **Save** writes `scoring_config.json` (with a backup); **Recompute Scores** applies it; **Reset** reloads the stored weights.

### Snapshots tab

Save the current weights as a named snapshot and restore any earlier one. A snapshot also restores the category's bonus (`modifiers.bonus`). Snapshots from before 1.21, from `calibrate.py`, or for `others` carry no bonus and leave it unchanged.

### Category Priority & Scoring Contexts

Categories are checked in ascending `priority` order; the first match wins. See [Filter Evaluation](SCORING.md#how-scoring-works) and [Scoring Contexts](CONFIGURATION.md#scoring-contexts). Two edition-only tools change this without editing `scoring_config.json`:

- **Global priority** — reorder the base evaluation order.
- **Scoring contexts** — presets (`default`, `action_stage`, `party_event`, `portrait_session`, `wildlife`, `landscape`, `motorsport`) that promote some categories and exclude others, without changing the global order. Edit any non-`default` preset in the **Scoring Context** tab: drag (or move up/down) the promoted categories, toggle exclusions, save. A category listed in both wins as excluded. `label_key` and `suggest_from_moments` are not editable here. Assign a context per album (see [Scoring Context](#scoring-context)) or per photo (below).

Neither rescores photos by itself. Afterwards, run a recompute (`POST /api/scan/recompute`) and watch `GET /api/scan/recompute_status`. Leaving the view stops its progress checks, not the recompute running on the server. A scan or recompute already running from a terminal blocks a new one from the viewer. With `normalization.per_category` on, one recompute may not fully converge — see [Normalization](CONFIGURATION.md#normalization) and [Reordering the global priority](CONFIGURATION.md#reordering-the-global-priority).

**Category collisions** (`GET /api/stats/categories/overlap`) shows which higher-priority category is capturing a category's photos. Per category it lists **Assigned**, **Matches filters** (if evaluated alone) and **Captured by higher priority** (`matched - assigned`, floored at 0). **Top colliding pairs** ranks categories by shared photos. The `default` catch-all is left out, since it matches everything.

### Category Override

Reassign a photo's category from the comparison view: edit the category badge, choose a category, run "Analyze Filter Conflicts" to see which filters exclude it, then apply. The override is sticky: it survives recomputes until you clear it (`POST /api/comparison/override_category`, `POST /api/comparison/clear_category_override`).

The photo lightbox has the same actions under **Set scoring category…** / **Clear override** (edition only). The chevron in the category chip opens **why isn't this a different category?**: pick a category and it lists the filters that exclude the photo and what each would need, e.g. *"Raise shutter_speed_max from 0.02 to 0.033"*. This shows when a category is unreachable for a photo, which reordering cannot fix (`POST /api/comparison/suggest_filters`).

## EXIF Statistics

The Stats page (`/stats`) has 5 tabs. Its overview shows photo, person and face counts and the average score; the filters are available on mobile as well as desktop. The **category** and **date range** selectors filter every chart. With a [folder](#folder-filter) open in the gallery, every chart covers only that folder. In multi-user mode each user sees statistics for their own visible photos.

### Tabs

| Tab | Description |
|-----|-------------|
| **Equipment** | Camera bodies, lenses, and combos (top 20 each) |
| **Shooting Settings** | ISO, aperture, focal length, shutter speed distributions |
| **Timeline** | Photos over time |
| **Categories** | Category analytics, weight management, and score correlations |
| **Correlations** | Custom X/Y metric correlation charts with grouping. Opens on scores by year, and suggested charts (noise vs ISO by camera, score by category, score by focal length) fill in the form and draw in one click. Until you edit the form, a filter change redraws the chart; after an edit, the **Load Correlations** refresh button does |

In **Correlations**, changing a query option clears the previous result; press **Load** to fetch the new selection before exporting CSV. The chart and CSV describe the same loaded selection. Changing the chart style or theme keeps that selection.

### Categories Tab

Four sub-tabs:

| Sub-tab | Description |
|---------|-------------|
| **Breakdown** | Photo counts per category, average scores, score distribution histograms |
| **Weights** | Radar chart comparison (up to 5 categories), weight heatmap, and weight editor (edition mode) |
| **Correlations** | Pearson correlation heatmap showing how each dimension influences the aggregate, click-to-detail view |
| **Overlap** | Filter overlap analysis showing which categories share matching photos |

Each chart has a `?` button explaining how to read it; a toggle in the sub-tab bar shows all explanations.

### Weight Editor (Edition Mode)

In the Weights sub-tab, with edition mode on:

1. Select a category from the dropdown
2. Adjust the weight sliders (one per metric, should sum to 100%)
3. Use "Normalize to 100" to auto-balance
4. Expand the Modifiers section to adjust bonuses/penalties
5. The **Score Distribution Preview** shows a live before/after histogram
6. Click **Save** to update `scoring_config.json` (creates a timestamped backup)
7. Click **Recompute Scores** (appears after save) to apply the weights to that category

## Keyboard Shortcuts (Gallery)

Single-key shortcuts are inactive while focus is in a text field, menu or list.

| Key | Action |
|-----|--------|
| `←` `→` `↑` `↓` | Move the current-photo marker between photo cards (grid columns and mosaic rows) |
| `Shift` + `←` `→` `↑` `↓` | Extend or shrink the selection up to the photo you move to; photos selected before stay selected |
| `PageUp` / `PageDown` | Move up or down by one screen of photos, in the same column; with `Shift`, extend the selection |
| `Enter` | Open the focused photo |
| `Space` | Select / deselect the focused photo |
| `Ctrl+A` / `Cmd+A` | Select all — the whole filtered view from an empty selection, otherwise the loaded photos |
| `Escape` | Clear selection (in side-panel mode, also releases the held photo) |
| `Click` | Open photo (toggle selection in Select mode) |
| `Shift+Click` | Range-select photos between last selected and clicked, in Select mode |
| `Shift+F10` / `Menu` | Open the context menu of the focused photo card (right-click does the same) |
| `1`–`5` | Rate the focused photo 1–5 stars (edition mode) |
| `K` | Keep the focused photo (edition mode) |
| `F` | Favourite / unfavourite the focused photo (edition mode) |
| `X` or `0` | Reject / un-reject the focused photo (edition mode). On a card inside a selection of two or more, rejects the whole selection instead, with [Undo](#undo) when every photo is loaded and there are at most 500 |
| `/` | Focus collection search; reveal it first on a narrow screen |
| `S` | Open the stack editor for the explicit selection (edition mode; remappable, can be left Unassigned) |
| `Ctrl+Shift+S` / `Cmd+Shift+S` | Stack the explicit unstacked selection at once in selection order, the first photo as cover (edition mode; existing stack members open the editor) |
| `A` | Add the selection, or the focused photo when nothing is selected, to an album: type to find it, `Enter` adds (edition mode) |
| `L` | Edit the manual tags of the selection, or of the focused photo when nothing is selected (edition mode) |
| `Ctrl+Z` / `Cmd+Z` | Undo the last change: presses the [Undo](#undo) snackbar while it is showing or cancels a culling decision still counting down, unless you rated, flagged or stacked photos since; otherwise undoes the newest change in the [Organization history](#organization-history), and never skips to an older one unless none of its photos is left (every page; the history only in edition mode; not in text fields or dialogs) |
| `Ctrl+Shift+Z` / `Cmd+Shift+Z` | Redo the newest change undone from the [Organization history](#organization-history) (every page, edition mode; not in text fields or dialogs) |
| `B` | Show / hide the filter sidebar |
| `V` | Cycle through grid, mosaic and list layouts |
| `I` | Show / hide the photo details panel, in a window wide enough for it |
| `T` | Change where photo details open: hover, click, side panel, off |
| `H` | Show one photo per burst, or every frame |
| `Shift+H` | Show hidden blinks, bursts, duplicates, brackets and panoramas, or hide them again |
| `Ctrl+K` / `Cmd+K` | Search actions and pages (every page with the main menu) |
| `G`, then `G` `P` `A` `M` `C` `S` | Go to the gallery, the persons, the albums, the map, culling or the statistics (every page with the main menu; press the second letter within 1.5 seconds) |
| `?` | Show the keyboard shortcuts reference (every page, shared albums included; also in user menu → Help) |

**Advance after saving** in the view controls is off by default. Turn it on to move to the next photo after a successful rating, Keep or Reject shortcut. It applies to the current session; changing the photo, collection or account while saving prevents automatic advancement.

**Remap keys.** User menu → **Customize shortcuts** lists the actions by group. Click an action and press a new key (`Esc` or `Tab` cancels). Digits, `Space` and `?` are reserved, and a key already in use by another action on the same page is refused. `G`, which works on every page, cannot become `R`, `S`, `T`, `X` or `Z`: the comparison and culling pages use these keys. An action shown with `Shift` keeps it: only its letter changes. Named keys, `Ctrl` / `Cmd` combinations and the letters after `G` cannot be changed. If an update brings an action whose key you already use, your choice stays and the new action starts *Unassigned*. **Reset all** restores the defaults. The mapping is stored per browser (`localStorage`). Tooltips, the action search and the `?` reference always show the keys in effect.

**Search actions and pages.** `Ctrl+K` (`Cmd+K` on a Mac) opens a list of what you can do now: the actions of the open page, those for the selected photos, and the pages of the menu, each with its key. Type one or more words, choose with `↑` `↓` and press `Enter`. Actions that are not possible now are left out, so read-only mode lists none that changes photos.

**Shared albums, the darkroom and slideshows.** A shared album has no main menu: `Ctrl+K` and `G` do nothing there, and the `?` reference lists only the keys that work. The culling darkroom and a slideshow have their own keys, so `Ctrl+K`, `G` followed by a letter, and `?` do not work in them: in the darkroom `G` shows the composition grid and `S` stacks the group. The `?` reference lists those keys under *Darkroom* and *Slideshow*.

**Current photo.** The photo that rating, favorite and reject keys act on has a 4px outline; other cards retain their normal brightness. Nothing is marked until you move onto a photo. Clicking a photo moves the marker to it. When a key changes what the grid shows, such as `H`, the marker stays on its photo, or goes to the nearest one if that photo is no longer shown. Returning from a photo leaves the marker on the last one you viewed. The focused-card hint appears only in edition mode with `viewer.features.show_rating_controls` on.

**On the photo page**, `1`–`5`, the favourite key and the reject key (`F` and `X` by default; `0` also rejects) act on the open photo, in edition mode with `viewer.features.show_rating_controls` on. Ratings and favorites stay on the current photo. Keep/Reject in a gallery review queue refreshes that queue and opens the next available photo, or returns to the gallery when none remain. Timeline photos do not advance this way. Use `←` `→` for manual navigation (outside Timeline they step through the open photo's group or stack first), or `↑` `↓` on wide screens. The `?` reference lists them under *Photo view*.

| Key on the photo page | Action |
|-----|--------|
| `[` / `]` | Previous / next photo of the open photo's set, or of its stack; stops at both ends |
| `O` | Switch between an AI edit and its original |
| `Z` | Zoom to actual pixels, or back to Fit |
| `+` / `-` | Zoom in / out |
| `Shift+F` | Switch the face boxes: on hover, always, off |
| `Backspace` | Go back |

Use **Copy image** to copy a PNG rendition of the photo for pasting into another app. This copies image pixels, not the original file or its metadata; use Download for the original. While the RAW is shown, it copies the RAW rendering. Clipboard access requires a supported browser and a secure connection.

## Undo

Batch favorite/reject/rating changes and deferred culling confirms show a snackbar with **Undo** for ~7 seconds. `Ctrl+Z` / `Cmd+Z` presses it while it is showing; in a text field the key keeps its usual meaning. It also cancels a culling decision that is still counting down, the newest first. If you rated, flagged or stacked photos after that, the key undoes those changes first, from the [Organization history](#organization-history). With no snackbar and no countdown, it undoes from the history too.

- Batch flag changes apply at once. **Undo** is offered for up to 500 photos, and not when the batch changed nothing.
- Undo of a batch change restores its [Organization history](#organization-history) entry, all or nothing. It is refused, and nothing is written, when one of the photos changed since. `Ctrl+Shift+Z` / `Cmd+Shift+Z` redoes it.
- Culling confirms are deferred: the group disappears at once, but nothing is saved until the undo window ends.
- Cancelling that deferred confirm prevents its write; it is not an Undo after the write has committed.
- [Manual tag](#manual-tags) edits are not undoable.

For older changes, see [Organization history](#organization-history).

## Progressive Web App

Production builds can be installed to the home screen. The app shell loads offline; thumbnails and other library images are not cached offline. Before reusing a stored copy, the browser revalidates it with the server, so a revoked session cannot load it again; an image already shown in an open tab can stay visible there until the tab reloads. API responses are never cached, except translation bundles. After an upgrade, open tabs move to the new version by themselves: the app looks for it at startup, when its tab is shown again and every 10 minutes. A page nobody has touched since it loaded reloads at once. A page in use is never reloaded under you: the new version is applied when you next go to another page through the main menu, unless something in memory would be lost, such as a selection, a scrolled gallery, a filter set on another page or a running download. Until then the page header shows an update icon that reloads the page.

> **Note:** the browser revalidates each image with the server before reusing it, so after logout or a revoked session a stored copy is not shown again. Bytes already delivered are not erased: accounts that must not see each other's photos should still not share a browser profile.

## Mobile

The phone header always shows the menu button, and the title names the current page. Page bottom bars share the same 56 px row (height, inset and spacing); the Culling and Junk Sweep bars wrap onto more rows when their controls do not fit. On Albums and Persons the bar buttons carry labels from 768 px wide. On **Persons**, **Update faces** sits above the tabs on phones.

On small screens the floating selection bar shows touch-sized buttons for clear, compare (once two or more photos are selected) and, in edition mode, Keep and Reject, plus an **Actions** button. **Actions** opens a bottom sheet listing the desktop Actions menu in the same order, each submenu as a labelled section: compare, select all and invert; **Review** (Keep, Reject, favorite, reset decision, 1–5 stars, clear rating); **Add to Album**; **Mark as a set**; **Edit metadata**; **Download** (a section only when darktable profiles exist); then stack, copy filenames, export, cull to folder, refresh, remove from Facet and delete. A command the selection cannot use is disabled, with the reason beneath it. When the selection does not fit the compare workspace, the compare button stays disabled and a note states the limits.

## Photo Frame / Kiosk Endpoint

Smart photo frames, Home Assistant dashboards and ImmichFrame / Immich-Kiosk style displays can pull your best shots without logging in. There is **no client UI**: devices call the endpoints with a long-lived **frame token** from the `frame` config block. With `frame.tokens` empty (the default), the feature is off and every endpoint returns 404.

- **What is shown.** Photos come from the whole library, not one user's folders. Rejected, junk and blink photos are excluded, and so are trashed, moved or gone ones. `frame.min_aggregate` (default 7.0) sets the score floor; `frame.favorites_only` and `frame.categories` narrow it further.
- **Variety.** Photos are a score-weighted random sample, so you see different good shots rather than the same few.
- **No file paths.** Each photo is addressed by an opaque signed id, so a token holder cannot learn where your files live or browse other rows.

| Endpoint | Returns | Cache |
|----------|---------|-------|
| `GET /api/frame/photos?token=&count=` | `{photos: [{id, caption?, date_taken?, width, height}]}` — `count` capped at `frame.max_count` (default 100), defaults to `frame.count` (20) | — |
| `GET /api/frame/image/{id}?token=&max_edge=` | the photo JPEG — original downscaled to `max_edge` (capped by `frame.max_edge`, default 1920, and by the cap the id was minted with), or the stored thumbnail if the original is unreachable | long immutable |
| `GET /api/frame/next?token=` | one random curated JPEG, different on every call — for simple frames and Home Assistant | `no-store` |

### Generating a token

A token is any string you choose. Use a long random one and treat it like a password:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Add it to `frame.tokens` in `scoring_config.json`. List one per device; remove one to revoke it:

```json
"frame": {
  "tokens": ["Xu8w…your-random-token…"],
  "count": 20,
  "min_aggregate": 7.0,
  "max_edge": 1920,
  "favorites_only": false,
  "categories": []
}
```

### Home Assistant recipe

`/api/frame/next` works as a Home Assistant [generic camera](https://www.home-assistant.io/integrations/generic/); every refresh pulls a new shot:

```yaml
camera:
  - platform: generic
    name: Facet Frame
    still_image_url: "http://facet.local:5000/api/frame/next?token=Xu8w…your-random-token…"
    verify_ssl: false
    framerate: 0.05  # refresh every ~20s
```

Add the camera to a Picture Glance / Picture Entity card to get a self-updating photo frame.

For an **ImmichFrame-style** client that runs its own slideshow, poll `GET /api/frame/photos?token=…&count=30` for ids, then fetch each `GET /api/frame/image/{id}?token=…&max_edge=1920`. An id changes only when the photo's preview or `frame.max_edge` changes, and images are cached long-term, so each photo downloads once.

## Phone Auto-Upload

Push photos from your phone into Facet. A small **WebDAV** server at `/dav` lets PhotoSync (or any WebDAV client) upload into an **inbox directory**. Put the inbox inside a scanned directory and run `facet.py --watch` on it: each photo is scored as it arrives.

- **Separate credentials.** Access uses HTTP Basic with a shared device login from the `upload` block (`upload.username` / `upload.password`), not a user account.
- **Off by default.** `/dav` returns **404** until `upload.username`, `upload.password` and `upload.inbox_dir` are all set.
- **Confined to the inbox.** Nothing outside `upload.inbox_dir` is reachable. Files are capped at `upload.max_file_mb` (default 500).
- **Methods:** `OPTIONS`, `PROPFIND` (depth 0/1), `MKCOL`, `PUT`, `MOVE`, `DELETE`, `GET`, `HEAD`. `LOCK`/`UNLOCK` are not implemented; upload apps work without them.

### Configuration

```json
"upload": {
  "username": "phone",
  "password": "…a-long-random-shared-secret…",
  "inbox_dir": "/photos/inbox",
  "max_file_mb": 500
}
```

Keep `inbox_dir` under a scanned directory so `--watch` sees uploads:

```bash
python facet.py /photos --watch
```

### PhotoSync recipe

1. In PhotoSync, add a **WebDAV** configuration (Configure → Add Configuration → WebDAV).
2. **URL / Server**: `http://<host>:5000/dav/` (`https://` behind a reverse proxy).
3. **Username / Password**: your `upload.username` / `upload.password`.
4. **Target folder**: the root (`/`) for the inbox, or a subfolder.
5. On the Facet host, watch the inbox so uploads are scored:

   ```bash
   python facet.py /photos --watch
   ```

### curl smoke test

```bash
curl -T photo.jpg -u phone:'…a-long-random-shared-secret…' http://<host>:5000/dav/photo.jpg
```

`201 Created` (or `204 No Content` when overwriting) means the file reached the inbox; `--watch` scores it shortly after. Without `watchdog`, as in the Docker image, or with the viewer on another machine, `--watch` finds it at its next listing of the folders, within 10 minutes ([`--watch-poll`](COMMANDS.md#scanning)).

## Configuration

### Display Settings

```json
{
  "viewer": {
    "display": {
      "tags_per_photo": 4,
      "card_width_px": 168,
      "image_width_px": 160,
      "image_jpeg_quality": 96
    }
  }
}
```

### Pagination

```json
{
  "viewer": {
    "pagination": {
      "default_per_page": 64
    }
  }
}
```

### Dropdown Limits

```json
{
  "viewer": {
    "dropdowns": {
      "max_cameras": 50,
      "max_lenses": 50,
      "max_persons": 50,
      "max_tags": 20,
      "min_photos_for_person": 10
    }
  }
}
```

Raise `min_photos_for_person` to hide persons with few photos from the filter dropdown.

### Quality Thresholds

```json
{
  "viewer": {
    "quality_thresholds": {
      "good": 6,
      "great": 7,
      "excellent": 8,
      "best": 9
    }
  }
}
```

### Default Filters

```json
{
  "viewer": {
    "defaults": {
      "hide_blinks": true,
      "hide_bursts": true,
      "hide_duplicates": true,
      "hide_brackets": true,
      "hide_panoramas": true,
      "hide_details": true,
      "hide_rejected": true,
      "sort": "aggregate",
      "sort_direction": "DESC",
      "type": ""
    },
    "default_category": ""
  }
}
```

### Top Picks Weights

```json
{
  "viewer": {
    "photo_types": {
      "top_picks_min_score": 6.5,
      "top_picks_min_face_ratio": 0.2,
      "top_picks_weights": {
        "aggregate_percent": 30,
        "aesthetic_percent": 28,
        "composition_percent": 18,
        "face_quality_percent": 24
      }
    }
  }
}
```

## Performance

### Large Databases (50k+ photos)

Run these for better performance:

```bash
python database.py --migrate-tags    # 10-50x faster tag queries
python database.py --refresh-stats   # Precompute aggregations
python database.py --optimize        # Defragment database
```

`--migrate-tags` is a one-time setup. Afterwards, scans, `--recompute-tags`, `--recompute-tags-vlm` and `tag_existing.py` keep the tag table current. Until you run it, tag filters use a slower fallback. Running it again replaces the table in one step: tag filters and tag lists use the old table until the new one is complete, also if the run is interrupted.

Check the statistics cache (5-minute lifetime) with:

```bash
python database.py --stats-info
```

### Gallery Indexes and the Count Cache

Facet adds indexes that keep gallery pages and counts fast on large libraries. On a 130k-photo library they took the default page from about 1.2 s to 26 to 38 ms with the count cached, and about 104 ms right after a database change.

- **Built once, in the background.** The first viewer start after an upgrade builds missing indexes while the viewer already serves. On a 130k-photo library the largest index took 45 to 55 s to build and about 106 to 111 MB of extra database size. While an index is written, saves are briefly refused with a "try again in a moment" message. A `python facet.py` scan or `python database.py` run builds them first instead. See [DEPLOYMENT.md](DEPLOYMENT.md#viewer-start-and-the-gallery-indexes) for writes during the build, shutdown, `--workers N` and Docker.
- **Writes get slightly slower**: about 0.5 to 0.7 ms more per row when a column these indexes carry changes.
- **Count cache.** Gallery counts are cached for 5 minutes. Any change from a process on the same host (including `--detect-junk` and `--recompute-*`) refreshes them.

## API Endpoints

The HTTP API reference is in [API.md](API.md). Interactive docs are served at `/api/docs` when the viewer starts with `FACET_ENABLE_API_DOCS=1`.

## JPEG XL photos

Facet scans JPEG XL (`.jxl`) with the core `imagecodecs` dependency, included in standard installs and Docker. No extra package is needed; scans skip `.jxl` only if that codec is unavailable.

- **Viewing.** For the full-size image, browsers that accept `image/jxl` get the original file; others get a JPEG. Gallery thumbnails and the fitted picture of the photo page are JPEGs.
- **Metadata.** Originals stay `.jxl`. Review edits go to sidecars, not into the file.
- **Animations.** Only the first frame is used.
- **Color.** A JXL that reconstructs a JPEG keeps its ICC profile and previews are converted to sRGB. For native JXL, the embedded color profile is not available, so scores and previews of wide-gamut or HDR files may not be color-accurate. Original downloads keep their bit depth and profile.
- **Limits.** Decoding checks the Pillow pixel limit before allocating pixels, and container-header inspection stops at 4,096 boxes. Encoded and decompressed EXIF are each limited to 16 MiB; oversized EXIF is dropped and the image stays readable. At most five JPEG conversions are cached. Files with unsupported extra-channel layouts are refused.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Slow page load | Run `--migrate-tags` and `--optimize` |
| Filters not showing | Check `--stats-info`, run `--refresh-stats` |
| Person filter empty | Run `--cluster-faces-incremental` |
| Compare button missing | Set a non-empty `edition_password` (single-user) or use `admin`/`superadmin` role (multi-user) |
| Password not working | Check `viewer.password` (single-user) or verify password hash (multi-user) |
| User can't see photos | Check `directories` in their user config and `shared_directories` |
| Scan button missing | Needs `viewer.features.show_scan_button: true` plus scan access — see [Scan Trigger](#scan-trigger) |
| Search returns no results | Ensure photos have `clip_embedding` data (run scoring first) |
| Search says Apple Silicon acceleration is busy | Retry once the current model task finishes |
| VLM critique unavailable | Needs the 12gb/16gb/24gb profile, `viewer.features.show_vlm_critique: true` and an edition session |
| Map shows no photos | Run `--extract-gps`; check photos have EXIF GPS data |
| Captions not generating | Requires 12gb/16gb/24gb VRAM profile for VLM captioning |
| Timeline empty | Ensure photos have `date_taken` values |
| Port 5000 in use | Run `python viewer.py --port 5001` (or set `PORT=5001`). On macOS, AirPlay Receiver uses 5000: pick another port or turn it off in System Settings → General → AirDrop & Handoff. |

### Review saved manual faces

Find photos whose saved face rectangles need checking. On the gallery toolbar’s Review popover, enable **Manual faces need review** (editors). Open a photo's face editor and adjust and save, or delete, each flagged rectangle. The photo then leaves the list. The filter works in smart albums and whole-view selections, and shows as a removable chip.

- The list reflects the last scan or editor check, not live file watching. Scans check photos with manual marks even with face detection off.
- Opening the editor rechecks the original and is authoritative.
- Marks carried over by a relink (`relink_unverified`) stay flagged until saved again in the editor.
- Reviewing never changes original files. Viewer-database exports and updates keep the review status.

## Capture-date correction

Fix a wrong camera clock. In edition mode, choose **Correct capture date** from the calendar icon by the photo's date, or from the gallery selection bar. Up to 1000 visible photos, "Select all in view" included.

- **Shift by** (default): choose **Earlier** or **Later** and enter Days, Hours, Minutes and Seconds. Default: 1 hour later. Quick buttons −1 h, +1 h, −1 d and +1 d add to the shift.
- **Set exact time**: enter the correct date and time. With a reference photo (the open photo, or the first dated photo of the selection; not for "Select all in view"), the shift is derived from it and applied to every selected photo. Without one (an undated photo, "Select all in view", or a selection with no dated photo), the date and time you enter go only to the photos without a usable capture date; dated photos keep theirs. A single undated photo opens in this mode.
- The shift must be nonzero and at most ±366 days.
- A summary states the shift ("1 h 30 min later") or the time being set, and the preview shows changed/skipped counts and the first 20 old/new timestamps.
- **Apply correction (N)** applies it. If something changed meanwhile, an error offers **Preview** to refresh.

**What changes.**

- Camera time is shifted as-is: no timezone or daylight-saving logic.
- The camera's own time is kept. Before a photo's first correction Facet copies it aside; a later correction never overwrites it. On its own page a corrected photo shows **Corrected time** with the correction, such as **(+3m)**, and below it **Camera time** (**not recorded** for a photo corrected before Facet kept it, until a rescan fills it from the file; that needs a file date other than the correction). If such a photo was corrected twice before the upgrade, and **Write metadata to file** ran between the two, its file holds the first correction and the rescan records that as the camera time: Facet cannot tell the two apart. The preview table lists the camera time of each photo.
- Sorting, filtering, the timeline, scenes and bursts use the corrected time.
- Only complete `YYYY:MM:DD HH:MM:SS` or `YYYY-MM-DD[T or space]HH:MM:SS` dates are supported. A shift skips unknown, date-only, timezone/subsecond and invalid dates; an exact time set without a reference fills in only those and skips every dated photo.
- Corrected dates survive rescans and incremental viewer database exports.
- **Use file date** removes the correction and rereads the file. No file date means an unknown capture date. When the file holds one of the photo's corrections, because **Write metadata to file** put it there, the photo gets the recorded camera time instead. Without a recorded camera time it keeps that correction as its date, and the camera time stays unknown. A photo that had no date before its first correction is undated again.
- A shift adds to the time a photo has now. When some selected photos already carry a correction, the preview says how many, because the shift adds to their earlier correction. An exact time typed for one photo replaces its time, so it shows no such note.
- Applying a correction never writes the original or changes its file time. XMP export writes `exif:DateTimeOriginal`, with the camera time and the correction beside it; **Write metadata to file** puts them in the file's XMP and leaves its EXIF `DateTimeOriginal`, the camera's time, alone. A date another program wrote is kept, and comes back after **Use file date** (see [INTEROP.md](INTEROP.md)).
- All capture times are local walltime with the zone unknown.
- Burst and sequence groups are not recomputed; rerun detection if you need regrouping.

Endpoints: `POST /api/photos/capture_date/preview`, `POST /api/photos/capture_date/apply`, `DELETE /api/photo/capture_date?path=` — see [API.md](API.md).

## Organization history

Review recent edits across the library and restore earlier values. In edition mode, open **Organization history** from navigation. Each entry says what changed and shows up to six of its photos, which open in a new tab; expand it to list the changed fields photo by photo. Choose **Restore…**, then **Restore** or **Cancel**. A conflict is shown on that entry and writes nothing; a failed load offers Reload rather than pretending history is empty.

- **What is recorded:** GPS, capture dates, review decisions, stars, favorites and manual stacks. Not manual tags, files or face recognition. A confirmed culling group is one entry, its keeps and rejects together. Undoing it puts the marks back, but a burst or similar group stays marked as reviewed and does not return to the culling page, unlike a scene, bracket or panorama. What My Taste learned from the confirmation stays too.
- GPS and capture dates are shared library values. Review decisions, stars and favorites are your own.
- The assistant activity list is separate.
- **Limits.** The latest **50 entries per account**, each up to **1000 photos and 1 MiB** of values. Larger filtered review actions are split into parts; a restore covers one part. A stack replacement can cover up to 2000 photos in one entry.
- History survives restarts and incremental viewer database updates. A fresh/full viewer export starts empty. It does not sync to another database.
- **Restore is all or nothing.** It is refused if any photo's value changed since, even if changed back. Another account's private review edit does not block yours. Rescans, imports and Undo can also invalidate older entries. Changes undone from the history do not count: after undoing a later change, an earlier change to the same photos can still be restored, and redone again.
- An entry counts its photos that were deleted or are no longer visible to you; a restore covers the others, and its message counts the ones left out. A stack or a grouped photo goes back whole or not at all, and an entry with no photo left cannot be restored.
- A restore adds its own entry and marks the original as restored.
- **Keyboard undo and redo.** In edition mode, `Ctrl+Z` / `Cmd+Z` undoes the newest change still in place. An Undo snackbar on screen or a culling decision counting down goes first, unless you rated, flagged or stacked photos after it. Entries added by an undo are skipped. `Ctrl+Shift+Z` / `Cmd+Shift+Z` puts back the last undone change. A change still being saved is saved first; if that fails or takes more than 15 seconds, nothing is undone. A new change ends the redo chain, and `Ctrl+Shift+Z` does nothing while an Undo snackbar is showing or a culling decision is counting down. An entry split into parts is undone one part per key press, and the message says how many photos are left. Quick presses are carried out one after the other; a new change drops the ones still waiting, so they never undo it. Undo and redo wait up to 15 seconds for the server. After that the waiting presses are dropped, new changes are saved, and a message with **Show history** says that Facet does not know whether the change was undone. When the newest change cannot be restored, the key changes nothing and does not go on to an older change: a message says why, and **Show history** opens this list. Only an entry with no photo left is passed over. A change older than 12 hours by the server's clock, or recorded by an older version of Facet, opens this list instead, where you can still restore it. The gallery refreshes after each restore. Pressing **Undo** on the snackbar of a batch or stack change counts as an undo here too: a further `Ctrl+Z` goes on to the change before it, and `Ctrl+Shift+Z` puts the undone change back. In read-only mode the keys do nothing.

### Processing and receipts

Open **Processing and export receipts** from the user menu's **Jobs & diagnostics** submenu to inspect supported background operations, their receipt IDs, actual state and item counts. Completed jobs with unfinished items remain qualified; no queue position is invented. Cancel takes effect between files. Retry repeats the supported operation for its failed items, not an unrelated action. A failed status read offers recovery. File exports retain their own preview, destination and ownership checks; receipts describe writes already attempted, not a promise that separate file writes are globally atomic.

## Faces without names

Find unassigned faces and unnamed person groups: `Filters → Persons → Faces without names` (`faces_need_names=true`). Use + to assign a face, or name a group in People. Photos without detected faces are excluded.

Read-only users can browse this filter; assigning or naming needs edition access.

## Assigning people

The **Assign face to person** picker lists first up to 12 people you recently assigned in this browser (per signed-in identity). Other named people follow by face count in photos you can see. Search and paging cover everyone.

- A person becomes recent only after a successful assignment or manual-face save.
- Only person IDs are stored locally. Signing out clears the list.

## Refresh metadata and preview

Re-read a photo's metadata and rebuild its preview without a full rescan. Manual annotations, ratings, faces and AI scores stay. Originals are never written. Rescan if changed pixels need new scores or face detection.

- Up to 100 selected photos; whole-view selections are not supported.
- Missing source values do not clear stored ones. Without `exiftool`, only the preview is refreshed.
- A RAW file that lost more than 8 KB since its scan but shows the same picture is not refreshed: it was probably cut short by a copy that stopped. Copy it again. If a program made the complete file smaller, scan its folder with `--force`.
- Manual GPS and dates are kept.
- It is refused while another library job is running; retry later.
- Each photo saves separately; retry processes the failures.
- Until the next rescan, histograms use the new preview and colour-similarity search skips the photo.
- If the picture itself changed, the next scan of its folder scores the photo again. Until then no file size is shown.
