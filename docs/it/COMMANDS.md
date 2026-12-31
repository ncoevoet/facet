# Riferimento dei comandi

> 🌐 [English](../COMMANDS.md) · [Français](../fr/COMMANDS.md) · [Deutsch](../de/COMMANDS.md) · **Italiano** · [Español](../es/COMMANDS.md) · [Português](../pt/COMMANDS.md) · [简体中文](../zh/COMMANDS.md)

[Codici di uscita](#codici-di-uscita) · [Scansione](#scansione) · [Anteprima ed esportazione](#anteprima-ed-esportazione) · [Operazioni di ricalcolo](#operazioni-di-ricalcolo) · [Riconoscimento facciale](#riconoscimento-facciale) · [Gestione delle miniature](#gestione-delle-miniature) · [Diagnostica](#diagnostica) · [Informazioni sui modelli](#informazioni-sui-modelli) · [Ottimizzazione dei pesi](#ottimizzazione-dei-pesi-confronto-a-coppie) · [Configurazione](#configurazione) · [Tagging](#tagging) · [Validazione del database](#validazione-del-database) · [Manutenzione del database](#manutenzione-del-database) · [Visualizzatore web](#visualizzatore-web) · [Flussi di lavoro comuni](#flussi-di-lavoro-comuni)

> Tag dei requisiti usati di seguito: `[GPU]` · `[8gb/12gb/16gb/24gb]` / `[12gb/16gb/24gb]` / `[24gb]` (profilo VRAM). Vedi la [matrice delle funzionalità](INSTALLATION.md#requisiti-delle-funzionalità).

> **Usi Docker?** Ogni comando `python facet.py …` e `python database.py …` qui sotto diventa `docker compose exec -u facet facet python facet.py …`. Indica i percorsi come li vede il container (`/data/photos/...`), non il percorso dell'host. Vedi [Comandi di uso quotidiano](INSTALLATION.md#comandi-di-uso-quotidiano).

## Codici di uscita

I supervisori devono interpretare lo stato insieme al comando eseguito.

| Codice | Significato |
|------|---------|
| `0` | Successo, inclusa una scansione senza nulla di nuovo da elaborare. |
| `1` | Un errore di prerequisito o di esecuzione, incluso un file di blocco inutilizzabile. |
| `2` | Argomenti non validi rifiutati dal parser della riga di comando, oppure un piano di ripetizione non valido. Per `validate_db.py --auto-fix`, una riparazione è fallita. |
| `3` | Con `--copy-keepers`, una copia è fallita o ogni foto da conservare è stata saltata, anche in anteprima. Con `validate_db.py`, restano dei problemi. |
| `4` | La scansione aveva foto da elaborare ma non ne ha salvata nessuna: ogni file è fallito o un modello richiesto non è mai stato caricato. Una scansione il cui thread GPU è morto, o un `--pass` che la licenza commerciale rifiuta, termina invece con `1`. |
| `5` | La scansione non ha potuto leggere nessuna delle radici indicate. |
| `75` | Un altro lavoro tiene il blocco della libreria. Riprova più tardi. |
| `130` | Una scansione, un aggiornamento delle miniature o uno scambio di stack Immich è stato interrotto. |

## Scansione

| Comando | Descrizione |
|---------|-------------|
| `python facet.py /path` | Scansiona una directory (multi-pass, rilevamento automatico della VRAM) |
| `python facet.py /path --force` | Ricalcola i punteggi di tutti i file, anche di quelli non modificati e di un RAW scansionato prima che accanto ci fosse un JPEG o HEIF con lo stesso nome |
| `python facet.py <file> --ai-edit` | Valuta e aggiunge la didascalia solo a questi nuovi file: una modifica IA importata va nella raffica del suo originale, una foto creata da altre con un componente resta da sola; salta i passaggi su tutta la libreria (usato dall'importazione delle modifiche IA e da `link_made_from`) |
| `python facet.py /path --single-pass` | Carica tutti i modelli in una volta; solo `legacy`/`8gb` (vedi [Modalità di elaborazione](#modalità-di-elaborazione)) |
| `python facet.py /path --pass quality` | Esegue solo la valutazione qualità TOPIQ |
| `python facet.py /path --pass quality-iaa` | Esegue solo la valutazione del merito estetico TOPIQ IAA |
| `python facet.py /path --pass quality-face` | Esegue solo la valutazione qualità TOPIQ NR-Face |
| `python facet.py /path --pass quality-liqe` | Esegue solo la diagnosi qualità + distorsioni LIQE |
| `python facet.py /path --pass tags` | Esegue solo il tagging (il modello dipende dal profilo VRAM) |
| `python facet.py /path --pass composition` | Esegue solo il rilevamento dei modelli compositivi SAMP-Net |
| `python facet.py /path --pass faces` | Esegue solo il rilevamento dei volti InsightFace |
| `python facet.py /path --pass embeddings` | Esegue solo l'estrazione degli embedding CLIP/SigLIP (non scrive tag) |
| `python facet.py /path --pass saliency` | Esegue solo il rilevamento della salienza del soggetto BiRefNet |
| `python facet.py /path --db custom.db` | Usa un file di database personalizzato |
| `python facet.py /path --config my.json` | Usa una configurazione di punteggio personalizzata |
| `python facet.py --resume` | Riprende l'ultima scansione interrotta, fallita o terminata in modo anomalo |
| `python facet.py --retry-failed` | Rielabora i file falliti nell'ultima scansione (`--retry-failed all` per ogni esecuzione) |
| `python facet.py /path --force-since 2026-01-01` | Come `--force`, solo per le foto scansionate l'ultima volta prima della data |
| `python facet.py /path --watch` | Riscansiona quando compaiono nuove foto, dopo 30 s di quiete (`--watch-debounce N`). Elenca anche le cartelle ogni 600 s per trovare le foto scritte da un altro computer (`--watch-poll N`, `0` = disattivato). `pip install watchdog` per accorgersi subito delle modifiche locali |
| `python facet.py /path --force-low-space` | Salta il controllo dello spazio libero prima della scansione |
| `python facet.py /path --force-library-lock` | Esegue anche se un altro lavoro tiene il blocco della libreria. Non sicuro: due lavori che scrivono insieme possono perdere risultati |

Durante un’importazione continua, un percorso stabile da un intervallo intero può avviare una scansione dopo quattro intervalli (120 secondi per impostazione predefinita). Una scansione avviata da modifiche e non riuscita viene ritentata, senza nuovi eventi, dopo uno e poi due intervalli, fino al limite di tre errori. Ogni foto ancora in attesa all’avvio di una scansione ne è esclusa e viene scansionata più tardi; vale anche per la scansione iniziale e i suoi nuovi tentativi. Una scansione iniziale non riuscita viene ritentata allo stesso modo e mantiene le opzioni iniziali, incluso `--force`.

**Foto modificate e sostituite.** Una scansione confronta la dimensione di ogni file noto con quella salvata. Se è diversa, Facet apre il file e confronta l'immagine con la miniatura salvata. Se sono cambiati solo i metadati (valutazioni o parole chiave scritte da Lightroom, digiKam o Facet), i punteggi restano e viene salvata solo la nuova dimensione. Se è cambiata l'immagine, la foto riceve nuovi punteggi; restano stelle, preferiti, album, tag manuali, didascalie, luoghi e date manuali e categorie imposte. Un file illeggibile, o modificato negli ultimi 10 secondi, aspetta la scansione successiva. Se un programma ha scritto metadati in migliaia di file, la scansione successiva apre ciascuno una volta; puoi fermarla e ripetere la scansione più tardi. Non vengono notate un'altra immagine con esattamente la stessa dimensione in byte e le foto senza dimensione salvata (`--backfill-exif-meta` la salva, ma così vengono notate solo le modifiche successive; per le foto modificate prima, scansiona la loro cartella con `--force`). Un file RAW conta come modificato solo se mostra un'altra scena o se è cresciuto di oltre 32 KB, per esempio quando una scansione ha trovato una copia a metà. Un file RAW che ha perso più di 8 KB e mostra ancora la stessa scena è stato troncato: mantiene i suoi punteggi e ogni scansione lo ricontrolla. Se un programma ha ridotto il file completo, scansiona la sua cartella con `--force`. `--pass`, `--force-since` e `--retry-failed` saltano questo controllo; `--dry-run` conta solo i file. Su un'unità che risponde lentamente, come una cartella di rete o un'unità Windows usata da Linux o Docker, la scansione può saltare questo controllo per tutti i file e lo segnala; dopo le modifiche scansiona la cartella con `--force`.

**`--resume`** recupera anche una scansione terminata da un crash, da memoria esaurita o da un'interruzione di corrente: un'esecuzione ancora contrassegnata come `running` il cui heartbeat è più vecchio di `processing.scan_stale_seconds` (predefinito 120). Riutilizza le directory di quell'esecuzione. Con `--force`, salta i file già rivalutati dall'inizio dell'esecuzione (con `--pass`, solo le foto aggiunte da quell'esecuzione). Rifiuta di partire se un'altra scansione sembra attiva.

Senza percorsi espliciti, `--resume` ignora le esecuzioni senza directory di scansione riutilizzabili, inclusi i tentativi basati su elenchi di lavoro. Se non resta alcuna scansione di directory da riprendere, specifica le directory oppure usa `--retry-failed` per riprovare sui singoli file.

**Sospensione.** Durante una scansione, o un altro comando che tiene il blocco della libreria, Facet impedisce a un PC Windows o a un Mac di andare in sospensione da solo; lo schermo può comunque spegnersi. Questo vale solo se il computer è collegato alla rete elettrica quando il comando parte. Mentre `--watch` attende nuove foto, il computer può andare in sospensione. Su Linux e in Docker, Facet non cambia nulla nella sospensione.

**Codici di uscita per i supervisori.** `0` significa che la scansione è stata eseguita (o non ha trovato nulla di nuovo); `4` che aveva foto da elaborare e non ne ha salvata nessuna; `5` che non ha mai visto la libreria — ogni radice di scansione è assente o illeggibile (un mount di rete morto), così una scansione pianificata fallisce in modo evidente invece di riportare «nessun nuovo file»; `1` copre anche il crash del thread di scoring a metà passata — le foto che non ha raggiunto sono registrate come fallimenti di scansione; `--retry-failed` le completa; `75` che il blocco della libreria è tenuto da un altro lavoro. `--watch` non considera `4` né un successo né un errore, e ogni altro codice di uscita diverso da zero tranne `75` conta per il limite di errori consecutivi oltre il quale rinuncia. Una scansione avviata da modifiche che supera il generoso limite di 6 ore viene terminata e conta come un fallimento, così un sottoprocesso bloccato non può impedire alla sorveglianza di rinunciare; la scansione iniziale ne è esente, perché una prima sorveglianza su una libreria grande (o un `--force` iniziale) dura legittimamente di più. `--watch` inoltra `--force-since`, `--single-pass` e `--pass` a ogni scansione che avvia, e `--force` solo alla scansione iniziale (forzare ogni scansione attivata da una modifica rivaluterebbe ogni volta l'intera libreria); le liste di lavoro una tantum `--retry-failed` e `--retry-plan` sono rifiutate con `--watch`, che richiede inoltre almeno un percorso da osservare. Gli errori di risoluzione dei percorsi o di permesso rendono indisponibile solo la radice interessata. Se la scansione iniziale di sorveglianza trova il blocco occupato, riprova dopo l’intervallo di debounce senza attendere eventi sui file e mantiene le opzioni iniziali, incluso `--force`; le scansioni successive attivate dagli eventi restano incrementali.

La modalità di sorveglianza si accorge delle nuove foto in due modi. Con il pacchetto opzionale `watchdog`, il sistema segnala ogni modifica appena avviene. Un’unità di rete (SMB, NFS o un’unità Windows in WSL) non segnala ciò che scrive un altro computer, perciò la sorveglianza elenca anche le cartelle ogni 10 minuti: una foto del genere viene trovata entro questo tempo. Ogni nuova foto viene scansionata quando dimensione e data non sono più cambiate per il periodo di quiete. `--watch-poll SECONDS` cambia l’intervallo; `0` disattiva l’elenco e richiede `watchdog`. Un intervallo breve interroga più spesso il server e può tenere sveglio un disco a riposo. Dopo una scansione completa, ogni scansione successiva guarda solo nelle cartelle con foto nuove o modificate; i passaggi che la seguono coprono sempre l’intera libreria. Una foto nuova o modificata avvia di nuovo una scansione di tutte le cartelle quando l’ultima scansione completa risale a più di un giorno prima, dopo una scansione fallita o che non ha salvato nulla, e dopo che una cartella sorvegliata, o una cartella con foto già viste, non è stata leggibile. Una foto modificata su un altro computer può quindi attendere quella scansione, se nella sua cartella non arriva nessuna nuova foto. Con `--watch-poll 0`, ogni scansione guarda in tutte le cartelle.

Senza `watchdog`, come nell’immagine Docker, la sorveglianza funziona solo con l’elenco e lo segnala all’avvio. Se una cartella non si può sorvegliare (per esempio per il limite inotify del sistema) o la sua sorveglianza si interrompe in seguito, ne viene indicato il percorso e subentra l’elenco; con `--watch-poll 0`, riavvia la sorveglianza per sorvegliare di nuovo quella cartella. L’elenco riprende anche una cartella che sparisce e poi ritorna, e le sue vecchie foto non contano come nuove; una nuova foto sfuggita nel frattempo viene letta dalla prossima scansione che parte. Una foto ancora in fase di copia all’avvio conta come già presente, quindi la prima scansione può leggerla incompleta. Un’unità di rete che si blocca ferma tutte le cartelle finché non risponde. La sorveglianza termina con il codice `1` se all’avvio nessuna cartella è leggibile; con `--watch-poll 0`, anche quando non resta nessuna cartella sorvegliata.

### Registrazione delle scansioni

Facet registra ogni scansione (stato, modalità, directory, contatori) e ogni errore per singolo file. Ctrl+C contrassegna l'esecuzione come `interrupted`, così `--resume` può riprenderla. Una scansione interrotta termina con codice di uscita 130. I file falliti vengono elencati e ritentati solo con `--retry-failed`. Se una scansione completa successiva salva una di queste foto, la foto esce dall'elenco al termine della scansione. Il visualizzatore mostra l'avanzamento della scansione dalle righe `@FACET_PROGRESS` della CLI. Una scansione che non ha salvato nessuna foto termina con il codice 4 (tutti i file sono falliti, per esempio perché un modello richiesto non si è caricato); una scansione senza nulla da fare termina con 0 a meno che ogni radice di scansione sia assente o illeggibile (codice 5, vedi sopra), e `--watch` continua a osservare dopo un codice 4. Una scansione saltata perché un altro lavoro tiene il blocco della libreria termina con il codice 75; `--watch` non la conta come errore e riprova il lotto dopo il successivo periodo di quiete. Dopo 3 scansioni fallite consecutive, inclusa quella iniziale, `--watch` si ferma e termina con il codice 1.

**Quando una scansione si ferma dopo aver salvato le foto.** I passi sull'intera libreria (raffiche, bracketing e panorami, tag, momenti, junk, vettori) vengono eseguiti dopo l'ultima foto. Se una scansione viene fermata o si blocca prima che siano finiti, la scansione successiva li esegue, anche se non trova foto nuove o non riesce a salvarne nessuna (in tal caso termina comunque con il codice `4`). Quell'esecuzione compare come `post-scan` nelle scansioni registrate del visualizzatore. Se quell'esecuzione stessa fallisce (codice 1) o va in crash, le scansioni successive che non salvano nessuna foto nuova registrano solo un avviso: correggi la causa, poi esegui una volta `python facet.py <cartelle> --resume`. Anche una scansione che salva foto nuove esegue i passi. `--dry-run`, `--ai-edit` e la ripetizione dei file non riusciti dal visualizzatore non li eseguono mai.

**Durante una scansione molto lunga.** La galleria non deve aspettare l'ultima foto per mostrare raggruppati raffiche e bracketing: Facet li raggruppa anche tra due blocchi, la prima volta dopo 2 ore e poi al massimo ogni 2 ore. La pausa cresce con la durata dell'ultimo raggruppamento, che resta così sotto circa l'1 % della scansione, e il log contiene una riga ogni volta. I passi finali vengono eseguiti comunque e rendono tutto definitivo; fino ad allora un gruppo può ricevere altre foto e cambiare foto migliore. I panorami vengono segnati solo alla fine: non scartare le loro foto prima. Facet lascia tutto il raggruppamento alla fine quando la memoria scarseggia, in una libreria che contiene già panorami, in una scansione single-pass e su un Mac.

### Modalità di elaborazione

**Multi-pass (predefinita):** rileva la VRAM e carica i modelli uno alla volta. Ogni passaggio carica il proprio modello, elabora tutte le foto, poi lo scarica, così i modelli di alta qualità funzionano anche con VRAM limitata. Su una GPU CUDA con abbastanza memoria libera, i piccoli modelli come InsightFace, o tutti i modelli di una scansione a cui basta un solo passaggio, restano caricati tra un blocco e l'altro (`keep_loaded`, vedi [CONFIGURATION.md](CONFIGURATION.md)).

**Single-pass (`--single-pass`):** carica tutti i modelli in una volta. Più veloce, ma richiede più VRAM.

- Valuta l'estetica con la head CLIP+MLP, quindi si applica ai profili `legacy` e `8gb`.
- Su `12gb`, `16gb` e `24gb` il modello estetico è TOPIQ, che viene eseguito solo in multi-pass. Una richiesta single-pass (`--single-pass` o `processing.mode: "single-pass"`) registra un avviso ed esegue il multi-pass.
- `--pass NAME` e `--dry-run` saltano questo controllo.
- La modalità commerciale mantiene il single-pass, perché lì l'estetica è valutata dal Q-ReAlign nativo.

**Nota di aggiornamento:** le versioni precedenti salvavano un'estetica neutra di 5,0 per ogni foto di una scansione single-pass su `12gb`/`16gb`/`24gb`. Riscansiona quelle cartelle con `--force` in multi-pass. Per trovarle: `SELECT path FROM photos WHERE scoring_model = 'topiq' AND aesthetic = 5.0 AND topiq_score IS NULL`.

**Passaggio specifico (`--pass NAME`):** esegue un solo passaggio, per aggiornare alcune metriche senza una rielaborazione completa.

| Passaggio | Modello | Output | VRAM |
|------|-------|--------|------|
| `quality` | TOPIQ | punteggio `aesthetic` (0-10) | ~3,5 GB |
| `quality-iaa` | TOPIQ IAA | `aesthetic_iaa` (merito artistico, addestrato su AVA) | ~1,4 GB |
| `quality-face` | TOPIQ NR-Face | `face_quality_iqa` (qualità del volto) | ~1 GB |
| `quality-liqe` | LIQE | `liqe_score` + diagnosi delle distorsioni (sfocatura, sovraesposizione, rumore) | ~1,8 GB |
| `tags` | CLIP / Qwen VLM | Tag semantici dal vocabolario configurato | 0-18 GB |
| `composition` | SAMP-Net | `composition_pattern` (8 modelli) + `comp_score` | ~0,8 GB |
| `faces` | InsightFace buffalo_l | Volti, punti di riferimento, occhi chiusi, embedding di riconoscimento | ~1 GB |
| `embeddings` | CLIP ViT-L-14 o SigLIP 2 NaFlex | `clip_embedding` per somiglianza e tagging | 3,5-4,3 GB |
| `saliency` | BiRefNet_dynamic | `subject_sharpness`, `subject_prominence`, `subject_placement`, `bg_separation` | ~3 GB |

Le misure multi-pass usano orologi monotoni. Il tempo EXIF del lotto sono i secondi di esecuzione di exiftool, per lo più su un thread in background che legge l'EXIF del blocco successivo mentre si elabora quello corrente (il blocco 0 e i percorsi che il precaricamento ha mancato si leggono in modo sincrono), quindi non fa parte della decodifica; l'attesa EXIF è il tempo in cui la decodifica è rimasta bloccata a raccogliere l'EXIF, una parte della decodifica contata anche nei secondi EXIF del lotto. La somma dei secondi di lavoro dei fallback è inclusa nella decodifica; i fallback paralleli possono sovrapporsi. Aggregazione e salvataggio sono intervalli separati del thread di scansione; il salvataggio comprende preparazione e commit. Una scansione completa crea la miniatura di ogni foto dove la decodifica, con una sola apertura del file (un RAW si apre una volta), quindi il tempo delle miniature è in secondi-worker del pool di decodifica (ridimensionamento e codifica JPEG), non un intervallo del thread di scansione, e la lettura dell'anteprima incorporata, prima eseguita sul thread di scansione, fa ora parte della decodifica. I passaggi limitati saltano aggregazione e miniature fotografiche. Sovrapposizione decodifica/modelli e ricostruzioni annidate restano invariate: non sommare tutti i timer né interpretare i secondi di lavoro EXIF come percentuale del tempo totale. Il passaggio singolo è escluso. Per una baseline, analizzare una copia fissa di 500 RAW/JPEG in un database temporaneo e conservare riepilogo, revisione, profilo, worker, dimensione dei blocchi, archiviazione e condizioni cache. Ripetere nelle stesse condizioni. Nessuna raccolta di riferimento o benchmark prima/dopo disponibile; nessun aumento di velocità dichiarato.

Il riepilogo della scansione stampa anche i secondi per modello (inferenza e caricamento del modello per i caricamenti non avvenuti accanto alla decodifica; quelli sovrapposti sono elencati a parte) e un blocco `Stages`: una riga `busy / wait / occupancy` per il thread di scansione (`scan`, somma delle sue fasi seriali, già nel dettaglio dei tempi, più la sua unica attesa, sulla decodifica) e una per fase del pool di decodifica (`decode` è il caricamento dell'immagine, inclusa la lettura dell'anteprima incorporata di un RAW, `thumbnail` il ridimensionamento e la codifica JPEG della miniatura memorizzata, `analyze` il resto del lavoro di una foto, `exif_fallback` ed `exif_batch`, le chiamate batch a exiftool, eseguite accanto al blocco precedente), seguite dal tempo che nessun timer copre. Le fasi del pool sono in secondi-worker, quindi l'occupazione è secondi-worker diviso dimensione del pool per tempo di decodifica, tranne `exif_batch`, la cui occupazione è i suoi secondi di exiftool divisi per il tempo dell'intera scansione. `facet.py` registra inoltre una riga `Post-scan <step>: N.Ns` per ogni passo successivo completato, anche se poi l'esecuzione viene interrotta o fallisce, e, una volta finita l'intera post-scansione e prima di un eventuale `--auto-cull`, una riga `Process wall:` che suddivide l'intero processo in avvio, punteggio, post-scansione e altro. Sono solo misure; non cambiano nulla di ciò che la scansione valuta.

Su una GPU CUDA, appena un chunk è decodificato, lo stesso worker di decodifica inizia con le prime foto del chunk successivo mentre girano i modelli del chunk corrente, quante ne consentono la memoria libera, il margine di commit di Windows e la soglia di crescita del monitor di memoria (nessuna per il primo chunk, con la regolazione automatica attiva dopo un chunk più breve dell'intervallo del monitor di memoria, o con `keep_in_ram: "never"`; la cache RAM tiene i modelli che terrebbe senza la decodifica anticipata). I confini del chunk non cambiano e le foto restanti vengono decodificate come prima; la regolazione automatica riceve i byte trattenuti dalla decodifica anticipata e li sottrae dalle letture su cui decide, quindi vicino alla soglia di crescita un passo di crescita può arrivare un chunk dopo. Una foto la cui decodifica anticipata è fallita (un caricamento fallito, memoria esaurita inclusa) viene decodificata di nuovo una volta all'inizio del suo chunk e viene segnalata solo se fallisce anche allora; una foto la cui decodifica anticipata ha sollevato un errore di timeout viene segnalata una volta e non viene decodificata di nuovo (una decodifica RAW abbandonata dal loader per timeout conta come tale). L'EXIF del chunk viene letto all'inizio di questo, come senza di essa. `Decode-ahead: X photos in Y chunks (Z re-decoded)` nel riepilogo, stampato solo quando è stata avviata una decodifica anticipata, indica quante sono state decodificate così. Il loro tempo di decodifica si sovrappone all'inferenza del chunk precedente, quindi `Decode wall` non è più parte dell'attesa del thread di scansione (quella è `I/O wait`). I risultati sono identici.

## Anteprima ed esportazione

| Comando | Descrizione |
|---------|-------------|
| `python facet.py /path --dry-run` | Valuta 10 foto campione senza salvare |
| `python facet.py /path --dry-run --dry-run-count 20` | Valuta 20 foto campione |
| `python facet.py --export-csv` | Esporta tutti i punteggi in un CSV con data e ora |
| `python facet.py --export-csv output.csv` | Esporta in un file CSV specifico |
| `python facet.py --export-json` | Esporta ogni metrica memorizzata in un JSON con data e ora |
| `python facet.py --export-json output.json` | Esporta in un file JSON specifico |
| `python facet.py --export-manifest` | Scrive `facet_manifest.json` per strumenti esterni come il plug-in di Lightroom Classic |
| `python facet.py --export-manifest /path` | Limita il manifesto alle foto sotto un percorso |
| `python facet.py --export-manifest --user alice` | Modalità multiutente: usa le valutazioni di Alice (tag e punteggi restano globali) |
| `python facet.py --import-lightroom FILE` | Importa valutazioni, pick e rifiuti del plug-in; vince Lightroom |
| `python facet.py --import-lightroom FILE --user alice` | Modalità multiutente: scrive le valutazioni di Alice; **obbligatorio** su un'installazione multiutente |
| `python facet.py --import-sidecars` | Importa valutazioni, etichette, Conserva/Rifiuta, GPS manuale e parole chiave dai sidecar XMP |
| `python facet.py --import-sidecars /path` | Importa solo per le foto sotto un percorso |
| `python facet.py --import-sidecars /path --dry-run` | Stampa un piano JSON di modifiche e conflitti; non scrive nulla |
| `python facet.py --import-sidecars /path --sidecar-fields keywords,gps` | Importa solo questi gruppi: `review` (stelle, preferito, rifiuto, Conserva), `gps`, `keywords` (predefinito: tutti) |
| `python facet.py --import-sidecars /path --overwrite-sidecar-review` | Applica i campi di revisione anche su una modifica locale più recente (`newer_local_edit`); esamina prima con `--dry-run` |
| `python facet.py --import-sidecars --user alice` | Modalità multiutente: importa valutazioni e Conserva/Rifiuta nell'account di Alice, per le foto che può vedere |
| `python facet.py --import-sidecars --sidecar-naming full` | Legge `<image.ext>.xmp` / `<image.ext>.facet.xmp` (predefinito); vince il file più recente, ma stelle, etichetta e decisione vengono da `<image.ext>.xmp` se quel `.facet.xmp` non contiene alcuna valutazione |
| `python facet.py --import-sidecars --sidecar-naming basename` | Legge `<image>.xmp` (senza estensione); rifiuta i nomi base condivisi |
| `python facet.py --import-sidecars --sidecar-naming auto` | Accetta entrambi i nomi; salta una foto che li ha entrambi |
| `python facet.py --import-sidecars --overwrite-manual-gps` | Sostituisce il GPS manuale già impostato in Facet con quello del sidecar |
| `python facet.py --export-sidecars` | Scrive o unisce i sidecar `<image>.xmp` per tutte le foto |
| `python facet.py --export-sidecars /path --reconcile-keywords` | Rimuove anche le parole chiave di Facet non più presenti (richiede ExifTool) |
| `python facet.py --export-sidecars /path` | Esporta i sidecar solo per le foto sotto un percorso |
| `python facet.py --export-sidecars --user alice` | Modalità multiutente: esporta valutazioni e Conserva/Rifiuta di Alice, per le foto che può vedere |
| `python facet.py --export-sidecars --embed-originals` | Scrive i metadati anche **dentro** gli originali JPEG/HEIC/TIFF/PNG/DNG |
| `python facet.py --export-sidecars --score-to-stars` | Imposta `xmp:Rating` dal punteggio per le foto che non hai valutato e il cui file non contiene una valutazione propria, e per quelle di cui hai azzerato la valutazione in Facet |

Se un sidecar XMP selezionato scompare o cambia durante la lettura, l’importazione salta quella foto e prosegue. Ripeti l’importazione quando il sidecar è stabile.

**Dry run.** Su `12gb`/`16gb`/`24gb` la colonna estetica mostra `n/a`, perché TOPIQ viene eseguito solo in una scansione reale (la modalità commerciale mostra il punteggio Q-ReAlign). L'aggregato la conta come un 5,0 neutro.

**CSV e JSON.** La colonna `tags` contiene solo i tag IA; i [tag manuali](VIEWER.md#tag-manuali) non sono inclusi. Nel JSON, l'oggetto `scores` di ogni foto contiene ogni metrica memorizzata; NULL, numeri non finiti e BLOB diventano `null`. L'esportazione JSON rifiuta di scrivere sul database o sui suoi file `-wal`/`-shm`/`-journal`.

**Manifesto.**

- L'argomento opzionale limita *quali foto* vengono esportate. Il file è sempre `facet_manifest.json` nella directory di lavoro.
- Contiene `star_rating`/`is_favorite`/`is_rejected` (globali, o quelli di `--user`), `is_burst_lead`, tag IA più manuali e un conteggio `pending_corrections`. Un conteggio diverso da zero stampa un avviso che rimanda a `--detect-panoramas`.
- _manifest versione 2_ aggiunge `burst_group_id`, `sequence_kind`, `sequence_group_id` e `score_stars` (il punteggio convertito tramite `xmp_export.score_to_rating`). Un plug-in compilato per questa versione rifiuta un manifesto più vecchio: riesporta. Vedi [il plug-in Facet](INTEROP.md#il-plug-in-facet-valutazioni-a-stelle-flag-pick-campi-di-metadati-e-parole-chiave).

**`--import-lightroom`** legge l'esportazione propria del plug-in, `facet_lightroom_state.json` (`{"format":"facet-lightroom-state","version":1,"photos":[...]}`), non il manifesto. Un file in formato errato viene rifiutato prima di qualsiasi scrittura. Il valore di Lightroom vince per ogni campo che il file porta; i campi omessi mantengono il valore di Facet. Stampa `matched=… unmatched=… changed=…`. Vedi [Lightroom → Facet](INTEROP.md#lightroom--facet).

**Sincronizzazione bidirezionale dei metadati.** Facet scrive valutazioni, etichette colore, parole chiave, didascalie e regioni di volti nominati in un sidecar `<image>.xmp` standard letto da Lightroom, darktable, digiKam, immich e altri.

- Gli originali non vengono mai modificati, a meno che tu non aggiunga `--embed-originals` (solo JPEG/HEIC/TIFF/PNG/DNG; i RAW non vengono mai toccati).
- Un file che contiene già tutto ciò che l'esportazione scriverebbe resta com'è, con la sua data, e conta come `unchanged`, con [un'eccezione](INTEROP.md#cosa-viene-trasferito). Con `--embed-originals` questo vale anche per gli originali.
- Le parole chiave sono i tag IA più i tuoi [tag manuali](VIEWER.md#tag-manuali). Vengono solo aggiunte, a meno che `--reconcile-keywords` rimuova quelle scritte in precedenza da Facet; le parole chiave esterne vengono conservate. Vedi [Tag manuali e parole chiave XMP](INTEROP.md#tag-manuali-e-parole-chiave-xmp).
- L'incorporamento e l'unione delle parole chiave richiedono **exiftool**. Senza, Facet scrive un sidecar XML semplice.
- Il riepilogo conta i file scritti, invariati, incorporati, mancanti e falliti. Qualsiasi errore di scrittura termina con codice 1, anche un'esportazione riuscita solo in parte; i file completati restano scritti. Gli originali mancanti vengono saltati e contati e da soli non fanno fallire il comando. Una selezione vuota termina con 0.

**Importazione dei sidecar.**

- Le parole chiave importate diventano [tag manuali](INTEROP.md#tag-manuali-e-parole-chiave-xmp); non serve `--migrate-tags`.
- Una decisione Facet (Conserva, Rifiuta o indeciso) segue lo stesso controllo «vince il più recente», anche senza valutazione o etichetta standard accanto.
- Con `--user`, parole chiave e GPS restano globali. Con `--export-sidecars --user`, parole chiave, GPS e data di scatto restano globali.
- Come un sidecar viene confrontato con le modifiche locali: [Anteprima di importazione e conflitti](INTEROP.md#anteprima-di-importazione-dei-sidecar-e-conflitti-di-revisione).

### Immich Sync

Invia le valutazioni e i preferiti di Facet a un server [Immich](https://immich.app/) (unidirezionale, Facet → Immich, solo API REST). Gli asset vengono abbinati tramite `originalPath` attraverso le mappature di prefisso di percorso nel blocco di configurazione `immich`.

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --immich-test` | Verifica la connessione e la chiave API (`immich.url` + `immich.api_key`, inviata come `x-api-key`) |
| `python facet.py --immich-sync` | Invia le valutazioni a stelle (1–5) e i preferiti; rispetta `--dry-run` e `--user` |
| `python facet.py --immich-sync --dry-run` | Riporta cosa cambierebbe senza scrivere |

Vengono inviate solo le valutazioni 1–5 (mai 0/−1). Un album facoltativo delle scelte migliori raccoglie le foto sopra una soglia di valutazione. Vedi [Configurazione — Immich Sync](CONFIGURATION.md#immich-sync).

### Piani per pile Immich

Accettano `--config`, `--db` e `--user`; in modalità multiutente serve un proprietario esistente. L'anteprima non scrive mai. L'applicazione richiede il digest del piano esaminato.

| CLI | |
|---|---|
| `python facet.py --immich-stacks-plan import --stack-plan-out NEW_JSON` | Anteprima delle pile remote da importare |
| `python facet.py --immich-stacks-plan push --stack-id UUID --stack-plan-out NEW_JSON` | Anteprima delle pile locali da creare a distanza |
| `python facet.py --immich-stacks-apply PLAN_JSON --ack-stack-plan SHA256` | Applica il piano esaminato |

- Ripeti `--stack-id UUID` per scegliere i gruppi sorgente.
- `--stack-plan-out NEW_JSON` scrive un nuovo file privato (POSIX `0600`) e non ne sovrascrive mai uno. Su Windows, scegli una cartella la cui ACL limiti l'accesso al tuo account.
- Limiti: 1000 gruppi, 1000 membri per gruppo, 20000 membri in totale, 16 MiB.
- Mappature incomplete e sovrapposizioni saltano l'intero gruppo. Le pile esistenti non vengono mai aggiornate.

Vedi [permessi, conflitti e concorrenza remota](IMMICH.md#importare-e-inviare-pile-manuali).

## Operazioni di ricalcolo

Questi comandi aggiornano metriche o derivano nuovi dati senza rieseguire l'intera pipeline di valutazione. La maggior parte riutilizza miniature e punti di riferimento memorizzati ed è leggera per la CPU; le righe AI (come `--generate-captions`) richiedono una GPU.

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --recompute-average` | Ricalcola punteggi aggregati e categorie dalle metriche memorizzate (nessuna immagine viene riletta) |
| `python facet.py --recompute-category portrait` | Ricalcola i punteggi solo per una categoria |
| `python facet.py --tag-untagged` | Assegna i tag solo alle foto che non ne hanno ancora, dagli embedding memorizzati. Con `12gb`/`16gb`/`24gb` ordina anche i tag che un modello di visione ha scritto prima che Facet li ordinasse; esegui poi `--recompute-average` |
| `python facet.py --recompute-tags` | Riassegna i tag a tutte le foto con il modello configurato |
| `python facet.py --recompute-tags-vlm` | Riassegna i tag a tutte le foto con il tagger VLM |
| `python facet.py --detect-moments` | Etichetta le nuove foto con il loro momento narrativo (eseguito dopo ogni scansione) |
| `python facet.py --recompute-moments` | Rietichetta i momenti narrativi dell'intera libreria |
| `python facet.py --discover-moments` | Propone un vocabolario di momenti dalle tue didascalie in `scoring_config.discovered.json` |
| `python facet.py --detect-junk` | Segnala screenshot, documenti, ricevute, meme e diapositive (eseguito dopo ogni scansione) |
| `python facet.py --recompute-junk` | Rivaluta `junk_kind` per l'intera libreria |
| `python facet.py --recompute-saliency [percorsi]` | `[GPU]` Ricalcola la salienza del soggetto dalle miniature memorizzate; `--force` rifà tutto. I percorsi (file o cartelle) limitano il ricalcolo alle foto memorizzate al loro interno |
| `python facet.py --recompute-composition-cpu` | Ricalcola il punteggio di composizione, le linee guida e i punti di forza di ogni foto dalle miniature memorizzate, basato su regole (CPU, qualsiasi profilo). **Sostituisce i punteggi di composizione di SAMP-Net**; `--recompute-composition-gpu` li ripristina |
| `python facet.py --recompute-composition-gpu` | `[GPU]` Ricalcola il punteggio e lo schema di composizione di ogni foto con SAMP-Net dalle miniature memorizzate; funziona anche sulla CPU, più lentamente. Le linee guida e i punti di forza restano invariati |
| `python facet.py --backfill-composition` | Completa i valori di composizione mancanti dalle miniature memorizzate; un valore misurato da una scansione non viene mai sostituito. Viene eseguito in `--upgrade-db` |
| `python facet.py --recompute-iqa` | `[GPU]` Riempie i punteggi mancanti di TOPIQ IAA, NR-Face e LIQE dalle miniature memorizzate. Attivo su ogni profilo; su CPU (`legacy`) è molto più lento. Elabora per lotti, quindi la memoria resta stabile sulle librerie grandi; si può interrompere e rieseguire in sicurezza. Riempie anche Q-ReAlign quando [`iqa_extended.qrealign` è attivo](CONFIGURATION.md#extended-iqa-tier-optional). |
| `python facet.py --detect-text` | Legge il testo presente nell'immagine in `ocr_text` perché la ricerca lo trovi (opzionale, vedi nota) |
| `python facet.py --recompute-text` | Riesegue l'OCR sull'intera libreria |
| `python facet.py --recompute-colors` | Estrae tonalità dominante e temperatura caldo/freddo in `dominant_hue` / `color_temp` (CPU, veloce) |
| `python facet.py --recompute-form` | Ricalcola simmetria, equilibrio, entropia dei bordi, complessità frattale e armonia cromatica (CPU) |
| `python facet.py --recompute-skin-tone` | Ricalcola la naturalezza del tono della pelle nei ritratti (CPU; solo nota indicativa nella critica) |
| `python facet.py --recompute-distortions` | Etichetta le probabili distorsioni (sfocatura da movimento, dominante di colore, …) e le correla con `liqe_score` / `noise_sigma` (indicativo) |
| `python facet.py --upgrade-db` | Migra lo schema ed esegue l'intera catena di backfill (vedi nota) |
| `python facet.py --recompute-blinks` | Ricalcola il rilevamento degli occhi chiusi dai punti di riferimento memorizzati (CPU, veloce) |
| `python facet.py --recompute-eyes-expression` | Ricalcola i punteggi di occhi aperti (volti principali) ed espressione di ogni foto dai volti memorizzati (CPU, veloce; scrive solo le foto che cambiano) |
| `python facet.py --recompute-face-signals` | Riempie i punteggi di occhi aperti + sorriso per singolo volto dai punti di riferimento memorizzati (CPU, veloce) |
| `python facet.py --recompute-burst` | Ricalcola i gruppi di raffica (registra `Burst state: N rows changed`) |
| `python facet.py --detect-sequences` | Rileva bracketing di esposizione e panorami (eseguito dopo ogni scansione; vedi nota) |
| `python facet.py --detect-panoramas` | Rileva i panorami dalle miniature memorizzate (esegue prima la passata dei bracket; CPU) |
| `python facet.py --detect-duplicates` | Rileva le foto duplicate tramite pHash (registra `Duplicate state: N rows changed`) |
| `python facet.py --sweep-dedup-thresholds [labels.json]` | Valuta le soglie di coseno per i quasi-duplicati (precisione/richiamo con le etichette) |
| `python facet.py --generate-captions` | `[GPU]` `[12gb/16gb/24gb]` Genera didascalie AI con il VLM |
| `python facet.py --translate-captions` | Traduce le didascalie inglesi nella lingua configurata (CPU, MarianMT) |
| `python facet.py --extract-gps` | Copia il GPS EXIF nel database; salta le posizioni impostate nel visualizzatore |
| `python facet.py --rescan-gps` | Riestrae il GPS EXIF per tutte le foto (sovrascrive); salta le posizioni impostate nel visualizzatore |
| `python facet.py --recompute-embeddings` | Ricalcola gli embedding CLIP/SigLIP per tutte le foto (necessario dopo un cambio di modello) |
| `python facet.py --score-topiq` | `[GPU]` Ricalcola `topiq_score` per ogni foto con una miniatura (sovrascrive) |
| `python facet.py --backfill-exif-meta` | Rilegge con exiftool dimensione del file, compensazione dell'esposizione, flash, bilanciamento del bianco, modalità di misurazione, modalità di esposizione, artista e copyright per le foto la cui dimensione del file è ancora vuota, senza ricalcolare i punteggi. Richiede exiftool; riprendibile (commit ogni 500 foto); i file che exiftool non riesce a leggere restano vuoti e vengono contati (vedi `python database.py --cleanup-missing-photos`) |
| `python facet.py --backfill-focal-35mm` | Riempie la lunghezza focale equivalente a 35mm dall'EXIF dove manca |
| `python facet.py --backfill-clipping` | Deriva le percentuali di clipping per canale dagli istogrammi memorizzati (riprendibile) |
| `python facet.py --backfill-raw-companions [PATH]` | Registra quali foto JPEG/HEIF hanno accanto un RAW con lo stesso nome (il filtro *Con RAW associato* della galleria). Elenca ogni cartella una sola volta e non decodifica nessuna immagine. Con PATH, solo le foto in quella cartella o al suo interno (un percorso relativo funziona). Una libreria esistente richiede una scansione o questo comando prima che il filtro trovi qualcosa |
| `python facet.py --recompute-silhouette` | Ricalcola `is_silhouette` con la regola basata sul volto (vedi nota) |
| `python facet.py --repair-int-columns` | Arrotonda i valori frazionari che uno scrittore EXIF esterno ha memorizzato in colonne intere (come ISO) |
| `python facet.py --repair-neutral-iqa` | Cancella i falsi punteggi IQA neutri di 5,0 memorizzati prima della 1.20 (vedi nota) |
| `python facet.py --compute-recommendations` | Analizza il database e mostra un riepilogo dei punteggi |
| `python facet.py --compute-recommendations --verbose` | Mostra statistiche dettagliate |
| `python facet.py --compute-recommendations --apply-recommendations` | Applica automaticamente le correzioni dei punteggi; ciò che è solo informativo, come le medie per categoria, non viene applicato |
| `python facet.py --compute-recommendations --simulate` | Visualizza in anteprima le modifiche previste |

**`--dry-run`** mostra l'anteprima di scansioni, `--import-sidecars`, `--detect-moments` / `--recompute-moments`, `--detect-junk` / `--recompute-junk`, `--recompute-silhouette` e `--immich-sync`. Le anteprime sui dati salvati aprono il database esistente in sola lettura, senza migrarne lo schema né cambiarne la modalità di journal. Gli altri comandi che scrivono nel database, nella configurazione, in esportazioni o in report rifiutano `--dry-run` con codice di uscita 2 prima di essere eseguiti; rientrano qui l'estrazione e la rilettura GPS, il ricalcolo e l'addestramento con modelli, il raggruppamento dei volti, i consigli e le esportazioni sidecar. Esegui quei comandi senza `--dry-run` solo quando vuoi applicarli. `--auto-cull` ha più sotto un proprio flusso, con anteprima come impostazione predefinita.

**`--recompute-average`** non conserva alcuno snapshot: per annullare, ripristina uno snapshot dei pesi e ricalcola. Dopo l'aggiornamento dalla 1.20 o da una versione precedente, esegui prima `--recompute-silhouette`, poi `--recompute-average` due volte. La prima passata memorizza i nuovi percentili, quindi la seconda cambia ancora alcune righe.

**Momenti.**

- `--detect-moments` codifica ogni nuova didascalia una sola volta in `caption_embedding`. Il primo backfill di una libreria esistente è meglio farlo con una GPU; aggiungi `--limit N` per provarlo su un campione.
- Aggiungi `--dry-run --verbose` a `--recompute-moments` (o a `--detect-junk`) per l'anteprima senza scrivere.
- `narrative_moments.vlm_tiebreak` (12gb/16gb/24gb): quando `narrative_moments.vlm_tiebreak.enabled` è impostato, il VLM del profilo riclassifica i fotogrammi a bassa confidenza.
- `--discover-moments` raggruppa gli embedding delle didascalie memorizzati e dà un nome a ogni gruppo. Non riscrive mai la configurazione attiva. Esegui prima `--detect-moments`; regola con `--discover-min-cluster-size N`.
- `--generate-captions` salta le foto non etichettate, `other` e a bassa confidenza quando `narrative_moments.caption_min_confidence > 0`.

**Junk.** Le foto pulite sono marcate `not_junk`, così le esecuzioni successive controllano solo quelle nuove.

**`--detect-text`** è opzionale: richiede `ocr.enabled` in `scoring_config.json` e `pip install easyocr`. Vedi [Configurazione — OCR](CONFIGURATION.md#ocr).

**`--detect-sequences`** trova i bracketing di esposizione dagli EXIF, poi i panorami dalla geometria delle miniature, e porta lo scatto principale di ogni raffica sulla sua esposizione di base. Viene eseguito anche in `--upgrade-db`. Le viste di selezione **Bracketing di esposizione** / **Panorami** / **Panorami HDR** del visualizzatore e gli interruttori `hide_brackets` / `hide_panoramas` non fanno nulla finché non è stato eseguito. Ogni esecuzione rietichetta l'intera libreria, quindi rilanciarlo (o `--detect-panoramas`) sceglie un nuovo fotogramma rappresentativo dopo che hai selezionato il vecchio.

**`--upgrade-db`** migra lo schema ed esegue: extract-gps, recompute-iqa, saliency, backfill-composition, face-signals, blinks, eyes-expression, burst, detect-sequences, average, detect-duplicates. Mantiene il punteggio occhi aperti che un volto ha già: per le foto scansionate senza MediaPipe da una versione precedente, esegui prima `--recompute-face-signals --force`, che ricalcola tutti i volti e sostituisce anche i punteggi di MediaPipe. È sicuro da rieseguire, non sostituisce mai un valore di composizione misurato da una scansione e salta i passaggi pesanti come le didascalie. Raddrizza anche le miniature HEIF lasciate di lato da pillow-heif 1.6, insieme ai loro volti, e ne ricalcola la composizione con regole semplici (`--recompute-composition-gpu` ripristina quella di SAMP-Net); i file originali non vengono mai scritti. I file HEIF che non riesce a leggere vengono ritentati all'esecuzione successiva.

**`--recompute-composition-cpu`** sostituisce i punteggi di SAMP-Net con regole semplici che seguono meno bene i giudizi delle persone. In una libreria valutata con SAMP-Net, usa `--recompute-composition-gpu`. Questo comando e `--backfill-composition` salvano ogni 500 foto: un salvataggio nel visualizzatore non aspetta più l'intera esecuzione, e un'esecuzione interrotta conserva quanto salvato. Per completare, esegui di nuovo lo stesso comando; `--backfill-composition` elabora solo le foto rimaste, `--recompute-composition-cpu` ricomincia da capo.

**`--recompute-silhouette`** legge solo il database, conferma a lotti e rispetta `--dry-run`.

- Il rapporto raggruppa le foto in base a come i loro riquadri dei volti si allineano alla miniatura: `exact`, `scaled`, `count_mismatch` (corrispondenza non validata), `other`.
- Una foto senza volti, o i cui riquadri non possono essere collocati, viene impostata a 0.
- Le foto con `face_count` NULL, o con volti ma senza miniatura, restano invariate (`skipped_face_count_null` / `skipped_no_thumbnail`).
- Esegui poi `--recompute-average`. Vedi [SCORING.md](SCORING.md).

**`--repair-int-columns`** legge solo il database. La galleria li mostra correttamente anche senza, ma filtri per intervallo e ordinamenti usano il valore memorizzato, quindi una foto mostrata a ISO 63 può sfuggire. I valori che non possono essere interi diventano NULL.

**`--repair-neutral-iqa`** imposta a NULL ogni valore esattamente 5,0 in `aesthetic_iaa`, `face_quality_iqa` e `liqe_score`, e stampa il conteggio per colonna.

- Non tocca `aesthetic`, `topiq_score`, `aesthetic_v25` né `quality_score`.
- Anche un punteggio reale esattamente 5,00 viene cancellato; `--recompute-iqa` lo riempie di nuovo, forse con una leggera differenza.
- Esegui poi `--recompute-iqa` e `--recompute-average`.
- Rifiutato con `--dry-run` (codice di uscita 2). Non fa parte di `--upgrade-db`. Ricarica le pagine di galleria aperte per vedere i nuovi intervalli dei filtri.

### Modelli di qualità supplementari

Tre modelli PyIQA valutano oltre il punteggio estetico principale TOPIQ. Condividono la VRAM con TOPIQ e vengono eseguiti nella scansione multi-pass predefinita.

- **TOPIQ IAA** (`--pass quality-iaa`): merito artistico addestrato su AVA, separato dalla qualità tecnica. Memorizzato come `aesthetic_iaa`.
- **TOPIQ NR-Face** (`--pass quality-face`): qualità della regione del volto. Memorizzato come `face_quality_iqa`.
- **LIQE** (`--pass quality-liqe`): punteggio di qualità più una diagnosi delle distorsioni (sfocatura da movimento, sovraesposizione, rumore). Memorizzato come `liqe_score`.

Quando un modello non riesce a valutare una foto:

- Memorizza NULL, non un 5,0 neutro. Un errore di memoria GPU esaurita viene prima ritentato con metà della dimensione del batch, fino a una sola immagine.
- LIQE salta le miniature con lato corto inferiore a 224 px (dopo aver limitato il lato lungo a 1024 px).
- NR-Face salta le foto con `face_count` 0. Una foto in cui non trova alcun volto viene ricordata in `iqa_declined` fino a una nuova scansione (`--force`), `--refresh-thumbnails` o `--fix-thumbnail-rotation`. Aggiornare pyiqa non la cancella.
- Gli altri errori non vengono memorizzati; il successivo `--recompute-iqa` riprova.
- Con `--pass quality`, `quality-iaa`, `quality-face` e `quality-liqe`, una foto fallita mantiene il valore memorizzato.
- Una scansione completa registra una foto il cui modello TOPIQ fallisce, per `--retry-failed`; `--pass quality` no.

`--recompute-iqa` riempie solo le colonne NULL e non sostituisce mai un valore memorizzato, compreso un 5,0 neutro di una versione precedente. Cancellali con `--repair-neutral-iqa`, poi esegui `--recompute-iqa` e `--recompute-average`, oppure riscansiona con `--force`. Vedi [Dimensioni IQA supplementari](SCORING.md#dimensioni-iqa-supplementari).

### Benchmark e punteggi supplementari

| Comando | Descrizione |
|---------|-------------|
| `python scripts/compute_aesthetic_clip.py --db <path>` | Riempie `aesthetic_clip` dagli embedding in cache (nessuna inferenza sulle immagini; non fa parte dell'`aggregate` predefinito). Vedi [SCORING.md](SCORING.md#segnali-supplementari-non-inclusi-nellaggregato-predefinito) |
| `python scripts/benchmark_aesthetic.py --db <path> --ava AVA.txt --photo-dir <dir>` | Calcola SRCC + PLCC rispetto al riferimento AVA per ogni colonna di punteggio |

### Salienza del soggetto

`--pass saliency` e `--recompute-saliency` usano BiRefNet-dynamic (`ZhengPeng7/BiRefNet_dynamic`, tramite `transformers`, ~3 GB di VRAM) per trovare il soggetto, poi ne derivano quattro metriche:

- **Nitidezza del soggetto**: il soggetto è a fuoco (varianza laplaciana, soggetto rispetto allo sfondo).
- **Prominenza del soggetto**: area del soggetto / area dell'inquadratura. Alta per un soggetto dominante (es. macro).
- **Posizionamento del soggetto**: punteggio della regola dei terzi per il centroide del soggetto.
- **Separazione dallo sfondo**: contrasto dei bordi tra soggetto e sfondo (qualità del bokeh).

La salienza gira su ogni profilo; `legacy` la esegue su CPU, più lentamente. `--recompute-saliency` funziona con il volume della libreria offline ed è riprendibile. Le schede grafiche (CUDA) e la CPU elaborano una foto alla volta: su una scheda da 16 GB, su 96 foto, una alla volta ha richiesto 0,21 s per foto con un picco di 2,32 GiB di VRAM riservata, quattro alla volta 0,20 s con 8,06 GiB. I computer Apple ne elaborano al massimo due; se la memoria non basta per una coppia, le sue foto vengono rielaborate una alla volta.

**Senza scheda grafica**, su un PC x86-64 con Windows o Linux, AVX2 e Python 3.11 o successivo, il modello gira con OpenVINO (`requirements.cpu.txt`, incluso in ogni installazione per CPU). La prima esecuzione lo converte una sola volta (al massimo circa 20 secondi sul PC citato sotto; Facet usa allora fino a 4,7 GiB di memoria in totale) e conserva la copia (467 MB per dimensione) in `pretrained_models/openvino`; una nuova revisione del modello o una nuova versione di OpenVINO o PyTorch lo converte di nuovo. Lì una scansione legge la foto a 768 pixel invece di 1024: impiega metà del tempo e trova il soggetto altrettanto bene (288 foto pubbliche, confrontate con maschere fatte da persone). Su un Ryzen 5 7600X a 6 core con Windows, 2,1 s per foto invece di 4,3 s (14 foto, con altri programmi in esecuzione). `--recompute-saliency` ha solo le piccole miniature salvate, con cui 768 ha dato un risultato un po' peggiore, quindi mantiene 1024 e converte la propria copia. Un numero in `models.saliency.resolution` vale per entrambi. Un secondo file accanto alla copia (al massimo 593 MB) conserva il modello preparato per il processore, così un avvio successivo lo carica in 2,9 s invece di 7,9 s su quel PC (a 1024 pixel). Il file viene controllato a ogni caricamento, ricreato se è danneggiato o se cambia il processore, e scritto solo con almeno 2 GiB liberi sul disco. Se OpenVINO manca o segnala un errore, un avviso ne indica il motivo e il lavoro lo fa PyTorch: 3,9 s per foto a 768 pixel su Windows (5 foto), con gli stessi valori. I Mac usano sempre PyTorch.

- **Una foto fallita** viene registrata come ERROR e non viene scritto nulla. Una foto mai valutata resta NULL e viene ripresa dal successivo `--recompute-saliency`; una che aveva già la salienza mantiene i suoi valori, anche con `--recompute-saliency --force`. Una nuova scansione completa (ad esempio `python facet.py --force`) memorizza NULL per essa.
- **Una foto senza soggetto** memorizza NULL per nitidezza, posizionamento e separazione, prominenza 0.0 e un `subject_bbox` NULL (e `power_point_score` NULL dal passaggio di composizione). È un risultato definitivo; non viene misurata di nuovo.
- **Le righe più vecchie** memorizzavano invece un 5.0 neutro. `--recompute-saliency` le riscrive, e `--backfill-composition` cancella quello dei punti di forza, tranne in una foto aggiornata nel frattempo da un'esecuzione con `--pass`: lo mantiene fino a una nuova scansione completa. `--recompute-saliency` riprende anche le foto valutate prima che esistesse `subject_bbox`.
- Una metrica facoltativa NULL è esclusa dall'aggregato e il suo peso viene redistribuito alle metriche presenti; solo se mancano tutte, l'aggregato usa il valore neutro 5.0. Vedi [Sistema di punteggio](SCORING.md).

### Modelli di tagging

Il modello di tagging dipende dal profilo VRAM:

| Profilo | Modello | Come funziona |
|---------|-------|-------------|
| `legacy` | Somiglianza CLIP | Somiglianza coseno tra gli embedding dell'immagine e del testo dei tag. Nessun modello aggiuntivo. |
| `8gb` | Somiglianza CLIP | Come legacy, sugli embedding CLIP ViT-L-14 memorizzati. |
| `12gb` | Qwen3.5-2B | Modello multimodale per il tagging delle scene. |
| `16gb` | Qwen3.5-2B | Modello multimodale per il tagging delle scene. |
| `24gb` | Qwen3.5-4B | Modello multimodale più grande. |

Tutti i tagger mappano l'output sul vocabolario di tag configurato. Una parola del VLM esterna al vocabolario diventa un tag solo se è quel tag scritto diversamente (separatori, singolare/plurale); altrimenti resta com'è, o viene scartata se è l'intestazione del prompt «weather» o «other». Usa `--recompute-tags` per riassegnare i tag con il modello del profilo, o `--recompute-tags-vlm` per il VLM.

**Quando vengono scritti i tag.** Sui profili a similarità CLIP (`legacy`/`8gb`, e `12gb`/`16gb`/`24gb` quando il passaggio VLM non è pianificato), una scansione multi-pass assegna i tag durante il passaggio degli embedding, quindi categoria e aggregato della scansione li usano già. Con `12gb`, `16gb` e `24gb`, quando un modello di visione scrive i tag, SigLIP 2 li ordina in base a quanto si adattano alla foto e i primi due decidono la categoria (vedi [Punteggio](SCORING.md#la-trappola-del-tag-mancante)); anche `--pass tags`, `--recompute-tags` e `--recompute-tags-vlm` li ordinano. Un'esecuzione con un altro singolo `--pass` (per esempio `--pass embeddings`) non scrive tag. `--pass tags` su un profilo CLIP si ferma e rimanda a `--recompute-tags`. Le righe esistenti mantengono la loro categoria fino a `--recompute-average`.

### Modelli di embedding

Due modelli di embedding, selezionati per profilo VRAM tramite `clip_config`:

| Config | Modello | Dimensioni | Usato da |
|--------|-------|-----------|---------|
| `clip` | SigLIP 2 NaFlex SO400M | 1152 | profili 12gb, 16gb, 24gb |
| `clip_legacy` | CLIP ViT-L-14 | 768 | profili legacy, 8gb |

Gli embedding alimentano il tagging, il rilevamento dei duplicati, la ricerca di foto simili e l'estetica CLIP+MLP (legacy/8gb). Il cambio di modello richiede di ricalcolare gli embedding di tutte le foto (`--force`, `--pass embeddings` o `--recompute-embeddings`).

## Riconoscimento facciale

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --extract-faces-gpu-incremental` | Estrae i volti per le nuove foto (GPU, parallelo) |
| `python facet.py --extract-faces-gpu-force` | Riestrae i volti di tutte le foto; quelli di una foto vengono sostituiti solo quando il suo nuovo rilevamento è riuscito (GPU; le persone con nome vengono conservate; estrattore permissivo in modalità commerciale) |
| `python facet.py --cluster-faces-incremental` | Clustering HDBSCAN, conserva le persone esistenti (CPU) |
| `python facet.py --cluster-faces-incremental-named` | Clustering, conserva solo le persone con nome e quelle con un volto aggiunto manualmente (CPU) |
| `python facet.py --cluster-faces-force` | Riclustering completo, elimina tutte le persone tranne quelle con un volto aggiunto manualmente (CPU) |
| `python facet.py --suggest-person-merges` | Suggerisce possibili unioni di persone |
| `python facet.py --suggest-person-merges --merge-threshold 0.7` | Usa una soglia più rigorosa |
| `python facet.py --refill-face-thumbnails-incremental` | Genera le miniature dei volti mancanti (CPU, parallelo) |
| `python facet.py --refill-face-thumbnails-force` | Rigenera TUTTE le miniature dei volti (CPU, parallelo); un volto la cui foto non è leggibile mantiene quella attuale |

## Gestione delle miniature

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --fix-thumbnail-rotation` | Ruota le miniature memorizzate secondo l'orientamento EXIF |
| `python facet.py --refresh-thumbnails` | Ricostruisce le miniature RAW dall'anteprima incorporata dalla fotocamera |
| `python facet.py --refresh-thumbnails --refresh-thumbnails-workers 16` | Lo stesso, con più letture in parallelo |

**`--fix-thumbnail-rotation`** serve per le foto elaborate prima che l'orientamento EXIF fosse gestito. Legge solo l'intestazione EXIF e la miniatura memorizzata.

**`--refresh-thumbnails`** ridisegna la miniatura memorizzata di ogni foto RAW attraverso il profilo di visualizzazione (prima l'anteprima della fotocamera, poi la demosaicizzazione come ripiego; vedi [CONFIGURATION.md](CONFIGURATION.md#decodifica-raw)). Usalo su una libreria scansionata prima che esistesse quel profilo: le miniature più vecchie appiattiscono le differenze di esposizione tra gli scatti di un bracket. Non carica alcun modello e non cambia alcun punteggio.

- **La velocità** dipende dal throughput del disco o della rete, non dalla CPU. `--refresh-thumbnails-workers` (predefinito 8) imposta quanti file vengono letti contemporaneamente: aumentalo su un mount di rete veloce, riducilo su un disco locale lento. Valori molto alti costano memoria.
- **Riprendibile.** Fermalo con Ctrl-C e la volta successiva riprende da dove si era fermato. Un'esecuzione completata riparte da zero la volta dopo.
- **I rendering neri** (per esempio da un RAW troncato) vengono scartati: la foto mantiene la vecchia miniatura, viene registrata per nome e ritentata all'esecuzione successiva.
- **Gli scatti di un bracket** vengono ridisegnati senza l'anteprima della fotocamera né il guadagno di esposizione, così ogni riquadro mostra ciò che il sensore ha registrato (vedi [CONFIGURATION.md](CONFIGURATION.md#i-fotogrammi-di-un-bracketing-vengono-renderizzati-senza-correzioni)). Eseguilo dopo `--detect-sequences`.

### Cosa aggiorna una miniatura memorizzata

Le miniature vengono generate al momento della scansione, quindi una libreria scansionata prima che esistesse il profilo di visualizzazione mantiene il vecchio rendering nella griglia di galleria. Due cose le aggiornano:

| Percorso | Copre | Costo |
|------|--------|------|
| Una nuova scansione (`python facet.py <dir>`) | Tutto ciò che scansiona, miniatura e istogramma | Scansione completa |
| `--refresh-thumbnails` | La miniatura di ogni riga RAW | Limitato dallo storage, ore su una libreria grande |

**Non succede nulla da solo.** La vista dettaglio è sempre aggiornata, ma la griglia di galleria mostra la miniatura memorizzata. Un banner rimovibile conta le righe ancora in attesa. Il conteggio può restare indietro fino a un'ora dopo una nuova scansione; `--refresh-thumbnails` e `python database.py --refresh-stats` lo aggiornano.

## Diagnostica

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --doctor` | Esegue controlli diagnostici (Python, SQLite, GPU, ONNX Runtime, dipendenze, configurazione, database) |
| `python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16` | Simula l'hardware GPU per la diagnostica |

`--doctor` riporta le versioni di Python e SQLite, la build PyTorch/CUDA, la GPU e il driver, la build e i provider di ONNX Runtime, il profilo VRAM consigliato, le dipendenze opzionali e lo stato di configurazione/database. Su CUDA prova anche a caricare ONNX Runtime sulla GPU. Quando PyTorch o ONNX Runtime è la build sbagliata, stampa il comando `pip install` che la corregge (vedi [ONNX Runtime per il rilevamento dei volti](INSTALLATION.md#onnx-runtime-per-il-rilevamento-dei-volti)).

SQLite da 3.7.0 a 3.51.2 ha un [difetto raro](https://www.sqlite.org/wal.html#walresetbug) che può danneggiare un database quando due programmi vi scrivono nello stesso istante. È corretto in 3.51.3, 3.50.7 e 3.44.6. Con una versione precedente, `--doctor` mostra un suggerimento con il modo per averne una più recente: conda, il Python 3.12 di uv o gli aggiornamenti della tua distribuzione Linux, che può correggerlo senza cambiare il numero. Con Homebrew, esegui `brew upgrade`. In Docker, SQLite arriva con l'immagine.

`--simulate-gpu NAME` e `--simulate-vram GB` richiedono `--doctor`; `--simulate-vram` richiede anche `--simulate-gpu`.

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --check-raw-rendering` | Renderizza 20 foto RAW campionate con le vecchie e le attuali impostazioni di decodifica |
| `python facet.py --check-raw-rendering 50` | Campiona invece 50 foto |

Sola lettura. Stampa la luminanza media di ogni rendering: la luminosità automatica di LibRaw, la demosaicizzazione a guadagno fisso e l'anteprima della fotocamera. Usalo per verificare `raw_decode.bright` sui tuoi file prima di una scansione o di `--refresh-thumbnails`. Le colonne fisso e anteprima mantengono i passi di esposizione di un bracket; la luminosità automatica li appiattisce.

## Informazioni sui modelli

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --list-models` | Mostra i modelli disponibili e i requisiti di VRAM |

## Ottimizzazione dei pesi (confronto a coppie)

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --comparison-stats` | Mostra le statistiche dei confronti a coppie |
| `python facet.py --optimize-weights` | Ottimizza i pesi dai tuoi confronti; applicati solo se superano un test su dati tenuti fuori (vedi nota) |
| `python facet.py --optimize-weights --optimize-force` | Applica i pesi ottimizzati anche se non superano il test |
| `python facet.py --optimize-weights --optimize-sources vote,culling` | Addestra solo su queste fonti di confronto |
| `python facet.py --optimize-weights --optimize-category portrait` | Addestra una categoria e scrive il suo blocco v4 `categories[].weights` |
| `python facet.py --auto-tune-categories` | **Solo superadmin** (`--user` in modalità multiutente): segnala la disponibilità delle etichette per categoria (solo report) |
| `python facet.py --sync-label-comparisons` | Ricostruisce le coppie derivate dalle valutazioni (source=rating) da stelle, preferiti e rifiuti |
| `python facet.py --train-ranker` | Addestra il ranker personale e scrive learned_scores se batte l'aggregato |
| `python facet.py --train-ranker --ranker-category portrait` | Addestra il ranker su una categoria |
| `python facet.py --train-ranker --train-ranker-force` | Scrive learned_scores anche se il vincolo di accuratezza non è soddisfatto |
| `python facet.py --train-ranker --user alice` | Addestra sui confronti di quell'utente e scrive i suoi learned_scores (modalità multiutente) |
| `python facet.py --train-keeper` | Addestra il **keeper-ranking head** dalle tue decisioni di selezione (vedi nota) |
| `python facet.py --train-keeper --train-keeper-force` | Conserva la head anche se il suo vincolo non è soddisfatto (rispetta anche `--ranker-category` e `--user`) |
| `python facet.py --report-unreviewed-bursts` | Conta i gruppi di raffica non ancora esaminati (sola lettura) |
| `python facet.py --eval-iqa-srcc` | Riporta quanto ogni metrica IQA/estetica concorda con le tue valutazioni a stelle (SRCC; sola lettura) |
| `python facet.py --evaluate-models SLOT` | Classifica i modelli candidati per uno slot in base alla concordanza con le tue scelte (sola lettura; vedi nota) |
| `python facet.py --mine-insights` | Report su etichette, correlazioni tra metriche, categorie, deriva dei percentili e confronti |
| `python facet.py --mine-insights report.json` | Lo stesso, e scrive il report completo come JSON |
| `python calibrate.py --db <path> --ava-annotations AVA.txt` | Calibra i pesi delle categorie rispetto al [dataset AVA](https://github.com/imfing/ava_downloader) (sola lettura; stampa le proposte) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --categories landscape,portrait --apply` | Limita a queste categorie e scrive i pesi in `scoring_config.json` |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --method nelder-mead` | Sceglie l'ottimizzatore (`de` = evoluzione differenziale, predefinito; `nelder-mead` = simplesso locale) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --ava-tags` | Usa anche i tag AVA (`--ava-tags-only` solo per i tag; `--apply-filters` per regolare le soglie dei filtri) |

**`--optimize-weights`** si addestra su tutte le fonti di confronto, pesate per affidabilità. I nuovi pesi vengono applicati solo se battono quelli attuali su confronti tenuti fuori (validazione incrociata a 5 fold, test di McNemar unilaterale, p < 0.05, guadagno di almeno 2 punti percentuali). L'applicazione ricentra anche il `modifiers.bonus` della categoria, così le sue foto vengono riordinate invece di salire o scendere tutte insieme. Vedi [SCORING.md](SCORING.md).

**`--train-keeper`** apprende dalle coppie `source='culling'` e viene conservato solo se batte l'euristica della selezione automatica su dati tenuti fuori. Alimenta le scelte della selezione automatica e il badge "esiste una foto migliore in questo gruppo". Finché non ci sono abbastanza coppie di selezione, si usa l'euristica. Si riaddestra con lo stesso innesco di `--train-ranker`. Sia `--train-ranker` sia `--train-keeper` vengono verificati solo su foto e raffiche rimaste fuori dall'addestramento. Si fermano con "not enough choices yet" se le tue scelte coprono meno di cinque gruppi di foto separati o lasciano meno di 30 coppie da verificare; i punteggi e la head salvati in precedenza restano. Da 150 coppie in su, se coprono abbastanza foto separate per verificarlo, ogni esecuzione di `--train-ranker` sceglie anche quanto seguire da vicino le tue scelte e quanto conta l'aspetto di una foto accanto ai suoi punteggi.

**`--evaluate-models SLOT`** slot: `aesthetic`, `quality`, `faces-detect`, `faces-recognize`, `faces-centroid`, `blink`, `face-quality`, `end-to-end`, `weights`.

- `--candidates a,b` sceglie i candidati (`stored:<colonna>` o un nome registrato).
- `--eval-out PATH` imposta l'output (predefinito `.facet_cache/eval/<slot>-<timestamp>.json`).
- Gli slot dei volti confrontano con i volti InsightFace memorizzati invece che con le tue scelte, quindi valgono solo per librerie in modalità predefinita: `faces-detect` (di default `yunet`, `yunet@<conf>`, `blazeface`; con `--face-labels` anche `insightface@640`, `insightface@1024`, `insightface@1280`, `insightface-tiled`, `insightface-tiled-cond`, `yunet-tiled`; `insightface-tiled-cond` suddivide in tessere solo quando il passaggio a pieno fotogramma trova un volto sotto gli 80 px, e `insightface-tiled-cond@<px>` suddivide anche le immagini il cui lato lungo supera `<px>`), `faces-recognize` (`sface`, `sface@<soglia>`), `faces-centroid` (regola il `merge_threshold` di SFace / l'unione automatica), `blink` (fa variare la soglia permissiva degli occhi chiusi).
- `--face-labels PATH` (solo `faces-detect`) valuta rispetto a riquadri etichettati a mano con `python -m optimization.face_labels import` invece dei volti memorizzati, quindi funziona con qualsiasi libreria. Il report aggiunge il recall per dimensione del volto (fasce di area `<0.1% / 0.1-0.5% / 0.5-1% / 1-5% / >5%`, fasce per lato corto `<20 / 20-40 / >40 px`) con intervalli bootstrap, falsi positivi per foto senza volti, secondi per foto (media e mediana, dopo una chiamata di riscaldamento non cronometrata per candidato; `detector_time_ratio` usa la mediana), VRAM di picco (a livello di dispositivo) e una sezione di verifica cannot-link a valle. Senza `--candidates` viene eseguito l'intero insieme di riferimento indicato sopra; i delta `vs_baseline` e i controlli della regola di adozione compaiono solo se `insightface@640` è tra i candidati. `--limit` viene ignorato. Con il `min_face_size` predefinito di 20 la fascia `<20 px` viene comunque riportata, ma il suo recall è circa 0, perché ogni rilevamento di quella dimensione viene filtrato; passa una `--config` con `face_detection.min_face_size` a 0 per misurare il rilevatore senza filtro. Sola lettura; il database non cambia. Procedura di etichettatura: [testdb/README.md](../../testdb/README.md).
- `weights` ricalcola il punteggio di ogni foto con la base (`--config`) e con ciascun candidato, un file JSON di override della configurazione che deve contenere l'intero elenco `categories` (gli elenchi vengono sostituiti per intero, quindi i pesi di una sola categoria non possono viaggiare da soli; possono differire solo `weights` e `modifiers` di ogni categoria): `python facet.py --evaluate-models weights --candidates a.json,b.json`. `--candidates` è obbligatorio e `--limit` viene ignorato. Entrambe le modalità di licenza vengono sempre riportate, ciascuna con le proprie metriche non disponibili (in `commercial` il peso di una metrica non disponibile viene eliminato e ridistribuito sulle altre). Per categoria e in totale, il rapporto fornisce la concordanza con le tue scelte decisive (IC, `n_pairs`, `coverage`; i voti di tutti gli utenti sono aggregati e un voto ripetuto sulla stessa coppia conta ogni volta per il minimo di 30 coppie e il bootstrap; un voto tra due categorie va in `mixed`), l'IC bootstrap appaiato della differenza candidato meno base, lo spostamento della distribuzione dei punteggi su tutte le foto e uno `ship_check` solo informativo. Un gruppo con meno di 30 coppie decisive è segnato come `insufficient_pairs`. Se la configurazione di base è essa stessa commercial, il blocco `default` è segnato `meaningful: false` e ignorato da `ship_check`. Sola lettura: non viene applicato nulla e nessun peso predefinito cambia.
- `--limit N` limita le foto (predefinito 600) o i volti di riferimento (predefinito 1200).

## Configurazione

`scoring_config.json` è un **override**: contiene solo le impostazioni che hai cambiato, sopra `config/scoring_config.default.json`. Senza file di configurazione, Facet usa i valori predefiniti. Vedi [Configurazione](CONFIGURATION.md#valori-predefiniti-e-il-tuo-override).

Quale file viene letto:

1. `--config` prevale sempre.
2. Altrimenti `FACET_CONFIG`, se impostata. Vale per `facet.py`, `database.py`, `tag_existing.py`, `diagnostics.py`, `calibrate.py` e `viewer.py`. `viewer.py` non ha `--config`, quindi questo è il suo unico override.
3. Altrimenti, per gli strumenti CLI (non `viewer.py`), un `scoring_config.json` nella **directory di lavoro**, così una libreria può portare con sé la propria configurazione.
4. Altrimenti il file accanto all'installazione. Se manca, si applicano i valori predefiniti forniti.

Un percorso indicato da `--config` o `FACET_CONFIG` che non esiste è un errore, non "usa i valori predefiniti". Il visualizzatore registra il percorso mancante e rifiuta di avviarsi in modalità aperta.

Variabili d'ambiente correlate:

- `FACET_MODELS_DIR`: dove si trovano i pesi dei modelli scaricati automaticamente. Predefinito `<install>/pretrained_models`; impostala quando la cartella di installazione è in sola lettura.
- `FACET_PLUGINS_DIR`: la cartella in cui si cercano i moduli plugin. Predefinito `<install>/plugins`.
- `FACET_HOME`: il launcher dell'app macOS mette dati, configurazione, cache e log in questa sola cartella invece di `~/Library/Application Support/Facet`, `~/Library/Caches/Facet`, `~/Library/Logs/Facet` (per test e CI).
- `FACET_ACCESS_KEY`: impostata dal launcher dell'app macOS. Il visualizzatore rifiuta allora ogni richiesta, tranne `/mcp`, che non porti né il cookie `facet_access` né l'intestazione `X-Facet-Access-Key` con questa chiave; aprire una volta `/api/access?access_key=<key>` imposta il cookie.

> **Avviso:** `viewer.py` non legge mai un `scoring_config.json` dalla directory da cui lo avvii. Se lo avvii da una libreria e la radice dell'installazione non ha una configurazione, gira con i valori predefiniti: un `viewer.edition_password` vuoto e nessuna password del visualizzatore, quindi chiunque può navigare.

```bash
# 1. --config prevale su tutto. Un file mancante è un errore.
python facet.py --config /srv/facet/wedding.json /photos/wedding

# 2. $FACET_CONFIG fornisce il valore predefinito se --config è omesso (Docker lo imposta).
export FACET_CONFIG=/config/scoring_config.json
python facet.py /photos            # legge /config/scoring_config.json
python facet.py --config other.json /photos   # --config prevale comunque

# 3. Nessuno dei due: una configurazione nella DIRECTORY DI LAVORO prevale per gli strumenti CLI.
cd /photos/client-shoot          # contiene il proprio scoring_config.json
python /opt/facet/facet.py .     # valutato con /photos/client-shoot/scoring_config.json

# 4. Nessuno dei due e nulla qui: ripiego sulla configurazione accanto all'installazione.
cd /tmp
python /opt/facet/facet.py /photos   # legge /opt/facet/scoring_config.json
                                     # assente = si usano i valori predefiniti forniti

# 5. viewer.py non esegue mai il passaggio della directory di lavoro.
cd /photos/client-shoot          # contiene il proprio scoring_config.json -- qui è irrilevante
python /opt/facet/viewer.py      # legge comunque /opt/facet/scoring_config.json (o $FACET_CONFIG)
```

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --validate-categories` | Valida le configurazioni delle categorie |

## Tagging

| Comando | Descrizione |
|---------|-------------|
| `python tag_existing.py` | Assegna i tag alle foto senza tag dagli embedding CLIP memorizzati |
| `python tag_existing.py --dry-run` | Visualizza in anteprima i tag senza salvare |
| `python tag_existing.py --threshold 0.25` | Soglia di somiglianza personalizzata (predefinita: il `tag_threshold_percent` del profilo, fornito come 8, cioè 0.08) |
| `python tag_existing.py --max-tags 3` | Limita i tag per foto (predefinito: 5) |
| `python tag_existing.py --force` | Riassegna i tag a tutte le foto |
| `python tag_existing.py --db custom.db` | Usa un database personalizzato |
| `python tag_existing.py --config my.json` | Usa una configurazione personalizzata |

Su CUDA, i profili SigLIP (`12gb`, `16gb`, `24gb`) ora codificano il vocabolario dei tag in fp16, il che cambia i tag di alcune foto. Esegui `python tag_existing.py --force` per riassegnare i tag alle foto etichettate in precedenza. CPU e profili `legacy`/`8gb` restano invariati.

Il passaggio di tagging al termine di una scansione viene saltato quando `tagging.enabled` è `false` o nessuna foto è in attesa di tag.

Questo passaggio, `python facet.py --tag-untagged` e `python tag_existing.py` leggono gli embedding salvati e salvano i tag a blocchi. In caso di interruzione, i blocchi completati restano salvati. Esegui `python facet.py --tag-untagged` per elaborare le foto ancora senza tag. Se stavi sostituendo i tag esistenti con `python tag_existing.py --force`, ripeti quel comando per rietichettare tutte le foto con embedding.

## Validazione del database

| Comando | Descrizione |
|---------|-------------|
| `python validate_db.py` | Valida la coerenza del database (interattivo) |
| `python validate_db.py --auto-fix` | Corregge automaticamente tutti i problemi |
| `python validate_db.py --report-only` | Riporta senza chiedere conferma |
| `python validate_db.py --db custom.db` | Valida un database personalizzato |

Controlli: intervalli dei punteggi, metriche dei volti, corruzione dei BLOB, dimensioni degli embedding, volti orfani, righe la cui chiave esterna punta a una riga mancante, valori statistici anomali. L'esportazione del database del visualizzatore rifiuta un database con tali righe. Questo controllo elenca ognuna di queste righe e non ne elimina nessuna; solo i volti orfani, coperti anche dal controllo dei volti orfani, vengono rimossi da `--auto-fix`. La maggior parte di queste tabelle contiene valutazioni, confronti o album, che una correzione del percorso può ricollegare e un'eliminazione perderebbe.

Sia le riparazioni interattive sia `--auto-fix` prendono il blocco della libreria e ricontrollano i problemi prima di scrivere. La modalità interattiva attende la tua conferma iniziale prima di prendere il blocco. Una libreria occupata termina con 75; un blocco inutilizzabile con 1. `--report-only` e il rifiuto delle riparazioni non richiedono il blocco di riparazione. Per il resto, `validate_db.py` termina con 0 solo quando non è stato trovato nulla di azionabile o ogni problema è stato corretto, con 3 quando restano problemi per una persona (solo report, riparazioni rifiutate o saltate, problemi non risolvibili), e con 2 quando una riparazione di `--auto-fix` è fallita. Il codice 1 resta riservato agli errori di esecuzione. Dopo un ciclo di riparazioni riuscito, la validazione viene ripetuta mantenendo il blocco della libreria. I nuovi risultati determinano il codice 0 o 3, inclusi i problemi emersi dopo una riparazione e quelli risolti da un’altra.

## Manutenzione del database

| Comando | Descrizione |
|---------|-------------|
| `python database.py` | Inizializza o aggiorna lo schema e costruisce gli indici mancanti (vedi nota) |
| `python database.py --info` | Mostra le informazioni sullo schema |
| `python database.py --migrate-tags` | Configurazione una tantum della tabella di ricerca dei tag (filtri sui tag 10-50 volte più veloci) |
| `python database.py --rebuild-fts` | Ricostruisce l'indice di ricerca full-text da didascalie e tag |
| `python database.py --populate-vec` | Riempie la tabella di ricerca vettoriale sqlite-vec dagli embedding |
| `python database.py --refresh-stats` | Aggiorna la cache delle statistiche |
| `python database.py --compact-config` | Elimina da `scoring_config.json` ogni valore uguale al predefinito fornito (prende prima un backup in `0600`) |
| `python database.py --stats-info` | Mostra lo stato e l'età della cache |
| `python database.py --vacuum` | Recupera spazio, deframmenta. Richiede spazio libero sull'unità del database: circa 2,2 volte la dimensione dei dati |
| `python database.py --analyze` | Aggiorna le statistiche del pianificatore di query |
| `python database.py --optimize` | Esegue VACUUM e ANALYZE (stesso spazio libero di `--vacuum`) |
| `python database.py --backup` | Scrive uno snapshot con data e ora, sicuro per il WAL (ne conserva `--keep N`, predefinito 3) |
| `python database.py --export-viewer-db` | Esporta un database leggero per il visualizzatore (senza BLOB, miniature più piccole; incrementale) |
| `python database.py --export-viewer-db --force-export` | Forza una riesportazione completa |
| `python database.py --shrink-face-thumbnails` | Riduce i ritagli dei volti che le scansioni precedenti hanno ingrandito (`--dry-run` li conta prima) |
| `python database.py --cleanup-orphaned-persons` | Rimuove le persone senza volti |
| `python database.py --cleanup-missing-photos` | Segna come sparite le foto non più presenti su disco: escono dalla galleria e dai conteggi, ma le loro righe e decisioni restano per My Taste |
| `python database.py --cleanup-missing-photos --purge` | Elimina invece quelle foto, con i loro tag, volti, decisioni e voci degli album |
| `python database.py --cleanup-missing-photos --dry-run` | Elenca i file mancanti senza cambiare nulla |
| `python database.py --cleanup-missing-photos --force` | Procede anche quando ogni foto sembra mancante (vedi avviso) |
| `python database.py --relink-photos` | Aggiorna i percorsi delle foto che hai spostato tu (anteprima predefinita). Vedi [Ricollegare foto spostate](#ricollegare-foto-spostate) |
| `python database.py --migrate-storage-fs` | Sposta miniature ed embedding dal database al filesystem |
| `python database.py --migrate-storage-db` | Sposta miniature ed embedding dal filesystem di nuovo al database |
| `python database.py --add-user alice --role admin` | Aggiunge un utente (richiede la password) |
| `python database.py --add-user alice --role user --display-name "Alice"` | Aggiunge un utente con nome visualizzato |
| `python database.py --migrate-user-preferences --user alice` | Copia le valutazioni da photos a user_preferences (termina con 1 quando la tabella `user_preferences` manca) |

Scegli un solo comando principale di `database.py` per invocazione; comandi in conflitto e modificatori orfani terminano con codice 2 prima dell'inizializzazione o dei controlli di blocco. `--dry-run` appartiene a `--cleanup-missing-photos` e `--shrink-face-thumbnails`, `--force` e `--purge` a `--cleanup-missing-photos`, `--force-export` a `--export-viewer-db`, `--role` / `--display-name` a `--add-user`, `--user` a `--migrate-user-preferences` e `--keep` a `--backup`. Scrivi per intero i nomi delle opzioni. Senza un comando principale, viene comunque eseguita la normale inizializzazione dello schema.

I backup trattano `--db` come un percorso letterale del file system, compresi spazi, Unicode e i caratteri riservati negli URI come `#`, `?` e `%`, dove il sistema operativo li supporta. L'aggiornamento della vecchia tabella dei confronti è transazionale: una ricostruzione fallita o interrotta conserva i voti originali. Se l'inizializzazione segnala una tabella di recupero `comparisons_new` esistente, ferma il visualizzatore, fai un backup ed esamina entrambe le tabelle dei confronti prima del recupero; l'inizializzazione le conserva di proposito invece di eliminare voti forse recuperabili.

**`python database.py`** costruisce anche gli indici mancanti della galleria (vedi [VIEWER.md](VIEWER.md#indici-della-galleria-e-cache-dei-conteggi)). Su una libreria grande, eseguilo una volta prima di avviare il visualizzatore; può richiedere circa un minuto. Altrimenti il visualizzatore li costruisce in background e nel frattempo rifiuta i salvataggi.

**`--backup`** pubblica uno snapshot completato con un nome univoco con data e ora prima di ruotare i vecchi snapshot. Le esecuzioni nello stesso secondo mantengono snapshot separati; una copia fallita lascia intatti i backup precedenti. Il filesystem di destinazione deve supportare gli hard link. Il nuovo snapshot conta sempre tra le copie conservate. Scritture sovrapposte possono lasciare copie in più temporaneamente, fino al prossimo backup. I file `-wal` e `-shm` di un backup che non esiste più vengono rimossi. Una copia a cui hai dato tu il nome non viene mai rimossa. Un backup il cui processo è stato terminato a forza lascia una cartella nascosta `.<database>.backup-<time>.pending-<id>`, che può essere grande quanto la libreria; il backup successivo la rimuove, e mai la cartella di un backup ancora in corso sullo stesso sistema. Non eseguire nello stesso momento il backup della stessa libreria da Windows e da WSL2, o da due computer: uno dei due può fallire. Una cartella lasciata da una versione precedente di Facet viene solo nominata nell’output: eliminala quando non è in corso alcun backup. Se lo spazio libero non basta, il comando dice quanto ne serve e quanto ce n’è, e non copia nulla. Dopo un backup mostra quanto occupano tutti i backup insieme; `--keep N` stabilisce quanti conservarne.

**`--export-viewer-db`** mantiene, durante la sincronizzazione incrementale, queste modifiche fatte nel visualizzatore: valutazioni, preferiti, decisioni di tenere o rifiutare, album, pile, tag manuali, marcature di volti e oggetti disegnate a mano, posizioni e date impostate a mano e luoghi privati. Sovrascrive invece con il database di scoring quanto segue, quindi modificalo lì: persone (nomi, persone nascoste, unioni, di chi è un volto rilevato), didascalie che anche il database di scoring ha, categorie impostate a mano, foto conservate in **Pulizia** e quali gruppi di selezione sono già revisionati. Un'esportazione incrementale di solito dimentica le unioni rifiutate nel visualizzatore e non copia quelle rifiutate nel database di scoring. I collegamenti tra una foto e le foto da cui è stata creata vengono solo aggiunti: uno rimosso nel database di scoring resta nel visualizzatore. Una foto segnata come cestinata, spostata o sparita su uno dei due lati resta nascosta nel visualizzatore. Le esportazioni complete omettono i luoghi salvati/recenti della sorgente. Vedi [completamento e nuovo tentativo dell'esportazione](DEPLOYMENT.md#esporta-il-database-leggero) per pubblicazione, aggiornamenti dello schema e ripristino dopo un errore. L’esportazione copia lo stato del file e la relativa data. La destinazione dello spostamento e il suo autore restano nella sorgente. Le esportazioni incrementali conservano le indicazioni del visualizzatore. Una segnalazione della sorgente segue il database di scansione. Se una scansione o un nuovo collegamento ritrova il file, l’esportazione incrementale successiva rimuove la segnalazione dal visualizzatore. Le segnalazioni impostate nel visualizzatore restano.

**`--shrink-face-thumbnails`** converte i ritagli dei volti già salvati, senza le foto originali. Un ritaglio ingrandito torna alla dimensione di origine, calcolata dal riquadro salvato; viene ricodificato con `face_thumbnail_quality`, come le miniature delle persone. Un volto manuale, o un ritaglio la cui forma non corrisponde al riquadro, mantiene la dimensione in pixel. Un ritaglio non viene mai sostituito con uno più grande, e riquadri, punti di riferimento e dati di riconoscimento non vengono toccati. Il ritaglio non registra il proprio margine, quindi si assume 0.3, o `crop_padding` se è maggiore: se dei ritagli sono stati creati con un `crop_padding` maggiore di quello attuale (per esempio 0.5), ripristinare quel valore prima di eseguire il comando, altrimenti risultano più piccoli dell'origine (l'80% con 0.5 contro 0.3). `--dry-run` indica quanti ritagli cambierebbero e lo spazio risparmiato. Il lavoro è salvato a blocchi: si può interrompere e rilanciare, e una seconda esecuzione non cambia nulla. Il visualizzatore può restare aperto. Eseguire poi `--vacuum` per restituire lo spazio al disco; serve libero, sull'unità del database, circa 2,2 volte la dimensione dei dati. Prima di iniziare, il log indica la copia `--backup` più recente accanto al database, o dice che non ce n'è nessuna.

**`--migrate-tags`** serve una sola volta. Dopo, scansioni, `--recompute-tags`, `--recompute-tags-vlm` e `tag_existing.py` mantengono la tabella aggiornata. Finché non è popolata, i filtri sui tag usano una ricerca `LIKE` più lenta.

**`--cleanup-missing-photos`** salta le foto già registrate come cestinate, spostate o sparite; una scansione o un ricollegamento che ritrova il file toglie il segno. Con `--purge` svuota anche l'indice vettoriale e azzera i contatori dei confronti del riaddestramento automatico. Lo stato della libreria, come i modelli addestrati, lo stato di sincronizzazione Immich e lo snapshot dei percentili, viene conservato.

> **Avviso:** senza `--force`, `--cleanup-missing-photos` si ferma quando ogni foto risulta mancante, il che di solito significa che un volume non è montato. Controlla il mount prima di aggiungere `--force`.

**Suggerimento sulle prestazioni:** per database di grandi dimensioni (oltre 50k foto), esegui `--migrate-tags`, `--rebuild-fts` e `--populate-vec` una volta, poi `--optimize` di tanto in tanto.

## Visualizzatore web

| Comando | Descrizione |
|---------|-------------|
| `python viewer.py` | Avvia il server su http://localhost:5000 (API + SPA Angular) |
| `python viewer.py --port 5001` | Usa una porta diversa (o imposta la variabile d'ambiente `PORT`; predefinita 5000) |
| `python viewer.py --host 127.0.0.1` | Associa un'interfaccia specifica (predefinita `0.0.0.0`) |
| `python viewer.py --workers 4` | Serve da N processi (predefinito 1) |
| `python viewer.py --reload` | Per sviluppatori: riavvia il server quando un file `.py` cambia. Controlla di continuo tutti i file `.py` nella cartella di Facet, il che può tenere occupato un core del processore. Non si combina con `--workers` |
| `python viewer.py --production` | Uguale a `python viewer.py`; accettato per i file di servizio esistenti |

## Selezione da terminale

Selezione automatica senza interfaccia: la versione da terminale della [selezione automatica](VIEWER.md#selezione-automatica) del visualizzatore. I rifiuti vengono scritti nel database. Gli originali non vengono mai spostati né eliminati; `--copy-keepers` copia le foto conservate in una cartella.

| Comando | Descrizione |
|---------|-------------|
| `python facet.py --auto-cull [PATH]` | Seleziona le foto già nel database sotto `PATH` (cartella o file; nessuno o `all` = intera libreria). **Dry run per impostazione predefinita** |
| `python facet.py /path --auto-cull` | Scansiona `/path`, poi seleziona le foto al suo interno |
| `--apply` | Scrive la selezione: rifiuti, marcature dei gruppi rivisti e coppie di confronto `source='culling'` |
| `--copy-keepers DIR` | Copia in `DIR` ogni foto non rifiutata dell'ambito, con i file collegati RAW / `.xmp` / `.acr` / `.dtdata` dallo stesso nome |
| `--cull-strictness N` | Budget di foto conservate 0–100, più alto = meno foto conservate per gruppo (predefinito: `auto_cull.default_strictness`) |
| `--cull-min-keep N` | Numero minimo di foto conservate per gruppo (predefinito `1`) |
| `--cull-reconsider-existing` | Rivaluta le foto già valutate, preferite, conservate o rifiutate (preservate per impostazione predefinita). |
| `--cull-group-by {all,burst,similar,scene}` | Quali gruppi selezionare (predefinito `all`) |
| `--cull-min-score X` | Rifiuta anche le foto singole con punteggio aggregato inferiore a `X` |
| `--cull-trim-brackets` | Rifiuta anche gli scatti ridondanti dei bracketing di esposizione (il `trim_brackets` del visualizzatore) |
| `--user NAME` | Di chi usare valutazioni e rifiuti; **obbligatorio** in un'installazione multiutente |

- **Dry run.** Senza `--apply` non viene scritto nulla e la cartella di `--copy-keepers` non viene creata. Il riepilogo elenca `groups`, `kept`, `rejected_by_groups`, `rejected_by_score`, `spanning_skipped` e, con `--copy-keepers`, `keepers`, `copied`, `already_present`, `skipped`, `errors` (`would_reject_*` / `would_copy` in un dry run). `--dry-run` stesso è rifiutato. Se un modello di foto da conservare addestrato ha i pesi da correggere, il suo caricamento può comunque riscrivere `scoring_config.json`.
- **Scansione poi selezione** scansiona sempre davvero; la selezione parte solo se la scansione è terminata. Non si può combinare con `--auto-cull PATH`, `--resume`, `--retry-failed` o `--watch`.
- **Regole.** Come nella [selezione automatica del visualizzatore](VIEWER.md#selezione-automatica): ogni gruppo conserva la sua foto migliore più tutto ciò che rientra nel margine di rigore, almeno `--cull-min-keep`. Bracketing, panorami e panorami HDR restano interi. `--apply` segna le foto conservate come **Conserva** e registra le coppie di confronto come `POST /api/culling/auto`; nessun album Highlights viene riempito.
- **Configurazione.** Le impostazioni [`auto_cull`](CONFIGURATION.md#auto-cull), `burst_scoring` e `similarity_groups` provengono dalla configurazione del **server** (`FACET_CONFIG` o il percorso predefinito), non da `--config`. Se i due divergono sulla modalità multiutente, il comando termina con codice 1.
- **Ambito.** L'ambito confronta i percorsi reali locali, quindi le righe salvate prima dell'impostazione di un `path_mapping` non possono essere limitate per cartella: usa `all` o ripeti la scansione. Una raffica, un bracketing o un panorama in parte fuori ambito viene saltato per intero (`spanning_skipped`). I gruppi di simili e di scene sono calcolati dentro l'ambito.
- **`--cull-min-score`** (solo CLI) non rifiuta mai scatti di bracketing o panorama, foto senza punteggio, preferite, valutate o segnate con **Conserva**, né foto già giudicate da una selezione precedente, quindi una seconda esecuzione non rifiuta nulla di nuovo. Risparmia sempre i membri di una raffica. Risparmia i membri di un gruppo di simili quando il raggruppamento li ha trovati (legge le `similarity_groups.max_photos` foto più recenti dell'ambito, predefinito `10000`, e divide un gruppo oltre `similarity_groups.max_group_size`, predefinito `50`, in parti a una soglia più severa, ognuna selezionata come gruppo a sé, così una scena lunga non sfugge più alla selezione). Risparmia i membri di un gruppo di scene solo con `--cull-group-by scene`.
- **Copia.** Le foto rifiutate e i loro file collegati non vengono mai copiati. I file omonimi di cartelle diverse ricevono il suffisso `_1`; una nuova esecuzione salta una foto se questa e tutti i suoi file collegati sono già lì invariati (`already_present`); se uno di essi è cambiato, vengono copiati tutti di nuovo con un altro numero. `DIR` non deve essere, contenere né trovarsi dentro l'ambito, la libreria o qualsiasi cartella che Facet ha scansionato (codice 1, verificato anche in dry run). I file devono trovarsi nell'elenco di cartelle di scansione consentite (`users.*.directories` / `viewer.scan_directories`); se per questo motivo ogni foto viene saltata, il comando termina con codice 3.
- **Utenti.** In un'installazione multiutente `--user` è obbligatorio (codice 1 se manca o se l'utente è sconosciuto). In un'installazione a utente singolo `--user` è ignorato con un avviso e il comando vede tutte le foto anche con una password del visualizzatore impostata. `--apply` prende il blocco della libreria; un dry run no.
- **Errori d'uso (codice 2).** `--apply`, `--copy-keepers` o un `--cull-*` senza `--auto-cull`; `--dry-run`, `--resume`, `--retry-failed` o `--watch` con `--auto-cull`; `--auto-cull PATH` con cartelle posizionali; rigore fuori da 0–100; `--cull-min-keep` inferiore a 1. `--apply` va scritto per intero (non abbrevia più `--apply-recommendations`).
- **Codici di uscita.** `0` successo (dry run e zero gruppi inclusi); `1` errore di prerequisito, configurazione o database; `2` errore d'uso; `75` il blocco della libreria è tenuto da un altro lavoro; `3` la selezione è riuscita ma la copia ha avuto errori o non ha copiato nulla (anche un dry run in cui ogni foto da conservare verrebbe saltata termina con `3`).
- **Riaddestramento** non viene eseguito dentro la CLI. Il contatore dei confronti persiste, e il riaddestramento parte alla prossima azione nel visualizzatore o con un comando `--train-*`. La prima esecuzione può creare `.facet_secret`.

## Flussi di lavoro comuni

### Configurazione iniziale
```bash
python facet.py /path/to/photos     # Valuta tutte le foto (multi-pass automatico)
python facet.py --cluster-faces-incremental # Raggruppa i volti
python database.py --migrate-tags    # Abilita query sui tag più veloci
python viewer.py                    # Visualizza i risultati
```

### Dopo modifiche alla configurazione
```bash
python facet.py --recompute-average                # Aggiorna tutti i punteggi con i nuovi pesi
python facet.py --recompute-category portrait      # Aggiorna solo una categoria (più veloce)
```

### Configurazione del riconoscimento facciale
```bash
python facet.py /path               # Estrae i volti durante la scansione
python facet.py --cluster-faces-incremental     # Raggruppa in persone
python facet.py --suggest-person-merges         # Trova i duplicati
# Usa /persons nel visualizzatore per unire/rinominare
```

### Selezionare uno shooting da terminale
```bash
python facet.py --auto-cull /photos/wedding                     # Anteprima del piano, nulla viene scritto
python facet.py --auto-cull /photos/wedding --apply \
    --copy-keepers ~/wedding-keepers                             # Rifiuta, poi copia le foto conservate
python facet.py /photos/new-shoot --auto-cull --apply --cull-min-score 5   # Scansiona, poi seleziona
```

### Configurazione multi-utente
```bash
# Aggiungi utenti (richiede la password)
python database.py --add-user alice --role superadmin --display-name "Alice"
python database.py --add-user bob --role user --display-name "Bob"
# Modifica scoring_config.json per impostare directories e shared_directories
# Migra le valutazioni esistenti a un utente
python database.py --migrate-user-preferences --user alice
```

### Cambiare il modello di tagging
```bash
# Modifica scoring_config.json: "tagging": {"model": "clip"}
python facet.py --recompute-tags     # Riassegna i tag con il nuovo modello
```

### Cambiare il profilo VRAM
```bash
# Modifica scoring_config.json: "vram_profile": "auto"
# Oppure usa uno specifico: "vram_profile": "8gb"
python facet.py --compute-recommendations  # Controlla le distribuzioni
python facet.py --recompute-average        # Applica i nuovi pesi
```

## Ricollegare foto spostate

Dopo aver spostato i file personalmente, `python database.py --relink-photos` mostra un'anteprima delle mappature percorso vecchio → nuovo e conserva i dati di database di ogni foto. L'anteprima è predefinita.

- **Applicare** richiede l'ID del piano salvato e `--acknowledge-unverified-identity`, perché Facet non può provare che il nuovo file sia l'originale. Arresta visualizzatori e scansioni e rivedi prima il piano.
- **Rifiutati:** percorsi fuori dalle radici configurate o dalla visibilità degli utenti, copie, nomi ambigui, piani obsoleti e mappature dei percorsi.
- **File collegati** devono essere elencati esplicitamente; i tipi includono `sidecar_facet` per `photo.ext.facet.xmp`. I rettangoli manuali richiedono la revisione nell'editor. Lo stato Immich non cambia.
- **Piani** vengono salvati privatamente (0600 su POSIX).
- **Mount:** una cartella leggibile non prova che un volume sia montato, quindi `source_mount_status` resta `not_verified`. Conferma che l'originale sia stato spostato e non sia offline.
- **Codici di uscita:** 75 significa che un altro lavoro tiene il blocco della libreria; 1 significa che il blocco è inutilizzabile. L'anteprima non prende alcun blocco.

Vedi [Ricollegare una foto mancante](RELINK.md) per il contratto completo ed esempi.
