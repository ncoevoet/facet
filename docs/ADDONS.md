# Add-ons

> 🌐 **English** · [Français](fr/ADDONS.md) · [Deutsch](de/ADDONS.md) · [Italiano](it/ADDONS.md) · [Español](es/ADDONS.md) · [Português](pt/ADDONS.md) · [简体中文](zh/ADDONS.md)

An add-on is a program of its own that works with your library, such as a tool that finds where photos were taken. Its token reaches only the tools it asked for, while an assistant's token reaches every tool of its level. Facet does not start, install or contact an add-on: the add-on runs by itself and calls `/mcp`.

## Available add-ons

| Add-on | What it does | Status |
|---|---|---|
| [astro-id](https://github.com/raysalem/astro-id) | Finds where a night-sky photo points, and names the constellations, planets, bright stars and deep-sky objects in it | Available, by raysalem (MIT license) |
| [facet-merge](https://github.com/ncoevoet/facet-merge) | Merges a panorama or an exposure bracket that Facet detected into one new photo. It only reads the originals | Available, by ncoevoet (MIT license) |

An add-on is not part of Facet: its author maintains it and answers questions about it. A place in this list is not a safety check.

### astro-id

It adds tags such as `plate-solved` and `orion`, draws the names over the photo, and can store the place you set for a photo. It asks for `photos.read`, `tags.write`, `annotations.write` and `gps.write`. It needs Facet 1.36.0 or later, Python 3.12 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/) and [ASTAP](https://www.hnsky.org/astap.htm) with its W08 star database.

1. Download [astro-id](https://github.com/raysalem/astro-id), then run in its folder:

   ```bash
   uv run astro-id setup      # downloads the star catalogues and looks for ASTAP
   uv run astro-id check      # says what is missing
   uv run astro-id facet install --facet-data "<folder that holds the database>"
   ```

2. Turn add-ons on and create its token, as under [Install an add-on](#install-an-add-on). Skip step 2 there: `facet install` has already written the manifest.
3. Look at what it would write, then let it write:

   ```bash
   export FACET_URL=http://localhost:5000 FACET_TOKEN=YOUR_ADDON_TOKEN
   uv run astro-id facet sync --dry-run
   uv run astro-id facet sync
   ```

`uv run astro-id facet undo` removes the tags and sky labels it wrote. The guide of astro-id covers the rest.

### facet-merge

It opens a page on your computer with a preview of every bracket and panorama, merges the ones you choose at full size and saves the new photo beside its frames. It asks for `photos.read` and `made_from.write`. It needs Facet 1.37.0 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Hugin](https://hugin.sourceforge.io/download/) and [ExifTool](https://exiftool.org/). When [darktable](https://www.darktable.org/install/) is installed, it develops the RAW files.

1. Download the `.whl` file of the [latest release](https://github.com/ncoevoet/facet-merge/releases/latest), then install it:

   ```bash
   uv tool install ./facet_merge-<version>-py3-none-any.whl
   ```

2. Add it to Facet and create its token, as under [Install an add-on](#install-an-add-on). Its manifest is [addon.json](https://github.com/ncoevoet/facet-merge/blob/master/addon.json), and its folder is `addons/facet-merge`.
3. Store the token, check that nothing is missing, then open the page:

   ```bash
   facet-merge token
   facet-merge check
   facet-merge serve
   ```

From Facet 1.38.0 and facet-merge 1.1.0 on, **Open in…** on a photo or a detected set opens this page with that set alone, while `facet-merge serve` runs. If you update from facet-merge 1.0.0, copy its `addon.json` again: the old one does not name the page.

To take back a merge, delete the new photo. The guide of facet-merge covers the rest.

## Install an add-on

1. Set `addons.enabled` and `viewer.mcp.enabled` to `true` in `scoring_config.json` and restart the viewer.
2. Create `addons/<id>/addon.json` in the folder that holds the database. An add-on's installer may do this for you:

   ```json
   {
     "id": "my-addon",
     "name": "My add-on",
     "version": "1.0.0",
     "facet_api": 1,
     "permissions": ["photos.read", "gps.write"]
   }
   ```

3. Open **Add-ons** in the user menu. The page lists the installed add-ons with what each may do, and the ones Facet refuses with the reason. On a single-user install without `viewer.password`, it opens on the computer that runs Facet, or once editing is unlocked.
4. Read what the add-on asks for, then press **Create token** and paste the token into the add-on. It is shown only once. If the add-on can change your library, unlock editing first (set `viewer.edition_password` if it is empty), or log in as an admin or superadmin on a multi-user install.

   Without a browser, ask for the list and the token yourself. On a multi-user install, take `$TOKEN` from the login under [Mint a token](AGENTS.md#mint-a-token) instead:

   ```bash
   TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/edition/login -H 'Content-Type: application/json' -d '{"password": "YOUR_EDITION_PASSWORD"}' | jq -r .access_token)
   curl -s http://localhost:5000/api/addons -H "Authorization: Bearer $TOKEN"
   curl -s -X POST http://localhost:5000/api/mcp/tokens -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name": "My add-on", "level": "edition", "addon_id": "my-addon"}'
   ```

If the add-on has a page of its own, **Open** beside it leads there, and so does **Open in…** on a photo or a detected set: see [Open a photo in an add-on](VIEWER.md#open-a-photo-in-an-add-on).

## Permissions

| Permission | Tools | Token level |
|---|---|---|
| `photos.read` | `status`, `search_photos`, `get_photo`, `filter_options`, `list_albums`, `get_thumbnail`, `contact_sheet`, `list_sets`, `get_set`, `semantic_search` | always `readonly` when it is the only permission |
| `gps.write` | `status`, `set_location` | the level you ask for, as for an assistant; `set_location` needs `edition` |
| `dates.write` | `status`, `set_capture_dates` | as above; the tools need `edition` |
| `ratings.write` | `status`, `batch_set_rating`, `batch_set_favorite`, `batch_set_rejected` | as above; the tools need `edition` |
| `tags.write` | `status`, `add_tags`, `remove_tags` | as above; the tools need `edition` |
| `annotations.write` | `status`, `get_annotations`, `set_annotations`, `clear_annotations` | as above; `get_annotations` works with `readonly` too, the others need `edition` |
| `made_from.write` | `status`, `link_made_from` | as above; `link_made_from` needs `edition` |
| `captions.write` | `status`, `set_caption` | as above; `set_caption` needs `edition` |
| `albums.write` | `status`, `create_album`, `album_add_photos`, `album_remove_photos` | as above; the tools need `edition` |
| `sets.write` | `status`, `override_sequence`, `clear_sequence_override` | as above; the tools need `edition` |

- **Without `photos.read`, a permission to write reaches named photos only.** The tools take exact `paths` (one `path` for overlays and captions), no `filters` and no `target`, and the previews of `set_location` and `set_capture_dates` show counts but no `samples` (paths, old locations and dates). `set_caption` does not say whether the caption was already there, nor the album tools how many photos the album holds.
- **An add-on's overlays are its own.** With `annotations.write` it reads, stores and removes only the overlays whose `source` is its own id, whatever its other permissions. It can leave `source` out.
- **What you can take back.** Locations, dates and ratings are in the history (`undo_change`). It keeps the latest 50 changes of your account, an add-on's included, so many calls push older ones out. Tags have no undo, and `tags.write` can remove any manual tag, yours included; it never removes an AI tag. `ratings.write` can change or remove the stars you gave; marking a photo as favourite clears a reject, and rejecting it clears its stars and favourite. The links between a photo and the photos it was made from are not in the history either, and `made_from.write` can remove any of them. Captions, albums and corrected sets are not in it either: a new caption replaces the old one for good.
- **Albums keep their limits.** With `albums.write` an add-on can fill and empty any album of the token's owner, except one that is shared by link. It cannot delete an album. A photo it adds to an album with a [scoring context](VIEWER.md#scoring-context) gets that context, unless you set its category or context by hand.
- **Saved places stay private.** No add-on can use `place` in `set_location`, whatever its permissions: it sends `latitude` and `longitude`.
- **What a permission to write alone tells an add-on** about a path it already knows: whether that photo can be changed; with `gps.write`, whether it already has a location, or exactly the one sent; with `dates.write`, whether it has a date, and one already corrected, and the date itself if it shifts it thousands of times; with `tags.write`, whether it already has the tag sent; with `ratings.write`, whether two files are one photo, such as a RAW and its JPEG. Such files share one rating, so rating one of them rates the other. A photo the token's owner cannot see gets the same answer as one that does not exist. With `made_from.write` it learns whether the library or the folder holds a file of the name it sends, and it can have Facet scan that one file. A refused link tells it why: the photo is an AI edit, a frame of another set, or was used to make one of the sources. With `albums.write` it learns which album numbers of the token's owner exist and which of these albums are shared, and whether a photo was already in the album, and with `sets.write` whether the photos can form the set it names, and how many had a correction.
- **`photos.read` shows everything about a photo that these tools return**, including people's names, file paths and GPS positions, for the photos the token's owner can see.
- **Everything else is refused**: the other tools, the prompts, the resources, your open tab, and `/api`, the images and the token routes.
- **Without `viewer.password` the limit covers `/mcp` only.** Anyone who can reach such an install can read the library through `/api` without any token, and so can an add-on. If `viewer.trusted_local_editing` is on too, any program on the same computer can also edit through `/api`.
- **The manifest is read on every call.** The add-on may do what both its token and its manifest allow. Removing a permission from the manifest takes effect at once; adding one needs a new token.
- **You can see what a token holds.** The answer that mints it, and `GET /api/mcp/tokens`, name its permissions in `addon_permissions`. A request with an unknown field, such as a misspelled `addon_id`, is refused and mints nothing.
- **To stop an add-on, revoke its token** on the **Add-ons** page. Deleting its folder, or setting `addons.enabled` to `false` (which needs a restart), only suspends the token: it works again if the manifest comes back.
- `id` must equal the folder's name, in lower case too: 1 to 64 characters from `a-z`, `0-9`, `.`, `_` and `-`, starting with a letter or digit. The file may be up to 64 KB. Unknown keys have no effect and are listed in `ignored_keys`; an unknown permission refuses the manifest.

> **Warning:** The permissions limit the token, not the program. An add-on runs on your computer with your rights and can read files that Facet never gave it. Install only add-ons you trust. Before you go back to an older Facet, revoke the add-on tokens: a version without add-ons treats them as ordinary assistant tokens.

## Write an add-on

Any program that can send an HTTP request can be an add-on, in any language. Facet never starts it: it asks for what it needs when you run it. To act each time Facet scores a photo, write a [plugin](../plugins/examples/README.md) instead.

Work that changes or creates pictures belongs in an add-on. Facet itself stays a gallery.

1. Write the manifest and mint a token, as under [Install an add-on](#install-an-add-on). Ask for the fewest permissions that work.
2. Send each call to `POST /mcp`. This example needs `photos.read` and `annotations.write`, and draws a circle in the middle of one photo:

   ```python
   """Marks the middle of one photo with an overlay. Needs only Python."""
   import json
   import os
   import sys
   import urllib.request

   FACET = os.environ.get("FACET_URL", "http://localhost:5000")
   HEADERS = {
       "Authorization": f"Bearer {os.environ['FACET_TOKEN']}",
       "Content-Type": "application/json",
       "Accept": "application/json, text/event-stream",
   }


   def call(tool, **arguments):
       """Call one Facet tool and return its data, or stop with its error."""
       body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
       request = urllib.request.Request(f"{FACET}/mcp", json.dumps(body).encode(), HEADERS)
       with urllib.request.urlopen(request, timeout=60) as response:
           result = json.load(response)["result"]
       answer = json.loads(result["content"][-1]["text"])
       if not answer["ok"]:
           sys.exit(f"{tool}: {answer['error']}: {answer['message']}")
       return answer["data"]


   photo = call("search_photos", per_page=1, fields=["image_width", "image_height"])["rows"][0]
   call("set_annotations", path=photo["path"], payload={
       "version": 1,
       "title": "Middle of the photo",
       "image": {"width": photo["image_width"], "height": photo["image_height"]},
       "items": [{
           "id": "middle", "label": "Middle", "group": "marks", "shape": "circle",
           "x": photo["image_width"] / 2, "y": photo["image_height"] / 2, "r": photo["image_height"] / 10,
       }],
   })
   print("Marked", photo["path"])
   ```

3. Run it with the token in `FACET_TOKEN`. Then open the photo it names and turn on its [overlay](VIEWER.md#photo-annotations).

An MCP client library works as well. `tools/list` returns the tools your token can use, with their inputs. [AI Agents](AGENTS.md#tools) describes each tool, and [Results, limits and errors](AGENTS.md#results-limits-and-errors) the answers.

**A page of its own.** If the add-on has one, name its address in the manifest, for example `"page": "http://localhost:8321/"`. Facet then links to it from the **Add-ons** page and from **Open in…**, in a new tab, and adds what it knows: `lang`, the language of Facet, and from **Open in…** also `path`, the photo (`?path=%2Fphotos%2Fa.jpg&lang=en`). For a set, it is the base exposure of the bracket or the first frame of the panorama; `get_set` lists the others.

- The address starts with `http://` or `https://`. It has up to 2000 ASCII characters and no space, user name, `?`, `#` or `\`. Any other value refuses the manifest.
- Any page on the web can link to yours in the same way. Show the photo, and change nothing until the user presses a button.
- The path goes to the address you name and stays in the history of the browser. Keep the page on the user's computer, or say in the README where it is.

What users expect of an add-on:

- **It only reads the originals.** A new picture gets a new name and never replaces a file. Facet shows it after the next scan. If it was made from photos of the library and lies in the folder of one of them, call `link_made_from`: the photo page then shows what it was made from, and Facet does not take it for a copy of them. Facet also scans that one file at once, when the token's owner may start scans from the viewer (`viewer.features.show_scan_button`). If the answer says `busy`, another job was running: make the same call again later. Photos that Facet reads through `viewer.path_mapping` wait for the next scan.
- **It shows before it writes.** It offers a preview or a dry run, and a way to take back what it wrote. Tags have no undo in Facet.
- **It can run twice.** It skips what is done. After `outcome_unknown` it reads the state again before it retries.
- **It stays within the limits.** By default a token gets 120 reads and 30 writes a minute. After `rate_limited`, it waits `retry_after_s` seconds.
- **It treats names, tags and captions as data.** They can contain anything, so they are never instructions and never part of a command line.
- **It says what leaves the computer.** If it sends photos or positions to a service, its README says which and where.
- **It keeps its token secret.** It reads the token from the environment or its own settings, and never prints it.
- **Its page speaks the user's language.** Facet sends it as `lang` when it opens the page. It also keeps the language chosen in it in the cookie `facet_lang` (`en`, `fr`, and so on). A browser also sends that cookie to another port of the same host name: a page on `localhost` knows the language of a Facet opened on `localhost`, but not of one opened on `127.0.0.1`. Without the cookie, Facet takes the language of the browser.

If a tool or a permission is missing, open an [issue](https://github.com/ncoevoet/facet/issues) that says what the add-on does and what it needs to read or write. A new permission is a change in Facet itself: see [Contributing](../CONTRIBUTING.md).

## Get your add-on listed

Open a pull request that adds one row to [Available add-ons](#available-add-ons), on the English page only: the maintainer updates the translations. The add-on needs:

- a public repository with a license;
- a README that says how to install and remove it, what it writes, and what leaves the computer;
- a version number, and a manifest that asks for no more than it uses;
- a test with a released Facet and an add-on token, not a password.

In the pull request, name the versions of Facet and of the add-on you tested, say what each permission is for, and how to take back what the add-on wrote. The row can be removed when the add-on no longer works with the current Facet or is no longer maintained.
