# Installation

> 🌐 **English** · [Français](fr/INSTALLATION.md) · [Deutsch](de/INSTALLATION.md) · [Italiano](it/INSTALLATION.md) · [Español](es/INSTALLATION.md) · [Português](pt/INSTALLATION.md) · [简体中文](zh/INSTALLATION.md)

Facet runs on your own machine. Pick the section that matches your setup and copy the
block. The [Advanced](#advanced) part is only for when you need it.

## Which install is for me?

Both routes run the same Facet; they trade simplicity of installation against
performance. Pick the one that fits you.

| | Docker | Without Docker |
|---|---|---|
| Installing | One command: everything comes in the image | `install.sh` (Linux, macOS), the macOS app or the Windows installer builds a Python environment on the machine |
| [Updating](#updating) | Pull the new image | Update the code and run `install.sh` again, or install the new macOS app or Windows installer |
| Performance | A container sits between Facet and your files and graphics card; on Windows it runs inside WSL2 | Facet uses the machine's graphics card and files directly |

| Your situation | Go to |
|----------------|-------|
| Windows, Linux or an Intel Mac, in a container | [Install with Docker](#install-with-docker) |
| Windows, macOS or Linux, without containers | [Install without Docker](#install-without-docker) |
| A Mac with Apple silicon, without a terminal | [macOS app](#macos-app) |
| A NAS, or a server you want to reach from other machines | [Deployment](DEPLOYMENT.md) |

## Which profile fits my hardware?

A *profile* is a set of AI models sized for your machine. You pick one at install and can
change it later.

| Your hardware | Profile | What you get |
|---------------|---------|--------------|
| No graphics card | `legacy` | Scoring, faces, culling and search work, just slower. Written captions, critiques and tags from a vision model need `12gb` or more, or a [remote server](CONFIGURATION.md#vlm-backend). |
| NVIDIA card, 6–11.5 GB | `8gb` | The `legacy` models, run on the graphics card. |
| NVIDIA card, 11.5–14 GB | `12gb` | The same models as `16gb`, run in more passes. |
| NVIDIA card, 14–20 GB | `16gb` | The strongest scoring, plus AI tags and captions. |
| NVIDIA card, 20 GB or more | `24gb` | The largest models, plus written composition explanations. |
| Apple Silicon Mac (M1–M4) | picked for you | Uses the Mac's graphics cores; profile sized from memory. |

Not sure how much memory your card has? Use the *Auto-detect* block below.

## Install with Docker

You need [Docker](https://docs.docker.com/get-started/get-docker/). With an NVIDIA card you
also need the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html).
On Windows that means running Facet inside WSL2
([step-by-step guide](DEPLOYMENT.md#windows-wsl2-with-an-nvidia-gpu)).

On Linux, after installing the Container Toolkit, register it with Docker and restart the daemon:

```bash
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu24.04 nvidia-smi
```

The second command must print your card. If it fails, the GPU blocks below will not work either.

Each block starts from scratch. Pick **one**.

### Auto-detect my hardware

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # open .env and set PHOTOS_DIR to your photo folder
docker compose up -d
```

Open <http://localhost:5000>.

### No graphics card

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # open .env and set PHOTOS_DIR to your photo folder
docker compose -f docker-compose.yml -f docker-compose.legacy.yml up -d
```

Open <http://localhost:5000>.

### 8 GB graphics card

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # open .env and set PHOTOS_DIR to your photo folder
docker compose -f docker-compose.yml -f docker-compose.8gb.yml up -d
```

Open <http://localhost:5000>.

### 16 GB graphics card

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # open .env and set PHOTOS_DIR to your photo folder
docker compose -f docker-compose.yml -f docker-compose.16gb.yml up -d
```

Open <http://localhost:5000>.

### 24 GB graphics card

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # open .env and set PHOTOS_DIR to your photo folder
docker compose -f docker-compose.yml -f docker-compose.24gb.yml up -d
```

Open <http://localhost:5000>.

### Older NVIDIA card (Maxwell, Pascal, Volta)

The GPU blocks above and `docker-compose.gpu.yml` pull `ghcr.io/ncoevoet/facet:latest-cuda`,
which covers `sm_75`-`sm_120` (Turing through Blackwell).

For a Maxwell, Pascal (GTX 900/10-series) or Volta (e.g. Titan V) card, edit the `image:`
line in the compose file you used (`docker-compose.8gb.yml`, `.12gb.yml`, `.16gb.yml`, `.24gb.yml` or
`.gpu.yml`) before `docker compose up -d`:

- from `ghcr.io/ncoevoet/facet:latest-cuda`
- to `ghcr.io/ncoevoet/facet:latest-cuda-legacy` (`sm_50`-`sm_90`, Maxwell through Hopper)

This `-cuda-legacy` image tag is unrelated to `docker-compose.legacy.yml`, which selects
the CPU-only `legacy` profile. Cards older than Maxwell (Kepler, Fermi) have no CUDA
image: use the [No graphics card](#no-graphics-card) block.

### Everyday commands

The gallery is empty until you score your photos. Inside Docker your photo folder is
always `/data/photos`:

```bash
docker compose exec -u facet facet python facet.py /data/photos   # score your photos
docker compose logs -f                                            # watch what it is doing
docker compose down                                               # stop it
```

Always add `-u facet` to `docker compose exec`. A plain `exec` runs as root and can leave
root-owned files (a model download, for example) that the viewer cannot read afterwards.
Every `python facet.py …` or `python database.py …` command in these docs takes the same
prefix in Docker, and every path in it is a path inside the container.

To start again, re-run the `docker compose … up -d` line you used above. If you use the
GPU blocks, [put the `-f` list in `.env`](#more-photo-folders-and-local-overrides) so a
plain `docker compose up -d` is enough.

To scan from the browser instead, declare the folder in `./facet-config/scoring_config.json`.
Add these keys to its `viewer` block, beside the `edition_password` already there:

```json
{
  "viewer": {
    "scan_directories": ["/data/photos"],
    "features": {
      "show_scan_button": true
    }
  }
}
```

Use the path inside the container (`/data/photos`), not the host path. Run
`docker compose restart facet` (the viewer reads the file only when it starts), then unlock editing in the user menu with the edition
password (`docker compose logs facet` shows the one printed at the first start). **Scan photos to get started** then appears on the empty gallery. See
[Scan Trigger](VIEWER.md#scan-trigger).

## Install without Docker

### Linux

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

`install.sh` requires Node.js **24.15.0 or newer within 24.x** and npm for the gallery build;
it checks these before installing packages. It detects your graphics card, installs the
matching packages and builds the web gallery. Then, each time:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # score your photos
python viewer.py                       # start the gallery
```

Open <http://localhost:5000>.

### macOS app

Facet.app is a menu-bar app for Apple silicon Macs on macOS 15 or later. It sets Facet up the
first time it opens, then keeps the gallery running in the background.

**Getting the app.** GitHub Releases after 1.31.0 carry the disk image,
`Facet-<version>-<commit>.dmg`, among their assets, with its checksum in `SHA256SUMS`. `gh attestation verify Facet-<version>-<commit>.dmg --repo ncoevoet/facet` checks that this repository's release workflow built it. To build one yourself, use
`macos/build-app.sh`, which needs the Xcode Command Line Tools (`xcode-select --install`) and a
built client (`cd client && npm ci && npm run build`, with Node.js 24). It packages the committed
tree and writes `macos/out/Facet-<version>-<commit>.dmg`.

**First open.** Open the disk image and drag Facet into Applications. The app is not notarized,
so macOS blocks a copy that was downloaded: open it once, then choose **Open Anyway** in System
Settings, Privacy & Security. A window then walks through setup. It downloads the packages Facet
needs (about 450 MB, 1.5 GB once installed), asks for your photo folders and checks the GPU. The
first scan also downloads the models, 4 to 16 GB depending on the Mac's memory.

| Folder | What it holds |
|---|---|
| `~/Library/Application Support/Facet/venv` | the Python environment, built again when an update changes Facet's dependencies or the app is moved |
| `~/Library/Application Support/Facet/library` | the database (`photo_scores_pro.db`) |
| `~/Library/Application Support/Facet/config` | `scoring_config.json` |
| `~/Library/Application Support/Facet/models`, `huggingface`, `torch` | the downloaded models |
| `~/.insightface` | the face models, where InsightFace always keeps them (about 300 MB) |
| `~/Library/Logs/Facet` | `setup.log`, `viewer.log` and the previous run's `viewer.previous.log` |

**Every day.** The camera icon in the menu bar opens the gallery, adds folders, scans them all
and shows the logs. The gallery answers on this Mac only, on the port it used last when that is
still free, else on the first port from 5000 that nothing else listens on (AirPlay, or a viewer
you started in a terminal, often holds 5000). The app turns on `viewer.trusted_local_editing`, so the browser it opens can edit and start scans without a password. It also gives the gallery a key that only your user account can read (`access.key` in its data folder): the menu opens the gallery with it once, your browser keeps it as a cookie, and any request without it is refused with a note to open Facet from the menu bar. That shuts out other devices, the other accounts on this Mac and web pages that try to reach the gallery, while assistants keep using their own tokens on `/mcp`. **Open Facet** uses your default browser; another browser shows that note. If you set `viewer.password` or `viewer.edition_password`, the trust turns off and the menu can no longer start scans or follow them, so start them from the browser. Adding a folder restarts the gallery; if a scan is running, the restart waits until that scan finishes. Apple Photos libraries are
skipped: point Facet at ordinary photo folders.

**Updating.** Once a day the app asks GitHub for the latest release, and the menu offers **Update to Facet …** when there is one; **Check for Updates…** asks right away. The update downloads the release's disk image, checks it against the release's `SHA256SUMS`, its bundle ID, version and signature, swaps the app and opens it again; any failed check keeps the installed app. Turn the daily check off with `defaults write io.github.ncoevoet.facet AutomaticUpdateChecks -bool false`. Dragging the new version over the old one works too. When an update needs a new environment, the
setup window opens at the download step; your library, config and models stay. The app is signed
ad hoc, so macOS may ask again for access to protected folders such as Documents after an update. Facet checks again for a running scan just before installing. If the menu cannot check scan status (for example, because you set a viewer password), wait for scans to finish, quit Facet, then install the update manually.

**Uninstalling.** Quit Facet from its menu, delete the app, then delete
`~/Library/Application Support/Facet`, `~/Library/Caches/Facet` and `~/Library/Logs/Facet`.
Delete `~/.insightface` too, unless another Facet install on this Mac still uses it.

### macOS from a clone

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

On Apple Silicon this uses the graphics cores automatically. Then, each time:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # score your photos
python viewer.py                       # start the gallery
```

Open <http://localhost:5000>.

> **Port 5000 is already taken?** macOS uses it for AirPlay. Run
> `python viewer.py --port 5001` and open <http://localhost:5001>.

### Windows

A per-user installer (MSI) sets Facet up without administrator rights:

| Folder | What it holds |
|---|---|
| `%LOCALAPPDATA%\Facet\app` | the program, replaced on upgrade |
| `%LOCALAPPDATA%\Facet\venv` | the Python environment, built when the installer finishes |
| `%LOCALAPPDATA%\Facet\data` | the database (`photo_scores_pro.db`) and logs |
| `%LOCALAPPDATA%\Facet\config` | `scoring_config.json` |

**Getting the installer.** No release ships one yet. Build it from a clone with
`installer\build-msi.ps1` (it needs WiX 3.14, `uv` and a built client, and says where to get
WiX), or download the `facet-msi` artifact of a *Windows install (MSI)* workflow run. Building
needs Node.js 24.15.0 or newer within 24.x for the client.

**First start.** The installer starts the Python environment setup as soon as it finishes. The environment is about 6 GB, and uv's download cache
(`%LOCALAPPDATA%\uv\cache`) takes about as much again. The *Facet* Start-menu entry runs setup
if it never completed, and again after an upgrade that changes Facet's dependencies. It picks
the PyTorch build for your NVIDIA card and driver the way `install.sh` does, or the CPU build
without an NVIDIA card. If the GPU build it installed cannot reach the card, setup stops and
says so: update the driver, or run `Setup-Facet.ps1 -Force -Cpu`.

If the viewer cannot start (port in use, setup failure, no answer after 90 s), the Start-menu
window shows the error and waits for Enter. After 90 s without an answer the viewer is left
running and may still come up.

**Every day:**

```powershell
cd "$env:LOCALAPPDATA\Facet\app\installer"
.\Scan-Facet.ps1 "\\NAS\Photos"   # score photos; extra arguments go to facet.py
.\Start-Facet.ps1                # the gallery, at http://localhost:5000
.\Stop-Facet.ps1                 # stop the gallery and any scan
```

The gallery answers on this computer only. `Start-Facet.ps1 -Lan` opens it to other
devices, and refuses to start until `viewer.password` is set in the config.

**One spelling per folder.** Facet stores each photo under the path it was scanned by, so
`\\NAS\Photos` and the same share mapped as `Z:\` are two different folders to it: scanning
both adds every photo twice. Pick one and keep it.

**Managed computers.** The shortcuts run Facet's unsigned PowerShell scripts with `-ExecutionPolicy Bypass`. An execution policy set by Group Policy overrides that, so on a managed PC the scripts may not run; ask its administrator to allow them.

**Uninstalling** (Settings, Apps) stops Facet and removes the program, its shortcuts, the Python
environment and ExifTool (under a custom `FACET_HOME` too), and keeps `data` and `config`.
Anything it cannot delete is listed in `data\logs\uninstall.log`. uv's download cache
(`%LOCALAPPDATA%\uv\cache`) and the downloaded models stay (`.cache`, `.insightface` in your
user folder). An upgrade keeps a custom install folder, and sets the environment up again only
when Facet's dependencies changed.

**Moving a library from Docker.** The database stores each photo's full path, and the
Windows install sees the same photos under another one (`\\NAS\Photos\...` rather than
`/data/photos/...`). Copy the database into `data`, stop Facet, then rewrite the paths,
with a dry run first:

```powershell
cd "$env:LOCALAPPDATA\Facet\app"
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos" --dry-run
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos"
```

It keeps a copy of the database (`photo_scores_pro.db.before-rewrite-<time>`), refuses to merge
a photo already scanned under the new path, and empties the vector index, which
`..\venv\Scripts\python.exe database.py --db ..\data\photo_scores_pro.db --populate-vec`
rebuilds. Undo history from before the move no longer applies. These commands assume the
default install folder. An old and a new prefix where one lies inside the other (for example
`D:\Photos` to `D:\Photos\new`) are refused; go through a temporary prefix.

Docker works on Windows too; for an NVIDIA card, follow the [WSL2 guide](DEPLOYMENT.md#windows-wsl2-with-an-nvidia-gpu).

## Updating

Make a copy of the library first. A new version can change its format, and an older Facet may not
read it afterwards. Let a running scan finish.

**Docker**, in the `facet` folder:

```bash
docker compose exec -u facet facet python database.py --backup   # copy the library
git pull                                                         # new compose files
docker compose pull                                              # new image
docker compose up -d                                             # restart on it
```

- Started with a `-f` list? Give every command the same list, or [set it once in `.env`](#more-photo-folders-and-local-overrides).
- `git pull` refuses because you edited a compose file, for example its `image:` line? Run
  `git stash`, then `git pull`, then `git stash pop`.
- The scan log says `Permission denied` for a model? An earlier command ran as root (a plain
  `exec`, without `-u facet`) and left model files that only root can change. Give them to
  `facet`, once:
  ```bash
  docker compose exec -u root facet chown -R facet:facet /home/facet/.cache /home/facet/.insightface /app/pretrained_models
  ```

**Linux or macOS, from a clone.** Stop the viewer, then:

```bash
venv/bin/python database.py --backup   # copy the library
git pull
bash install.sh                        # new packages and gallery
venv/bin/python viewer.py              # start the gallery
```

**macOS app.** Choose **Update to Facet …** in its menu ([details](#macos-app)). For a copy, quit
Facet and duplicate its `library` folder first.

**Windows.** Quit Facet, copy its `data` folder, then run the new installer over the old one
([details](#windows)).

The copy is written next to the library as `photo_scores_pro.db.backup-<time>`; the last three are
kept. The first start of a new version can take a few minutes on a large library while it converts
it: see [Upgrading from 1.33 or earlier](DEPLOYMENT.md#upgrading-from-133-or-earlier).

**To go back,** stop Facet and install the older version first (in a clone, for example
`git checkout v1.33.1`, then `bash install.sh`): a new version would convert the library again at its next
start. Then delete `photo_scores_pro.db-wal` and `photo_scores_pro.db-shm` if they are there, and copy the
backup over `photo_scores_pro.db`. Left there by an upgrade that was killed, the two files would damage it.
In a clone, run `git checkout master` before the next `git pull`.

## First run: what to expect

- **A download.** The first scan fetches the models for your profile: about 3.8 GB for
  `legacy`, 3.8 GB for `8gb`, 11.4 GB for `12gb`/`16gb`, 16.2 GB for `24gb`
  ([Download sizes](#download-sizes)). This happens once.
- **No setup to scan.** Facet creates its database on the first scan.
- **Read-only until you set a password.** To edit (rate, cull, albums, people), set
  `viewer.edition_password` in `scoring_config.json` and restart the viewer. With the
  bundled `docker-compose.yml`, the image generates one on first start.
- **Your photos are not modified.** Scanning only reads them. Writing ratings and keywords
  back to files is a separate opt-in ([Interop](INTEROP.md)).
- **Time.** A first scan of a large library takes a while, longer on a processor than on a
  graphics card. You can browse the gallery while it runs.

## Check it worked

```bash
python facet.py --doctor                             # without Docker
docker compose exec -u facet facet python facet.py --doctor   # with Docker
```

This prints your graphics card, the chosen profile and anything missing. While the gallery
runs, <http://localhost:5000/health> answers `ok`.

Something wrong? See [Troubleshooting dependency conflicts](#troubleshooting-dependency-conflicts)
and [GPU detection issues](#gpu-detection-issues).

---

# Advanced

Optional: what the install does, how to change it, and the dependency reference.

- [Docker settings you can change](#docker-settings-you-can-change)
- [Choosing the profile yourself](#choosing-the-profile-yourself)
- [Install by hand, without install.sh](#install-by-hand-without-installsh)
- [install.sh options and Makefile shortcuts](#installsh-options-and-makefile-shortcuts)
- [exiftool](#exiftool)
- [ONNX Runtime for face detection](#onnx-runtime-for-face-detection)
- [OpenCV headless build](#opencv-headless-build)
- [GPU face clustering with RAPIDS cuML](#gpu-face-clustering-with-rapids-cuml)
- [Apple Silicon (Metal/MPS)](#apple-silicon-metalmps)
- [Download sizes](#download-sizes)
- [Dependencies](#dependencies)
- [Feature requirements](#feature-requirements)
- [Troubleshooting dependency conflicts](#troubleshooting-dependency-conflicts)
- [Angular client](#angular-client)

## Docker settings you can change

Deploy settings live in `.env` (copy `.env.example`):

| Key | Default | Purpose |
|-----|---------|---------|
| `PHOTOS_DIR` | `./photos` | Host folder mounted read-write at `/data/photos` (so XMP sidecars can be written) |
| `PORT` | `5000` | Host port for the gallery |
| `FACET_VRAM_PROFILE` | `auto` | `auto`, `legacy`, `8gb`, `12gb`, `16gb`, `24gb`; overrides `models.vram_profile` |
| `DB_PATH` | `/app/data/photo_scores_pro.db` | Database path in the container, on the `./data` bind mount |
| `FACET_RETRAIN_THRESHOLD` / `FACET_RETRAIN_IDLE_S` | config's `auto_retrain` | Personal-ranker retrain trigger, for heavy raters |
| `HF_TOKEN` | unset | Optional Hugging Face token, passed to the container. Without it, model downloads are anonymous and print an "unauthenticated requests" notice |
| `COMPOSE_FILE` | unset | Compose files to load for every `docker compose` command; see [More photo folders and local overrides](#more-photo-folders-and-local-overrides) |

A change to `.env` or a compose file takes effect with `docker compose up -d`. `docker compose restart` does not apply it.

`scoring_config.json` is your **override**. The shipped values live in
`config/scoring_config.default.json` inside the image. Your file only holds what you
changed; everything else keeps the shipped value and follows upgrades. See
[Configuration](CONFIGURATION.md#defaults-and-your-override) and
[the full key reference](CONFIGURATION.md).

On first run, `docker-entrypoint.sh` creates `./facet-config/scoring_config.json`:

- `docker-compose.yml` bind-mounts it as `FACET_CONFIG=/config/scoring_config.json`, so
  config changes made in the viewer survive `docker compose down && up`.
- Under compose, it contains a generated `viewer.edition_password`, printed once in
  `docker compose logs facet`. A plain `docker run` without `FACET_CONFIG` creates an empty
  override and no password.
- An existing file is never overwritten, and its owner and mode are left alone.

### More photo folders and local overrides

`PHOTOS_DIR` mounts one folder. For more folders, or any other local change, create
`docker-compose.override.yml` next to `docker-compose.yml`. Compose merges it in
automatically, but only when you run plain `docker compose` with no `-f`:

```yaml
services:
  facet:
    volumes:
      # Same path as the Immich container sees, so the Immich path map needs no rewriting.
      - type: bind
        source: /mnt/photos
        target: /usr/src/app/external
        read_only: true
      - type: bind
        source: /mnt/archive
        target: /data/archive
        read_only: true
```

- Use `read_only: true` for a folder that another tool syncs (Syncthing, icloudpd, Lightroom).
  Facet can write XMP sidecars next to the photos, and a sidecar written there spreads to
  every machine that syncs the folder. Facet cannot write sidecars to a read-only folder.
- Once `viewer.scan_directories` is set (see [Everyday commands](#everyday-commands)), the
  viewer answers 404 for any photo outside it. Add every extra mount to that list, with the
  container paths: `["/data/photos", "/usr/src/app/external", "/data/archive"]`.
  In multi-user mode the list is `users.<name>.directories`.
- Scan each folder with its container path:
  `docker compose exec -u facet facet python facet.py /data/archive`.
- For Immich, see [How the two see the same file](IMMICH.md#how-the-two-see-the-same-file).

The `-f docker-compose.yml -f docker-compose.8gb.yml` lines above turn automatic loading
off, so the override file is skipped without any warning. To avoid that, set the file list once in `.env`
and use plain `docker compose` from then on:

```bash
# .env — pick the GPU file you use; use ; instead of : on Windows
COMPOSE_FILE=docker-compose.yml:docker-compose.8gb.yml
```

Add `:docker-compose.override.yml` to the end of that line once the override file exists.
Compose stops with an error when a listed file is missing.

Then `docker compose up -d`, `docker compose exec -u facet facet …` and `docker compose logs -f`
all use the same stack.

### Container file ownership

Facet only `chown`s and `chmod`s a `scoring_config.json` it created itself.

One exception: if an existing config is not **readable** by the container's `facet` user
(uid 1000), the entrypoint takes ownership of it and says so on stderr. An unreadable
config would lock you out of the UI. To keep ownership, make it readable instead:
`chmod o+r facet-config/scoring_config.json`.

Under rootless Podman/Docker, your file is owned by a uid the container's `facet` user
cannot become. Make it **writable by the container user while you keep ownership**:

```bash
# 100999 = the host subuid the in-container facet user (uid 1000) maps to;
# read yours off a file the container already made: stat -c %u facet-config/.facet_secret
chown "$USER":100999 facet-config/scoring_config.json
chmod 664 facet-config/scoring_config.json
```

The file stays yours and editable, and Facet's writes keep it that way. Alternatives:
`podman unshare chown` to edit a container-owned file, or with Podman
`--userns=keep-id:uid=1000,gid=1000` so the container user *is* you.

> **Warning — upgrading from an older compose file.** Earlier versions mounted
> `- ./scoring_config.json:/app/scoring_config.json`. The shipped compose file no longer
> does. If you adopt the new one, **move your config across first**, or your weights,
> categories and viewer password stop being read:
>
> ```bash
> mkdir -p facet-config && cp scoring_config.json facet-config/scoring_config.json
> ```
>
> If you keep your own `docker-compose.yml` with the old mount, `./facet-config` is seeded
> from that file and nothing is lost.
>
> A carried-across config is a full copy of the old defaults. It still works, but your
> edits are hard to spot. Run `python database.py --compact-config` (Docker:
> `docker compose exec -u facet facet python database.py --compact-config`) to reduce it to what you
> changed. It makes a `0600` backup first and resolves to the same configuration.

Model caches live in named volumes (`facet-hf-cache`, `facet-torch-cache`,
`facet-insightface`, `facet-pretrained`) and survive restarts. `docker compose down -v`
deletes them and forces a re-download.

The image bundles `exiftool` but **not** darktable. The viewer's RAW/darktable-profile
download stays off unless you add a `darktable-cli` binary to the image.

## Choosing the profile yourself

- `docker-compose.legacy.yml`, `docker-compose.8gb.yml`, `docker-compose.12gb.yml`, `docker-compose.16gb.yml`,
  `docker-compose.24gb.yml` each set `FACET_VRAM_PROFILE`; the GPU ones also reserve the
  NVIDIA device.
- `docker-compose.gpu.yml` reserves the GPU and leaves the profile to the config's
  `vram_profile` (default `auto`).

Three images are published:

| Image | Contents | Unpacked |
|-------|----------|----------|
| `ghcr.io/ncoevoet/facet:latest` | Slim CPU build | 3.63 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda` | CUDA 12.8, PyTorch `sm_75`-`sm_120` (Turing–Blackwell, incl. RTX 50-series); default for `8gb`/`12gb`/`16gb`/`24gb` | 10.5 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda-legacy` | CUDA 12.6, PyTorch `sm_50`-`sm_90` (Maxwell, Pascal, Volta–Hopper); see [Older NVIDIA card](#older-nvidia-card-maxwell-pascal-volta) | 8.8 GB |

- Both CUDA images ship `onnxruntime-gpu` (1.26.0, CUDA 12) instead of `onnxruntime`, so
  face detection runs on the GPU. The CPU image keeps `onnxruntime`.
- All three are `linux/amd64` only. Docker on ARM is not supported yet, a local build included
  ([why](DEPLOYMENT.md#running-the-published-image)). On an Apple Silicon Mac,
  [install without Docker](#install-without-docker).
- `docker compose build` (or `up --build`) builds from this repository. Build args:
  `BASE_IMAGE`, `STRIP_TORCH`, `REQUIREMENTS_LOCK`, `ORT_GPU_VERSION`
  (see the `Dockerfile`).

Without Docker, use the environment variable or the config key:

```bash
FACET_VRAM_PROFILE=8gb python facet.py /path/to/photos
```

The thresholds `auto` uses are in
[Configuration › VRAM auto-detection](CONFIGURATION.md#vram-auto-detection).

## Commercial install and the restricted packages

`insightface` and `pyiqa` (plus `openai-clip`, `facexlib` and `onnxruntime`, which only they
need) ship model weights under non-commercial terms. They are not in the base install. They
live in the `faces-insightface` and `iqa` extras and in `requirements.restricted.txt` (plus
`requirements.restricted.lock.txt` and `requirements.legacy.restricted.lock.txt` for Docker).

> **Breaking change.** `pip install -e .` and `pip install -r requirements.txt` alone no
> longer include insightface or pyiqa. Use `pip install -e .[all]` or
> `pip install -r requirements.txt -r requirements.restricted.txt`. `install.sh` and the
> default Docker image install both.

| Goal | Command |
|------|---------|
| Everything (default) | `bash install.sh`, or `pip install -e .[all]` |
| Commercial-safe | `bash install.sh --commercial` |
| Commercial-safe, by hand | `pip install -r requirements.txt`, then `pip install mediapipe==0.10.33 --no-deps` and `pip install -e .[commercial]` |
| Commercial-safe, Docker | `docker build --build-arg FACET_LICENSING=commercial .` |

- `pip install -e .[all]` and the `faces-insightface` extra install the CPU `onnxruntime`.
  On a CUDA machine, follow with the GPU command from
  [ONNX Runtime for face detection](#onnx-runtime-for-face-detection). `bash install.sh`
  and the CUDA images already do.
- Always install `mediapipe` with `--no-deps`, or its `opencv-contrib-python` double-installs
  the `cv2` namespace. The `commercial` extra declares its runtime dependencies (`absl-py`,
  `flatbuffers`, `matplotlib`).
  Where 0.10.33 has no wheel (ARM Windows or Linux, Intel Macs), run `pip uninstall mediapipe` instead and do not install matplotlib for it.
- `python-ofiq` (OFIQ face-quality bindings) has wheels for Linux x86-64 and macOS arm64
  only. Install it by hand with `pip install python-ofiq` where available.

Installing commercially does not switch the mode. Set it in your override:
`{ "licensing": { "mode": "commercial" } }`. The Docker build argument also sets
`FACET_LICENSING_MODE=commercial`. `python facet.py --doctor` shows the active licence
mode and, in commercial mode, the components a scan would load (YuNet, SFace, Q-ReAlign).

## Install by hand, without install.sh

Requires Python 3.12 (3.10+ works) and Node.js 24.15.0 or newer within 24.x for the gallery build.

```bash
# 1. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate

# 2. Install PyTorch first, matching your CUDA version:
#    cu128 = CUDA 12.8+/13.x, cu126 = 12.6-12.7, cu124 = 12.4-12.5, cu118 = 11.8-12.3.
#    Your CARD matters too: Maxwell/Pascal/Volta (GTX 900/10-series, Titan V) need cu126,
#    even on a CUDA 12.8 driver. Check: `nvidia-smi --query-gpu=compute_cap --format=csv`
#    Unsure? See https://pytorch.org/get-started/locally/, but not cu135: it has no version below 2.16.
#    Keep the version limits: PyTorch 2.16 and newer cannot load LIQE, TOPIQ NR-Face or SAMP-Net.
pip install "torch<2.16" "torchvision<0.30" --index-url https://download.pytorch.org/whl/cu128

# 3. Install the rest in one go so pip resolves the whole graph
pip install -r requirements.txt -r requirements.restricted.txt
# No graphics card (x86-64 Windows or Linux): also add OpenVINO, for a much faster subject detection:
# pip install -r requirements.cpu.txt

# 4. CUDA only, AFTER step 3: swap in the GPU ONNX Runtime (match your PyTorch CUDA build)
pip uninstall -y onnxruntime onnxruntime-gpu
pip install "onnxruntime-gpu>=1.19.0,<1.27"   # CUDA 12.x PyTorch (cu124, cu126, cu128)
# CPU only, or CUDA 11.8 (cu118): keep what step 3 installed, or reinstall it with
# pip install "onnxruntime>=1.15.0"

# 5. AFTER steps 3 and 4: keep only the headless OpenCV build (the GUI one needs libGL.so.1)
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"

# 6. Build the web gallery
cd client && npm ci && npm run build && cd ..

# 7. Run it
python facet.py /path/to/photos
python viewer.py
```

Step order matters: packages that share files (`onnxruntime`/`onnxruntime-gpu`,
`opencv-python`/`opencv-python-headless`) are won by whichever installs last.
`install.sh` applies the card floor and both swaps automatically.

Verify the environment:

```bash
python -c "import torch, cv2, fastapi, insightface, open_clip, pyiqa, numpy, scipy, sklearn, PIL, imagehash, rawpy, tqdm, exifread; print('All imports successful')"
```

Errors? See [Troubleshooting dependency conflicts](#troubleshooting-dependency-conflicts).

## install.sh options and Makefile shortcuts

`install.sh`:

1. checks Node.js 24.15.0+ (24.x) and npm unless `--skip-client` is set, then finds a Python 3.10+ and creates the `venv`;
2. detects the OS and GPU (Apple Silicon → Metal, otherwise `nvidia-smi` → matching CUDA build);
3. installs PyTorch, `requirements.txt`, `transformers` and `accelerate`, plus `requirements.cpu.txt` with the CPU build of PyTorch;
4. swaps in the right [ONNX Runtime](#onnx-runtime-for-face-detection) and the
   [headless OpenCV build](#opencv-headless-build);
5. checks for `exiftool`, builds the Angular client and verifies every import (exit status 1 if one fails).

Updating the code and rerunning `install.sh` rebuilds the gallery even when `client/dist` already exists. The build uses the committed lockfile (`npm ci`) and a temporary directory before replacing the served client. A dependency or compilation failure leaves the previous frontend in place and exits non-zero. If publishing fails, the installer restores the previous frontend; if restoration also fails, it prints the retained backup directory for recovery.

| Flag | Effect |
|------|--------|
| `--cpu` | Force CPU-only PyTorch (no CUDA) |
| `--cuda VERSION` | Override the detected CUDA version (e.g. `--cuda 12.8`) |
| `--skip-client` | Skip Node/npm checks and the Angular frontend build; keep the current frontend |
| `--no-uv` | Use pip instead of uv |
| `--commercial` | Commercial-safe install: skips insightface, pyiqa and ONNX Runtime, installs mediapipe with `--no-deps`; set `licensing.mode` to `commercial` yourself |

The installer uses the active virtual environment for package installation and checks. It records an explicit `--cpu` choice for `--doctor`. The default installation keeps headless OpenCV as the sole `cv2` provider, so `pip check` may report that InsightFace or facexlib requires `opencv-python` even when `import cv2` succeeds.

| Make target | Runs |
|-------------|------|
| `make install` / `make install-cpu` | `install.sh`, auto-detected or CPU-only |
| `make client` | Rebuild the Angular frontend |
| `make doctor` | `python facet.py --doctor` |
| `make run` | `python viewer.py` |
| `make up` / `make up-gpu` | `docker compose up`, CPU or NVIDIA |
| `make test` / `make test-cov` | pytest, with or without coverage |
| `make clean` | Remove `venv`, `client/dist`, `client/node_modules` |

## exiftool

exiftool gives the best EXIF extraction for every format. Without it Facet falls back to
`exifread` (handles all RAW formats), then to PIL (JPEG/TIFF/DNG only).

| OS | Command |
|----|---------|
| Ubuntu/Debian | `sudo apt install libimage-exiftool-perl` |
| macOS | `brew install exiftool` |
| Windows | Download from [exiftool.org](https://exiftool.org/) |

## ONNX Runtime for face detection

Face detection (InsightFace) runs on ONNX Runtime: `onnxruntime` (CPU) or
`onnxruntime-gpu` (CUDA). The two share the `onnxruntime/` directory, so only one can be installed; the last one
pip installs wins. `insightface` depends on the CPU build, so installing it
(`requirements.restricted.txt`, `pip install -e .[all]`, the `faces-insightface` extra)
brings the CPU build back. On a CUDA machine, install the GPU package **after** those,
removing both names first.

`bash install.sh` does this on x86_64 with a CUDA 12 PyTorch, then tests a real CUDA
session (as `--doctor` does). Re-run it to repair a broken `venv` or switch CPU/GPU. The
CUDA Docker images do the same. CPU installs, CUDA 11.8 (cu118), macOS, the CPU image and
aarch64 (no CUDA 12 `onnxruntime-gpu` wheel) keep `onnxruntime`.

By hand, pick the row for your **PyTorch** CUDA build:

| PyTorch build | Command |
|---------------|---------|
| CPU only, or CUDA 11.8 (cu118) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime>=1.15.0"` |
| CUDA 12.x (cu124, cu126, cu128) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime-gpu>=1.19.0,<1.27"` |

- **Match PyTorch, not the driver.** The CUDA version `nvidia-smi` prints is the newest the
  driver supports; a CUDA 13 driver still runs the cu128 PyTorch. `python facet.py --doctor`
  shows PyTorch's build on its `CUDA (compiled)` line.
- **Keep the version range.** `onnxruntime-gpu` 1.19–1.26 are CUDA 12 builds; 1.27+ need
  CUDA 13 libraries. An unpinned install looks fine but quietly runs on the CPU. For a CUDA
  13 PyTorch installed by hand, `"onnxruntime-gpu>=1.27.0"` matches (untested).
- **CUDA 11.8 has no usable GPU build.** The old CUDA 11 `onnxruntime-gpu` needs cuDNN 8,
  but cu118 PyTorch uses cuDNN 9. For GPU face detection, update the driver to one reporting
  CUDA 12.4 or newer and re-run `install.sh`.
- **Quote the requirement.** Unquoted, `pip install onnxruntime-gpu>=1.19.0,<1.27` creates an
  empty file named `=1.19.0,` and fails with `1.27: No such file or directory`. Delete that file.
- **Uninstall both names.** `pip uninstall onnxruntime` then `pip install onnxruntime-gpu`
  leaves `import onnxruntime` an empty package, and InsightFace fails with
  `module 'onnxruntime' has no attribute 'InferenceSession'`.

After the swap, `pip check` reports "insightface ... requires onnxruntime, which is not
installed" (`uv pip check`: "The package `insightface` requires `onnxruntime`, but it's not
installed"). This is harmless: `onnxruntime-gpu` provides the same module. Likewise after
the OpenCV swap, `insightface` and `facexlib` requiring `opencv-python` is harmless. A later
`pip install -r requirements.txt` brings the GUI OpenCV back; redo the
[OpenCV swap](#opencv-headless-build) or re-run `install.sh`.

**Check it:** the **ONNX Runtime** section of `python facet.py --doctor` lists the package,
version and execution providers, and warns (with the fix) when both packages are installed
or the import fails. On CUDA it runs a test session; the `CUDA session` line is OK only when
it really runs on `CUDAExecutionProvider`. The test needs the `onnx` package and is skipped
on CPU and in commercial mode. A scan on CUDA also warns once when InsightFace runs on the CPU.

In Docker, a repair inside the container is lost on the next `docker run`: pull a current
image or rebuild. The CUDA images set `onnxruntime-gpu` 1.26.0 via the `ORT_GPU_VERSION`
build argument; never set 1.27 or later (CUDA 13).

## OpenCV headless build

`opencv-python` (GUI) and `opencv-python-headless` share the `cv2/` directory; the last one
installed wins. Facet's dependencies pull in both. The GUI build needs `libGL.so.1`, which
Debian, WSL and slim hosts lack, so `import cv2` fails with
`ImportError: libGL.so.1: cannot open shared object file`. Facet opens no OpenCV windows,
so the headless build is enough.

`bash install.sh` keeps only the headless build in every mode, including `--commercial`.
The Docker images are not affected (they install `libgl1`). To repair a `venv` by hand,
replace `<version>` with the version `pip list` shows for either package:

```bash
pip uninstall -y opencv-python opencv-python-headless && pip install --no-deps "opencv-python-headless==<version>"
```

The **OpenCV** section of `python facet.py --doctor` shows `[OK]` when `cv2` imports, or
the import error and the repair command with your version filled in. Both packages with a
working import is fine (the Docker images ship both, with `libgl1`). If a core import such
as `cv2` fails, `install.sh` prints "Installation finished with errors" and exits with
status 1.

## GPU face clustering with RAPIDS cuML

Facet groups faces on the processor: 145,791 faces took about 8 minutes on a 6-core desktop
processor (Ryzen 5 7600X). With an NVIDIA GPU you can use RAPIDS cuML instead. Its groups differ
([details](FACE_RECOGNITION.md#gpu-clustering-cuml)). It needs conda:

```bash
conda create -n facet python=3.12
conda activate facet
conda install -c rapidsai -c conda-forge -c nvidia cuml cuda-version=12.0
# or: pip install --extra-index-url https://pypi.nvidia.com/ "cuml-cu12"
pip install -r requirements.txt
# requirements.txt installs opencv-python, the GUI build (needs libGL.so.1): keep only the headless one
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"
```

With cuML installed, clustering uses the GPU automatically (`face_clustering.use_gpu` in
`scoring_config.json`). The Docker images do not contain it. `legacy` always clusters on
the processor.

## Apple Silicon (Metal/MPS)

No extra GPU package is needed. Install with `bash install.sh`, then check that
`python facet.py --doctor` reports `Facet runtime device: mps`. Facet enables PyTorch's
CPU fallback for unsupported operators. To compare:

```bash
FACET_DEVICE=cpu python facet.py /path/to/photos --pass embeddings --force
FACET_DEVICE=mps python facet.py /path/to/photos --pass embeddings --force
```

- `FACET_DEVICE=cpu` disables acceleration; `FACET_DEVICE=mps` requires it and fails if
  unavailable. `FACET_DEVICE=cuda` fails the same way when PyTorch sees no CUDA device
  (e.g. `CUDA_VISIBLE_DEVICES=''`).
- InsightFace stays on the processor (it is an ONNX Runtime model).
- TOPIQ scores can differ slightly from CPU/CUDA. On MPS, a photo whose sides are not
  multiples of 32 is centre-cropped first (1024×682 becomes 1024×672).

`vram_profile: "auto"` sizes the profile from total unified memory:

| Total unified memory | Profile selected by `auto` |
|----------------------|----------------------------|
| under 16GB | `legacy` |
| 16-31GB | `8gb` |
| 32-47GB | `16gb` |
| 48GB and above | `24gb` |

Each threshold is about twice the profile's model footprint, because macOS and other apps
share that memory. A Mac that swaps is slower than one on a smaller profile. An explicitly
set profile is always used as written.

### Memory on a Mac

If Activity Monitor shows Facet using more memory than the Mac has, or swap keeps growing
during a scan, try these in order.

**1. Cap PyTorch's memory pool:**

```bash
PYTORCH_MPS_HIGH_WATERMARK_RATIO=1.0 python facet.py /path/to/photos
```

`1.0` means "the Mac's recommended working set, no more". A pass may then stop with "out of
memory" instead of swapping, which is better than the Mac grinding to a halt.

**Weights load one at a time.** On macOS Facet sets `HF_DEACTIVATE_ASYNC_LOAD=1` by
default, because concurrent loading can crash a scan on MPS. Nothing to configure; set
`HF_DEACTIVATE_ASYNC_LOAD=0` yourself to get concurrent loading back.

**2. Turn off the heaviest optional model.** Add only this key to
`scoring_config.json`:

```json
{
  "models": { "profiles": { "16gb": { "saliency_enabled": false } } }
}
```

`saliency_enabled` turns off subject detection. Aesthetics, composition, faces and technical quality are still scored. Use your
Mac's profile key: `"16gb"` on 32-47GB, `"24gb"` on 48GB and up.
If you switched Q-ReAlign on or gave it a weight, `"iqa_extended": {"qrealign": false}` turns it off as well; remove the weight too, or its share of those scores is lost.

**3. Process fewer photos at a time:**

```json
{ "processing": { "ram_chunk_size": 4,
                  "auto_tuning": { "min_ram_chunk_size": 4, "max_ram_chunk_size": 4 } } }
```

Set all three, or auto-tuning moves the chunk size between `min_ram_chunk_size` and
`max_ram_chunk_size`.

## Download sizes

Models download on first use into:

- `~/.cache/huggingface/` (Hugging Face models)
- `~/.cache/torch/hub/` (PyIQA weights)
- `~/.insightface/` (face detection/recognition)
- `pretrained_models/` in the repository root: `samp_net.pth`,
  `face_landmarker.task`, and `aesthetic_predictor_weights.pth` (`legacy`/`8gb` only).
  Set `FACET_MODELS_DIR` to keep them somewhere else, for example when the install
  folder is read-only. A configured path that starts with `pretrained_models/`
  (`samp_net.model_path`, `piaa_prior.models_dir`) follows it.

In Docker these are named volumes (`pretrained_models/` is `facet-pretrained`), so nothing
re-downloads when the container is recreated. No weights are baked into the image.

Sizes are decimal (GB = 10⁹ bytes, MB = 10⁶ bytes).

| Model | Size | Profiles |
|-------|------|----------|
| CLIP ViT-L-14 laion2b (embeddings + CLIP tagging + CLIP-MLP aesthetic) | 1.711 GB | `legacy`/`8gb` |
| Aesthetic-MLP head (`sac+logos+ava1-l14-linearMSE.pth`) | 3.7 MB | `legacy`/`8gb` only |
| SigLIP 2 NaFlex SO400M (embeddings) | 4.581 GB | `12gb`/`16gb`/`24gb` |
| Qwen3.5-2B (VLM tagging) | 4.571 GB | `12gb`/`16gb` |
| Qwen3.5-4B (VLM tagging) | 9.343 GB | `24gb` |
| Qwen2-VL-2B (composition) | 4.430 GB | none by default; see note 1 |
| InsightFace buffalo_l (faces) | 289 MB download / 630 MB on disk (zip kept beside the `.onnx` files) | all |
| SAMP-Net weights (composition) | 183 MB | all |
| BiRefNet_dynamic (subject saliency) | 445 MB | all |
| TOPIQ NR (aesthetic model) | 181 MB | `12gb`/`16gb`/`24gb` |
| TOPIQ IAA (supplementary aesthetic) | 508 MB | all |
| TOPIQ NR-Face (supplementary face quality) | 291 MB | all |
| LIQE (supplementary quality/distortion) | 354 MB | all |
| Q-ReAlign-Mini-0.8B (`iqa_extended.qrealign`) | 2.235 GB | `8gb`/`12gb`/`16gb`/`24gb`, **only when needed** (`true`, a category weight, or commercial mode); also `legacy` with `true` or in commercial mode |

1. Qwen2-VL-2B loads only if you set `composition_model: "qwen2-vl-2b"` **and**
   `processing.mode: "single-pass"`, replacing SAMP-Net. Outside commercial mode
   this works only on `legacy`/`8gb`: on `12gb`/`16gb`/`24gb` single-pass falls back to multi-pass,
   which has no Qwen2-VL pass.

Totals per profile (download): `legacy` 3.79 GB · `8gb` 3.79 GB · `12gb`/`16gb` 11.41 GB ·
`24gb` 16.18 GB · `24gb` with Qwen2-VL composition about 11.3 GB (commercial mode only, see note 1; SigLIP 2, Qwen2-VL, Q-ReAlign and the commercial face models). Q-ReAlign, when on, adds 2.24 GB to the other totals.

The Docker images themselves, before any model download: `latest` 3.63 GB unpacked,
`latest-cuda` 10.5 GB, `latest-cuda-legacy` 8.8 GB
([Deployment › Image size](DEPLOYMENT.md#image-size)). Compressed download sizes are not
measured yet.

Opt-in models, not in the totals:

| Model | Size | Trigger |
|-------|------|---------|
| DeQA-Score-Mix3 (`iqa_extended.deqa`) | 16.41 GB | off by default |
| SigLIP so400m-patch14-384 backbone (`iqa_extended.aesthetic_v25`) | 3.515 GB | off by default, **deprecated** (prefer `qrealign`) |
| Helsinki-NLP OPUS-MT, per target language (caption translation) | en→fr 303 MB · en→de 298 MB · en→es 312 MB · en→it 343 MB · en→pt 465 MB | only for the languages you enable |
| MediaPipe `face_landmarker.task` | 3.76 MB | on the first face pass, when `mediapipe` is installed (x86_64 Docker images published after v1.33.1 include it) |

`reverse_geocoder` needs no download; its data ships in the wheel.

SAMP-Net weights come from the
[model-weights-v1 release](https://github.com/ncoevoet/facet/releases/download/model-weights-v1/samp_net.pth).
If you see `Failed to download SAMP-Net weights: HTTP Error 404: Not Found` (offline or
restricted network), download the file and place it at `pretrained_models/samp_net.pth`.

## Dependencies

### Required packages

| Package | Purpose |
|---------|---------|
| `torch`, `torchvision` | Deep learning framework (installed separately, see above) |
| `open-clip-torch` | CLIP embeddings/tagging (legacy/8gb profiles) |
| `pyiqa` | TOPIQ and other quality/aesthetic models |
| `opencv-python` | Image processing |
| `pillow` | Image loading, incl. PNG/GIF/WebP/BMP/TIFF/AVIF (AVIF needs pillow>=11.3) |
| `imagehash` | Perceptual hashing for burst detection |
| `rawpy` | RAW file support |
| `fastapi`, `uvicorn` | API server |
| `pyjwt` | JWT authentication |
| `numpy` | Numerical operations |
| `tqdm` | Progress bars |
| `exifread` | EXIF metadata extraction |
| `insightface` | Face detection and recognition |
| `transformers`, `accelerate`, `jinja2` | SigLIP/BiRefNet/VLM models (8gb+ profiles) |
| `scipy` | Scientific computing |
| `hdbscan` | Face clustering (pulls in scikit-learn) |
| `reverse_geocoder` | Reverse geocoding for GPS |
| `psutil` | Batch-processing auto-tuning (system monitoring) |
| `aiosqlite` | Async SQLite for FastAPI read endpoints |
| `sqlite-vec` | On-disk semantic search (falls back to an in-memory NumPy cache); `pip install -e .[vec]` |
| `tifffile`, `imagecodecs` | JPEG XL photos and Lightroom Classic 13+ merged DNG previews (HDR/Panorama/Enhance) |

All of these are in `requirements.txt` except `pyiqa` and `insightface`, which are in `requirements.restricted.txt` (see [Commercial install and the restricted packages](#commercial-install-and-the-restricted-packages)). No profile needs extra base packages.

### Optional packages

Each unlocks a feature; without it the feature is skipped or a fallback is used.

| Package | Unlocks | Without it |
|---------|---------|-----------|
| `watchdog` | Watch mode (`--watch`) notices new photos at once; **not in `requirements.txt`**, install with `pip install .[watch]` | `--watch` only lists the folders every 10 minutes (`--watch-poll`) |
| `pillow-heif` | HEIF/HEIC decode | HEIF/HEIC files skipped |
| `rawpy` | RAW decode (CR2/CR3/NEF/ARW/…), already in `requirements.txt` | RAW files skipped |
| `cuml`, `cupy` | GPU face clustering (conda + CUDA) | Clustering on CPU via `hdbscan` (default) |
| `onnxruntime-gpu` | GPU face detection, **instead of** `onnxruntime` ([details](#onnx-runtime-for-face-detection)) | CPU `onnxruntime` (slower) |
| `openvino` | Much faster subject detection without a graphics card (x86-64 Windows and Linux, AVX2, Python 3.11+): `pip install -r requirements.cpu.txt` ([details](COMMANDS.md#subject-saliency)) | PyTorch (slower) |
| `aesthetic-predictor-v2-5` | `aesthetic_v25` scorer (`pip install -e .[iqa-extended]`, `iqa_extended.aesthetic_v25`, off by default). **Deprecated** (AGPL-3.0, unmaintained since 2024-12-18); prefer `qrealign`, which needs no extra package | `aesthetic_v25` unavailable |
| `darktable-cli` (system) | RAW/darktable profile export from the viewer | Only original/embedded download offered |
| `exiftool` (system) | Best EXIF/GPS extraction | Falls back to `exifread`, then PIL |

## Feature requirements

Most of Facet runs anywhere (CPU, any profile). Some features need a GPU, a higher **VRAM
profile**, an optional package, or the viewer's **edition password** / **superadmin**
role. Tags used in the docs:
`[GPU]` · `[12gb/16gb/24gb]` (VRAM profile) · `[Edition]` · `[Superadmin]` · `[Optional: pkg]`.

| Feature | GPU | Profile | Auth | Optional package |
|---------|:---:|---------|:----:|------------------|
| Scoring / scan (baseline) | optional | any (`legacy` = CPU) | — | — |
| TOPIQ aesthetic | yes | `12gb`/`16gb`/`24gb` | — | — |
| Supplementary IQA (TOPIQ IAA, NR-Face, LIQE) | optional | any (`legacy` = CPU) | — | — |
| SigLIP 2 embeddings | yes | `12gb`/`16gb`/`24gb` | — | — |
| VLM tagging (Qwen3.5) | yes | `12gb`/`16gb`/`24gb` | — | — |
| Composition pattern (SAMP-Net) | optional | any (`legacy` = CPU) | — | — |
| Subject saliency (BiRefNet) | optional | any (`legacy` = CPU) | — | — |
| AI captions (generate / view) | yes | `12gb`/`16gb`/`24gb` | edition (generate) | — |
| AI captions (edit) | yes | `12gb`/`16gb`/`24gb` | edition | — |
| VLM critique | yes | `12gb`/`16gb`/`24gb` | edition (generate) | — |
| Face detection / extraction (InsightFace) | recommended (CPU works, slow) | any | — | — |
| Face clustering (HDBSCAN) | no (CPU) | any | — | `cuml`/`cupy` (optional GPU accel) |
| Semantic search | no | any | — | `sqlite-vec` (falls back to NumPy) |
| RAW / HEIF decode | no | any | — | `rawpy` / `pillow-heif` |
| Watch mode (`--watch`) | no | any | — | `watchdog` (falls back to listing the folders) |
| GPS extract / darktable export | no | any | — | `exiftool` / `darktable-cli` |
| Ratings, favorites, face & person edits, culling | no | any | edition | — |
| Trigger scans from the web UI | no | any | edition (single-user) / superadmin (multi-user) | — |
| Multi-user (per-user ratings & roles) | no | any | role-based | — |

The edition password and user roles are set in `scoring_config.json`; see
[Configuration](CONFIGURATION.md).

> No local GPU? Point VLM tagging, captions and critique at a remote Ollama or
> OpenAI-compatible server with `vlm_backend` in `scoring_config.json`. Those features then
> work on the `legacy`/`8gb` profiles too.

## Troubleshooting dependency conflicts

Facet's ML packages (`torch`, `open-clip-torch`, `insightface`, …) pull in many
dependencies, and installing them one by one can break each other.

**Symptoms:** each install asks for yet another package; version conflicts between
`torch`, `numpy`, `huggingface-hub` or `open-clip-torch`; `pip install` succeeds but
`import` fails.

**1. Install everything at once:** `pip install -r requirements.txt`, so pip solves the
full graph. Don't install packages individually
(`pip install open-clip-torch && pip install insightface && ...`).

**2. Use [uv](https://docs.astral.sh/uv/)**: `uv` resolves the whole graph before
installing:

```bash
pip install uv
uv pip install -r requirements.txt
# Or, with the CUDA index for PyTorch:
uv pip install -r requirements.txt --torch-backend cu128
```

**3. Start fresh:** `deactivate`, `rm -rf venv`, and redo
[Install by hand](#install-by-hand-without-installsh) (or re-run `install.sh`).

### GPU detection issues

If your GPU is not detected (common with newer cards), run:

```bash
python facet.py --doctor
```

It checks PyTorch CUDA support and the driver, and suggests the right pip command. It also
catches what `torch.cuda.is_available()` misses: a GPU the installed PyTorch has no kernels for (e.g. RTX 50-series on a pre-12.8
CUDA build). In that case Facet falls back to CPU instead of crashing, and `--doctor` names
the fix: in Docker, the right image tag (`ghcr.io/ncoevoet/facet:latest-cuda-legacy` for
Maxwell/Pascal/Volta); bare metal, the right `--index-url`.

To simulate hardware for testing:

```bash
python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16
```

## Angular client

Only needed for development or custom builds; `install.sh` and the Docker image already
build it. Use Node.js 24.15.0 or newer within 24.x.

```bash
cd client
npm ci
npm run build    # Production build → client/dist/
npm start        # Dev server on http://localhost:4200 (proxies API to :5000)
```

> **`npm audit` warnings:** most findings are in build-time dev dependencies that never
> reach the browser. Review them before running `npm audit fix`, which can downgrade or
> remove packages.
