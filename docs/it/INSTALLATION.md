# Installazione

> 🌐 [English](../INSTALLATION.md) · [Français](../fr/INSTALLATION.md) · [Deutsch](../de/INSTALLATION.md) · **Italiano** · [Español](../es/INSTALLATION.md) · [Português](../pt/INSTALLATION.md) · [简体中文](../zh/INSTALLATION.md)

Facet funziona sulla tua macchina. Scegli la sezione che corrisponde alla tua
configurazione e copia il blocco. La parte [Avanzate](#avanzate) serve solo quando ne hai bisogno.

## Quale installazione fa per me?

Le due strade eseguono lo stesso Facet; scambiano la semplicità di installazione con le
prestazioni. Scegli quella che fa per te.

| | Docker | Senza Docker |
|---|---|---|
| Installazione | Un comando: tutto è nell'immagine | `install.sh` (Linux, macOS), l'app macOS o l'installer per Windows crea un ambiente Python sulla macchina |
| [Aggiornamento](#aggiornamento) | Scaricare la nuova immagine | Aggiornare il codice e rieseguire `install.sh`, oppure installare la nuova app macOS o il nuovo installer per Windows |
| Prestazioni | Un container si frappone tra Facet e i tuoi file e la scheda grafica; su Windows gira dentro WSL2 | Facet usa direttamente la scheda grafica e i file della macchina |

| La tua situazione | Vai a |
|----------------|-------|
| Windows, Linux o un Mac Intel, in un container | [Installa con Docker](#installa-con-docker) |
| Windows, macOS o Linux, senza container | [Installa senza Docker](#installa-senza-docker) |
| Un Mac con Apple Silicon, senza terminale | [App macOS](#app-macos) |
| Un NAS, o un server che vuoi raggiungere da altre macchine | [Distribuzione](DEPLOYMENT.md) |

## Quale profilo si adatta al mio hardware?

Un *profilo* è un insieme di modelli IA dimensionato per la tua macchina. Ne scegli uno durante
l'installazione e puoi cambiarlo in seguito.

| Il tuo hardware | Profilo | Cosa ottieni |
|---------------|---------|--------------|
| Nessuna scheda grafica | `legacy` | Punteggi, volti, selezione e ricerca funzionano, solo più lentamente. Didascalie scritte, critiche e tag di un modello di visione richiedono `12gb` o più, oppure un [server remoto](CONFIGURATION.md#vlm-backend). |
| Scheda NVIDIA, 6–11,5 GB | `8gb` | I modelli di `legacy`, eseguiti sulla scheda grafica. |
| Scheda NVIDIA, 11,5–14 GB | `12gb` | Gli stessi modelli di `16gb`, eseguiti in più passaggi. |
| Scheda NVIDIA, 14–20 GB | `16gb` | Il punteggio più accurato, oltre a tag e didascalie IA. |
| Scheda NVIDIA, 20 GB o più | `24gb` | I modelli più grandi, più spiegazioni scritte della composizione. |
| Mac Apple Silicon (M1–M4) | scelto per te | Usa i core grafici del Mac; profilo dimensionato in base alla memoria. |

Non sai quanta memoria ha la tua scheda? Usa il blocco *Rilevamento automatico* qui sotto.

## Installa con Docker

Ti serve [Docker](https://docs.docker.com/get-started/get-docker/). Con una scheda NVIDIA ti serve
anche l'
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html).
Su Windows questo significa eseguire Facet dentro WSL2
([guida passo passo](DEPLOYMENT.md#windows-wsl2-con-una-gpu-nvidia)).

Su Linux, dopo aver installato il Container Toolkit, registralo in Docker e riavvia il daemon:

```bash
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu24.04 nvidia-smi
```

Il secondo comando deve stampare la tua scheda. Se fallisce, nemmeno i blocchi GPU qui sotto funzioneranno.

Ogni blocco parte da zero. Scegline **uno**.

### Rilevamento automatico dell'hardware

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # apri .env e imposta PHOTOS_DIR sulla tua cartella foto
docker compose up -d
```

Apri <http://localhost:5000>.

### Nessuna scheda grafica

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # apri .env e imposta PHOTOS_DIR sulla tua cartella foto
docker compose -f docker-compose.yml -f docker-compose.legacy.yml up -d
```

Apri <http://localhost:5000>.

### Scheda grafica da 8 GB

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # apri .env e imposta PHOTOS_DIR sulla tua cartella foto
docker compose -f docker-compose.yml -f docker-compose.8gb.yml up -d
```

Apri <http://localhost:5000>.

### Scheda grafica da 16 GB

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # apri .env e imposta PHOTOS_DIR sulla tua cartella foto
docker compose -f docker-compose.yml -f docker-compose.16gb.yml up -d
```

Apri <http://localhost:5000>.

### Scheda grafica da 24 GB

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
cp .env.example .env          # apri .env e imposta PHOTOS_DIR sulla tua cartella foto
docker compose -f docker-compose.yml -f docker-compose.24gb.yml up -d
```

Apri <http://localhost:5000>.

### Scheda NVIDIA meno recente (Maxwell, Pascal, Volta)

I blocchi GPU qui sopra e `docker-compose.gpu.yml` scaricano `ghcr.io/ncoevoet/facet:latest-cuda`,
che copre `sm_75`-`sm_120` (da Turing a Blackwell).

Per una scheda Maxwell, Pascal (GTX 900/serie 10) o Volta (ad es. Titan V), modifica la riga
`image:` nel file compose che hai usato (`docker-compose.8gb.yml`, `.12gb.yml`, `.16gb.yml`, `.24gb.yml` o
`.gpu.yml`) prima di `docker compose up -d`:

- da `ghcr.io/ncoevoet/facet:latest-cuda`
- a `ghcr.io/ncoevoet/facet:latest-cuda-legacy` (`sm_50`-`sm_90`, da Maxwell a Hopper)

Questo tag di immagine `-cuda-legacy` non c'entra con `docker-compose.legacy.yml`, che seleziona
il profilo `legacy` solo CPU. Le schede più vecchie di Maxwell (Kepler, Fermi) non hanno un'immagine
CUDA: usa il blocco [Nessuna scheda grafica](#nessuna-scheda-grafica).

### Comandi di uso quotidiano

La galleria resta vuota finché non valuti le tue foto. Dentro Docker la tua cartella foto è
sempre `/data/photos`:

```bash
docker compose exec -u facet facet python facet.py /data/photos   # valuta le tue foto
docker compose logs -f                                            # guarda cosa sta facendo
docker compose down                                               # fermalo
```

Aggiungi sempre `-u facet` a `docker compose exec`. Un `exec` semplice gira come root e può
lasciare file di proprietà di root (un download di modello, ad esempio) che il viewer non può
leggere in seguito. Ogni comando `python facet.py …` o `python database.py …` in questa documentazione
prende lo stesso prefisso in Docker, e ogni percorso al suo interno è un percorso dentro il container.

Per riavviarlo, riesegui la riga `docker compose … up -d` che hai usato sopra. Se usi i
blocchi GPU, [metti l'elenco `-f` in `.env`](#altre-cartelle-di-foto-e-override-locali) così
basta un semplice `docker compose up -d`.

Per avviare la scansione dal browser, dichiara invece la cartella in
`./facet-config/scoring_config.json`. Aggiungi queste chiavi al suo blocco `viewer`, accanto
alla `edition_password` già presente:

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

Usa il percorso dentro il container (`/data/photos`), non quello dell'host. Esegui
`docker compose restart facet` (il viewer legge il file solo all'avvio), poi sblocca la modifica nel menu utente con la password di
modifica (`docker compose logs facet` mostra quella stampata al primo avvio). Nella galleria vuota compare allora **Scansiona le foto per iniziare**. Vedi
[Avvio scansione](VIEWER.md#avvio-scansione).

## Installa senza Docker

### Linux

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

`install.sh` richiede Node.js **24.15.0 o successivo nella serie 24.x** e npm per la compilazione della galleria;
lo verifica prima di installare i pacchetti. Individua la tua scheda grafica, installa i pacchetti corrispondenti e compila la
galleria web. Poi, ogni volta:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # valuta le tue foto
python viewer.py                       # avvia la galleria
```

Apri <http://localhost:5000>.

### App macOS

Facet.app è un'app della barra dei menu per i Mac con Apple Silicon su macOS 15 o successivo. Configura
Facet la prima volta che si apre, poi mantiene la galleria in esecuzione in background.

**Ottenere l'app.** Le GitHub Releases successive alla 1.31.0 includono tra gli asset l'immagine disco,
`Facet-<version>-<commit>.dmg`, con il suo checksum in `SHA256SUMS`. `gh attestation verify Facet-<version>-<commit>.dmg --repo ncoevoet/facet` verifica che l'abbia compilata il workflow di rilascio di questo repository. Per compilarla da te, usa
`macos/build-app.sh`, che richiede gli Xcode Command Line Tools (`xcode-select --install`) e la
galleria già compilata (`cd client && npm ci && npm run build`, con Node.js 24). Impacchetta i file
del commit corrente e scrive `macos/out/Facet-<version>-<commit>.dmg`.

**Prima apertura.** Apri l'immagine disco e trascina Facet in Applicazioni. L'app non è notarizzata,
quindi macOS blocca una copia scaricata: aprila una volta, poi scegli **Apri comunque** in Impostazioni
di Sistema, Privacy e sicurezza. Una finestra ti guida poi nella configurazione. Scarica i pacchetti
che servono a Facet (circa 450 MB, 1,5 GB una volta installati), chiede le cartelle delle foto e
verifica la GPU. La prima scansione scarica anche i modelli, da 4 a 16 GB a seconda della memoria del Mac.

| Cartella | Contenuto |
|---|---|
| `~/Library/Application Support/Facet/venv` | l'ambiente Python, ricreato quando un aggiornamento cambia le dipendenze di Facet o l'app viene spostata |
| `~/Library/Application Support/Facet/library` | il database (`photo_scores_pro.db`) |
| `~/Library/Application Support/Facet/config` | `scoring_config.json` |
| `~/Library/Application Support/Facet/models`, `huggingface`, `torch` | i modelli scaricati |
| `~/.insightface` | i modelli dei volti, dove InsightFace li tiene sempre (circa 300 MB) |
| `~/Library/Logs/Facet` | `setup.log`, `viewer.log` e il `viewer.previous.log` dell'esecuzione precedente |

**Ogni giorno.** L'icona della fotocamera nella barra dei menu apre la galleria, aggiunge cartelle, le
scansiona tutte e mostra i log. La galleria risponde solo su questo Mac, sulla porta usata l'ultima
volta se è ancora libera, altrimenti sulla prima porta da 5000 in su su cui nient'altro è in ascolto
(AirPlay, o un visualizzatore avviato da un terminale, occupa spesso la 5000). L'app attiva `viewer.trusted_local_editing`, quindi il browser che apre può modificare e avviare scansioni senza password. Dà anche alla galleria una chiave che solo il tuo account utente può leggere (`access.key` nella sua cartella dei dati): il menu apre la galleria una volta con questa chiave, il browser la conserva come cookie e ogni richiesta senza di essa viene rifiutata con un avviso che invita ad aprire Facet dalla barra dei menu. Così restano fuori gli altri dispositivi, gli altri account di questo Mac e le pagine web che cercano di raggiungere la galleria, mentre gli assistenti continuano a usare i propri token su `/mcp`. **Apri Facet** usa il browser predefinito; un altro browser mostra quell'avviso. Se imposti `viewer.password` o `viewer.edition_password`, la fiducia si disattiva e il menu non può più avviare scansioni né seguirle, quindi avviale dal browser. Aggiungere una cartella riavvia la galleria; se è in corso una scansione, il riavvio attende la fine di quella scansione. Le librerie di Foto di Apple vengono saltate:
indica a Facet normali cartelle di foto.

**Aggiornamento.** Una volta al giorno l'app chiede a GitHub l'ultima versione, e il menu propone **Aggiorna a Facet …** quando c'è; **Cerca aggiornamenti…** chiede subito. L'aggiornamento scarica l'immagine disco della versione, la controlla con il suo `SHA256SUMS`, l'ID del bundle, la versione e la firma, sostituisce l'app e la riapre; se un controllo fallisce, resta l'app installata. Disattiva il controllo giornaliero con `defaults write io.github.ncoevoet.facet AutomaticUpdateChecks -bool false`. Trascinare la nuova versione sopra quella vecchia funziona ancora. Quando un aggiornamento richiede un
nuovo ambiente, la finestra di configurazione si apre al passaggio del download; libreria,
configurazione e modelli restano al loro posto. L'app ha una firma ad hoc, quindi dopo un
aggiornamento macOS può chiedere di nuovo l'accesso a cartelle protette come Documenti. Subito prima dell’installazione, Facet verifica di nuovo se è in corso una scansione. Se il menu non può controllare lo stato della scansione (ad esempio perché hai impostato una password per il visualizzatore), attendi la fine delle scansioni, chiudi Facet e installa l’aggiornamento manualmente.

**Disinstallazione.** Esci da Facet dal suo menu, elimina l'app, poi elimina
`~/Library/Application Support/Facet`, `~/Library/Caches/Facet` e `~/Library/Logs/Facet`.
Elimina anche `~/.insightface`, a meno che un'altra installazione di Facet su questo Mac lo usi ancora.

### macOS da un clone

```bash
git clone https://github.com/ncoevoet/facet.git && cd facet
bash install.sh
```

Su Apple Silicon usa automaticamente i core grafici. Poi, ogni volta:

```bash
source venv/bin/activate
python facet.py /path/to/your/photos   # valuta le tue foto
python viewer.py                       # avvia la galleria
```

Apri <http://localhost:5000>.

> **Porta 5000 già occupata?** macOS la usa per AirPlay. Esegui
> `python viewer.py --port 5001` e apri <http://localhost:5001>.

### Windows

Un installer per utente (MSI) installa Facet senza diritti di amministratore:

| Cartella | Contenuto |
|---|---|
| `%LOCALAPPDATA%\Facet\app` | il programma, sostituito a ogni aggiornamento |
| `%LOCALAPPDATA%\Facet\venv` | l'ambiente Python, creato al termine dell'installer |
| `%LOCALAPPDATA%\Facet\data` | il database (`photo_scores_pro.db`) e i log |
| `%LOCALAPPDATA%\Facet\config` | `scoring_config.json` |

**Ottenere l'installer.** Nessuna release lo include ancora. Costruiscilo da un clone con
`installer\build-msi.ps1` (servono WiX 3.14, `uv` e il client compilato; lo script indica dove
trovare WiX), oppure scarica l'artefatto `facet-msi` di un'esecuzione del workflow *Windows
install (MSI)*. La costruzione richiede Node.js 24.15.0 o successivo nella serie 24.x per il client.

**Primo avvio.** L'installer avvia la creazione dell'ambiente Python appena termina. L'ambiente occupa circa 6 GB, e la cache di download di uv
(`%LOCALAPPDATA%\uv\cache`) ne occupa altrettanti. La voce *Facet* del menu Start esegue la
configurazione se non è mai stata completata, e di nuovo dopo un aggiornamento che cambia le
dipendenze di Facet. Sceglie la build di PyTorch per la tua scheda NVIDIA e il suo driver come
fa `install.sh`, oppure la build per CPU senza scheda NVIDIA. Se la build GPU installata non
raggiunge la scheda, l'installazione si ferma e lo spiega: aggiorna il driver, oppure esegui
`Setup-Facet.ps1 -Force -Cpu`.

Se la galleria non riesce ad avviarsi (porta occupata, errore di configurazione, nessuna
risposta dopo 90 s), la finestra della voce del menu Start mostra l'errore e attende Invio.
Dopo 90 s senza risposta la galleria resta in esecuzione e può ancora avviarsi.

**Ogni giorno:**

```powershell
cd "$env:LOCALAPPDATA\Facet\app\installer"
.\Scan-Facet.ps1 "\\NAS\Photos"   # valutare le foto; gli argomenti in più vanno a facet.py
.\Start-Facet.ps1                # la galleria, su http://localhost:5000
.\Stop-Facet.ps1                 # fermare la galleria e ogni scansione
```

La galleria risponde solo su questo computer. `Start-Facet.ps1 -Lan` la apre agli altri
dispositivi e si rifiuta di partire finché `viewer.password` non è impostato nella
configurazione.

**Un solo modo di scrivere ogni cartella.** Facet salva ogni foto con il percorso da cui è stata
scansionata: `\\NAS\Photos` e la stessa condivisione collegata come `Z:\` sono per lui due
cartelle diverse, e scansionarle entrambe aggiunge ogni foto due volte. Scegline una e tienila.

**Computer gestiti.** I collegamenti eseguono gli script PowerShell non firmati di Facet con `-ExecutionPolicy Bypass`. Un criterio di esecuzione impostato tramite Criteri di gruppo ha la precedenza, quindi su un PC gestito gli script potrebbero non avviarsi; chiedi al suo amministratore di consentirli.

**La disinstallazione** (Impostazioni, App) ferma Facet e rimuove il programma, i collegamenti,
l'ambiente Python ed ExifTool (anche sotto un `FACET_HOME` personalizzato), e conserva `data` e
`config`. Quello che non riesce a cancellare è elencato in `data\logs\uninstall.log`. La cache di
download di uv (`%LOCALAPPDATA%\uv\cache`) e i modelli scaricati restano (`.cache`, `.insightface`
nella tua cartella utente). Un aggiornamento mantiene una cartella di installazione
personalizzata e ricrea l'ambiente solo se le dipendenze di Facet sono cambiate.

**Spostare una libreria da Docker.** Il database salva il percorso completo di ogni foto, e
l'installazione Windows vede le stesse foto sotto un altro (`\\NAS\Photos\...` invece di
`/data/photos/...`). Copia il database in `data`, ferma Facet, poi riscrivi i percorsi, prima
con una prova a vuoto:

```powershell
cd "$env:LOCALAPPDATA\Facet\app"
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos" --dry-run
..\venv\Scripts\python.exe scripts\rewrite_db_paths.py ..\data\photo_scores_pro.db /data/photos "\\NAS\Photos"
```

Lo strumento tiene una copia del database (`photo_scores_pro.db.before-rewrite-<ora>`), si
rifiuta di unire una foto già scansionata con il nuovo percorso e svuota l'indice vettoriale,
che `..\venv\Scripts\python.exe database.py --db ..\data\photo_scores_pro.db --populate-vec`
ricostruisce. La cronologia degli annullamenti di prima dello spostamento non si applica più.
Questi comandi presuppongono la cartella di installazione predefinita. Un prefisso vecchio e
uno nuovo, di cui uno è dentro l'altro (per esempio da `D:\Photos` a `D:\Photos\new`), vengono
rifiutati; passa da un prefisso temporaneo.

Docker funziona anche su Windows; per una scheda NVIDIA, segui la [guida WSL2](DEPLOYMENT.md#windows-wsl2-con-una-gpu-nvidia).

## Aggiornamento

Prima fai una copia della libreria. Una nuova versione può cambiarne il formato, e un Facet più vecchio
potrebbe non riuscire più a leggerla. Lascia terminare una scansione in corso.

**Docker**, nella cartella `facet`:

```bash
docker compose exec -u facet facet python database.py --backup   # copia la libreria
git pull                                                         # nuovi file compose
docker compose pull                                              # nuova immagine
docker compose up -d                                             # riavvia con la nuova immagine
```

- Hai avviato con un elenco di `-f`? Dai lo stesso elenco a ogni comando, oppure [impostalo una volta in `.env`](#altre-cartelle-di-foto-e-override-locali).
- `git pull` si rifiuta perché hai modificato un file compose, per esempio la sua riga `image:`? Esegui
  `git stash`, poi `git pull`, poi `git stash pop`.
- Il log della scansione riporta `Permission denied` per un modello? Un comando precedente è stato eseguito
  come root (un `exec` semplice, senza `-u facet`) e ha lasciato file di modelli che solo root può modificare.
  Assegnali a `facet`, una sola volta:
  ```bash
  docker compose exec -u root facet chown -R facet:facet /home/facet/.cache /home/facet/.insightface /app/pretrained_models
  ```

**Linux o macOS, da un clone.** Ferma il viewer, poi:

```bash
venv/bin/python database.py --backup   # copia la libreria
git pull
bash install.sh                        # nuovi pacchetti e galleria
venv/bin/python viewer.py              # avvia la galleria
```

**App macOS.** Scegli **Aggiorna a Facet …** nel suo menu ([dettagli](#app-macos)). Per avere una copia, prima esci
da Facet e duplica la sua cartella `library`.

**Windows.** Esci da Facet, copia la sua cartella `data`, poi esegui il nuovo installer sopra il vecchio
([dettagli](#windows)).

La copia viene scritta accanto alla libreria come `photo_scores_pro.db.backup-<time>`; vengono conservate le ultime tre.
Il primo avvio di una nuova versione può richiedere qualche minuto su una libreria grande, mentre la
converte: vedi [Aggiornamento dalla 1.33 o precedente](DEPLOYMENT.md#aggiornamento-dalla-133-o-precedente).

**Per tornare indietro,** ferma Facet e installa prima la versione precedente (in un clone, per esempio
`git checkout v1.33.1`, poi `bash install.sh`): una versione nuova convertirebbe di nuovo la libreria al
prossimo avvio. Poi elimina `photo_scores_pro.db-wal` e `photo_scores_pro.db-shm` se ci sono e copia
il backup su `photo_scores_pro.db`. Lasciati lì da un aggiornamento interrotto, i due file danneggerebbero la
libreria. In un clone, esegui `git checkout master` prima del prossimo `git pull`.

## Primo avvio: cosa aspettarsi

- **Un download.** La prima scansione scarica i modelli per il tuo profilo: circa 3,8 GB per
  `legacy`, 3,8 GB per `8gb`, 11,4 GB per `12gb`/`16gb`, 16,2 GB per `24gb`
  ([Dimensioni dei download](#dimensioni-dei-download)). Succede una sola volta.
- **Nessuna configurazione per scansionare.** Facet crea il proprio database alla prima scansione.
- **Sola lettura finché non imposti una password.** Per modificare (valutare, selezionare, album, persone), imposta
  `viewer.edition_password` in `scoring_config.json` e riavvia il viewer. Con il
  `docker-compose.yml` fornito, l'immagine ne genera una al primo avvio.
- **Le tue foto non vengono modificate.** La scansione si limita a leggerle. Riscrivere voti e parole chiave
  nei file è un'azione separata, che attivi tu ([Interoperabilità](INTEROP.md)).
- **Tempo.** Una prima scansione di una libreria grande richiede tempo, di più su un processore che su una
  scheda grafica. Puoi sfogliare la galleria mentre lavora.

## Verifica che funzioni

```bash
python facet.py --doctor                             # senza Docker
docker compose exec -u facet facet python facet.py --doctor   # con Docker
```

Mostra la tua scheda grafica, il profilo scelto e tutto ciò che manca. Mentre la galleria
è in esecuzione, <http://localhost:5000/health> risponde `ok`.

Qualcosa non va? Vedi [Risoluzione dei conflitti di dipendenze](#risoluzione-dei-conflitti-di-dipendenze)
e [Problemi di rilevamento della GPU](#problemi-di-rilevamento-della-gpu).

---

# Avanzate

Facoltativo: cosa fa l'installazione, come cambiarla e il riferimento delle dipendenze.

- [Impostazioni Docker che puoi modificare](#impostazioni-docker-che-puoi-modificare)
- [Scegliere il profilo manualmente](#scegliere-il-profilo-manualmente)
- [Installazione manuale, senza install.sh](#installazione-manuale-senza-installsh)
- [Opzioni di install.sh e scorciatoie del Makefile](#opzioni-di-installsh-e-scorciatoie-del-makefile)
- [exiftool](#exiftool)
- [ONNX Runtime per il rilevamento dei volti](#onnx-runtime-per-il-rilevamento-dei-volti)
- [OpenCV in versione headless](#opencv-in-versione-headless)
- [Clustering dei volti su GPU con RAPIDS cuML](#clustering-dei-volti-su-gpu-con-rapids-cuml)
- [Apple Silicon (Metal/MPS)](#apple-silicon-metalmps)
- [Dimensioni dei download](#dimensioni-dei-download)
- [Dipendenze](#dipendenze)
- [Requisiti delle funzionalità](#requisiti-delle-funzionalità)
- [Risoluzione dei conflitti di dipendenze](#risoluzione-dei-conflitti-di-dipendenze)
- [Client Angular](#client-angular)

## Impostazioni Docker che puoi modificare

Le impostazioni di distribuzione stanno in `.env` (copia `.env.example`):

| Chiave | Predefinito | Scopo |
|-----|---------|---------|
| `PHOTOS_DIR` | `./photos` | Cartella dell'host montata in lettura-scrittura in `/data/photos` (così si possono scrivere i sidecar XMP) |
| `PORT` | `5000` | Porta dell'host per la galleria |
| `FACET_VRAM_PROFILE` | `auto` | `auto`, `legacy`, `8gb`, `12gb`, `16gb`, `24gb`; sostituisce `models.vram_profile` |
| `DB_PATH` | `/app/data/photo_scores_pro.db` | Percorso del database nel container, sul bind mount `./data` |
| `FACET_RETRAIN_THRESHOLD` / `FACET_RETRAIN_IDLE_S` | `auto_retrain` della configurazione | Innesco del riaddestramento del ranker personale, per chi valuta molto |
| `HF_TOKEN` | non impostato | Token Hugging Face facoltativo, passato al container. Senza, i download dei modelli sono anonimi e stampano un avviso di «unauthenticated requests» |
| `COMPOSE_FILE` | non impostato | File compose da caricare per ogni comando `docker compose`; vedi [Altre cartelle di foto e override locali](#altre-cartelle-di-foto-e-override-locali) |

Una modifica a `.env` o a un file compose ha effetto con `docker compose up -d`. `docker compose restart` non la applica.

`scoring_config.json` è il tuo **override**. I valori forniti stanno in
`config/scoring_config.default.json` dentro l'immagine. Il tuo file contiene solo ciò che
hai cambiato; tutto il resto mantiene il valore fornito e segue gli aggiornamenti. Vedi
[Configurazione](CONFIGURATION.md#valori-predefiniti-e-il-tuo-override) e
[il riferimento completo delle chiavi](CONFIGURATION.md).

Al primo avvio, `docker-entrypoint.sh` crea `./facet-config/scoring_config.json`:

- `docker-compose.yml` lo monta in bind come `FACET_CONFIG=/config/scoring_config.json`, così le
  modifiche di configurazione fatte nel viewer sopravvivono a `docker compose down && up`.
- Con compose, contiene un `viewer.edition_password` generato, stampato una sola volta in
  `docker compose logs facet`. Un semplice `docker run` senza `FACET_CONFIG` crea un override
  vuoto e nessuna password.
- Un file esistente non viene mai sovrascritto, e il suo proprietario e i suoi permessi restano come sono.

### Altre cartelle di foto e override locali

`PHOTOS_DIR` monta una sola cartella. Per più cartelle, o per qualsiasi altra modifica locale,
crea `docker-compose.override.yml` accanto a `docker-compose.yml`. Compose lo unisce
automaticamente, ma solo quando esegui `docker compose` semplice, senza `-f`:

```yaml
services:
  facet:
    volumes:
      # Stesso percorso che vede il container di Immich, così la mappatura dei percorsi di Immich non richiede riscritture.
      - type: bind
        source: /mnt/photos
        target: /usr/src/app/external
        read_only: true
      - type: bind
        source: /mnt/archive
        target: /data/archive
        read_only: true
```

- Usa `read_only: true` per una cartella che un altro strumento sincronizza (Syncthing, icloudpd, Lightroom).
  Facet può scrivere sidecar XMP accanto alle foto, e un sidecar scritto lì si propaga a
  ogni macchina che sincronizza la cartella. Facet non può scrivere sidecar in una cartella in sola lettura.
- Una volta impostato `viewer.scan_directories` (vedi [Comandi di uso quotidiano](#comandi-di-uso-quotidiano)),
  il viewer risponde 404 per qualsiasi foto al di fuori. Aggiungi a quell'elenco ogni mount
  aggiuntivo, con i percorsi del container: `["/data/photos", "/usr/src/app/external", "/data/archive"]`.
  In modalità multiutente l'elenco è `users.<name>.directories`.
- Scansiona ogni cartella con il suo percorso nel container:
  `docker compose exec -u facet facet python facet.py /data/archive`.
- Per Immich, vedi [Come i due vedono lo stesso file](IMMICH.md#come-i-due-vedono-lo-stesso-file).

Le righe `-f docker-compose.yml -f docker-compose.8gb.yml` qui sopra disattivano il
caricamento automatico, quindi il file di override viene ignorato senza alcun avviso. Per evitarlo,
imposta una volta l'elenco dei file in `.env` e da allora usa `docker compose` semplice:

```bash
# .env — scegli il file GPU che usi; su Windows usa ; al posto di :
COMPOSE_FILE=docker-compose.yml:docker-compose.8gb.yml
```

Aggiungi `:docker-compose.override.yml` alla fine di quella riga una volta che il file di override esiste.
Compose si ferma con un errore quando un file elencato manca.

Poi `docker compose up -d`, `docker compose exec -u facet facet …` e `docker compose logs -f`
usano tutti lo stesso stack.

### Proprietà del file nel container

Facet esegue `chown` e `chmod` solo su un `scoring_config.json` che ha creato lui stesso.

Un'eccezione: se una configurazione esistente non è **leggibile** dall'utente `facet` del container
(uid 1000), l'entrypoint ne prende possesso e lo dice su stderr. Una configurazione illeggibile
ti bloccherebbe fuori dall'interfaccia. Per mantenere la proprietà, rendila invece leggibile:
`chmod o+r facet-config/scoring_config.json`.

Con Podman/Docker rootless, il tuo file appartiene a un uid in cui l'utente `facet` del container
non può trasformarsi. Rendilo **scrivibile dall'utente del container mantenendone tu la proprietà**:

```bash
# 100999 = il subuid host a cui è mappato l'utente facet nel container (uid 1000);
# leggi il tuo da un file già creato dal container: stat -c %u facet-config/.facet_secret
chown "$USER":100999 facet-config/scoring_config.json
chmod 664 facet-config/scoring_config.json
```

Il file resta tuo e modificabile, e le scritture di Facet lo mantengono tale. Alternative:
`podman unshare chown` per modificare un file di proprietà del container, oppure, con Podman,
`--userns=keep-id:uid=1000,gid=1000` così l'utente del container *sei tu*.

> **Attenzione — aggiornamento da un vecchio file compose.** Le versioni precedenti montavano
> `- ./scoring_config.json:/app/scoring_config.json`. Il file compose fornito non lo fa più.
> Se adotti il nuovo, **sposta prima la tua configurazione**, altrimenti i tuoi pesi,
> le categorie e la password del viewer non vengono più letti:
>
> ```bash
> mkdir -p facet-config && cp scoring_config.json facet-config/scoring_config.json
> ```
>
> Se mantieni il tuo `docker-compose.yml` con il vecchio mount, `./facet-config` viene creato
> da quel file e non si perde nulla.
>
> Una configurazione portata dal vecchio setup è una copia completa dei vecchi valori predefiniti. Funziona ancora, ma le tue
> modifiche sono difficili da individuare. Esegui `python database.py --compact-config` (Docker:
> `docker compose exec -u facet facet python database.py --compact-config`) per ridurla a ciò che hai
> cambiato. Prima crea un backup `0600` e si risolve nella stessa configurazione.

Le cache dei modelli stanno in volumi con nome (`facet-hf-cache`, `facet-torch-cache`,
`facet-insightface`, `facet-pretrained`) e sopravvivono ai riavvii. `docker compose down -v`
li elimina e impone un nuovo download.

L'immagine include `exiftool` ma **non** darktable. Il download RAW/profilo darktable del viewer
resta disattivato a meno che tu non aggiunga un binario `darktable-cli` all'immagine.

## Scegliere il profilo manualmente

- `docker-compose.legacy.yml`, `docker-compose.8gb.yml`, `docker-compose.12gb.yml`, `docker-compose.16gb.yml`,
  `docker-compose.24gb.yml` impostano ciascuno `FACET_VRAM_PROFILE`; quelli GPU riservano anche il
  dispositivo NVIDIA.
- `docker-compose.gpu.yml` riserva la GPU e lascia il profilo al `vram_profile` della
  configurazione (predefinito `auto`).

Vengono pubblicate tre immagini:

| Immagine | Contenuto | Decompressa |
|-------|----------|----------|
| `ghcr.io/ncoevoet/facet:latest` | Build CPU snella | 3,63 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda` | CUDA 12.8, PyTorch `sm_75`-`sm_120` (Turing–Blackwell, incl. serie RTX 50); predefinita per `8gb`/`12gb`/`16gb`/`24gb` | 10,5 GB |
| `ghcr.io/ncoevoet/facet:latest-cuda-legacy` | CUDA 12.6, PyTorch `sm_50`-`sm_90` (Maxwell, Pascal, Volta–Hopper); vedi [Scheda NVIDIA meno recente](#scheda-nvidia-meno-recente-maxwell-pascal-volta) | 8,8 GB |

- Entrambe le immagini CUDA includono `onnxruntime-gpu` (1.26.0, CUDA 12) al posto di `onnxruntime`, così il
  rilevamento dei volti gira sulla GPU. L'immagine CPU mantiene `onnxruntime`.
- Tutte e tre sono solo `linux/amd64`. Docker su ARM non è ancora supportato, nemmeno con una build
  locale ([perché](DEPLOYMENT.md#eseguire-limmagine-pubblicata)). Su un Mac con Apple Silicon,
  [installa senza Docker](#installa-senza-docker).
- `docker compose build` (o `up --build`) compila da questo repository. Argomenti di build:
  `BASE_IMAGE`, `STRIP_TORCH`, `REQUIREMENTS_LOCK`, `ORT_GPU_VERSION`
  (vedi il `Dockerfile`).

Senza Docker, usa la variabile d'ambiente o la chiave di configurazione:

```bash
FACET_VRAM_PROFILE=8gb python facet.py /path/to/photos
```

Le soglie usate da `auto` sono in
[Configurazione › Rilevamento automatico della VRAM](CONFIGURATION.md#rilevamento-automatico-della-vram).

## Installazione commerciale e pacchetti con restrizioni

`insightface` e `pyiqa` (più `openai-clip`, `facexlib` e `onnxruntime`, che servono solo a
loro) distribuiscono pesi di modelli con termini non commerciali. Non sono nell'installazione di base. Stanno
negli extra `faces-insightface` e `iqa` e in `requirements.restricted.txt` (più
`requirements.restricted.lock.txt` e `requirements.legacy.restricted.lock.txt` per Docker).

> **Modifica incompatibile.** `pip install -e .` e `pip install -r requirements.txt` da soli non
> includono più insightface né pyiqa. Usa `pip install -e .[all]` oppure
> `pip install -r requirements.txt -r requirements.restricted.txt`. `install.sh` e
> l'immagine Docker predefinita installano entrambi.

| Obiettivo | Comando |
|------|---------|
| Tutto (predefinito) | `bash install.sh`, oppure `pip install -e .[all]` |
| Sicuro per uso commerciale | `bash install.sh --commercial` |
| Sicuro per uso commerciale, a mano | `pip install -r requirements.txt`, poi `pip install mediapipe==0.10.33 --no-deps` e `pip install -e .[commercial]` |
| Sicuro per uso commerciale, Docker | `docker build --build-arg FACET_LICENSING=commercial .` |

- `pip install -e .[all]` e l'extra `faces-insightface` installano `onnxruntime` per CPU.
  Su una macchina CUDA, fai seguire il comando GPU di
  [ONNX Runtime per il rilevamento dei volti](#onnx-runtime-per-il-rilevamento-dei-volti). `bash install.sh`
  e le immagini CUDA lo fanno già.
- Installa sempre `mediapipe` con `--no-deps`, altrimenti il suo `opencv-contrib-python` installa due volte
  il namespace `cv2`. L'extra `commercial` dichiara le sue dipendenze di runtime (`absl-py`,
  `flatbuffers`, `matplotlib`).
  Dove la 0.10.33 non ha una wheel (Windows o Linux su ARM, Mac Intel), esegui invece `pip uninstall mediapipe` e non installare matplotlib per esso.
- `python-ofiq` (binding OFIQ per la qualità del volto) ha wheel solo per Linux x86-64 e macOS arm64.
  Installalo a mano con `pip install python-ofiq` dove disponibile.

Installare in modo commerciale non cambia la modalità. Impostala nel tuo override:
`{ "licensing": { "mode": "commercial" } }`. Anche l'argomento di build Docker imposta
`FACET_LICENSING_MODE=commercial`. `python facet.py --doctor` mostra la modalità di licenza attiva
e, in modalità commerciale, i componenti che una scansione caricherebbe (YuNet, SFace, Q-ReAlign).

## Installazione manuale, senza install.sh

Richiede Python 3.12 (funziona con 3.10+) e Node.js 24.15.0 o successivo (serie 24.x) per la compilazione della galleria.

```bash
# 1. Crea e attiva un ambiente virtuale
python3 -m venv venv
source venv/bin/activate

# 2. Installa prima PyTorch, in base alla tua versione di CUDA:
#    cu128 = CUDA 12.8+/13.x, cu126 = 12.6-12.7, cu124 = 12.4-12.5, cu118 = 11.8-12.3.
#    Conta anche la tua SCHEDA: Maxwell/Pascal/Volta (GTX 900/serie 10, Titan V) richiedono cu126,
#    anche con un driver CUDA 12.8. Verifica: `nvidia-smi --query-gpu=compute_cap --format=csv`
#    Hai dubbi? Consulta https://pytorch.org/get-started/locally/, ma non usare cu135: non ha versioni inferiori alla 2.16.
#    Mantieni i limiti di versione: PyTorch 2.16 e successivi non riescono a caricare LIQE, TOPIQ NR-Face e SAMP-Net.
pip install "torch<2.16" "torchvision<0.30" --index-url https://download.pytorch.org/whl/cu128

# 3. Installa il resto in un colpo solo, così pip risolve l'intero grafo
pip install -r requirements.txt -r requirements.restricted.txt
# Senza scheda grafica (x86-64, Windows o Linux): aggiungi anche OpenVINO, per rilevare il soggetto molto più in fretta:
# pip install -r requirements.cpu.txt

# 4. Solo CUDA, DOPO il passo 3: sostituisci ONNX Runtime con la versione GPU (in base alla build CUDA di PyTorch)
pip uninstall -y onnxruntime onnxruntime-gpu
pip install "onnxruntime-gpu>=1.19.0,<1.27"   # PyTorch CUDA 12.x (cu124, cu126, cu128)
# Solo CPU, o CUDA 11.8 (cu118): tieni quello installato dal passo 3, oppure reinstallalo con
# pip install "onnxruntime>=1.15.0"

# 5. DOPO i passi 3 e 4: tieni solo la build headless di OpenCV (quella con interfaccia grafica richiede libGL.so.1)
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"

# 6. Compila la galleria web
cd client && npm ci && npm run build && cd ..

# 7. Eseguilo
python facet.py /path/to/photos
python viewer.py
```

L'ordine dei passi conta: per i pacchetti che condividono file (`onnxruntime`/`onnxruntime-gpu`,
`opencv-python`/`opencv-python-headless`) vince quello installato per ultimo.
`install.sh` applica automaticamente il limite della scheda ed entrambe le sostituzioni.

Verifica l'ambiente:

```bash
python -c "import torch, cv2, fastapi, insightface, open_clip, pyiqa, numpy, scipy, sklearn, PIL, imagehash, rawpy, tqdm, exifread; print('All imports successful')"
```

Errori? Vedi [Risoluzione dei conflitti di dipendenze](#risoluzione-dei-conflitti-di-dipendenze).

## Opzioni di install.sh e scorciatoie del Makefile

`install.sh`:

1. verifica Node.js 24.15.0+ (24.x) e npm, a meno di `--skip-client`, poi trova un Python 3.10+ e crea il `venv`;
2. rileva il sistema operativo e la GPU (Apple Silicon → Metal, altrimenti `nvidia-smi` → build CUDA corrispondente);
3. installa PyTorch, `requirements.txt`, `transformers` e `accelerate`, più `requirements.cpu.txt` con la build di PyTorch per CPU;
4. sostituisce con l'[ONNX Runtime](#onnx-runtime-per-il-rilevamento-dei-volti) giusto e con la
   [build headless di OpenCV](#opencv-in-versione-headless);
5. verifica la presenza di `exiftool`, compila il client Angular e controlla ogni import (stato di uscita 1 se uno fallisce).

Aggiornare il codice e rieseguire `install.sh` ricompila la galleria anche se `client/dist` esiste già. La compilazione usa il lockfile versionato (`npm ci`) e una directory temporanea prima di sostituire il client servito. Un errore di dipendenze o di compilazione lascia il frontend precedente al suo posto e termina con un codice diverso da zero. Se la pubblicazione fallisce, l'installer ripristina il frontend precedente; se fallisce anche il ripristino, stampa la directory di backup conservata per il recupero.

| Flag | Effetto |
|------|--------|
| `--cpu` | Forza PyTorch solo CPU (senza CUDA) |
| `--cuda VERSION` | Sostituisce la versione CUDA rilevata (ad es. `--cuda 12.8`) |
| `--skip-client` | Salta i controlli Node/npm e la compilazione del frontend Angular; mantiene il frontend attuale |
| `--no-uv` | Usa pip invece di uv |
| `--commercial` | Installazione sicura per uso commerciale: salta insightface, pyiqa e ONNX Runtime, installa mediapipe con `--no-deps`; imposta tu stesso `licensing.mode` su `commercial` |

Il programma di installazione usa l’ambiente virtuale attivo per i pacchetti e le verifiche e registra la scelta esplicita `--cpu` per `--doctor`. L’installazione predefinita mantiene la sola versione headless di OpenCV per `cv2`. Perciò `pip check` può segnalare che InsightFace o facexlib richiede `opencv-python` anche se `import cv2` funziona.

| Target di Make | Esegue |
|-------------|------|
| `make install` / `make install-cpu` | `install.sh`, rilevamento automatico o solo CPU |
| `make client` | Ricompila il frontend Angular |
| `make doctor` | `python facet.py --doctor` |
| `make run` | `python viewer.py` |
| `make up` / `make up-gpu` | `docker compose up`, CPU o NVIDIA |
| `make test` / `make test-cov` | pytest, con o senza coverage |
| `make clean` | Rimuove `venv`, `client/dist`, `client/node_modules` |

## exiftool

exiftool offre la migliore estrazione EXIF per ogni formato. Senza di esso Facet ricade su
`exifread` (gestisce tutti i formati RAW), poi su PIL (solo JPEG/TIFF/DNG).

| Sistema operativo | Comando |
|----|---------|
| Ubuntu/Debian | `sudo apt install libimage-exiftool-perl` |
| macOS | `brew install exiftool` |
| Windows | Scarica da [exiftool.org](https://exiftool.org/) |

## ONNX Runtime per il rilevamento dei volti

Il rilevamento dei volti (InsightFace) gira su ONNX Runtime: `onnxruntime` (CPU) oppure
`onnxruntime-gpu` (CUDA). I due condividono la directory `onnxruntime/`, quindi ne può essere installato uno solo; vince l'ultimo
che pip installa. `insightface` dipende dalla build CPU, quindi installarlo
(`requirements.restricted.txt`, `pip install -e .[all]`, l'extra `faces-insightface`)
riporta la build CPU. Su una macchina CUDA, installa il pacchetto GPU **dopo** questi,
rimuovendo prima entrambi i nomi.

`bash install.sh` lo fa su x86_64 con un PyTorch CUDA 12, poi prova una vera sessione CUDA
(come fa `--doctor`). Rieseguilo per riparare un `venv` rotto o passare da CPU a GPU. Le
immagini Docker CUDA fanno lo stesso. Le installazioni CPU, CUDA 11.8 (cu118), macOS, l'immagine CPU e
aarch64 (nessuna wheel `onnxruntime-gpu` per CUDA 12) mantengono `onnxruntime`.

A mano, scegli la riga per la build CUDA del tuo **PyTorch**:

| Build di PyTorch | Comando |
|---------------|---------|
| Solo CPU, o CUDA 11.8 (cu118) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime>=1.15.0"` |
| CUDA 12.x (cu124, cu126, cu128) | `pip uninstall -y onnxruntime onnxruntime-gpu && pip install "onnxruntime-gpu>=1.19.0,<1.27"` |

- **Fai corrispondere PyTorch, non il driver.** La versione CUDA mostrata da `nvidia-smi` è la più recente che il
  driver supporta; un driver CUDA 13 esegue comunque il PyTorch cu128. `python facet.py --doctor`
  mostra la build di PyTorch nella riga `CUDA (compiled)`.
- **Mantieni l'intervallo di versioni.** `onnxruntime-gpu` 1.19–1.26 sono build CUDA 12; la 1.27+ richiede
  librerie CUDA 13. Un'installazione senza vincoli sembra a posto ma gira in silenzio sulla CPU. Per un PyTorch CUDA
  13 installato a mano, `"onnxruntime-gpu>=1.27.0"` corrisponde (non testato).
- **CUDA 11.8 non ha una build GPU utilizzabile.** Il vecchio `onnxruntime-gpu` per CUDA 11 richiede cuDNN 8,
  ma il PyTorch cu118 usa cuDNN 9. Per il rilevamento dei volti su GPU, aggiorna il driver a uno che riporti
  CUDA 12.4 o successiva e riesegui `install.sh`.
- **Metti il requisito tra virgolette.** Senza virgolette, `pip install onnxruntime-gpu>=1.19.0,<1.27` crea un
  file vuoto chiamato `=1.19.0,` e fallisce con `1.27: No such file or directory`. Elimina quel file.
- **Disinstalla entrambi i nomi.** `pip uninstall onnxruntime` seguito da `pip install onnxruntime-gpu`
  lascia `import onnxruntime` un pacchetto vuoto, e InsightFace fallisce con
  `module 'onnxruntime' has no attribute 'InferenceSession'`.

Dopo la sostituzione, `pip check` riporta "insightface ... requires onnxruntime, which is not
installed" (`uv pip check`: "The package `insightface` requires `onnxruntime`, but it's not
installed"). È innocuo: `onnxruntime-gpu` fornisce lo stesso modulo. Allo stesso modo, dopo
la sostituzione di OpenCV, il fatto che `insightface` e `facexlib` richiedano `opencv-python` è innocuo. Un successivo
`pip install -r requirements.txt` riporta OpenCV con interfaccia grafica; rifai la
[sostituzione di OpenCV](#opencv-in-versione-headless) oppure riesegui `install.sh`.

**Verifica:** la sezione **ONNX Runtime** di `python facet.py --doctor` elenca pacchetto,
versione e provider di esecuzione, e avvisa (con la correzione) quando sono installati entrambi i pacchetti
o l'import fallisce. Su CUDA esegue una sessione di prova; la riga `CUDA session` è OK solo quando
gira davvero su `CUDAExecutionProvider`. La prova richiede il pacchetto `onnx` e viene saltata
su CPU e in modalità commerciale. Anche una scansione su CUDA avvisa una volta quando InsightFace gira sulla CPU.

In Docker, una riparazione dentro il container va persa al successivo `docker run`: scarica un'immagine
aggiornata o ricompila. Le immagini CUDA impostano `onnxruntime-gpu` 1.26.0 tramite l'argomento di build
`ORT_GPU_VERSION`; non impostare mai la 1.27 o successive (CUDA 13).

## OpenCV in versione headless

`opencv-python` (con interfaccia grafica) e `opencv-python-headless` condividono la directory `cv2/`; vince l'ultimo
installato. Le dipendenze di Facet li portano entrambi. La build con interfaccia grafica richiede `libGL.so.1`, che
Debian, WSL e gli host minimali non hanno, quindi `import cv2` fallisce con
`ImportError: libGL.so.1: cannot open shared object file`. Facet non apre finestre OpenCV,
quindi la build headless basta.

`bash install.sh` mantiene solo la build headless in ogni modalità, compresa `--commercial`.
Le immagini Docker non sono interessate (installano `libgl1`). Per riparare un `venv` a mano,
sostituisci `<version>` con la versione che `pip list` mostra per uno dei due pacchetti:

```bash
pip uninstall -y opencv-python opencv-python-headless && pip install --no-deps "opencv-python-headless==<version>"
```

La sezione **OpenCV** di `python facet.py --doctor` mostra `[OK]` quando `cv2` si importa, oppure
l'errore di import e il comando di riparazione con la tua versione già inserita. Avere entrambi i pacchetti con un
import funzionante va bene (le immagini Docker includono entrambi, con `libgl1`). Se un import fondamentale come
`cv2` fallisce, `install.sh` stampa "Installation finished with errors" ed esce con
stato 1.

## Clustering dei volti su GPU con RAPIDS cuML

Facet raggruppa i volti sul processore: 145.791 volti hanno richiesto circa 8 minuti su un processore desktop
a 6 core (Ryzen 5 7600X). Con una GPU NVIDIA puoi usare invece RAPIDS cuML. I suoi gruppi sono
diversi ([dettagli](FACE_RECOGNITION.md#raggruppamento-su-gpu-cuml)). Richiede conda:

```bash
conda create -n facet python=3.12
conda activate facet
conda install -c rapidsai -c conda-forge -c nvidia cuml cuda-version=12.0
# oppure: pip install --extra-index-url https://pypi.nvidia.com/ "cuml-cu12"
pip install -r requirements.txt
# requirements.txt installa opencv-python, la build con interfaccia grafica (richiede libGL.so.1): tieni solo quella headless
CV_VER=$(pip show opencv-python-headless opencv-python 2>/dev/null | awk '/^Version:/ {print $2; exit}')
pip uninstall -y opencv-python opencv-python-headless
pip install --no-deps "opencv-python-headless==$CV_VER"
```

Con cuML installato, il clustering usa automaticamente la GPU (`face_clustering.use_gpu` in
`scoring_config.json`). Le immagini Docker non lo contengono. `legacy` esegue sempre il
clustering sul processore.

## Apple Silicon (Metal/MPS)

Non serve nessun pacchetto GPU aggiuntivo. Installa con `bash install.sh`, poi verifica che
`python facet.py --doctor` riporti `Facet runtime device: mps`. Facet abilita il fallback su
CPU di PyTorch per gli operatori non supportati. Per confrontare:

```bash
FACET_DEVICE=cpu python facet.py /path/to/photos --pass embeddings --force
FACET_DEVICE=mps python facet.py /path/to/photos --pass embeddings --force
```

- `FACET_DEVICE=cpu` disattiva l'accelerazione; `FACET_DEVICE=mps` la richiede e fallisce se non è
  disponibile. `FACET_DEVICE=cuda` fallisce allo stesso modo quando PyTorch non vede alcun dispositivo CUDA
  (ad es. `CUDA_VISIBLE_DEVICES=''`).
- InsightFace resta sul processore (è un modello ONNX Runtime).
- I punteggi TOPIQ possono differire leggermente da CPU/CUDA. Su MPS, una foto i cui lati non sono
  multipli di 32 viene prima ritagliata al centro (1024×682 diventa 1024×672).

`vram_profile: "auto"` dimensiona il profilo in base alla memoria unificata totale:

| Memoria unificata totale | Profilo scelto da `auto` |
|----------------------|----------------------------|
| meno di 16GB | `legacy` |
| 16-31GB | `8gb` |
| 32-47GB | `16gb` |
| 48GB e oltre | `24gb` |

Ogni soglia è circa il doppio dell'ingombro dei modelli del profilo, perché macOS e le altre app
condividono quella memoria. Un Mac che va in swap è più lento di uno con un profilo più piccolo. Un profilo
impostato esplicitamente viene sempre usato così com'è.

### Memoria su un Mac

Se Monitoraggio Attività mostra Facet che usa più memoria di quella del Mac, o lo swap continua a crescere
durante una scansione, prova questi rimedi in ordine.

**1. Limita il pool di memoria di PyTorch:**

```bash
PYTORCH_MPS_HIGH_WATERMARK_RATIO=1.0 python facet.py /path/to/photos
```

`1.0` significa «il working set consigliato del Mac, non oltre». Un pass può allora fermarsi con «out of
memory» invece di andare in swap, il che è meglio di un Mac che si blocca.

**I pesi si caricano uno alla volta.** Su macOS Facet imposta `HF_DEACTIVATE_ASYNC_LOAD=1` per
impostazione predefinita, perché il caricamento concorrente può far andare in crash una scansione su MPS. Nulla da configurare; imposta
tu stesso `HF_DEACTIVATE_ASYNC_LOAD=0` per riavere il caricamento concorrente.

**2. Disattiva il modello opzionale più pesante.** Aggiungi solo questa chiave a
`scoring_config.json`:

```json
{
  "models": { "profiles": { "16gb": { "saliency_enabled": false } } }
}
```

`saliency_enabled` disattiva il rilevamento del soggetto. Estetica, composizione, volti e qualità tecnica vengono comunque valutati. Usa la chiave del profilo del tuo
Mac: `"16gb"` con 32-47GB, `"24gb"` con 48GB e oltre.
Se hai attivato Q-ReAlign o gli hai assegnato un peso, `"iqa_extended": {"qrealign": false}` disattiva anche quello; togli anche il peso, altrimenti la sua quota va persa in quei punteggi.

**3. Elabora meno foto alla volta:**

```json
{ "processing": { "ram_chunk_size": 4,
                  "auto_tuning": { "min_ram_chunk_size": 4, "max_ram_chunk_size": 4 } } }
```

Imposta tutti e tre, altrimenti l'auto-regolazione sposta la dimensione del chunk tra `min_ram_chunk_size` e
`max_ram_chunk_size`.

## Dimensioni dei download

I modelli si scaricano al primo utilizzo in:

- `~/.cache/huggingface/` (modelli Hugging Face)
- `~/.cache/torch/hub/` (pesi PyIQA)
- `~/.insightface/` (rilevamento/riconoscimento dei volti)
- `pretrained_models/` nella radice del repository: `samp_net.pth`,
  `face_landmarker.task` e `aesthetic_predictor_weights.pth` (solo `legacy`/`8gb`).
  Imposta `FACET_MODELS_DIR` per tenerli altrove, per esempio quando la cartella di
  installazione è in sola lettura. Un percorso configurato che inizia con `pretrained_models/`
  (`samp_net.model_path`, `piaa_prior.models_dir`) lo segue.

In Docker sono volumi con nome (`pretrained_models/` è `facet-pretrained`), quindi nulla
viene riscaricato quando il container viene ricreato. Nessun peso è incorporato nell'immagine.

Le dimensioni sono decimali (GB = 10⁹ byte, MB = 10⁶ byte).

| Modello | Dimensione | Profili |
|-------|------|----------|
| CLIP ViT-L-14 laion2b (embedding + tagging CLIP + estetica CLIP-MLP) | 1,711 GB | `legacy`/`8gb` |
| Testa Aesthetic-MLP (`sac+logos+ava1-l14-linearMSE.pth`) | 3,7 MB | solo `legacy`/`8gb` |
| SigLIP 2 NaFlex SO400M (embedding) | 4,581 GB | `12gb`/`16gb`/`24gb` |
| Qwen3.5-2B (tagging VLM) | 4,571 GB | `12gb`/`16gb` |
| Qwen3.5-4B (tagging VLM) | 9,343 GB | `24gb` |
| Qwen2-VL-2B (composizione) | 4,430 GB | nessuno per impostazione predefinita; vedi nota 1 |
| InsightFace buffalo_l (volti) | 289 MB di download / 630 MB su disco (lo zip resta accanto ai file `.onnx`) | tutti |
| Pesi SAMP-Net (composizione) | 183 MB | tutti |
| BiRefNet_dynamic (salienza del soggetto) | 445 MB | tutti |
| TOPIQ NR (modello estetico) | 181 MB | `12gb`/`16gb`/`24gb` |
| TOPIQ IAA (estetica supplementare) | 508 MB | tutti |
| TOPIQ NR-Face (qualità del volto supplementare) | 291 MB | tutti |
| LIQE (qualità/distorsione supplementare) | 354 MB | tutti |
| Q-ReAlign-Mini-0.8B (`iqa_extended.qrealign`) | 2,235 GB | `8gb`/`12gb`/`16gb`/`24gb`, **solo se serve** (`true`, un peso di categoria o la modalità commerciale); con `true` o in modalità commerciale anche `legacy` |

1. Qwen2-VL-2B si carica solo se imposti `composition_model: "qwen2-vl-2b"` **e**
   `processing.mode: "single-pass"`, sostituendo SAMP-Net. Fuori dalla modalità commerciale
   funziona solo su `legacy`/`8gb`: su `12gb`/`16gb`/`24gb` il single-pass ricade sul multi-pass,
   che non ha un pass Qwen2-VL.

Totali per profilo (download): `legacy` 3,79 GB · `8gb` 3,79 GB · `12gb`/`16gb` 11,41 GB ·
`24gb` 16,18 GB · `24gb` con composizione Qwen2-VL circa 11,3 GB (solo modalità commerciale, vedi nota 1; SigLIP 2, Qwen2-VL, Q-ReAlign e i modelli per i volti commerciali). Q-ReAlign, se attivo, aggiunge 2,24 GB agli altri totali.

Le immagini Docker stesse, prima di qualsiasi download di modelli: `latest` 3,63 GB decompressa,
`latest-cuda` 10,5 GB, `latest-cuda-legacy` 8,8 GB
([Distribuzione › Dimensione dell'immagine](DEPLOYMENT.md#dimensione-dellimmagine)). Le dimensioni di download
compresse non sono ancora misurate.

Modelli facoltativi, non inclusi nei totali:

| Modello | Dimensione | Attivazione |
|-------|------|---------|
| DeQA-Score-Mix3 (`iqa_extended.deqa`) | 16,41 GB | disattivato per impostazione predefinita |
| Backbone SigLIP so400m-patch14-384 (`iqa_extended.aesthetic_v25`) | 3,515 GB | disattivato per impostazione predefinita, **deprecato** (preferisci `qrealign`) |
| Helsinki-NLP OPUS-MT, per lingua di destinazione (traduzione delle didascalie) | en→fr 303 MB · en→de 298 MB · en→es 312 MB · en→it 343 MB · en→pt 465 MB | solo per le lingue che abiliti |
| MediaPipe `face_landmarker.task` | 3,76 MB | al primo passaggio sui volti, quando `mediapipe` è installato (le immagini Docker x86_64 pubblicate dopo la v1.33.1 lo includono) |

`reverse_geocoder` non richiede download; i suoi dati sono inclusi nella wheel.

I pesi di SAMP-Net provengono dalla
[release model-weights-v1](https://github.com/ncoevoet/facet/releases/download/model-weights-v1/samp_net.pth).
Se vedi `Failed to download SAMP-Net weights: HTTP Error 404: Not Found` (rete offline o
con restrizioni), scarica il file e mettilo in `pretrained_models/samp_net.pth`.

## Dipendenze

### Pacchetti richiesti

| Pacchetto | Scopo |
|---------|---------|
| `torch`, `torchvision` | Framework di deep learning (installato separatamente, vedi sopra) |
| `open-clip-torch` | Embedding/tagging CLIP (profili legacy/8gb) |
| `pyiqa` | TOPIQ e altri modelli di qualità/estetica |
| `opencv-python` | Elaborazione delle immagini |
| `pillow` | Caricamento immagini, incl. PNG/GIF/WebP/BMP/TIFF/AVIF (AVIF richiede pillow>=11.3) |
| `imagehash` | Hashing percettivo per il rilevamento delle raffiche |
| `rawpy` | Supporto ai file RAW |
| `fastapi`, `uvicorn` | Server API |
| `pyjwt` | Autenticazione JWT |
| `numpy` | Operazioni numeriche |
| `tqdm` | Barre di avanzamento |
| `exifread` | Estrazione dei metadati EXIF |
| `insightface` | Rilevamento e riconoscimento dei volti |
| `transformers`, `accelerate`, `jinja2` | Modelli SigLIP/BiRefNet/VLM (profili 8gb+) |
| `scipy` | Calcolo scientifico |
| `hdbscan` | Clustering dei volti (porta con sé scikit-learn) |
| `reverse_geocoder` | Geocodifica inversa per il GPS |
| `psutil` | Auto-regolazione dell'elaborazione a lotti (monitoraggio del sistema) |
| `aiosqlite` | SQLite asincrono per gli endpoint di lettura FastAPI |
| `sqlite-vec` | Ricerca semantica su disco (ripiega su una cache NumPy in memoria); `pip install -e .[vec]` |
| `tifffile`, `imagecodecs` | Foto JPEG XL e anteprime dei DNG uniti di Lightroom Classic 13+ (HDR/Panorama/Enhance) |

Tutti questi sono in `requirements.txt` tranne `pyiqa` e `insightface`, che sono in `requirements.restricted.txt` (vedi [Installazione commerciale e pacchetti con restrizioni](#installazione-commerciale-e-pacchetti-con-restrizioni)). Nessun profilo richiede pacchetti di base aggiuntivi.

### Pacchetti opzionali

Ognuno sblocca una funzionalità; senza di esso la funzionalità viene saltata o si usa un'alternativa.

| Pacchetto | Sblocca | Senza di esso |
|---------|---------|-----------|
| `watchdog` | La modalità watch (`--watch`) si accorge subito delle nuove foto; **non è in `requirements.txt`**, installa con `pip install .[watch]` | `--watch` si limita a elencare le cartelle ogni 10 minuti (`--watch-poll`) |
| `pillow-heif` | Decodifica HEIF/HEIC | File HEIF/HEIC saltati |
| `rawpy` | Decodifica RAW (CR2/CR3/NEF/ARW/…), già in `requirements.txt` | File RAW saltati |
| `cuml`, `cupy` | Clustering dei volti su GPU (conda + CUDA) | Clustering su CPU tramite `hdbscan` (predefinito) |
| `onnxruntime-gpu` | Rilevamento dei volti su GPU, **al posto di** `onnxruntime` ([dettagli](#onnx-runtime-per-il-rilevamento-dei-volti)) | `onnxruntime` per CPU (più lento) |
| `openvino` | Rilevamento del soggetto molto più veloce senza scheda grafica (x86-64, Windows e Linux, AVX2, Python 3.11+): `pip install -r requirements.cpu.txt` ([dettagli](COMMANDS.md#salienza-del-soggetto)) | PyTorch (più lento) |
| `aesthetic-predictor-v2-5` | Scorer `aesthetic_v25` (`pip install -e .[iqa-extended]`, `iqa_extended.aesthetic_v25`, disattivato per impostazione predefinita). **Deprecato** (AGPL-3.0, non mantenuto dal 2024-12-18); preferisci `qrealign`, che non richiede pacchetti aggiuntivi | `aesthetic_v25` non disponibile |
| `darktable-cli` (di sistema) | Esportazione RAW/profilo darktable dal viewer | Solo download dell'originale/incorporato |
| `exiftool` (di sistema) | Migliore estrazione EXIF/GPS | Ricade su `exifread`, poi PIL |

## Requisiti delle funzionalità

La maggior parte di Facet funziona ovunque (CPU, qualsiasi profilo). Alcune funzionalità richiedono una GPU, un **profilo
VRAM** superiore, un pacchetto opzionale, oppure la **password di modifica** del viewer o il ruolo
**superadmin**. Tag utilizzati nella documentazione:
`[GPU]` · `[12gb/16gb/24gb]` (profilo VRAM) · `[Edition]` · `[Superadmin]` · `[Optional: pkg]`.

| Funzionalità | GPU | Profilo | Autenticazione | Pacchetto opzionale |
|---------|:---:|---------|:----:|------------------|
| Punteggio / scansione (base) | opzionale | qualsiasi (`legacy` = CPU) | — | — |
| Estetica TOPIQ | sì | `12gb`/`16gb`/`24gb` | — | — |
| IQA supplementare (TOPIQ IAA, NR-Face, LIQE) | opzionale | qualsiasi (`legacy` = CPU) | — | — |
| Embedding SigLIP 2 | sì | `12gb`/`16gb`/`24gb` | — | — |
| Tagging VLM (Qwen3.5) | sì | `12gb`/`16gb`/`24gb` | — | — |
| Modello compositivo (SAMP-Net) | opzionale | qualsiasi (`legacy` = CPU) | — | — |
| Salienza del soggetto (BiRefNet) | opzionale | qualsiasi (`legacy` = CPU) | — | — |
| Didascalie IA (genera / visualizza) | sì | `12gb`/`16gb`/`24gb` | edition (generazione) | — |
| Didascalie IA (modifica) | sì | `12gb`/`16gb`/`24gb` | edition | — |
| Critica VLM | sì | `12gb`/`16gb`/`24gb` | edition (generazione) | — |
| Rilevamento / estrazione volti (InsightFace) | consigliata (la CPU funziona, ma lentamente) | qualsiasi | — | — |
| Clustering dei volti (HDBSCAN) | no (CPU) | qualsiasi | — | `cuml`/`cupy` (accelerazione GPU opzionale) |
| Ricerca semantica | no | qualsiasi | — | `sqlite-vec` (ripiega su NumPy) |
| Decodifica RAW / HEIF | no | qualsiasi | — | `rawpy` / `pillow-heif` |
| Modalità watch (`--watch`) | no | qualsiasi | — | `watchdog` (senza, elenca solo le cartelle) |
| Estrazione GPS / esportazione darktable | no | qualsiasi | — | `exiftool` / `darktable-cli` |
| Valutazioni, preferiti, modifiche a volti e persone, selezione | no | qualsiasi | edition | — |
| Avvio delle scansioni dall'interfaccia web | no | qualsiasi | edition (utente singolo) / superadmin (multiutente) | — |
| Multi-utente (valutazioni e ruoli per utente) | no | qualsiasi | basata sui ruoli | — |

La password di modifica e i ruoli utente sono impostati in `scoring_config.json`; vedi
[Configurazione](CONFIGURATION.md).

> Nessuna GPU locale? Punta il tagging VLM, le didascalie e la critica verso un server Ollama remoto o
> compatibile con OpenAI tramite `vlm_backend` in `scoring_config.json`. Queste funzionalità
> funzionano allora anche sui profili `legacy`/`8gb`.

## Risoluzione dei conflitti di dipendenze

I pacchetti ML di Facet (`torch`, `open-clip-torch`, `insightface`, …) portano con sé molte
dipendenze, e installarli uno a uno può farli entrare in conflitto.

**Sintomi:** ogni installazione chiede ancora un altro pacchetto; conflitti di versione tra
`torch`, `numpy`, `huggingface-hub` o `open-clip-torch`; `pip install` riesce ma
`import` fallisce.

**1. Installa tutto in una volta:** `pip install -r requirements.txt`, così pip risolve l'intero
grafo. Non installare i pacchetti singolarmente
(`pip install open-clip-torch && pip install insightface && ...`).

**2. Usa [uv](https://docs.astral.sh/uv/)**: `uv` risolve l'intero grafo prima di
installare:

```bash
pip install uv
uv pip install -r requirements.txt
# Oppure con l'indice CUDA per PyTorch:
uv pip install -r requirements.txt --torch-backend cu128
```

**3. Ricomincia da capo:** `deactivate`, `rm -rf venv`, e rifai
l'[installazione manuale](#installazione-manuale-senza-installsh) (oppure riesegui `install.sh`).

### Problemi di rilevamento della GPU

Se la tua GPU non viene rilevata (comune con le schede più recenti), esegui:

```bash
python facet.py --doctor
```

Controlla il supporto CUDA di PyTorch e il driver, e suggerisce il comando pip giusto. Intercetta anche
ciò che `torch.cuda.is_available()` non vede: una GPU per cui il PyTorch installato non ha kernel (ad es. serie RTX 50 su una build CUDA
precedente alla 12.8). In quel caso Facet ricade sulla CPU invece di andare in crash, e `--doctor` indica
la correzione: in Docker, il tag di immagine giusto (`ghcr.io/ncoevoet/facet:latest-cuda-legacy` per
Maxwell/Pascal/Volta); su bare metal, il giusto `--index-url`.

Per simulare l'hardware a scopo di test:

```bash
python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16
```

## Client Angular

Serve solo per lo sviluppo o per build personalizzate; `install.sh` e l'immagine Docker
lo compilano già. Usa Node.js 24.15.0 o successivo nella serie 24.x.

```bash
cd client
npm ci
npm run build    # Build di produzione → client/dist/
npm start        # Server di sviluppo su http://localhost:4200 (inoltra l'API a :5000)
```

> **Avvisi di `npm audit`:** la maggior parte dei risultati riguarda dipendenze di sviluppo usate in fase di build che non
> arrivano mai al browser. Esaminali prima di eseguire `npm audit fix`, che può effettuare il downgrade o
> rimuovere dei pacchetti.
