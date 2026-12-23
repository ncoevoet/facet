# Installation

> 🌐 [English](../INSTALLATION.md) · [Français](../fr/INSTALLATION.md) · **Deutsch** · [Italiano](../it/INSTALLATION.md) · [Español](../es/INSTALLATION.md) · [Português](../pt/INSTALLATION.md) · [简体中文](../zh/INSTALLATION.md)

Facet läuft auf Ihrem eigenen Rechner. Wählen Sie den Abschnitt, der zu Ihrer Einrichtung
passt, und kopieren Sie den Block. Der Teil [Fortgeschritten](#fortgeschritten) ist nur da,
wenn Sie ihn brauchen.

## Welche Installation passt zu mir?

Beide Wege führen dasselbe Facet aus; sie tauschen einfache Installation gegen Leistung.
Wählen Sie den, der zu Ihnen passt.

| | Docker | Ohne Docker |
|---|---|---|
| Installation | Ein Befehl: alles steckt im Image | `install.sh` (Linux, macOS), die macOS-App oder das Windows-Installationsprogramm richtet eine Python-Umgebung auf dem Rechner ein |
| [Aktualisieren](#aktualisieren) | Das neue Image holen | Den Code aktualisieren und `install.sh` erneut ausführen, oder die neue macOS-App oder das neue Windows-Installationsprogramm installieren |
| Leistung | Ein Container liegt zwischen Facet und Ihren Dateien und der Grafikkarte; unter Windows läuft er in WSL2 | Facet nutzt Grafikkarte und Dateien des Rechners direkt |

| Ihre Situation | Weiter zu |
|----------------|-------|
| Windows, Linux oder ein Intel-Mac, in einem Container | [Installation mit Docker](#installation-mit-docker) |
| Windows, macOS oder Linux, ohne Container | [Installation ohne Docker](#installation-ohne-docker) |
| Ein Mac mit Apple Silicon, ohne Terminal | [macOS-App](#macos-app) |
| Ein NAS, oder ein Server, den Sie von anderen Rechnern aus erreichen wollen | [Bereitstellung](DEPLOYMENT.md) |

## Welches Profil passt zu meiner Hardware?

Ein *Profil* ist ein Satz von KI-Modellen, der auf Ihren Rechner zugeschnitten ist. Sie
wählen eines bei der Installation und können es später ändern.

| Ihre Hardware | Profil | Was Sie erhalten |
|---------------|---------|--------------|
| Keine Grafikkarte | `legacy` | Bewertung, Gesichter, Aussortieren und Suche funktionieren, nur langsamer. Geschriebene Bildbeschreibungen, Kritiken und Tags von einem Vision-Modell brauchen `12gb` oder mehr oder einen [entfernten Server](CONFIGURATION.md#vlm-backend). |
| NVIDIA-Karte, 6–11,5 GB | `8gb` | Die Modelle von `legacy`, ausgeführt auf der Grafikkarte. |
| NVIDIA-Karte, 11,5–14 GB | `12gb` | Dieselben Modelle wie `16gb`, in mehr Durchläufen ausgeführt. |
| NVIDIA-Karte, 14–20 GB | `16gb` | Die stärkste Bewertung, plus KI-Tags und Bildbeschreibungen. |
| NVIDIA-Karte, 20 GB oder mehr | `24gb` | Die größten Modelle, plus geschriebene Erklärungen zur Komposition. |
| Apple-Silicon-Mac (M1–M4) | für Sie gewählt | Nutzt die Grafikkerne des Mac; das Profil richtet sich nach dem Speicher. |

Nicht sicher, wie viel Speicher Ihre Karte hat? Nutzen Sie den Block *Meine Hardware
automatisch erkennen* weiter unten.

## Installation mit Docker

Sie benötigen [Docker](https://docs.docker.com/get-started/get-docker/). Mit einer NVIDIA-Karte
brauchen Sie außerdem das
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html).
Unter Windows bedeutet das, Facet innerhalb von WSL2 auszuführen
([Schritt-für-Schritt-Anleitung](DEPLOYMENT.md#windows-wsl2-mit-einer-nvidia-gpu)).

Unter Linux registrieren Sie das Container Toolkit nach der Installation bei Docker und starten den Daemon neu:

```bash
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu24.04 nvidia-smi
```

Der zweite Befehl muss Ihre Karte ausgeben. Schlägt er fehl, funktionieren auch die GPU-Blöcke unten nicht.

Jeder Block beginnt bei null. Wählen Sie **einen**.

### Meine Hardware automatisch erkennen

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # .env öffnen und PHOTOS_DIR auf Ihren Fotoordner setzen
docker compose up -d
```

Öffnen Sie <http://localhost:5000>.

### Keine Grafikkarte

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # .env öffnen und PHOTOS_DIR auf Ihren Fotoordner setzen
docker compose -f docker-compose.yml -f docker-compose.legacy.yml up -d
```

Öffnen Sie <http://localhost:5000>.

### 8-GB-Grafikkarte

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # .env öffnen und PHOTOS_DIR auf Ihren Fotoordner setzen
docker compose -f docker-compose.yml -f docker-compose.8gb.yml up -d
```

Öffnen Sie <http://localhost:5000>.

### 16-GB-Grafikkarte

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # .env öffnen und PHOTOS_DIR auf Ihren Fotoordner setzen
docker compose -f docker-compose.yml -f docker-compose.16gb.yml up -d
```

Öffnen Sie <http://localhost:5000>.

### 24-GB-Grafikkarte

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # .env öffnen und PHOTOS_DIR auf Ihren Fotoordner setzen
docker compose -f docker-compose.yml -f docker-compose.24gb.yml up -d
```

Öffnen Sie <http://localhost:5000>.

### Ältere NVIDIA-Karte (Maxwell, Pascal, Volta)

Die GPU-Blöcke oben und `docker-compose.gpu.yml` ziehen `ghcr.io/ncoevoet/facet:latest-cuda`,
das `sm_75`-`sm_120` abdeckt (Turing bis Blackwell).

Für eine Maxwell-, Pascal- (GTX-900/10-Serie) oder Volta-Karte (z. B. Titan V) ändern Sie
vor `docker compose up -d` die `image:`-Zeile in der verwendeten Compose-Datei
(`docker-compose.8gb.yml`, `.12gb.yml`, `.16gb.yml`, `.24gb.yml` oder `.gpu.yml`):

- von `ghcr.io/ncoevoet/facet:latest-cuda`
- auf `ghcr.io/ncoevoet/facet:latest-cuda-legacy` (`sm_50`-`sm_90`, Maxwell bis Hopper)

Dieser Image-Tag `-cuda-legacy` hat nichts mit `docker-compose.legacy.yml` zu tun, das das
reine CPU-Profil `legacy` wählt. Karten älter als Maxwell (Kepler, Fermi) haben kein
CUDA-Image: Verwenden Sie den Block [Keine Grafikkarte](#keine-grafikkarte).

### Befehle für den Alltag

Die Galerie ist leer, bis Sie Ihre Fotos bewerten. Innerhalb von Docker heißt Ihr
Fotoordner immer `/data/photos`:

```bash
docker compose exec -u facet facet python facet.py /data/photos   # Ihre Fotos bewerten
docker compose logs -f                                            # beobachten, was gerade passiert
docker compose down                                               # stoppen
```

Fügen Sie `docker compose exec` immer `-u facet` hinzu. Ein einfaches `exec` läuft als root
und kann Dateien im Besitz von root hinterlassen (zum Beispiel einen Modell-Download), die der
Viewer danach nicht lesen kann. Jeder Befehl `python facet.py …` oder `python database.py …`
in dieser Dokumentation bekommt unter Docker dasselbe Präfix, und jeder Pfad darin ist ein Pfad
im Container.

Um erneut zu starten, führen Sie die oben verwendete Zeile `docker compose … up -d` noch
einmal aus. Wenn Sie die GPU-Blöcke verwenden, [legen Sie die `-f`-Liste in `.env`
ab](#weitere-fotoordner-und-lokale-überschreibungen), dann genügt ein einfaches
`docker compose up -d`.

Um stattdessen im Browser zu scannen, tragen Sie den Ordner in
`./facet-config/scoring_config.json` ein. Fügen Sie diese Schlüssel dem `viewer`-Block
hinzu, neben dem bereits vorhandenen `edition_password`:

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

Verwenden Sie den Pfad im Container (`/data/photos`), nicht den Pfad auf dem Host. Führen
Sie `docker compose restart facet` aus (der Viewer liest die Datei nur beim Start) und schalten Sie dann die Bearbeitung im Benutzermenü
mit dem Bearbeitungspasswort frei (`docker compose logs facet` zeigt das beim ersten Start ausgegebene). In der leeren Galerie erscheint dann **Fotos scannen, um
zu starten**. Siehe [Scan auslösen](VIEWER.md#scan-auslösen).

## Installation ohne Docker

### Linux

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

`install.sh` erfordert für den Galerie-Build Node.js **24.15.0 oder neuer innerhalb von 24.x** und npm;
es prüft das, bevor Pakete installiert werden. Es erkennt Ihre Grafikkarte, installiert die passenden Pakete und baut die
Web-Galerie. Danach, jedes Mal:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # Ihre Fotos bewerten
python viewer.py                       # Galerie starten
```

Öffnen Sie <http://localhost:5000>.

### macOS-App

Facet.app ist eine Menüleisten-App für Macs mit Apple Silicon ab macOS 15. Sie richtet Facet
beim ersten Öffnen ein und hält die Galerie danach im Hintergrund in Betrieb.

**Die App beschaffen.** GitHub-Releases nach 1.31.0 enthalten das Disk-Image
`Facet-<version>-<commit>.dmg` unter ihren Assets, mit seiner Prüfsumme in `SHA256SUMS`. `gh attestation verify Facet-<version>-<commit>.dmg --repo ncoevoet/facet` prüft, dass der Release-Workflow dieses Repositorys es gebaut hat. Um es selbst zu bauen, verwenden Sie
`macos/build-app.sh`; es braucht die Xcode Command Line Tools (`xcode-select --install`) und einen
gebauten Client (`cd client && npm ci && npm run build`, mit Node.js 24). Es verpackt den eingecheckten
Stand und schreibt `macos/out/Facet-<version>-<commit>.dmg`.

**Erstes Öffnen.** Öffnen Sie das Disk-Image und ziehen Sie Facet in den Ordner Programme. Die App ist
nicht notarisiert, daher blockiert macOS eine heruntergeladene Kopie: Öffnen Sie sie einmal und wählen
Sie dann in den Systemeinstellungen unter Datenschutz & Sicherheit **Dennoch öffnen**. Danach führt ein
Fenster durch die Einrichtung. Es lädt die Pakete, die Facet braucht (etwa 450 MB, installiert 1,5 GB),
fragt nach Ihren Fotoordnern und prüft die GPU. Der erste Scan lädt außerdem die Modelle, je nach
Arbeitsspeicher des Mac 4 bis 16 GB.

| Ordner | Inhalt |
|---|---|
| `~/Library/Application Support/Facet/venv` | die Python-Umgebung, neu erstellt, wenn ein Update die Abhängigkeiten von Facet ändert oder die App verschoben wird |
| `~/Library/Application Support/Facet/library` | die Datenbank (`photo_scores_pro.db`) |
| `~/Library/Application Support/Facet/config` | `scoring_config.json` |
| `~/Library/Application Support/Facet/models`, `huggingface`, `torch` | die heruntergeladenen Modelle |
| `~/.insightface` | die Gesichtsmodelle, wo InsightFace sie immer ablegt (etwa 300 MB) |
| `~/Library/Logs/Facet` | `setup.log`, `viewer.log` und `viewer.previous.log` aus dem vorherigen Lauf |

**Im Alltag.** Das Kamerasymbol in der Menüleiste öffnet die Galerie, fügt Ordner hinzu, scannt sie alle
und zeigt die Protokolle. Die Galerie antwortet nur auf diesem Mac, und zwar auf dem zuletzt genutzten Port,
wenn er noch frei ist, sonst auf dem ersten Port ab 5000, auf dem nichts anderes lauscht (AirPlay oder ein
Viewer, den Sie in einem Terminal gestartet haben, belegt oft 5000). Die App schaltet `viewer.trusted_local_editing` ein, sodass der Browser, den sie öffnet, ohne Passwort bearbeiten und Scans starten kann. Außerdem gibt sie der Galerie einen Schlüssel, den nur Ihr Benutzerkonto lesen kann (`access.key` in ihrem Datenordner): Das Menü öffnet die Galerie einmal damit, Ihr Browser behält ihn als Cookie, und jede Anfrage ohne ihn wird mit dem Hinweis abgelehnt, Facet über die Menüleiste zu öffnen. Das sperrt andere Geräte, die anderen Konten auf diesem Mac und Webseiten aus, die die Galerie zu erreichen versuchen; Assistenten nutzen weiterhin ihre eigenen Tokens auf `/mcp`. **Facet öffnen** verwendet Ihren Standardbrowser; ein anderer Browser zeigt diesen Hinweis. Wenn Sie `viewer.password` oder `viewer.edition_password` setzen, schaltet sich das Vertrauen ab, und das Menü kann keine Scans mehr starten oder verfolgen, starten Sie sie also im Browser. Das Hinzufügen eines Ordners startet die Galerie neu; läuft gerade ein Scan, wartet der Neustart, bis dieser Scan beendet ist. Apple-Fotos-Mediatheken werden übersprungen: Geben Sie
Facet gewöhnliche Fotoordner an.

**Aktualisieren.** Einmal am Tag fragt die App GitHub nach dem neuesten Release, und das Menü bietet dann **Auf Facet … aktualisieren** an; **Nach Updates suchen…** fragt sofort. Das Update lädt das Disk-Image des Releases, prüft es gegen die `SHA256SUMS` des Releases, Bundle-ID, Version und Signatur, tauscht die App aus und öffnet sie wieder; schlägt eine Prüfung fehl, bleibt die installierte App. Die tägliche Abfrage schalten Sie mit `defaults write io.github.ncoevoet.facet AutomaticUpdateChecks -bool false` ab. Die neue Version über die alte zu ziehen geht weiterhin. Braucht ein Update eine neue Umgebung, öffnet
sich das Einrichtungsfenster beim Download-Schritt; Ihre Bibliothek, Konfiguration und Modelle bleiben
erhalten. Die App ist ad hoc signiert, daher fragt macOS nach einem Update eventuell erneut nach Zugriff auf
geschützte Ordner wie Dokumente. Unmittelbar vor der Installation prüft Facet erneut, ob ein Scan läuft. Wenn das Menü den Scanstatus nicht abrufen kann (etwa weil Sie ein Viewer-Passwort gesetzt haben), warten Sie auf das Ende aller Scans, beenden Sie Facet und installieren Sie das Update manuell.

**Deinstallieren.** Beenden Sie Facet über sein Menü, löschen Sie die App und löschen Sie dann
`~/Library/Application Support/Facet`, `~/Library/Caches/Facet` und `~/Library/Logs/Facet`.
Löschen Sie auch `~/.insightface`, sofern keine andere Facet-Installation auf diesem Mac es noch nutzt.

### macOS aus einem Klon

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

Auf Apple Silicon nutzt dies automatisch die Grafikkerne. Danach, jedes Mal:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # Ihre Fotos bewerten
python viewer.py                       # Galerie starten
```

Öffnen Sie <http://localhost:5000>.

> **Port 5000 ist bereits belegt?** macOS nutzt ihn für AirPlay. Starten Sie
> `python viewer.py --port 5001` und öffnen Sie <http://localhost:5001>.

### Windows

Ein Installationsprogramm pro Benutzer (MSI) richtet Facet ohne Administratorrechte ein:

| Ordner | Inhalt |
|---|---|
| `%LOCALAPPDATA%\Facet\app` | das Programm, wird bei jedem Update ersetzt |
| `%LOCALAPPDATA%\Facet\venv` | die Python-Umgebung, erstellt, sobald das Installationsprogramm fertig ist |
| `%LOCALAPPDATA%\Facet\data` | die Datenbank (`photo_scores_pro.db`) und die Protokolle |
| `%LOCALAPPDATA%\Facet\config` | `scoring_config.json` |

**Das Installationsprogramm beschaffen.** Noch kein Release enthält eines. Bauen Sie es aus
einem Klon mit `installer\build-msi.ps1` (es braucht WiX 3.14, `uv` und den gebauten Client und
sagt, wo es WiX gibt), oder laden Sie das Artefakt `facet-msi` eines Laufs des Workflows
*Windows install (MSI)* herunter. Zum Bauen braucht es Node.js 24.15.0 oder neuer innerhalb von 24.x für den Client.

**Erster Start.** Das Installationsprogramm startet die Einrichtung der Python-Umgebung, sobald
es fertig ist. Die Umgebung ist etwa 6 GB groß, und der
Download-Cache von uv (`%LOCALAPPDATA%\uv\cache`) braucht noch einmal etwa so viel. Der
Startmenü-Eintrag *Facet* führt die Einrichtung aus, wenn sie nie abgeschlossen wurde, und
erneut nach einem Update, das die Abhängigkeiten von Facet ändert. Er wählt den PyTorch-Build
für Ihre NVIDIA-Karte und deren Treiber so, wie es `install.sh` tut, oder den CPU-Build ohne
NVIDIA-Karte. Erreicht der installierte GPU-Build die Karte nicht, bricht die Einrichtung mit
einer Erklärung ab: Treiber aktualisieren, oder `Setup-Facet.ps1 -Force -Cpu` ausführen.

Kann die Galerie nicht starten (Port belegt, Einrichtung fehlgeschlagen, nach 90 s keine
Antwort), zeigt das Fenster des Startmenü-Eintrags den Fehler und wartet auf die Eingabetaste.
Nach 90 s ohne Antwort bleibt die Galerie gestartet und kann noch hochkommen.

**Im Alltag:**

```powershell
cd "$env:LOCALAPPDATA\Facet\app\installer"
.\Scan-Facet.ps1 "\\NAS\Photos"   # Fotos bewerten; weitere Argumente gehen an facet.py
.\Start-Facet.ps1                # die Galerie, unter http://localhost:5000
.\Stop-Facet.ps1                 # Galerie und laufende Scans beenden
```

Die Galerie antwortet nur auf diesem Rechner. `Start-Facet.ps1 -Lan` öffnet sie für andere
Geräte und startet erst, wenn `viewer.password` in der Konfiguration gesetzt ist.

**Eine Schreibweise pro Ordner.** Facet speichert jedes Foto unter dem Pfad, über den es gescannt
wurde; `\\NAS\Photos` und dieselbe Freigabe als Laufwerk `Z:\` sind für Facet zwei verschiedene
Ordner: Wer beide scannt, hat jedes Foto doppelt. Wählen Sie eine Schreibweise und bleiben Sie dabei.

**Verwaltete Rechner.** Die Verknüpfungen starten Facets unsignierte PowerShell-Skripte mit `-ExecutionPolicy Bypass`. Eine per Gruppenrichtlinie gesetzte Ausführungsrichtlinie hat Vorrang, sodass die Skripte auf einem verwalteten PC womöglich nicht laufen; bitten Sie die Administration, sie zuzulassen.

**Die Deinstallation** (Einstellungen, Apps) beendet Facet und entfernt das Programm, die
Verknüpfungen, die Python-Umgebung und ExifTool (auch unter einem eigenen `FACET_HOME`) und
behält `data` und `config`. Was sie nicht löschen kann, steht in `data\logs\uninstall.log`. Der
Download-Cache von uv (`%LOCALAPPDATA%\uv\cache`) und die heruntergeladenen Modelle bleiben
(`.cache`, `.insightface` in Ihrem Benutzerordner). Ein Update behält einen eigenen
Installationsordner und richtet die Umgebung nur neu ein, wenn sich die Abhängigkeiten von Facet
geändert haben.

**Eine Bibliothek aus Docker übernehmen.** Die Datenbank speichert den vollständigen Pfad
jedes Fotos, und die Windows-Installation sieht dieselben Fotos unter einem anderen
(`\\NAS\Photos\...` statt `/data/photos/...`). Kopieren Sie die Datenbank nach `data`,
beenden Sie Facet und schreiben Sie dann die Pfade um, zuerst als Probelauf:

```powershell
cd "$env:LOCALAPPDATA\Facet\app"
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos" --dry-run
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos"
```

Das Werkzeug behält eine Kopie der Datenbank (`photo_scores_pro.db.before-rewrite-<Zeit>`),
verweigert das Zusammenführen eines Fotos, das schon unter dem neuen Pfad gescannt wurde, und
leert den Vektorindex, den `..\venv\Scripts\python.exe database.py --db
..\data\photo_scores_pro.db --populate-vec` neu aufbaut. Der Rückgängig-Verlauf von vor dem
Umzug gilt danach nicht mehr. Diese Befehle gehen vom Standard-Installationsordner aus. Ein
alter und ein neuer Präfix, von denen einer im anderen liegt (zum Beispiel `D:\Photos` nach
`D:\Photos\new`), werden abgelehnt; gehen Sie über einen temporären Präfix.

Docker läuft auch unter Windows; für eine NVIDIA-Karte folgen Sie der [WSL2-Anleitung](DEPLOYMENT.md#windows-wsl2-mit-einer-nvidia-gpu).

## Aktualisieren

Legen Sie zuerst eine Kopie der Bibliothek an. Eine neue Version kann ihr Format ändern, und ein
älteres Facet kann sie danach möglicherweise nicht mehr lesen. Lassen Sie einen laufenden Scan zu
Ende laufen.

**Docker**, im Ordner `facet`:

```bash
docker compose exec -u facet facet python database.py --backup   # die Bibliothek kopieren
git pull                                                         # neue Compose-Dateien
docker compose pull                                              # neues Image
docker compose up -d                                             # damit neu starten
```

- Mit einer `-f`-Liste gestartet? Geben Sie jedem Befehl dieselbe Liste mit, oder [legen Sie sie einmal in `.env` fest](#weitere-fotoordner-und-lokale-überschreibungen).
- `git pull` verweigert sich, weil Sie eine Compose-Datei bearbeitet haben, zum Beispiel ihre `image:`-Zeile?
  Führen Sie `git stash`, dann `git pull`, dann `git stash pop` aus.
- Das Scan-Protokoll meldet `Permission denied` für ein Modell? Ein früherer Befehl lief als root (ein
  einfaches `exec` ohne `-u facet`) und hat Modelldateien hinterlassen, die nur root ändern kann. Übergeben
  Sie sie einmalig an `facet`:
  ```bash
  docker compose exec -u root facet chown -R facet:facet /home/facet/.cache /home/facet/.insightface /app/pretrained_models
  ```

**Linux oder macOS, aus einem Klon.** Beenden Sie den Viewer und führen Sie dann aus:

```bash
venv/bin/python database.py --backup   # die Bibliothek kopieren
git pull
bash install.sh                        # neue Pakete und Galerie
venv/bin/python viewer.py              # die Galerie starten
```

**macOS-App.** Wählen Sie in ihrem Menü **Auf Facet … aktualisieren** ([Details](#macos-app)). Für eine
Kopie beenden Sie Facet und duplizieren zuerst seinen Ordner `library`.

**Windows.** Beenden Sie Facet, kopieren Sie seinen Ordner `data` und führen Sie dann das neue
Installationsprogramm über das alte aus ([Details](#windows)).

Die Kopie wird neben der Bibliothek als `photo_scores_pro.db.backup-<time>` abgelegt; die letzten drei
bleiben erhalten. Der erste Start einer neuen Version kann bei einer großen Bibliothek einige Minuten
dauern, weil sie dabei umgewandelt wird: siehe
[Upgrade von 1.33 oder älter](DEPLOYMENT.md#upgrade-von-133-oder-älter).

**Zurück zum alten Stand:** Beenden Sie Facet und installieren Sie zuerst die ältere Version (in einem Klon zum
Beispiel `git checkout v1.33.1`, dann `bash install.sh`): Eine neue Version würde die Bibliothek beim nächsten
Start erneut umwandeln. Löschen Sie dann `photo_scores_pro.db-wal` und `photo_scores_pro.db-shm`, falls
vorhanden, und kopieren Sie die Sicherung über `photo_scores_pro.db`. Bleiben die beiden Dateien eines
abgebrochenen Upgrades liegen, beschädigen sie die Bibliothek. Führen Sie in einem Klon vor dem nächsten
`git pull` erst `git checkout master` aus.

## Erster Start: was Sie erwartet

- **Ein Download.** Der erste Scan lädt die Modelle für Ihr Profil herunter: etwa 3,8 GB
  für `legacy`, 3,8 GB für `8gb`, 11,4 GB für `12gb`/`16gb`, 16,2 GB für `24gb`
  ([Downloadgrößen](#downloadgrößen)). Das geschieht einmalig.
- **Keine Einrichtung zum Scannen.** Facet erstellt seine Datenbank beim ersten Scan.
- **Schreibgeschützt, bis Sie ein Passwort setzen.** Zum Bearbeiten (bewerten, aussortieren,
  Alben, Personen) setzen Sie `viewer.edition_password` in `scoring_config.json` und starten
  den Viewer neu. Mit der mitgelieferten `docker-compose.yml` erzeugt das Image beim ersten
  Start eines.
- **Ihre Fotos werden nicht verändert.** Der Scan liest sie nur. Bewertungen und
  Schlagwörter zurück in die Dateien zu schreiben, ist eine separate Option
  ([Interop](INTEROP.md)).
- **Zeit.** Ein erster Scan einer großen Bibliothek dauert eine Weile, auf einem Prozessor
  länger als auf einer Grafikkarte. Sie können die Galerie durchstöbern, während er läuft.

## Prüfen, ob es funktioniert hat

```bash
python facet.py --doctor                             # ohne Docker
docker compose exec -u facet facet python facet.py --doctor   # mit Docker
```

Dies gibt Ihre Grafikkarte, das gewählte Profil und alles Fehlende aus. Wenn die Galerie
läuft, antwortet <http://localhost:5000/health> mit `ok`.

Funktioniert etwas nicht? Siehe [Abhängigkeitskonflikte beheben](#abhängigkeitskonflikte-beheben)
und [Probleme bei der GPU-Erkennung](#probleme-bei-der-gpu-erkennung).

---

# Fortgeschritten

Optional: was die Installation tut, wie Sie sie ändern, und die Abhängigkeitsreferenz.

- [Docker-Einstellungen, die Sie ändern können](#docker-einstellungen-die-sie-ändern-können)
- [Das Profil selbst wählen](#das-profil-selbst-wählen)
- [Manuelle Installation ohne install.sh](#manuelle-installation-ohne-installsh)
- [install.sh-Optionen und Makefile-Kurzbefehle](#installsh-optionen-und-makefile-kurzbefehle)
- [exiftool](#exiftool)
- [ONNX Runtime für die Gesichtserkennung](#onnx-runtime-für-die-gesichtserkennung)
- [OpenCV Headless-Build](#opencv-headless-build)
- [GPU-Gesichtsclustering mit RAPIDS cuML](#gpu-gesichtsclustering-mit-rapids-cuml)
- [Apple Silicon (Metal/MPS)](#apple-silicon-metalmps)
- [Downloadgrößen](#downloadgrößen)
- [Abhängigkeiten](#abhängigkeiten)
- [Funktionsanforderungen](#funktionsanforderungen)
- [Abhängigkeitskonflikte beheben](#abhängigkeitskonflikte-beheben)
- [Angular-Client](#angular-client)

## Docker-Einstellungen, die Sie ändern können

Bereitstellungs-Einstellungen liegen in `.env` (kopieren Sie `.env.example`):

| Schlüssel | Standard | Zweck |
|-----|---------|---------|
| `PHOTOS_DIR` | `./photos` | Host-Ordner, les- und schreibbar unter `/data/photos` eingehängt (damit XMP-Sidecars geschrieben werden können) |
| `PORT` | `5000` | Host-Port für die Galerie |
| `FACET_VRAM_PROFILE` | `auto` | `auto`, `legacy`, `8gb`, `12gb`, `16gb`, `24gb`; überschreibt `models.vram_profile` |
| `DB_PATH` | `/app/data/photo_scores_pro.db` | Datenbankpfad im Container, auf dem `./data`-Bind-Mount |
| `FACET_RETRAIN_THRESHOLD` / `FACET_RETRAIN_IDLE_S` | `auto_retrain` der Konfiguration | Auslöser für das Neutrainieren des persönlichen Rankers, für Nutzer mit vielen Bewertungen |
| `HF_TOKEN` | nicht gesetzt | Optionales Hugging-Face-Token, an den Container durchgereicht. Ohne es sind Modell-Downloads anonym und geben einen Hinweis auf „unauthenticated requests“ aus |
| `COMPOSE_FILE` | nicht gesetzt | Compose-Dateien, die für jeden `docker compose`-Befehl geladen werden; siehe [Weitere Fotoordner und lokale Überschreibungen](#weitere-fotoordner-und-lokale-überschreibungen) |

Eine Änderung an `.env` oder an einer Compose-Datei wird mit `docker compose up -d` wirksam. `docker compose restart` wendet sie nicht an.

`scoring_config.json` ist Ihre **Überschreibung**. Die ausgelieferten Werte liegen in
`config/scoring_config.default.json` innerhalb des Images. Ihre Datei enthält nur, was Sie
geändert haben; alles andere behält den ausgelieferten Wert und folgt Upgrades. Siehe
[Konfiguration](CONFIGURATION.md#standardwerte-und-ihre-überschreibung) und
[die vollständige Schlüsselreferenz](CONFIGURATION.md).

Beim ersten Start legt `docker-entrypoint.sh` `./facet-config/scoring_config.json` an:

- `docker-compose.yml` hängt sie als `FACET_CONFIG=/config/scoring_config.json` per
  Bind-Mount ein, sodass im Viewer vorgenommene Konfigurationsänderungen
  `docker compose down && up` überstehen.
- Unter Compose enthält sie ein generiertes `viewer.edition_password`, einmalig ausgegeben
  in `docker compose logs facet`. Ein einfaches `docker run` ohne `FACET_CONFIG` erzeugt
  eine leere Überschreibung und kein Passwort.
- Eine bestehende Datei wird nie überschrieben, und ihr Eigentümer und ihre Rechte bleiben
  unangetastet.

### Weitere Fotoordner und lokale Überschreibungen

`PHOTOS_DIR` hängt einen Ordner ein. Für weitere Ordner oder jede andere lokale Änderung legen
Sie `docker-compose.override.yml` neben `docker-compose.yml` an. Compose führt sie
automatisch zusammen, aber nur, wenn Sie ein einfaches `docker compose` ohne `-f` ausführen:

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

- Verwenden Sie `read_only: true` für einen Ordner, den ein anderes Werkzeug synchronisiert
  (Syncthing, icloudpd, Lightroom). Facet kann XMP-Sidecars neben die Fotos schreiben, und ein
  dort geschriebener Sidecar verbreitet sich auf jede Maschine, die den Ordner synchronisiert.
  In einen schreibgeschützten Ordner kann Facet keine Sidecars schreiben.
- Sobald `viewer.scan_directories` gesetzt ist (siehe [Befehle für den Alltag](#befehle-für-den-alltag)),
  antwortet der Viewer für jedes Foto außerhalb davon mit 404. Fügen Sie jeden zusätzlichen
  Mount dieser Liste hinzu, mit den Container-Pfaden:
  `["/data/photos", "/usr/src/app/external", "/data/archive"]`.
  Im Mehrbenutzermodus ist die Liste `users.<name>.directories`.
- Scannen Sie jeden Ordner mit seinem Container-Pfad:
  `docker compose exec -u facet facet python facet.py /data/archive`.
- Zu Immich siehe [Wie beide dieselbe Datei sehen](IMMICH.md#wie-beide-dieselbe-datei-sehen).

Die Zeilen `-f docker-compose.yml -f docker-compose.8gb.yml` oben schalten das automatische
Laden ab, die Override-Datei wird also ohne Warnung übersprungen. Um das zu vermeiden, legen Sie
die Dateiliste einmal in `.env` fest und verwenden danach ein einfaches `docker compose`:

```bash
# .env — pick the GPU file you use; use ; instead of : on Windows
COMPOSE_FILE=docker-compose.yml:docker-compose.8gb.yml
```

Hängen Sie `:docker-compose.override.yml` ans Ende dieser Zeile an, sobald die Override-Datei
existiert. Compose bricht mit einem Fehler ab, wenn eine aufgeführte Datei fehlt.

Dann verwenden `docker compose up -d`, `docker compose exec -u facet facet …` und
`docker compose logs -f` alle denselben Stack.

### Dateibesitz im Container

Facet führt `chown` und `chmod` nur für ein `scoring_config.json` aus, das es selbst
angelegt hat.

Eine Ausnahme: Ist eine bestehende Konfiguration für den `facet`-Benutzer des Containers
(uid 1000) nicht **lesbar**, übernimmt der Entrypoint ihren Besitz und meldet dies auf
stderr. Eine unlesbare Konfiguration würde Sie aus der Oberfläche aussperren. Um den Besitz
zu behalten, machen Sie sie stattdessen lesbar:
`chmod o+r facet-config/scoring_config.json`.

Unter rootless Podman/Docker gehört Ihre Datei einem uid, den der `facet`-Benutzer des
Containers nicht annehmen kann. Machen Sie sie **für den Container-Benutzer beschreibbar,
während Sie Eigentümer bleiben**:

```bash
# 100999 = die Host-Subuid, auf die der facet-Benutzer im Container (uid 1000) abgebildet wird;
# Ihre steht auf einer bereits vom Container erzeugten Datei: stat -c %u facet-config/.facet_secret
chown "$USER":100999 facet-config/scoring_config.json
chmod 664 facet-config/scoring_config.json
```

Die Datei bleibt Ihre und bearbeitbar, und Facets Schreibvorgänge erhalten das so.
Alternativen: `podman unshare chown`, um eine dem Container gehörende Datei zu bearbeiten,
oder mit Podman `--userns=keep-id:uid=1000,gid=1000`, damit der Container-Benutzer
Sie selbst ist.

> **Warnung — Upgrade von einer älteren Compose-Datei.** Frühere Versionen hängten
> `- ./scoring_config.json:/app/scoring_config.json` ein. Die ausgelieferte Compose-Datei
> tut das nicht mehr. Wenn Sie die neue übernehmen, **verschieben Sie Ihre Konfiguration
> zuerst**, sonst werden Ihre Gewichte, Kategorien und Ihr Viewer-Passwort nicht mehr gelesen:
>
> ```bash
> mkdir -p facet-config && cp scoring_config.json facet-config/scoring_config.json
> ```
>
> Behalten Sie Ihre eigene `docker-compose.yml` mit dem alten Mount, wird `./facet-config`
> aus dieser Datei befüllt, und es geht nichts verloren.
>
> Eine mitgenommene Konfiguration ist eine vollständige Kopie der alten Standardwerte. Sie
> funktioniert weiter, aber Ihre Änderungen sind schwer zu erkennen. Führen Sie
> `python database.py --compact-config` aus (unter Docker:
> `docker compose exec -u facet facet python database.py --compact-config`), um sie auf das zu
> reduzieren, was Sie geändert haben. Es legt zuerst eine Sicherung mit `0600` an und löst
> sich auf dieselbe Konfiguration auf.

Modell-Caches liegen in benannten Volumes (`facet-hf-cache`, `facet-torch-cache`,
`facet-insightface`, `facet-pretrained`) und überdauern Neustarts. `docker compose down -v`
löscht sie und erzwingt einen erneuten Download.

Das Image bündelt `exiftool`, aber **nicht** darktable. Der RAW-/Darktable-Profil-Download
des Viewers bleibt aus, es sei denn, Sie fügen dem Image eine `darktable-cli`-Binärdatei hinzu.

## Das Profil selbst wählen

- `docker-compose.legacy.yml`, `docker-compose.8gb.yml`, `docker-compose.12gb.yml`, `docker-compose.16gb.yml`,
  `docker-compose.24gb.yml` setzen jeweils `FACET_VRAM_PROFILE`; die GPU-Dateien
  reservieren außerdem das NVIDIA-Gerät.
- `docker-compose.gpu.yml` reserviert die GPU und überlässt das Profil dem
  `vram_profile` der Konfiguration (Standard `auto`).

Drei Images werden veröffentlicht:

| Image | Inhalt | Entpackt |
|-------|----------|----------|
| `ghcr.io/ncoevoet/facet:latest` | Schlanker CPU-Build | 3,63 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda` | CUDA 12.8, PyTorch `sm_75`-`sm_120` (Turing–Blackwell, einschl. RTX-50-Serie); Standard für `8gb`/`12gb`/`16gb`/`24gb` | 10,5 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda-legacy` | CUDA 12.6, PyTorch `sm_50`-`sm_90` (Maxwell, Pascal, Volta–Hopper); siehe [Ältere NVIDIA-Karte](#ältere-nvidia-karte-maxwell-pascal-volta) | 8,8 GB |

- Beide CUDA-Images liefern `onnxruntime-gpu` (1.26.0, CUDA 12) anstelle von
  `onnxruntime` mit, sodass die Gesichtserkennung auf der GPU läuft. Das CPU-Image behält
  `onnxruntime`.
- Alle drei sind ausschließlich `linux/amd64`. Docker auf ARM wird noch nicht unterstützt, auch nicht mit
  einem lokalen Build ([warum](DEPLOYMENT.md#das-veröffentlichte-image-ausführen)). Auf einem Mac mit
  Apple Silicon [installieren Sie ohne Docker](#installation-ohne-docker).
- `docker compose build` (oder `up --build`) baut aus diesem Repository. Build-Argumente:
  `BASE_IMAGE`, `STRIP_TORCH`, `REQUIREMENTS_LOCK`, `ORT_GPU_VERSION`
  (siehe `Dockerfile`).

Ohne Docker verwenden Sie die Umgebungsvariable oder den Konfigurationsschlüssel:

```bash
FACET_VRAM_PROFILE=8gb python facet.py /path/to/photos
```

Die Schwellenwerte, die `auto` anwendet, stehen unter
[Konfiguration › Automatische VRAM-Erkennung](CONFIGURATION.md#automatische-vram-erkennung).

## Kommerzielle Installation und die eingeschränkten Pakete

`insightface` und `pyiqa` (mit `openai-clip`, `facexlib` und `onnxruntime`, die nur sie
benötigen) liefern Modellgewichte unter nichtkommerziellen Bedingungen. Sie gehören nicht
zur Basisinstallation. Sie liegen in den Extras `faces-insightface` und `iqa` sowie in
`requirements.restricted.txt` (plus `requirements.restricted.lock.txt` und
`requirements.legacy.restricted.lock.txt` für Docker).

> **Breaking Change.** `pip install -e .` und `pip install -r requirements.txt` allein
> enthalten insightface und pyiqa nicht mehr. Verwenden Sie `pip install -e .[all]` oder
> `pip install -r requirements.txt -r requirements.restricted.txt`. `install.sh` und das
> Standard-Docker-Image installieren beides.

| Ziel | Befehl |
|------|---------|
| Alles (Standard) | `bash install.sh` oder `pip install -e .[all]` |
| Kommerziell unbedenklich | `bash install.sh --commercial` |
| Kommerziell unbedenklich, von Hand | `pip install -r requirements.txt`, dann `pip install mediapipe==0.10.33 --no-deps` und `pip install -e .[commercial]` |
| Kommerziell unbedenklich, Docker | `docker build --build-arg FACET_LICENSING=commercial .` |

- `pip install -e .[all]` und das Extra `faces-insightface` installieren das
  CPU-`onnxruntime`. Führen Sie auf einem CUDA-Rechner danach den GPU-Befehl aus
  [ONNX Runtime für die Gesichtserkennung](#onnx-runtime-für-die-gesichtserkennung) aus.
  `bash install.sh` und die CUDA-Images tun das bereits.
- Installieren Sie `mediapipe` immer mit `--no-deps`, sonst installiert dessen
  `opencv-contrib-python` den `cv2`-Namensraum doppelt. Das Extra `commercial` deklariert
  dessen Laufzeitabhängigkeiten (`absl-py`, `flatbuffers`, `matplotlib`).
  Wo es für 0.10.33 kein Wheel gibt (Windows oder Linux auf ARM, Intel-Macs), führen Sie stattdessen `pip uninstall mediapipe` aus und installieren Sie dafür kein matplotlib.
- `python-ofiq` (die OFIQ-Gesichtsqualitäts-Bindings) bietet nur Wheels für Linux x86-64
  und macOS arm64. Installieren Sie es dort, wo verfügbar, von Hand mit
  `pip install python-ofiq`.

Eine kommerzielle Installation schaltet den Modus nicht um. Setzen Sie ihn in Ihrer
Überschreibung: `{ "licensing": { "mode": "commercial" } }`. Das Docker-Build-Argument
setzt außerdem `FACET_LICENSING_MODE=commercial`. `python facet.py --doctor` zeigt den
aktiven Lizenzmodus und im kommerziellen Modus die Komponenten, die ein Scan laden würde
(YuNet, SFace, Q-ReAlign).

## Manuelle Installation ohne install.sh

Erfordert Python 3.12 (3.10+ funktioniert) und Node.js 24.15.0 oder neuer (innerhalb von 24.x) für den Galerie-Build.

```bash
# 1. Virtuelle Umgebung erstellen und aktivieren
python3 -m venv venv
source venv/bin/activate

# 2. Zuerst PyTorch installieren, passend zu Ihrer CUDA-Version:
#    cu128 = CUDA 12.8+/13.x, cu126 = 12.6-12.7, cu124 = 12.4-12.5, cu118 = 11.8-12.3.
#    Auch Ihre KARTE zählt: Maxwell/Pascal/Volta (GTX 900/10-Serie, Titan V) brauchen cu126,
#    selbst mit einem CUDA-12.8-Treiber. Prüfen: `nvidia-smi --query-gpu=compute_cap --format=csv`
#    Im Zweifel siehe https://pytorch.org/get-started/locally/, aber nicht cu135: Dort gibt es keine Version unter 2.16.
#    Behalten Sie die Versionsgrenzen bei: PyTorch 2.16 und neuer kann LIQE, TOPIQ NR-Face und SAMP-Net nicht laden.
pip install "torch<2.16" "torchvision<0.30" --index-url https://download.pytorch.org/whl/cu128

# 3. Den Rest in einem Rutsch installieren, damit pip den gesamten Graphen auflöst
pip install -r requirements.txt -r requirements.restricted.txt
# Ohne Grafikkarte (x86-64, Windows oder Linux): zusätzlich OpenVINO für eine viel schnellere Motiverkennung:
# pip install -r requirements.cpu.txt

# 4. Nur CUDA, NACH Schritt 3: die GPU-ONNX-Runtime einsetzen (passend zu Ihrem PyTorch-CUDA-Build)
pip uninstall -y onnxruntime onnxruntime-gpu
pip install "onnxruntime-gpu>=1.19.0,<1.27"   # CUDA 12.x PyTorch (cu124, cu126, cu128)
# Nur CPU oder CUDA 11.8 (cu118): Behalten Sie, was Schritt 3 installiert hat, oder installieren Sie es neu mit
# pip install "onnxruntime>=1.15.0"

# 5. NACH Schritt 3 und 4: nur den Headless-Build von OpenCV behalten (der GUI-Build braucht libGL.so.1)
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"

# 6. Die Web-Galerie bauen
cd client && npm ci && npm run build && cd ..

# 7. Ausführen
python facet.py /path/to/photos
python viewer.py
```

Die Reihenfolge der Schritte ist wichtig: Bei Paketen, die sich Dateien teilen
(`onnxruntime`/`onnxruntime-gpu`, `opencv-python`/`opencv-python-headless`), gewinnt das
zuletzt installierte. `install.sh` wendet die Untergrenze für die Karte und beide Tausche
automatisch an.

Überprüfen Sie die Umgebung:

```bash
python -c "import torch, cv2, fastapi, insightface, open_clip, pyiqa, numpy, scipy, sklearn, PIL, imagehash, rawpy, tqdm, exifread; print('All imports successful')"
```

Fehler? Siehe [Abhängigkeitskonflikte beheben](#abhängigkeitskonflikte-beheben).

## install.sh-Optionen und Makefile-Kurzbefehle

`install.sh`:

1. prüft Node.js 24.15.0+ (24.x) und npm, außer bei `--skip-client`, sucht dann ein Python 3.10+ und legt das `venv` an;
2. erkennt das Betriebssystem und die GPU (Apple Silicon → Metal, sonst `nvidia-smi` → passender CUDA-Build);
3. installiert PyTorch, `requirements.txt`, `transformers` und `accelerate`, dazu `requirements.cpu.txt` beim CPU-Build von PyTorch;
4. tauscht die richtige [ONNX Runtime](#onnx-runtime-für-die-gesichtserkennung) und den
   [Headless-Build von OpenCV](#opencv-headless-build) ein;
5. prüft auf `exiftool`, baut den Angular-Client und verifiziert jeden Import (Exit-Status 1, wenn einer fehlschlägt).

Wenn Sie den Code aktualisieren und `install.sh` erneut ausführen, wird die Galerie neu gebaut, auch wenn `client/dist` bereits existiert. Der Build nutzt die eingecheckte Lockfile (`npm ci`) und ein temporäres Verzeichnis, bevor der ausgelieferte Client ersetzt wird. Ein Fehler bei Abhängigkeiten oder Kompilierung lässt das vorherige Frontend bestehen und beendet mit einem Wert ungleich null. Schlägt das Veröffentlichen fehl, stellt der Installer das vorherige Frontend wieder her; schlägt auch die Wiederherstellung fehl, gibt er das behaltene Backup-Verzeichnis zur Wiederherstellung aus.

| Flag | Wirkung |
|------|--------|
| `--cpu` | Erzwingt reines CPU-PyTorch (kein CUDA) |
| `--cuda VERSION` | Überschreibt die erkannte CUDA-Version (z. B. `--cuda 12.8`) |
| `--skip-client` | Überspringt die Node/npm-Prüfungen und den Build des Angular-Frontends; behält das aktuelle Frontend |
| `--no-uv` | Verwendet pip statt uv |
| `--commercial` | Kommerziell unbedenkliche Installation: ohne insightface, pyiqa und ONNX Runtime, mediapipe mit `--no-deps`; `licensing.mode` setzen Sie selbst auf `commercial` |

Das Installationsskript verwendet die aktive virtuelle Umgebung für Pakete und Prüfungen und speichert ein explizites `--cpu` für `--doctor`. Die Standardinstallation behält nur Headless-OpenCV für `cv2`. Deshalb kann `pip check` für InsightFace oder facexlib ein fehlendes `opencv-python` melden, obwohl `import cv2` funktioniert.

| Make-Ziel | Führt aus |
|-------------|------|
| `make install` / `make install-cpu` | `install.sh`, automatisch erkannt oder nur CPU |
| `make client` | Angular-Frontend neu bauen |
| `make doctor` | `python facet.py --doctor` |
| `make run` | `python viewer.py` |
| `make up` / `make up-gpu` | `docker compose up`, CPU oder NVIDIA |
| `make test` / `make test-cov` | pytest, mit oder ohne Coverage |
| `make clean` | `venv`, `client/dist`, `client/node_modules` entfernen |

## exiftool

exiftool liefert die beste EXIF-Extraktion für jedes Format. Ohne es greift Facet auf
`exifread` zurück (verarbeitet alle RAW-Formate), dann auf PIL (nur JPEG/TIFF/DNG).

| OS | Befehl |
|----|---------|
| Ubuntu/Debian | `sudo apt install libimage-exiftool-perl` |
| macOS | `brew install exiftool` |
| Windows | Download von [exiftool.org](https://exiftool.org/) |

## ONNX Runtime für die Gesichtserkennung

Die Gesichtserkennung (InsightFace) läuft über ONNX Runtime: `onnxruntime` (CPU) oder
`onnxruntime-gpu` (CUDA). Beide teilen sich das Verzeichnis `onnxruntime/`, daher kann nur
eines installiert sein; das zuletzt von pip installierte gewinnt. `insightface` hängt vom
CPU-Build ab, daher bringt seine Installation (`requirements.restricted.txt`,
`pip install -e .[all]`, das Extra `faces-insightface`) den CPU-Build zurück. Installieren
Sie auf einem CUDA-Rechner das GPU-Paket **nach** diesen und entfernen Sie zuvor beide Namen.

`bash install.sh` erledigt das auf x86_64 mit einem CUDA-12-PyTorch und testet danach eine
echte CUDA-Sitzung (wie `--doctor`). Führen Sie es erneut aus, um ein defektes `venv` zu
reparieren oder zwischen CPU und GPU zu wechseln. Die CUDA-Docker-Images tun dasselbe.
CPU-Installationen, CUDA 11.8 (cu118), macOS, das CPU-Image und aarch64 (kein
CUDA-12-Wheel von `onnxruntime-gpu`) behalten `onnxruntime`.

Wählen Sie von Hand die Zeile für Ihren **PyTorch**-CUDA-Build:

| PyTorch-Build | Befehl |
|---------------|---------|
| Nur CPU oder CUDA 11.8 (cu118) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime>=1.15.0"` |
| CUDA 12.x (cu124, cu126, cu128) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime-gpu>=1.19.0,<1.27"` |

- **Richten Sie sich nach PyTorch, nicht nach dem Treiber.** Die CUDA-Version, die
  `nvidia-smi` ausgibt, ist die neueste, die der Treiber unterstützt; ein CUDA-13-Treiber
  führt weiterhin das cu128-PyTorch aus. `python facet.py --doctor` zeigt den Build von
  PyTorch in der Zeile `CUDA (compiled)`.
- **Behalten Sie den Versionsbereich.** `onnxruntime-gpu` 1.19–1.26 sind CUDA-12-Builds;
  1.27+ benötigen CUDA-13-Bibliotheken. Eine unbegrenzte Installation wirkt in Ordnung,
  läuft aber unbemerkt auf der CPU. Für ein von Hand installiertes CUDA-13-PyTorch passt
  `"onnxruntime-gpu>=1.27.0"` (ungetestet).
- **CUDA 11.8 hat keinen brauchbaren GPU-Build.** Das alte CUDA-11-`onnxruntime-gpu`
  benötigt cuDNN 8, aber das cu118-PyTorch nutzt cuDNN 9. Für Gesichtserkennung auf der GPU
  aktualisieren Sie den Treiber auf einen, der CUDA 12.4 oder neuer meldet, und führen
  `install.sh` erneut aus.
- **Setzen Sie die Anforderung in Anführungszeichen.** Ohne sie legt
  `pip install onnxruntime-gpu>=1.19.0,<1.27` eine leere Datei namens `=1.19.0,` an und
  scheitert mit `1.27: No such file or directory`. Löschen Sie diese Datei.
- **Deinstallieren Sie beide Namen.** `pip uninstall onnxruntime` gefolgt von
  `pip install onnxruntime-gpu` hinterlässt `import onnxruntime` als leeres Paket, und
  InsightFace scheitert mit `module 'onnxruntime' has no attribute 'InferenceSession'`.

Nach dem Tausch meldet `pip check`: „insightface ... requires onnxruntime, which is not
installed“ (`uv pip check`: „The package `insightface` requires `onnxruntime`, but it's not
installed“). Das ist harmlos: `onnxruntime-gpu` stellt dasselbe Modul bereit. Ebenso ist es
nach dem OpenCV-Tausch harmlos, dass `insightface` und `facexlib` `opencv-python` verlangen.
Ein späteres `pip install -r requirements.txt` bringt das GUI-OpenCV zurück; wiederholen
Sie den [OpenCV-Tausch](#opencv-headless-build) oder führen Sie `install.sh` erneut aus.

**Prüfen:** Der Abschnitt **ONNX Runtime** von `python facet.py --doctor` listet Paket,
Version und Execution Providers und warnt (mit der Abhilfe), wenn beide Pakete installiert
sind oder der Import scheitert. Auf CUDA führt er eine Testsitzung aus; die Zeile
`CUDA session` ist nur OK, wenn sie wirklich auf `CUDAExecutionProvider` läuft. Der Test
benötigt das Paket `onnx` und entfällt auf der CPU und im kommerziellen Modus. Ein Scan auf
CUDA warnt außerdem einmal, wenn InsightFace auf der CPU läuft.

In Docker geht eine Reparatur im Container beim nächsten `docker run` verloren: Ziehen Sie
ein aktuelles Image oder bauen Sie es neu. Die CUDA-Images setzen `onnxruntime-gpu` 1.26.0
über das Build-Argument `ORT_GPU_VERSION`; setzen Sie nie 1.27 oder neuer (CUDA 13).

## OpenCV Headless-Build

`opencv-python` (GUI) und `opencv-python-headless` teilen sich das Verzeichnis `cv2/`; das
zuletzt installierte gewinnt. Die Abhängigkeiten von Facet ziehen beide nach. Der GUI-Build
braucht `libGL.so.1`, das Debian, WSL und schlanke Hosts nicht mitbringen, daher scheitert
`import cv2` mit `ImportError: libGL.so.1: cannot open shared object file`. Facet öffnet
keine OpenCV-Fenster, der Headless-Build genügt also.

`bash install.sh` behält in jedem Modus nur den Headless-Build, auch bei `--commercial`.
Die Docker-Images sind nicht betroffen (sie installieren `libgl1`). Um ein `venv` von Hand
zu reparieren, ersetzen Sie `<version>` durch die Version, die `pip list` für eines der
beiden Pakete zeigt:

```bash
pip uninstall -y opencv-python opencv-python-headless && pip install --no-deps "opencv-python-headless==<version>"
```

Der Abschnitt **OpenCV** von `python facet.py --doctor` zeigt `[OK]`, wenn sich `cv2`
importieren lässt, sonst den Importfehler und den Reparaturbefehl mit Ihrer eingesetzten
Version. Beide Pakete bei funktionierendem Import sind in Ordnung (die Docker-Images
liefern beide mit `libgl1`). Scheitert ein Kern-Import wie `cv2`, gibt `install.sh`
„Installation finished with errors“ aus und endet mit Status 1.

## GPU-Gesichtsclustering mit RAPIDS cuML

Facet gruppiert Gesichter auf dem Prozessor: 145.791 Gesichter dauerten etwa 8 Minuten auf einem
Desktop-Prozessor mit 6 Kernen (Ryzen 5 7600X). Mit einer NVIDIA-GPU können Sie stattdessen RAPIDS cuML
verwenden. Seine Gruppen weichen davon ab ([Details](FACE_RECOGNITION.md#gpu-clustering-cuml)).
Es benötigt conda:

```bash
conda create -n facet python=3.12
conda activate facet
conda install -c rapidsai -c conda-forge -c nvidia cuml cuda-version=12.0
# oder: pip install --extra-index-url https://pypi.nvidia.com/ "cuml-cu12"
pip install -r requirements.txt
# requirements.txt installiert opencv-python, den GUI-Build (braucht libGL.so.1): nur den Headless-Build behalten
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"
```

Ist cuML installiert, nutzt das Clustering automatisch die GPU (`face_clustering.use_gpu`
in `scoring_config.json`). Die Docker-Images enthalten es nicht.
`legacy` clustert immer auf dem Prozessor.

## Apple Silicon (Metal/MPS)

Es wird kein zusätzliches GPU-Paket benötigt. Installieren Sie mit `bash install.sh` und
prüfen Sie dann, ob `python facet.py --doctor` `Facet runtime device: mps` meldet. Facet
aktiviert den CPU-Fallback von PyTorch für nicht unterstützte Operatoren. Zum Vergleich:

```bash
FACET_DEVICE=cpu python facet.py /path/to/photos --pass embeddings --force
FACET_DEVICE=mps python facet.py /path/to/photos --pass embeddings --force
```

- `FACET_DEVICE=cpu` deaktiviert die Beschleunigung; `FACET_DEVICE=mps` verlangt sie und
  scheitert, wenn sie nicht verfügbar ist. `FACET_DEVICE=cuda` scheitert genauso, wenn
  PyTorch kein CUDA-Gerät sieht (z. B. `CUDA_VISIBLE_DEVICES=''`).
- InsightFace bleibt auf dem Prozessor (es ist ein ONNX-Runtime-Modell).
- TOPIQ-Werte können leicht von CPU/CUDA abweichen. Auf MPS wird ein Foto, dessen Seiten
  keine Vielfachen von 32 sind, zuerst mittig zugeschnitten (aus 1024×682 wird 1024×672).

`vram_profile: "auto"` bemisst das Profil anhand des gesamten Unified Memory:

| Gesamter Unified Memory | Von `auto` gewähltes Profil |
|----------------------|----------------------------|
| unter 16GB | `legacy` |
| 16-31GB | `8gb` |
| 32-47GB | `16gb` |
| 48GB und mehr | `24gb` |

Jede Schwelle beträgt etwa das Doppelte des Modellspeicherbedarfs des Profils, weil macOS
und andere Anwendungen diesen Speicher mitnutzen. Ein Mac, der auslagert, ist langsamer als
einer mit einem kleineren Profil. Ein ausdrücklich gesetztes Profil wird immer so
übernommen, wie es steht.

### Speicher auf einem Mac

Wenn die Aktivitätsanzeige zeigt, dass Facet mehr Speicher nutzt, als der Mac hat, oder
der Swap-Speicher während eines Scans weiter wächst, versuchen Sie diese Schritte in dieser
Reihenfolge.

**1. Begrenzen Sie den Speicherpool von PyTorch:**

```bash
PYTORCH_MPS_HIGH_WATERMARK_RATIO=1.0 python facet.py /path/to/photos
```

`1.0` bedeutet „die vom Mac empfohlene Arbeitsspeichergröße, nicht mehr“. Ein Durchlauf
kann dann mit „out of memory“ abbrechen, statt zu swappen, was besser ist, als wenn der Mac
zum Stillstand kommt.

**Gewichte werden einzeln geladen.** Unter macOS setzt Facet standardmäßig
`HF_DEACTIVATE_ASYNC_LOAD=1`, weil gleichzeitiges Laden einen Scan auf MPS zum Absturz
bringen kann. Es gibt nichts zu konfigurieren; setzen Sie selbst `HF_DEACTIVATE_ASYNC_LOAD=0`,
um das gleichzeitige Laden zurückzubekommen.

**2. Deaktivieren Sie das aufwendigste optionale Modell.** Fügen Sie
`scoring_config.json` nur diesen Schlüssel hinzu:

```json
{
  "models": { "profiles": { "16gb": { "saliency_enabled": false } } }
}
```

`saliency_enabled` schaltet die Motiverkennung ab. Ästhetik, Komposition, Gesichter und technische Qualität werden weiterhin
bewertet. Nutzen Sie den Profil-Schlüssel Ihres Mac: `"16gb"` bei 32-47GB, `"24gb"` ab 48GB.
Haben Sie Q-ReAlign eingeschaltet oder gewichtet, schaltet `"iqa_extended": {"qrealign": false}` es ebenfalls ab; entfernen Sie dann auch die Gewichtung, sonst fehlt ihr Anteil in diesen Bewertungen.

**3. Verarbeiten Sie weniger Fotos auf einmal:**

```json
{ "processing": { "ram_chunk_size": 4,
                  "auto_tuning": { "min_ram_chunk_size": 4, "max_ram_chunk_size": 4 } } }
```

Setzen Sie alle drei, sonst verschiebt die automatische Abstimmung die Chunk-Größe zwischen
`min_ram_chunk_size` und `max_ram_chunk_size`.

## Downloadgrößen

Modelle werden bei der ersten Verwendung heruntergeladen nach:

- `~/.cache/huggingface/` (Hugging-Face-Modelle)
- `~/.cache/torch/hub/` (PyIQA-Gewichte)
- `~/.insightface/` (Gesichtserkennung)
- `pretrained_models/` in der Repository-Wurzel: `samp_net.pth`,
  `face_landmarker.task` und `aesthetic_predictor_weights.pth` (nur `legacy`/`8gb`).
  Setzen Sie `FACET_MODELS_DIR`, um sie an einem anderen Ort abzulegen, zum Beispiel wenn der
  Installationsordner schreibgeschützt ist. Ein konfigurierter Pfad, der mit `pretrained_models/`
  beginnt (`samp_net.model_path`, `piaa_prior.models_dir`), folgt dieser Variable.

In Docker sind dies benannte Volumes (`pretrained_models/` ist `facet-pretrained`), sodass
bei einer Neuerstellung des Containers nichts erneut heruntergeladen wird. Keine Gewichte
sind ins Image eingebacken.

Die Größen sind dezimal (GB = 10⁹ Byte, MB = 10⁶ Byte).

| Modell | Größe | Profile |
|-------|------|----------|
| CLIP ViT-L-14 laion2b (Embeddings + CLIP-Tagging + CLIP-MLP-Ästhetik) | 1,711 GB | `legacy`/`8gb` |
| Ästhetik-MLP-Kopf (`sac+logos+ava1-l14-linearMSE.pth`) | 3,7 MB | nur `legacy`/`8gb` |
| SigLIP 2 NaFlex SO400M (Embeddings) | 4,581 GB | `12gb`/`16gb`/`24gb` |
| Qwen3.5-2B (VLM-Tagging) | 4,571 GB | `12gb`/`16gb` |
| Qwen3.5-4B (VLM-Tagging) | 9,343 GB | `24gb` |
| Qwen2-VL-2B (Komposition) | 4,430 GB | standardmäßig keines; siehe Anmerkung 1 |
| InsightFace buffalo_l (Gesichter) | 289 MB Download / 630 MB auf der Platte (das Zip bleibt neben den `.onnx`-Dateien erhalten) | alle |
| SAMP-Net-Gewichte (Komposition) | 183 MB | alle |
| BiRefNet_dynamic (Motiverkennung) | 445 MB | alle |
| TOPIQ NR (Ästhetikmodell) | 181 MB | `12gb`/`16gb`/`24gb` |
| TOPIQ IAA (ergänzende Ästhetik) | 508 MB | alle |
| TOPIQ NR-Face (ergänzende Gesichtsqualität) | 291 MB | alle |
| LIQE (ergänzende Qualität/Verzerrung) | 354 MB | alle |
| Q-ReAlign-Mini-0.8B (`iqa_extended.qrealign`) | 2,235 GB | `8gb`/`12gb`/`16gb`/`24gb`, **nur bei Bedarf** (`true`, eine Kategoriegewichtung oder der kommerzielle Modus); mit `true` oder im kommerziellen Modus auch `legacy` |

1. Qwen2-VL-2B wird nur geladen, wenn Sie `composition_model: "qwen2-vl-2b"` **und**
   `processing.mode: "single-pass"` setzen; es ersetzt SAMP-Net. Außerhalb des
   kommerziellen Modus funktioniert das nur bei `legacy`/`8gb`: Bei `12gb`/`16gb`/`24gb` fällt
   Single-Pass auf Multi-Pass zurück, das keinen Qwen2-VL-Pass hat.

Summen pro Profil (Download): `legacy` 3,79 GB · `8gb` 3,79 GB · `12gb`/`16gb` 11,41 GB ·
`24gb` 16,18 GB · `24gb` mit Qwen2-VL-Komposition etwa 11,3 GB (nur im kommerziellen Modus, siehe Anmerkung 1; SigLIP 2, Qwen2-VL, Q-ReAlign und die kommerziellen Gesichtsmodelle). Zu den anderen Summen kommt Q-ReAlign, wenn eingeschaltet, mit 2,24 GB hinzu.

Die Docker-Images selbst, vor jedem Modell-Download: `latest` 3,63 GB entpackt,
`latest-cuda` 10,5 GB, `latest-cuda-legacy` 8,8 GB
([Bereitstellung › Image-Größe](DEPLOYMENT.md#image-größe)). Komprimierte Downloadgrößen
sind noch nicht gemessen.

Optionale Modelle, nicht in den Summen enthalten:

| Modell | Größe | Auslöser |
|-------|------|---------|
| DeQA-Score-Mix3 (`iqa_extended.deqa`) | 16,41 GB | standardmäßig aus |
| SigLIP-so400m-patch14-384-Backbone (`iqa_extended.aesthetic_v25`) | 3,515 GB | standardmäßig aus, **veraltet** (`qrealign` vorziehen) |
| Helsinki-NLP OPUS-MT, pro Zielsprache (Untertitel-Übersetzung) | en→fr 303 MB · en→de 298 MB · en→es 312 MB · en→it 343 MB · en→pt 465 MB | nur für die Sprachen, die Sie aktivieren |
| MediaPipe `face_landmarker.task` | 3,76 MB | beim ersten Gesichtsdurchlauf, wenn `mediapipe` installiert ist (nach v1.33.1 veröffentlichte x86_64-Docker-Images enthalten es) |

`reverse_geocoder` braucht keinen Download; seine Daten sind im Wheel enthalten.

Die SAMP-Net-Gewichte stammen aus dem
[model-weights-v1-Release](https://github.com/ncoevoet/facet/releases/download/model-weights-v1/samp_net.pth).
Sehen Sie `Failed to download SAMP-Net weights: HTTP Error 404: Not Found` (offline oder
eingeschränktes Netzwerk), laden Sie die Datei herunter und legen Sie sie unter
`pretrained_models/samp_net.pth` ab.

## Abhängigkeiten

### Erforderliche Pakete

| Paket | Zweck |
|---------|---------|
| `torch`, `torchvision` | Deep-Learning-Framework (separat installiert, siehe oben) |
| `open-clip-torch` | CLIP-Embeddings/Tagging (legacy/8gb-Profile) |
| `pyiqa` | TOPIQ und weitere Qualitäts-/Ästhetikmodelle |
| `opencv-python` | Bildverarbeitung |
| `pillow` | Bildladen, einschließlich PNG/GIF/WebP/BMP/TIFF/AVIF (AVIF erfordert pillow>=11.3) |
| `imagehash` | Perzeptuelles Hashing für die Serienbilderkennung |
| `rawpy` | RAW-Dateiunterstützung |
| `fastapi`, `uvicorn` | API-Server |
| `pyjwt` | JWT-Authentifizierung |
| `numpy` | Numerische Operationen |
| `tqdm` | Fortschrittsbalken |
| `exifread` | EXIF-Metadaten-Extraktion |
| `insightface` | Gesichtserkennung und -wiedererkennung |
| `transformers`, `accelerate`, `jinja2` | SigLIP/BiRefNet/VLM-Modelle (8gb+-Profile) |
| `scipy` | Wissenschaftliches Rechnen |
| `hdbscan` | Gesichtsclustering (zieht scikit-learn nach) |
| `reverse_geocoder` | Reverse-Geocoding für GPS |
| `psutil` | Auto-Tuning der Stapelverarbeitung (Systemüberwachung) |
| `aiosqlite` | Asynchrones SQLite für die FastAPI-Lese-Endpunkte |
| `sqlite-vec` | Semantische Suche auf der Festplatte (greift auf einen In-Memory-NumPy-Cache zurück); `pip install -e .[vec]` |
| `tifffile`, `imagecodecs` | JPEG-XL-Fotos und Vorschauen zusammengefügter Lightroom-Classic-13+-DNGs (HDR/Panorama/Verbessern) |

Alle diese sind in `requirements.txt` enthalten, außer `pyiqa` und `insightface`, die in `requirements.restricted.txt` stehen (siehe [Kommerzielle Installation und die eingeschränkten Pakete](#kommerzielle-installation-und-die-eingeschränkten-pakete)). Kein Profil benötigt zusätzliche Basis-Pakete.

### Optionale Pakete

Jedes schaltet eine Funktion frei; ohne es wird die Funktion übersprungen oder ein
Fallback verwendet.

| Paket | Schaltet frei | Ohne es |
|---------|---------|-----------|
| `watchdog` | Der Überwachungsmodus (`--watch`) bemerkt neue Fotos sofort; **nicht in `requirements.txt`**, Installation mit `pip install .[watch]` | `--watch` listet nur alle 10 Minuten die Ordner auf (`--watch-poll`) |
| `pillow-heif` | HEIF/HEIC-Dekodierung | HEIF/HEIC-Dateien werden übersprungen |
| `rawpy` | RAW-Dekodierung (CR2/CR3/NEF/ARW/…), bereits in `requirements.txt` | RAW-Dateien werden übersprungen |
| `cuml`, `cupy` | GPU-Gesichtsclustering (conda + CUDA) | Clustering auf der CPU via `hdbscan` (Standard) |
| `onnxruntime-gpu` | GPU-Gesichtserkennung, **anstelle von** `onnxruntime` ([Details](#onnx-runtime-für-die-gesichtserkennung)) | CPU-`onnxruntime` (langsamer) |
| `openvino` | Viel schnellere Motiverkennung ohne Grafikkarte (x86-64, Windows und Linux, AVX2, Python 3.11+): `pip install -r requirements.cpu.txt` ([Details](COMMANDS.md#motiv-salienz)) | PyTorch (langsamer) |
| `aesthetic-predictor-v2-5` | Bewerter `aesthetic_v25` (`pip install -e .[iqa-extended]`, `iqa_extended.aesthetic_v25`, standardmäßig aus). **Veraltet** (AGPL-3.0, seit 2024-12-18 unmaintained); bevorzugen Sie `qrealign`, das kein zusätzliches Paket benötigt | `aesthetic_v25` nicht verfügbar |
| `darktable-cli` (System) | RAW-/Darktable-Profil-Export aus dem Viewer | Nur Original-/eingebetteter Download angeboten |
| `exiftool` (System) | Beste EXIF-/GPS-Extraktion | Greift auf `exifread`, dann PIL zurück |

## Funktionsanforderungen

Der Großteil von Facet läuft überall (CPU, jedes Profil). Einige Funktionen benötigen eine
GPU, ein höheres **VRAM-Profil**, ein optionales Paket oder das **Bearbeitungspasswort** /
die **Superadmin**-Rolle des Viewers. In der Dokumentation verwendete Kennzeichnungen:
`[GPU]` · `[12gb/16gb/24gb]` (VRAM-Profil) · `[Edition]` · `[Superadmin]` · `[Optional: pkg]`.

| Funktion | GPU | Profil | Auth | Optionales Paket |
|---------|:---:|---------|:----:|------------------|
| Bewertung / Scan (Grundfunktion) | optional | beliebig (`legacy` = CPU) | — | — |
| TOPIQ-Ästhetik | ja | `12gb`/`16gb`/`24gb` | — | — |
| Ergänzende IQA (TOPIQ IAA, NR-Face, LIQE) | optional | beliebig (`legacy` = CPU) | — | — |
| SigLIP-2-Embeddings | ja | `12gb`/`16gb`/`24gb` | — | — |
| VLM-Tagging (Qwen3.5) | ja | `12gb`/`16gb`/`24gb` | — | — |
| Kompositionsmuster (SAMP-Net) | optional | beliebig (`legacy` = CPU) | — | — |
| Motiverkennung (BiRefNet) | optional | beliebig (`legacy` = CPU) | — | — |
| KI-Beschreibungen (erzeugen / ansehen) | ja | `12gb`/`16gb`/`24gb` | edition (Erzeugen) | — |
| KI-Beschreibungen (bearbeiten) | ja | `12gb`/`16gb`/`24gb` | edition | — |
| VLM-Kritik | ja | `12gb`/`16gb`/`24gb` | edition (Erzeugen) | — |
| Gesichtserkennung / -extraktion (InsightFace) | empfohlen (CPU funktioniert, langsam) | beliebig | — | — |
| Gesichtsclustering (HDBSCAN) | nein (CPU) | beliebig | — | `cuml`/`cupy` (optionale GPU-Beschleunigung) |
| Semantische Suche | nein | beliebig | — | `sqlite-vec` (greift auf NumPy zurück) |
| RAW-/HEIF-Dekodierung | nein | beliebig | — | `rawpy` / `pillow-heif` |
| Überwachungsmodus (`--watch`) | nein | beliebig | — | `watchdog` (listet sonst nur die Ordner auf) |
| GPS-Extraktion / Darktable-Export | nein | beliebig | — | `exiftool` / `darktable-cli` |
| Bewertungen, Favoriten, Gesichts- & Personenbearbeitungen, Aussortieren | nein | beliebig | edition | — |
| Scans über die Web-Oberfläche auslösen | nein | beliebig | edition (Einzelbenutzer) / superadmin (Mehrbenutzer) | — |
| Mehrbenutzerbetrieb (benutzerspezifische Bewertungen & Rollen) | nein | beliebig | rollenbasiert | — |

Das Bearbeitungspasswort und die Benutzerrollen werden in `scoring_config.json` gesetzt;
siehe [Konfiguration](CONFIGURATION.md).

> Keine lokale GPU? Richten Sie VLM-Tagging, Beschreibungen und Kritik mit `vlm_backend` in
> `scoring_config.json` auf einen entfernten Ollama- oder OpenAI-kompatiblen Server aus.
> Diese Funktionen laufen dann auch auf den Profilen `legacy`/`8gb`.

## Abhängigkeitskonflikte beheben

Die ML-Pakete von Facet (`torch`, `open-clip-torch`, `insightface`, …) ziehen viele
Abhängigkeiten nach, und ihre einzelne Installation kann sich gegenseitig beschädigen.

**Symptome:** Jede Installation verlangt noch ein weiteres Paket; Versionskonflikte zwischen
`torch`, `numpy`, `huggingface-hub` oder `open-clip-torch`; `pip install` gelingt, aber
`import` scheitert.

**1. Alles auf einmal installieren:** `pip install -r requirements.txt`, damit pip den
vollständigen Graphen löst. Installieren Sie Pakete nicht einzeln
(`pip install open-clip-torch && pip install insightface && ...`).

**2. Verwenden Sie [uv](https://docs.astral.sh/uv/)**: `uv` löst den ganzen Graphen vor der
Installation auf:

```bash
pip install uv
uv pip install -r requirements.txt
# Oder mit dem CUDA-Index für PyTorch:
uv pip install -r requirements.txt --torch-backend cu128
```

**3. Neu beginnen:** `deactivate`, `rm -rf venv`, und wiederholen Sie
[Manuelle Installation](#manuelle-installation-ohne-installsh) (oder führen Sie `install.sh`
erneut aus).

### Probleme bei der GPU-Erkennung

Wenn Ihre GPU nicht erkannt wird (häufig bei neueren Karten), führen Sie aus:

```bash
python facet.py --doctor
```

Es prüft die CUDA-Unterstützung von PyTorch und den Treiber und schlägt den richtigen
pip-Befehl vor. Es erkennt auch, was `torch.cuda.is_available()` übersieht: eine GPU, für
die das installierte PyTorch keine Kernel mitbringt (z. B. RTX-50er-Serie bei einem Build
vor CUDA 12.8). In diesem Fall fällt Facet auf die CPU zurück, statt abzustürzen, und
`--doctor` benennt die Abhilfe: in Docker den richtigen Image-Tag
(`ghcr.io/ncoevoet/facet:latest-cuda-legacy` für Maxwell/Pascal/Volta); auf Bare Metal die
richtige `--index-url`.

Um Hardware zum Testen zu simulieren:

```bash
python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16
```

## Angular-Client

Nur für die Entwicklung oder eigene Builds erforderlich; `install.sh` und das Docker-Image
bauen ihn bereits. Verwenden Sie Node.js 24.15.0 oder neuer innerhalb von 24.x.

```bash
cd client
npm ci
npm run build    # Produktions-Build → client/dist/
npm start        # Dev-Server unter http://localhost:4200 (leitet die API an :5000 weiter)
```

> **`npm audit`-Warnungen:** Die meisten Befunde liegen in Build-time-Dev-Abhängigkeiten,
> die nie den Browser erreichen. Prüfen Sie sie, bevor Sie `npm audit fix` ausführen, das
> Pakete herabstufen oder entfernen kann.
