# Référence des commandes

> 🌐 [English](../COMMANDS.md) · **Français** · [Deutsch](../de/COMMANDS.md) · [Italiano](../it/COMMANDS.md) · [Español](../es/COMMANDS.md) · [Português](../pt/COMMANDS.md) · [简体中文](../zh/COMMANDS.md)

[Codes de sortie](#codes-de-sortie) · [Analyse](#analyse) · [Aperçu et export](#aperçu-et-export) · [Opérations de recalcul](#opérations-de-recalcul) · [Reconnaissance faciale](#reconnaissance-faciale) · [Gestion des miniatures](#gestion-des-miniatures) · [Diagnostics](#diagnostics) · [Informations sur les modèles](#informations-sur-les-modèles) · [Optimisation des poids](#optimisation-des-poids-comparaison-par-paires) · [Configuration](#configuration) · [Étiquetage](#étiquetage) · [Validation de la base de données](#validation-de-la-base-de-données) · [Maintenance de la base de données](#maintenance-de-la-base-de-données) · [Visionneuse web](#visionneuse-web) · [Flux de travail courants](#flux-de-travail-courants)

> Étiquettes d'exigence utilisées ci-dessous : `[GPU]` · `[8gb/12gb/16gb/24gb]` / `[12gb/16gb/24gb]` / `[24gb]` (profil VRAM). Voir la [matrice des fonctionnalités](INSTALLATION.md#exigences-par-fonctionnalité).

> **Vous utilisez Docker ?** Chaque commande `python facet.py …` et `python database.py …` ci-dessous devient `docker compose exec -u facet facet python facet.py …`. Indiquez les chemins tels que le conteneur les voit (`/data/photos/...`), pas le chemin de l'hôte. Voir [Commandes du quotidien](INSTALLATION.md#commandes-du-quotidien).

## Codes de sortie

Les superviseurs doivent interpréter le statut en tenant compte de la commande exécutée.

| Code | Signification |
|------|---------|
| `0` | Succès, y compris une analyse sans rien de nouveau à traiter. |
| `1` | Échec d'une condition préalable ou à l'exécution, y compris un fichier de verrou inutilisable. |
| `2` | Arguments invalides rejetés par l'analyseur de ligne de commande, ou plan de relance invalide. Pour `validate_db.py --auto-fix`, une réparation a échoué. |
| `3` | Avec `--copy-keepers`, une copie a échoué ou toutes les photos conservées ont été ignorées, y compris en aperçu. Avec `validate_db.py`, des problèmes subsistent. |
| `4` | L'analyse avait des photos à traiter mais n'en a enregistré aucune : chaque fichier a échoué ou un modèle requis ne s'est jamais chargé. Une analyse dont le thread GPU est mort, ou un `--pass` que la licence commerciale refuse, se termine plutôt avec `1`. |
| `5` | L'analyse n'a pu lire aucune des racines fournies. |
| `75` | Un autre travail détient le verrou de la bibliothèque. Réessayez plus tard. |
| `130` | Une analyse, un rafraîchissement des miniatures ou un échange de piles Immich a été interrompu. |

## Analyse

| Commande | Description |
|---------|-------------|
| `python facet.py /path` | Analyse un répertoire (multi-passes, détection automatique de la VRAM) |
| `python facet.py /path --force` | Note de nouveau tous les fichiers, même inchangés, ainsi qu'un RAW scanné avant qu'un JPEG ou HEIF du même nom se trouve à côté |
| `python facet.py <file> --ai-edit` | Note et légende uniquement ces nouveaux fichiers : une retouche IA importée rejoint la rafale de son original, une photo qu'un module a faite à partir d'autres reste seule ; saute les passes sur toute la bibliothèque (utilisé par l'import de retouches IA et par `link_made_from`) |
| `python facet.py /path --single-pass` | Charge tous les modèles en même temps ; profils `legacy`/`8gb` uniquement (voir [Modes de traitement](#modes-de-traitement)) |
| `python facet.py /path --pass quality` | Exécute uniquement la notation de qualité TOPIQ |
| `python facet.py /path --pass quality-iaa` | Exécute uniquement la notation du mérite esthétique TOPIQ IAA |
| `python facet.py /path --pass quality-face` | Exécute uniquement la notation de qualité TOPIQ NR-Face |
| `python facet.py /path --pass quality-liqe` | Exécute uniquement le diagnostic qualité + distorsion LIQE |
| `python facet.py /path --pass tags` | Exécute uniquement l'étiquetage (le modèle dépend du profil VRAM) |
| `python facet.py /path --pass composition` | Exécute uniquement la détection de motifs de composition SAMP-Net |
| `python facet.py /path --pass faces` | Exécute uniquement la détection de visages InsightFace |
| `python facet.py /path --pass embeddings` | Exécute uniquement l'extraction d'embeddings CLIP/SigLIP (n'écrit aucune étiquette) |
| `python facet.py /path --pass saliency` | Exécute uniquement la détection de saillance du sujet BiRefNet |
| `python facet.py /path --db custom.db` | Utilise un fichier de base de données personnalisé |
| `python facet.py /path --config my.json` | Utilise une configuration de notation personnalisée |
| `python facet.py --resume` | Reprend la dernière analyse interrompue, en échec ou plantée |
| `python facet.py --retry-failed` | Retraite les fichiers en échec lors de la dernière analyse (`--retry-failed all` pour toutes les exécutions) |
| `python facet.py /path --force-since 2026-01-01` | Comme `--force`, mais uniquement pour les photos analysées pour la dernière fois avant cette date |
| `python facet.py /path --watch` | Réanalyse dès que de nouvelles photos apparaissent, après 30 s de calme (`--watch-debounce N`). Liste aussi les dossiers toutes les 600 s pour trouver les photos écrites depuis une autre machine (`--watch-poll N`, `0` = désactivé). `pip install watchdog` pour remarquer aussitôt les changements locaux |
| `python facet.py /path --force-low-space` | Ignore la vérification d'espace libre avant l'analyse |
| `python facet.py /path --force-library-lock` | S'exécute même si un autre travail détient le verrou de la bibliothèque. Dangereux : deux travaux qui écrivent en même temps peuvent perdre des résultats |

Pendant un import continu, un chemin stable depuis un intervalle complet peut déclencher une analyse après quatre intervalles (120 secondes par défaut). Une analyse déclenchée par des changements qui échoue est relancée sans nouvel événement après un puis deux intervalles, dans la limite de trois échecs. Toute photo encore en attente au début d’une analyse en est exclue et analysée plus tard ; cela vaut aussi pour l’analyse initiale et ses relances. Une analyse initiale qui échoue est relancée de la même façon et conserve ses options initiales, y compris `--force`.

**Photos modifiées et remplacées.** Une analyse compare la taille de chaque fichier connu avec la taille enregistrée. Si elle diffère, Facet ouvre le fichier et compare l'image avec la miniature enregistrée. Si seules les métadonnées ont changé (notes ou mots-clés écrits par Lightroom, digiKam ou Facet), les scores restent et seule la nouvelle taille est enregistrée. Si l'image a changé, la photo est notée de nouveau ; les étoiles, favoris, albums, tags manuels, légendes, lieux et dates manuels et catégories imposées sont conservés. Un fichier illisible, ou modifié dans les 10 dernières secondes, attend l'analyse suivante. Quand un programme a écrit des métadonnées dans des milliers de fichiers, l'analyse suivante ouvre chacun une fois ; vous pouvez l'arrêter et relancer une analyse plus tard. Ne sont pas remarquées : une autre image d'exactement la même taille en octets, et les photos sans taille enregistrée (`--backfill-exif-meta` l'enregistre, mais seules les modifications ultérieures sont alors remarquées ; pour les photos modifiées avant, analysez leur dossier avec `--force`). Un fichier RAW ne compte comme modifié que s'il montre une autre scène ou s'il a grossi de plus de 32 Ko, par exemple si une analyse est tombée sur une copie inachevée. Un fichier RAW qui a perdu plus de 8 Ko et montre toujours la même scène a été tronqué : il garde ses scores, et chaque analyse le vérifie de nouveau. Si un programme a réduit le fichier complet, analysez son dossier avec `--force`. `--pass`, `--force-since` et `--retry-failed` ne font pas cette vérification ; `--dry-run` compte seulement les fichiers. Sur un lecteur qui répond lentement, comme un dossier réseau ou un lecteur Windows utilisé depuis Linux ou Docker, l'analyse peut omettre cette vérification pour tous les fichiers et le signale ; analysez le dossier avec `--force` après une modification.

**`--resume`** récupère aussi une analyse tuée par un plantage, un manque de mémoire ou une coupure de courant : une exécution encore marquée `running` dont le heartbeat est plus ancien que `processing.scan_stale_seconds` (120 par défaut). Il réutilise les répertoires de cette exécution. Avec `--force`, il ignore les fichiers déjà re-notés depuis le démarrage de l'exécution (avec `--pass`, seulement les photos ajoutées par cette exécution). Il refuse de démarrer si une autre analyse semble active.

Sans chemins explicites, `--resume` ignore les exécutions sans répertoires d’analyse réutilisables, dont les relances à partir de listes de travail. S’il ne reste aucune analyse de répertoires à reprendre, indiquez les répertoires explicitement ou utilisez `--retry-failed` pour retraiter des fichiers individuels.

**Mise en veille.** Pendant une analyse, ou toute autre commande qui prend le verrou de la bibliothèque, Facet empêche un PC Windows ou un Mac de se mettre en veille de lui-même ; l'écran peut toujours s'éteindre. Cela ne vaut que si l'ordinateur est branché sur le secteur au démarrage de la commande. Pendant que `--watch` attend de nouvelles photos, l'ordinateur peut se mettre en veille. Sous Linux et dans Docker, Facet ne change rien à la mise en veille.

**Codes de sortie pour les superviseurs.** `0` signifie que l'analyse s'est exécutée (ou n'a rien trouvé de nouveau) ; `4` qu'elle avait des photos à traiter et n'en a enregistré aucune ; `5` qu'elle n'a jamais vu la bibliothèque — chaque racine d'analyse est absente ou illisible (un montage réseau mort), de sorte qu'une analyse planifiée échoue bruyamment au lieu de signaler « aucun nouveau fichier » ; `1` couvre aussi le crash du thread de scoring en cours de passe — les photos qu'il n'a pas atteintes sont enregistrées comme échecs de scan ; `--retry-failed` les termine ; `75` que le verrou de la bibliothèque est détenu par un autre travail. `--watch` ne traite `4` ni comme un succès ni comme un échec, et tout autre code de sortie non nul sauf `75` compte dans la limite d'échecs consécutifs au bout de laquelle il abandonne. Une analyse déclenchée par des modifications qui dépasse le généreux délai de 6 heures est interrompue et compte comme un échec, pour qu'un sous-processus bloqué ne puisse pas empêcher la surveillance d'abandonner ; l'analyse initiale en est exemptée, car une première surveillance d'une grande bibliothèque (ou un `--force` initial) dure légitimement plus longtemps. `--watch` transmet `--force-since`, `--single-pass` et `--pass` à chaque analyse qu'il lance, et `--force` à sa seule analyse initiale (forcer chaque analyse déclenchée par un changement re-noterait toute la bibliothèque à chaque fois) ; les listes de travail ponctuelles `--retry-failed` et `--retry-plan` sont refusées avec `--watch`, qui exige aussi au moins un chemin à surveiller. Une erreur de résolution de chemin ou de permission ne rend indisponible que la racine concernée. Si le scan initial en surveillance rencontre un verrou occupé, il réessaie après le délai de stabilisation, sans attendre un événement de fichier, en conservant ses options initiales, dont `--force` ; les scans suivants déclenchés par des événements restent incrémentaux.

Le mode surveillance remarque les nouvelles photos de deux façons. Avec le paquet optionnel `watchdog`, le système signale chaque changement dès qu’il se produit. Un lecteur réseau (SMB, NFS ou un lecteur Windows dans WSL) ne signale pas ce qu’une autre machine écrit : le mode surveillance liste donc aussi les dossiers toutes les 10 minutes. Une telle photo est trouvée dans ce délai. Toute nouvelle photo est analysée une fois que sa taille et sa date n’ont plus changé pendant la période de calme. `--watch-poll SECONDS` change l’intervalle ; `0` désactive ce passage et nécessite `watchdog`. Un intervalle court interroge le serveur plus souvent et peut empêcher un disque de se mettre en veille. Après une analyse complète, chaque analyse suivante ne regarde que les dossiers qui contiennent des photos nouvelles ou modifiées ; les étapes qui la suivent couvrent toujours toute la bibliothèque. Une photo nouvelle ou modifiée relance une analyse de tous les dossiers quand la dernière analyse complète date de plus d’un jour, après une analyse qui a échoué ou n’a rien enregistré, et après qu’un dossier surveillé, ou un dossier contenant des photos déjà vues, n’a pas pu être lu. Une photo modifiée sur une autre machine peut donc attendre cette analyse si son dossier ne reçoit aucune nouvelle photo. Avec `--watch-poll 0`, chaque analyse regarde tous les dossiers.

Sans `watchdog`, comme dans l’image Docker, le mode surveillance se contente de lister les dossiers et l’indique au démarrage. Si un dossier ne peut pas être surveillé (par exemple à cause de la limite inotify du système) ou si sa surveillance s’arrête ensuite, son chemin est signalé et le listage prend le relais ; avec `--watch-poll 0`, redémarrez le mode surveillance pour surveiller de nouveau ce dossier. Le listage reprend aussi un dossier qui disparaît puis revient, et ses anciennes photos ne comptent pas comme nouvelles ; une nouvelle photo manquée entre-temps est lue par la prochaine analyse lancée. Une photo encore en cours de copie au démarrage compte comme déjà présente : la première analyse peut donc la lire incomplète. Un lecteur réseau qui ne répond plus bloque tous les dossiers jusqu’à ce qu’il réponde. Le mode surveillance se termine avec le code `1` si aucun dossier n’est lisible au démarrage ; avec `--watch-poll 0`, aussi quand il ne reste aucun dossier surveillé.

### Suivi des analyses

Facet enregistre chaque analyse (statut, mode, répertoires, compteurs) et chaque erreur par fichier. Ctrl+C marque l'exécution `interrupted`, ce qui permet à `--resume` de la poursuivre. Une analyse interrompue se termine avec le code 130. Les fichiers en échec sont listés et ne sont retentés qu'avec `--retry-failed`. Si une analyse complète ultérieure enregistre une de ces photos, elle quitte la liste à la fin de l'analyse. La visionneuse affiche la progression de l'analyse à partir des lignes `@FACET_PROGRESS` de la CLI. Une analyse qui n'a enregistré aucune photo se termine avec le code 4 (tous les fichiers ont échoué, par exemple parce qu'un modèle requis ne s'est pas chargé) ; une analyse sans rien à faire se termine avec 0 sauf si chaque racine d'analyse est absente ou illisible (code 5, voir ci-dessus), et `--watch` continue de surveiller après un code 4. Une analyse ignorée parce qu'un autre travail détient le verrou de la bibliothèque se termine avec le code 75 ; `--watch` ne la compte pas comme un échec et relance le lot après la période de calme suivante. Après 3 analyses échouées consécutives, analyse initiale comprise, `--watch` s'arrête et se termine avec le code 1.

**Quand une analyse s'arrête après l'enregistrement des photos.** Les étapes sur toute la bibliothèque (rafales, bracketings et panoramas, tags, moments, indésirables, vecteurs) s'exécutent après la dernière photo. Si une analyse est arrêtée ou plante avant la fin de ces étapes, l'analyse suivante les exécute, même si elle ne trouve aucune nouvelle photo ou ne peut en enregistrer aucune (elle se termine alors toujours avec le code `4`). Cette exécution figure sous le nom `post-scan` dans les scans enregistrés de la visionneuse. Si cette exécution échoue elle-même (code 1) ou plante, les analyses suivantes qui n'enregistrent aucune nouvelle photo se contentent d'un avertissement dans le journal : corrigez la cause, puis lancez une fois `python facet.py <dossiers> --resume`. Une analyse qui enregistre de nouvelles photos exécute aussi ces étapes. `--dry-run`, `--ai-edit` et la relance des fichiers en échec depuis la visionneuse ne les exécutent jamais.

**Pendant une analyse très longue.** La galerie n'a pas à attendre la dernière photo pour regrouper les rafales et les bracketings : Facet les regroupe aussi entre deux blocs, la première fois après 2 heures, puis au plus toutes les 2 heures. La pause s'allonge avec la durée du dernier regroupement, qui reste ainsi sous environ 1 % de l'analyse, et le journal contient une ligne à chaque fois. Les étapes de fin s'exécutent quand même et règlent tout : d'ici là, un groupe peut recevoir d'autres photos et changer de meilleure photo. Les panoramas ne sont marqués qu'à la fin : ne triez pas leurs photos avant. Facet laisse tout le regroupement pour la fin quand la mémoire manque, dans une bibliothèque qui contient déjà des panoramas, dans une analyse en passe unique et sur un Mac.

### Modes de traitement

**Multi-passes (par défaut) :** détecte la VRAM et charge les modèles un par un. Chaque passe charge son modèle, traite toutes les photos, puis le décharge, de sorte que des modèles de haute qualité s'exécutent même avec une VRAM limitée. Sur un GPU CUDA avec assez de mémoire libre, les petits modèles comme InsightFace, ou tous les modèles d'un scan qui tient en une seule passe, restent chargés entre les blocs (`keep_loaded`, voir [CONFIGURATION.md](CONFIGURATION.md)).

**Passe unique (`--single-pass`) :** charge tous les modèles en même temps. Plus rapide, mais nécessite plus de VRAM.

- L'esthétique est notée par la tête CLIP+MLP, ce mode vaut donc pour les profils `legacy` et `8gb`.
- Sur `12gb`, `16gb` et `24gb`, le modèle d'esthétique est TOPIQ, que seul le multi-passes exécute. Une demande de passe unique (`--single-pass` ou `processing.mode: "single-pass"`) journalise un avertissement et s'exécute en multi-passes.
- `--pass NAME` et `--dry-run` ignorent cette vérification.
- Le mode commercial conserve la passe unique, car Q-ReAlign natif y note l'esthétique.

**Note de mise à jour :** les versions antérieures enregistraient une esthétique neutre de 5,0 pour chaque photo d'une analyse en passe unique sur `12gb`/`16gb`/`24gb`. Réanalysez ces dossiers avec `--force` en multi-passes. Pour les retrouver : `SELECT path FROM photos WHERE scoring_model = 'topiq' AND aesthetic = 5.0 AND topiq_score IS NULL`.

**Passe spécifique (`--pass NAME`) :** exécute une seule passe, pour mettre à jour certaines métriques sans retraitement complet.

| Passe | Modèle | Sortie | VRAM |
|------|-------|--------|------|
| `quality` | TOPIQ | Score `aesthetic` (0-10) | ~3,5 Go |
| `quality-iaa` | TOPIQ IAA | `aesthetic_iaa` (mérite artistique, entraîné sur AVA) | ~1,4 Go |
| `quality-face` | TOPIQ NR-Face | `face_quality_iqa` (qualité du visage) | ~1 Go |
| `quality-liqe` | LIQE | `liqe_score` + diagnostic de distorsion (flou, surexposition, bruit) | ~1,8 Go |
| `tags` | CLIP / Qwen VLM | Étiquettes sémantiques depuis le vocabulaire configuré | 0-18 Go |
| `composition` | SAMP-Net | `composition_pattern` (8 motifs) + `comp_score` | ~0,8 Go |
| `faces` | InsightFace buffalo_l | Visages, points de repère, clignements, embeddings de reconnaissance | ~1 Go |
| `embeddings` | CLIP ViT-L-14 ou SigLIP 2 NaFlex | `clip_embedding` pour la similarité et l'étiquetage | 3,5-4,3 Go |
| `saliency` | BiRefNet_dynamic | `subject_sharpness`, `subject_prominence`, `subject_placement`, `bg_separation` | ~3 Go |

Les mesures multi-passes utilisent une horloge monotone. Le temps EXIF du lot est le nombre de secondes d'exécution d'exiftool, surtout sur un thread d'arrière-plan qui lit l'EXIF du lot suivant pendant le traitement du lot courant (le lot 0 et les chemins qu'un préchargement a manqués sont lus de façon synchrone) ; il ne fait donc pas partie du décodage. L'attente EXIF est le temps pendant lequel le décodage a été bloqué à recueillir l'EXIF, une partie du décodage également comptée dans les secondes EXIF du lot. La somme des secondes de travail des replis est incluse dans le décodage ; les replis parallèles peuvent se chevaucher. Agrégation et sauvegarde sont des intervalles séparés du thread de scan ; la sauvegarde inclut préparation et commit. Un scan complet produit la vignette de chaque photo là où il la décode, avec une seule ouverture du fichier (un RAW n'est ouvert qu'une fois) : le temps de vignette est donc en secondes-travailleur du pool de décodage (redimensionnement et encodage JPEG), pas un intervalle du thread de scan, et la lecture de l'aperçu intégré, auparavant faite sur le thread de scan, fait maintenant partie du décodage. Les passes restreintes ignorent agrégation et vignettes photo. Les chevauchements décodage/modèles et les reconstructions imbriquées restent inchangés : ne pas additionner tous les compteurs ni convertir les secondes de travail EXIF en pourcentage mural. Le mode mono-passe est exclu. Pour une référence, analyser une copie fixe de 500 RAW/JPEG dans une base temporaire et conserver le résumé, la révision, le profil, les workers, la taille des blocs, le stockage et les conditions de cache. Répéter à conditions identiques. Aucun jeu de référence ni benchmark avant/après fourni ; aucun gain revendiqué.

Le résumé du scan affiche aussi les secondes par modèle (inférence et chargement du modèle pour les chargements qui n'ont pas eu lieu pendant le décodage ; les chargements chevauchés sont listés à part) et un bloc `Stages` : une ligne `busy / wait / occupancy` pour le thread de scan (`scan`, somme de ses étapes séries, déjà dans le détail des temps, plus sa seule attente, sur le décodage) et une par étape du pool de décodage (`decode` est le chargement de l'image, y compris la lecture de l'aperçu intégré d'un RAW, `thumbnail` le redimensionnement et l'encodage JPEG de la vignette stockée, `analyze` le reste du travail d'une photo, `exif_fallback` et `exif_batch`, les appels par lot à exiftool, exécutés à côté du lot précédent), suivies du temps qu'aucun chronomètre ne couvre. Les étapes du pool sont en secondes-travailleur : l'occupation est donc les secondes-travailleur divisées par la taille du pool multipliée par le temps de décodage, sauf `exif_batch`, dont l'occupation est ses secondes d'exiftool divisées par le temps mural du scan entier. `facet.py` journalise aussi une ligne `Post-scan <step>: N.Ns` pour chaque étape de post-scan terminée, même si l'exécution est ensuite interrompue ou échoue, et, une fois tout le post-scan terminé et avant tout `--auto-cull`, une ligne `Process wall:` répartissant le processus entier en démarrage, scoring, post-scan et autre. Ce sont de simples mesures ; elles ne changent rien au score.

Sur un GPU CUDA, dès qu'un chunk est décodé, le même worker de décodage commence par les premières photos du chunk suivant pendant que les modèles du chunk courant tournent, autant que la mémoire libre, la marge de commit Windows et le seuil de croissance du moniteur mémoire le permettent (aucune pour le premier chunk, avec l'auto-ajustement actif après un chunk plus court que l'intervalle du moniteur mémoire, ou avec `keep_in_ram: "never"` ; le cache RAM garde les modèles qu'il garde sans le décodage anticipé). Les limites du chunk ne changent pas et les photos restantes sont décodées comme avant ; l'auto-ajustement reçoit les octets que retient le décodage anticipé et les soustrait des mesures sur lesquelles il décide, si bien que près du seuil de croissance un pas de croissance peut arriver un chunk plus tard. Une photo dont le décodage anticipé a échoué (un chargement échoué, manque de mémoire compris) est décodée de nouveau une fois au début de son chunk et n'est signalée que si cela échoue aussi ; une photo dont le décodage anticipé a levé une erreur de délai est signalée une fois et n'est pas décodée de nouveau (un décodage RAW abandonné par le chargeur après délai compte comme tel). L'EXIF du chunk est lu au début de celui-ci, comme sans lui. `Decode-ahead: X photos in Y chunks (Z re-decoded)` dans le résumé, affiché seulement quand un décodage anticipé a été lancé, indique combien ont été décodées ainsi. Leur temps de décodage chevauche l'inférence du chunk précédent : `Decode wall` n'est donc plus une part de l'attente du thread de scan (c'est `I/O wait`). Les résultats sont identiques.

## Aperçu et export

| Commande | Description |
|---------|-------------|
| `python facet.py /path --dry-run` | Note 10 photos d'échantillon sans enregistrer |
| `python facet.py /path --dry-run --dry-run-count 20` | Note 20 photos d'échantillon |
| `python facet.py --export-csv` | Exporte tous les scores vers un CSV horodaté |
| `python facet.py --export-csv output.csv` | Exporte vers un fichier CSV précis |
| `python facet.py --export-json` | Exporte toutes les métriques stockées vers un JSON horodaté |
| `python facet.py --export-json output.json` | Exporte vers un fichier JSON précis |
| `python facet.py --export-manifest` | Écrit `facet_manifest.json` pour des outils externes comme le module externe Lightroom Classic |
| `python facet.py --export-manifest /path` | Limite le manifeste aux photos sous un chemin |
| `python facet.py --export-manifest --user alice` | Mode multi-utilisateurs : utilise les notes d'Alice (étiquettes et scores restent globaux) |
| `python facet.py --import-lightroom FILE` | Importe les notes, picks et rejets du module externe ; Lightroom gagne |
| `python facet.py --import-lightroom FILE --user alice` | Mode multi-utilisateurs : écrit les notes d'Alice ; **obligatoire** sur une installation multi-utilisateurs |
| `python facet.py --import-sidecars` | Importe notes, libellés, Keep/rejet, GPS manuel et mots-clés depuis les sidecars XMP |
| `python facet.py --import-sidecars /path` | Importe uniquement pour les photos sous un chemin |
| `python facet.py --import-sidecars /path --dry-run` | Affiche un plan JSON des changements et des conflits ; n'écrit rien |
| `python facet.py --import-sidecars /path --sidecar-fields keywords,gps` | Importe uniquement ces groupes : `review` (étoiles, favori, rejet, Keep), `gps`, `keywords` (défaut : tous) |
| `python facet.py --import-sidecars /path --overwrite-sidecar-review` | Applique les champs de revue même par-dessus une modification locale plus récente (`newer_local_edit`) ; à prévisualiser d'abord avec `--dry-run` |
| `python facet.py --import-sidecars --user alice` | Mode multi-utilisateurs : importe notes et Keep/rejet dans le compte d'Alice, pour les photos qu'elle voit |
| `python facet.py --import-sidecars --sidecar-naming full` | Lit `<image.ext>.xmp` / `<image.ext>.facet.xmp` (défaut) ; le fichier le plus récent gagne, mais les étoiles, le libellé et la décision viennent de `<image.ext>.xmp` si ce `.facet.xmp` ne contient aucune évaluation |
| `python facet.py --import-sidecars --sidecar-naming basename` | Lit `<image>.xmp` (extension retirée) ; refuse les noms de base partagés |
| `python facet.py --import-sidecars --sidecar-naming auto` | Accepte l'un ou l'autre nommage ; ignore une photo qui a les deux |
| `python facet.py --import-sidecars --overwrite-manual-gps` | Remplace le GPS manuel déjà défini dans Facet par celui du sidecar |
| `python facet.py --export-sidecars` | Écrit ou fusionne les sidecars `<image>.xmp` pour toutes les photos |
| `python facet.py --export-sidecars /path --reconcile-keywords` | Retire aussi les mots-clés appartenant à Facet qui ne sont plus présents (ExifTool requis) |
| `python facet.py --export-sidecars /path` | Exporte les sidecars uniquement pour les photos sous un chemin |
| `python facet.py --export-sidecars --user alice` | Mode multi-utilisateurs : exporte les notes et Keep/rejet d'Alice, pour les photos qu'elle voit |
| `python facet.py --export-sidecars --embed-originals` | Écrit aussi les métadonnées **dans** les originaux JPEG/HEIC/TIFF/PNG/DNG |
| `python facet.py --export-sidecars --score-to-stars` | Définit `xmp:Rating` à partir du score pour les photos que vous n'avez pas notées et dont le fichier ne contient pas de note à lui, et pour celles dont vous avez remis la note à zéro dans Facet |

Si un sidecar XMP sélectionné disparaît ou change pendant sa lecture, l’import ignore cette photo et continue. Relancez l’import quand le sidecar est stable.

**Simulation.** Sur `12gb`/`16gb`/`24gb`, la colonne d'esthétique affiche `n/a`, car TOPIQ ne s'exécute que dans une vraie analyse (le mode commercial affiche le score Q-ReAlign). L'agrégat la compte comme un 5,0 neutre.

**CSV et JSON.** La colonne `tags` ne contient que les tags IA ; les [tags manuels](VIEWER.md#tags-manuels) n'y figurent pas. Dans le JSON, l'objet `scores` de chaque photo porte toutes les métriques stockées ; NULL, les nombres non finis et les BLOB deviennent `null`. L'export JSON refuse d'écrire sur la base de données ou sur ses fichiers `-wal`/`-shm`/`-journal`.

**Manifeste.**

- L'argument optionnel limite *quelles photos* sont exportées. Le fichier est toujours `facet_manifest.json` dans le répertoire courant.
- Il porte `star_rating`/`is_favorite`/`is_rejected` (globaux, ou ceux de l'utilisateur `--user`), `is_burst_lead`, les tags IA et manuels, et un compteur `pending_corrections`. Un compteur non nul affiche un avertissement qui renvoie vers `--detect-panoramas`.
- _manifeste version 2_ ajoute `burst_group_id`, `sequence_kind`, `sequence_group_id` et `score_stars` (le score converti via `xmp_export.score_to_rating`). Un module externe compilé pour cette version refuse un manifeste plus ancien : réexportez. Voir [le module externe Facet](INTEROP.md#le-module-externe-facet-notes-drapeaux-pick-champs-de-métadonnées-et-mots-clés).

**`--import-lightroom`** lit l'export propre au module externe, `facet_lightroom_state.json` (`{"format":"facet-lightroom-state","version":1,"photos":[...]}`), et non le manifeste. Un fichier au mauvais format est refusé avant toute écriture. La valeur de Lightroom gagne pour chaque champ que le fichier porte ; les champs omis gardent la valeur de Facet. Il affiche `matched=… unmatched=… changed=…`. Voir [Lightroom → Facet](INTEROP.md#lightroom--facet).

**Synchronisation bidirectionnelle des métadonnées.** Facet écrit les notes, libellés de couleur, mots-clés, légendes et régions de visages nommés dans un sidecar `<image>.xmp` standard que lisent Lightroom, darktable, digiKam, immich et d'autres.

- Les originaux ne sont jamais modifiés, sauf avec `--embed-originals` (JPEG/HEIC/TIFF/PNG/DNG uniquement ; le RAW n'est jamais touché).
- Un fichier qui contient déjà tout ce que l'export écrirait reste tel quel, avec sa date de fichier, et compte comme `unchanged`, avec [une exception](INTEROP.md#ce-qui-voyage). Avec `--embed-originals`, cela vaut aussi pour les originaux.
- Les mots-clés sont les tags IA plus vos [tags manuels](VIEWER.md#tags-manuels). Ils sont seulement ajoutés, sauf si `--reconcile-keywords` retire ceux que Facet avait écrits auparavant ; les mots-clés étrangers sont conservés. Voir [Tags manuels et mots-clés XMP](INTEROP.md#tags-manuels-et-mots-clés-xmp).
- L'intégration et la fusion des mots-clés nécessitent **exiftool**. Sans lui, Facet écrit un sidecar XML simple.
- Le résumé compte les fichiers écrits, inchangés, intégrés, manquants et en échec. Toute erreur d'écriture renvoie le code 1, y compris un export partiellement réussi ; les fichiers terminés restent écrits. Les originaux manquants sont ignorés et comptés, et ne font pas échouer la commande à eux seuls. Une sélection vide renvoie 0.

**Import des sidecars.**

- Les mots-clés importés deviennent des [tags manuels](INTEROP.md#tags-manuels-et-mots-clés-xmp) ; `--migrate-tags` n'est pas nécessaire.
- Une décision Facet (Keep, rejet ou indécis) suit la même règle du plus récent, même sans note ni libellé standard à côté.
- Avec `--user`, mots-clés et GPS restent globaux. Avec `--export-sidecars --user`, mots-clés, GPS et date de prise de vue restent globaux.
- Comment un sidecar est comparé aux modifications locales : [Prévisualiser les imports et les conflits](INTEROP.md#prévisualiser-les-imports-et-les-conflits).

### Synchronisation Immich

Poussez les notes et favoris Facet vers un serveur [Immich](https://immich.app/) (à sens unique, Facet → Immich, API REST uniquement). Les ressources sont appariées par `originalPath` grâce aux correspondances de préfixes de chemin du bloc de configuration `immich`.

| Commande | Description |
|---------|-------------|
| `python facet.py --immich-test` | Vérifie la connexion et la clé d'API (`immich.url` + `immich.api_key`, envoyée comme `x-api-key`) |
| `python facet.py --immich-sync` | Pousse les notes en étoiles (1–5) et les favoris ; honore `--dry-run` et `--user` |
| `python facet.py --immich-sync --dry-run` | Rapporte ce qui changerait sans rien écrire |

Seules les notes de 1 à 5 sont envoyées (jamais 0/−1). Un album facultatif de coups de cœur rassemble les photos au-dessus d'un seuil de note. Voir [Configuration — Synchronisation Immich](CONFIGURATION.md#synchronisation-immich).

### Plans de piles Immich

Ces commandes acceptent `--config`, `--db` et `--user` ; en mode multi-utilisateurs, un propriétaire existant est requis. L'aperçu n'écrit jamais. L'application exige l'empreinte du plan examiné.

| CLI | |
|---|---|
| `python facet.py --immich-stacks-plan import --stack-plan-out NEW_JSON` | Prévisualiser les piles distantes à importer localement |
| `python facet.py --immich-stacks-plan push --stack-id UUID --stack-plan-out NEW_JSON` | Prévisualiser les piles locales à créer à distance |
| `python facet.py --immich-stacks-apply PLAN_JSON --ack-stack-plan SHA256` | Appliquer le plan examiné |

- Répétez `--stack-id UUID` pour choisir les groupes source.
- `--stack-plan-out NEW_JSON` écrit un nouveau fichier privé (POSIX `0600`) et n'en écrase jamais un. Sous Windows, choisissez un dossier dont l'ACL limite l'accès à votre compte.
- Limites : 1000 groupes, 1000 membres par groupe, 20000 membres au total, 16 MiB.
- Les correspondances incomplètes et les chevauchements font ignorer tout le groupe. Les groupes existants ne sont jamais mis à jour.

Voir [permissions, conflits et limites de concurrence distante](IMMICH.md#piles-manuelles-import-et-envoi).

## Opérations de recalcul

Ces commandes mettent à jour des métriques ou dérivent de nouvelles données sans réexécuter l'intégralité du pipeline de notation. La plupart réutilisent les miniatures et points de repère stockés et sont légères pour le CPU ; les lignes IA (comme `--generate-captions`) nécessitent un GPU.

| Commande | Description |
|---------|-------------|
| `python facet.py --recompute-average` | Recalcule les scores agrégés et les catégories à partir des métriques stockées (aucune image n'est relue) |
| `python facet.py --recompute-category portrait` | Recalcule les scores d'une seule catégorie |
| `python facet.py --tag-untagged` | Étiquette uniquement les photos sans tags, à partir des embeddings stockés. Avec `12gb`/`16gb`/`24gb`, trie aussi les tags qu'un modèle de vision a écrits avant que Facet ne les trie ; lancez ensuite `--recompute-average` |
| `python facet.py --recompute-tags` | Ré-étiquette toutes les photos avec le modèle configuré |
| `python facet.py --recompute-tags-vlm` | Ré-étiquette toutes les photos avec l'étiqueteur VLM |
| `python facet.py --detect-moments` | Étiquette les nouvelles photos avec leur moment narratif (s'exécute après chaque analyse) |
| `python facet.py --recompute-moments` | Ré-étiquette les moments narratifs de toute la bibliothèque |
| `python facet.py --discover-moments` | Propose un vocabulaire de moments à partir de vos légendes dans `scoring_config.discovered.json` |
| `python facet.py --detect-junk` | Signale captures d'écran, documents, reçus, mèmes et diapositives (s'exécute après chaque analyse) |
| `python facet.py --recompute-junk` | Réévalue `junk_kind` pour toute la bibliothèque |
| `python facet.py --recompute-saliency [chemins]` | `[GPU]` Recalcule la saillance du sujet à partir des miniatures stockées ; `--force` refait tout. Des chemins (fichiers ou dossiers) limitent le recalcul aux photos stockées dessous |
| `python facet.py --recompute-composition-cpu` | Recalcule le score de composition, les lignes directrices et les points de force de chaque photo depuis les miniatures stockées, basé sur des règles (CPU, tout profil). **Remplace les scores de composition de SAMP-Net** ; `--recompute-composition-gpu` les rétablit |
| `python facet.py --recompute-composition-gpu` | `[GPU]` Recalcule le score et le motif de composition de chaque photo avec SAMP-Net depuis les miniatures stockées ; fonctionne aussi sur CPU, plus lentement. Les lignes directrices et les points de force restent inchangés |
| `python facet.py --backfill-composition` | Remplit les valeurs de composition manquantes depuis les miniatures stockées ; une valeur mesurée par un scan n'est jamais remplacée. S'exécute dans `--upgrade-db` |
| `python facet.py --recompute-iqa` | `[GPU]` Remplit les scores TOPIQ IAA, NR-Face et LIQE manquants à partir des miniatures stockées. Fonctionne sur tous les profils ; sur CPU (`legacy`), c'est bien plus lent. Traite par lots, donc la mémoire reste stable sur les grandes bibliothèques ; on peut l'interrompre et le relancer sans risque. Remplit aussi Q-ReAlign quand [`iqa_extended.qrealign` est activé](CONFIGURATION.md#niveau-iqa-étendu-optionnel). |
| `python facet.py --detect-text` | Lit le texte présent dans l'image vers `ocr_text` pour que la recherche le trouve (optionnel, voir la note) |
| `python facet.py --recompute-text` | Relance l'OCR sur toute la bibliothèque |
| `python facet.py --recompute-colors` | Extrait la teinte dominante et la température chaude/froide vers `dominant_hue` / `color_temp` (CPU, rapide) |
| `python facet.py --recompute-form` | Recalcule symétrie, équilibre, entropie des contours, complexité fractale et harmonie colorimétrique (CPU) |
| `python facet.py --recompute-skin-tone` | Recalcule le naturel du teint des portraits (CPU ; simple note de critique indicative) |
| `python facet.py --recompute-distortions` | Étiquette les distorsions probables (flou de bougé, dominante colorée, …) et les corrèle avec `liqe_score` / `noise_sigma` (indicatif) |
| `python facet.py --upgrade-db` | Migre le schéma et exécute la chaîne de remplissage complète (voir la note) |
| `python facet.py --recompute-blinks` | Recalcule la détection de clignement à partir des points de repère stockés (CPU, rapide) |
| `python facet.py --recompute-eyes-expression` | Recalcule les scores yeux ouverts (visages principaux) et expression de chaque photo à partir des visages stockés (CPU, rapide ; n'écrit que les photos qui changent) |
| `python facet.py --recompute-face-signals` | Remplit rétroactivement les scores yeux ouverts + sourire par visage à partir des points de repère stockés (CPU, rapide) |
| `python facet.py --recompute-burst` | Recalcule les groupes de rafales (journalise `Burst state: N rows changed`) |
| `python facet.py --detect-sequences` | Détecte les bracketings d'exposition et les panoramas (s'exécute après chaque analyse ; voir la note) |
| `python facet.py --detect-panoramas` | Détecte les panoramas à partir des miniatures stockées (exécute d'abord la passe des bracketings ; CPU) |
| `python facet.py --detect-duplicates` | Détecte les photos en double via pHash (journalise `Duplicate state: N rows changed`) |
| `python facet.py --sweep-dedup-thresholds [labels.json]` | Évalue les seuils de cosinus des quasi-doublons (précision/rappel avec labels) |
| `python facet.py --generate-captions` | `[GPU]` `[12gb/16gb/24gb]` Génère des légendes IA avec le VLM |
| `python facet.py --translate-captions` | Traduit les légendes anglaises vers la langue configurée (CPU, MarianMT) |
| `python facet.py --extract-gps` | Copie le GPS EXIF dans la base de données ; ignore les lieux définis dans la visionneuse |
| `python facet.py --rescan-gps` | Réextrait le GPS EXIF de toutes les photos (écrase) ; ignore les lieux définis dans la visionneuse |
| `python facet.py --recompute-embeddings` | Recalcule les embeddings CLIP/SigLIP de toutes les photos (requis après un changement de modèle) |
| `python facet.py --score-topiq` | `[GPU]` Recalcule `topiq_score` pour chaque photo ayant une miniature (écrase) |
| `python facet.py --backfill-exif-meta` | Relit avec exiftool la taille du fichier, la compensation d'exposition, le flash, la balance des blancs, le mode de mesure, le mode d'exposition, l'artiste et le copyright des photos dont la taille de fichier est encore vide, sans recalculer les scores. Nécessite exiftool ; reprenable (validation tous les 500 photos) ; les fichiers qu'exiftool ne peut pas lire restent vides et sont comptés (voir `python database.py --cleanup-missing-photos`) |
| `python facet.py --backfill-focal-35mm` | Remplit la focale équivalente 35 mm depuis l'EXIF là où elle manque |
| `python facet.py --backfill-clipping` | Dérive les pourcentages d'écrêtage par canal depuis les histogrammes stockés (reprenable) |
| `python facet.py --backfill-raw-companions [PATH]` | Enregistre quelles photos JPEG/HEIF ont un RAW de même nom à côté d'elles (le filtre *Avec RAW associé* de la galerie). Liste chaque dossier une seule fois et ne décode aucune image. Avec PATH, seulement les photos de ce dossier ou de ses sous-dossiers (un chemin relatif fonctionne). Une bibliothèque existante a besoin d'une analyse ou de cette commande avant que le filtre trouve quoi que ce soit |
| `python facet.py --recompute-silhouette` | Recalcule `is_silhouette` avec la règle fondée sur le visage (voir la note) |
| `python facet.py --repair-int-columns` | Arrondit les valeurs fractionnaires qu'un outil EXIF externe a stockées dans des colonnes entières (comme l'ISO) |
| `python facet.py --repair-neutral-iqa` | Efface les faux scores IQA neutres de 5,0 stockés avant la 1.20 (voir la note) |
| `python facet.py --compute-recommendations` | Analyse la base de données et affiche un résumé de notation |
| `python facet.py --compute-recommendations --verbose` | Affiche des statistiques détaillées |
| `python facet.py --compute-recommendations --apply-recommendations` | Applique automatiquement les correctifs de notation ; ce qui est donné à titre d'information, comme les moyennes par catégorie, n'est pas appliqué |
| `python facet.py --compute-recommendations --simulate` | Prévisualise les changements projetés |

**`--dry-run`** prévisualise les analyses, `--import-sidecars`, `--detect-moments` / `--recompute-moments`, `--detect-junk` / `--recompute-junk`, `--recompute-silhouette` et `--immich-sync`. Les aperçus sur les données enregistrées ouvrent la base existante en lecture seule, sans migrer son schéma ni changer son mode de journal. Les autres commandes qui écrivent dans la base, la configuration, des exports ou des rapports refusent `--dry-run` avec le code de sortie 2 avant toute exécution ; cela comprend l'extraction et la relecture GPS, les recalculs et l'entraînement avec des modèles, le regroupement des visages, les recommandations et les exports de fichiers sidecar. Lancez ces commandes sans `--dry-run` seulement si vous voulez les appliquer. `--auto-cull` a son propre déroulement, avec aperçu par défaut, décrit plus bas.

**`--recompute-average`** ne garde aucun instantané : pour revenir en arrière, restaurez un instantané de poids et recalculez. Après une mise à jour depuis la 1.20 ou une version antérieure, lancez d'abord `--recompute-silhouette`, puis `--recompute-average` deux fois. La première passe enregistre de nouveaux percentiles, si bien que la seconde modifie encore certaines lignes.

**Moments.**

- `--detect-moments` encode chaque nouvelle légende une seule fois dans `caption_embedding`. Le premier remplissage d'une bibliothèque existante se fait de préférence sur GPU ; ajoutez `--limit N` pour l'essayer sur un échantillon.
- Ajoutez `--dry-run --verbose` à `--recompute-moments` (ou `--detect-junk`) pour prévisualiser sans écrire.
- `narrative_moments.vlm_tiebreak` (12gb/16gb/24gb) : quand `narrative_moments.vlm_tiebreak.enabled` est activé, le VLM du profil reclasse les images à faible confiance.
- `--discover-moments` regroupe les embeddings de légende stockés et nomme chaque groupe. Il ne réécrit jamais la configuration active. Exécutez d'abord `--detect-moments` ; ajustez avec `--discover-min-cluster-size N`.
- `--generate-captions` ignore les photos non étiquetées, `other` et à faible confiance quand `narrative_moments.caption_min_confidence > 0`.

**Indésirables.** Les photos propres sont marquées `not_junk`, donc les exécutions suivantes ne vérifient que les nouvelles.

**`--detect-text`** est optionnel : il nécessite `ocr.enabled` dans `scoring_config.json` et `pip install easyocr`. Voir [Configuration — OCR](CONFIGURATION.md#ocr).

**`--detect-sequences`** trouve les bracketings d'exposition d'après l'EXIF, puis les panoramas d'après la géométrie des miniatures, et place la photo de tête de chaque rafale sur son exposition de référence. Il s'exécute aussi dans `--upgrade-db`. Les vues de tri **Bracketings d'exposition** / **Panoramas** / **Panoramas HDR** de la visionneuse et les bascules `hide_brackets` / `hide_panoramas` ne font rien tant qu'il n'a pas été exécuté. Chaque exécution réétiquette toute la bibliothèque, donc le relancer (ou relancer `--detect-panoramas`) choisit une nouvelle image représentative après que vous avez trié l'ancienne.

**`--upgrade-db`** migre le schéma et exécute : extract-gps, recompute-iqa, saliency, backfill-composition, face-signals, blinks, eyes-expression, burst, detect-sequences, average, detect-duplicates. Il garde le score yeux ouverts qu'un visage a déjà : pour les photos scannées sans MediaPipe par une version plus ancienne, lancez d'abord `--recompute-face-signals --force`, qui recalcule tous les visages et remplace aussi les scores de MediaPipe. Il est sans danger à relancer, ne remplace jamais une valeur de composition mesurée par un scan et saute les étapes lourdes comme le sous-titrage. Il redresse aussi les miniatures HEIF laissées couchées par pillow-heif 1.6, avec leurs visages, et recalcule leur composition avec des règles simples (`--recompute-composition-gpu` rétablit celle de SAMP-Net) ; les fichiers originaux ne sont jamais écrits. Les fichiers HEIF qu'il ne peut pas lire sont retentés à l'exécution suivante.

**`--recompute-composition-cpu`** remplace les notes de SAMP-Net par des règles simples qui suivent moins bien les avis des personnes. Dans une bibliothèque notée avec SAMP-Net, utilisez `--recompute-composition-gpu`. Cette commande et `--backfill-composition` enregistrent toutes les 500 photos : un enregistrement dans la visionneuse n'attend plus la fin du traitement, et un traitement interrompu conserve ce qu'il a enregistré. Pour terminer, relancez la même commande ; `--backfill-composition` ne traite que les photos restantes, `--recompute-composition-cpu` recommence au début.

**`--recompute-silhouette`** ne lit que la base de données, valide par lot et honore `--dry-run`.

- Le rapport regroupe les photos selon la façon dont leurs cadres de visages s'alignent sur la miniature : `exact`, `scaled`, `count_mismatch` (appariement non validé), `other`.
- Une photo sans visage, ou dont les cadres ne peuvent pas être situés, est mise à 0.
- Les photos dont `face_count` est NULL, ou avec des visages mais sans miniature, sont laissées telles quelles (`skipped_face_count_null` / `skipped_no_thumbnail`).
- Lancez ensuite `--recompute-average`. Voir [SCORING.md](SCORING.md).

**`--repair-int-columns`** ne lit que la base de données. La galerie les affiche correctement sans cela, mais les filtres de plage et les tris utilisent la valeur stockée, donc une photo affichée à ISO 63 peut être manquée. Les valeurs qui ne peuvent pas être des entiers deviennent NULL.

**`--repair-neutral-iqa`** met à NULL toute valeur exactement égale à 5,0 dans `aesthetic_iaa`, `face_quality_iqa` et `liqe_score`, et affiche le nombre par colonne.

- Il ne touche pas à `aesthetic`, `topiq_score`, `aesthetic_v25` ni `quality_score`.
- Un vrai score d'exactement 5,00 est aussi effacé ; `--recompute-iqa` le remplit de nouveau, avec une valeur parfois légèrement différente.
- Lancez ensuite `--recompute-iqa` et `--recompute-average`.
- Refusé avec `--dry-run` (code de sortie 2). Absent de `--upgrade-db`. Rechargez les pages de galerie ouvertes pour voir les nouvelles plages de filtres.

### Modèles de qualité supplémentaires

Trois modèles PyIQA notent au-delà de l'esthétique TOPIQ principale. Ils partagent la VRAM avec TOPIQ et s'exécutent dans l'analyse multi-passes par défaut.

- **TOPIQ IAA** (`--pass quality-iaa`) : mérite artistique entraîné sur AVA, distinct de la qualité technique. Stocké dans `aesthetic_iaa`.
- **TOPIQ NR-Face** (`--pass quality-face`) : qualité de la région du visage. Stocké dans `face_quality_iqa`.
- **LIQE** (`--pass quality-liqe`) : score de qualité plus un diagnostic de distorsion (flou de bougé, surexposition, bruit). Stocké dans `liqe_score`.

Quand un modèle ne peut pas noter une photo :

- Il stocke NULL, et non un 5,0 neutre. Une erreur de mémoire insuffisante du GPU est d'abord retentée avec la moitié de la taille de lot, jusqu'à une seule image.
- LIQE ignore les miniatures dont le petit côté est inférieur à 224 px (après avoir borné le grand côté à 1024 px).
- NR-Face ignore les photos avec `face_count` 0. Une photo où il ne trouve aucun visage est mémorisée dans `iqa_declined` jusqu'à une réanalyse (`--force`), `--refresh-thumbnails` ou `--fix-thumbnail-rotation`. Mettre à jour pyiqa ne l'efface pas.
- Les autres échecs ne sont pas stockés ; le prochain `--recompute-iqa` réessaie.
- Avec `--pass quality`, `quality-iaa`, `quality-face` et `quality-liqe`, une photo en échec garde sa valeur stockée.
- Une analyse complète consigne une photo dont le modèle TOPIQ échoue, pour `--retry-failed` ; `--pass quality` ne le fait pas.

`--recompute-iqa` ne remplit que les colonnes NULL et ne remplace jamais une valeur stockée, y compris un 5,0 neutre d'une version antérieure. Effacez-les avec `--repair-neutral-iqa`, puis lancez `--recompute-iqa` et `--recompute-average`, ou réanalysez avec `--force`. Voir [Dimensions IQA supplémentaires](SCORING.md#dimensions-iqa-supplémentaires).

### Benchmarks et scores supplémentaires

| Commande | Description |
|---------|-------------|
| `python scripts/compute_aesthetic_clip.py --db <path>` | Remplit `aesthetic_clip` à partir des embeddings en cache (aucune inférence d'image ; absent de l'`aggregate` par défaut). Voir [SCORING.md](SCORING.md#signaux-supplémentaires-hors-agrégat-par-défaut) |
| `python scripts/benchmark_aesthetic.py --db <path> --ava AVA.txt --photo-dir <dir>` | Calcule le SRCC + PLCC par rapport à la vérité terrain AVA pour chaque colonne de score |

### Saillance du sujet

`--pass saliency` et `--recompute-saliency` utilisent BiRefNet-dynamic (`ZhengPeng7/BiRefNet_dynamic`, via `transformers`, ~3 Go de VRAM) pour trouver le sujet, puis dérivent quatre métriques :

- **Netteté du sujet** : le sujet est-il net (variance laplacienne, sujet vs arrière-plan).
- **Prééminence du sujet** : surface du sujet / surface du cadre. Élevée pour un sujet dominant (par ex. macro).
- **Placement du sujet** : score de règle des tiers pour le centroïde du sujet.
- **Séparation de l'arrière-plan** : contraste de contour entre le sujet et l'arrière-plan (qualité du bokeh).

La saillance s'exécute sur tous les profils ; `legacy` l'exécute sur CPU, plus lentement. `--recompute-saliency` fonctionne avec le volume de la bibliothèque hors ligne et est reprenable. Les cartes graphiques (CUDA) et le CPU traitent une photo à la fois : sur une carte de 16 Go, sur 96 photos, une par une a pris 0,21 s par photo avec un pic de 2,32 GiB de VRAM réservée, et quatre par quatre 0,20 s avec 8,06 GiB. Les ordinateurs Apple en traitent au plus deux ; si la mémoire ne suffit pas pour une paire, ses photos sont reprises une par une.

**Sans carte graphique**, sur un PC x86-64 sous Windows ou Linux avec AVX2 et Python 3.11 ou plus récent, le modèle s'exécute avec OpenVINO (`requirements.cpu.txt`, inclus dans toute installation CPU). La première exécution le convertit une seule fois (environ 20 secondes au plus sur le PC cité ci-dessous ; Facet utilise alors jusqu'à 4,7 Gio de mémoire au total) et garde la copie (467 Mo par taille) dans `pretrained_models/openvino` ; une nouvelle révision du modèle ou une nouvelle version d'OpenVINO ou de PyTorch le convertit à nouveau. Une analyse y lit la photo en 768 pixels au lieu de 1024, ce qui prend deux fois moins de temps et trouve le sujet tout aussi bien (288 photos publiques, comparées à des masques faits par des personnes) : sur un Ryzen 5 7600X à 6 cœurs sous Windows, 2,1 s par photo au lieu de 4,3 s (14 photos, avec d'autres programmes en cours). `--recompute-saliency` ne dispose que des petites vignettes enregistrées, sur lesquelles 768 fait un peu moins bien : il garde 1024 et convertit sa propre copie. Un nombre dans `models.saliency.resolution` s'applique aux deux. Un second fichier à côté de la copie (593 Mo au plus) garde le modèle préparé pour le processeur : un démarrage ultérieur le charge en 2,9 s au lieu de 7,9 s sur ce PC (en 1024 pixels). Ce fichier est vérifié à chaque chargement, recréé s'il est endommagé ou si le processeur change, et n'est écrit que s'il reste au moins 2 Gio libres sur le disque. Si OpenVINO manque ou signale une erreur, un avertissement en donne la raison et PyTorch fait le travail : 3,9 s par photo en 768 pixels sous Windows (5 photos), avec les mêmes valeurs. Les Mac utilisent toujours PyTorch.

- **Une photo en échec** est journalisée en ERROR et rien n'est écrit. Une photo jamais notée reste à NULL et est reprise par le prochain `--recompute-saliency` ; une photo qui avait déjà une saillance garde ses valeurs, même avec `--recompute-saliency --force`. Une nouvelle analyse complète (par exemple `python facet.py --force`) stocke NULL pour elle.
- **Une photo sans sujet** stocke NULL pour la netteté, le placement et la séparation, une prééminence de 0.0 et un `subject_bbox` NULL (et un `power_point_score` NULL issu de l'étape de composition). C'est définitif : elle n'est plus mesurée.
- **Les anciennes lignes** stockaient un 5.0 neutre à la place. `--recompute-saliency` les réécrit, et `--backfill-composition` efface celui des points de force, sauf pour une photo mise à jour depuis par un `--pass` : elle le garde jusqu'à un rescan complet. `--recompute-saliency` reprend aussi les photos notées avant l'existence de `subject_bbox`.
- Une métrique facultative NULL est exclue de l'agrégat et son poids est redistribué aux métriques présentes ; ce n'est que si toutes manquent que l'agrégat prend la valeur neutre 5.0. Voir [Système de scoring](SCORING.md).

### Modèles d'étiquetage

Le modèle d'étiquetage dépend du profil VRAM :

| Profil | Modèle | Fonctionnement |
|---------|-------|-------------|
| `legacy` | Similarité CLIP | Similarité cosinus entre les embeddings d'image et de texte d'étiquette. Aucun modèle supplémentaire. |
| `8gb` | Similarité CLIP | Identique à legacy, sur les embeddings CLIP ViT-L-14 stockés. |
| `12gb` | Qwen3.5-2B | Modèle multimodal pour l'étiquetage de scène. |
| `16gb` | Qwen3.5-2B | Modèle multimodal pour l'étiquetage de scène. |
| `24gb` | Qwen3.5-4B | Modèle multimodal plus grand. |

Tous les étiqueteurs mappent leur sortie vers le vocabulaire d'étiquettes configuré. Un mot du VLM hors de ce vocabulaire ne devient une étiquette que s'il s'agit de cette étiquette écrite autrement (séparateurs, singulier/pluriel) ; sinon il est conservé tel quel, ou écarté s'il s'agit du titre de rubrique du prompt « weather » ou « other ». Utilisez `--recompute-tags` pour ré-étiqueter avec le modèle du profil, ou `--recompute-tags-vlm` pour le VLM.

**Quand les étiquettes sont écrites.** Sur les profils de similarité CLIP (`legacy`/`8gb`, et `12gb`/`16gb`/`24gb` quand la passe VLM n'est pas planifiée), une analyse multi-passes étiquette pendant la passe d'embeddings : la catégorie et l'agrégat de l'analyse les utilisent donc déjà. Avec `12gb`, `16gb` et `24gb`, quand un modèle de vision écrit les étiquettes, SigLIP 2 les trie selon leur adéquation à la photo et les deux premières décident de la catégorie (voir [Notation](SCORING.md#le-piège-du-tag-manquant)) ; `--pass tags`, `--recompute-tags` et `--recompute-tags-vlm` les trient aussi. Une exécution avec un autre `--pass` seul (par exemple `--pass embeddings`) n'écrit aucune étiquette. `--pass tags` sur un profil CLIP s'arrête en renvoyant vers `--recompute-tags`. Les lignes existantes gardent leur catégorie jusqu'à `--recompute-average`.

### Modèles d'embedding

Deux modèles d'embedding, sélectionnés par profil VRAM via `clip_config` :

| Config | Modèle | Dimensions | Utilisé par |
|--------|-------|-----------|---------|
| `clip` | SigLIP 2 NaFlex SO400M | 1152 | profils 12gb, 16gb, 24gb |
| `clip_legacy` | CLIP ViT-L-14 | 768 | profils legacy, 8gb |

Les embeddings alimentent l'étiquetage, la détection de doublons, la recherche de photos similaires et l'esthétique CLIP+MLP (legacy/8gb). Changer de modèle nécessite de ré-embedder toutes les photos (`--force`, `--pass embeddings` ou `--recompute-embeddings`).

## Reconnaissance faciale

| Commande | Description |
|---------|-------------|
| `python facet.py --extract-faces-gpu-incremental` | Extrait les visages des nouvelles photos (GPU, parallèle) |
| `python facet.py --extract-faces-gpu-force` | Réextrait les visages de toutes les photos ; ceux d'une photo ne sont remplacés qu'une fois sa nouvelle détection réussie (GPU ; les personnes nommées sont conservées ; extracteur permissif en mode commercial) |
| `python facet.py --cluster-faces-incremental` | Clustering HDBSCAN, conserve les personnes existantes (CPU) |
| `python facet.py --cluster-faces-incremental-named` | Clustering, conserve uniquement les personnes nommées et celles qui ont un visage ajouté manuellement (CPU) |
| `python facet.py --cluster-faces-force` | Re-clustering complet, supprime toutes les personnes sauf celles qui ont un visage ajouté manuellement (CPU) |
| `python facet.py --suggest-person-merges` | Suggère des fusions de personnes possibles |
| `python facet.py --suggest-person-merges --merge-threshold 0.7` | Utilise un seuil plus strict |
| `python facet.py --refill-face-thumbnails-incremental` | Génère les miniatures de visages manquantes (CPU, parallèle) |
| `python facet.py --refill-face-thumbnails-force` | Régénère TOUTES les miniatures de visages (CPU, parallèle) ; un visage dont la photo est illisible garde sa miniature actuelle |

## Gestion des miniatures

| Commande | Description |
|---------|-------------|
| `python facet.py --fix-thumbnail-rotation` | Fait pivoter les miniatures stockées pour qu'elles correspondent à l'orientation EXIF |
| `python facet.py --refresh-thumbnails` | Reconstruit les miniatures RAW à partir de l'aperçu intégré par le boîtier |
| `python facet.py --refresh-thumbnails --refresh-thumbnails-workers 16` | Idem, avec plus de lectures en parallèle |

**`--fix-thumbnail-rotation`** concerne les photos traitées avant la prise en charge de l'orientation EXIF. Il ne lit que l'en-tête EXIF et la miniature stockée.

**`--refresh-thumbnails`** régénère la miniature stockée de chaque photo RAW à travers le profil d'affichage (aperçu du boîtier en priorité, démosaïçage en repli ; voir [CONFIGURATION.md](CONFIGURATION.md#décodage-raw)). Utilisez-le sur une bibliothèque analysée avant l'existence de ce profil : les anciennes miniatures aplatissent les écarts d'exposition entre les vues d'un bracketing. Il ne charge aucun modèle et ne modifie aucun score.

- **La vitesse** dépend du débit du disque ou du réseau, pas du CPU. `--refresh-thumbnails-workers` (8 par défaut) définit le nombre de fichiers lus en même temps : augmentez-le sur un montage réseau rapide, réduisez-le sur un disque local lent. Des valeurs très élevées coûtent en mémoire.
- **Reprenable.** Arrêtez-le avec Ctrl-C et l'exécution suivante reprend où elle s'était arrêtée. Une exécution terminée repart de zéro la fois suivante.
- **Les rendus noirs** (par exemple d'un RAW tronqué) sont écartés : la photo garde son ancienne miniature, est journalisée par son nom et est retentée à l'exécution suivante.
- **Les vues de bracketing** sont rendues sans l'aperçu du boîtier ni gain d'exposition, de sorte que chaque vignette montre ce que le capteur a enregistré (voir [CONFIGURATION.md](CONFIGURATION.md#les-vues-dun-bracketing-saffichent-sans-correction)). Lancez-le après `--detect-sequences`.

### Ce qui met à jour une miniature stockée

Les miniatures sont créées au moment de l'analyse, donc une bibliothèque analysée avant l'existence du profil d'affichage garde l'ancien rendu dans la grille de la galerie. Deux choses les mettent à jour :

| Chemin | Couvre | Coût |
|------|--------|------|
| Une réanalyse (`python facet.py <répertoire>`) | Tout ce qu'elle analyse, miniature et histogramme | Analyse complète |
| `--refresh-thumbnails` | La miniature de chaque ligne RAW | Limité par le stockage, des heures sur une grande bibliothèque |

**Rien ne se passe tout seul.** La vue détail est toujours rendue à neuf, mais la grille de la galerie affiche la miniature stockée. Une bannière rejetable compte les lignes encore en attente. Ce compte peut retarder jusqu'à une heure après une réanalyse ; `--refresh-thumbnails` et `python database.py --refresh-stats` le mettent à jour.

## Diagnostics

| Commande | Description |
|---------|-------------|
| `python facet.py --doctor` | Exécute des contrôles de diagnostic (Python, SQLite, GPU, ONNX Runtime, dépendances, config, base de données) |
| `python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16` | Simule du matériel GPU pour les diagnostics |

`--doctor` rapporte les versions de Python et de SQLite, la build PyTorch/CUDA, le GPU et le pilote, la build et les fournisseurs d'ONNX Runtime, le profil VRAM recommandé, les dépendances optionnelles et l'état de la config et de la base de données. Sur CUDA, il teste aussi le chargement d'ONNX Runtime sur le GPU. Quand PyTorch ou ONNX Runtime n'est pas la bonne build, il affiche la commande `pip install` qui la corrige (voir [ONNX Runtime pour la détection de visages](INSTALLATION.md#onnx-runtime-pour-la-détection-de-visages)).

SQLite 3.7.0 à 3.51.2 a un [défaut rare](https://www.sqlite.org/wal.html#walresetbug) qui peut endommager une base de données quand deux programmes y écrivent au même instant. Il est corrigé dans 3.51.3, 3.50.7 et 3.44.6. Pour une version plus ancienne, `--doctor` affiche une indication avec le moyen d'en obtenir une plus récente : conda, le Python 3.12 d'uv, ou les mises à jour de votre distribution Linux, qui peut le corriger sans changer le numéro. Avec Homebrew, lancez `brew upgrade`. Dans Docker, SQLite vient avec l'image.

`--simulate-gpu NAME` et `--simulate-vram GB` nécessitent `--doctor` ; `--simulate-vram` nécessite aussi `--simulate-gpu`.

| Commande | Description |
|---------|-------------|
| `python facet.py --check-raw-rendering` | Rend 20 photos RAW échantillonnées avec les anciens et les nouveaux réglages de décodage |
| `python facet.py --check-raw-rendering 50` | Échantillonne 50 photos à la place |

Lecture seule. Elle affiche la luminance moyenne de chaque rendu : la luminosité automatique de LibRaw, le démosaïçage à gain fixe et l'aperçu du boîtier. Utilisez-la pour vérifier `raw_decode.bright` sur vos fichiers avant une analyse ou `--refresh-thumbnails`. Les colonnes fixe et aperçu conservent les écarts d'exposition d'un bracketing ; la luminosité automatique les aplatit.

## Informations sur les modèles

| Commande | Description |
|---------|-------------|
| `python facet.py --list-models` | Affiche les modèles disponibles et les exigences de VRAM |

## Optimisation des poids (comparaison par paires)

| Commande | Description |
|---------|-------------|
| `python facet.py --comparison-stats` | Affiche les statistiques de comparaison par paires |
| `python facet.py --optimize-weights` | Optimise les poids à partir de vos comparaisons ; appliqués seulement s'ils réussissent un test sur données écartées (voir la note) |
| `python facet.py --optimize-weights --optimize-force` | Applique les poids optimisés même s'ils échouent au test |
| `python facet.py --optimize-weights --optimize-sources vote,culling` | Entraîne uniquement sur ces sources de comparaison |
| `python facet.py --optimize-weights --optimize-category portrait` | Entraîne une catégorie et écrit son bloc `categories[].weights` v4 |
| `python facet.py --auto-tune-categories` | **Superadmin uniquement** (`--user` en mode multi-utilisateurs) : rapporte l'état de préparation des labels par catégorie (rapport uniquement) |
| `python facet.py --sync-label-comparisons` | Reconstruit les paires dérivées des notes (source=rating) à partir des étoiles, favoris et rejets |
| `python facet.py --train-ranker` | Entraîne le classeur personnel et écrit learned_scores s'il bat l'agrégat |
| `python facet.py --train-ranker --ranker-category portrait` | Entraîne le classeur sur une seule catégorie |
| `python facet.py --train-ranker --train-ranker-force` | Écrit learned_scores même si le seuil de précision n'est pas atteint |
| `python facet.py --train-ranker --user alice` | Entraîne sur les comparaisons de cet utilisateur et écrit ses learned_scores (mode multi-utilisateurs) |
| `python facet.py --train-keeper` | Entraîne la **tête de classement des photos à conserver** à partir de vos décisions de tri (voir la note) |
| `python facet.py --train-keeper --train-keeper-force` | Conserve la tête même si son seuil n'est pas atteint (respecte aussi `--ranker-category` et `--user`) |
| `python facet.py --report-unreviewed-bursts` | Compte les groupes de rafales pas encore examinés (lecture seule) |
| `python facet.py --eval-iqa-srcc` | Rapporte la concordance de chaque métrique IQA/esthétique avec vos notes en étoiles (SRCC ; lecture seule) |
| `python facet.py --evaluate-models SLOT` | Classe les modèles candidats d'un slot selon leur accord avec vos choix (lecture seule ; voir la note) |
| `python facet.py --mine-insights` | Rapport sur les labels, corrélations de métriques, catégories, dérive des percentiles et comparaisons |
| `python facet.py --mine-insights report.json` | Idem, et écrit le rapport complet en JSON |
| `python calibrate.py --db <path> --ava-annotations AVA.txt` | Calibre les poids de catégorie par rapport au [jeu de données AVA](https://github.com/imfing/ava_downloader) (lecture seule ; affiche des propositions) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --categories landscape,portrait --apply` | Limite à ces catégories et écrit les poids dans `scoring_config.json` |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --method nelder-mead` | Choisit l'optimiseur (`de` = évolution différentielle, par défaut ; `nelder-mead` = simplexe local) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --ava-tags` | Utilise aussi les étiquettes AVA (`--ava-tags-only` pour les étiquettes seules ; `--apply-filters` pour ajuster les seuils de filtre) |

**`--optimize-weights`** s'entraîne sur toutes les sources de comparaison, pondérées par la fiabilité. Les nouveaux poids ne sont appliqués que s'ils battent les actuels sur des comparaisons écartées (validation croisée à 5 plis, test de McNemar unilatéral, p < 0.05, gain d'au moins 2 points de pourcentage). L'application recentre aussi le `modifiers.bonus` de la catégorie : ses photos sont réordonnées au lieu d'être toutes décalées. Voir [SCORING.md](SCORING.md).

**`--train-keeper`** apprend à partir des paires `source='culling'` et n'est conservé que s'il bat l'heuristique du tri automatique sur des données écartées. Il alimente les choix du tri automatique et le badge « une meilleure photo existe dans ce groupe ». Tant qu'il n'y a pas assez de paires de tri, l'heuristique est utilisée. Il se réentraîne sur le même déclencheur que `--train-ranker`. `--train-ranker` et `--train-keeper` ne sont testés que sur des photos et des rafales tenues à l'écart de l'entraînement. Ils s'arrêtent avec « not enough choices yet » si vos choix couvrent moins de cinq groupes de photos distincts ou laissent moins de 30 paires à tester ; les scores et la tête déjà enregistrés sont conservés. À partir de 150 paires, si elles couvrent assez de photos distinctes pour le vérifier, chaque exécution de `--train-ranker` choisit aussi avec quelle fidélité elle suit vos choix et combien l'aspect d'une photo compte à côté de ses scores.

**`--evaluate-models SLOT`** slots : `aesthetic`, `quality`, `faces-detect`, `faces-recognize`, `faces-centroid`, `blink`, `face-quality`, `end-to-end`, `weights`.

- `--candidates a,b` choisit les candidats (`stored:<colonne>` ou un nom enregistré).
- `--eval-out PATH` définit la sortie (par défaut `.facet_cache/eval/<slot>-<horodatage>.json`).
- Les slots de visages se comparent aux visages InsightFace stockés plutôt qu'à vos choix, ils ne conviennent donc qu'aux bibliothèques en mode par défaut : `faces-detect` (par défaut `yunet`, `yunet@<conf>`, `blazeface` ; avec `--face-labels` aussi `insightface@640`, `insightface@1024`, `insightface@1280`, `insightface-tiled`, `insightface-tiled-cond`, `yunet-tiled` ; `insightface-tiled-cond` ne découpe en tuiles que si la passe plein cadre trouve un visage de moins de 80 px, et `insightface-tiled-cond@<px>` découpe aussi les images dont le grand côté dépasse `<px>`), `faces-recognize` (`sface`, `sface@<seuil>`), `faces-centroid` (règle le `merge_threshold` de SFace / la fusion automatique), `blink` (balaie le seuil de clignement permissif).
- `--face-labels PATH` (`faces-detect` uniquement) évalue contre des cadres étiquetés à la main via `python -m optimization.face_labels import` au lieu des visages stockés, et fonctionne donc sur n'importe quelle bibliothèque. Le rapport ajoute le rappel par taille de visage (tranches de surface `<0.1% / 0.1-0.5% / 0.5-1% / 1-5% / >5%`, tranches par petit côté `<20 / 20-40 / >40 px`) avec intervalles bootstrap, faux positifs par photo sans visage, secondes par photo (moyenne et médiane, après un appel d'échauffement non chronométré par candidat ; `detector_time_ratio` utilise la médiane), VRAM maximale (à l'échelle de l'appareil) et une section de contrôle cannot-link en aval. Sans `--candidates`, l'ensemble de référence complet indiqué ci-dessus est exécuté ; les deltas `vs_baseline` et les contrôles de la règle d'adoption n'apparaissent que si `insightface@640` fait partie des candidats. `--limit` est ignoré. Avec le `min_face_size` par défaut de 20, la tranche `<20 px` est tout de même rapportée, mais son rappel est d'environ 0, car toute détection de cette taille est filtrée ; passez une `--config` avec `face_detection.min_face_size` à 0 pour mesurer le détecteur non filtré. Lecture seule ; la base n'est pas modifiée. Procédure d'étiquetage : [testdb/README.md](../../testdb/README.md).
- `weights` recalcule le score de chaque photo avec la base (`--config`) et avec chaque candidat, un fichier JSON de surcharge de configuration qui doit porter la liste `categories` complète (les listes sont remplacées en bloc, les poids d'une seule catégorie ne peuvent donc pas voyager seuls ; seuls les `weights` et `modifiers` de chaque catégorie peuvent différer) : `python facet.py --evaluate-models weights --candidates a.json,b.json`. `--candidates` est obligatoire et `--limit` est ignoré. Les deux modes de licence sont toujours rapportés, chacun avec ses métriques indisponibles (en `commercial`, le poids d'une métrique indisponible est supprimé et redistribué sur les autres). Par catégorie et au total, le rapport donne la concordance avec vos choix tranchés (IC, `n_pairs`, `coverage` ; les votes de tous les utilisateurs sont regroupés et un vote répété sur la même paire compte chaque fois pour le minimum de 30 paires et le bootstrap ; un vote entre deux catégories va dans `mixed`), l'IC bootstrap apparié de la différence candidat moins base, le décalage de la distribution des scores sur toutes les photos et un `ship_check` purement informatif. Un groupe de moins de 30 paires tranchées est marqué `insufficient_pairs`. Si la configuration de base est elle-même commercial, le bloc `default` est marqué `meaningful: false` et ignoré par `ship_check`. Lecture seule : rien n'est appliqué et aucun poids par défaut ne change.
- `--limit N` plafonne les photos (600 par défaut) ou les visages de référence (1200 par défaut).

## Configuration

`scoring_config.json` est une **surcharge** : il ne contient que les réglages que vous avez modifiés, par-dessus `config/scoring_config.default.json`. Sans fichier de configuration, Facet tourne sur les valeurs par défaut. Voir [Configuration](CONFIGURATION.md#valeurs-par-défaut-et-votre-surcharge).

Quel fichier est lu :

1. `--config` l'emporte toujours.
2. Sinon `FACET_CONFIG`, s'il est défini. Elle s'applique à `facet.py`, `database.py`, `tag_existing.py`, `diagnostics.py`, `calibrate.py` et `viewer.py`. `viewer.py` n'a pas de `--config` : c'est donc son seul moyen d'être redirigé.
3. Sinon, pour les outils CLI (pas `viewer.py`), un `scoring_config.json` dans le **répertoire de travail**, de sorte qu'une photothèque puisse embarquer sa propre configuration.
4. Sinon le fichier situé à côté de l'installation. S'il est absent, les valeurs par défaut livrées s'appliquent.

Un chemin désigné par `--config` ou `FACET_CONFIG` qui n'existe pas est une erreur, pas un « utiliser les valeurs par défaut ». La visionneuse journalise le chemin manquant et refuse de démarrer en mode ouvert.

Variables d'environnement associées :

- `FACET_MODELS_DIR` : emplacement des poids de modèles téléchargés automatiquement. Par défaut `<install>/pretrained_models` ; à définir quand le dossier d'installation est en lecture seule.
- `FACET_PLUGINS_DIR` : le dossier parcouru pour trouver les modules de plugins. Par défaut `<install>/plugins`.
- `FACET_HOME` : le lanceur de l'app macOS place données, configuration, caches et journaux dans ce seul dossier au lieu de `~/Library/Application Support/Facet`, `~/Library/Caches/Facet`, `~/Library/Logs/Facet` (pour les tests et la CI).
- `FACET_ACCESS_KEY` : défini par le lanceur de l'app macOS. La visionneuse refuse alors toute requête, sauf `/mcp`, qui ne porte ni le cookie `facet_access` ni l'en-tête `X-Facet-Access-Key` avec cette clé ; ouvrir une fois `/api/access?access_key=<key>` pose le cookie.

> **Avertissement :** `viewer.py` ne lit jamais un `scoring_config.json` du répertoire où vous le lancez. Si vous le démarrez depuis une photothèque et que la racine de l'installation n'a pas de configuration, il tourne sur les valeurs par défaut : un `viewer.edition_password` vide et aucun mot de passe de visionneuse, donc tout le monde peut parcourir.

```bash
# 1. --config prime sur tout. Un fichier manquant est une ERREUR.
python facet.py --config /srv/facet/wedding.json /photos/wedding

# 2. $FACET_CONFIG fournit la valeur par défaut si --config est omis (Docker le définit).
export FACET_CONFIG=/config/scoring_config.json
python facet.py /photos            # lit /config/scoring_config.json
python facet.py --config other.json /photos   # --config prime toujours

# 3. Aucun des deux : un config du RÉPERTOIRE DE TRAVAIL prime pour les outils CLI.
cd /photos/client-shoot          # contient son propre scoring_config.json
python /opt/facet/facet.py .     # noté avec /photos/client-shoot/scoring_config.json

# 4. Aucun des deux et rien ici : repli sur le config situé à côté de l'installation.
cd /tmp
python /opt/facet/facet.py /photos   # lit /opt/facet/scoring_config.json
                                     # absent = tourne sur les valeurs par défaut livrées

# 5. viewer.py ne passe jamais par le répertoire de travail.
cd /photos/client-shoot          # contient son propre scoring_config.json -- sans effet ici
python /opt/facet/viewer.py      # lit toujours /opt/facet/scoring_config.json (ou $FACET_CONFIG)
```

| Commande | Description |
|---------|-------------|
| `python facet.py --validate-categories` | Valide les configurations de catégorie |

## Étiquetage

| Commande | Description |
|---------|-------------|
| `python tag_existing.py` | Étiquette les photos non étiquetées à partir des embeddings CLIP stockés |
| `python tag_existing.py --dry-run` | Prévisualise les étiquettes sans enregistrer |
| `python tag_existing.py --threshold 0.25` | Seuil de similarité personnalisé (par défaut : le `tag_threshold_percent` du profil, livré à 8, soit 0.08) |
| `python tag_existing.py --max-tags 3` | Limite les étiquettes par photo (par défaut : 5) |
| `python tag_existing.py --force` | Ré-étiquette toutes les photos |
| `python tag_existing.py --db custom.db` | Utilise une base de données personnalisée |
| `python tag_existing.py --config my.json` | Utilise une configuration personnalisée |

Sur CUDA, les profils SigLIP (`12gb`, `16gb`, `24gb`) encodent désormais le vocabulaire d'étiquettes en fp16, ce qui change les étiquettes de quelques photos. Lancez `python tag_existing.py --force` pour ré-étiqueter les photos étiquetées auparavant. Le CPU et les profils `legacy`/`8gb` ne changent pas.

L'étape d'étiquetage en fin d'analyse est ignorée quand `tagging.enabled` vaut `false` ou qu'aucune photo n'attend d'étiquettes.

Cette étape, `python facet.py --tag-untagged` et `python tag_existing.py` lisent les embeddings enregistrés et sauvegardent les étiquettes par lots. En cas d'interruption, les lots terminés restent enregistrés. Lancez `python facet.py --tag-untagged` pour traiter les photos encore sans étiquettes. Si vous remplaciez les étiquettes existantes avec `python tag_existing.py --force`, relancez cette commande pour réétiqueter toutes les photos ayant un embedding.

## Validation de la base de données

| Commande | Description |
|---------|-------------|
| `python validate_db.py` | Valide la cohérence de la base de données (interactif) |
| `python validate_db.py --auto-fix` | Corrige automatiquement tous les problèmes |
| `python validate_db.py --report-only` | Rapporte sans demander de confirmation |
| `python validate_db.py --db custom.db` | Valide une base de données personnalisée |

Vérifications : plages de scores, métriques de visages, corruption de BLOB, tailles d'embeddings, visages orphelins, lignes dont la clé étrangère désigne une ligne absente, valeurs statistiques aberrantes. L'export de la base du visualiseur refuse une base qui contient de telles lignes. Cette vérification liste chacune de ces lignes et n'en supprime aucune ; seuls les visages orphelins, que la vérification des visages orphelins couvre aussi, sont supprimés par `--auto-fix`. La plupart de ces tables contiennent des notes, des comparaisons ou des albums, qu'une correction de chemin peut rattacher et qu'une suppression perdrait.

Les réparations interactives comme `--auto-fix` prennent le verrou de la bibliothèque et revérifient les problèmes avant d'écrire. Le mode interactif attend votre confirmation initiale avant de prendre le verrou. Une bibliothèque occupée renvoie 75 ; un verrou inutilisable renvoie 1. `--report-only` et le refus des réparations n'ont pas besoin du verrou de réparation. Sinon, `validate_db.py` se termine avec 0 uniquement si rien d'exploitable n'a été trouvé ou si chaque problème a été corrigé, avec 3 quand des problèmes restent à traiter par un humain (rapport seul, réparations refusées ou ignorées, problèmes non réparables), et avec 2 quand une réparation `--auto-fix` a échoué. Le code 1 reste réservé aux erreurs d’exécution. Après un lot de réparations réussi, la validation est relancée sous le même verrou. Les nouveaux résultats déterminent le code 0 ou 3, y compris les problèmes révélés par une réparation et ceux résolus par une autre.

## Maintenance de la base de données

| Commande | Description |
|---------|-------------|
| `python database.py` | Initialise ou met à niveau le schéma et construit les index manquants (voir la note) |
| `python database.py --info` | Affiche les informations du schéma |
| `python database.py --migrate-tags` | Mise en place unique de la table de recherche des étiquettes (filtres d'étiquettes 10 à 50 fois plus rapides) |
| `python database.py --rebuild-fts` | Reconstruit l'index de recherche plein texte à partir des légendes et étiquettes |
| `python database.py --populate-vec` | Remplit la table de recherche vectorielle sqlite-vec à partir des embeddings |
| `python database.py --refresh-stats` | Rafraîchit le cache de statistiques |
| `python database.py --compact-config` | Retire de `scoring_config.json` toute valeur égale à la valeur par défaut livrée (prend d'abord une sauvegarde en `0600`) |
| `python database.py --stats-info` | Affiche l'état et l'ancienneté du cache |
| `python database.py --vacuum` | Récupère de l'espace, défragmente. Nécessite de l'espace libre sur le disque de la base : environ 2,2 fois la taille des données |
| `python database.py --analyze` | Met à jour les statistiques du planificateur de requêtes |
| `python database.py --optimize` | Exécute VACUUM et ANALYZE (même espace libre que `--vacuum`) |
| `python database.py --backup` | Écrit un instantané horodaté et sûr pour le WAL (conserve `--keep N`, 3 par défaut) |
| `python database.py --export-viewer-db` | Exporte une base de données de visionneuse allégée (sans BLOB, miniatures réduites ; incrémental) |
| `python database.py --export-viewer-db --force-export` | Force une réexportation complète |
| `python database.py --shrink-face-thumbnails` | Réduit les vignettes de visage que les anciens scans ont agrandies (`--dry-run` les compte d'abord) |
| `python database.py --cleanup-orphaned-persons` | Supprime les personnes sans visages |
| `python database.py --cleanup-missing-photos` | Marque comme disparues les photos qui ne sont plus sur le disque : elles quittent la galerie et les compteurs, mais leurs lignes et décisions restent pour My Taste |
| `python database.py --cleanup-missing-photos --purge` | Supprime plutôt ces photos, avec leurs étiquettes, visages, décisions et entrées d'albums |
| `python database.py --cleanup-missing-photos --dry-run` | Liste les fichiers manquants sans rien modifier |
| `python database.py --cleanup-missing-photos --force` | Procède même si toutes les photos semblent manquantes (voir l'avertissement) |
| `python database.py --relink-photos` | Met à jour les chemins des photos que vous avez déplacées vous-même (aperçu par défaut). Voir [Relier des photos déplacées](#relier-des-photos-déplacées) |
| `python database.py --migrate-storage-fs` | Déplace les miniatures et embeddings de la base de données vers le système de fichiers |
| `python database.py --migrate-storage-db` | Déplace les miniatures et embeddings du système de fichiers vers la base de données |
| `python database.py --add-user alice --role admin` | Ajoute un utilisateur (demande un mot de passe) |
| `python database.py --add-user alice --role user --display-name "Alice"` | Ajoute un utilisateur avec un nom d'affichage |
| `python database.py --migrate-user-preferences --user alice` | Copie les notes des photos vers user_preferences (se termine avec 1 quand la table `user_preferences` est absente) |

Choisissez une seule commande principale `database.py` par invocation ; des commandes incompatibles ou des modificateurs orphelins quittent avec le code 2 avant l'initialisation et les vérifications de verrou. `--dry-run` appartient à `--cleanup-missing-photos` et `--shrink-face-thumbnails`, `--force` et `--purge` à `--cleanup-missing-photos`, `--force-export` à `--export-viewer-db`, `--role` / `--display-name` à `--add-user`, `--user` à `--migrate-user-preferences`, et `--keep` à `--backup`. Écrivez les noms d'options en entier. Sans commande principale, l'initialisation normale du schéma s'exécute toujours.

Les sauvegardes traitent `--db` comme un chemin littéral du système de fichiers, y compris les espaces, l'Unicode et les caractères réservés des URI comme `#`, `?` et `%`, lorsque le système d'exploitation les accepte. La mise à niveau de l'ancienne table de comparaisons est transactionnelle : une reconstruction échouée ou interrompue conserve les votes d'origine. Si l'initialisation signale une table de récupération `comparisons_new` existante, arrêtez la visionneuse, faites une sauvegarde et examinez les deux tables de comparaisons avant la récupération ; l'initialisation les conserve volontairement au lieu de supprimer des votes peut-être récupérables.

**`python database.py`** construit aussi les index manquants de la galerie (voir [VIEWER.md](VIEWER.md#index-de-la-galerie-et-cache-des-comptages)). Sur une grande bibliothèque, lancez-le une fois avant de démarrer la visionneuse ; cela peut prendre environ une minute. Sinon la visionneuse les construit en arrière-plan et refuse les enregistrements entre-temps.

**`--backup`** publie un instantané terminé sous un nom horodaté unique avant de faire tourner les anciens instantanés. Deux exécutions dans la même seconde gardent des instantanés distincts ; une copie en échec laisse intactes les sauvegardes précédentes. Le système de fichiers de destination doit prendre en charge les liens physiques. Le nouvel instantané compte toujours parmi les copies conservées. Des écritures qui se chevauchent peuvent laisser temporairement des copies supplémentaires jusqu’à la prochaine sauvegarde. Les fichiers `-wal` et `-shm` d'une sauvegarde qui n'existe plus sont supprimés. Une copie que vous avez nommée vous-même n'est jamais supprimée. Une sauvegarde dont le processus a été tué laisse un dossier caché `.<database>.backup-<time>.pending-<id>`, qui peut être aussi volumineux que la bibliothèque ; la sauvegarde suivante le supprime, et jamais le dossier d'une sauvegarde encore en cours sur le même système. Ne sauvegardez pas la même bibliothèque en même temps depuis Windows et WSL2, ou depuis deux ordinateurs : l'une des deux sauvegardes peut échouer. Un dossier laissé par une version antérieure de Facet est seulement nommé dans la sortie : supprimez-le quand aucune sauvegarde n’est en cours. Si l'espace libre ne suffit pas, la commande indique combien il en faut et combien il en reste, et ne copie rien. Après une sauvegarde, elle affiche l'espace que prennent toutes les sauvegardes ensemble ; `--keep N` fixe le nombre de sauvegardes conservées.

**`--export-viewer-db`** conserve, lors d'une synchronisation incrémentale, ces modifications faites dans la visionneuse : notes, favoris, décisions de garder ou de rejeter, albums, piles, tags manuels, marques de visages et d'objets tracées à la main, lieux et dates définis à la main, et lieux privés. Il remplace ce qui suit par la base de scoring, à modifier donc de ce côté : personnes (noms, personnes masquées, fusions, à qui appartient un visage détecté), légendes que la base de scoring contient aussi, catégories définies à la main, photos conservées dans **Nettoyage** et groupes de tri déjà revus. Un export incrémental oublie en général les fusions refusées dans la visionneuse et ne copie pas celles refusées dans la base de scoring. Les liens entre une photo et les photos dont elle est issue sont seulement ajoutés : un lien retiré dans la base de scoring reste dans la visionneuse. Une photo marquée comme mise à la corbeille, déplacée ou disparue d'un côté ou de l'autre reste masquée dans le visualiseur. Les exports complets omettent les lieux enregistrés/récents de la source. Voir [achèvement de l'export et nouvelle tentative](DEPLOYMENT.md#exporter-une-base-de-données-allégée) pour la publication, les mises à niveau de schéma et la reprise après une erreur. L’export copie l’état du fichier et sa date. La destination du déplacement et son auteur restent sur la source. Les exports incrémentaux conservent les marques de la visionneuse. Une marque de la source suit la base d’analyse. Si un scan ou une reconnexion y retrouve le fichier, l’export incrémental suivant enlève sa marque dans la visionneuse. Les marques saisies dans la visionneuse restent en place.

**`--shrink-face-thumbnails`** convertit les vignettes de visage déjà enregistrées, sans les photos originales. Une vignette agrandie retrouve sa taille d'origine, calculée à partir du cadre enregistré ; elle est réencodée avec `face_thumbnail_quality`, comme les vignettes de personnes. Un visage ajouté à la main, ou une vignette dont la forme ne correspond pas à son cadre, garde sa taille en pixels. Une vignette n'est jamais remplacée par une plus lourde, et les cadres, repères et données de reconnaissance ne sont pas modifiés. La vignette n'enregistre pas sa marge ; elle est donc prise égale à 0.3, ou à `crop_padding` s'il est plus grand : si des vignettes ont été créées avec un `crop_padding` supérieur à l'actuel (par exemple 0.5), remettez cette valeur avant de lancer la commande, sinon elles sortent plus petites que leur source (80 % avec 0.5 contre 0.3). `--dry-run` indique combien de vignettes changeraient et l'espace gagné. Le travail est enregistré par lots : il peut être interrompu puis relancé, et un second passage ne change rien. La visionneuse peut rester ouverte. Lancez ensuite `--vacuum` pour rendre l'espace au disque ; il faut environ 2,2 fois la taille des données libre sur le disque de la base. Avant de commencer, le journal nomme la copie `--backup` la plus récente à côté de la base, ou dit qu'il n'y en a pas.

**`--migrate-tags`** n'est nécessaire qu'une fois. Ensuite, les analyses, `--recompute-tags`, `--recompute-tags-vlm` et `tag_existing.py` tiennent la table à jour. Tant qu'elle n'est pas peuplée, les filtres d'étiquettes utilisent une recherche `LIKE` plus lente.

**`--cleanup-missing-photos`** ignore les photos déjà enregistrées comme mises à la corbeille, déplacées ou disparues ; un scan ou un reliage qui retrouve le fichier retire la marque. Avec `--purge`, il vide aussi l'index vectoriel et remet à zéro les compteurs de comparaisons du réentraînement automatique. L'état de la bibliothèque (modèles entraînés, état de synchronisation Immich, instantané de percentiles) est conservé.

> **Avertissement :** sans `--force`, `--cleanup-missing-photos` s'arrête quand toutes les photos semblent manquantes, ce qui signifie généralement qu'un volume est démonté. Vérifiez le montage avant d'ajouter `--force`.

**Astuce de performance :** pour les grandes bases de données (50k+ photos), exécutez `--migrate-tags`, `--rebuild-fts` et `--populate-vec` une fois, puis `--optimize` de temps en temps.

## Visionneuse web

| Commande | Description |
|---------|-------------|
| `python viewer.py` | Démarre le serveur sur http://localhost:5000 (API + SPA Angular) |
| `python viewer.py --port 5001` | Lie un autre port (ou définit la variable d'environnement `PORT` ; 5000 par défaut) |
| `python viewer.py --host 127.0.0.1` | Lie une interface précise (`0.0.0.0` par défaut) |
| `python viewer.py --workers 4` | Sert depuis N processus (1 par défaut) |
| `python viewer.py --reload` | Pour les développeurs : relance le serveur quand un fichier `.py` change. Vérifie sans arrêt tous les fichiers `.py` du dossier de Facet, ce qui peut occuper un cœur du processeur. Incompatible avec `--workers` |
| `python viewer.py --production` | Identique à `python viewer.py` ; accepté pour les fichiers de service existants |

## Tri en ligne de commande

Tri automatique sans interface : la version terminal du [tri automatique](VIEWER.md#tri-automatique) de la visionneuse. Les rejets sont écrits dans la base de données. Les originaux ne sont jamais déplacés ni supprimés ; `--copy-keepers` copie les photos conservées vers un dossier.

| Commande | Description |
|---------|-------------|
| `python facet.py --auto-cull [PATH]` | Trie les photos déjà dans la base sous `PATH` (dossier ou fichier ; aucun ou `all` = toute la bibliothèque). **Simulation par défaut** |
| `python facet.py /path --auto-cull` | Analyse `/path`, puis trie les photos qu'il contient |
| `--apply` | Écrit le tri : rejets, marques de groupes revus et paires de comparaison `source='culling'` |
| `--copy-keepers DIR` | Copie dans `DIR` chaque photo non rejetée de la portée, avec ses compagnons RAW / `.xmp` / `.acr` / `.dtdata` de même nom |
| `--cull-strictness N` | Budget de photos conservées de 0 à 100, plus élevé = moins de photos conservées par groupe (défaut : `auto_cull.default_strictness`) |
| `--cull-min-keep N` | Nombre minimal de photos conservées par groupe (défaut `1`) |
| `--cull-reconsider-existing` | Réexamine les photos déjà notées, favorites, conservées ou rejetées (préservées par défaut). |
| `--cull-group-by {all,burst,similar,scene}` | Groupes à trier (défaut `all`) |
| `--cull-min-score X` | Rejette aussi les photos isolées dont le score global est inférieur à `X` |
| `--cull-trim-brackets` | Rejette aussi les vues redondantes des bracketings d'exposition (le `trim_brackets` de la visionneuse) |
| `--user NAME` | Utilisateur dont les notes et rejets sont utilisés ; **obligatoire** sur une installation multi-utilisateurs |

- **Simulation.** Sans `--apply`, rien n'est écrit et le dossier de `--copy-keepers` n'est pas créé. Le récapitulatif liste `groups`, `kept`, `rejected_by_groups`, `rejected_by_score`, `spanning_skipped` et, avec `--copy-keepers`, `keepers`, `copied`, `already_present`, `skipped`, `errors` (`would_reject_*` / `would_copy` en simulation). `--dry-run` lui-même est refusé. Si un modèle de photos à conserver entraîné doit voir ses poids corrigés, son chargement peut quand même réécrire `scoring_config.json`.
- **Analyse puis tri** analyse toujours réellement ; le tri ne s'exécute que si l'analyse s'est terminée. Il ne peut pas être combiné avec `--auto-cull PATH`, `--resume`, `--retry-failed` ni `--watch`.
- **Règles.** Les mêmes que le [tri automatique de la visionneuse](VIEWER.md#tri-automatique) : chaque groupe conserve sa meilleure photo plus toutes celles dans la marge de sévérité, au moins `--cull-min-keep`. Les bracketings, panoramas et panoramas HDR sont conservés entiers. `--apply` marque les photos conservées **Conserver** et enregistre les paires de comparaison comme `POST /api/culling/auto` ; aucun album Coups de cœur n'est rempli.
- **Config.** Les réglages [`auto_cull`](CONFIGURATION.md#tri-automatique), `burst_scoring` et `similarity_groups` viennent de la configuration du **serveur** (`FACET_CONFIG` ou le chemin par défaut), pas de `--config`. Si les deux divergent sur le mode multi-utilisateurs, la commande se termine avec le code 1.
- **Portée.** Elle correspond aux chemins réels locaux, donc les lignes enregistrées avant la définition d'un `path_mapping` ne peuvent pas être limitées par dossier : utilisez `all` ou réanalysez. Une rafale, un bracketing ou un panorama en partie hors portée est ignoré en entier (`spanning_skipped`). Les groupes de photos similaires et de scènes sont calculés à l'intérieur de la portée.
- **`--cull-min-score`** (CLI uniquement) ne rejette jamais les vues de bracketing ou de panorama, les photos sans score, les favoris, les photos notées ou **Conserver**, ni les photos qu'un tri précédent a déjà jugées, si bien qu'une deuxième exécution ne rejette rien de nouveau. Il épargne toujours les membres d'une rafale. Il épargne les membres d'un groupe de photos similaires quand le calcul des groupes les a trouvés (il lit les `similarity_groups.max_photos` photos les plus récentes de la portée, `10000` par défaut, et scinde un groupe plus grand que `similarity_groups.max_group_size`, `50` par défaut, en morceaux à un seuil plus strict, chacun trié comme un groupe à part, si bien qu'une longue scène n'échappe plus au tri). Il n'épargne les membres d'un groupe de scène qu'avec `--cull-group-by scene`.
- **Copie.** Les photos rejetées et leurs compagnons ne sont jamais copiés. Les fichiers de même nom venant de dossiers différents reçoivent un suffixe `_1` ; une relance ignore une photo si elle et tous ses compagnons s'y trouvent déjà sans changement (`already_present`) ; si l'un d'eux a changé, tous sont copiés à nouveau sous un autre numéro. `DIR` ne doit ni être, ni contenir, ni se trouver dans la portée, la bibliothèque ou un dossier que Facet a déjà analysé (code 1, vérifié aussi en simulation). Les fichiers doivent se trouver dans la liste blanche des dossiers analysés (`users.*.directories` / `viewer.scan_directories`) ; si toutes les photos sont ignorées à cause d'elle, la commande se termine avec le code 3.
- **Utilisateurs.** Sur une installation multi-utilisateurs, `--user` est obligatoire (code 1 sans lui, ou avec un utilisateur inconnu). Sur une installation mono-utilisateur, `--user` est ignoré avec un avertissement et la commande voit toutes les photos même si un mot de passe de visionneuse est défini. `--apply` prend le verrou de la bibliothèque ; une simulation n'en prend aucun.
- **Erreurs d'usage (code 2).** `--apply`, `--copy-keepers` ou un `--cull-*` sans `--auto-cull` ; `--dry-run`, `--resume`, `--retry-failed` ou `--watch` avec `--auto-cull` ; `--auto-cull PATH` avec des dossiers positionnels ; sévérité hors de 0–100 ; `--cull-min-keep` inférieur à 1. `--apply` doit être tapé en entier (il n'abrège plus `--apply-recommendations`).
- **Codes de sortie.** `0` succès (simulation et zéro groupe compris) ; `1` échec de prérequis, de configuration ou de base de données ; `2` erreur d'usage ; `75` le verrou de la bibliothèque est détenu par un autre travail ; `3` le tri a réussi mais la copie a eu des erreurs ou n'a rien copié (une simulation où toutes les photos à conserver seraient ignorées se termine aussi avec le code `3`).
- **Réentraînement.** Il ne s'exécute pas dans la CLI. Le compteur de comparaisons persiste, et le réentraînement a lieu à la prochaine action dans la visionneuse ou avec une commande `--train-*`. La première exécution peut créer `.facet_secret`.

## Flux de travail courants

### Configuration initiale
```bash
python facet.py /path/to/photos     # Note toutes les photos (multi-passes auto)
python facet.py --cluster-faces-incremental # Clusterise les visages
python database.py --migrate-tags    # Active les requêtes d'étiquettes rapides
python viewer.py                    # Visualise les résultats
```

### Après des modifications de configuration
```bash
python facet.py --recompute-average                # Met à jour tous les scores avec les nouveaux poids
python facet.py --recompute-category portrait      # Met à jour une seule catégorie (plus rapide)
```

### Configuration de la reconnaissance faciale
```bash
python facet.py /path               # Extrait les visages pendant l'analyse
python facet.py --cluster-faces-incremental     # Regroupe en personnes
python facet.py --suggest-person-merges         # Trouve les doublons
# Utilisez /persons dans la visionneuse pour fusionner/renommer
```

### Trier une séance depuis le terminal
```bash
python facet.py --auto-cull /photos/wedding                     # Aperçu du plan, rien n'est écrit
python facet.py --auto-cull /photos/wedding --apply \
    --copy-keepers ~/wedding-keepers                             # Rejette, puis copie les photos conservées
python facet.py /photos/new-shoot --auto-cull --apply --cull-min-score 5   # Analyse, puis tri
```

### Configuration multi-utilisateurs
```bash
# Ajoute des utilisateurs (demande un mot de passe)
python database.py --add-user alice --role superadmin --display-name "Alice"
python database.py --add-user bob --role user --display-name "Bob"
# Modifie scoring_config.json pour définir directories et shared_directories
# Migre les notes existantes vers un utilisateur
python database.py --migrate-user-preferences --user alice
```

### Changement de modèle d'étiquetage
```bash
# Modifie scoring_config.json : "tagging": {"model": "clip"}
python facet.py --recompute-tags     # Ré-étiquette avec le nouveau modèle
```

### Changement de profil VRAM
```bash
# Modifie scoring_config.json : "vram_profile": "auto"
# Ou utilise un profil spécifique : "vram_profile": "8gb"
python facet.py --compute-recommendations  # Vérifie les distributions
python facet.py --recompute-average        # Applique les nouveaux poids
```

## Relier des photos déplacées

Après avoir déplacé vous-même des fichiers, `python database.py --relink-photos` prévisualise les correspondances ancien → nouveau chemin et conserve les données en base de chaque photo. L'aperçu est le mode par défaut.

- **Appliquer** exige l'ID du plan enregistré et `--acknowledge-unverified-identity`, car Facet ne peut pas prouver que le nouveau fichier est l'original. Arrêtez les visionneuses et les analyses, et examinez d'abord le plan.
- **Refusés :** les chemins hors de vos racines configurées ou de la visibilité de l'utilisateur, les copies, les noms ambigus, les plans périmés et les correspondances de chemins.
- **Les compagnons** doivent être listés explicitement ; les types incluent `sidecar_facet` pour `photo.ext.facet.xmp`. Les rectangles manuels nécessitent une révision dans l'éditeur. L'état Immich reste inchangé.
- **Les plans** sont enregistrés en privé (0600 sous POSIX).
- **Montages :** un dossier lisible ne prouve pas qu'un volume est monté, donc `source_mount_status` reste `not_verified`. Confirmez que l'original a été déplacé, et non mis hors ligne.
- **Codes de sortie :** 75 signifie qu'un autre travail détient le verrou de la bibliothèque ; 1 signifie que le verrou est inutilisable. L'aperçu ne prend aucun verrou.

Voir [Relier une photo déplacée](RELINK.md) pour le contrat complet et des exemples.
