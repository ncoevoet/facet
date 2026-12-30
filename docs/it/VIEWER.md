# Galleria web

> 🌐 [English](../VIEWER.md) · [Français](../fr/VIEWER.md) · [Deutsch](../de/VIEWER.md) · **Italiano** · [Español](../es/VIEWER.md) · [Português](../pt/VIEWER.md) · [简体中文](../zh/VIEWER.md)

La galleria è un'app web FastAPI + Angular per sfogliare, filtrare, selezionare e gestire le tue foto.

Su desktop (da 1024 px), le destinazioni abilitate compaiono direttamente nella barra superiore finché c’è spazio. **Altro** appare solo quando alcune destinazioni non entrano e contiene quelle rimanenti. Il calcolo considera il ridimensionamento, le etichette tradotte e i controlli dell’account. Le azioni contestuali della pagina sono nella riga sottostante. La galleria ha una propria intestazione della raccolta con origine, ricerca, conteggio, ordinamento e filtri attivi rimovibili. Sugli schermi più stretti, il pulsante del menu offre le stesse destinazioni disponibili. Sul telefono l’intestazione lo mostra sempre, e il titolo indica la pagina corrente.

L’intestazione della raccolta resta visibile durante lo scorrimento, con ricerca, selezione e ordinamento. Da 1024 px di larghezza la riga dei criteri attivi resta con essa; sugli schermi più stretti quella riga scorre via insieme alle foto. **Filtri** apre Trova, Origine, Qualità, Tecnica e Soggetto; il badge numerico conta i filtri attivi e lo sfondo indica il pannello aperto. **Revisione** contiene decisioni, visibilità, stelle e preferiti. **Visualizzazione** contiene layout, dimensione miniature, informazioni e presentazione. Ogni impostazione ha un solo accesso. Nelle raccolte strette l’ordinamento passa in Visualizzazione. Gli aiuti si aprono in finestre ancorate senza spostare la galleria.

**Comandi dell’intestazione.** La ricerca contiene solo la query di testo. Il tipo di foto si trova in **Filtri**. **Revisione** contiene le pile suggerite e la selezione della percentuale migliore; **Visualizzazione** permette di espandere o comprimere le pile. In modalità selezione, il pulsante mostra il numero di foto selezionate e un’icona di chiusura. Sugli smartphone stretti, due righe compatte mantengono leggibili il nome della raccolta e le etichette dei comandi.

**Ripristina la vista.** Apri Visualizzazione e scegli Ripristina la vista per tornare al layout, alla dimensione delle miniature e alla modalità di ispezione configurati, e al lato e alla larghezza dei due pannelli laterali. Query, ordinamento, album, selezione e pagina caricata restano invariati.

**Criteri della raccolta.** I criteri dei metadati e della ricerca visiva restano sotto la query quando il pannello viene chiuso. Ogni rimozione ha un nome accessibile; cancellare un intervallo rimuove entrambi i limiti insieme. La ricerca visiva spiega la combinazione di somiglianza, filtri e ordinamento. Preferiti conserva gli altri criteri. I filtri di decisione escono dalla ricerca visiva; Da decidere ordina per data di scatto, dalla più vecchia, come spiegato prima della scelta. Le regole di visibilità mostrano le impostazioni effettive di esclusione e raggruppamento, inclusi il miglior rappresentante di una raffica e i rappresentanti di bracket e panorami; quelle annullate da un filtro Solo non risultano attive. Gli elenchi fissi richiedono di tornare alla vista abituale prima di cambiare i criteri.

Esc torna tramite cronologia da una foto aperta nella galleria, mantenendo il contesto. Una foto aperta direttamente torna alla query salvata invece di uscire dall’app. Un dialogo o editor aperto gestisce Esc per primo.

## Contenuti

- [Avvio della galleria](#avvio-della-galleria) · [Autenticazione](#autenticazione) · [Opzioni di filtraggio](#opzioni-di-filtraggio) · [Ordinamento](#ordinamento) · [Decisioni di revisione](#decisioni-di-revisione) · [Funzionalità della galleria](#funzionalità-della-galleria)
- [Panorami e bracket di esposizione](#panorami-e-bracket-di-esposizione)
- [Gestione delle persone](#gestione-delle-persone) · [Annotazioni delle foto](#annotazioni-delle-foto) · [Avvio scansione](#avvio-scansione) · [Ricerca semantica](#ricerca-semantica) · [Album](#album)
- [Critica IA](#critica-ia) · [Didascalie IA](#didascalie-ia-gpu-12gb16gb24gb-edition) · [Ricordi ("In questo giorno")](#ricordi-in-questo-giorno) · [Vista cronologia](#vista-cronologia) · [Vista mappa](#vista-mappa) · [Capsule](#capsule)
- [Vista cartelle](#vista-cartelle) · [Finestra filtro GPS](#finestra-filtro-gps) · [Suggerimenti di unione](#suggerimenti-di-unione) · [Esportazione per editor](#esportazione-per-editor) · [Download](#download) · [Selezione](#selezione) · [Pulizia degli scarti](#pulizia-degli-scarti) · [Modalità di confronto a coppie](#modalità-di-confronto-a-coppie)
- [Statistiche EXIF](#statistiche-exif) · [Scorciatoie da tastiera](#scorciatoie-da-tastiera-galleria) · [Annulla](#annulla) · [Progressive Web App](#progressive-web-app) · [Mobile](#mobile) · [Cornice digitale / Chiosco](#cornice-digitale--chiosco) · [Caricamento automatico dal telefono](#caricamento-automatico-dal-telefono)
- [Configurazione](#configurazione-3) · [Prestazioni](#prestazioni) · [Endpoint API](#endpoint-api) · [Foto JPEG XL](#foto-jpeg-xl) · [Risoluzione dei problemi](#risoluzione-dei-problemi)

> **I requisiti delle funzionalità** sono indicati in linea: `[GPU]` · `[12gb/16gb/24gb]` (profilo VRAM) · `[Edition]` (password di modifica) · `[Superadmin]`. Vedi la [matrice delle funzionalità](INSTALLATION.md#requisiti-delle-funzionalità).

> **Assistenti IA**: Facet può mettere i suoi strumenti a disposizione degli assistenti compatibili con MCP. Con il livello di token giusto possono cercare, modificare e selezionare la libreria. Vedi [Assistenti IA (MCP)](AGENTS.md).

## Avvio della galleria

### Produzione

```bash
python viewer.py
# Apri http://localhost:5000
```

Serve l'API e l'app Angular precompilata su un'unica porta.

Per un throughput più alto, aggiungi `--workers N` (predefinito 1):

```bash
python viewer.py --workers 4
```

### Sviluppo

Esegui separatamente il server API e il server di sviluppo Angular:

```bash
# Terminale 1: server API, riavviato dopo ogni modifica a un file .py
python viewer.py --reload
# API disponibile su http://localhost:5000

# Terminale 2: server di sviluppo Angular con hot reload
cd client && npx ng serve
# Apri http://localhost:4200 (inoltra le chiamate API a :5000)
```

## Autenticazione

### Modalità utente singolo (predefinita)

Proteggi la galleria con una password facoltativa:

```json
{
  "viewer": {
    "password": "your-password-here"
  }
}
```

Due password controllano l'accesso:

- **`viewer.password`** decide chi può *sfogliare*. Vuota, chiunque può sfogliare l'intera libreria. Impostata, gli utenti devono prima accedere.
- **`viewer.edition_password`** è richiesta per ogni modifica: valutazioni, preferiti e scarti, selezione delle foto da conservare, album, gestione di persone e volti, confronti a coppie per l’addestramento, modifiche a pesi e priorità ed esportazioni. Vuota (il valore predefinito fornito), l’installazione è **in sola lettura**: le modifiche vengono rifiutate con `403` ("Set viewer.edition_password to enable editing"). Lo spazio di confronto delle foto selezionate è in sola lettura e non richiede accesso alla modifica.

Anche la generazione IA su richiesta (didascalie, critiche VLM) richiede la password di modifica. Senza, ottieni solo ciò che è già in cache (`source: "none"` o `vlm_available: false`). Senza password di modifica, la galleria nasconde anche i badge esistenti di stelle, preferiti e scarti, come fa per i visualizzatori senza modifica su un'installazione protetta da password.

Riavvia la galleria dopo aver impostato `viewer.edition_password`: la configurazione non viene ricaricata a caldo.

> **Avviso:** con `viewer.password` vuota (il valore predefinito fornito), chiunque raggiunga la porta della galleria può sfogliare la libreria e scaricare gli originali. `viewer.py` ascolta su tutte le interfacce per impostazione predefinita (`--host 0.0.0.0`, su cui si basa l'immagine Docker). Imposta `viewer.password` prima di esporla oltre il tuo computer, oppure usa solo il loopback con `--host 127.0.0.1`. In Docker, pubblica la porta come `127.0.0.1:5000:5000`. La galleria registra un avviso all'avvio finché `viewer.password` è vuota (a meno che non sia associata al loopback).

Il login imposta anche il token di sessione in un cookie `HttpOnly` `SameSite=Lax`, così miniature e flusso di avanzamento della scansione si caricano sulle installazioni protette da password. Il cookie vale solo per le richieste in sola lettura (GET/HEAD); le modifiche richiedono ancora il token Bearer. Il logout (`POST /api/auth/logout`) lo cancella.

Le miniature della libreria, le immagini a dimensione piena e i ritagli di volti/persone vengono servite con intestazioni di cache HTTP private che richiedono la rivalidazione. Aggirano il service worker, che non salva più una cache offline delle miniature. Gli URL delle immagini hanno un parametro di query `session`, che non è una credenziale e cambia quando cambia l'account connesso; il visualizzatore non riutilizza quindi le immagini decodificate di un account precedente. Le istantanee della cronologia delle foto private sono utilizzabili solo nella sessione originale; Indietro dopo logout/login, o un ricaricamento della pagina, ricontrolla l'accesso prima di mostrare i metadati. Questo non cancella i byte delle immagini né la cronologia già consegnati al browser. Le condivisioni pubbliche di album e i chioschi per cornici seguono regole di accesso proprie. Se il server rifiuta esplicitamente **Blocca modifica**, i privilegi attuali restano visibili e compare un errore; una risposta interrotta deve prima riconciliare il proprio cookie, come descritto sotto.

### Modalità multiutente

Per un NAS di famiglia in cui ogni membro ha cartelle di foto private. Aggiungi una sezione `users` a `scoring_config.json`:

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

Scrivi ogni voce di `directories` e `shared_directories` esattamente come lo scanner ha memorizzato il percorso. Il confronto ignora le maiuscole ASCII su Windows, macOS e per le voci UNC o con lettera di unità. Altrove (Linux, per esempio) distingue le maiuscole. Le differenze di maiuscole non ASCII e un'unità mappata che l'host non riesce a risolvere non corrispondono.

Crea gli utenti dalla CLI (non esiste una pagina di registrazione):

```bash
python database.py --add-user alice --role superadmin --display-name "Alice"
```

Vedi [Configurazione](CONFIGURATION.md#users) per il riferimento completo.

Cambiare l'hash della password o il ruolo di un account, o eliminarlo, invalida le sue sessioni esistenti non appena il server carica la nuova configurazione. Questo include i cookie delle immagini, i token del flusso di scansione e l'assistente nella pagina. Dopo una modifica all'account accedi di nuovo; anche le sessioni multiutente esistenti richiedono un nuovo accesso dopo questo aggiornamento. Rimuovere tutti gli utenti non conserva un vecchio token di amministratore. Cambiare `viewer.password` continua a invalidare tutte le sessioni; cambiare `viewer.edition_password` revoca i diritti di modifica in modalità utente singolo. Il login/logout della modifica vale solo in modalità utente singolo; gli account con ruoli si disconnettono o cambiano ruolo. Il logout ordinario cancella le credenziali di questo browser senza revocare un token copiato.

Login, cambi della modifica e logout vengono eseguiti in ordine all'interno di una scheda, così i loro cookie delle immagini e le credenziali Bearer non si sorpassano; una richiesta di autenticazione bloccata viene interrotta dopo 15 secondi. I browser con Web Locks coordinano queste operazioni anche tra le schede (HTTPS e localhost). Sulle origini HTTP senza Web Locks, login simultanei in schede diverse seguono l'ordine di completamento; l'ultimo login completato diventa l'account condiviso del browser. Se una risposta fallisce dopo aver aggiornato il cookie delle immagini, Facet riconcilia quel cookie con la sessione Bearer confermata prima di mostrare di nuovo l'account. Se riconciliazione e pulizia falliscono entrambe, l'account resta non confermato dopo i ricaricamenti finché un tentativo successivo non riesce.

### Ruoli

| Ruolo | Vedere proprie + condivise | Valutare/preferire | Gestire persone/volti | Avviare scansioni |
|------|:-:|:-:|:-:|:-:|
| `user` | sì | sì | no | no |
| `admin` | sì | sì | sì | no |
| `superadmin` | sì | sì | sì | sì |

### Visibilità delle foto

Ogni utente vede le foto delle proprie directory più quelle delle directory condivise. Vale ovunque: galleria, miniature, download, statistiche, opzioni di filtro e pagine delle persone.

### Valutazioni per utente

In modalità multiutente, valutazioni a stelle, preferiti e scarti sono memorizzati per utente nella tabella `user_preferences`. I preferiti di Alice non influenzano la vista di Bob.

Per migrare le valutazioni esistenti di un utente singolo:

```bash
python database.py --migrate-user-preferences --user alice
```

## Opzioni di filtraggio

La ricerca testuale della galleria conserva le parole Unicode e tratta la punteggiatura dei nomi file come confine di parola. `IMG_0042.JPG` cerca insieme i prefissi `IMG`, `0042` e `JPG`. I termini cirillici e CJK funzionano. Gli operatori FTS come `OR` sono trattati come parole letterali.

### Schede della barra laterale

Il pannello filtri ha cinque schede: Trova, Origine, Qualità, Tecnica e Soggetto. Revisione e Visualizzazione sono finestre separate della barra. L’ultima scheda viene ricordata (`facet_sidebar_tab`); una vecchia scelta Revisione, Visualizzazione o Sfoglia apre Trova. Ogni sezione ricorda se è espansa. La disponibilità delle misure sta sotto le metriche Qualità, con icona, freccia e conteggio delle regole attive.

| Scheda | Sezioni |
|--------|---------|
| **Trova** | Ricerca semantica, Contenuto, Regole dei tag, Persone, Momenti (cosa cercare) |
| **Origine** | Intervallo date, Posizione, Cartella, Album, Attrezzatura (dove, quando e con cosa) |
| **Qualità** | Qualità, Qualità estesa, Disponibilità delle misure (quanto è buona l'immagine) |
| **Tecnica** | Tecnica, Esposizione & Gamma, Colore e qualità (nitidezza, esposizione, colore e rumore) |
| **Soggetto** | Metriche volti, Composizione (punteggi e schema compositivo), Salienza del soggetto (cosa c'è nell'inquadratura) |

L'intestazione, **Cerca un filtro**, l'avviso dell'album intelligente e la ricerca per nome file restano sopra le schede in ogni scheda, quindi `/` funziona da tutte. Digitare in **Cerca un filtro** nasconde le schede ed elenca i cursori corrispondenti di tutte. L'icona **Filtri attivi**, accanto, mostra solo le sezioni con un filtro attivo, da tutte le schede, espanse e nell'ordine delle schede; il badge conta questi filtri, e scegliere una scheda esce da questa vista. Una sezione di cui cancelli il filtro resta finché non esci dalla vista. Senza filtri mostra *Nessun filtro applicato*; se gli unici filtri in uso sono fuori dalle schede, ad esempio in Revisione, indica che nessun filtro di queste schede è in uso.

**Regole dei tag** ha una riga di chip per *Uno qualsiasi di questi*, *Tutti questi* e *Nessuno di questi*; le righe si combinano con AND, fino a 50 nomi. Digita un tag e premi Invio, oppure scegli uno dei tag della libreria dai suggerimenti; una virgola fa parte del nome. Il selettore **Tag** in Contenuto sceglie ancora un singolo tag. Ricerca semantica, Regole dei tag, i controlli fissati e i conteggi hanno ciascuno un'icona ? sulla riga d'intestazione che apre la relativa guida in un popover.

Il numero accanto a **Filtri** comprende tutti i criteri attivi, anche metriche non disponibili. Un intervallo conta una volta. **Ripristina filtri** appare accanto ai criteri della raccolta già con un solo criterio; il pannello non lo duplica. **X** chiude i filtri. Dove condividono un solo pannello con i dettagli della foto (in una finestra sotto i 1280 px o su un dispositivo touch), li chiudono anche **Esc** con il focus nei filtri e, sotto i 768 px, un tocco fuori dal pannello.

Nella scheda Revisione, la decisione e ogni gruppo (ad esempio Duplicati) è una riga che mostra il valore attuale (come Nascoste, Mostrate o Solo queste) e apre un menu di scelte, ciascuna con una spiegazione di una riga. Una riga lasciata sul valore predefinito non conta nel badge della scheda né dell'intestazione. *Solo* e *Nascoste* si escludono a vicenda. Finché è scelta una decisione, Scartate è bloccata e la sua descrizione ne spiega il motivo. Una riga **Valutazione a stelle** apre un menu (Tutte, da 1★ e oltre a 5★ e oltre, 0 stelle). Sotto, le caselle con etichetta **Solo preferite** e **Solo monocromatiche** hanno descrizioni al passaggio. Nelle schede Qualità, Tecnica e Soggetto, passare sul nome di un'impostazione spiega cosa viene valutato e da quale modello, e anche i controlli di Revisione hanno descrizioni al passaggio. **File** mostra le foto ancora sul disco (predefinito), solo le foto il cui file Facet ha spostato nel cestino o altrove, o che hai segnato come sparite, oppure tutte.

### Filtri primari

| Filtro | Opzioni |
|--------|---------|
| **Tipo di foto** | Migliori scelte, Ritratti, Persone nella scena, Paesaggi, Architettura, Natura, Animali, Arte e statue, Bianco e nero, Poca luce, Silhouette, Macro, Astrofotografia, Street, Lunga esposizione, Aerea e drone, Concerti |
| **Livello di qualità** | Buona (6+), Ottima (7+), Eccellente (8+), Migliore (9+) |
| **Fotocamera e obiettivo** | Filtro basato sull'attrezzatura |
| **Tipo di file** | JPEG, RAW, HEIF o altro, in base all'estensione del file; scegline più di uno per mostrarli tutti (nel pannello Attrezzatura) |
| **Con RAW associato** | Sì / No: le foto JPEG e HEIF con un RAW con lo stesso nome nella stessa cartella. La scansione valuta solo il JPEG/HEIF e salta quel RAW, quindi è così che si trovano gli scatti che hai anche in RAW. La scheda EXIF del pannello di dettaglio indica il nome del file RAW; con più account utente dice solo Sì. Un link condiviso non riceve né l'uno né l'altro, e un link di condivisione non può filtrare per RAW associato. Come nell'abbinamento fatto dalla scansione, il nome viene confrontato senza distinguere maiuscole e minuscole (`img_1.jpg` e `IMG_1.ARW`). Su un file system che le distingue, come in Linux, il download del RAW dalla pagina della foto richiede le stesse maiuscole e minuscole nel nome, quindi può non trovare una coppia di questo tipo. Una foto non ancora controllata non corrisponde a nessuna delle due risposte. In una libreria che hai già, il filtro non trova nulla finché non scansioni di nuovo le cartelle o non esegui una volta `python facet.py --backfill-raw-companions` |
| **Persona** | Filtra per persona riconosciuta |
| **Categoria** | Filtra per categoria di foto |

### Filtri avanzati

| Categoria | Filtri |
|----------|---------|
| **Data** | Data di inizio e di fine |
| **Punteggi** | Aggregato, estetica, punteggio TOPIQ, punteggio di qualità |
| **Qualità estesa** | Aesthetic IAA (merito artistico), Face Quality IQA, punteggio LIQE |
| **Metriche volti** | Qualità del volto, nitidezza degli occhi, nitidezza del volto, rapporto del volto, confidenza del volto, numero di volti |
| **Composizione** | Punteggio di composizione, punti di forza, linee guida, isolamento, modello compositivo |
| **Salienza del soggetto** | Nitidezza del soggetto, prominenza del soggetto, posizionamento del soggetto, separazione dallo sfondo |
| **Tecnica** | Nitidezza, contrasto, gamma dinamica, livello di rumore |
| **Colore** | Punteggio colore, saturazione, luminanza, ampiezza dell'istogramma; temperatura colore e fascia di tonalità (richiedono `--recompute-colors`) |
| **Esposizione** | Punteggio di esposizione |
| **Valutazioni utente** | Valutazione a stelle |
| **Impostazioni fotocamera** | ISO, diaframma (cursore a intervallo f-stop), lunghezza focale (cursore a intervallo) |
| **Contenuto** | Tag, interruttore monocromatico |
| **Momenti** | Confidenza del momento narrativo (cursore 0–1: `min_moment_confidence` / `max_moment_confidence`) |

Alcuni filtri a intervallo corrispondono solo alle foto che hanno un valore, quindi anche un filtro che parte da 0 esclude le foto senza punteggio:

- **Aesthetic IAA, Face Quality IQA, LIQE, Aesthetic V2.5, Q-ReAlign, DeQA**: una foto che il modello non ha potuto valutare non ha valore. Un ordinamento crescente su queste la elenca per ultima, nella galleria e negli album. Vedi [Dimensioni IQA supplementari](SCORING.md#dimensioni-iqa-supplementari).
- **Nitidezza del soggetto, Posizionamento del soggetto, Separazione dallo sfondo, Punti di forza**: una foto senza soggetto rilevabile non ha valore e il pannello dettagli omette la riga. La prominenza del soggetto vale 0.0 per tale foto. Vedi [SCORING.md](SCORING.md).

### Modelli compositivi

Filtra per gli 8 modelli rilevati da SAMP-Net (da `models/composition_patterns.py`):
- top_bottom, left_right, diagonal_down, diagonal_up
- surround, quarter, cross, rule_of_thirds

## Ordinamento

Il pulsante di ordinamento nell'intestazione (e nella barra mobile) mostra l'icona dell'ordinamento attuale; il suo tooltip dice `Sort by: <ordinamento attuale>`. Apre un menu raggruppato con tutti gli ordinamenti. Accanto c'è l'interruttore crescente/decrescente. I modelli di punteggio alternativi usano etichette brevi (IAA, 2.5, Q-R, DeQA, LIQE e IQA).

**Ordinamento memorizzato.** La galleria si apre sull'ultimo ordinamento scelto, che prevale su `viewer.defaults.sort`. La scelta è memorizzata per browser in `localStorage`, non per account.

- Viene ricordata solo una scelta fatta nel menu di ordinamento. Un ordinamento da un link condiviso o da un assistente no, e l'`sort` del link prevale.
- Scegliere di nuovo il valore predefinito configurato, o reimpostare i filtri, cancella la scelta.
- La **Pertinenza** non viene mai ricordata, perché richiede una query di ricerca.

Le velocità dell'otturatore si ordinano per durata, quindi `1/250` e `0.004` sono uguali. I valori mancanti o non validi vanno in fondo in entrambe le direzioni.

**Data di aggiunta** ordina in base a quando Facet ha scansionato una foto per la prima volta, così una nuova importazione compare per prima in ordine decrescente qualunque sia la sua data di scatto. Una nuova scansione, anche con `--force`, la conserva. Una foto che hai spostato tu stesso torna come una foto nuova, a meno che non esegui [`--relink-photos`](RELINK.md). Le foto già presenti nella libreria al momento dell'aggiornamento non hanno una data finché una scansione non le riscrive (prendono allora l'ora della loro scansione precedente), e vanno in fondo in entrambe le direzioni. Finché nessuna foto ha una data, l'opzione non compare nel menu di ordinamento. In un album si chiama **Data di aggiunta alla libreria**, perché non è il momento in cui la foto è entrata nell'album. I link degli album condivisi non mostrano questa data né consentono di ordinare in base a essa.

Colonne ordinabili per gruppo (da `viewer.sort_options`):

| Gruppo | Colonne |
|-------|---------|
| **Generale** | Punteggio aggregato, Estetica, Punteggio di qualità, Data di scatto, Data di aggiunta, Valutazione a stelle, Estetica (IAA), Punteggio LIQE, Q-ReAlign (Estetica), DeQA, Estetica v2.5 (gli ultimi tre compaiono quando una foto ha quel punteggio) |
| **Metriche volti** | Qualità del volto, Qualità del volto (IQA), Nitidezza degli occhi, Nitidezza del volto, Rapporto del volto, Numero di volti |
| **Tecnica** | Nitidezza tecnica, Contrasto, Livello di rumore |
| **Colore** | Punteggio colore, Saturazione |
| **Esposizione** | Punteggio di esposizione, Luminanza media, Ampiezza dell'istogramma, Gamma dinamica |
| **Composizione** | Punteggio di composizione, Punteggio dei punti di forza, Linee guida, Bonus di isolamento, Modello compositivo |
| **Salienza del soggetto** | Nitidezza del soggetto, Prominenza del soggetto, Posizionamento del soggetto, Separazione dallo sfondo |
| **Contenuto** | Confidenza del momento (i NULL vanno in fondo) |

### I miei gusti

Ordina per `learned_score` del ranker personale: ciò che ha appreso dai tuoi confronti A/B, dalle valutazioni e dalle decisioni di selezione. Un badge accanto all'ordinamento mostra la copertura (% di foto con un punteggio appreso) e l'accuratezza del ranker su dati tenuti fuori, così puoi giudicare quanto fidarti. Addestra o aggiorna il ranker con `python facet.py --train-ranker`. L'accuratezza è misurata solo su scelte le cui foto sono rimaste fuori dall'addestramento, insieme agli altri scatti delle loro raffiche. Il badge compare quando esistono punteggi "I miei gusti" e segnala se queste scelte sono ancora troppo poche per misurarla. Se un riaddestramento non supera il punteggio attuale di almeno 2 punti percentuali, cambia solo questa accuratezza: i punteggi "I miei gusti" che hai già restano finché un addestramento successivo non li sostituisce.

Controllato da `viewer.features.show_my_taste` (predefinito: `true`). Stato del ranker: `GET /api/ranker/status`.

### Metriche nascoste in modalità commerciale

Con `licensing.mode` impostato su `commercial`, la galleria nasconde le metriche i cui modelli non possono essere usati commercialmente: LIQE, Aesthetic IAA, Face Quality IQA (a meno che OFIQ sia installato), DeQA (a meno che `licensing.allow_unclear` sia impostato) e Aesthetic V2.5. Spariscono i loro filtri, chip e opzioni di ordinamento; `/api/config` le elenca in `unavailable_metrics`. Nella pagina di regolazione dei pesi i loro cursori restano visibili ma disattivati, e il punteggio scarta e rinormalizza quei pesi. Riavvia la galleria dopo aver cambiato la modalità di licenza.

## Decisioni di revisione

Usa **Stato revisione → Da esaminare** nella galleria per smaltire le foto non ancora decise. Questa vista ordina per **Data di scatto, dalle più vecchie**; puoi invertirla o restringerla per data, cartella o album. Scegliere uno stato di revisione esce dalle ricerche semantiche e di foto simili.

- **Conserva** una foto che vuoi; **Rifiuta** una che non vuoi. Entrambe la tolgono da Da esaminare. Trova le foto conservate con il filtro di stato **Conservate**.
- Conserva è indipendente da preferiti e valutazioni a stelle.
- Conserva e **Reimposta decisione** sono nel dettaglio della foto, nel menu contestuale e nelle azioni di gruppo. Premi **K** (rimappabile, vedi [Scorciatoie da tastiera](#scorciatoie-da-tastiera-galleria)) per conservare la foto corrente. Nel dettaglio della foto, Conserva alterna.
- **Reimposta decisione** cancella Conserva e Rifiuta senza toccare stelle o preferito.
- Le decisioni sopravvivono a ricaricamenti, riavvii e nuove scansioni. Nelle installazioni multiutente appartengono all'utente corrente.
- Confermare un gruppo di selezione segna le sue foto conservate come Conservate. Valutazioni e preferiti esistenti non vengono convertiti in decisioni Conserva.

**Conteggi di avanzamento.** La galleria mostra i conteggi **da decidere**, **conservate** e **rifiutate** per l'intera cartella, album o ambito filtrato visibile, non solo per la pagina caricata. La percentuale è `(conservate + rifiutate) / totale`. Gli interruttori Stato revisione e Nascondi scartate non riducono il totale; gli altri filtri sì.

**Riprendere una coda.** **Rivedi le indecise** avvia una coda. **Continua revisione** riapre la tua coda Da esaminare più recente su questo browser alla prima foto indecisa rimasta.

- Il segnalibro è per browser e per identità connessa (fino a 20 identità). Non si sincronizza tra dispositivi.
- Cambiare i filtri non lo sostituisce, a meno che tu apra un'altra coda Da esaminare.
- Le code degli album usano i criteri salvati correnti dell'album.
- I gruppi temporanei di raffica/serie non vengono salvati come segnalibro, perché una nuova scansione può rinumerarli.
- Il logout cancella ogni segnalibro delle code di revisione su questo browser.

**Avvisi fluttuanti.** L'avanzamento della revisione, **Continua revisione**, l'avviso delle foto nascoste e l'avviso di migrazione delle miniature si impilano in basso a destra. Sotto i 1024 px di larghezza si riuniscono in un'unica barra compatta in basso a destra, larga quanto il suo testo, con il conteggio degli avvisi e **Chiudi tutti**: tocca il conteggio per espanderli e il pulsante di riduzione per richiuderli. La barra non si ripiega mai da sola e resta come l'hai lasciata finché non scompare ogni avviso.

- La × di ogni scheda la nasconde per la scheda corrente del browser. Ritorna in una nuova scheda, o quando l'avviso cambia (altro ambito o conteggio di nascoste cambiato).
- Per nascondere per sempre l'avanzamento della revisione, deseleziona **Mostra l’avanzamento della revisione** nel popover **Revisione** della galleria. È memorizzato per browser e nasconde anche il pulsante **Rivedi le indecise**. Riselezionandola torna anche un banner chiuso con la sua ×.
- Da 1024 px di larghezza, dopo qualche secondo di inattività la pila si ripiega in una piccola pillola con il conteggio. Passaci sopra o cliccala per aprirla.

**Chiudi tutti** nasconde gli avvisi attuali per questa scheda senza cambiare filtri, decisioni o coda salvata. La breve animazione è disattivata quando è richiesto il movimento ridotto. Una casella quadrata e un bordo indicano la selezione; una sottile linea verde sul bordo inferiore indica le foto da tenere. **Da tenere** resta nel suggerimento e per gli screen reader.

## Funzionalità della galleria

Se una finestra di dialogo o il pannello Azioni mobile non si carica, riprova l’azione. Se la galleria è stata aggiornata mentre la scheda era aperta, salva le modifiche in sospeso e ricarica la pagina per ottenere la versione corrente.

### Pile di foto manuali

Seleziona **2–1000 foto esplicite**, poi **Impila foto** nella barra di selezione o premi **S** per aprire l’editor a pagina intera in `/stacks/edit`. La selezione dell’intera vista non crea pile. S apre un’anteprima, senza salvare direttamente. Menu utente → **Personalizza le scorciatoie** cambia il tasto della galleria; il suggerimento, Aiuto e il riferimento `?` mostrano quello attuale. Se una configurazione precedente usa già S, viene mantenuta e Impila rimane **Non assegnato** finché non scegli un tasto libero. Servono permessi di modifica. Una foto appartiene a una sola pila per proprietario. La pagina centra un’anteprima con zoom sopra una striscia di miniature permanente. Fai clic su una miniatura o usa `←`/`→` per selezionare una foto, poi i suoi comandi di copertina, ordine o rimozione dalla pila. Pulsante zoom, rotellina o doppio clic mostrano i dettagli.

Nell’editor delle pile, aiuto e dettagli della fonte sono inizialmente chiusi; Riprova ripristina il focus. La selezione usa lettere distinte sui pannelli stretti. In Junk Sweep, una decisione fallita ripristina la scheda nella sua posizione.

L’editor usa un solo scorrimento; errori e Riprova sono accanto alle azioni inferiori. Rifiuta riporta il focus a una foto rimasta.

Nell’editor a pagina intera, Tab raggiunge l’immagine: +/− cambia l’ingrandimento, le frecce spostano l’immagine ingrandita e Inizio o F ripristina l’adattamento. La striscia di miniature ha un solo punto di Tab; Sinistra/Destra e Inizio/Fine spostano il focus e aprono l’immagine raggiunta. Lo stato dell’immagine offre Riprova se il caricamento fallisce, senza salvare o cambiare la pila. Se Rifiuta rimuove la miniatura attiva, il focus passa a un membro rimasto.

Usa **Cmd+Maiusc+S** o **Ctrl+Maiusc+S** per impilare subito le foto esplicite non impilate nell’ordine di selezione, con la prima come copertina. I membri di pile esistenti aprono l’editor. Il successo cancella la selezione salvata e Annulla la ripristina; annullamento o errore la conserva. Escape nell’editor torna alla galleria originale senza salvare.

**Rifiutare durante l’impilamento.** Seleziona una foto nell’editor a pagina intera o nella sua finestra e usa **Rifiuta** o **R**. La foto attiva nella camera oscura delle pile suggerite ha la stessa azione; aprila prima per scegliere la foto. Rifiuta salva subito la normale decisione, cancella Conserva, preferito e stelle ed esclude solo quella foto dalla pila proposta. Non elimina né modifica file originali. Conteggio e miniature attenuate mostrano le esclusioni. Annulla ripristina i valori precedenti e l’appartenenza alla bozza pertinente senza sostituire successive scelte di ordine o copertina; modifiche successive possono impedire Annulla. Le foto già rifiutate restano fino all’esclusione esplicita, senza un’altra decisione. Il raggruppamento attende Salva; uscire senza salvare non annulla Rifiuta.

Se le foto selezionate appartengono già a pile, **Unisci pile** è l’opzione iniziale: l’anteprima include gli altri membri. **Solo foto selezionate** sposta soltanto la selezione esplicita. L’editor mostra i conteggi selezionato e finale, i membri aggiuntivi e un riepilogo degli effetti; espandi i dettagli per ogni pila di origine. Almeno due membri rimasti conservano la pila; uno solo torna indipendente e un’origine vuota scompare. Escludere una foto dalla nuova pila la lascia nell’origine secondo le stesse regole. La pila finale e tutte le foto interessate hanno un limite di 1000 ciascuno; origini non disponibili o parzialmente visibili vengono rifiutate. Cambiare modalità conserva ordine, copertina ed esclusioni ancora applicabili.

Controlla l’anteprima aggiornata dal server e scegli **Impila foto** per salvare. La pagina rimane aperta per esaminare il risultato; la notifica offre **Annulla** finché è disponibile e le revisioni corrispondono. **Continua a modificare** carica una nuova anteprima prima di salvare di nuovo. **Torna alla galleria** ritorna alla galleria o all’album di origine con l’URL esatto e fa scadere l’Annulla precedente. Uscire senza salvare scarta il raggruppamento; un rifiuto esplicito persiste. Ricaricare il browser ripristina la selezione solo per lo stesso account, dopo una nuova autorizzazione; aprire l’URL senza una selezione valida offre un modo per tornare indietro.

Il badge o una foto impilata apre il visualizzatore con miniature, pulsanti precedente/successiva e contatore nell’ordine memorizzato. `←`/`→` proseguono nella raccolta alle estremità della pila, mentre `↑`/`↓` si muovono direttamente nella raccolta. **Gestisci pila** apre una finestra di dialogo secondaria: fai clic su una miniatura o usa Sinistra/Destra per l’anteprima grande, scegli **Copertina**, riordina con i pulsanti freccia o rimuovi membri. Aprirlo da solo mantiene la normale modifica: i membri rimossi diventano indipendenti, togliere la copertina sceglie il primo membro rimasto e meno di due membri o **Separa la pila** scioglie la pila. **Aggiungi foto selezionate** da un’altra pila attiva esplicitamente l’anteprima di raggruppamento e le due modalità. Le modifiche di raggruppamento conservano file e valori di revisione; Rifiuta esplicito cambia subito i valori di revisione.

- Le azioni di valutazione, Conserva/Rifiuta, metadati, download, album ed eliminazione non espandono mai una pila implicitamente.

**Nella galleria.** Una pila si ripiega in una tessera; **Espandi tutte le pile** è una preferenza ricordata. Filtri e appartenenza agli album si applicano alle singole foto: la copertina compare se corrisponde, altrimenti compare il primo membro che corrisponde. Sfogliare una pila aggira il nascondimento automatico di raffiche/duplicati. Cronologia e mappa mostrano le singole foto.

**Selezione.** Selezionare una tessera ripiegata seleziona solo la foto mostrata. Apri la pila e usa **Seleziona tutti i N membri** per selezionarli tutti. **Seleziona tutta la vista**, la selezione per percentile e `target:view` dell'assistente includono ogni foto corrispondente, anche i membri ripiegati, e le azioni sull'intera vista mostrano prima il numero reale di foto. Nei riepiloghi API/assistente, `total` conta le tessere mostrate e `photo_total` conta le foto.

**Privacy e persistenza.**

- Le pile sono private del loro proprietario (l'installazione, in modalità utente singolo). Modificarle richiede l'accesso di modifica.
- Sono assenti dalle condivisioni pubbliche e dalle esportazioni della galleria. Una pila parzialmente visibile è in sola lettura.
- Le nuove scansioni mantengono copertina, ordine e appartenenza. I normali backup del database mantengono le pile.
- Le esportazioni complete del database della galleria omettono le pile e gli album intelligenti i cui filtri nominano una pila privata, oltre agli album intelligenti con filtri illeggibili (JSON non valido, annidamento eccessivo o oltre 1 MiB). Gli aggiornamenti incrementali mantengono gli album e le pile propri della destinazione.
- L'[importazione/invio di pile Immich](IMMICH.md#importare-e-inviare-pile-manuali) è un'operazione CLI separata.

**Pile suggerite** apre la revisione a pagina intera in `/culling?mode=stacks`, con i filtri correnti e il ritorno alla galleria o all’album di origine. Servono permessi di modifica. Esamina gruppi di duplicati e raffiche esistenti senza nasconderne i membri.

- Nella griglia, `↑`/`↓` selezionano un gruppo, **Invio** apre la camera oscura e **S** lo impila con la copertina proposta. Nella camera oscura, `←`/`→` selezionano una foto e **S** o **Invio** impilano con quella copertina. **X** salta il gruppo; impilare e saltare offrono Annulla.
- **Rifiuta** o **R** nella camera oscura esclude la foto attiva. Impila salva le foto rimaste e ne richiede almeno due. Salta ignora la proposta originale. Se ne restano poche puoi esaminare le escluse, cambiare gruppo, annullare, saltare o tornare indietro. Il rifiuto resta salvato dopo aver completato una proposta. Annullare Impila o Salta ne ripristina le esclusioni; un suggerimento successivo avvia una nuova bozza.
- La camera oscura conserva l’anteprima grande con zoom, la lente, il confronto e la striscia di miniature. **Z** attiva lo zoom, **P** l’evidenziazione della messa a fuoco, **F** lo schermo intero; **G** scorre le griglie di composizione; **Esc** torna alla griglia dei gruppi. **Modifica membri** apre una finestra secondaria; ridurre la proposta a una foto offre **Salta questa pila**.
- I gruppi saltati sono memorizzati per account finché non cambiano i membri. Sono esclusi gruppi con foto già impilate o fotogrammi di bracketing/panorama; i gruppi sovrapposti sono esclusi interamente, privilegiando i duplicati.
- L’intestazione conta le proposte caricate, non il totale della libreria. Ogni lotto contiene al massimo 20 proposte e 2000 foto (1000 per gruppo). Il successivo si carica automaticamente solo dopo aver impilato o saltato tutte le proposte caricate. **Ricarica i suggerimenti** ricarica lo stesso ambito; **Torna alla galleria** ritorna all’origine.
- Non disponibile negli elenchi fissati, Foto simili o ricerca semantica. Impila e Salta non cambiano decisioni di revisione né originali. Solo Rifiuta esplicito cambia i valori di revisione.

### Schede foto

- Miniatura con badge del punteggio. Passaci sopra per vedere dove si colloca il punteggio nella tua libreria ("Top 18% of the library").
- Tag cliccabili per un filtro rapido
- Avatar delle persone per i volti riconosciuti
- Badge della categoria
- Il clic destro (o Maiusc+F10) apre il [menu contestuale](#selezione-multipla-e-azioni-di-gruppo)

Le metriche del dettaglio foto usano schede EXIF, Qualità, Composizione, Tecnica e Istogramma; l’ultima resta memorizzata. Il pulsante grafico accanto a ogni valore finito carica la distribuzione su richiesta, indica la foto attuale e passa dalla libreria visibile alla categoria attuale. I filtri della galleria non si applicano e le foto non accessibili sono escluse. Gli errori offrono Riprova. Gli album condivisi non espongono distribuzioni della libreria. La scheda EXIF mostra anche la lunghezza focale equivalente a 35 mm, la compensazione dell'esposizione, il flash (scattato o non scattato), il bilanciamento del bianco, la modalità di misurazione, le dimensioni dell'immagine con i megapixel, la dimensione del file, la cartella, l'artista e il copyright; compare quando la foto ha EXIF della fotocamera o una dimensione del file registrata. La riga di riepilogo della pagina di dettaglio include l'obiettivo, e la sua barra laterale elenca gli album che contengono la foto (manuali e smart, solo quelli che puoi aprire; nascosta quando gli album sono disattivati). Un clic sulla cartella ne copia il percorso. In una libreria esistente i nuovi campi restano vuoti finché non si esegue `python facet.py --backfill-exif-meta` (o una nuova scansione forzata con `--force`). I link agli album condivisi omettono artista e copyright.

**Pannello della raccolta.** Sugli schermi larghi (da 1280 px), una foto presente nella raccolta caricata della galleria (fuori dalla navigazione della Cronologia) mostra alla sua sinistra quelle foto, con gli stessi filtri e lo stesso ordinamento. Fai clic su una miniatura per aprirla; quando una miniatura ha il focus, `↑`/`↓` aprono la foto precedente o successiva (una foto per tasto, in una o due colonne) e Inizio/Fine aprono la prima/ultima foto della sezione visibile. `←`/`→` qui si comportano come nel resto della pagina. **Carica altre** recupera la pagina successiva. Trascina il divisore, oppure dagli il focus e usa Sinistra/Destra, Inizio e Fine, per ridimensionarlo: una foto per riga se stretto, due se largo. Un doppio clic riporta la larghezza predefinita. La freccia lo comprime. Il pannello non cambia mai i filtri, la selezione o la destinazione di Indietro. Per raccolte caricate grandi, usa i pulsanti delle foto precedenti e successive per spostarti tra le sezioni.

I set nel dettaglio foto mostrano e contano ogni file, inclusi entrambi i file di una coppia RAW/JPEG raggruppata. La galleria conta la coppia come una sola foto.

### Selezione multipla e azioni di gruppo

Seleziona le foto con i comandi di selezione o con Spazio; sul desktop, Maiusc+clic seleziona un intervallo, in modalità selezione. Sul telefono, tocca Seleziona prima di toccare le foto e Annulla per uscire dalla modalità di selezione. La barra contestuale indica le foto interessate e offre Cancella e Confronta; l’accesso alla modifica aggiunge Conserva/Rifiuta e le altre azioni di scrittura. Sul desktop, **Azioni** apre un menu di due livelli al massimo: Seleziona tutto e Inverti; poi **Revisione** (preferito, reimposta decisione, da 1 a 5 stelle, Cancella valutazione), **Aggiungi all'album**, **Segna come serie**, **Modifica metadati** (data di scatto, posizione, tag) e **Scarica**, un sottomenu dei tipi di download quando esistono profili darktable; poi Impila foto, Copia nomi file, Esporta nell'editor, Scarta in cartella e l’aggiornamento; infine Rimuovi da Facet ed Elimina. Senza accesso alla modifica contiene solo selezione, download e Copia nomi file. Un comando che la selezione non può eseguire, come Elimina su una selezione dell’intera vista, resta elencato ma disattivato, e il suo tooltip spiega perché. Sul telefono, Azioni apre il pannello delle azioni. I comandi in sola lettura mantengono i rispettivi controlli di accesso.

La striscia di miniature identifica il riferimento e permette di scegliere una candidata. Il riquadro attivo è evidenziato separatamente. Rimuovere dal confronto cambia solo la vista, mai Mantieni/Scarta o la selezione della galleria; Ripristina riporta le foto rimosse. Una sola foto rimasta resta ispezionabile. La griglia con dettagli mostra tutta la foto in un riquadro uniforme 4:3; Mosaico mantiene righe giustificate.

La barra conta le foto selezionate fuori dalle miniature caricate; le azioni riguardano l’intera selezione esplicita. La riga di stato indica le esclusioni dell’intera vista: «Tutte le foto corrispondenti, tranne N». Confronta richiede 2–100 foto selezionate esplicitamente e tutte caricate, senza aprire solo una parte della selezione.

- **Preferito** — segna tutte come preferite (cancella lo scarto)
- **Rifiuta** — segna tutte come scartate (cancella preferito e valutazione)
- **Valuta** — imposta o cancella una valutazione da 1 a 5 stelle
- **Aggiungi all'album** — aggiungi a un album esistente o nuovo
- **Modifica tag** — visualizza l’anteprima di Aggiungi/Rimuovi per un [tag manuale](#tag-manuali), Sostituisci con un tag per riga oppure Cancella tutti i tag manuali. I tag IA vengono conservati.
- **Seleziona tutto** — con una selezione vuota, seleziona ogni foto che i filtri trovano, non solo le pagine caricate. Con foto già selezionate, aggiunge quelle caricate e propone di estendere all'intera vista. Le azioni sull'intera vista confermano prima il numero esatto di foto.
- **Inverti** — sostituisce la selezione con il suo complemento. Da una selezione vuota è l'intera vista. Da una selezione non vuota resta tra le foto caricate: scegli le foto da conservare, inverti, rifiuta.
- **Confronta** — apre 2–100 foto selezionate esplicitamente e già caricate, con al massimo quattro riquadri visibili nello spazio dedicato `/photo-compare`. Fai clic su un riquadro, poi su una miniatura nella striscia, per mostrarvi quella foto; l’indicazione sotto i riquadri nomina il riquadro sostituito. La puntina promuove una candidata e sposta il riferimento precedente nel riquadro candidato. Due viste mantiene il riferimento mentre Precedente/Successiva scorre le candidate; disattivandolo tornano tutti i riquadri rimasti. Rimuovi cambia solo questa vista; Ripristina riporta i riquadri rimossi. L’ispezione inizia con i riquadri collegati. Scollegali per inquadrare le foto separatamente; ricollegarli conserva i ritagli e applica i successivi zoom e spostamenti relativi all’intero insieme. Ripristina adatta tutte le foto. Ingrandisci con la rotella, il doppio clic o la tastiera e, sugli schermi touch, con il pizzico, il trascinamento o i pulsanti −/Adatta/+ di ogni riquadro; con un mouse questi pulsanti sono nascosti e la riga di stato del riquadro mostra il livello di zoom; Z attiva o disattiva la lente sui pixel visualizzati. Esamina apre i ritagli salvati di volti/soggetti e i dettagli della valutazione. Il movimento collegato non allinea i soggetti. Indietro o Escape torna alla query e alla selezione acquisite della raccolta; Escape chiude prima Esamina. I membri del confronto restano solo nella memoria di questa scheda: ricaricare o aprire direttamente l’URL senza una sessione valida riporta alla galleria. Questo spazio non modifica mai valutazioni, Conserva/Rifiuta o appartenenza alla galleria.
- **Copia nomi file** — copia i nomi file negli appunti. Una copia dell'intera vista chiede prima conferma; oltre 10 000 foto viene rifiutata.
- **Esporta** — scrive sidecar XMP accanto ai file (vedi [Esportazione per editor](#esportazione-per-editor))
- **Scarta in cartella** — copia le foto conservate, o sposta/cestina quelle scartate, in una cartella (vedi [Scarta in cartella](#scarta-in-cartella))
- **Elimina** — invia le foto al cestino del sistema (vedi [Elimina](#elimina)). Mostrato solo quando `viewer.cull.allow_trash` è attivo. Disattivato per una selezione "seleziona tutta la vista": seleziona le foto esplicitamente.
- **Scarica** — scarica le foto selezionate
- Cancella la selezione con Esc o il pulsante Cancella. Anche cambiare filtri, ricerca o album la cancella, con un avviso, così nessuna selezione nascosta resta il bersaglio di un’azione. Cambiare solo l’ordinamento la mantiene.

Clicca una foto per aprirla. Per selezionare, premi **Seleziona** nella barra degli strumenti (o Spazio su una foto a fuoco): in modalità selezione un clic attiva o disattiva una foto e Maiusc+clic seleziona un intervallo. La modalità selezione termina quando la annulli, quando un’azione in blocco (Mantieni, Rifiuta, valutazione, album, selezione…) finisce e svuota la selezione, oppure quando cambiano filtri, ricerca o album. Una modalità avviata selezionando direttamente termina anche quando l’ultima foto viene deselezionata.

**Menu contestuale.** Clic destro su una foto, oppure mettila a fuoco e premi Maiusc+F10 / il tasto Menu.

- Su una foto dentro una selezione di più foto, agisce sull'intera selezione con le azioni della barra (tranne Inverti e Seleziona tutto), inclusa **Modifica tag**.
- Su qualsiasi altra foto, agisce solo su quella foto e aggiunge Apri foto, Apri in… (quando un [componente](#aprire-una-foto-in-un-componente) ha una pagina), Trova simili, Perché questo punteggio?, Scrivi metadati nel file e Assegna volto a persona (quando la foto ha volti non assegnati), secondo le rispettive condizioni.
- Selezionare una foto dal menu la rimuove soltanto dalla selezione.
- Non disponibile sui dispositivi touch-first (`hover: none` e `pointer: coarse`); usa invece il pannello Azioni.

Il confronto delle foto selezionate mostra pannelli e indicazione di sostituzione anche sul telefono. I nomi lunghi conservano un suffisso distintivo. La striscia ha un arresto Tab; sinistra/destra, Home e Fine spostano il focus e Invio assegna la foto. Ispeziona ha titolo e pulsante Chiudi; il focus entra nel pannello e torna al comando chiudendolo. I bersagli sono almeno 44 pixel su schermi stretti o con puntatori grossolani. Pronto resta per gli screen reader, mentre origine ed errori restano visibili. Lo spostamento è limitato a ogni immagine adattata, anche nei pannelli collegati o ridimensionati. Adatta, il cambio foto o la perdita della cattura del puntatore termina il trascinamento. Questi limiti preservano il flusso di selezione. Rimuovi e Ripristina cambiano solo questo spazio di sola lettura, non valutazioni, decisioni, raccolta o destinazione Indietro. I riquadri collegati si fermano ai propri bordi e possono perdere l’allineamento relativo. Adatta li centra e li riallinea. Nei riquadri stretti, origine e recupero hanno una riga dedicata, così Riprova non si sovrappone ai controlli dello zoom. Il riferimento resta sostituibile dalla striscia di miniature quando il pulsante per fissarlo non entra nella didascalia del riquadro.

### Modifiche acquisite e ispezione

Le anteprime di gruppo fissano i percorsi delle foto prima di Applica, inclusi i membri compressi o fuori schermo corrispondenti ai filtri ed escluse le foto deselezionate in una selezione dell’intera vista. Distinguono le osservazioni caricate dai valori sconosciuti; un ambito troppo grande viene rifiutato anziché troncato. Una selezione successiva non può cambiare la destinazione di una modifica accettata. Le richieste vengono confermate in lotti di dimensioni limitate, non in un’unica transazione per l’intera selezione.

La valutazione offre Imposta o Cancella. I tag manuali offrono Aggiungi, Rimuovi, Sostituisci e Cancella; gli altri campi e i tag IA restano invariati. Sostituisci/Cancella non può essere ripetuto alla cieca dopo una risposta incerta: ricarica ed esamina prima il risultato. I cambiamenti di accesso o account fermano i nuovi lotti. Anche l’avvio della navigazione interrompe i nuovi lotti di tag manuali. Una richiesta già inviata può comunque completarsi.

L’ispezione riguarda la foto visualizzata, indipendentemente dal gruppo selezionato. Le valutazioni IA, le stelle personali, Conserva/Rifiuta e la foto migliore suggerita dal gruppo sono distinti. Le misurazioni mancanti riportano Non disponibile; zero è una misurazione valida. Le etichette delle versioni indicano l’immagine decodificata e le sue dimensioni, con stati di caricamento, errore e Riprova. Ingrandimento e lente esaminano i pixel visualizzati, non i dati RAW del sensore. La provenienza dell’istogramma distingue le immagini elaborate salvate dalle stime delle miniature. I ritagli salvati di volti/soggetti possono aiutare l’ispezione manuale; quando una corrispondenza manca o è ambigua resta disponibile l’inquadratura manuale. Collegare i movimenti non allinea i soggetti.

In **Menu utente → Visualizzazione**, disattiva **Mostra informazioni sulla sorgente dell’immagine** per nascondere il nome della sorgente e le dimensioni in pixel nella pagina della foto. Zoom e adattamento restano disponibili come controlli mobili in basso a destra, senza una riga separata sotto l’immagine. Gli stati di caricamento, gli errori e la possibilità di riprovare restano visibili. La preferenza è attiva per impostazione predefinita e viene salvata in questo browser.

Nella pagina della foto aperta, il pannello di ispezione inizia con i controlli di revisione, senza titolo né linea sopra: Conserva/Indeciso/Scarta, poi le stelle di valutazione con il pulsante preferito sulla stessa riga. I tre segmenti di decisione hanno etichette visibili e indicano lo stato attuale. Sotto l’immagine sono disponibili **−**, **Adatta** e **+**; Adatta termina anche un trascinamento attivo. Precedente/Successiva scorre la raccolta corrente della galleria e carica un’altra pagina quando serve, anche dalla copertina di una pila. Sul telefono il nome del file può andare a capo e le impostazioni dei riquadri dei volti sono in **Altro**.

Le frecce e la posizione nella raccolta restano disponibili per ogni membro della pila, usando la posizione della copertina caricata. `←`/`→` scorrono la pila e proseguono nella raccolta alle sue estremità. Quando la galleria mostra un solo fotogramma di una raffica, di un bracket, di un panorama o di un gruppo di duplicati, gli stessi tasti scorrono i fotogrammi del gruppo nell’ordine della sua striscia, poi proseguono nella raccolta; un fotogramma nascosto dalla galleria mantiene la posizione nella raccolta di quello che la galleria mostra. Quando la galleria elenca più fotogrammi del gruppo, o la foto è in una pila, si usa invece l’ordine della raccolta. Sugli schermi larghi (da 1024 px), `↑`/`↓` saltano il gruppo e passano alla foto precedente o successiva della raccolta o della Cronologia. Il pannello Dettagli della foto è organizzato come quello della galleria: i controlli di revisione, la riga della data e i campi descrittivi, poi le schede EXIF, Qualità, Composizione, Tecnico e Istogramma; lo stato Pronto resta disponibile ai lettori di schermo senza testo visivo aggiuntivo.

Quando si ingrandisce un’immagine nel confronto, una miniatura mostra tutta la foto con un riquadro rosso sulla regione visibile. Il riquadro segue spostamento e zoom, anche nei riquadri collegati, e scompare con Adatta.

L’indicatore di posizione sull’immagine identifica la raccolta. Le sezioni espandibili mostrano frecce che ruotano all’apertura. I controlli di revisione restano per primi e, sugli schermi ampi, restano fissi in alto mentre il pannello scorre. Data di scatto e categoria condividono una riga; la riga successiva mostra sempre le impostazioni di scatto: fotocamera, lunghezza focale, diaframma, tempo di posa e ISO. Seguono Didascalia, Tag, Posizione e Persone, poi le schede delle metriche e il gruppo, la cui striscia mostra cinque miniature per riga alla larghezza del pannello. In modalità modifica, una didascalia, un tag o una posizione mancanti diventano un’azione compatta **Didascalia**, **Tag** o **Posizione** anziché un campo vuoto; **Tag** apre il campo di inserimento, che Esc richiude. Le viste in sola lettura omettono i campi vuoti. **Origini dei metadati** e **File associati** chiudono il pannello come una fisarmonica che apre una sezione alla volta. Origini dei metadati mostra Campo, Valore e Origine in una tabella; un’origine comune a tutti i campi è indicata una sola volta sotto di essa. File associati elenca i file RAW, JPEG e sidecar accanto alla foto; la foto stessa compare solo quando il suo file manca, è un collegamento o non è leggibile. La sezione compare solo quando c’è un file da elencare, un gruppo RAW/JPEG, un avviso o una lettura non riuscita; include direttamente il raggruppamento Foto RAW/JPEG, senza una sezione annidata. L’aiuto è un’icona ? accanto a ciò che spiega: sorgenti delle immagini e ingrandimento accanto alla barra sotto l’immagine, l’aiuto su metadati e file associati accanto al loro contenuto e l’aiuto sulle misure nella riga del punteggio IA. I controlli di modifica e dei tag hanno bersagli di almeno 44 pixel su schermi stretti e con puntatori grossolani, restando compatti sul desktop.

Sul telefono il nome ha una riga a larghezza piena, con al massimo due righe di testo. I nomi molto lunghi conservano inizio e suffisso distintivo. Le letture strette mantengono visibile il tipo di immagine; le dimensioni che non entrano restano disponibili agli screen reader. Caricamento ed errori restano visibili. Preferiti, zoom e icone dell’intestazione hanno bersagli di almeno 44 pixel con puntatori grossolani. Sotto i 1024 px di larghezza, il pulsante **Schermo intero** in alto a sinistra sulla foto la mostra in tutta la finestra: pizzica per ingrandire, trascina per spostarti e tocca due volte per i pixel reali, senza che la pagina scorra. Lo stesso pulsante o **Esc** la chiude.

La pagina di una foto ingrandisce fino al 400% dei pixel reali della foto (almeno 5× la dimensione adattata). Il pulsante **1:1** accanto ad **Adatta**, un doppio clic o `Z` mostra i pixel reali, un pixel dell’immagine per ogni pixel dello schermo, e il pulsante resta illuminato finché sono visibili, tranne che con Adatta; un doppio clic ingrandisce nel punto indicato, e un secondo doppio clic o `Z` torna ad Adatta. La rotellina e il pizzico ingrandiscono intorno al cursore o alle dita. In una direzione in cui la foto è più piccola del riquadro, resta centrata finché è abbastanza grande da raggiungere quel punto. Una foto che Adatta mostra già a dimensione piena passa invece a 2×. Puoi cambiare il tasto in **Personalizza le scorciatoie**.

Metti a fuoco l’immagine: +/− regola lo zoom, le frecce spostano l’immagine ingrandita e Home la adatta. Quando è adattata, la pagina mostra un rendering fino a 1920 px; l’immagine a piena risoluzione si carica ingrandendo, o subito su uno schermo che può mostrare più pixel e per un GIF, WebP o AVIF, che può essere animato. Su uno schermo HDR, l’immagine a piena risoluzione di un JPEG sostituisce il rendering appena è caricata. Quando è adattata, le frecce riprendono la navigazione; Tab esce dall’immagine. Viene annunciato un solo nome durante i cambi di resa. Le miniature della pila evidenziano il membro attivo e usano nomi di file anziché percorsi del server. La raccolta ha un solo arresto Tab; `↑`/`↓`, Home e Fine aprono la foto raggiunta. Sul telefono restano visibili l’inizio e il suffisso distintivo dei nomi lunghi. I controlli di revisione vengono per primi; data di scatto e categoria li seguono, con un’etichetta esplicita per la data mancante. **Analisi** nell’intestazione e **Perché questo punteggio?** sulla riga del punteggio IA aprono entrambi la spiegazione del punteggio. I tag lunghi vanno a capo nel pannello. Le letture compatte mantengono il tipo di immagine; le dimensioni nascoste restano disponibili agli screen reader.

Quando accanto a una foto di un altro formato (JPEG, HEIF, TIFF, PNG e così via) c’è un RAW con lo stesso nome, un selettore nell’angolo in alto a destra dell’immagine (**JPG | RAW**, con il formato della foto per primo) mostra l’uno o l’altro file. Il RAW appare come Facet mostra qualsiasi RAW: l’anteprima a dimensione piena della fotocamera se il file ne contiene una, altrimenti una conversione, secondo le impostazioni di [Decodifica RAW](CONFIGURATION.md#decodifica-raw). Ogni foto si apre sul proprio file. Con la foto ingrandita, il selettore mantiene in vista la stessa parte dell’immagine (una foto ritagliata in seguito in un editor può spostarsi), e il limite dello zoom e **1:1** seguono i pixel del file mostrato. I riquadri di volti e oggetti e le annotazioni di un plugin si nascondono sopra un RAW inquadrato diversamente dalla foto, per esempio dopo un ritaglio nella fotocamera. Anche il menu **Scarica** della pagina della foto offre il file RAW. Con più account il RAW è offerto solo quando è esso stesso una foto della libreria che l’account può vedere.

Nell’ispezione ingrandita i trascinamenti tattili spostano l’immagine; Adatta ripristina lo scorrimento della pagina. I limiti seguono l’immagine adattata in ogni direzione per raggiungere tutti i bordi ad alto ingrandimento e rispettare i limiti riducendo lo zoom. Didascalie e nomi lunghi vanno a capo nel pannello.

### Tieni il top N%

Il controllo **Tieni top %** nella barra degli strumenti (modalità di modifica) seleziona l'intera vista filtrata in un solo passaggio. Imposta una percentuale. Facet ordina la vista secondo l'**ordinamento corrente** (aggregato, I miei gusti, Migliori scelte, nitidezza…), conserva la quota migliore e **seleziona il resto**. Rifiutale dalla barra delle azioni, dopo aver deselezionato quelle che vuoi risparmiare.

- Nulla viene spostato o eliminato; riempie soltanto la selezione. I rifiuti continuano ad addestrare I miei gusti.
- La selezione è limitata a 5000 foto. Su una vista più grande, restringi il filtro (album, data, persona…).
- Con i `hide_brackets` / `hide_panoramas` predefiniti, una serie di bracket o panorama conta come **una** foto.

### Modifiche IA

Uno strumento di IA può portare nella libreria una copia modificata di una foto con lo strumento dell'assistente `import_ai_edit` (vedi [Agenti IA](AGENTS.md)). L'assistente invia l'immagine stessa, e Facet scrive una propria copia accanto all'originale come `{name}_{suffix}_{revision}{ext}`, per esempio `IMG_3533_agy_1.JPG`, e la analizza da sola. Durante un'importazione Facet non cancella né sovrascrive mai un file.

- La galleria segna una modifica con ✨ **IA** in cima alla sua miniatura. ✨ è riservato a ciò che un'IA ha creato o scelto.
- Una modifica entra sempre nella raffica del suo originale: l'importazione ve la mette e ogni scansione successiva ve la tiene, qualunque sia l'orario di scatto. «Migliore della raffica» mostra quella con punteggio più alto, la modifica o l'originale, a meno che il rilevamento dei duplicati non la nasconda, che tu non abbia conservato o rifiutato una delle due o che tu non abbia già selezionato la raffica.
- Nella pagina della foto la striscia della raffica mostra prima i fotogrammi che la galleria tiene, poi le modifiche IA, segnate ✨ **IA**, e infine gli occhi chiusi che nasconde, segnati **OCCHI CHIUSI**.

### Foto create da altre

Un componente che unisce foto, come [facet-merge](ADDONS.md#facet-merge), indica a Facet quali foto ha usato. La pagina della nuova foto mostra allora **Creata da N foto**, e la pagina di ciascuna di queste **Usata per creare N foto**. Fai clic su un'immagine per aprirla.

- Una foto così resta da sola: Facet non la nasconde come duplicato delle foto da cui è stata creata e non la mette nella loro raffica, nel loro bracket o nel loro panorama, e la **Selezione** non la propone mai in alternativa a esse. Se era già in uno dei loro gruppi quando il componente la collega, ne esce subito, tranne che da un bracket o da un panorama in cui l'hai messa tu.
- Facet analizza subito la nuova foto se puoi avviare scansioni dal visualizzatore (`viewer.features.show_scan_button`), altrimenti con la scansione successiva.
- Facet stesso non unisce nulla.

### Aprire una foto in un componente

**Apri in…** passa una foto a un [componente](ADDONS.md) che ha una pagina propria, per esempio per unirla. Lo trovi nella pagina della foto, nel menu contestuale di una foto della galleria, e sui bracket e sui panorami della **Selezione**. La pagina si apre in una nuova scheda con il percorso della foto (per una serie, quello di una delle sue foto) e la lingua di Facet.

- Compare quando un componente installato indica una pagina, e solo dove anche la pagina **Componenti aggiuntivi** del menu utente si apre per te.
- Un componente la cui pagina è su `localhost` si apre solo in un browser del computer che lo esegue.
- Facet non avvia alcun componente: se la pagina non si carica, avvia prima il componente.

### Elenco fissato dall'assistente

Quando un assistente collegato tramite [Assistenti IA (MCP)](AGENTS.md) ti mostra un elenco esatto di foto, la galleria lo visualizza nell'ordine dell'assistente. Una riga di stato dice quante foto sono state scelte; **Torna alla vista abituale** ripristina i tuoi filtri.

- Mentre l'elenco è mostrato, la barra dei filtri, i chip dei tag, gli avatar delle persone, **Trova simili** e le azioni legate ai filtri (come **Tieni il top N%**) sono nascosti. Cambiare album sostituisce comunque l'elenco.
- Mostrare un elenco cancella la selezione e il pannello laterale.
- Le scritture dell'assistente compaiono senza ricaricare: le schede modificate si aggiornano e le foto eliminate escono dall'elenco. Una foto spostata o cestinata da `cull_apply` resta. Compare un solo avviso "Assistant changed N photos" per ogni raffica di modifiche. Vedi [Aggiornamenti in tempo reale](AGENTS.md#aggiornamenti-in-tempo-reale).

**Chip Assistente attivo.** Mentre un assistente lavora nella tua scheda, un chip **Assistente attivo** compare nell'intestazione per qualche secondo dopo ogni scrittura o comando. Cliccalo per **Attività dell'assistente**: le ultime 50 azioni di questa sessione (perse al ricaricamento), con strumento, numero di foto e ora. Le azioni che nominavano foto hanno **Mostra le foto**. Quando l'assistente lo chiede, la scheda gli dice su quale foto si trova il cursore (`focused`) e che cosa hai fatto dalla sua ultima occhiata (`user_activity`). Nulla viene inviato spontaneamente. Vedi [Controllare la scheda aperta](AGENTS.md#controllare-la-scheda-aperta).

**Pulsante degli assistenti.** Il pulsante con il robot nell'intestazione (sul telefono, una riga del menu utente) consente agli assistenti di usare il tuo account o li ferma tutti con un solo clic. Anche uscire li ferma. Vedi [Attivare e disattivare l'accesso](AGENTS.md#attivare-e-disattivare-laccesso).

### Scarta in cartella

**Scarta in cartella…** nella barra delle azioni di gruppo (modalità di modifica) copia le foto conservate, o sposta/cestina quelle scartate, in una cartella di destinazione. Cestino significa il cestino del sistema, mai un'eliminazione permanente, e richiede `viewer.cull.allow_trash`.

- **Ogni esecuzione parte come esecuzione a vuoto.** Vedi un'anteprima prima che venga scritto qualcosa; sposta/cestina partono solo con un `dry_run=false` esplicito.
- L’anteprima mostra una scheda per foto, lo scatto più recente per primo, 24 per pagina: miniatura, nome del file, data di scatto, punteggio IA, categoria, dimensione e quanti file associati la accompagnano. Sopra le schede compaiono il numero di foto, il numero di file e la loro dimensione totale. Fai clic su una foto per ingrandirla accanto ai suoi dettagli e a ogni file che l’azione tocca; i pulsanti freccia o i tasti ←/→ scorrono le foto. Quando sposti o cestini, **Annulla scarto**, su una scheda o nella vista ingrandita, riporta quella foto tra le Indecise e aggiorna l’anteprima senza di essa; **Scarta di nuovo** nel messaggio che segue lo annulla. Cambiare un’opzione richiede una nuova anteprima. La conferma del cestino indica il numero di file, inclusi i file associati attivati.
- **Le foto già sparite dal disco** sono contate in un riquadro a parte. **Segna come sparite** le nasconde dalla galleria e dalle anteprime successive; le loro decisioni continuano ad addestrare I miei gusti. Una foto viene segnata quando la cartella della libreria a cui appartiene (la sua cartella di scansione) è presente e non vuota, anche se hai svuotato o eliminato la sua sottocartella; una foto su un disco scollegato non viene toccata.
- **Le foto cestinate o spostate restano nella libreria.** Le loro righe e decisioni restano per I miei gusti, e ogni scheda mostra **Nel cestino**, **Spostata** o **Sparita**. La galleria, gli album intelligenti e la camera oscura le escludono; la riga **File** della scheda Revisione le mostra di nuovo (Sul disco, Non più sul disco, Tutte; «Non più sul disco» e «Tutte» includono le foto scartate). Una scansione che ritrova il file, o il [ricollegamento](RELINK.md) di un file spostato, toglie il segno. Anche i conteggi della barra laterale, le cartelle, la cronologia, la mappa, i ricordi, la ricerca e le statistiche le escludono, così i loro numeri corrispondono alla galleria. Per una foto logica RAW/JPEG, le viste Su disco e Scomparse dal disco usano un file corrispondente, se disponibile. Il file principale scelto rimane lo stesso.
- **Il server sceglie i file dallo stato di ogni foto.** La copia agisce solo sulle conservate, sposta/cestina solo sulle scartate. Tutto il resto è riportato come `excluded_by_state`. Il client non può passare un elenco di file da eliminare.
- **I file collegati sono opzionali.** Rifiutare un JPEG non porta con sé il suo RAW, a meno che tu spunti **Includi RAW e file sidecar associati** (`include_companions`).
- **La protezione dei file collegati vale anche per Elimina.** Con questa opzione attiva, anteprima ed esecuzione rifiutano l’intera richiesta prima di qualsiasi modifica se un file collegato appartiene a una foto indicizzata non visibile o se l’inventario non è disponibile, contiene collegamenti o è ambiguo. Controlla i file o disattiva i file collegati per agire solo sulle foto selezionate.
- Su macOS e Windows, i file RAW collegati mantengono i nomi su disco, comprese le estensioni maiuscole; su Windows, anche i sidecar `.xmp`.

**Disponibilità di «Cestina gli scartati».** L'opzione "Cestina gli scartati" compare solo quando `viewer.cull.allow_trash` è attivo *e* il pacchetto `send2trash` è installato (`/api/config` riporta `cull.trash_available: true`). Altrimenti la finestra ne spiega il motivo: "the `send2trash` package is not installed" o "an administrator disabled trashing".

**Serie multi-scatto.** Con i `hide_brackets` / `hide_panoramas` predefiniti, la selezione contiene solo l'esposizione di base di un bracket o il fotogramma centrale di un panorama. Quindi, per impostazione predefinita, selezionare una serie agisce su **quel** solo file. Due caselle facoltative la estendono:

- **Includi RAW e file sidecar associati** (`include_companions`) aggiunge il RAW dello stesso fotogramma e i suoi file sidecar: `.xmp`, `.acr` di Adobe (Camera Raw e Lightroom: maschere e modifiche con IA) e `.dtdata` di darktable (maschere raster), anche quelli che portano il nome del RAW (`shot.raf.xmp`), e il `shot.jpg.facet.xmp` di Facet.
- **Includi fotogrammi della serie** (`include_sequence_siblings`) aggiunge gli altri fotogrammi della serie, ma solo quelli il cui stato conserva/scarta corrisponde all'azione. I fotogrammi conservati non vengono mai cestinati perché un fratello è stato scartato. Un fotogramma che hai deselezionato non viene mai riportato dentro.
- L'anteprima riporta sempre quanti fotogrammi fratelli esistono (`sequence_siblings`). `matched` distingue "nessuno idoneo" da un risultato vuoto.
- Spostare o cestinare il capofila di una serie promuove un fratello rimasto, così la serie resta visibile. Lo stesso vale per il capofila di una raffica (ad esempio una modifica IA che guidava la sua raffica): il miglior fotogramma rimasto diventa il capofila.
- Per scegliere un sottoinsieme esatto di una serie, aprila prima con l'azione "apri questa serie nella galleria" del dettaglio foto. Quella vista mostra ogni fotogramma lasciato dai filtri di occultamento (gli occhi chiusi e i fotogrammi scartati sono nascosti per impostazione predefinita); la sua barra dice quanti sono nascosti e perché, e «Mostra tutto» li riporta finché non chiudi la serie, solo per questa vista (le preferenze di visualizzazione salvate non cambiano). L'intestazione della serie nel dettaglio foto conta gli occhi chiusi e li contrassegna uno per uno.

Una selezione legata ai filtri segue le stesse regole di filtro della galleria, Tipo di foto incluso. Una vista oltre 10 000 foto viene rifiutata invece che troncata, anche per un'esecuzione a vuoto: restringila (album, data, persona…) e riprova. Dettagli: [API.md](../API.md).

**Dove puoi scrivere.** Senza `viewer.export.allowed_target_dirs`, Facet scrive solo dentro le tue directory di scansione. Una sottocartella dell'albero delle foto (per es. `_rejected`) funziona senza configurazione. Per una cartella altrove, aggiungila a `viewer.export.allowed_target_dirs`. Vedi [Configurazione — Destinazioni di esportazione e scarto](CONFIGURATION.md#destinazioni-di-esportazione-e-scarto). In Docker/Podman i percorsi si risolvono **all'interno del container** — vedi [Distribuzione — Semantica dei percorsi nel container](DEPLOYMENT.md#semantica-dei-percorsi-nel-container).

**"Accesso negato" a ogni azione.** È un rifiuto deliberato: la cartella di destinazione non è consentita, oppure la tua sessione di modifica è scaduta. Controlla il campo `detail` della richiesta fallita nella scheda Rete del browser. Un vero problema del filesystem ha un aspetto diverso: successo parziale con un conteggio `errors` diverso da zero e l'errore del sistema operativo nel log del server.

### Elimina

**Elimina** nel dettaglio foto e nella barra di selezione invia i file direttamente al cestino del sistema (recuperabile, tramite `send2trash`). È separato da Scarta in cartella e dalla camera oscura `/culling`. Usa lo stesso flag `viewer.cull.allow_trash`.

- **La voce della libreria sparisce subito.** A differenza di Scarta in cartella, la riga della foto viene rimossa non appena il file è cestinato; non serve `--cleanup-missing-photos`. Anche un RAW collegato incluso che era stato scansionato come foto a sé sparisce.
- **Solo selezione esplicita.** Fino a 10000 percorsi; "seleziona tutta la vista" è disattivato.
- **Ambito.** Per impostazione predefinita solo il file indicato. **Includi RAW e file sidecar associati** (`include_companions`) e **Includi fotogrammi della serie** (`include_sequence_siblings`) lo estendono, come in Scarta in cartella. Entrambi sono disattivati per impostazione predefinita.
- **Le esposizioni di base dei bracket sono protette.** Il fotogramma di base di un bracket (`sequence_ev_offset = 0`) viene rifiutato (`refused_bracket_lead`) a meno che includi i fratelli; allora l'intero bracket va insieme. Il capofila di un panorama eliminato promuove un fratello rimasto.
- **Risultati parziali.** Ogni percorso è riportato separatamente. Un capofila di bracket rifiutato non ferma il resto. Un file il cui tentativo di cestinare è fallito (`errors`) mantiene la sua riga.
- **File già assenti dal disco.** **Rimuovi anche le voci della libreria il cui file è già assente dal disco** (attivo per impostazione predefinita) rimuove anche quelle righe, riportate come `removed_missing`. Disattivato, tornano in `skipped` con le righe mantenute. Un percorso fuori dalle directory di scansione, o in una cartella mancante o vuota (un volume offline), resta sempre in `skipped`. Usa `--cleanup-missing-photos` per nascondere tutte le foto mancanti della libreria, oppure aggiungi `--purge` per rimuoverne le righe.

Campi della risposta e codici di stato: [API.md](../API.md).

### Opzioni di visualizzazione

- **Modalità layout** — **Griglia** (schede uniformi), **Mosaico** (righe che mantengono le proporzioni) o **Elenco** (righe di metadati), a ogni larghezza dello schermo.
- **Dimensione miniatura** — cursore dell'altezza di scheda/riga (120–400px, salvato in localStorage); le miniature cambiano dimensione mentre lo sposti
- **Nascondi dettagli** — nasconde i metadati sulle schede (solo modalità griglia)
- **Forma delle miniature** — ritaglio quadrato (predefinito) o proporzioni originali della foto per le miniature senza dettagli; disabilitata finché il modo mosaico è attivo, che già conserva le proporzioni, o finché i dettagli sono visibili.
- **Tooltip** — come appaiono i dettagli della foto: **Pannello laterale** (predefinito), **Al passaggio**, **Al clic** o **Disattivato**.
  - Il pannello laterale mostra i dettagli completi accanto alle foto, organizzato come il dettaglio della foto. In **Attivazione pannello**, scegli **Hover**, **Clic** o **Hover o clic** (predefinito). Scegli un’opzione con clic per gli schermi touch; il clic vale solo in modalità selezione, fuori da essa un tocco apre la foto. Il pannello si apre sulla prima foto su cui passi, clicchi o porti il cursore da tastiera, quindi fino ad allora la griglia mantiene tutta la larghezza. Mantiene l'ultima foto quando il cursore lascia la griglia.
  - In modalità selezione, cliccare una foto tiene il pannello su di essa finché non premi **Deseleziona** (che deseleziona anche la foto e chiude il pannello). **Esc** fa lo stesso e cancella la selezione. Quando la sua foto esce dai risultati (un nuovo ordinamento o un filtro), il pannello resta aperto, vuoto fino alla foto successiva. Fuori dalla modalità selezione un clic apre la foto e non sposta il pannello.
  - Un pulsante a icona **Perché questo punteggio?** alla fine della riga del punteggio IA del pannello apre la spiegazione del punteggio (la finestra di critica) per la foto che il pannello tiene.
  - Il pannello richiede una finestra larga almeno 1280px. Con un mouse o un trackpad, lì i dettagli e i filtri sono due pannelli: aprire o chiudere l'uno non cambia l'altro. Trascina il bordo interno di un pannello, oppure dagli il focus e usa Sinistra/Destra, Inizio e Fine, per ridimensionarlo. Un doppio clic riporta la larghezza predefinita. Il browser ricorda la larghezza; una finestra piccola restringe i pannelli per lasciare spazio alle foto. Su un dispositivo touch i due condividono un solo cassetto a destra, e aprire i filtri nasconde i dettagli. Dove il pannello non può agganciarsi, un'impostazione **Pannello laterale** salvata mostra i dettagli nel fumetto flottante, ed **Esc** lo chiude.
  - **Al passaggio** e **Al clic** mostrano un breve fumetto: categoria, aggregato e posizione, estetica, composizione, nitidezza, esposizione e le impostazioni di scatto. Gli elenchi lunghi di tag o persone vanno a capo dentro il fumetto. Il fumetto **Al clic** compare solo in modalità selezione; sul telefono, dove i tooltip sono disattivati durante la selezione, non è disponibile: usa Al passaggio o Pannello.
  - Sotto i 768px, **Al passaggio** è disabilitato se non è già selezionato; il ridimensionamento conserva il comportamento salvato. Sui dispositivi touch è disabilitato comunque, come **Hover** in **Attivazione pannello**, perché un tocco non può posare il puntatore. In **Attivazione pannello**, la parte di clic di **Clic** e **Hover o clic** vale solo in modalità selezione.
- **Posizione dei filtri / Posizione dei dettagli della foto** — il lato della finestra in cui si apre ciascun pannello: **A destra** (predefinito) o **A sinistra**. Se sono dallo stesso lato, i filtri stanno al bordo della finestra e i dettagli accanto alle foto. A sinistra, i dettagli mantengono il loro spazio finché `I` non li chiude, così le foto non si spostano mai sotto il puntatore: è vuoto prima della prima foto e mostra ancora l'ultima dopo **Deseleziona** o **Esc**. Chiusi con `I`, tornano con `I`, con un'altra scelta di lato o di **Tooltip**, dopo una ricarica o dopo la visita di un'altra pagina del menu principale. Disponibile dove sono due pannelli separati, per i dettagli solo quando **Tooltip** è su **Pannello laterale**; salvato per browser.
- **Personalizza i pulsanti della scheda** — riordina e mostra/nascondi i pulsanti nella riga al passaggio di una scheda. Sono disponibili nove azioni: trova simili, perché-questo-punteggio, scrivi metadati, assegna un volto, apri il gruppo di duplicati, la raffica, la serie bracket/panorama o la pila di foto, e apri la pagina della foto. I pulsanti di gruppo compaiono solo sulle foto che appartengono a un tale gruppo. I pulsanti del gruppo di duplicati e della pila di foto sono attivi per impostazione predefinita; gli altri sono facoltativi. Salvato per browser.
- **Nascondi occhi chiusi** — nasconde le foto con occhi chiusi rilevati
- **Solo occhi chiusi / Solo duplicati** — mostra solo le foto con occhi chiusi, o ogni membro di ciascun gruppo di duplicati. Gli interruttori di nascondimento sono sospesi per quella vista.
- **Mostra solo scartate** — elenca solo le tue foto scartate. Elaborale con seleziona-tutto e **Scarta in cartella**, o con **Cestina tutte le foto scartate (nel cestino del sistema)** in Selezione. Entrambi limitano l'ambito del filtro a 10.000 foto; restringi per data o album per averne di più, e disattiva i filtri che nascondono i gruppi per includere ogni fotogramma scartato. Disattivato mentre è selezionato uno stato di revisione.
- **Migliore della raffica** — mostra solo la foto con il punteggio più alto di ogni raffica, o le foto che hai conservato nella selezione. Se la foto mostrata viene rifiutata, un'altra della raffica o dei duplicati ne prende il posto, a meno che siano tutte rifiutate: subito nella selezione, altrimenti al prossimo rilevamento delle raffiche o dei duplicati. Con gli account utente, una foto che qualcuno ha conservato mantiene quel posto anche se tu la rifiuti (la tua galleria può allora non mostrarne nessuna del gruppo), e quel rilevamento non tiene conto dei rifiuti. Se la foto con il punteggio più alto è un duplicato nascosto, la copia visibile ne prende il posto quando è nella stessa raffica. Restano visibili anche l'esposizione di base di un bracket e il fotogramma centrale di un panorama, anche con **Nascondi duplicati**.
- **Migliore del bracketing** — mostra solo l'esposizione di base di ogni bracket. **Attivo per impostazione predefinita.** Indipendente da Migliore della raffica, perché il capofila di raffica di un bracket non è sempre la sua esposizione di base.
- **Migliore del panorama** — mostra solo il fotogramma centrale di ogni serie panorama o panorama HDR. **Attivo per impostazione predefinita.**
- **Scorrimento infinito** — le foto si caricano mentre scorri
- **Scorrimento rapido (virtualizzato)** — disegna solo le righe vicine all'area visibile, così lo scorrimento in profondità resta veloce. Attivo per impostazione predefinita. Disattivalo nella finestra **Visualizzazione** se incontri problemi di layout. La modalità griglia con dettagli mostrati si disegna sempre per intero. Salvato in localStorage (`facet_virtual_scroll`).

### Foto simili

Clicca **Simili** su una foto e scegli una modalità:

- **Visivo** (predefinito) — somiglianza pHash (30%) + somiglianza CLIP/SigLIP (70%). Quando due foto condividono solo uno dei due segnali, conta a peso pieno; le foto che non ne condividono nessuno non vengono mai elencate. Vengono restituite, pagina per pagina, tutte le corrispondenze sopra la soglia. Se la foto non ha nessuno dei due segnali, riscansionala con `--force` (un semplice `python facet.py <dir>` salta i file già elaborati).
- **Colore** — intersezione degli istogrammi (70%) + distanza di saturazione (10%) + distanza di luminanza (10%) + bonus monocromatico (10%). Pre-filtra per flag monocromatico e intervallo di saturazione.
- **Persona** — foto con le stesse persone, per `person_id` quando disponibile, altrimenti per somiglianza dell'embedding del volto.

Il **cursore della soglia di somiglianza** (0–90%) imposta quanto è rigoroso l'abbinamento (non in modalità persona). I risultati scorrono all'infinito.

### Chip dei filtri

I filtri attivi compaiono come chip rimovibili con i conteggi in cima alla galleria.

### Tag manuali

I tag manuali sono tag che digiti tu, conservati accanto ai tag IA. Sono memorizzati a parte (`photo_manual_tags`, non nella colonna `tags` della foto), quindi nuove scansioni e nuove assegnazioni di tag non li cancellano mai.

- **Dove compaiono.** Il dettaglio della foto distingue i tag manuali dai tag IA. Le schede con dettagli e i tooltip includono entrambi nella navigazione per tag, senza etichette duplicate.
- **Chi può modificarli.** Gli utenti con modifica. Su un'installazione senza `viewer.edition_password` sono in sola lettura. I tag IA non si possono rimuovere.
- **Modifica di gruppo.** Seleziona le foto e usa **Modifica tag** (**Azioni → Modifica metadati** nella barra di selezione, pannello Azioni mobile o menu contestuale). Aggiungi/Rimuovi cambia un solo tag; Sostituisci accetta un tag per riga; Cancella rimuove tutti i tag manuali. L’anteprima mostra le destinazioni acquisite e i valori misti noti prima di Applica, anche per le selezioni dell’intera vista. Aggiungi salta le foto che hanno già 50 tag manuali; una sostituzione non valida viene rifiutata prima che quella richiesta scriva alcunché. `count` riporta il numero di righe di tag effettivamente modificate, non il numero di foto. I tag IA vengono conservati. Ogni richiesta è atomica, ma un gruppo di più richieste non lo è; un esito incerto di Sostituisci/Cancella richiede un’ispezione prima di un nuovo tentativo.
- **Formato.** I tag vengono ripuliti agli estremi, messi in minuscolo e con gli spazi compattati (NFC). Massimo 64 caratteri, massimo 50 per foto. Tag vuoti, virgole e caratteri di controllo vengono rifiutati. Un tag uguale a uno dei tag IA della foto non viene memorizzato.
- **Ricerca e filtri li raggiungono.** Il filtro dei tag, la ricerca testuale, la ricerca semantica (`/api/search`, tranne l'ambito testuale solo didascalie), il menu dei tag, le statistiche e le esportazioni sidecar/incorporate/Lightroom usano tutti tag IA + manuali. La ricerca testuale trova un tag manuale come frase intera.
- **Eccezioni.** Le capsule contano solo i tag IA. I tag manuali non influenzano mai punteggi, categorie o momenti narrativi.
- **Nascosti ai link di condivisione.** I visualizzatori dei link di condivisione non li vedono mai. Un album intelligente condiviso applica comunque il filtro salvato del proprietario.
- **Condivisi da tutti gli utenti.** In modalità multiutente qualsiasi utente con modifica può rimuovere un tag aggiunto da un altro.
- **Non annullabili.** [Annulla](#annulla) non li copre. Un tag rimosso può tornare da un sidecar; vedi [Regole di conflitto](INTEROP.md#regole-di-conflitto).
- **Tag importati.** `--import-sidecars` memorizza come tag manuali con origine `xmp` le parole chiave sconosciute dei sidecar (non tag IA, non nomi di persone).
- **Legati al percorso del file.** Spostare o rinominare un file ne fa perdere i tag manuali.

#### Tag album

Un tag manuale può dire **che cosa mostra la foto** (`barca`, `tramonto`) oppure **come sono organizzate le tue foto**: l'evento, una sua parte, chi l'ha scattata (`club/fiera/apertura`, `photographer[lee]`). Contrassegna il secondo tipo come **tag album** e Facet lo propone dove cerchi le foto, invece di elencarlo insieme al contenuto della foto.

- **Contrassegnare.** Seleziona le foto, apri **Modifica tag**, digita il tag, spunta **Tag album** e scegli **Aggiungi**; l'anteprima dice che cosa cambierà. **Cambia solo il contrassegno** contrassegna un tag o toglie il contrassegno senza aggiungerlo alle foto selezionate: per annullare un contrassegno, digita il tag, togli la spunta e scegli questa opzione. Il contrassegno appartiene al tag, non alla foto: vale per l'intera libreria e per tutti gli utenti. Un nome che è anche un tag IA non può essere contrassegnato. Il filtro dei tag, la ricerca, i sidecar e le esportazioni trattano un tag album come qualsiasi tag manuale.
- **Pagina della foto.** L'elenco dei tag della foto, le schede della galleria e i tooltip non mostrano i tag album. **Modifica tag** continua a elencarli e a rimuoverli.
- **Parte e Fotografo.** All'interno di un album, il pannello **Contenuto** della barra laterale offre altri due elenchi, costruiti dai tag album presenti sulle sue foto. **Parte** contiene l'ultimo livello di ogni tag, per esempio *apertura (100)*, *stand (400)*, *concerto (500)*. **Fotografo** contiene i nomi scritti come `photographer[<nome>]`. I due si combinano: *apertura* e *lee* mostra le foto dell'apertura scattate da lee. I conteggi seguono gli altri filtri, ma non la scelta fatta nell'altro di questi due elenchi. Un elenco con una sola voce non viene mostrato, a meno che non stia filtrando. Gli elenchi non vengono mostrati durante una ricerca semantica.
- **Non salvati.** Parte e Fotografo sono una vista interna all'album. Non vengono salvati nelle regole di un album intelligente, e un album si apre senza di essi.
- **Elenco dei tag.** Il filtro **Tag** mostra i tag album in un gruppo a parte, così non tolgono posto agli altri tag.
- **Nomi.** `/` separa i livelli (`gruppo/evento/parte`). Un tag che nell'album ha livelli più profondi, come l'evento stesso, non viene proposto come parte, e nemmeno un livello sotto un fotografo (`photographer[kim]/telefono`).
- **Rinominare.** Un tag album rinominato nel gestore delle parole chiave resta un tag album. Se viene unito a un nome che esiste già, prende il tipo di quel nome.

## Panorami e bracket di esposizione

I fotogrammi di un panorama sono pensati per essere uniti in un'unica immagine e quelli di un bracket per essere fusi; non sono scatti in concorrenza. Il solo rilevamento delle raffiche li raggrupperebbe e ne nasconderebbe tutti tranne uno, quindi Facet rileva queste serie separatamente.

**Nella galleria.** `Migliore del bracketing` e `Migliore del panorama` (entrambi attivi per impostazione predefinita) mostrano un fotogramma per serie: l'esposizione di base di un bracket, il fotogramma centrale di un panorama. Quel fotogramma porta una piccola icona accanto alla stella e al cuore: panoramica semplice, panoramica HDR o bracket di esposizione. L'icona compare solo mentre l'interruttore nasconde il resto della serie.

**Nella selezione.** Il menu della granularità offre `Bracketing di esposizione`, `Panorami` e `Panorami HDR` come feed propri, mai uniti a `Tutto`. Ogni fotogramma parte conservato e confermare una serie non registra coppie di confronto, quindi il ranker non viene addestrato su come è stata scattata una serie.

**Correggere una serie.** Il rilevamento sbaglia circa il 4% delle serie. Le correzioni sono persistenti: sopravvivono a ogni successiva esecuzione del rilevamento. Entrambe richiedono la modalità di modifica, almeno due fotogrammi, e si possono annullare dalla snackbar.

- **Falso positivo** (non è un panorama, o semplice vs HDR): usa il menu di correzione nella barra delle azioni del gruppo in Selezione.
- **Panorama non rilevato**: seleziona i suoi fotogrammi nella galleria e scegli *Azioni* → *Segna come serie* → *Segna come un unico panorama*.

**Segnare un bracket non rilevato.** Per una scala di esposizioni rilevata come raffica ordinaria:

- Nella camera oscura, un gruppo di raffica semplice (nessun fotogramma già in un bracket o panorama) offre *Segna come bracket*.
- Nella barra di selezione della galleria, apri *Azioni* → *Segna come serie* → *Segna come un unico bracket*.
- I fotogrammi devono formare una vera scala: almeno 2 fotogrammi, ciascuno con dati di esposizione (f-stop, tempo di posa, ISO) e una data di scatto, e due mai alla stessa esposizione. Altrimenti la marcatura viene rifiutata con un messaggio e non si salva nulla.
- Segnare fotogrammi che si sovrappongono a un bracket già segnato lo estende. La serie combinata deve comunque essere una scala valida.
- Il feed della camera oscura nasconde i fotogrammi scartati, quindi una marcatura dalla camera oscura non include mai uno scalino scartato.
- Un gruppo `bracket` offre invece *Rimuovi la correzione*.
- Se un fotogramma segnato sparisce o perde i dati di esposizione o di data, l'intera serie attende finché ogni membro non è di nuovo idoneo.
- **Segnare prevale sul rilevamento del panorama**: un panorama rilevato che contiene fotogrammi segnati viene scartato alla successiva esecuzione.

**Le correzioni si applicano alla successiva esecuzione del rilevamento.** Una correzione viene salvata subito e mostrata come in sospeso: un badge a orologio sulla tessera della galleria, un chip *Correzione in sospeso* in Selezione. La pagina di selezione mostra un banner con un pulsante **Rilancia il rilevamento**. Il filtro *Correzioni dei panorami* della barra laterale (solo modifica, nella scheda Revisione) elenca le correzioni in sospeso in tutta la libreria. *Rimuovi la correzione* ne rimuove una in seguito.

Se un controllo di stato non riesce, la pagina di selezione lo ripete. Dopo tre controlli non riusciti di seguito, o se il server non può confermare il risultato di questa esecuzione, il promemoria resta visibile. Il rilevamento potrebbe essere ancora in corso.

**Regolare il rilevamento.** La scheda Panorami sotto Confronta contiene le soglie calibrate: fotogrammi minimi, ampiezza minima della panoramica, intervallo più lungo e dispersione di esposizione HDR. Salvarle non cambia nulla finché non rilanci il rilevamento (il pulsante è accanto a Salva). Vedi [CONFIGURATION.md](CONFIGURATION.md#rilevamento-dei-panorami).

## Gestione delle persone

> Sfogliare le persone è aperto a tutti i visualizzatori; rinominare, unire, cambiare avatar e assegnare volti richiedono `[Edition]`.

### Filtro persona

Il menu a tendina elenca le persone con le miniature dei volti. Cliccane una per filtrare la galleria.

### Galleria della persona

Clicca il nome di una persona per vedere tutte le sue foto su `/person/<id>`. Nella pagina Gestisci persone, un doppio clic su una scheda (con nome, senza nome in «Da nominare» o ignorata) apre la galleria sulle foto di quella persona; i doppi clic su campo nome, casella e pulsanti restano a loro.

**Nominare dalla galleria.** Quando la galleria è filtrata su una persona (`?person_id=95`), la sua etichetta nella riga dei filtri attivi mostra il suo volto e il suo nome, o **Senza nome**, contornato come promemoria (sui telefoni solo il volto, con il nome come tooltip); la sua × (**Rimuovi dal filtro**) toglie la persona dal filtro. Per gli utenti in modalità modifica, prima della × ci sono due pulsanti. **Rinomina** (la matita) rinomina la persona sul posto: il campo nome mostra «Chi è? Scrivi o scegli un nome» per una persona senza nome e «Rinomina o unisci a…» per una con nome, i suoi suggerimenti mostrano volto, nome e numero di foto di ogni persona, e **Salva** o **Annulla** lo chiude (anche Esc annulla). Il nome viene sempre salvato per primo (`POST /api/persons/{id}/rename`); se altri gruppi lo portano già (maiuscole e spazi ignorati, che siano o no tra i suggerimenti), l'etichetta propone poi la stessa unione della pagina Gestisci persone (vedi **Rinomina** più sotto), e dopo un'unione la galleria passa alla persona mantenuta. **Altro** (⋮) apre il menu della persona: **Vedi tutte le foto di {name}**, **Trova altri volti di {name}** e **Ignora** (**Ripristina** per una persona ignorata). Quando le opzioni di nascondimento della galleria tengono fuori vista alcune foto della persona, gli avvisi della galleria ne indicano il numero, suddiviso tra foto di raffica, di occhi chiusi, duplicate, di bracketing e di panorama, così da mostrarle prima di nominare.

### Pagina Gestisci persone

In modalità modifica la pagina ha quattro schede: **Con nome (N)**, **Da nominare (N)**, **Esamina corrispondenze** e **Non assegnati**. Si apre su **Con nome**, salvo che il collegamento indichi un’altra scheda. **Da nominare** elenca i cluster senza nome, ciascuno con un campo nome; **Con nome** raccoglie le persone con un nome, con quelle ignorate in una sezione richiudibile **Ignorate** in fondo. Gli utenti in sola lettura vedono solo la griglia delle persone con nome. I suggerimenti di nome, qui come nell'etichetta persona della galleria e nel menu dei volti della foto, mostrano volto, nome e numero di foto di ogni persona. Su **Da nominare** il menu di ordinamento offre **Numero di volti** e **Più recenti**. Quando non resta nessuno da nominare, la scheda mostra «Tutti hanno un nome. I nuovi volti da nominare compariranno qui.»

**Esamina corrispondenze** e **Non assegnati** mostrano ogni volto come una miniatura quadrata. I volti sono raggruppati in un pannello per persona suggerita, con in testa la foto, il nome e il numero di volti di quella persona; in **Esamina corrispondenze** i volti senza suggerimento (**Nessuna persona suggerita**) vengono per ultimi. Fai clic su una miniatura per selezionarla; una miniatura senza persona apre invece la scelta della persona. Una miniatura mostra la somiglianza con la persona suggerita, e un'icona di avviso quando il suo volto non può essere confrontato. Il menu ⋮ di ogni miniatura contiene **Apri foto in una nuova scheda**, le altre persone suggerite quando ce ne sono diverse, **Scegli persona**, **Non è** *nome* e **Salta per ora**. **Seleziona tutto** nell'intestazione di un gruppo seleziona tutti i volti di quel gruppo. Finché ci sono volti selezionati, una barra in fondo allo schermo mostra il loro numero, **Cancella** ed **Esamina N assegnazioni**, che apre la conferma. Scorrendo fino in fondo all'elenco si carica la pagina successiva; dopo un errore di lettura, **Riprova** riprende da quella pagina.

Aprila dal pulsante nell'intestazione o da `/persons`:

| Azione | Come |
|--------|--------|
| **Unisci** | Seleziona la persona di origine, clicca quella di destinazione, conferma |
| **Elimina** | **Elimina** nel menu ⋮ della scheda della persona |
| **Rinomina** | **Rinomina** nel menu ⋮ della scheda della persona modifica il nome in linea. Se altri gruppi portano già quel nome (maiuscole e spazi attorno ignorati), una conferma mostra un riquadro per persona (volto, nome, numero di volti), tutti selezionati, con la persona che verrà mantenuta evidenziata: la più grande fra le selezionate, che ne conserva la grafia. Deseleziona un omonimo, o annulla, per tenerlo separato. Un'unione non può essere annullata |
| **Dividi** | **Dividi** nel menu ⋮ della scheda della persona: seleziona un sottoinsieme dei volti della persona e dividilo in una nuova persona |
| **Trova altri volti** | **Trova altri volti** nel menu ⋮ della scheda di una persona, o **Trova altri volti di {name}** in un menu persona, elenca i volti che le somigliano, i più simili per primi, confrontati con il centroide della persona (`GET /api/person/{id}/possible_faces`). In **Quali volti includere**, tre chip mostrano ciascuno il proprio conteggio: **Senza gruppo** e **Gruppi senza nome**, attivi per impostazione predefinita, e **Persone con nome**, disattivato. Un volto che appartiene a una persona con nome porta un'etichetta **da {name}**, e spuntarne uno mostra un avviso: aggiungerlo lo sposta su questa persona. Sopra i volti, **Gruppi simili** elenca altri cluster il cui centroide somiglia a quello della persona (quelli senza nome, più quelli con nome mentre **Persone con nome** è attivo); ognuno mostra la sua foto, il nome o **Gruppo senza nome**, il numero di volti e **{percent}% simile**, con **Unisci tutto** per incorporare l'intero gruppo in questa persona. Unire un gruppo con nome chiede conferma, e un'unione non si può annullare. Ogni volto porta **Forte** (somiglianza del 50 % o più) o **Possibile**, con la percentuale, e **Quanto simile** fissa la soglia: un pulsante a barre di segnale che mostra `≥NN%` e apre il menu dei livelli, con cinque livelli, **Molto rigoroso** 60 %, **Rigoroso** 50 %, **Normale** 35 % (predefinito), **Ampio** 25 % e **Molto ampio** 20 %. Se nessun volto supera la soglia, la finestra mostra «Nessun volto somiglia a {name} (il più vicino: N%).» e propone **Prova Ampio** o **Includi le persone con nome**. Se una ricerca dovesse confrontare troppi volti, cerca solo tra i volti senza gruppo; se sono ancora troppi, chiede un **Anno** in cui cercare. **Seleziona i forti**, Maiusc+clic per un intervallo e Spazio sul volto attivo velocizzano la selezione, e il pulsante Aggiungi mostra quanti sono spuntati. L'aggiunta ricalcola il centroide, quindi il giro successivo è ordinato in base a ciò che hai appena confermato; i volti lasciati deselezionati non vengono riproposti finché la finestra resta aperta |
| **Ignora** | Ignorare un cluster (personale, sconosciuti): **Ignora** nel menu ⋮ di una scheda, anche sulle schede «Da nominare». Le persone ignorate escono da elenco, «Da nominare», filtri, suggerimenti di unione e ricerca volti, e compaiono nella sezione richiudibile **Ignorate** in fondo alla scheda **Con nome**, con **Ripristina** (`GET /api/persons?hidden_only=true`). Usa lo stesso flag `is_hidden` di prima. Ignorare ha effetto subito e mostra per 10 secondi una notifica con **Annulla**, qui e in ogni menu persona. |

### Volti sulla foto

Nella vista foto compare un riquadro attorno a ogni volto rilevato mentre il puntatore è sulla foto, e passando su un volto se ne vede il nome (riquadro rosso: non ancora nominato). I riquadri seguono zoom e spostamento, e trascinare o fare doppio clic su un volto continua a spostare la vista o a ingrandire. Il riquadro di un volto senza nome è anche tratteggiato, per non affidarsi al solo colore, e ogni riquadro ha un contorno scuro per restare visibile su qualsiasi sfondo. A meno che i riquadri siano su **Disattivato**, da tastiera Tab passa da un volto all'altro, ognuno annunciato con il suo nome (o come volto sconosciuto), e Invio o Spazio ne apre il menu. Su uno schermo touch, un tocco apre il menu di un volto solo mentre i riquadri sono mostrati (i riquadri sono su **Sempre**, oppure, tranne che su **Disattivato**, il volto è della persona su cui è filtrata la galleria); altrimenti toccare la foto non fa nulla al volto. In modalità modifica, un clic su un volto apre un menu: **Cambia persona…** (o **Dai un nome a questo volto…**) per scegliere una persona esistente o scrivere un nuovo nome, **Trova altri volti di …** per quella persona e **Non è …** per staccare solo quel volto da quella persona (`POST /api/face/{id}/unassign`); gli altri suoi volti nella foto restano suoi. I volti le cui dimensioni salvate non sono affidabili non vengono disegnati. I riquadri vengono da `GET /api/photo/faces`, che restituisce il `box` di ogni volto normalizzato all'inquadratura. Ogni volto che appartiene a una persona, con o senza nome, offre anche **Vedi tutte le foto di …** (o **Vedi tutte le foto di questo gruppo**), che apre la galleria filtrata su quella persona; funziona anche in sola lettura. Un pulsante della barra fa passare i riquadri fra tre stati, ricordati per browser: **Disattivato** (nessun riquadro, e i volti non si possono cliccare né raggiungere da tastiera), **Al passaggio** (il predefinito, come descritto sopra) e **Sempre** (tutti i riquadri e i nomi restano visibili). Se la galleria è filtrata su una persona, i suoi volti restano incorniciati con un tratto più spesso, a meno che i riquadri siano su **Disattivato**. **Usa come foto di …** rende il volto cliccato la foto della scheda; una persona che riceve volti senza avere una foto prende automaticamente il più affidabile. Nella galleria ogni persona selezionata ha un bordo colorato nel chip e contorni dei volti corrispondenti sulle miniature. **Visualizzazione → Mostra contorni dei volti** nasconde o ripristina i contorni senza cambiare i filtri; la scelta resta memorizzata nel browser. Nell'elenco **Persone** del pannello destro, un clic sull'avatar di una persona apre lo stesso menu di un clic sul riquadro di quel volto, anche con i riquadri su **Disattivato**; **Vedi tutte le foto di …** in quel menu apre la galleria.

Per una pubblicità o un rilevamento errato, apri il menu del riquadro del volto e scegli **Ignora questo rilevamento**. Solo quel rilevamento viene rimosso dai riquadri, dalle persone e dal riconoscimento; la foto e i punteggi non cambiano. **Annulla** è disponibile per 10 secondi. La correzione persiste durante l’estrazione se corrispondono immagine originale e modello di riconoscimento. Un’immagine sostituita o un percorso ricollegato senza verifica non vengono esclusi. Ignorare un gruppo di persone resta un’azione separata.

Per aggiornare un database del visualizzatore con correzioni attive, le foto originali devono essere disponibili; vengono rispettate le mappature dei percorsi configurate. Se gli originali sono offline, l’aggiornamento viene rifiutato prima di modificare il database di destinazione.

### Segnare un volto non rilevato

In modalità di modifica, apri una foto e scegli **Segna un volto mancante**, anche se non sono stati rilevati volti. Disegna un rettangolo (o digita le coordinate), scegli una persona esistente o inserisci un nuovo nome, poi **Salva**. Annulla non salva nulla.

Salvare, modificare o rimuovere un volto manuale aggiorna i riquadri e le persone della foto senza riaprirla.

- Usa lo stesso editor per regolare, riassegnare o rimuovere una marcatura manuale.
- Le marcature manuali restano collegate alla loro persona attraverso nuove scansioni e sincronizzazione della galleria. Non addestrano il riconoscimento né cambiano i punteggi di qualità del volto.
- L'editor lavora sull'immagine originale, quindi le foto RAW e ruotate sono allineate. Senza l'originale puoi elencare e rimuovere le marcature, ma non disegnare.
- Una marcatura che non si può verificare appare come **Da verificare**. Le marcature di versioni di anteprima precedenti richiedono una revisione: apri l'originale, modifica e salva la marcatura.
- Un'immagine sostituita segnala le sue marcature. Un ritocco sottile o un piccolo ritaglio delle stesse dimensioni può passare inosservato. Scritture di metadati, rimontaggi e altri host mantengono aggiornate le marcature.
- L'editor riutilizza un fotogramma decodificato fino a 128 MiB; fotogrammi più grandi possono richiedere un'altra decodifica. Il limite è fisso.
- Le marcature eliminate restano eliminate durante la sincronizzazione successiva.
- Le modifiche risiedono nel database della libreria; originali e sidecar non vengono toccati.

> **Avviso:** una ricostruzione forzata del database della galleria sostituisce le modifiche presenti solo nella galleria, comprese le marcature manuali, con il database di origine. Esportale o fanne un backup prima. La sincronizzazione incrementale mantiene le marcature manuali e la maggior parte delle altre modifiche, ma prende dalla sorgente le persone (nomi, unioni, persone nascoste) e le didascalie ([dettagli](COMMANDS.md#manutenzione-del-database)).

L'impostazione legacy `viewer.performance.face_cache_size` viene ignorata e si può rimuovere.

**Oggetti.** Lo stesso editor può segnare invece un oggetto: scegli **Oggetto**, disegna il rettangolo, scrivi un'etichetta (per esempio «torta di compleanno») e salva. Gli oggetti appaiono come rettangoli blu con etichetta sulla foto, la ricerca della galleria li trova per etichetta e gli assistenti possono leggerli (`GET /api/photo/objects`, o il campo `objects` dello strumento `get_photo`) per sapere quale zona si intende. I segni li disegni sempre tu, non vengono mai rilevati automaticamente: indicano a un assistente dove intervenire, per esempio un rettangolo con l'etichetta «rimuovi» su una di tre bottiglie in una foto. Un oggetto non è mai un volto: non tocca rilevamento, raggruppamento, persone né punteggi dei volti. Se non si caricano i riquadri dei volti e degli oggetti, ciascun livello ha un proprio pulsante con etichetta sulla foto per riprovare. Riprovare su un livello non ricarica l’altro. Il pulsante per i volti non compare quando i riquadri dei volti sono disattivati.

## Annotazioni delle foto

Un plugin può salvare etichette per ciò che si trova in una foto, per esempio le stelle e i pianeti trovati da un plate solver. Quando la foto aperta ne ha, la pagina della foto può disegnarle sopra l'immagine.

- **Attivarle.** Un pulsante a forma di etichetta compare nella barra degli strumenti della pagina della foto (nel menu **Altro** su un telefono). Mostra o nasconde le annotazioni. Questo browser ricorda la scelta per tutte le foto annotate. All'inizio le annotazioni sono nascoste.
- **Cosa si vede.** I punti hanno un piccolo anello, le regioni un cerchio, le figure le loro linee. Ogni gruppo ha il proprio colore di etichetta. Il disegno segue lo zoom e lo spostamento. Punta un marcatore, o toccalo su uno schermo tattile, per leggere gruppo, punteggio e valori. Con la tastiera, Tab va a un marcatore; da lì Sinistra e Destra scorrono tutti i marcatori in orizzontale, Su e Giù dall'alto in basso, e Inizio e Fine vanno al primo e all'ultimo. Le frecce tornano a scorrere le foto quando lasci i marcatori. Quando due etichette si sovrapporrebbero, viene scritta solo quella con il punteggio più alto; l'altra compare quando punti il suo marcatore o lo raggiungi con le frecce. Le annotazioni create per un'immagine di proporzioni diverse non vengono disegnate, e il pannello dei dettagli lo segnala.
- **Filtri.** Finché le annotazioni sono visibili, il pannello dei dettagli ha un blocco per plugin: una casella per gruppo, un cursore per il punteggio minimo da mostrare e un cursore per ogni valore offerto dal plugin (per esempio la magnitudine più debole). Un elemento senza quel valore resta visibile. **Mostra punteggi** aggiunge il punteggio a ogni etichetta. **Mostra membri** mostra anche le parti di una figura, come le stelle di una costellazione, che sono nascoste mentre la figura stessa è visibile.
- **Valori predefiniti.** Ogni plugin imposta i valori iniziali. Le tue modifiche si applicano subito e questo browser le ricorda per plugin. Il pulsante di ripristino cancella anche ciò che questo browser ha salvato e torna ai valori del plugin.

Come un plugin salva le annotazioni: [plugins/examples/README.md](../../plugins/examples/README.md#photo-annotations).

## Avvio scansione

Avvia una scansione dal browser. Il pulsante Scansione compare quando **entrambe** le condizioni valgono:

- `viewer.features.show_scan_button` è `true` (viene fornito **`false`**).
- Hai accesso alla scansione: il ruolo `superadmin` in modalità multiutente, o una sessione di modifica su un'installazione a utente singolo con `viewer.edition_password` non vuota.

Su un'installazione aperta a utente singolo (`viewer.edition_password` vuota, il valore predefinito), nessuno può avviare scansioni dal browser. Eccezione: con `viewer.trusted_local_editing`, una sessione del browser locale fidata, o un assistente locale con un token di modifica completa, può avviare una scansione senza `show_scan_button` né password di modifica.

La galleria vuota offre **Scansiona le foto per iniziare**. Quando questa pagina non può avviare una scansione, un'installazione a utente singolo mostra invece il comando da eseguire, per Docker e per un'installazione senza, e un pulsante per sbloccare la modifica se è l'unica cosa che manca. **Scansiona nuove foto** è disponibile anche nell’area di navigazione globale a ogni larghezza. Entrambi aprono l’avvio scansione. Una galleria vuota aperta mentre è in corso una scansione avviata dal visualizzatore (da un'altra scheda, o dalla barra dei menu dell'app macOS) lo apre da sola e mostra quella scansione (una scansione lanciata con `facet.py` in un terminale non viene mostrata):

- Scegli una cartella dall'elenco (prima il nome, sotto il percorso completo) e avvia la scansione. Se è configurata una sola cartella, è già selezionata.
- Durante la scansione, la finestra mostra le sue tre fasi (**Ricerca**, **Analisi**, **Organizzazione**), che cosa sta facendo il passaggio corrente in parole semplici («Ricerca del soggetto principale»), quante foto contiene la scansione e quante sono pronte, e quanto manca all'incirca alla fine dell'analisi (la fase Organizzazione non ha una stima). Sopra i passaggi, le foto che la scansione ha aggiunto alla libreria riempiono un piccolo riquadro man mano che arrivano, a partire dalle più recenti, così una lunga prima scansione mostra la tua libreria che prende forma (una nuova scansione di foto già presenti lo lascia vuoto); il riquadro si fa da parte mentre il registro tecnico è aperto e resta fermo quando il sistema chiede di ridurre il movimento. Le righe di output grezze sono ripiegate sotto **Registro tecnico**, che tiene in vista la riga più recente e si apre da solo quando una scansione fallisce.
- **Continua in background** chiude la finestra senza fermare la scansione; **Interrompi scansione** la ferma.
- La galleria si aggiorna al termine della scansione, e un messaggio indica quante nuove foto sono state aggiunte.
- La scansione esegue `facet.py` in background; una scansione alla volta.
- L'elenco delle directory combina le `directories` di ogni utente, le directory condivise, i target di `path_mapping` e `viewer.scan_directories`. Imposta `viewer.scan_directories` (per es. `/data/photos`) così le installazioni a utente singolo e Docker hanno una destinazione.

Non serve alcuna GPU — vedi [Quale profilo si adatta al mio hardware?](INSTALLATION.md#quale-profilo-si-adatta-al-mio-hardware) e [Nessuna scheda grafica](INSTALLATION.md#nessuna-scheda-grafica). La scansione gira sulla macchina della galleria, quindi è più veloce se quella macchina ha una GPU.

Per rivalutare foto esistenti senza scansionare nuovi file, usa `POST /api/scan/recompute` (solo modifica) — vedi [Priorità delle categorie e contesti di punteggio](#priorità-delle-categorie-e-contesti-di-punteggio).

## Ricerca semantica

Digita una query come "sunset over mountains" e ottieni le foto corrispondenti. Il ranking somma la somiglianza degli embedding CLIP/SigLIP e la corrispondenza testuale FTS5 BM25 (didascalie, tag, nome del file, fotocamera e obiettivo). La migliore corrispondenza testuale vale una quantità fissa di somiglianza, stabilita per ogni modello: una foto che mostra molto chiaramente il soggetto può quindi venire prima di una che ha solo la parola nel nome del file. Se una parola della ricerca somiglia a un nome di file, a un modello di fotocamera o di obiettivo o a una data (`IMG_0412`, `85mm`, `2024`), tutte le corrispondenze testuali vengono prima di quelle visive. Un tag manuale esatto viene sempre per primo.

- **Requisiti.** Le foto devono avere dati `clip_embedding` memorizzati (calcolati durante la valutazione). Esegui `database.py --rebuild-fts` per abilitare la parte testuale di didascalie/tag.
- **Modello.** Usa il modello di embedding del profilo VRAM attivo (SigLIP 2 per 12gb/16gb/24gb, CLIP ViT-L-14 per legacy/8gb), o quello tra `models.clip`/`clip_legacy` che corrisponde agli embedding memorizzati (vedi [CONFIGURATION.md](CONFIGURATION.md)).
- **Velocità.** Installare sqlite-vec accelera la ricerca; altrimenti Facet mantiene una matrice in memoria. La prima query su una libreria grande può richiedere alcuni secondi.
- **Soglia.** La soglia di corrispondenza è per impostazione predefinita `models.clip.search_threshold_percent` (`5%`) o `models.clip_legacy.search_threshold_percent` (15%), separata da `tag_threshold_percent`. Il cursore della galleria copre 0–50%; `search_threshold_default` di `/api/config` ne imposta l'inizio. Anche `0%` rifiuta la somiglianza negativa. Il 5% predefinito di SigLIP favorisce il richiamo — vedi `clip.search_threshold_percent` in [CONFIGURATION.md](CONFIGURATION.md).
- **Solo testo.** `scope=text` limita la query alle corrispondenze FTS5 letterali nel testo OCR/delle didascalie.
- **Funziona con ogni filtro della galleria**, compresi gli interruttori di nascondimento. Con i valori predefiniti, i membri nascosti di raffiche, duplicati, bracket e panorami, gli occhi chiusi e gli scarti restano nascosti.
- **Nessun limite ai risultati.** La galleria impagina i risultati e mostra il totale reale.
- **Ordinamento per pertinenza.** Con una query attiva, l'ordinamento predefinito è **Pertinenza** (migliore corrispondenza per prima). Cancellare la query ripristina l'ordinamento predefinito.
- **Selezione.** Seleziona tutto copre solo le foto caricate; l'ambito dell'intera vista qui non è disponibile.
- Controllato da `viewer.features.show_semantic_search` (predefinito: `true`).

I risultati riportano `similarity` (il punteggio di ordinamento: ordina un solo elenco di risultati, può superare 1 e non è confrontabile tra ricerche o modelli) e `embedding_similarity` (la vicinanza dell'immagine alla ricerca da 0 a 1, cioè il coseno grezzo verificato rispetto alla soglia; assente nelle corrispondenze solo testo). I parametri della galleria `semantic_q`, `semantic_threshold` e `sort=relevance` sono documentati in [API.md](../API.md).

## Album

Organizza le foto in album con nome su `/albums`. Controllato da `viewer.features.show_albums` (predefinito: `true`).

Se il caricamento degli album o della selezione cliente fallisce, appaiono un errore e Riprova; una lista vuota e un filtro senza risultati sono distinti. Gli errori di creazione, modifica o eliminazione sono segnalati senza eliminare i dati inseriti.

### Album manuali

Crea album e aggiungi foto dalla galleria con la selezione multipla. Gli album supportano:
- Nome e descrizione
- Foto di copertina personalizzata
- Ordinamento personalizzato
- Sfoglia il contenuto dell'album su `/album/:albumId`

I menu degli album in Scene e Selezione elencano tutti i tuoi album manuali, dal più recentemente aggiornato. Gli album smart restano fuori da questi menu.

### Album intelligenti

Salva una combinazione di filtri (fotocamera, tag, persona, date, soglie di punteggio…) come album intelligente. Si aggiorna man mano che nuove foto corrispondono. I filtri sono memorizzati come JSON in `smart_filter_json`.

Filtrare un album aperto cambia solo la vista di lavoro. La sezione delle regole distingue i membri scelti manualmente, i criteri intelligenti salvati e i perfezionamenti temporanei. Anteprima e Salva aggiornano esplicitamente le regole intelligenti supportate; Reimposta ripristina le regole salvate senza cambiare l’appartenenza. I criteri non supportati vengono rifiutati anziché omessi senza avviso. Salva controlla prima le regole attuali sul server, ma non esegue un confronto e aggiornamento atomico sul server. I visualizzatori in sola lettura possono filtrare e reimpostare la vista senza salvare le regole.

### Contesto di punteggio

Un album può portare un contesto di punteggio che decide quale categoria vince per le sue foto, indipendentemente dalla priorità globale — vedi [Contesti di punteggio](CONFIGURATION.md#contesti-di-punteggio). Impostalo dalla finestra dell'album (modalità di modifica).

- Impostarlo applica il contesto ai membri **attuali** dell'album. Una foto con una sovrascrittura manuale propria viene lasciata com'è.
- I membri di un album intelligente provengono dal suo filtro salvato, ignorando gli interruttori di nascondimento della galleria, quindi il conteggio può superare ciò che la vista dell'album mostra.
- Le foto aggiunte in seguito a un album manuale ereditano il contesto. Le nuove corrispondenze di un album intelligente no; imposta di nuovo il contesto.
- **Rimuovi contesto** (non è lo stesso che scegliere `default`) rimuove l'applicazione. Una foto ancora in un altro album con un contesto riceve invece quel contesto.
- Facet può suggerire un contesto dal momento narrativo dominante dell'album (tramite `suggest_from_moments` di ogni contesto). Non scrive nulla finché non confermi.
- Esegui un ricalcolo (`POST /api/scan/recompute`) perché il nuovo contesto cambi le categorie memorizzate. Chiudere la finestra di dialogo interrompe i controlli di avanzamento, non il ricalcolo in corso sul server.

Endpoint e conteggi delle risposte: [API.md](../API.md#albums).

### Esportazione portfolio

Trasforma un album manuale in una galleria HTML statica autonoma. Con `viewer.features.show_portfolio_export` attivo (predefinito `true`) e la modifica sbloccata, ogni scheda di album manuale ha **Esporta portfolio**. Scegli un titolo, la cartella di destinazione e se includere le didascalie.

- L'output contiene `index.html` (una griglia di miniature con lightbox incorporato, senza riferimenti esterni o a CDN, funziona offline), una cartella `assets/` di JPEG con nomi sequenziali (nessun percorso della libreria rivelato) e un `manifest.json`.
- Ogni foto usa l'originale, ridimensionato a `portfolio.max_edge`, o la miniatura memorizzata da 640px se l'originale non è raggiungibile.
- La cartella di destinazione deve essere nell'elenco consentito delle esportazioni (`viewer.export.allowed_target_dirs` più le directory di scansione, vedi [Configurazione — Destinazioni di esportazione e scarto](CONFIGURATION.md#destinazioni-di-esportazione-e-scarto)).
- Gli album oltre `portfolio.max_photos` (predefinito 500) vengono rifiutati.
- Riesportare riscrive solo i file propri dell'esportazione.

Vedi [Configurazione dell'esportazione portfolio](CONFIGURATION.md#esportazione-portfolio). Endpoint: `POST /api/albums/{album_id}/export-portfolio`.

### Condivisione foto

Condividi gli album tramite link con token. Visualizzare un album condiviso non richiede il login. Se il browser non consente di copiare il link, la finestra di dialogo segnala il problema e lascia il link visibile per copiarlo manualmente.

| Azione | Come |
|--------|--------|
| **Condividi** | Apri l'album, clicca il pulsante "Condividi" per generare un link condivisibile |
| **Revoca** | Clicca "Annulla condivisione" per invalidare il token di condivisione |
| **Visualizza** | I destinatari aprono il link per sfogliare l'album condiviso su `/shared/album/:id` |

### Revisione del cliente

Lascia che un cliente scelga i preferiti da una consegna. Con `viewer.features.show_proofing` attivo (predefinito `false`), un link di condivisione può funzionare in **modalità revisione**: il cliente lo apre, inserisce un PIN se impostato (`viewer.proofing.pin`), poi mette un **cuore** alle foto e lascia **commenti**.

- Se il browser blocca l'archiviazione locale, i clienti possono comunque scegliere le foto e lasciare commenti. Dopo aver ricaricato la pagina potrebbero dover inserire di nuovo il proprio nome.
- Le scelte del cliente sono memorizzate a parte (`album_client_picks`) e non toccano mai i tuoi preferiti o le valutazioni, né addestrano il ranker.
- Leggi le scelte da una finestra `[Edition]` sulla scheda dell'album.
- Le sessioni durano `viewer.proofing.session_minutes` (predefinito 24h) e terminano quando l'album non è più condiviso o la revisione viene disattivata.

Vedi [Configurazione — Revisione del cliente](CONFIGURATION.md#revisione-del-cliente).

## Critica IA

Spiega il punteggio di una foto come punti di forza, debolezze e suggerimenti. Controllato da `viewer.features.show_critique` (predefinito: `true`).

### Critica basata su regole

Disponibile su ogni profilo VRAM. Facet ricalcola il punteggio dalle metriche memorizzate della foto e dalla configurazione corrente, e mostra il calcolo.

- La **categoria** è quella che la formula corrente assegna (rispettando una sovrascrittura di categoria e il contesto di punteggio). Può differire dalla categoria memorizzata fino al successivo `--recompute-average`.
- Le **righe di scomposizione** mostrano ogni input 0–10 che lo scorer pesa (più alto è meglio, quindi rumore e gamma dinamica si leggono come qualità), con peso e contributo.
- Gli **adeguamenti netti e l'arrotondamento** (bonus, moltiplicatore degli occhi chiusi, clipping, penalità per rumore e sovrasaturazione, limitazione) riconciliano le righe con il totale del **Calcolo attuale**, mostrato accanto al **Punteggio salvato**.
- Le **condizioni rilevate** elencano gli occhi chiusi e una dominante del tono della pelle.
- Nitidezza, colore e nitidezza degli occhi usano lo snapshot dei percentili dell'ultimo `--recompute-average`. Una libreria solo scansionata usa i valori della scansione.
- Le **righe indicative**, mostrate solo se calcolate: forma e armonia cromatica (simmetria, equilibrio, entropia dell'orientamento dei bordi, complessità frattale, armonia cromatica di Matsuda; `--recompute-form`), chip degli attributi di distorsione (sfocatura da movimento, dominante di colore, eccessiva nitidezza…; `--recompute-distortions`) e una nota sul tono della pelle per i ritratti (`--recompute-skin-tone`). Spiegano la foto ma non cambiano l'aggregato.

Se il calcolo non è disponibile, viene mostrato solo il punteggio salvato, con il rimedio:

| Motivo | Rimedio |
|--------|--------|
| Schema obsoleto | `python database.py` |
| Snapshot di normalizzazione non disponibile | Riprova, poi `python facet.py --recompute-average` |
| Metriche memorizzate non valide | Riscansiona con `--force` |

La finestra distingue anche una foto *non ancora valutata* da una il cui *punteggio salvato è inutilizzabile*.

### Critica VLM `[GPU]` `[12gb/16gb/24gb]`

Usa il VLM configurato (Qwen3.5-2B o Qwen3.5-4B) per una critica sensibile al contesto. Richiede il profilo 12gb, 16gb o 24gb, `viewer.features.show_vlm_critique` impostato su `true` (il valore predefinito) e una sessione di modifica per generarla. Senza modifica, viene mostrata solo una critica in cache e `vlm_available` è `false`. La finestra genera tramite `POST /api/critique/vlm` (solo modifica; le richieste simultanee per una stessa foto condividono una sola generazione); `GET /api/critique` legge soltanto la cache e non genera, non traduce e non scrive mai.

- Il prompt (`critique.vlm`) include la scomposizione del punteggio, i punteggi salvati e ricalcolati, le condizioni rilevate e l'EXIF.
- La risposta si legge come **Osservazione / Valutazione / Suggerimenti**. Viene messa in cache per foto (`photos.vlm_critique`). Aprire la spiegazione legge soltanto il testo in cache; una sessione di modifica lo genera con **Genera commento IA**, traduce una critica salvata nella lingua di destinazione con **Traduci commento IA salvato** (poi salvata e servita così com'è), e **Rigenera** la ricalcola. Senza una sessione di modifica vedi il testo non tradotto, a meno che non esista già una traduzione salvata.
- Funziona sulla miniatura memorizzata, quindi i file RAW vanno bene.

**Overlay visivo "perché questo punteggio".** Con `viewer.features.show_saliency_overlay` attivo (predefinito `true`), la finestra della critica ha **Mostra overlay**. Disegna la mappa di salienza BiRefNet come mappa di calore (`GET /api/saliency_overlay`), più i riquadri dei volti e i segnalini degli occhi dai punti di riferimento memorizzati (`GET /api/photo/face_markers`). I riquadri sono verdi per occhi aperti, ambra per occhi chiusi. La mappa di calore ha la risoluzione della miniatura, quindi è approssimativa. L'interruttore si nasconde sui profili che non possono produrre una maschera di salienza.

## Didascalie IA `[GPU]` `[12gb/16gb/24gb]` `[Edition]`

Ottieni una didascalia in linguaggio naturale per qualsiasi foto. Una sessione di modifica la genera alla prima richiesta; poi viene messa in cache nella colonna `caption`. Modifica le didascalie nel dettaglio foto (modalità di modifica). Un'installazione aperta in sola lettura non ne genera mai. `POST /api/caption` la genera (e la traduce); `GET /api/caption` restituisce solo la didascalia o la traduzione salvata e non genera, non traduce e non scrive mai.

Generazione e traduzione di gruppo dalla CLI:

```bash
python facet.py --generate-captions      # Genera didascalie per tutte le foto senza didascalia
python facet.py --translate-captions     # Traduce le didascalie nella lingua di destinazione configurata
```

La traduzione usa MarianMT su CPU (non serve la GPU). Imposta la lingua con `translation.target_language` (predefinito: `"fr"`). Supportate: francese, tedesco, spagnolo, italiano.

Controllato da `viewer.features.show_captions` (predefinito: `true`). Senza il profilo 12gb/16gb/24gb o un `vlm_backend` remoto, il pulsante Genera didascalia è nascosto e le critiche restano basate su regole.

## Ricordi ("In questo giorno")

Guarda le foto scattate nella data di oggi negli anni passati. Ricordi apre una presentazione a schermo intero in ordine casuale.

Controllato da `viewer.features.show_memories` (predefinito: `true`).

## Flussi di lavoro comuni

- **Selezionare una vacanza** — apri Capsule e trova la capsula `journey` del viaggio. Ogni capsula può essere salvata come album.
- **Eseguire una revisione giorno per giorno** — apri Cronologia e scendi in anni → mesi → giorni. Clicca un giorno per aprire la galleria filtrata su di esso.
- **Mostrare ciò che è nascosto** — la galleria nasconde per impostazione predefinita occhi chiusi, raffiche e duplicati non capofila. Quando qualcosa è nascosto, in basso a destra compare un avviso "N photos hidden by current filters · Show all".
- **Torna ai tuoi filtri** — l'icona delle foto nell'intestazione riporta alla galleria con i filtri, l'ordinamento e la posizione che avevi lasciato. Toccala due volte, o reimposta i filtri, per ripartire dai valori predefiniti.

## Vista cronologia

Sfoglia in ordine cronologico: gli anni scendono ai mesi, poi a un calendario dei giorni che occupa la larghezza e l’altezza disponibili sotto la barra degli strumenti. Ogni tessera mostra il numero di foto e una foto di copertina. Clicca un giorno per aprire la galleria filtrata su quella data; ordina lì.

I cinque interruttori di nascondimento della galleria (`hide_blinks`, `hide_bursts`, `hide_duplicates`, `hide_brackets`, `hide_panoramas`) si applicano, con `viewer.defaults` come valori iniziali, quindi i conteggi delle tessere corrispondono a ciò che mostra la galleria. Quando qualcosa è nascosto, nella barra degli strumenti compare un pulsante `visibility_off` ("Some photos are hidden by your filters"); cliccalo per cancellarli tutti e cinque. Con una [cartella](#filtro-per-cartella) aperta nella galleria, conteggi e foto sono quelli di quella cartella.

**Barra degli strumenti.** La barra sotto la navigazione contiene, da sinistra: il percorso di navigazione e il conteggio delle foto dell’ambito corrente, l’interruttore **Foto** / **Calendario**, **Vai al mese** e il verso dell’ordinamento (vista Foto), **Date** per un intervallo di date di scatto, l’interruttore della densità per data e, quando è impostato un intervallo, il suo chip. Sugli schermi piccoli la riga in alto mantiene il percorso, il conteggio e il chip dell’intervallo; gli altri controlli passano in una barra in fondo allo schermo: Vai al mese, la direzione di ordinamento, **Date** (segnato da un punto finché è impostato un intervallo), la densità delle date e il selettore **Foto** / **Calendario**. La scelta tra **Foto** e **Calendario** viene ricordata per browser.

**Densità per data.** Una striscia di barre sopra le foto le conta per anno, mese o giorno dell’ambito corrente. Fai clic su una barra per esplorarla. Per filtrare le date di scatto su un intervallo, trascina su più barre, oppure fai Maiusc+clic prima sulla prima barra e poi sull’ultima; con la tastiera le frecce sinistra e destra si spostano tra le barre, Maiusc più una freccia estende un intervallo, Invio lo applica ed Esc lo annulla. All’interno di un anno o di un mese, **Periodo** alterna i mesi (i giorni, dentro un mese) e le settimane ISO; il pulsante `show_chart` passa a una scala logaritmica. Il pulsante `bar_chart` nella barra degli strumenti nasconde la striscia, ricordato per browser. Sotto i 1024 px di larghezza i controlli della striscia stanno sopra le barre, e le barre si dividono la larghezza invece di scorrere, con un’etichetta ogni poche barre. Su uno schermo touch, scorri il dito lungo le barre per leggere ogni conteggio sopra di esse e sollevalo per esplorare la barra sotto il dito, oppure sollevalo fuori dalle barre per annullare; tieni premuto, poi scorri, per selezionare un intervallo, applicato quando sollevi il dito.

**Giorni.** Ogni giorno è una scheda con al massimo otto anteprime. Da 1280 px di larghezza i giorni stanno due affiancati, tre da 1536 px; un giorno con più di quattro anteprime occupa tutta la larghezza.

Apri `/timeline`. Controllato da `viewer.features.show_timeline` (predefinito: `true`).

## Vista mappa

Guarda le foto su una mappa Leaflet interattiva, raggruppate per livello di zoom, dalle loro coordinate GPS EXIF. Con una [cartella](#filtro-per-cartella) aperta nella galleria, la mappa mostra solo le sue foto.

### Configurazione

Estrai le coordinate GPS dalle foto esistenti:

```bash
python facet.py --extract-gps    # Estrae lat/lng GPS dall'EXIF nel database
```

Le nuove foto ottengono le coordinate durante la valutazione.

Apri `/map`. Controllato da `viewer.features.show_map` (predefinito: `true`). Lo sfondo predefinito di OpenStreetMap richiede una connessione a Internet, anche nell'app installata; una fonte propria dello stesso origine no. Con `viewer.map_tile_url` configurato, un pulsante **Sorgente della mappa** sulla mappa alterna tra OpenStreetMap e le tue tile auto-ospitate (la scelta è memorizzata per browser, e lo stesso interruttore compare sopra la mappa della finestra di posizione). OpenStreetMap traccia esattamente le coordinate WGS-84 che il GPS EXIF porta — cosa che conta nella Cina continentale, dove le basi commerciali spostano i segnaposto del datum GCJ-02. In modalità scura le tessere sono mostrate invertite, in linea con il tema.

### Luoghi salvati e GPS manuale

**Trovare foto senza posizione.** Nei filtri, apri **Posizione** e attiva **Senza geolocalizzazione**. Può essere salvato in un album intelligente. Si disattiva quando avvii una ricerca semantica/di simili o scegli un raggio sulla mappa.

**Impostare la posizione di una foto.** In modalità di modifica, apri **Aggiungi posizione** o **Modifica posizione** su una foto. Cerca tra i **Luoghi salvati**, scegli una **Posizione recente**, posiziona un segnaposto o digita le coordinate. **Salva** la applica.

**Impostarne molte insieme.** Seleziona le foto e scegli **Imposta posizione** (barra di selezione, azioni mobili o menu contestuale).

- **Solo foto senza posizione** è attivo per impostazione predefinita; disattivalo per sostituire le posizioni esistenti.
- **Anteprima delle modifiche di posizione** mostra quante cambieranno o verranno saltate. Se nel frattempo cambia qualcosa, ripeti l'anteprima.
- Fino a 1000 foto visibili per lotto, comprese le selezioni dell'intera vista.

**Luoghi salvati.** Scegli un punto e usa **Salva questo luogo** con un nome (per es. "Work"), oppure aggiungi ai segnalibri il punto di una foto geolocalizzata. Rinomina o elimina dall'elenco; ciò non sposta le foto già assegnate. Ogni editor ha un elenco privato: fino a 100 luoghi salvati e 20 punti recenti.

**Le posizioni manuali restano.** Una posizione impostata nella galleria sopravvive a nuove scansioni e a una nuova estrazione EXIF, anche una cancellata. **Usa la posizione del file** elimina la sovrascrittura e rilegge il GPS del file (o lo cancella se il file non ne ha).

**Scrittura nei file.** Salvare non scrive mai il file immagine. Un'esportazione esplicita dei metadati scrive le posizioni manuali (e le cancellazioni esplicite) nel sidecar XMP: nella galleria o con `--export-sidecars`. L'incorporamento (**Scrivi metadati nel file**, o `--embed-originals`) scrive anche il GPS EXIF negli originali supportati. Vedi [INTEROP](INTEROP.md).

### Ricerca online di luoghi

Usa **Indirizzo o attività → Cerca online** per cercare un luogo con Photon (dati OpenStreetMap, © OpenStreetMap contributors). La query viene inviata solo quando clicchi **Cerca online** o premi Invio. Scegli un risultato per vederne l'anteprima, poi **Salva**. I luoghi salvati e le coordinate funzionano offline.

- `viewer.place_search_url` (predefinito `https://photon.komoot.io/api`) indica il provider. Usa un Photon self-hosted, o `""` per disattivare la ricerca.
- La demo pubblica non offre garanzie di disponibilità. Usa un solo worker della galleria con essa, poiché ogni worker ha il proprio limite di frequenza.
- Le query richiedono 3–200 punti di codice Unicode e restituiscono fino a cinque risultati entro cinque secondi, in una risposta di al massimo 64 KiB. Le etichette dei risultati sono limitate a 600 caratteri Unicode.
- Una cache per processo contiene 128 ricerche per 15 minuti. In modalità multiutente ogni account vede solo le proprie voci, ma la capacità di 128 voci e il limite del provider sono condivisi dall'intero processo.
- Facet attende almeno un secondo tra le chiamate al provider e non ne invia mai due insieme.
- Facet non registra le query. Configura il tuo reverse proxy perché non registri le stringhe di query.

### Link e coordinate di Google Maps

La finestra della posizione (una foto, o **Imposta posizione** per una selezione o un'intera vista album) accetta anche punti da Google Maps. Nulla viene salvato finché non clicchi **Salva** (o non visualizzi l'anteprima e applichi un lotto), come per ogni altro punto.

- **Scegli su Google Maps** apre Google Maps in una nuova scheda sul segnaposto attuale, altrimenti sulla prima foto geolocalizzata della selezione, altrimenti al centro della mappa. Trova lì il punto e copialo.
- **Apri in OpenStreetMap** apre openstreetmap.org sullo stesso punto, con un segnaposto sulle coordinate — la base cartografica più completa nella Cina continentale, tracciata sullo stesso WGS-84 delle coordinate GPS.
- **Link di Google Maps o coordinate**: incolla, poi premi Invio o clicca **Vai al punto**. Il segnaposto si sposta sul punto per la verifica. Formati accettati:
  - la coppia che Google copia con il clic destro sulla mappa, ad es. `32.6064, -116.3239` (va bene anche uno spazio al posto della virgola);
  - gradi, minuti, secondi come `32°36'23.0"N 116°19'26.0"W`;
  - un URL completo di Google Maps. Il segnaposto inserito (`!3d…!4d…`) prevale su un valore `q=`, `query=`, `ll=` o `center=`, che prevale sul centro della vista `@lat,lon`;
  - un link breve (`maps.app.goo.gl/…`, `goo.gl/maps/…`). Il browser non può aprirli, quindi la galleria segue il reindirizzamento (`POST /api/geo/resolve_maps_link`, solo in modalità modifica).
- La risoluzione dei link brevi contatta solo `maps.app.goo.gl`, `goo.gl`, `maps.google.com`, `www.google.com` e `google.com` via HTTPS, solo su indirizzi pubblici, con al massimo 5 reindirizzamenti in 5 secondi, senza mai leggere il corpo di una pagina. Qualsiasi altro host viene rifiutato senza richiesta. I link non vengono registrati.
- Facet non usa API Google, chiavi API né tile di Google: i termini di Google non consentono le sue tile in un'altra mappa, quindi la mappa della finestra non è mai quella di Google — resta OpenStreetMap o mostra le tile auto-ospitate dell'operatore quando `viewer.map_tile_url` è configurato.

## Capsule

Presentazioni a tema raggruppate per tema, luogo, persone e tempo. Apri `/capsules` e clicca una capsula per riprodurla.

### Tipi di capsula

Facet genera capsule dalla tua libreria:

- **Viaggio** — viaggi rilevati tramite clustering GPS, con nomi di destinazione da geocodifica inversa ("Journey to Rome — March 2025")
- **Momenti con [Persona]** — le migliori foto di ogni persona riconosciuta
- **Tavolozza stagionale** — foto raggruppate per stagione + anno
- **Collezione d'oro** — il top 1% per punteggio aggregato
- **Storia di colori** — gruppi visivamente simili tramite clustering di embedding CLIP
- **Questa settimana, anni fa** — "In questo giorno" esteso alla settimana di calendario, da lunedì a domenica
- **Luogo** — cluster di foto geolocalizzate con nomi di luogo
- **Preferiti** — foto preferite raggruppate per anno e stagione
- **Basate su dimensione** — per fotocamera, obiettivo, categoria, modello compositivo, intervallo di lunghezza focale, ora del giorno, valutazione a stelle e combinazioni

Le foto che hai scartato non compaiono mai in una capsula: né come copertina, né nella presentazione, né in un album salvato da essa. In modalità multiutente contano gli scarti di ciascun utente.

### Presentazione

Clicca una scheda di capsula per avviare una presentazione:
- **Transizioni a tema** — scorrimento (viaggi), zoom (ritratti), kenburns (oro/stagionali), dissolvenza incrociata (predefinita)
- **Concatenamento automatico** — quando una capsula finisce, una scheda mostra l'anteprima della successiva
- **Mescola e riprendi** — le foto sono mescolate; la tua posizione è mantenuta per capsula
- **Raggruppamento adattivo** — le foto verticali sono mostrate affiancate per adattarsi allo schermo
- **Salva come album** — conserva qualsiasi capsula come album: una finestra di dialogo chiede il nome, già compilato con il titolo mostrato
- **Comandi** — Spazio mette in pausa e riprende, ← → vanno indietro e avanti, F attiva o disattiva lo schermo intero ed Esc chiude. Muovi il puntatore per mostrare la barra inferiore: il suo cursore imposta da 1 a 15 secondi per foto (una diapositiva di ritratti affiancati dura altrettanto per ogni foto). Il browser ricorda la durata per ogni presentazione, comprese quelle della galleria e degli album condivisi.

### Aggiornamento

Le capsule vengono ricostruite secondo una pianificazione (predefinito: una volta a settimana, 168 ore, con cambio il lunedì) e all'avvio del visualizzatore. **Rigenera** nell'intestazione le aggiorna subito. Riapri una capsula per riprodurre la selezione aggiornata di foto. Le foto cestinate, spostate o segnate come mancanti non riempiono mai una capsula. Tra due ricostruzioni, conteggi e copertine dell’elenco seguono ciò che si può ancora aprire, e una capsula rimasta con meno foto del necessario non viene elencata.

### Geocodifica inversa

Le capsule di luogo e di viaggio mostrano i nomi dei luoghi (per es. "Paris, France") usando il pacchetto offline `reverse_geocoder`. Nessuna chiamata API; i risultati sono messi in cache nel database.

Installa: `pip install reverse_geocoder`

### Configurazione

Vedi [Configurazione — Capsule](CONFIGURATION.md#capsules) per tutte le impostazioni.

## Vista cartelle

Sfoglia per directory su `/folders`.

- Le briciole di pane risalgono l'albero.
- Ogni cartella mostra come copertina la sua foto con il punteggio più alto.
- Clicca una cartella per aprirla, o una foto per aprirla nella galleria.
- Ogni scheda di cartella ha un'azione di filtro che apre la galleria limitata a quella cartella.
- In modalità multiutente vedi solo le tue directory.

### Filtro per cartella

La sezione **Cartella** della barra laterale dei filtri ha **Scegli cartella…**, un selettore che percorre l'albero. Applicarlo limita la galleria a quella cartella **e alle sue sottocartelle**. Compare come chip, si combina con altri filtri, sopravvive a un ricaricamento (parametro URL `path_prefix`) e si salva negli album intelligenti.

Restringe la griglia delle foto, i conteggi per tipo e gli elenchi di fotocamere, obiettivi, tag, persone, schemi di composizione e colori della barra laterale, che mostrano quindi il contenuto della cartella. I numeri degli elenchi contano tutte le foto della cartella, prima delle opzioni per nascondere, come quelli della libreria; i conteggi per tipo seguono le opzioni per nascondere. Una persona viene proposta quando puoi vedere abbastanza sue foto in tutta la libreria (`min_photos_for_person`) e almeno una è nella cartella. Anche le pagine **Statistiche**, **Cronologia** e **Mappa** seguono la cartella: un chip la nomina e la sua croce mostra di nuovo tutta la libreria. La cartella torna dopo un ricaricamento o alla visita successiva della galleria; per lasciarla davvero, rimuovila lì. I cursori della barra laterale restano su tutta la libreria.

## Finestra filtro GPS

Filtra le foto per posizione con un selettore su mappa:

- Clicca il pulsante del filtro di posizione per aprire la mappa.
- Clicca o trascina per impostare un punto centrale.
- Regola il cursore del raggio.
- Le foto entro il raggio compaiono nella galleria.
- Richiede le coordinate GPS (esegui `--extract-gps` se le foto hanno dati GPS EXIF).

## Suggerimenti di unione

Trova gruppi di persone che potrebbero essere la stessa persona. Apri `/merge-suggestions` oppure passa dalla pagina Gestisci persone.

- **Cursore della soglia di somiglianza** — più basso mostra più suggerimenti, più alto meno
- **Unisci** — accetta un suggerimento
- **Unione di gruppo** — unisce più suggerimenti insieme
- I suggerimenti scartati non vengono più proposti
- CLI: `python facet.py --suggest-person-merges`

## Esportazione per editor

Scrivi valutazioni, preferiti e scarti nei sidecar XMP così darktable, Lightroom e altri editor li recepiscono. Richiede la modalità di modifica.

- **Dalla galleria** — seleziona le foto, poi apri **Azioni → Esporta**.
- **Da un album** — esporta l'intero album come sidecar, oppure copia/collega simbolicamente i suoi file in una cartella (stesso elenco consentito di [Scarta in cartella](#scarta-in-cartella)). Gli album usano la loro appartenenza memorizzata, album intelligenti compresi.
- **Scrivi metadati nel file** — nel dettaglio foto, incorpora valutazione e parole chiave nell'originale (JPEG/HEIC/TIFF/PNG/DNG tramite exiftool) oltre a scrivere il sidecar. I file RAW proprietari non vengono mai modificati. Controllato da `viewer.features.show_embed_metadata` (predefinito: `true`).
- **Lightroom** (modalità di modifica) — **Download Lightroom manifest** salva `facet_manifest.json` per la selezione della finestra, per il passo **Facet: Apply ratings and flags...** di `facet.lrplugin`. **Import Lightroom state…** legge `facet_lightroom_state.json` dal menu **Facet: Export Lightroom State to Facet...** del plug-in (vince Lightroom per valutazione e pick/scarto) e riporta i conteggi di corrispondenti/non corrispondenti/modificati. Non serve eseguire `--import-lightroom`. Vedi [Lightroom Classic](INTEROP.md#lightroom-classic).

**Anteprima prima della scrittura.** Scegli le opzioni e poi **Anteprima esportazione**. Espandi le voci dei file per controllare destinazioni e metadati, poi scegli **Conferma esportazione** per avviare il lavoro. L’anteprima non scrive alcun file. Se la risposta di conferma va persa, controlla la ricevuta nella finestra prima di avviare un’altra esportazione.

**Limiti e avanzamento.**

- Le esportazioni sono limitate a 10.000 foto, per selezioni, viste filtrate e album allo stesso modo. Un insieme più grande viene rifiutato prima che venga scritto qualcosa; restringi i filtri e riprova.
- Le esportazioni girano in background, con avanzamento e conteggi di scritti/invariati/saltati/errori. Un sidecar che contiene già tutto resta com'è e conta come invariato, con [un'eccezione](INTEROP.md#cosa-viene-trasferito); l'anteprima lo segna come **Aggiornato**. **Ferma dopo il file corrente** annulla tra un file e l'altro; i sidecar completati restano.
- Solo un lavoro sulla libreria alla volta. Mentre un'esportazione è in corso, scansioni, ricalcoli e riaddestramento automatico attendono o vengono rifiutati, e un'esportazione viene rifiutata mentre uno di essi è in corso.
- Chiudere la finestra smette di seguire l'avanzamento, non l'esportazione.
- Riapri Esporta per l'editor per vedere le tue 20 esportazioni più recenti. **Anteprima dei file incompleti** mostra un’anteprima dei file falliti, saltati e non elaborati. Controllala e scegli **Conferma esportazione** per avviare un nuovo lavoro. Un file interrotto a metà scrittura può essere riscritto.

## Download

Scarica le foto dal dettaglio foto o dalla barra di selezione. Il menu di download per foto elenca i tipi disponibili per quella foto, compresi i profili darktable configurati:

- **Originale** (`original`) — il file così com'è (JPG/HEIF), o un RAW convertito in JPEG con lo stesso rendering mostrato dalla galleria. Un fotogramma di un bracket viene quindi scaricato senza correzione dell'esposizione — vedi [CONFIGURATION.md](CONFIGURATION.md#i-fotogrammi-di-un-bracketing-vengono-renderizzati-senza-correzioni).
- **darktable** (`darktable`) — il RAW collegato convertito con un profilo darktable con nome. Ripiega sull'originale se non c'è un RAW collegato.
- **RAW** (`raw`) — il file RAW collegato così com'è. Non disponibile negli album condivisi.

Un nuovo file RAW associato può impiegare fino a cinque minuti per comparire in questo menu e nel selettore JPG | RAW della pagina della foto.

Il download di più foto selezionate — nella galleria o in un album condiviso — mostra una notifica con il conteggio in corso, una barra di avanzamento e **Annulla**, poi un messaggio quando l'ultimo file è salvato. Una foto non riuscita (errore di rendering darktable, file non più presente su disco) viene saltata e conteggiata, e le altre continuano a scaricarsi. Una connessione o una sessione persa, oppure tre errori consecutivi (un link di condivisione revocato, un server non raggiungibile), interrompono il download. Il messaggio finale attende che sparisca un'offerta di **Annulla** ancora visibile invece di sostituirla.

**Ritaglio social basato sulla salienza.** Con `viewer.features.show_social_export` attivo (predefinito `true`) e la modifica sbloccata, la barra di download del dettaglio foto ha un menu **Ritaglio social**. Elenca `social_export.presets` (quadrato 1:1, verticale 4:5, storia 9:16 per impostazione predefinita). Sceglierne uno scarica un JPEG a piena risoluzione ritagliato a quella proporzione e centrato sul soggetto. Il soggetto proviene dal riquadro del soggetto BiRefNet (`photos.subject_bbox`, da `--recompute-saliency`), altrimenti dai volti rilevati, altrimenti dal centro. Il tooltip del menu mostra quale è stato usato (`saliency` / `faces` / `center`).

Endpoint: [API.md — Download](../API.md#download).

## Selezione

La camera oscura mostra il file attivo e offre Conserva, Rifiuta e Conferma nella vista singola. Conserva e Rifiuta cambiano la bozza del gruppo; Conferma mantiene la conferma differita e Annulla. Frecce e scorciatoie zoom funzionano dopo il focus su un pulsante, senza intercettare campi o tasti modificati. I controlli su schermi stretti e con puntatori grossolani hanno bersagli di 44 pixel. Sul telefono, Schermo intero è in Ispeziona.

Annulla nel conto alla rovescia ha un bersaglio tattile e ripristina il focus. L’ingrandimento della lente è indicato.

Una bozza senza foto conservate disabilita Conferma sia nella griglia sia nella camera oscura; le scorciatoie spiegano cosa manca. Riaprire un gruppo in attesa mostra il conto alla rovescia e Annulla. Dopo l’ultima conferma, il focus torna al conto alla rovescia. Le viste strette a quattro riquadri usano intestazioni compatte e la regolazione della lente ha una riga propria sul telefono.

Durante il conto alla rovescia di conferma non si può modificare la selezione acquisita; Annulla riattiva la modifica. Senza foto conservate, Conferma è disabilitato e ne spiega il motivo. Rifiutare tutto il gruppo resta una conferma separata.

La pagina di selezione (`/culling`, modalità di modifica) raggruppa scatti quasi identici così conservi il migliore di ciascuno e rifiuti il resto. Scegli la/le foto da conservare in ogni gruppo; confermare rifiuta le altre. Una foto che hai già conservato (**Mantenuta**) parte conservata in ogni gruppo, quindi confermare non la rifiuta mai, a meno che tu non la deselezioni. Le conferme sono differite e si possono annullare (vedi [Annulla](#annulla)).

La **granularità** (il primo controllo della barra degli strumenti) sceglie come vengono raggruppate le foto:

- **Tutto** (predefinito) — raffiche e gruppi di simili uniti. I fotogrammi di un bracketing di esposizione o di un panorama non ne fanno mai parte (vedi **Serie da conservare intere**).
- **Raffiche** — foto scattate ravvicinate nel tempo.
- **Simili** — foto che si assomigliano a prescindere dal tempo, per somiglianza CLIP/SigLIP. Un cursore imposta il rigore (più basso trova somiglianze più ampie). Una scena più grande di `similarity_groups.max_group_size` viene divisa con una soglia più rigida invece di essere scartata, e una scheda che mostra meno foto di quante ne contiene il suo gruppo indica «N di M foto mostrate».
- **Quasi uguali** — un secondo sguardo ai quasi duplicati che le altre viste lasciano fuori. Facet valuta *coppie* di foto con tre segnali: quanto si somigliano (gli embedding d'immagine salvati), contenuto quasi identico (l'hash percettivo, che riconosce risalvataggi e ridimensionamenti) e quanto sono vicine nel tempo (con la stessa fotocamera). Legge anche le foto già riviste o dentro una raffica, così uno scatto nuovo simile a uno tenuto in precedenza lo incontra finalmente: quello tenuto prima parte come tenuto e la scheda dice «una tenuta in precedenza». Ogni scheda elenca le sue prove («96% simili · 10 s di distanza · stessa fotocamera»). Uno scatto di una serie di esposizioni o di un panorama non viene mai accoppiato (queste serie restano intere), e le coppie che condividono una raffica o con entrambe le foto già decise sono escluse; ogni foto compare in una sola coppia, prima la corrispondenza più forte. Niente è automatico: qui non ci sono selezione automatica, ordinamento o soglia, e confermare una coppia funziona come confermare un gruppo di simili.
- **Scene** — sequenze cronologiche per ora di scatto, ciascuna con l'intervallo di tempo e il momento narrativo principale in testa. Richiede `viewer.features.show_scenes`.
- **Bracketing di esposizione** — serie trovate da [`--detect-sequences`](COMMANDS.md), esposizione di base per prima, ogni fotogramma con il badge della sua compensazione (`-2 EV` … `+2 EV`).
- **Panorami** — panoramiche trovate da [`--detect-panoramas`](COMMANDS.md), in ordine di scatto, fotogramma centrale segnato.
- **Panorami HDR** — panoramiche con una dispersione di esposizione oltre `hdr_min_span_stops`. Una serie HDR su treppiede compare prima sotto **Bracketing di esposizione** e si sposta qui (come `hdr_panorama`) quando il passaggio dei panorami riconosce la panoramica. Se non la riconosce mai, resta un bracket.

**Serie da conservare intere.** Bracketing di esposizione, Panorami e Panorami HDR hanno feed propri. I loro fotogrammi non compaiono mai in Tutto, Raffiche, Simili o Scene, anche quando la serie è stata scattata nella stessa raffica di altre foto, e confermare uno di questi gruppi non conserva né rifiuta mai un fotogramma di una serie. Una foto rimasta sola in una tale raffica passa invece a **Simili**. Ogni fotogramma parte conservato e confermare non registra coppie di confronto. Il doppio clic ("conserva solo questa") lì non fa nulla. Questi feed ignorano gli interruttori `hide_*` della galleria e mostrano ogni fotogramma. Per eliminare le esposizioni laterali, usa il taglio dei bracket della selezione automatica (sotto).

Un gruppo che resta con meno di 2 fotogrammi dopo la rimozione delle foto già scartate esce dal feed. In **Raffiche**, il fotogramma rimasto passa invece a **Simili**, come l'unico fotogramma di una raffica compreso nell'album che stai selezionando.

**Ordinamento.** La **modalità di ordinamento** (più facili prima, più ridondanti, migliori, più recenti, richiedono confronti, **più vecchie prima**) sta accanto alla granularità, con un pulsante freccia che la inverte. Più vecchie prima ordina per ora di scatto anche le foto *dentro* ogni gruppo, utile per bracket e panoramiche.

Granularità, ordinamento e categoria persistono in `localStorage`. I controlli che non si applicano sono nascosti (nessun ordinamento o soglia in modalità scene; nessun pulsante di ambito senza album manuali). Sotto i 1024 px di larghezza la barra degli strumenti diventa una barra inferiore i cui controlli vanno a capo su altre righe, con **Conferma tutto** sull'ultima.

**Dimensione dei fotogrammi.** I fotogrammi si adattano alla larghezza disponibile. Un gruppo fino a quattro sta su una riga; un gruppo più grande si dispone in una griglia di fotogrammi larghi almeno 224 px. Sui telefoni i fotogrammi si impilano, uno per riga. Ogni fotogramma mostra l'intera foto, senza ritaglio.

**Cestina tutte le foto scartate (nel cestino del sistema).** Questo pulsante della barra degli strumenti mostra l'anteprima di ogni foto scartata visibile a te in tutta la libreria, fotogrammi nascosti compresi. Ignora album, data e filtri della galleria. **Applica** invia i file al cestino del sistema della macchina di Facet. A differenza di **Elimina**, righe della libreria e decisioni restano, per I miei gusti. Le foto cestinate vengono segnate **Nel cestino** ed escono dalla galleria e dalla camera oscura.

- L’anteprima funziona come quella di [Scarta in cartella](#scarta-in-cartella): **Annulla scarto** toglie una foto, e **Segna come sparite** nasconde le foto scartate il cui file manca già. **Rivedi tutti gli scarti nella galleria** apre la galleria su tutte le foto scartate, fotogrammi dei gruppi compresi.
- Richiede l'accesso di modifica, `viewer.cull.allow_trash` e il supporto al cestino.
- Limitato a 10.000 foto. Per averne di più, usa Mostra solo scartate nella galleria, restringi per data o album e usa Scarta in cartella → Cestina gli scartati a lotti. Disattiva i filtri che nascondono i gruppi per includere ogni fotogramma scartato.
- I file RAW e sidecar collegati sono opzionali.
- Se i file risolti, le opzioni o la destinazione sono cambiati dall'anteprima, Applica viene rifiutato; ripeti l'anteprima. Il controllo confronta nomi di file e impostazioni, non il contenuto dei file, e non blocca i file.
- Un errore del filesystem a metà lascia cestinati i file già completati; la finestra resta aperta per una nuova anteprima.
- Nei container, cestino e recupero dipendono dal filesystem del server.

> **Avviso:** su una libreria condivisa, Cestina tutte le foto scartate usa solo *i tuoi* rifiuti. Cestina i file condivisi anche se un altro utente li ha conservati, preferiti o valutati. Controlla l'anteprima.

**Selezione delimitata.** Restringi la camera oscura con parametri URL: `?group_by=scene` per le scene, `?album=<id>` per un album, `?from=&to=` per una finestra di ora di scatto (testo EXIF o date ISO come `2026-06-01`). Un banner mostra l'ambito con **Esci dalla scena**. Le raffiche che superano il bordo della finestra mostrano comunque tutti i loro fotogrammi.

**Intervallo di date.** Il pulsante **intervallo di date** (icona `date_range`) offre **Ultimi 7 giorni**, **Ultimi 30 giorni**, **Quest'anno**, **Anno scorso**, **Intervallo personalizzato...** e **Tutte le date**. Le date sono scritte come le scrive la lingua del visualizzatore (italiano `1 lug 2026`).

- Si combina con l'ambito dell'album. Le foto senza data di scatto escono da un intervallo con date.
- I preset si risolvono quando scelti, quindi un "Ultimi 7 giorni" nei segnalibri è una finestra fissa.
- L'intervallo vive solo nell'URL (`?from=2026-07-01&to=2026-07-31`), non in `localStorage`.
- Cambiarlo ricarica il feed: una conferma in sospeso viene eseguita, le selezioni non confermate e i salti vengono scartati.

**Riga I miei gusti.** Ogni conferma registra confronti `source='culling'` che addestrano il ranker personale. La finestra Aiuto (menu utente → Aiuto) mostra "My Taste · N comparisons" (`GET /api/ranker/status`) ed elenca le scorciatoie della selezione.

**Profili per genere.** Il selettore **Profilo** applica un preset di genere che imposta in un colpo solo rigore, budget di foto conservate, soglia di somiglianza e le soglie dei volti per occhi chiusi / espressione scarsa. Lo sport conserva solo la più nitida di una raffica, i matrimoni conservano più varianti con occhi aperti, concerti e fauna selvatica allentano le soglie sui volti. La scelta e il cursore del rigore persistono in `localStorage`. Cambiare a mano una manopola mostra "Custom". I preset stanno in [`cull_profiles`](CONFIGURATION.md#profili-di-scarto-per-genere) (`GET /api/culling/profiles`).

### Selezione automatica

Valutazioni, preferiti e decisioni di conservare o rifiutare esistenti sono preservati per impostazione predefinita. I client API e MCP possono impostare `decision_policy` su `replace` per rivalutarli.

**Selezione automatica** nella barra degli strumenti seleziona un intero ambito in un solo passaggio.

1. Scegli l'ambito: tutti i gruppi, o solo raffiche / simili / scene, facoltativamente un album o una finestra di date.
2. Imposta il **rigore** (più alto ne conserva meno per gruppo).
3. Anteprima. Ogni gruppo conserva la sua foto migliore più tutto ciò che rientra nel margine di rigore (almeno un minimo per gruppo), e rifiuta il resto.
4. Conferma. I rifiuti vengono registrati, le foto conservate sono segnate come **Conservate**, e I miei gusti impara da essi.

- L'anteprima è un'**esecuzione a vuoto**: non viene scritto nulla.
- Un album **Highlights** facoltativo raccoglie la migliore foto di ogni gruppo con punteggio di almeno `auto_cull.highlights_min`.
- Un badge "foto migliore in questo gruppo" segnala i gruppi in cui la selezione automatica conserverebbe un fotogramma diverso dal capofila attuale.
- Quando una head di ranking delle foto da conservare è addestrata e supera il suo vincolo di accuratezza, sceglie lei la foto da conservare (`keeper_prob`). Altrimenti lo fa l'euristica abituale.
- Il pulsante è nascosto nelle granularità da conservare intere. In un ambito misto, i bracket vengono decisi per primi.
- Si configura con il blocco [`auto_cull`](CONFIGURATION.md#auto-cull) (`POST /api/culling/auto`). Eseguila dal terminale con `python facet.py --auto-cull` — vedi [Selezione da terminale](COMMANDS.md#selezione-da-terminale).

**Il taglio dei bracketing ridondanti** (`trim_brackets`, disattivato per impostazione predefinita) è l'unico modo in cui la selezione automatica riduce una serie. Quando l'esposizione di base di un bracket non satura né le ombre né le alte luci, i fotogrammi laterali non aggiungono nulla, quindi si conserva solo il fotogramma di base. Le serie la cui saturazione di base non è mai stata misurata vengono lasciate stare.

### Modalità piano dell'assistente

Quando un assistente collegato tramite [Assistenti IA (MCP)](AGENTS.md) mostra l'anteprima di una selezione automatica (`auto_cull`, o `ui_show_culling_plan`), la tua scheda aperta carica quel piano su `/culling`. È la normale camera oscura (lente `Z`, confronto 2-up / 4-up, peaking), con le foto da conservare del piano preselezionate.

- Un banner dice **Piano dell'assistente · x/y confermati · Esci**.
- Ogni gruppo ha un chip come **#3 · motivo · suggerito: tenere 2 / scartare 1**. Un chip blu nell'intestazione è la nota dell'assistente sul gruppo.
- Un punto su un fotogramma significa che l'hai cambiato rispetto al piano.
- Un badge tratteggiato **Assistente: tenere** / **Assistente: scartare** è il suggerimento dell'assistente, con il motivo nel tooltip. Cliccalo (o Invio/Spazio) per applicarlo; confermi comunque tu il gruppo.
- Conferma gruppo per gruppo come al solito, con il conto alla rovescia e **Annulla**. Le conferme in modalità piano non aggiungono mai a un album highlights.
- Un gruppo di raffica o di simili confermato esce dal piano. Un gruppo di scene confermato non viene registrato, quindi la prossima anteprima può riproporlo.
- Confermare una raffica rifiuta solo i membri mostrati; i membri fuori dalla finestra di album o date non vengono toccati.
- Ordinamento e soglia sono bloccati. Muovere il cursore del rigore o cambiare l'**intervallo di date** ripianifica; le tue inversioni e i gruppi confermati si mantengono. **Tutte le date** può raggiungere il limite del piano (`plan_truncated`).
- **Esci**, o cambiare raggruppamento, ambito od ordinamento, esce dalla modalità piano. Lasciare `/culling` e tornare la ripristina; ricaricare la scarta.
- Se la libreria è cambiata dopo l'anteprima, un avviso dice che il piano è obsoleto. I gruppi troppo grandi vengono lasciati fuori e contati in un avviso.

L'assistente legge il tuo avanzamento con `ui_get_context` (`culling`: gruppi confermati, in sospeso e modificati) e non applica nulla dalla scheda stessa. Vedi [Modalità piano su `/culling`](AGENTS.md#i-risultati-compaiono-nella-tua-scheda).

### Schermo intero

Premi **`F`** (o l'interruttore nell'intestazione) per rivedere a schermo intero senza elementi dell'app. Premi `F` o `Esc` per uscire.

Premi **`S`** (o il pulsante pila nell'intestazione) per impilare il gruppo aperto con il fotogramma a fuoco come copertina. Le decisioni restano intatte e viene offerto Annulla. Non disponibile per gruppi con fotogrammi di bracket o panorama, o con una foto già in una pila.

### Lente / zoom con tasto Z

Premi **`Z`** nella vista singola per attivare una lente (adatta ↔ 2×; rotella o `+`/`-` fino all'800%). Ingrandendo oltre l'adattamento, il riquadro carica `/image` a piena risoluzione, così giudichi la messa a fuoco sui pixel reali. Le miniature sono da 640px e la vista adattata è un rendering fino a 1920px; la lente va oltre.

- Sulla striscia di contatto delle Scene, `Z` attiva una lente d'ingrandimento al passaggio con un cursore di zoom.
- I riquadri mostrano prima la miniatura memorizzata, poi passano al rendering nitido. I fotogrammi successivo e precedente vengono precaricati (tranne con il risparmio dati attivo).
- Un rendering che non riesce a partire entro 5 s viene sostituito dalla miniatura per 60 secondi.

**Lente al passaggio del mouse della camera oscura.** Una lente d'ingrandimento rotonda segue il cursore sul fotogramma principale, su ogni riquadro di confronto e sui primi piani dei volti, mostrando pixel a piena risoluzione. Un interruttore nella barra degli strumenti la attiva o disattiva (attiva per impostazione predefinita, salvata per browser). Si ferma mentre il fotogramma è ingrandito oltre l'adattamento, funziona a schermo intero e segue `←`/`→`.

### Badge per volto

Nel lightbox di selezione, ogni volto porta i propri badge: occhi aperti/chiusi, espressione scarsa e confidenza del rilevamento. Puoi vedere quale volto di una foto di gruppo ha gli occhi chiusi. Recuperati per gruppo con `POST /api/culling-group/faces`.

**Pannello dei volti.** I ritagli dei volti sono colorati verde / arancione / rosso in base ai punteggi di occhi aperti e sorriso.

- I cursori **Occhi** e **sorriso** regolano ciò che conta come occhi chiusi o espressione debole. Partono da `face_detection.eyes_closed_max` e `face_detection.poor_expression_min` (entrambi predefiniti `4.0`).
- **Dimensione** (64–256 px, a passi di 16, predefinita `112px`) ridimensiona i ritagli. I valori dei cursori sono salvati per browser.
- Dopo aver usato un cursore con il mouse, i tasti freccia tornano alla camera oscura (`←`/`→` fotogramma, `↑`/`↓` conserva/rifiuta). Usa Tab su un cursore per regolarlo da tastiera.

**Striscia di primo piano del soggetto (gruppi senza volti).** Per i gruppi senza volti significativi (fauna selvatica, macro, prodotti), la camera oscura mostra affiancato il soggetto principale di ogni fotogramma, ritagliato dal riquadro del soggetto BiRefNet. Ogni ritaglio ha un badge di nitidezza (10 = la più nitida del gruppo) e un anello verde / ambra / rosso. Clicca un ritaglio per saltare a quella foto. Nessun modello viene eseguito (`POST /api/culling-group/subjects`). Per una libreria esistente, esegui prima `python facet.py --recompute-saliency` (GPU); fino ad allora la striscia non compare.

**Soggetto chiave (bersaglio dello zoom + persona principale).** Ingrandire (**`Z`**, doppio clic o il primo passo della rotella) atterra sul soggetto chiave del fotogramma invece che al centro: il suo volto migliore, o il riquadro del soggetto se non ne ha. Dopo che hai spostato o ingrandito tu un fotogramma, Facet smette di reinquadrarlo. Una persona con nome che vince riceve una pillola ambra con il nome nella striscia dei volti. Le persone con nome a media distanza battono sconosciuti più grandi; un volto minuscolo sullo sfondo non vince. Nulla viene memorizzato. I riquadri sono frazioni del fotogramma intero (`normalized_frame_xyxy`). Endpoint: `POST /api/photos/key_subjects`, `GET /api/photo/key_subject`.

**Confronto sincronizzato (2-up / 4-up).** I pulsanti Singola / Confronta 2 / Confronta 4 dell'intestazione cambiano vista. In modalità confronto tutti i riquadri condividono un unico pan/zoom, così confronti lo stesso identico ritaglio. Alla misura adattata ogni riquadro mostra `/thumbnail?size=1920`; ingrandito, carica `/image` a piena risoluzione. Il pizzico touch non è ancora collegato; usa la rotella del mouse. Il doppio clic alterna adatta ↔ zoom.

**Scorri per mantenere o rifiutare (tocco).** Su un dispositivo touch, trascina il fotogramma a destra per conservare o a sinistra per rifiutare. Si inclina e si tinge di verde (KEEP) o rosso (REJECT).

- Oltre il 35% della larghezza (almeno 48px), rilasciare conferma la stessa decisione di `↑` / `↓` e passa al fotogramma successivo. Prima di quel punto, torna indietro.
- Un trascinamento verticale viene ignorato.
- Ogni scorrimento mostra **Annulla**, che ripristina la decisione e torna a quel fotogramma.
- Solo nella vista singola, alla scala adattata, con un dito o uno stilo. Un suggerimento di una riga resta finché non viene chiuso.

**Anteprima dell'aspetto elaborato.** Nella vista singola, il menu **tavolozza** elenca "Originale" più ogni stile darktable configurato, così puoi selezionare sull'aspetto sviluppato.

- Facet renderizza l'originale tramite darktable-cli (`--style`, limitato a `preview_max_edge`). In caso di errore torna a Originale.
- Lo stile resta per il gruppo corrente e si azzera quando riapri la camera oscura.
- Mostrato solo quando uno stile è configurato **e** darktable-cli viene trovato. Gli stili devono esistere nella configurazione darktable dell'utente che esegue la galleria.
- I rendering sono messi in cache su disco.
- Endpoint: `GET /api/photo/cull_preview?path=&style=` (modifica). Configura tramite [`raw_processor.darktable.cull_styles`](CONFIGURATION.md#decodifica-raw).

## Vista Scene

Una vista in **sola lettura** della libreria come scene cronologiche, in ordine di racconto con intestazioni di data/momento e una lente al passaggio. Aperta a **tutti gli utenti autenticati**.

- Una nuova scena inizia quando passano più di `scenes.gap_minutes` tra gli scatti (ampliato sugli shooting rarefatti). Le sequenze molto lunghe vengono divise.
- Apri **Scene** nella navigazione principale per l'intera libreria, o l'azione **Mostra le scene di questo album** di un album nella griglia Album; un selettore cambia album. La voce di navigazione segue `viewer.features.show_scenes`.
- I pulsanti Indietro e Avanti del browser ripristinano l’album selezionato. Se la prima pagina non si carica, usa **Riprova** per ricaricarla senza cambiare album.
- Ogni scena ha un pulsante **Seleziona questa scena** solo per la modifica che apre [Selezione](#selezione) su quella scena (`/culling?group_by=scene&album=&from=&to=`). Confermati tutti i gruppi della scena, la Selezione passa alla scena successiva di questo elenco e la indica; dopo l'ultima torna qui. Una conferma non riuscita resta sulla scena.
- Con i momenti narrativi calcolati, ogni scena ha come titolo il suo momento principale, e `scenes.split_on_moment_change` può dividere una sequenza dove il momento cambia.
- Le scene più piccole di `scenes.min_size` vengono omesse; si caricano al massimo `scenes.max_photos` foto.

Controllato da `viewer.features.show_scenes` (predefinito: `true`). Vedi [Configurazione — Scene](CONFIGURATION.md#scenes) per `gap_minutes`, `min_size`, `max_photos`, `max_scene_size`, `adaptive` e `adaptive_k`.

## Momenti narrativi

Facet etichetta ogni foto con l'attività che mostra. Il vocabolario **general** predefinito: celebration, dining, beach, water activity, mountains, nature & wildlife, cityscape, travel landmark, concert, sports, group gathering, portrait, children, pets, nightlife, ceremony, scenic landscape, snow & winter, home indoor, road & vehicle, oppure `other`. Un vocabolario `wedding` è disponibile come genere facoltativo.

- Gira in locale, senza un passaggio di modello aggiuntivo: la didascalia IA di ogni foto viene confrontata con i prompt testuali di ogni momento (si usa l'embedding dell'immagine quando non c'è una didascalia). La regolarizzazione lungo la cronologia corregge le letture errate isolate.
- Un tie-breaker VLM facoltativo (12gb/16gb/24gb) ricontrolla i fotogrammi a bassa confidenza.
- **Viene eseguito automaticamente al termine di ogni scansione.** Il primo passaggio su una libreria esistente codifica ogni didascalia (GPU consigliata). Rietichetta tutto con `python facet.py --recompute-moments`.
- I momenti compaiono come titoli delle scene e come filtro della galleria (`GET /api/photos?narrative_moment=beach`, opzioni da `GET /api/filter_options/narrative_moments`).
- Il vocabolario è configurabile — vedi [Configurazione — Momenti narrativi](CONFIGURATION.md#narrative-moments).

**Confidenza del momento.** Ogni etichetta ha una confidenza (`narrative_moment_confidence`). Le etichette sotto `viewer.moment_confidence_min` (predefinito `0` = mai attenuare) appaiono attenuate con "(uncertain)" nelle intestazioni di Scene e Selezione e nel tooltip. La confidenza è anche un ordinamento (**Confidenza del momento**, sotto Contenuto) e un filtro a intervallo 0–1 (`min_moment_confidence` / `max_moment_confidence`, sezione **Momenti** della barra laterale).

## Pulizia degli scarti

Una coda di revisione rapida per screenshot, documenti scansionati, ricevute, meme e diapositive. Esegui `python facet.py --detect-junk` (viene eseguito anche dopo ogni scansione) per riempire `junk_kind`. Quando non c'è nulla da rivedere, la pagina dice che cosa raccoglie la coda e indica questo comando per controllare subito l'intera libreria. Vedi [Configurazione — Pulizia degli scarti](CONFIGURATION.md#junk-sweep).

Apri **Pulizia** nella navigazione (`/junk`, solo modifica):

- **Menu del tipo** — «Tutti i tipi» e i candidati rimasti per tipo (`GET /api/filter_options/junk_kinds`), escluse le foto rifiutate da questo utente.

Titolo, Rifiuta tutto e ingrandimento della lente sono visibili. Un errore indica che la decisione non è stata salvata; il focus torna alla coda dopo la decisione o Riprova.

- **Conteggio candidati** — scende man mano che decidi.
- **Conserva** — toglie la foto dalla coda **per sempre** (`not_junk`); le successive esecuzioni di `--detect-junk` la saltano.
- **Rifiuta** — segna la foto come scartata (non viene eliminato nulla).
- **Rifiuta tutto** — rifiuta ogni candidato caricato, dopo conferma.
- **Lente** — premi **`Z`** (o l'interruttore nella barra degli strumenti) per ingrandire il testo fine.

Conserva e Rifiuta restano visibili, con controlli nominati adatti al tocco. Un errore di lettura mostra Riprova invece di una coda vuota. Carica altre ripete la pagina fallita e considera i candidati già decisi. Durante il rifiuto di tutti quelli mostrati, le decisioni incompatibili sono disabilitate. Cambiare account o lasciare la pagina ferma i blocchi successivi; non annulla un blocco già accettato dal server.

Le foto scarto restano visibili nella galleria normale. Filtrale con `?junk_kind=<kind>` o `?junk_kind=any` (esclude `not_junk`).

Controllato da `viewer.features.show_junk_sweep` (predefinito: `true`).

## Modalità di confronto a coppie

Ordina le foto giudicandone due alla volta; i voti alimentano la regolazione dei pesi. Apri `/compare` (pulsante Confronta nell'intestazione). Richiede una `edition_password` non vuota (utente singolo) o il ruolo `admin`/`superadmin` (multiutente). La pagina si apre sulla scheda **Pesi**.

### Scheda Confronto A/B

Scegli un vincitore, segna un pareggio o salta. Una barra di avanzamento conta fino a 50 voti, con i totali di vittorie A/vittorie B/pareggi. Un filtro di categoria delimita la sessione; un menu a tendina di strategia sceglie le coppie:

| Strategia | Descrizione |
|----------|-------------|
| `learning` | Predefinita. Prima coppie diverse, poi le coppie su cui il ranker personale è più in disaccordo (le più informative) |
| `uncertainty` | Foto con punteggi simili (le più informative) |
| `boundary` | Intervallo di punteggio 6–8 (zona ambigua) |
| `active` | Foto con meno confronti (garantisce la copertura) |
| `random` | Coppie casuali (riferimento) |

**Scorciatoie da tastiera:**

| Tasto | Azione |
|-----|--------|
| `←` | Vince la foto a sinistra |
| `→` | Vince la foto a destra |
| `T` | Pareggio |
| `S` | Salta la coppia |
| `Escape` | Chiude la finestra di sovrascrittura categoria |

### Scheda Suggerimenti pesi

Confronta i pesi appresi dai tuoi voti con quelli attuali, con l'accuratezza del modello prima/dopo e le prime 10 foto ora rispetto a dopo il ricalcolo.

- **Applica** scrive i pesi suggeriti; **Ricalcola** rivaluta la categoria (entrambi in modalità di modifica).
- **Applica** compare solo quando il suggerimento batte i pesi attuali su confronti tenuti fuori (`suggest_changes`, lo stesso test di `--optimize-weights`, vedi [COMMANDS.md](COMMANDS.md)).
- A differenza di `--optimize-weights`, **Applica** non ricentra il bonus della categoria, quindi il suo punteggio medio può spostarsi.

### Scheda Pesi

Un cursore per metrica per la categoria selezionata, con un'anteprima dal vivo del punteggio. **Salva** scrive `scoring_config.json` (con un backup); **Ricalcola punteggi** lo applica; **Ripristina** ricarica i pesi memorizzati.

### Scheda Istantanee

Salva i pesi correnti come istantanea con nome e ripristina una qualsiasi precedente. Un'istantanea ripristina anche il bonus della categoria (`modifiers.bonus`). Le istantanee precedenti alla 1.21, da `calibrate.py`, o per `others` non portano un bonus e lo lasciano invariato.

### Priorità delle categorie e contesti di punteggio

Le categorie vengono controllate in ordine crescente di `priority`; vince la prima che corrisponde. Vedi [Valutazione dei filtri](SCORING.md#come-funziona-il-punteggio) e [Contesti di punteggio](CONFIGURATION.md#contesti-di-punteggio). Due strumenti solo per la modifica cambiano questo senza modificare `scoring_config.json`:

- **Priorità globale** — riordina l'ordine di valutazione di base.
- **Contesti di punteggio** — preset (`default`, `action_stage`, `party_event`, `portrait_session`, `wildlife`, `landscape`, `motorsport`) che promuovono alcune categorie ed escludono altre, senza cambiare l'ordine globale. Modifica qualsiasi preset non `default` nella scheda **Contesto di punteggio**: trascina (o sposta su/giù) le categorie promosse, attiva le esclusioni, salva. Una categoria elencata in entrambi vince come esclusa. `label_key` e `suggest_from_moments` non sono modificabili qui. Assegna un contesto per album (vedi [Contesto di punteggio](#contesto-di-punteggio)) o per foto (sotto).

Nessuno dei due rivaluta le foto da solo. Poi esegui un ricalcolo (`POST /api/scan/recompute`) e osserva `GET /api/scan/recompute_status`. Uscire dalla vista interrompe i controlli di avanzamento, non il ricalcolo in corso sul server. Una scansione o un ricalcolo già in corso da un terminale impedisce di avviarne uno nuovo dalla galleria. Con `normalization.per_category` attivo, un ricalcolo può non convergere del tutto — vedi [Normalizzazione](CONFIGURATION.md#normalization) e [Riordinare la priorità globale](CONFIGURATION.md#riordinare-la-priorità-globale).

**Collisioni tra categorie** (`GET /api/stats/categories/overlap`) mostra quale categoria a priorità più alta cattura le foto di una categoria. Per categoria elenca **Assegnate**, **Corrispondenze filtri** (se valutata da sola) e **Catturate da priorità superiore** (`matched - assigned`, con minimo 0). **Coppie con più collisioni** ordina le categorie per foto condivise. Il catch-all `default` è escluso, perché corrisponde a tutto.

### Sovrascrittura categoria

Riassegna la categoria di una foto dalla vista di confronto: modifica il badge della categoria, scegli una categoria, esegui "Analyze Filter Conflicts" per vedere quali filtri la escludono, poi applica. La sovrascrittura è persistente: sopravvive ai ricalcoli finché non la rimuovi (`POST /api/comparison/override_category`, `POST /api/comparison/clear_category_override`).

Il lightbox della foto ha le stesse azioni sotto **Imposta categoria di punteggio…** / **Rimuovi sovrascrittura** (solo modifica). La freccia nel chip della categoria apre **perché questa foto non è in un'altra categoria?**: scegli una categoria ed elenca i filtri che escludono la foto e che cosa servirebbe a ciascuno, per es. *"Raise shutter_speed_max from 0.02 to 0.033"*. Questo compare quando una categoria è irraggiungibile per una foto, cosa che un riordino non può risolvere (`POST /api/comparison/suggest_filters`).

## Statistiche EXIF

La pagina Statistiche (`/stats`) ha 5 schede. Il riepilogo mostra i conteggi di foto, persone e volti e il punteggio medio; i filtri sono disponibili anche su dispositivi mobili. I selettori di **categoria** e **intervallo di date** filtrano ogni grafico. Con una [cartella](#filtro-per-cartella) aperta nella galleria, ogni grafico riguarda solo quella cartella. In modalità multiutente ogni utente vede le statistiche delle proprie foto visibili.

### Schede

| Scheda | Descrizione |
|-----|-------------|
| **Attrezzatura** | Corpi macchina, obiettivi e combinazioni (i primi 20 ciascuno) |
| **Impostazioni di scatto** | Distribuzioni di ISO, diaframma, lunghezza focale, tempo di posa |
| **Cronologia** | Foto nel tempo |
| **Categorie** | Analisi delle categorie, gestione dei pesi e correlazioni dei punteggi |
| **Correlazioni** | Grafici di correlazione personalizzati X/Y tra metriche con raggruppamento. La scheda si apre sui punteggi per anno, e i grafici suggeriti (rumore per ISO e fotocamera, punteggio per categoria, punteggio per lunghezza focale) compilano il modulo e disegnano il grafico con un clic. Finché non modifichi il modulo, un cambio di filtro ridisegna il grafico; dopo una modifica lo fa il pulsante di aggiornamento **Carica correlazioni** |

In **Correlazioni**, cambiare un'opzione della query cancella il risultato precedente; premi **Carica correlazioni** per recuperare la nuova selezione prima di esportare il CSV. Il grafico e il CSV descrivono la stessa selezione caricata. Cambiare lo stile o il tema del grafico mantiene quella selezione.

### Scheda Categorie

Quattro sotto-schede:

| Sotto-scheda | Descrizione |
|---------|-------------|
| **Ripartizione** | Conteggi di foto per categoria, punteggi medi, istogrammi di distribuzione dei punteggi |
| **Pesi** | Confronto con grafico radar (fino a 5 categorie), mappa di calore dei pesi ed editor dei pesi (modalità di modifica) |
| **Correlazioni** | Mappa di calore della correlazione di Pearson che mostra come ogni dimensione influenza l'aggregato, vista di dettaglio al clic |
| **Sovrapposizione** | Analisi della sovrapposizione dei filtri che mostra quali categorie condividono foto corrispondenti |

Ogni grafico ha un pulsante `?` che spiega come leggerlo; un interruttore nella barra delle sotto-schede mostra tutte le spiegazioni.

### Editor dei pesi (modalità di modifica)

Nella sotto-scheda Pesi, con la modalità di modifica attiva:

1. Seleziona una categoria dal menu a tendina
2. Regola i cursori dei pesi (uno per metrica, dovrebbero sommare 100%)
3. Usa "Normalizza a 100" per bilanciare automaticamente
4. Espandi la sezione Modificatori per regolare bonus/penalità
5. L'**Anteprima distribuzione punteggi** mostra un istogramma prima/dopo dal vivo
6. Clicca **Salva** per aggiornare `scoring_config.json` (crea un backup con data e ora)
7. Clicca **Ricalcola punteggi** (compare dopo il salvataggio) per applicare i pesi a quella categoria

## Scorciatoie da tastiera (galleria)

Le scorciatoie a tasto singolo sono inattive mentre il fuoco è in un campo di testo, menu o elenco.

| Tasto | Azione |
|-----|--------|
| `←` `→` `↑` `↓` | Sposta il segnaposto della foto corrente tra le schede (colonne della griglia e righe del mosaico) |
| `Shift` + `←` `→` `↑` `↓` | Estende o riduce la selezione fino alla foto raggiunta; le foto già selezionate lo restano |
| `PageUp` / `PageDown` | Sale o scende di una schermata di foto, nella stessa colonna; con `Shift`, estende la selezione |
| `Enter` | Apre la foto a fuoco |
| `Space` | Seleziona / deseleziona la foto a fuoco |
| `Ctrl+A` / `Cmd+A` | Seleziona tutto — l'intera vista filtrata da una selezione vuota, altrimenti le foto caricate |
| `Escape` | Cancella la selezione (in modalità pannello laterale rilascia anche la foto tenuta) |
| `Click` | Apre la foto (attiva/disattiva la selezione in modalità selezione) |
| `Shift+Click` | Seleziona un intervallo di foto tra l'ultima selezionata e quella cliccata, in modalità selezione |
| `Shift+F10` / `Menu` | Apre il menu contestuale della scheda foto a fuoco (il clic destro fa lo stesso) |
| `1`–`5` | Valuta la foto a fuoco da 1 a 5 stelle (modalità di modifica) |
| `K` | Conserva la foto a fuoco (modalità di modifica) |
| `F` | Aggiunge / toglie dai preferiti la foto a fuoco (modalità di modifica) |
| `X` o `0` | Rifiuta / annulla il rifiuto della foto a fuoco (modalità di modifica). Su una scheda all'interno di una selezione di due o più foto, rifiuta invece l'intera selezione, con [Annulla](#annulla) quando tutte le foto sono caricate e non sono più di 500 |
| `/` | Porta il focus sulla ricerca della raccolta; la mostra prima sugli schermi stretti |
| `S` | Apre l'editor delle pile per la selezione esplicita (modalità di modifica; rimappabile, può restare non assegnato) |
| `Ctrl+Maiusc+S` / `Cmd+Maiusc+S` | Impila subito la selezione esplicita non impilata nell’ordine di selezione, con la prima foto come copertina (modalità di modifica; i membri di pile esistenti aprono l’editor) |
| `A` | Aggiunge la selezione, o la foto a fuoco se nulla è selezionato, a un album: digita per trovarlo, `Enter` aggiunge (modalità di modifica) |
| `L` | Modifica i tag manuali della selezione, o della foto a fuoco se nulla è selezionato (modalità di modifica) |
| `Ctrl+Z` / `Cmd+Z` | Annulla l'ultima modifica: preme la snackbar [Annulla](#annulla) finché è visibile o annulla una decisione di selezione con il conto alla rovescia in corso, a meno che dopo non siano state valutate, contrassegnate o impilate foto; altrimenti annulla la modifica più recente della [Cronologia delle modifiche](#cronologia-delle-modifiche), senza mai passare a una più vecchia, salvo quando non ne resta alcuna foto (ogni pagina; la cronologia solo in modalità di modifica; non nei campi di testo o nelle finestre di dialogo) |
| `Ctrl+Shift+Z` / `Cmd+Shift+Z` | Ripete l'ultima modifica annullata dalla [Cronologia delle modifiche](#cronologia-delle-modifiche) (ogni pagina, modalità di modifica; non nei campi di testo o nelle finestre di dialogo) |
| `B` | Mostra / nasconde la barra laterale dei filtri |
| `V` | Alterna i layout a griglia, mosaico ed elenco |
| `I` | Mostra / nasconde il pannello dei dettagli della foto, se la finestra è abbastanza larga |
| `T` | Cambia dove si aprono i dettagli della foto: hover, clic, pannello laterale, disattivati |
| `H` | Mostra una foto per raffica, o tutti gli scatti |
| `Shift+H` | Mostra gli occhi chiusi, le raffiche, i duplicati, i bracketing e i panorami nascosti, o li nasconde di nuovo |
| `Ctrl+K` / `Cmd+K` | Cerca azioni e pagine (ogni pagina con il menu principale) |
| `G`, poi `G` `P` `A` `M` `C` `S` | Va alla galleria, alle persone, agli album, alla mappa, alla selezione o alle statistiche (ogni pagina con il menu principale; premi la seconda lettera entro 1,5 secondi) |
| `?` | Mostra il riferimento delle scorciatoie da tastiera (ogni pagina, album condivisi compresi; anche nel menu utente → Aiuto) |

**Avanza dopo il salvataggio**, nei controlli della vista, è disattivato per impostazione predefinita. Attivalo per passare alla foto successiva dopo il salvataggio riuscito di una valutazione o dei comandi da tastiera per conservare o rifiutare. Vale per la sessione corrente; cambiare foto, raccolta o account durante il salvataggio impedisce l’avanzamento automatico.

**Rimappare i tasti.** Menu utente → **Personalizza le scorciatoie** elenca le azioni per gruppo. Clicca un'azione e premi un nuovo tasto (`Esc` o `Tab` annulla). Cifre, `Space` e `?` sono riservati, e un tasto già usato da un'altra azione nella stessa pagina viene rifiutato. `G` funziona in ogni pagina e non può diventare `R`, `S`, `T`, `X` o `Z`: le pagine di confronto e di selezione usano questi tasti. Un'azione mostrata con `Shift` lo mantiene: cambia solo la lettera. I tasti con un nome, le combinazioni con `Ctrl` / `Cmd` e le lettere dopo `G` non si possono cambiare. Se un aggiornamento porta un'azione il cui tasto usi già, la tua scelta resta e la nuova azione parte come *Non assegnato*. **Ripristina tutto** ripristina i valori predefiniti. La mappatura è memorizzata per browser (`localStorage`). I suggerimenti dei pulsanti, la ricerca delle azioni e il riferimento `?` mostrano sempre i tasti in vigore.

**Cercare azioni e pagine.** `Ctrl+K` (`Cmd+K` su Mac) apre l'elenco di ciò che puoi fare ora: le azioni della pagina aperta, quelle per le foto selezionate e le pagine del menu, ognuna con il suo tasto. Digita una o più parole, scegli con `↑` `↓` e premi `Enter`. Le azioni non possibili al momento non compaiono: in sola lettura non ce n'è nessuna che modifichi le foto.

**Album condivisi, camera oscura e presentazioni.** Un album condiviso non ha il menu principale: lì `Ctrl+K` e `G` non fanno nulla, e il riferimento `?` elenca solo i tasti che funzionano. La camera oscura della selezione e una presentazione hanno tasti propri, quindi `Ctrl+K`, `G` seguito da una lettera e `?` non vi funzionano: nella camera oscura `G` mostra la griglia di composizione e `S` impila il gruppo. Il riferimento `?` elenca questi tasti sotto *Camera oscura* e *Presentazione*.

**Foto corrente.** La foto su cui agiscono i tasti di valutazione, preferito e rifiuto ha un contorno di 4px; le altre schede mantengono la luminosità normale. Nulla è segnato finché non ti sposti su una foto. Cliccare una foto sposta il segnaposto su di essa. Quando un tasto cambia ciò che la griglia mostra, come `H`, il segnaposto resta sulla sua foto, o passa alla più vicina se quella non è più visibile. Tornando da una foto, il segnaposto resta sull'ultima visualizzata. Il suggerimento della scheda a fuoco compare solo in modalità di modifica con `viewer.features.show_rating_controls` attivo.

**Nella pagina della foto**, `1`–`5`, il tasto preferito e il tasto rifiuta (`F` e `X` per impostazione predefinita; anche `0` rifiuta) agiscono sulla foto aperta, in modalità di modifica con `viewer.features.show_rating_controls` attivo. Valutazioni e preferiti mantengono la foto attuale. Conserva/Rifiuta in una coda di revisione della galleria aggiorna la coda e apre la prossima foto disponibile, oppure torna alla galleria se non ne restano. Le foto della cronologia non avanzano in questo modo. Usa `←` `→` per navigare manualmente (fuori dalla Cronologia scorrono prima il gruppo o la pila della foto aperta), oppure `↑` `↓` sugli schermi larghi. Il riferimento `?` li elenca sotto *Photo view*.

| Tasto nella pagina della foto | Azione |
|-----|--------|
| `[` / `]` | Foto precedente / successiva del gruppo della foto aperta, o della sua pila; si ferma alle due estremità |
| `O` | Passa da una modifica IA al suo originale, e viceversa |
| `Z` | Ingrandisce ai pixel reali, o torna ad Adatta |
| `+` / `-` | Ingrandisce / riduce |
| `Shift+F` | Cambia i riquadri dei volti: al passaggio del mouse, sempre, disattivati |
| `Backspace` | Torna indietro |

Usa **Copia immagine** per copiare una versione PNG da incollare in un’altra app. Vengono copiati i pixel, non il file originale o i suoi metadati; usa Scarica per l’originale. Mentre è mostrato il RAW, viene copiata la versione del RAW. Gli appunti richiedono un browser compatibile e una connessione sicura.

## Annulla

Le modifiche di gruppo a preferito/rifiuto/valutazione e le conferme differite di selezione mostrano una snackbar con **Annulla** per circa 7 secondi. `Ctrl+Z` / `Cmd+Z` la preme finché è visibile; in un campo di testo il tasto mantiene la sua funzione abituale. Annulla anche una decisione di selezione con il conto alla rovescia in corso, a partire dalla più recente. Se dopo sono state valutate, contrassegnate o impilate foto, il tasto annulla prima queste modifiche dalla [Cronologia delle modifiche](#cronologia-delle-modifiche). Senza snackbar né conto alla rovescia, annulla sempre dalla cronologia.

- Le modifiche di gruppo ai flag si applicano subito. **Annulla** viene proposto fino a 500 foto, e non se la modifica di gruppo non ha cambiato nulla.
- Annullare una modifica di gruppo ripristina la sua voce nella [Cronologia delle modifiche](#cronologia-delle-modifiche), tutto o niente. Viene rifiutato, senza scrivere nulla, se una delle foto è cambiata da allora. `Ctrl+Shift+Z` / `Cmd+Shift+Z` la ripete.
- Le conferme di selezione sono differite: il gruppo sparisce subito, ma nulla viene salvato finché la finestra di annullamento non termina.
- Annullare quella conferma differita ne impedisce la scrittura; non è un annullamento dopo che la scrittura è stata confermata.
- Le modifiche ai [tag manuali](#tag-manuali) non sono annullabili.

Per modifiche più vecchie, vedi [Cronologia delle modifiche](#cronologia-delle-modifiche).

## Progressive Web App

Le build di produzione possono essere installate nella schermata iniziale. La shell dell'app si carica offline; le miniature e le altre immagini della libreria non sono memorizzate nella cache offline. Prima di riutilizzare una copia memorizzata, il browser la rivalida con il server, quindi una sessione revocata non può caricarla di nuovo; un'immagine già mostrata in una scheda aperta può restarvi visibile finché la scheda non viene ricaricata. Le risposte dell'API non vengono mai memorizzate nella cache, tranne i pacchetti di traduzione. Dopo un aggiornamento le schede aperte passano da sole alla nuova versione: l’app la cerca all’avvio, quando la sua scheda torna visibile e ogni 10 minuti. Una pagina che nessuno ha toccato dal caricamento si ricarica subito. Una pagina in uso non viene mai ricaricata mentre la usi: la nuova versione si applica la prossima volta che passi a un’altra pagina dal menu principale, a meno che non vada perso qualcosa in memoria, come una selezione, una galleria già fatta scorrere, un filtro impostato in un’altra pagina o un download in corso. Fino ad allora l’intestazione della pagina mostra un’icona di aggiornamento che ricarica la pagina.

> **Nota:** il browser rivalida ogni immagine con il server prima di riutilizzarla; dopo un logout o una sessione revocata una copia memorizzata non viene quindi più mostrata. I byte già consegnati non vengono cancellati: gli account che non devono vedere le foto degli altri non dovrebbero comunque condividere un profilo del browser.

## Mobile

Sul telefono l'intestazione mostra sempre il pulsante del menu e il titolo indica la pagina corrente. Le barre inferiori delle pagine condividono la stessa riga da 56 px (altezza, margine interno e spaziatura); quelle di Selezione e Pulizia vanno su più righe quando i controlli non entrano. In Album e Persone i loro pulsanti hanno etichette da 768 px di larghezza. In **Persone**, **Aggiorna volti** sta sopra le schede sul telefono.

Sugli schermi piccoli la barra di selezione fluttuante mostra pulsanti touch per cancellare la selezione, confrontare (con due o più foto selezionate) e, in modalità di modifica, Conserva e Rifiuta, più un pulsante **Azioni**. **Azioni** apre un pannello inferiore che riprende il menu Azioni del desktop nello stesso ordine, ogni sottomenu come una sezione con titolo: confronta, seleziona tutto e inverti; **Revisione** (Conserva, Rifiuta, preferito, reimposta decisione, da 1 a 5 stelle, cancella valutazione); **Aggiungi all'album**; **Segna come serie**; **Modifica metadati**; **Scarica** (una sezione solo quando esistono profili darktable); poi impila, copia nomi file, esporta, scarta in cartella, aggiorna, rimuovi da Facet ed elimina. Un comando che la selezione non può usare è disattivato, con il motivo sotto. Se la selezione non rientra nell'area di confronto, il pulsante di confronto resta disattivato e una nota indica i limiti.

## Cornice digitale / Chiosco

Cornici fotografiche smart, dashboard Home Assistant e display in stile ImmichFrame / Immich-Kiosk possono prelevare i tuoi scatti migliori senza accedere. Non c'è **alcuna interfaccia client**: i dispositivi chiamano gli endpoint con un **token di cornice** di lunga durata dal blocco di configurazione `frame`. Con `frame.tokens` vuoto (il valore predefinito), la funzione è disattivata e ogni endpoint restituisce 404.

- **Che cosa viene mostrato.** Le foto provengono dall'intera libreria, non dalle cartelle di un utente. Le foto scartate, scarto e con occhi chiusi sono escluse, come quelle nel cestino, spostate o scomparse. `frame.min_aggregate` (predefinito 7.0) imposta la soglia di punteggio; `frame.favorites_only` e `frame.categories` restringono ulteriormente.
- **Varietà.** Le foto sono un campione casuale ponderato per punteggio, così vedi scatti buoni diversi invece delle stesse poche.
- **Nessun percorso di file.** Ogni foto è indirizzata da un id opaco firmato, così chi ha un token non può sapere dove stanno i tuoi file né sfogliare altre righe.

| Endpoint | Restituisce | Cache |
|----------|---------|-------|
| `GET /api/frame/photos?token=&count=` | `{photos: [{id, caption?, date_taken?, width, height}]}` — `count` limitato a `frame.max_count` (predefinito 100), predefinito `frame.count` (20) | — |
| `GET /api/frame/image/{id}?token=&max_edge=` | il JPEG della foto — originale ridimensionato a `max_edge` (limitato da `frame.max_edge`, predefinito 1920, e dal limite con cui è stato emesso l'id), o la miniatura memorizzata se l'originale non è raggiungibile | long immutable |
| `GET /api/frame/next?token=` | un JPEG selezionato a caso, diverso a ogni chiamata — per cornici semplici e Home Assistant | `no-store` |

### Generare un token

Un token è una stringa a tua scelta. Usane una lunga e casuale e trattala come una password:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Aggiungilo a `frame.tokens` in `scoring_config.json`. Elencane uno per dispositivo; rimuovine uno per revocarlo:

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

### Ricetta Home Assistant

`/api/frame/next` funziona come [telecamera generica](https://www.home-assistant.io/integrations/generic/) di Home Assistant; ogni aggiornamento preleva un nuovo scatto:

```yaml
camera:
  - platform: generic
    name: Facet Frame
    still_image_url: "http://facet.local:5000/api/frame/next?token=Xu8w…your-random-token…"
    verify_ssl: false
    framerate: 0.05  # aggiorna ogni ~20s
```

Aggiungi la telecamera a una scheda Picture Glance / Picture Entity per ottenere una cornice fotografica che si aggiorna da sola.

Per un client in stile **ImmichFrame** che gestisce una propria presentazione, interroga `GET /api/frame/photos?token=…&count=30` per gli id, poi recupera ciascuno con `GET /api/frame/image/{id}?token=…&max_edge=1920`. Un id cambia solo quando cambiano l'anteprima della foto o `frame.max_edge`, e le immagini sono messe in cache a lungo termine, quindi ogni foto viene scaricata una sola volta.

## Caricamento automatico dal telefono

Invia le foto dal telefono a Facet. Un piccolo server **WebDAV** su `/dav` permette a PhotoSync (o a qualsiasi client WebDAV) di caricare in una **directory di ingresso**. Metti la directory di ingresso dentro una directory scansionata ed esegui `facet.py --watch` su di essa: ogni foto viene valutata appena arriva.

- **Credenziali separate.** L'accesso usa HTTP Basic con un login di dispositivo condiviso dal blocco `upload` (`upload.username` / `upload.password`), non un account utente.
- **Disattivato per impostazione predefinita.** `/dav` restituisce **404** finché `upload.username`, `upload.password` e `upload.inbox_dir` non sono tutti impostati.
- **Confinato alla directory di ingresso.** Nulla fuori da `upload.inbox_dir` è raggiungibile. I file sono limitati a `upload.max_file_mb` (predefinito 500).
- **Metodi:** `OPTIONS`, `PROPFIND` (profondità 0/1), `MKCOL`, `PUT`, `MOVE`, `DELETE`, `GET`, `HEAD`. `LOCK`/`UNLOCK` non sono implementati; le app di caricamento funzionano senza.

### Configurazione

```json
"upload": {
  "username": "phone",
  "password": "…a-long-random-shared-secret…",
  "inbox_dir": "/photos/inbox",
  "max_file_mb": 500
}
```

Tieni `inbox_dir` sotto una directory scansionata così `--watch` vede i caricamenti:

```bash
python facet.py /photos --watch
```

### Ricetta PhotoSync

1. In PhotoSync, aggiungi una configurazione **WebDAV** (Configure → Add Configuration → WebDAV).
2. **URL / Server**: `http://<host>:5000/dav/` (`https://` dietro un reverse proxy).
3. **Nome utente / Password**: i tuoi `upload.username` / `upload.password`.
4. **Cartella di destinazione**: la radice (`/`) per la directory di ingresso, o una sottocartella.
5. Sull'host di Facet, osserva la directory di ingresso così i caricamenti vengono valutati:

   ```bash
   python facet.py /photos --watch
   ```

### Test rapido con curl

```bash
curl -T photo.jpg -u phone:'…a-long-random-shared-secret…' http://<host>:5000/dav/photo.jpg
```

`201 Created` (o `204 No Content` in caso di sovrascrittura) significa che il file è arrivato nella directory di ingresso; `--watch` lo valuta poco dopo. Senza `watchdog`, come nell'immagine Docker, o se il visualizzatore gira su un altro computer, `--watch` lo trova la volta successiva che elenca le cartelle, entro 10 minuti ([`--watch-poll`](COMMANDS.md#scansione)).

## Configurazione

### Impostazioni di visualizzazione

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

### Impaginazione

```json
{
  "viewer": {
    "pagination": {
      "default_per_page": 64
    }
  }
}
```

### Limiti dei menu a tendina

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

Aumenta `min_photos_for_person` per nascondere dal menu del filtro le persone con poche foto.

### Soglie di qualità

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

### Filtri predefiniti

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

### Pesi delle migliori scelte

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

## Prestazioni

### Database di grandi dimensioni (50k+ foto)

Esegui questi comandi per migliori prestazioni:

```bash
python database.py --migrate-tags    # Query sui tag 10-50 volte più veloci
python database.py --refresh-stats   # Precalcola le aggregazioni
python database.py --optimize        # Deframmenta il database
```

`--migrate-tags` è una configurazione una tantum. Poi scansioni, `--recompute-tags`, `--recompute-tags-vlm` e `tag_existing.py` mantengono aggiornata la tabella dei tag. Finché non lo esegui, i filtri sui tag usano un ripiego più lento. Rieseguendolo, la tabella viene sostituita in un solo passaggio: i filtri e gli elenchi di tag usano la vecchia tabella finché la nuova non è completa, anche se l'esecuzione viene interrotta.

Controlla la cache delle statistiche (durata di 5 minuti) con:

```bash
python database.py --stats-info
```

### Indici della galleria e cache dei conteggi

Facet aggiunge indici che mantengono veloci pagine e conteggi della galleria sulle librerie grandi. Su una libreria da 130k foto hanno portato la pagina predefinita da circa 1,2 s a 26–38 ms con il conteggio in cache, e circa 104 ms subito dopo una modifica del database.

- **Costruiti una volta, in background.** Il primo avvio della galleria dopo un aggiornamento costruisce gli indici mancanti mentre la galleria già serve. Su una libreria da 130k foto l'indice più grande ha richiesto da 45 a 55 s per essere costruito e circa 106–111 MB di dimensione aggiuntiva del database. Mentre un indice viene scritto, i salvataggi vengono brevemente rifiutati con un messaggio "riprova tra un momento". Una scansione `python facet.py` o un'esecuzione di `python database.py` li costruisce prima invece. Vedi [DEPLOYMENT.md](DEPLOYMENT.md#avvio-del-viewer-e-indici-della-galleria) per scritture durante la costruzione, spegnimento, `--workers N` e Docker.
- **Le scritture diventano leggermente più lente**: circa 0,5–0,7 ms in più per riga quando cambia una colonna portata da questi indici.
- **Cache dei conteggi.** I conteggi della galleria sono messi in cache per 5 minuti. Qualsiasi modifica da un processo sullo stesso host (inclusi `--detect-junk` e `--recompute-*`) li aggiorna.

## Endpoint API

Il riferimento dell'API HTTP è in [API.md](../API.md). La documentazione interattiva è servita su `/api/docs` quando il visualizzatore viene avviato con `FACET_ENABLE_API_DOCS=1`.

## Foto JPEG XL

Facet scansiona JPEG XL (`.jxl`) con la dipendenza principale `imagecodecs`, inclusa nelle installazioni standard e in Docker. Non serve alcun pacchetto aggiuntivo; le scansioni saltano `.jxl` solo se quel codec non è disponibile.

- **Visualizzazione.** Per l’immagine a piena risoluzione, i browser che accettano `image/jxl` ricevono il file originale; gli altri ricevono un JPEG. Le miniature della galleria e l’immagine adattata della pagina della foto sono JPEG.
- **Metadati.** Gli originali restano `.jxl`. Le modifiche di revisione vanno nei sidecar, non nel file.
- **Animazioni.** Si usa solo il primo fotogramma.
- **Colore.** Un JXL che ricostruisce un JPEG mantiene il suo profilo ICC e le anteprime sono convertite in sRGB. Per un JXL nativo, il profilo colore incorporato non è disponibile, quindi punteggi e anteprime di file ad ampia gamma o HDR possono non essere accurati nel colore. I download degli originali mantengono profondità di bit e profilo.
- **Limiti.** La decodifica verifica il limite di pixel di Pillow prima di allocare i pixel, e l'ispezione dell'intestazione del contenitore si ferma a 4.096 box. EXIF codificato e decompresso sono limitati ciascuno a 16 MiB; un EXIF eccessivo viene scartato e l'immagine resta leggibile. Vengono messe in cache al massimo cinque conversioni JPEG. I file con layout di canali extra non supportati vengono rifiutati.

## Risoluzione dei problemi

| Problema | Soluzione |
|-------|----------|
| Caricamento lento delle pagine | Esegui `--migrate-tags` e `--optimize` |
| I filtri non compaiono | Controlla `--stats-info`, esegui `--refresh-stats` |
| Filtro persone vuoto | Esegui `--cluster-faces-incremental` |
| Pulsante Confronta mancante | Imposta una `edition_password` non vuota (utente singolo) o usa il ruolo `admin`/`superadmin` (multiutente) |
| La password non funziona | Controlla `viewer.password` (utente singolo) o verifica l'hash della password (multiutente) |
| L'utente non vede le foto | Controlla `directories` nella sua configurazione utente e `shared_directories` |
| Pulsante Scansione mancante | Richiede `viewer.features.show_scan_button: true` più l'accesso alla scansione — vedi [Avvio scansione](#avvio-scansione) |
| La ricerca non restituisce risultati | Assicurati che le foto abbiano dati `clip_embedding` (esegui prima la valutazione) |
| La ricerca dice che l'accelerazione Apple Silicon è occupata | Riprova quando l'attività del modello in corso termina |
| Critica VLM non disponibile | Richiede il profilo 12gb/16gb/24gb, `viewer.features.show_vlm_critique: true` e una sessione di modifica |
| La mappa non mostra foto | Esegui `--extract-gps`; controlla che le foto abbiano dati GPS EXIF |
| Le didascalie non vengono generate | Richiede il profilo VRAM 12gb/16gb/24gb per le didascalie VLM |
| Cronologia vuota | Assicurati che le foto abbiano valori `date_taken` |
| Porta 5000 in uso | Esegui `python viewer.py --port 5001` (o imposta `PORT=5001`). Su macOS, AirPlay Receiver usa la 5000: scegli un'altra porta o disattivalo in Impostazioni di Sistema → Generali → AirDrop e Handoff. |

### Verificare i riquadri manuali dei volti salvati

Trova le foto i cui rettangoli di volto salvati vanno controllati. Nella scheda Revisione della barra laterale della galleria, attiva **Volti manuali da verificare** (editor). Apri l'editor dei volti di una foto e regola e salva, o elimina, ogni rettangolo segnalato. La foto esce poi dall'elenco. Il filtro funziona negli album intelligenti e nelle selezioni dell'intera vista, e compare come chip rimovibile.

- L'elenco riflette l'ultima scansione o il controllo dell'editor, non un monitoraggio dei file in tempo reale. Le scansioni controllano le foto con marcature manuali anche con il rilevamento dei volti disattivato.
- Aprire l'editor ricontrolla l'originale ed è autorevole.
- Le marcature riportate da un relink (`relink_unverified`) restano segnalate finché non vengono salvate di nuovo nell'editor.
- La revisione non modifica mai i file originali. Le esportazioni e gli aggiornamenti del database della galleria mantengono lo stato di revisione.

## Correzione della data di scatto

Correggi l'orologio sbagliato di una fotocamera. In modalità di modifica, scegli **Correggi data di scatto** dall'icona del calendario accanto alla data della foto, o dalla barra di selezione della galleria. Fino a 1000 foto visibili, "Seleziona tutta la vista" incluso.

- **Sposta di** (predefinito): scegli **Prima** o **Dopo** e inserisci Giorni, Ore, Minuti e Secondi. Predefinito: 1 ora dopo. I pulsanti rapidi −1 h, +1 h, −1 d e +1 d si sommano allo spostamento.
- **Imposta ora esatta**: inserisci la data e l'ora corrette. Con una foto di riferimento (la foto aperta, o la prima foto datata della selezione; non per "Seleziona tutta la vista") lo spostamento ne viene derivato e applicato a ogni foto selezionata. Senza riferimento (una foto senza data, "Seleziona tutta la vista", o una selezione senza foto datate) la data e l'ora inserite vanno solo alle foto senza una data di scatto utilizzabile; le foto datate mantengono la loro. Una singola foto senza data si apre in questa modalità.
- Lo spostamento deve essere diverso da zero e al massimo ±366 giorni.
- Un riepilogo indica lo spostamento ("1 h 30 min later") o l'ora impostata, e l'anteprima mostra i conteggi di modificate/saltate e le prime 20 marche temporali vecchie/nuove.
- **Applica correzione (N)** la applica. Se nel frattempo è cambiato qualcosa, un errore offre **Anteprima** per aggiornare.

**Che cosa cambia.**

- L'ora della fotocamera viene spostata così com'è: nessuna logica di fuso orario o ora legale.
- L'ora propria della fotocamera viene conservata. Prima della prima correzione di una foto, Facet la mette da parte; una correzione successiva non la sovrascrive mai. Nella sua pagina una foto corretta mostra **Ora corretta** con la correzione, ad esempio **(+3m)**, e sotto **Ora della fotocamera** (**non registrata** per una foto corretta prima che Facet la conservasse, finché una nuova scansione non la ricava dal file; per questo il file deve contenere una data diversa dalla correzione). Se una foto del genere è stata corretta due volte prima dell'aggiornamento, e tra le due è stato eseguito **Scrivi i metadati nel file**, il file contiene la prima correzione e la nuova scansione la registra come ora della fotocamera: Facet non può distinguere le due. La tabella di anteprima elenca l'ora della fotocamera di ogni foto.
- Ordinamento, filtri, cronologia, scene e raffiche usano l'ora corretta.
- Sono supportate solo date complete `YYYY:MM:DD HH:MM:SS` o `YYYY-MM-DD[T o spazio]HH:MM:SS`. Uno spostamento salta le date sconosciute, solo data, con fuso orario/sottosecondi e non valide; un'ora esatta impostata senza riferimento completa solo quelle e salta ogni foto datata.
- Le date corrette sopravvivono a nuove scansioni ed esportazioni incrementali del database della galleria.
- **Usa data del file** rimuove la correzione e rilegge il file. Nessuna data nel file significa data di scatto sconosciuta. Quando il file contiene una delle correzioni della foto, perché **Scrivi i metadati nel file** l'ha inserita, la foto riceve invece l'ora della fotocamera registrata. Se non ne è registrata nessuna, mantiene quella correzione come data e l'ora della fotocamera resta sconosciuta. Una foto che non aveva data prima della prima correzione torna senza data.
- Uno spostamento si aggiunge all'ora che la foto ha adesso. Quando alcune foto selezionate hanno già una correzione, l'anteprima dice quante, perché lo spostamento si aggiunge alla correzione precedente. Un'ora esatta inserita per una sola foto ne sostituisce l'ora, quindi non mostra questa nota.
- Applicare una correzione non scrive mai l'originale né cambia l'ora del file. L'esportazione XMP scrive `exif:DateTimeOriginal`; **Scrivi i metadati nel file** la scrive nell'XMP del file e non tocca il suo EXIF `DateTimeOriginal`, l'ora della fotocamera.
- Tutte le ore di scatto sono ore locali, con fuso orario sconosciuto.
- I gruppi di raffica e di serie non vengono ricalcolati; ripeti il rilevamento se ti serve raggrupparli di nuovo.

Endpoint: `POST /api/photos/capture_date/preview`, `POST /api/photos/capture_date/apply`, `DELETE /api/photo/capture_date?path=` — vedi [API.md](../API.md).

## Cronologia delle modifiche

Esamina e ripristina le modifiche recenti in tutta la libreria. In modalità di modifica, apri **Cronologia delle modifiche** dalla navigazione. Ogni voce indica cosa è cambiato e mostra fino a sei delle sue foto, che si aprono in una nuova scheda; espandila per vedere i campi modificati foto per foto. Scegli **Ripristina…**, poi **Ripristina** o **Annulla**. Un conflitto viene indicato su quella voce e non scrive nulla; un errore di caricamento offre Ricarica anziché fingere che la cronologia sia vuota.

- **Che cosa viene registrato:** GPS, date di scatto, decisioni di revisione, stelle, preferiti e pile manuali. Non tag manuali, file né riconoscimento dei volti. Un gruppo di selezione confermato è una sola voce, foto tenute e rifiutate insieme. Annullandola tornano i contrassegni, ma un gruppo di raffica o di foto simili resta segnato come esaminato e non torna nella pagina di selezione, a differenza di una scena, un bracketing o un panorama. Resta anche ciò che I miei gusti ha imparato dalla conferma.
- GPS e date di scatto sono valori condivisi della libreria. Decisioni di revisione, stelle e preferiti sono tuoi.
- L'elenco di attività dell'assistente è separato.
- **Limiti.** Le ultime **50 voci per account**, ciascuna fino a **1000 foto e 1 MiB** di valori. Le azioni di revisione filtrate più grandi vengono divise in parti; il ripristino ripristina una parte. Una sostituzione di pila può coprire fino a 2000 foto in una voce.
- La cronologia sopravvive a riavvii e aggiornamenti incrementali del database della galleria. Un'esportazione nuova/completa della galleria parte vuota. Non si sincronizza con un altro database.
- **Il ripristino è tutto o niente.** Viene rifiutato se il valore di una qualsiasi foto è cambiato da allora, anche se è stato rimesso com'era. La modifica privata di revisione di un altro account non blocca la tua. Anche nuove scansioni, importazioni e Annulla possono invalidare voci più vecchie. Le modifiche annullate dalla cronologia non contano: dopo aver annullato una modifica più recente, una modifica più vecchia delle stesse foto si può ancora ripristinare e poi ripetere.
- Una voce conta le sue foto eliminate o non più visibili a te; il ripristino riguarda le altre, e il suo messaggio dice quante sono rimaste fuori. Una pila o una foto raggruppata torna intera o non torna affatto, e una voce senza più foto non si può ripristinare.
- Un ripristino aggiunge una propria voce e segna l'originale come ripristinato.
- **Annulla e ripeti da tastiera.** In modalità di modifica, `Ctrl+Z` / `Cmd+Z` annulla la modifica più recente ancora in vigore. Una snackbar Annulla visibile o una decisione di selezione con il conto alla rovescia in corso viene prima, a meno che dopo non siano state valutate, contrassegnate o impilate foto. Le voci aggiunte da un annullamento vengono saltate. `Ctrl+Shift+Z` / `Cmd+Shift+Z` rimette l'ultima modifica annullata. Una modifica in corso di salvataggio viene salvata prima; se il salvataggio non riesce o dura più di 15 secondi, non viene annullato nulla. Una nuova modifica chiude la catena del ripeti, e `Ctrl+Shift+Z` non fa nulla mentre è visibile una snackbar Annulla o è in corso il conto alla rovescia di una decisione di selezione. Una voce suddivisa in parti viene annullata una parte per pressione, e il messaggio dice quante foto restano. Le pressioni rapide vengono eseguite una dopo l'altra; una nuova modifica scarta quelle ancora in attesa, così non la annullano. Annullamento e ripetizione attendono il server per 15 secondi al massimo. Poi le pressioni in attesa vengono scartate, le nuove modifiche salvate, e un messaggio con **Mostra cronologia** dice che Facet non sa se la modifica è stata annullata. Se la modifica più recente non si può ripristinare, il tasto non cambia nulla e non passa a una modifica più vecchia: un messaggio ne dice il motivo e **Mostra cronologia** apre questo elenco. Viene saltata solo una voce senza più foto. Una modifica che per l'orologio del server risale a più di 12 ore fa, o registrata da una versione precedente di Facet, apre invece questo elenco, dove puoi ancora ripristinarla. La galleria si aggiorna dopo ogni ripristino. Anche **Annulla** nella snackbar di una modifica di gruppo o di una pila conta qui: un altro `Ctrl+Z` passa alla modifica precedente e `Ctrl+Shift+Z` rimette la modifica annullata. In sola lettura i tasti non fanno nulla.

### Elaborazione e ricevute

Apri **Ricevute di elaborazione ed esportazione** dal sottomenu **Attività e diagnostica** del menu utente per esaminare le operazioni in background supportate, gli ID delle ricevute, lo stato effettivo e i conteggi degli elementi. Le attività completate con elementi incompiuti mantengono questa precisazione; non viene inventata una posizione in coda. L’annullamento ha effetto tra un file e l’altro. Riprova ripete l’operazione supportata per gli elementi non riusciti, non un’azione diversa. Un errore nella lettura dello stato offre un modo per recuperare. Le esportazioni di file mantengono le proprie anteprime e verifiche della destinazione e della titolarità; le ricevute descrivono scritture già tentate, non garantiscono che scritture di file separate siano globalmente atomiche.

## Volti senza nome

Trova i volti non assegnati e i gruppi di persone senza nome: `Filtri → Persone → Volti senza nome` (`faces_need_names=true`). Usa + per assegnare un volto, o dai un nome a un gruppo in Persone. Le foto senza volti rilevati sono escluse.

Gli utenti in sola lettura possono sfogliare questo filtro; assegnare o dare un nome richiede l'accesso di modifica.

## Assegnare persone

Il selettore **Assegna volto a persona** elenca per prime fino a 12 persone che hai assegnato di recente in questo browser (per identità connessa). Le altre persone con nome seguono per numero di volti nelle foto che puoi vedere. Ricerca e paginazione coprono tutti.

- Una persona diventa recente solo dopo un'assegnazione riuscita o il salvataggio di un volto manuale.
- Vengono memorizzati in locale solo gli ID delle persone. Disconnettersi cancella l'elenco.

## Aggiorna metadati e anteprima

Rileggi i metadati di una foto e ricostruisci la sua anteprima senza una nuova scansione completa. Annotazioni manuali, valutazioni, volti e punteggi IA restano. Gli originali non vengono mai scritti. Riscansiona se i pixel modificati richiedono nuovi punteggi o un nuovo rilevamento dei volti.

- Fino a 100 foto selezionate; le selezioni dell'intera vista non sono supportate.
- I valori di origine mancanti non cancellano quelli memorizzati. Senza `exiftool`, viene aggiornata solo l'anteprima.
- Un file RAW che ha perso più di 8 KB dalla scansione ma mostra la stessa immagine non viene aggiornato: probabilmente è stato troncato da una copia interrotta. Copialo di nuovo. Se un programma ha ridotto il file completo, scansiona la sua cartella con `--force`.
- GPS e date manuali vengono mantenuti.
- Viene rifiutato mentre è in corso un altro lavoro sulla libreria; riprova più tardi.
- Ogni foto viene salvata separatamente; il nuovo tentativo elabora i fallimenti.
- Fino alla successiva scansione, gli istogrammi usano la nuova anteprima e la ricerca per somiglianza di colore salta la foto.
- Se è cambiata l'immagine stessa, la prossima scansione della sua cartella valuta di nuovo la foto. Fino ad allora non viene mostrata alcuna dimensione del file.
