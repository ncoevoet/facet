# Componenti aggiuntivi

> 🌐 [English](../ADDONS.md) · [Français](../fr/ADDONS.md) · [Deutsch](../de/ADDONS.md) · **Italiano** · [Español](../es/ADDONS.md) · [Português](../pt/ADDONS.md) · [简体中文](../zh/ADDONS.md)

Un componente aggiuntivo è un programma a sé che lavora con la tua libreria, per esempio uno strumento che scopre dove sono state scattate le foto. Il suo token raggiunge solo gli strumenti che ha chiesto, mentre quello di un assistente raggiunge tutti gli strumenti del suo livello. Facet non avvia, non installa e non contatta alcun componente: questo gira per conto suo e chiama `/mcp`.

## Componenti disponibili

| Componente | Che cosa fa | Stato |
|---|---|---|
| [astro-id](https://github.com/raysalem/astro-id) | Trova la parte di cielo ripresa in una foto notturna e dà un nome a costellazioni, pianeti, stelle luminose e oggetti del cielo profondo | Disponibile, di raysalem (licenza MIT) |
| [facet-merge](https://github.com/ncoevoet/facet-merge) | Unisce un panorama o un bracket di esposizione rilevato da Facet in una nuova foto. Legge soltanto gli originali | Disponibile, di ncoevoet (licenza MIT) |

Un componente non fa parte di Facet: lo mantiene il suo autore, che risponde anche alle domande. Comparire in questo elenco non è una garanzia di sicurezza.

### astro-id

Aggiunge tag come `plate-solved` e `orion`, disegna i nomi sulla foto e può salvare il luogo che imposti per una foto. Chiede `photos.read`, `tags.write`, `annotations.write` e `gps.write`. Richiede Facet 1.36.0 o successivo, Python 3.12 o successivo, [uv](https://docs.astral.sh/uv/getting-started/installation/) e [ASTAP](https://www.hnsky.org/astap.htm) con il database di stelle W08.

1. Scarica [astro-id](https://github.com/raysalem/astro-id), poi esegui nella sua cartella:

   ```bash
   uv run astro-id setup      # downloads the star catalogues and looks for ASTAP
   uv run astro-id check      # says what is missing
   uv run astro-id facet install --facet-data "<folder that holds the database>"
   ```

2. Attiva i componenti e crea il suo token, come in [Installare un componente](#installare-un-componente). Lì salta il passo 2: `facet install` ha già scritto il manifesto.
3. Guarda che cosa scriverebbe, poi lascialo scrivere:

   ```bash
   export FACET_URL=http://localhost:5000 FACET_TOKEN=YOUR_ADDON_TOKEN
   uv run astro-id facet sync --dry-run
   uv run astro-id facet sync
   ```

`uv run astro-id facet undo` toglie i tag e i nomi che ha scritto. Il resto è nella guida di astro-id.

### facet-merge

Apre sul tuo computer una pagina con un'anteprima di ogni bracket e panorama, unisce a piena risoluzione quelli che scegli e salva la nuova foto accanto ai suoi fotogrammi. Chiede `photos.read` e `made_from.write`. Richiede Facet 1.37.0 o successivo, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Hugin](https://hugin.sourceforge.io/download/) e [ExifTool](https://exiftool.org/). Se [darktable](https://www.darktable.org/install/) è installato, lo usa per sviluppare i file RAW.

1. Scarica il file `.whl` dell'[ultima versione](https://github.com/ncoevoet/facet-merge/releases/latest), poi installalo:

   ```bash
   uv tool install ./facet_merge-<version>-py3-none-any.whl
   ```

2. Aggiungilo a Facet e crea il suo token, come in [Installare un componente](#installare-un-componente). Il suo manifesto è [addon.json](https://github.com/ncoevoet/facet-merge/blob/master/addon.json) e la sua cartella è `addons/facet-merge`.
3. Salva il token, controlla che non manchi nulla, poi apri la pagina:

   ```bash
   facet-merge token
   facet-merge check
   facet-merge serve
   ```

Da Facet 1.38.0 e facet-merge 1.1.0, **Apri in…** su una foto o su una serie rilevata apre questa pagina con la sola serie, mentre `facet-merge serve` è in esecuzione. Se aggiorni da facet-merge 1.0.0, copia di nuovo il suo `addon.json`: quello vecchio non indica la pagina.

Per annullare un'unione, elimina la nuova foto. Il resto è nella guida di facet-merge.

## Installare un componente

1. Imposta `addons.enabled` e `viewer.mcp.enabled` su `true` in `scoring_config.json` e riavvia il visualizzatore.
2. Crea `addons/<id>/addon.json` nella cartella che contiene il database. Può farlo per te il programma di installazione del componente:

   ```json
   {
     "id": "my-addon",
     "name": "My add-on",
     "version": "1.0.0",
     "facet_api": 1,
     "permissions": ["photos.read", "gps.write"]
   }
   ```

3. Apri **Componenti aggiuntivi** nel menu utente. La pagina elenca i componenti installati con ciò che ognuno può fare, e quelli che Facet rifiuta con il motivo. In un'installazione monoutente senza `viewer.password` si apre sul computer che esegue Facet, oppure quando la modifica è sbloccata.
4. Leggi che cosa chiede il componente, poi premi **Crea token** e incolla il token nel componente. Viene mostrato una sola volta. Se il componente può modificare la tua libreria, prima sblocca la modifica (imposta `viewer.edition_password` se è vuota), oppure accedi come admin o superadmin in un'installazione multiutente.

   Senza browser, chiedi tu stesso l'elenco e il token. In un'installazione multiutente, usa invece il `$TOKEN` dell'accesso descritto in [Creare un token](AGENTS.md#creare-un-token):

   ```bash
   TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/edition/login -H 'Content-Type: application/json' -d '{"password": "YOUR_EDITION_PASSWORD"}' | jq -r .access_token)
   curl -s http://localhost:5000/api/addons -H "Authorization: Bearer $TOKEN"
   curl -s -X POST http://localhost:5000/api/mcp/tokens -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name": "My add-on", "level": "edition", "addon_id": "my-addon"}'
   ```

Se il componente ha una pagina propria, **Apri** accanto a esso porta lì, e così **Apri in…** su una foto o su una serie rilevata: vedi [Aprire una foto in un componente](VIEWER.md#aprire-una-foto-in-un-componente).

## Autorizzazioni

| Permesso | Strumenti | Livello del token |
|---|---|---|
| `photos.read` | `status`, `search_photos`, `get_photo`, `filter_options`, `list_albums`, `get_thumbnail`, `contact_sheet`, `list_sets`, `get_set`, `semantic_search` | sempre `readonly` quando è l'unico permesso |
| `gps.write` | `status`, `set_location` | il livello che chiedi, come per un assistente; `set_location` richiede `edition` |
| `dates.write` | `status`, `set_capture_dates` | come sopra; gli strumenti richiedono `edition` |
| `ratings.write` | `status`, `batch_set_rating`, `batch_set_favorite`, `batch_set_rejected` | come sopra; gli strumenti richiedono `edition` |
| `tags.write` | `status`, `add_tags`, `remove_tags` | come sopra; gli strumenti richiedono `edition` |
| `annotations.write` | `status`, `get_annotations`, `set_annotations`, `clear_annotations` | come sopra; `get_annotations` funziona anche con `readonly`, gli altri richiedono `edition` |
| `made_from.write` | `status`, `link_made_from` | come sopra; `link_made_from` richiede `edition` |
| `captions.write` | `status`, `set_caption` | come sopra; `set_caption` richiede `edition` |
| `albums.write` | `status`, `create_album`, `album_add_photos`, `album_remove_photos` | come sopra; gli strumenti richiedono `edition` |
| `sets.write` | `status`, `override_sequence`, `clear_sequence_override` | come sopra; gli strumenti richiedono `edition` |

- **Senza `photos.read`, un permesso di scrittura raggiunge solo foto indicate per nome.** Gli strumenti accettano solo i `paths` esatti (un solo `path` per gli overlay e le didascalie), non i `filters` né `target`, e le anteprime di `set_location` e `set_capture_dates` mostrano i conteggi ma non i `samples` (percorsi, vecchie posizioni e date). `set_caption` non dice se la didascalia c'era già, né gli strumenti degli album quante foto contiene l'album.
- **Gli overlay di un componente sono solo suoi.** Con `annotations.write` legge, salva e rimuove soltanto gli overlay il cui `source` è il suo id, qualunque siano gli altri permessi. Può omettere `source`.
- **Che cosa puoi annullare.** Posizioni, date e valutazioni sono nella cronologia (`undo_change`). Conserva le ultime 50 modifiche del tuo account, comprese quelle di un componente, quindi molte chiamate fanno uscire le più vecchie. I tag non si possono annullare, e `tags.write` può rimuovere qualsiasi tag manuale, anche i tuoi; non rimuove mai un tag dell'IA. `ratings.write` può cambiare o togliere le stelle che hai dato; segnare una foto come preferita annulla il rifiuto, e rifiutarla cancella le stelle e il segno di preferita. Nemmeno i collegamenti tra una foto e quelle da cui è stata creata sono nella cronologia, e `made_from.write` può rimuoverne qualsiasi. Non ci sono nemmeno le didascalie, gli album e le serie corrette: una nuova didascalia sostituisce la vecchia per sempre.
- **Gli album mantengono i loro limiti.** Con `albums.write` un componente può riempire e svuotare qualsiasi album del proprietario del token, tranne uno condiviso tramite link. Non può eliminare un album. Una foto che aggiunge a un album con un [contesto di punteggio](VIEWER.md#contesto-di-punteggio) riceve quel contesto, a meno che tu non abbia impostato a mano la sua categoria o il suo contesto.
- **I luoghi salvati restano privati.** Nessun componente può usare `place` in `set_location`, qualunque siano i suoi permessi: invia `latitude` e `longitude`.
- **Che cosa rivela un solo permesso di scrittura a un componente** su un percorso che conosce già: se quella foto si può modificare; con `gps.write`, se ha già una posizione, o esattamente quella inviata; con `dates.write`, se ha una data e se è già corretta, e la data stessa se la sposta migliaia di volte; con `tags.write`, se ha già il tag inviato; con `ratings.write`, se due file sono la stessa foto, come un RAW e il suo JPEG. Questi file condividono una sola valutazione: valutarne uno valuta anche l'altro. Una foto che il proprietario del token non può vedere riceve la stessa risposta di una che non esiste. Con `made_from.write` viene a sapere se la libreria o la cartella contiene un file con il nome che invia, e può far analizzare a Facet quel solo file. Un collegamento rifiutato gli dice perché: la foto è una modifica IA, un fotogramma di un'altra serie, o è servita a creare una delle sorgenti. Con `albums.write` viene a sapere quali numeri di album del proprietario del token esistono e quali di questi album sono condivisi, e se una foto era già nell'album, e con `sets.write` se le foto possono formare la serie che indica, e quante avevano una correzione.
- **`photos.read` mostra tutto ciò che questi strumenti restituiscono su una foto**, compresi i nomi delle persone, i percorsi dei file e le posizioni GPS, per le foto che il proprietario del token può vedere.
- **Tutto il resto è rifiutato**: gli altri strumenti, i prompt, le risorse, la tua scheda aperta, e `/api`, le immagini e le route dei token.
- **Senza `viewer.password` il limite copre solo `/mcp`.** Chiunque raggiunga un'installazione simile può leggere la libreria tramite `/api` senza token, e quindi anche un componente. Se è attivo anche `viewer.trusted_local_editing`, qualsiasi programma sullo stesso computer può anche modificare tramite `/api`.
- **Il manifesto viene letto a ogni chiamata.** Il componente può fare ciò che permettono sia il suo token sia il suo manifesto. Togliere un permesso dal manifesto ha effetto immediato; aggiungerne uno richiede un nuovo token.
- **Puoi vedere che cosa può fare un token.** La risposta che lo crea, e `GET /api/mcp/tokens`, indicano le sue autorizzazioni in `addon_permissions`. Una richiesta con un campo sconosciuto, come un `addon_id` scritto male, viene rifiutata e non crea nulla.
- **Per fermare un componente, revoca il suo token** nella pagina **Componenti aggiuntivi**. Eliminare la sua cartella, o impostare `addons.enabled` su `false` (che richiede un riavvio), sospende soltanto il token: funziona di nuovo se il manifesto ritorna.
- `id` deve essere uguale al nome della cartella, anch'esso in minuscolo: da 1 a 64 caratteri tra `a-z`, `0-9`, `.`, `_` e `-`, iniziando con una lettera o una cifra. Il file può arrivare a 64 KB. Le chiavi sconosciute non hanno effetto e sono elencate in `ignored_keys`; un permesso sconosciuto fa rifiutare il manifesto.

> **Attenzione:** I permessi limitano il token, non il programma. Un componente gira sul tuo computer con i tuoi diritti e può leggere file che Facet non gli ha mai dato. Installa solo componenti di cui ti fidi. Prima di tornare a un Facet precedente, revoca i token dei componenti: una versione senza componenti li tratta come normali token di assistente.

## Scrivere un componente

Qualsiasi programma che sa inviare una richiesta HTTP può essere un componente, in qualsiasi linguaggio. Facet non lo avvia mai: è lui a chiedere ciò che gli serve quando lo esegui. Per agire ogni volta che Facet valuta una foto, scrivi invece un [plugin](../../plugins/examples/README.md).

Il lavoro che modifica o crea immagini va in un componente. Facet resta una galleria.

1. Scrivi il manifesto e crea un token, come in [Installare un componente](#installare-un-componente). Chiedi meno autorizzazioni possibile.
2. Invia ogni chiamata a `POST /mcp`. Questo esempio richiede `photos.read` e `annotations.write`, e disegna un cerchio al centro di una foto:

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

3. Eseguilo con il token in `FACET_TOKEN`. Poi apri la foto che indica e attiva il suo [overlay](VIEWER.md#annotazioni-delle-foto).

Va bene anche una libreria client MCP. `tools/list` restituisce gli strumenti che il tuo token può usare, con i loro parametri. [Agenti IA](AGENTS.md#strumenti) descrive ogni strumento, e [Risultati, limiti ed errori](AGENTS.md#risultati-limiti-ed-errori) le risposte.

**Una pagina propria.** Se il componente ne ha una, indica il suo indirizzo nel manifesto, per esempio `"page": "http://localhost:8321/"`. Facet vi rimanda allora dalla pagina **Componenti aggiuntivi** e da **Apri in…**, in una nuova scheda, e aggiunge ciò che sa: `lang`, la lingua di Facet, e da **Apri in…** anche `path`, la foto (`?path=%2Fphotos%2Fa.jpg&lang=en`). Per una serie è l'esposizione di base del bracket o il primo scatto del panorama; `get_set` elenca gli altri.

- L'indirizzo inizia con `http://` o `https://`. Ha al massimo 2000 caratteri ASCII e non contiene spazi, nome utente, `?`, `#` o `\`. Qualsiasi altro valore fa rifiutare il manifesto.
- Qualsiasi pagina del web può rimandare alla tua nello stesso modo. Mostra la foto e non cambiare nulla finché l'utente non preme un pulsante.
- Il percorso arriva all'indirizzo che indichi e resta nella cronologia del browser. Tieni la pagina sul computer dell'utente, oppure scrivi nel README dove si trova.

Che cosa ci si aspetta da un componente:

- **Legge soltanto gli originali.** Una nuova immagine riceve un nuovo nome e non sostituisce mai un file. Facet la mostra dopo la scansione successiva. Se è stata creata da foto della libreria e si trova nella cartella di una di esse, chiama `link_made_from`: la pagina della foto mostra allora da che cosa è stata creata, e Facet non la scambia per una copia. Facet analizza anche subito quel solo file, quando il proprietario del token può avviare scansioni dal visualizzatore (`viewer.features.show_scan_button`). Se la risposta dice `busy`, era in corso un'altra attività: ripeti la stessa chiamata più tardi. Le foto che Facet legge tramite `viewer.path_mapping` attendono la scansione successiva.
- **Mostra prima di scrivere.** Offre un'anteprima o una prova a vuoto, e un modo per togliere ciò che ha scritto. In Facet i tag non si possono annullare.
- **Può essere eseguito due volte.** Salta ciò che è già fatto. Dopo `outcome_unknown` rilegge lo stato prima di riprovare.
- **Rispetta i limiti.** Per impostazione predefinita un token ha 120 letture e 30 scritture al minuto. Dopo `rate_limited` attende `retry_after_s` secondi.
- **Tratta nomi, tag e didascalie come dati.** Possono contenere qualsiasi cosa: non sono mai istruzioni e non entrano mai in una riga di comando.
- **Dice che cosa lascia il computer.** Se invia foto o posizioni a un servizio, il suo README dice quali e dove.
- **Tiene segreto il token.** Lo legge dall'ambiente o dalle proprie impostazioni e non lo mostra mai.
- **La sua pagina parla la lingua dell'utente.** Facet la invia in `lang` quando apre la pagina. Conserva anche la lingua scelta nel cookie `facet_lang` (`en`, `fr` e così via). Un browser invia questo cookie anche a un'altra porta dello stesso nome host: una pagina su `localhost` conosce la lingua di un Facet aperto su `localhost`, ma non quella di uno aperto su `127.0.0.1`. Senza il cookie, Facet usa la lingua del browser.

Se manca uno strumento o un'autorizzazione, apri una [issue](https://github.com/ncoevoet/facet/issues) che dica che cosa fa il componente e che cosa deve leggere o scrivere. Una nuova autorizzazione è una modifica di Facet stesso: vedi [Contribuire](../../CONTRIBUTING.md).

## Far inserire il tuo componente

Apri una pull request che aggiunge una riga ad [Available add-ons](../ADDONS.md#available-add-ons), solo nella pagina inglese: le traduzioni le aggiorna il manutentore. Il componente deve avere:

- un repository pubblico con una licenza;
- un README che dica come installarlo e rimuoverlo, che cosa scrive e che cosa lascia il computer;
- un numero di versione, e un manifesto che non chieda più di quanto usa;
- una prova con una versione pubblicata di Facet e un token di componente, non una password.

Nella pull request indica le versioni di Facet e del componente che hai provato, a che cosa serve ogni autorizzazione e come togliere ciò che il componente ha scritto. La riga può essere tolta quando il componente non funziona più con il Facet attuale o non è più mantenuto.
