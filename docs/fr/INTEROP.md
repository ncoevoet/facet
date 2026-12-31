# Recettes d'interopérabilité avec les éditeurs

> 🌐 [English](../INTEROP.md) · **Français** · [Deutsch](../de/INTEROP.md) · [Italiano](../it/INTEROP.md) · [Español](../es/INTEROP.md) · [Português](../pt/INTEROP.md) · [简体中文](../zh/INTEROP.md)

Recettes pas à pas pour faire circuler les notes, libellés et tags de Facet vers et depuis Lightroom, Capture One, digiKam et darktable. Pour la référence complète des options `--export-sidecars` / `--import-sidecars` et la correspondance des champs (`xmp:Rating`, `xmp:Label`, `dc:subject`), voir [Commandes — Aperçu et export](COMMANDS.md#aperçu-et-export).

Les originaux ne sont jamais modifiés, sauf si vous demandez l'intégration : `--embed-originals` en ligne de commande, ou **Écrire les métadonnées dans le fichier** dans le visualiseur.

## Ce qui voyage

Les positions manuelles et les décisions de revue ne voyagent que lorsque vous exportez les métadonnées dans le visualiseur ou lancez `--export-sidecars`.

- **GPS** : utilise `exif:GPSLatitude` / `exif:GPSLongitude`. Seules les positions définies manuellement sont exportées, si bien que le GPS issu du scan ne remplace jamais celui du fichier. `--embed-originals` écrit aussi le GPS EXIF dans les originaux compatibles. Effacer une position exporte un effacement explicite ; un champ absent n'efface jamais une position à l'import.
  - **Utiliser le lieu du fichier** annule une position manuelle : l'export suivant retire les coordonnées que Facet a écrites dans le sidecar et remet celles qu'elles avaient remplacées. Facet reconnaît les siennes grâce à `facet:GPSWritten` : des coordonnées qui n'y correspondent plus viennent d'un autre programme et restent, tout comme celles d'un sidecar écrit avant que Facet ne garde cette copie. Un original dans lequel vous avez intégré la position la conserve.
  - **Seule la bibliothèque qui a eu la position la retire.** Facet garde la liste des positions manuelles que chaque photo a eues, et une base de données du visualiseur la reçoit avec l'export. Une bibliothèque reconstruite ou une seconde bibliothèque qui n'a jamais eu la position laisse le sidecar tel quel, tout comme une bibliothèque qui l'a abandonnée avant que Facet ne garde cette liste.
- **Date de prise de vue.** Une date corrigée est exportée en `exif:DateTimeOriginal`, avec `facet:DateState` à `set`, et en `photoshop:DateCreated` avec la même date et la même heure lorsque le fichier n'en a pas et n'a pas non plus d'`IPTC:DateCreated` différente. Avec `--embed-originals`, elle va seulement dans le XMP de l'original : l'EXIF `DateTimeOriginal` est l'heure de l'appareil et n'est jamais écrasé.
  - **L'heure de l'appareil voyage aussi.** `facet:CameraDateTimeOriginal` la contient et `facet:TimeCorrection` contient la correction. Une photo non corrigée ne reçoit ni l'un ni l'autre, et son sidecar reste tel quel.
  - **Les dates d'un autre programme sont conservées.** Une `DateCreated` que Facet n'a pas écrite n'est jamais modifiée ni retirée : pour un scan, ce peut être la seule date vraie. Une `exif:DateTimeOriginal` remplacée par une correction est conservée dans `facet:DateTimeOriginalReplaced`. Facet reconnaît ses propres valeurs grâce à `facet:DateCreatedWritten` et `facet:DateTimeOriginalWritten` ; une date qui ne leur est plus égale a été définie par un autre programme et compte comme la sienne. Une correction écrite par une autre bibliothèque est conservée de la même façon, car pour un scan sans date ce peut être la seule date ; une fois remise en place, elle compte comme la date d'un autre programme. Une seule valeur remplacée est conservée : quand un autre programme définit une nouvelle date par-dessus une correction, cette nouvelle date prend sa place, et quand une date a déjà été remplacée, une correction ultérieure venant d'une autre bibliothèque n'est pas conservée en plus.
  - **Une date que Facet ne pourrait pas remettre n'est pas remplacée.** ExifTool tronque ou refuse une valeur telle que `circa 1950`, `15.06.1987` ou `0000:00:00 00:00:00`. Avec ExifTool, l'export d'une photo corrigée dont le fichier en contient une échoue et indique la photo et la valeur ; rien ne change dans le fichier. Modifiez ou retirez la date dans le programme qui l'a écrite, puis exportez à nouveau. Sans ExifTool, l'export fonctionne et garde la valeur telle quelle.
  - **Utiliser la date du fichier** annule tout cela : l'export suivant retire les dates corrigées et remet en place celle qui avait été remplacée. Une heure de l'appareil présente dans le fichier qui n'est pas la date de la photo après la réinitialisation y reste. Pour un fichier sans EXIF `DateTimeOriginal`, **Utiliser la date du fichier** et un nouveau scan ignorent la date que Facet a intégrée et prennent la date qu'elle a remplacée, puis l'heure de l'appareil enregistrée, puis `CreateDate`.
  - **Seule la bibliothèque qui avait la correction la retire.** Une bibliothèque reconstruite, une seconde bibliothèque ou celle dans laquelle le fichier a été déplacé ne sait pas pourquoi le fichier porte une date corrigée, et pour un scan sans date ce peut être la seule date. Ses exports laissent tous ces champs tels quels. Il en va de même pour une correction réinitialisée avant que Facet n'en tienne la liste : pour retirer une telle date, corrigez la photo avec exactement cette date, choisissez **Utiliser la date du fichier** et exportez.
  - **Un sidecar illisible n'est pas remplacé.** L'export de cette photo échoue, car le sidecar peut contenir une telle date.
  - **Toutes ces heures sont des heures locales, au fuseau inconnu.** Facet n'enregistre aucun fuseau, il n'écrit donc pas de `exif:OffsetTimeOriginal`.
  - **Fichiers écrits par des versions antérieures.** `--embed-originals` écrasait auparavant l'EXIF `DateTimeOriginal`. L'heure de l'appareil a disparu d'un tel fichier, et **Utiliser la date du fichier** lit l'heure corrigée, sauf si la bibliothèque a encore l'heure de l'appareil.
- **Quelle heure affichent les autres éditeurs.** Pour un original dont l'EXIF contient encore l'heure de l'appareil, les programmes qui donnent la priorité à l'EXIF sur le XMP affichent l'heure de l'appareil, pas la correction. Un programme qui veut l'heure corrigée lit `exif:DateTimeOriginal` tant que `facet:DateState` vaut `set`. Pour reporter la correction dans un autre éditeur, appliquez-y le même décalage.
- **Garder et rejeter.** Garder est indépendant des étoiles et des favoris. Rejeter efface Garder, les étoiles et le favori.

L'espace de noms XMP propre à Facet, `https://github.com/ncoevoet/facet/ns/1.0/`, ajoute :

| Tag | Valeurs | Rôle |
|---|---|---|
| `facet:ReviewDecision` | `kept`, `rejected`, `undecided` | Décision de revue de Facet |
| `facet:ScoreRating` | un nombre d'étoiles | Les étoiles que Facet a tirées du score |
| `facet:Favorite` | `0` | Un favori que vous avez retiré dans Facet, pour qu'un import le retire aussi |
| `facet:GPSState` | `set`, `cleared` | Indique si Facet a défini ou effacé la position |
| `facet:GPSWritten` | `latitude,longitude` en degrés, p. ex. `48.8583,2.35` | Les coordonnées que Facet a écrites dans le sidecar |
| `facet:GPSReplaced` | La même forme | Les coordonnées d'un autre programme dont une position manuelle a pris la place |
| `facet:DateState` | `set` | La date de prise de vue du sidecar provient de Facet |
| `facet:DateTimeOriginalWritten`, `facet:DateCreatedWritten` | Heure locale ISO, p. ex. `2024-12-20T21:03:10` | La valeur que Facet a écrite dans `exif:DateTimeOriginal` et dans `photoshop:DateCreated` |
| `facet:DateTimeOriginalReplaced` | La valeur remplacée telle qu'elle était | L'`exif:DateTimeOriginal` d'un autre programme dont une date corrigée a pris la place |
| `facet:CameraDateTimeOriginal` | Heure locale ISO, p. ex. `2024-12-20T21:00:10` ; une valeur enregistrée qui n'est pas une date et heure complète est écrite telle quelle | L'heure de prise de vue d'origine de l'appareil pour une photo corrigée |
| `facet:TimeCorrection` | `+3m`, `-9h41m`, `+1d2h5s` | Heure corrigée moins heure de l'appareil, en jours, heures, minutes et secondes |
| `facet:KeywordState` | JSON (`version` 1 ; listes `owned`, `deleted`, `ai`, `manual`) | Quels mots-clés Facet a écrits |
| `facet:RegionOwner` | `Facet` | Les régions de visages MWG écrites par Facet |

`facet:KeywordState` permet à `--reconcile-keywords` de ne retirer que les noms appartenant à Facet, et empêche une ancienne étiquette IA de devenir un tag manuel à l'import. `facet:RegionOwner` permet à ExifTool de ne remplacer que les régions de visages de Facet.

Comment `--import-sidecars` applique une décision Facet :

- Il applique une décision lorsque les champs de revue standard concordent avec elle ou sont absents. Un sidecar avec une décision mais sans note laisse vos étoiles telles quelles, sauf si c'est un rejet.
- Si l'état de rejet standard diffère, un autre éditeur a modifié les champs standard. Facet ignore sa décision privée et applique aux champs standard la vérification « le plus récent gagne » fondée sur la date du scan.
- Toute décision suit aussi la règle du plus récent, si bien qu'un export plus ancien ne peut pas annuler une décision plus récente. L'exception est une photo que vous n'avez jamais revue dans Facet (ni étoiles, ni favori, ni Garder, ni rejet, maintenant ou avant une remise à zéro) : elle prend les étoiles, le libellé et la décision du sidecar, quel que soit l'âge du fichier. Les notes données avant le premier scan sont importées, et une bibliothèque réanalysée retrouve ses décisions. Les étoiles qui portent la marque de Facet (`facet:ScoreRating`) ne sont pas importées : personne ne les a données.

Autres règles :

- Le GPS manuel déjà présent dans Facet est conservé, sauf si vous ajoutez `--overwrite-manual-gps`. Les coordonnées invalides ou incomplètes sont ignorées.
- `--user alice` limite les imports et exports aux dossiers visibles de cet utilisateur et à ses décisions privées. Le GPS reste partagé. Sans `--user`, le CLI travaille sur l'état global.
- Les imports globaux (sans `--user`), y compris les aperçus `--dry-run`, n'ont pas besoin du secret de connexion du visualiseur.
- L'export n'écrit un champ que si vous l'avez revu dans Facet, maintenant ou avant une remise à zéro : les étoiles si vous avez noté la photo, le libellé si vous l'avez mise en favori, les deux si vous l'avez rejetée, et la décision après l'une de ces actions ou après « Garder ». Tout le reste demeure tel que l'appareil ou un autre éditeur l'a laissé. Si vous avez noté la photo, l'avez mise en favori ou gardée, ou avez annulé un rejet, un rejet présent dans le fichier (note −1 ou libellé rouge) est retiré.
- Les étoiles tirées du score (`score_to_rating`) portent la marque de Facet (`facet:ScoreRating`). Pour une photo que vous n'avez jamais notée, elles ne sont écrites que si le sidecar n'a pas de note, a un 0 ou a des étoiles qui portent cette marque, et si la photo elle-même n'a pas de note à elle ; avec `only_when_unrated: false`, elles remplacent n'importe quelle note. Une photo que vous avez notée puis remise à zéro les reçoit aussi. Sans ExifTool, Facet ne peut pas voir une note placée dans la photo.
- Un export ultérieur retire les étoiles marquées dès que le score n'en donne plus, que la conversion est désactivée, ou que vous mettez la photo en favori ou la gardez (ces deux derniers cas seulement avec `only_when_unrated: true`, la valeur par défaut), sauf si un autre programme a changé la note entre-temps. Il faut ExifTool pour cela.
- Les étoiles écrites par une version antérieure à la 1.34.0 n'ont pas de marque. Facet les prend donc pour la note d'une personne : il ne les met pas à jour et ne les retire pas. Un export avec `only_when_unrated: false` les met à jour et les marque, mais il remplace aussi les notes données dans d'autres programmes, et celles-ci ne peuvent pas être récupérées. Ne l'utilisez que pour des dossiers qui n'en contiennent pas.
- Sans ExifTool, un export réglé pour écraser les sidecars existants remplace tout le fichier, ces valeurs comprises.
- Avec ExifTool, l'export fusionne dans les sidecars existants. Sans lui, l'export laisse intact le sidecar d'un éditeur existant et écrit un fichier de repli.
- **Un export qui ne changerait rien laisse le fichier intact**, avec sa date, et le compte comme inchangé. Cela vaut pour les sidecars et, avec `--embed-originals`, pour les originaux. Une exception : un import lit le plus récent des deux sidecars d'une photo, `<image.ext>.xmp` et `<image.ext>.facet.xmp`. Si ce n'est pas celui de l'export, l'export réécrit celui-ci, avec une nouvelle date pour votre évaluation. Si ExifTool écrit et que vous n'avez pas évalué la photo, `<image.ext>.facet.xmp` reçoit à la place la date de fichier de `<image.ext>.xmp`, pour que l'évaluation d'une autre personne ne paraisse pas nouvelle.
- **La date d'une évaluation.** Un import prend `xmp:MetadataDate` comme moment de l'évaluation, ou la date du fichier si elle manque. Un export avec ExifTool ne renouvelle cette date que s'il change les étoiles, le libellé ou la décision d'un fichier qui en a une, et n'en ajoute jamais. S'il ne change que d'autres champs (ou des étoiles tirées du score) d'un sidecar qui contient une évaluation mais pas cette date, le fichier garde la sienne : une ancienne note ne paraît donc pas nouvelle à l'import d'un autre compte. Un programme qui ne regarde que les dates de fichier, comme la vérification de darktable au démarrage, ne remarque pas un tel export.
- Si ExifTool a été arrêté pendant l'écriture, la seule copie d'un sidecar peut rester sous un nom temporaire (`photo.jpg.xmp_exiftool_tmp`). L'export ne change alors aucun des deux fichiers. La ligne de commande saute cette photo, nomme les deux fichiers et exporte les autres. La visionneuse refuse tout l'aperçu tant que le fichier n'est pas renommé, et le journal du serveur nomme les deux fichiers. Donnez au fichier temporaire le nom du sidecar, puis exportez à nouveau.
- Les exports ExifTool nécessitent les définitions de balises fournies avec Facet. Si elles sont absentes, l'export s'arrête avant de rien modifier ; réinstallez Facet.

## Le piège du nommage des sidecars RAW

Facet exporte `IMG_1234.CR2.xmp` à côté de `IMG_1234.CR2` (convention de nom complet de darktable). Lightroom Classic et Capture One utilisent généralement `IMG_1234.xmp` pour les RAW propriétaires. Les noms d'export ne changent jamais.

Pour JPEG/HEIC/TIFF/PNG/DNG, `--embed-originals` écrit plutôt dans le fichier. GIF/WebP/BMP/AVIF/JPEG XL et les RAW propriétaires nécessitent toujours un sidecar au nommage compatible. Les mots-clés et la légende sont aussi copiés dans les anciens champs IPTC. Un texte contenant des lettres hors d'Europe occidentale (cyrillique, chinois, etc.) y est écrit en UTF-8 lorsque le bloc IPTC du fichier déclare l'UTF-8 ou ne contient que de l'ASCII en dehors des mots-clés et de la légende que l'export remplace. Lorsqu'un autre champ contient un texte accentué plus ancien, ce mot-clé ou cette légende reste uniquement dans XMP et la légende IPTC est vidée, de sorte que ni l'ancien texte ni le nouveau ne sont abîmés et qu'aucune ancienne légende ne contredit la nouvelle.

À l'import, choisissez le nommage avec `--import-sidecars --sidecar-naming full|basename|auto` :

- `full` (par défaut) : lit `<image.ext>.xmp` ou `<image.ext>.facet.xmp`, selon la date de modification la plus récente. Le fichier principal gagne à égalité. Sans ExifTool, l'export d'une photo que personne n'a évaluée ne laisse aucune évaluation dans `.facet.xmp` : les étoiles, le libellé et la décision viennent alors de `<image.ext>.xmp`, avec la date de ce fichier.
- `basename` : lit `<image>.xmp` (seule la dernière extension est retirée). Les sidecars à nom complet sont ignorés.
- `auto` : accepte celui qui existe. Si les deux existent, la photo est ignorée comme ambiguë ; choisissez plutôt `full` ou `basename`.

Avec `basename` et `auto`, un nom de base partagé par plusieurs images (p. ex. `same.CR3` et `same.jpg`) est refusé, même si une seule est dans la portée. Utilisez des sidecars à nom complet pour celles-ci. `same_v1.jpg` a un nom de base différent et ne pose pas de problème.

- Un fichier à double extension comme `IMG.CR2.jpg` ne lit jamais `IMG.CR2.xmp`, qui appartient à `IMG.CR2`. Il en va de même pour le repli `.facet.xmp` d'une autre image.
- Les incompatibilités, ambiguïtés et sidecars illisibles sont signalés. Facet n'essaie pas un autre nommage après un échec d'analyse.
- Le bilan compte chaque photo concernée, y compris les sidecars ignorés à cause du nommage choisi. Les avis montrent un exemple par type.
- Aucun fichier n'est renommé.

L'import n'a pas besoin d'ExifTool. La fusion à l'export, l'intégration et les rectangles de visages MWG en ont besoin. Sans lui, Facet laisse intact le sidecar d'un éditeur existant et écrit `<image.ext>.facet.xmp` sans rectangles de visages. Les autres éditeurs ne cherchent pas ce nom : transmettez-le volontairement.

## Lightroom Classic

### Facet → Lightroom

1. `python facet.py --export-sidecars` (ajoutez un chemin pour restreindre la portée, par exemple `--export-sidecars /photos/2026-wedding`). Ajoutez `--embed-originals` pour aussi écrire directement dans les fichiers JPEG/HEIC/TIFF/PNG/DNG.
2. Dans le module Bibliothèque de Lightroom Classic, sélectionnez les photos (Ctrl/Cmd+A pour tout sélectionner) et choisissez **Métadonnées → Lire les métadonnées du fichier**. Lightroom remplace sa note, son libellé de couleur et ses mots-clés par ceux du sidecar (ou des métadonnées intégrées).

Le rejet de Facet (`xmp:Rating = -1`) est relu comme le drapeau Rejeter de Lightroom. Un favori Facet écrit `xmp:Label = Yellow`, que Lightroom affiche comme le **libellé de couleur Jaune**, pas comme un Pick. Pour obtenir des Picks, utilisez le module externe ci-dessous ou filtrez sur le libellé Jaune.

`python facet.py --export-manifest` écrit les données de Facet sans XMP : chemin, catégorie, tous les scores, tags et les mêmes colonnes de note que `--export-sidecars`. Utilisez `--export-manifest --user alice` pour les notes par utilisateur. Voir [Commandes — Aperçu et export](COMMANDS.md#aperçu-et-export). Le module externe Facet ci-dessous le lit.

**Manifeste version 2** : ajoute `burst_group_id`, `sequence_kind`, `sequence_group_id`, `score_stars` et un compteur `pending_corrections` de haut niveau. Ce compteur est le nombre de corrections manuelles de bracket/panorama pas encore appliquées ; relancez `--detect-panoramas` pour les appliquer. Le module l'affiche comme avertissement dans son Preview. Un module en version 2 refuse un manifeste en version 1 (et inversement) ; relancez `--export-manifest` si vous voyez cette boîte de dialogue.

Dans le visualiseur, la boîte de dialogue **Export to editor** de la galerie propose un bouton **Download Lightroom manifest** pour la même sélection ou le même filtre — voir [Editor Export](VIEWER.md#export-vers-éditeur). Il produit le même `facet_manifest.json` que `--export-manifest`.

### Le module externe Facet (notes, drapeaux Pick, champs de métadonnées et mots-clés)

`facet.lrplugin/`, dans le dépôt Facet, est un module externe (plug-in) Lightroom Classic. Il écrit la note en étoiles et l'état favori/rejeté de Facet **directement dans le catalogue**. Cela règle deux problèmes que le XMP ne peut pas résoudre : Lightroom ne trouve jamais un sidecar Facet pour un RAW propriétaire, et le XMP ne peut pas porter le drapeau Pick de Lightroom.

Le module lit un fichier manifeste. Il ne contacte jamais le serveur Facet, ne demande aucun mot de passe et fonctionne alors que Facet est arrêté. Il apparie les photos par chemin, donc **une bibliothèque 100 % RAW fonctionne comme une bibliothèque JPEG**.

Il ajoute deux éléments de menu à **Bibliothèque → Extras du module externe** (**Library → Plug-in Extras**) :

- **Facet: Apply ratings and flags...** — manifeste → catalogue (cette section).
- **Facet: Export Lightroom State to Facet...** — catalogue → Facet, voir [Lightroom → Facet](#lightroom--facet).

**Installation** (une seule fois) :

1. Copiez le dossier `facet.lrplugin` sur la machine qui exécute Lightroom. Sur macOS, compressez-le d'abord en zip : le Finder traite un dossier `.lrplugin` comme un paquet.
2. Dans Lightroom Classic : **Fichier → Gestionnaire de modules externes → Ajouter**, sélectionnez le dossier `facet.lrplugin`, puis **Terminé**.

**Utilisation** :

1. `python facet.py --export-manifest /photos/2026-wedding` (le chemin restreint la portée ; le fichier est toujours `facet_manifest.json` dans le répertoire courant). Copiez-le sur la machine Lightroom si nécessaire.
2. Dans le module Bibliothèque, sélectionnez les photos, puis **Bibliothèque → Extras du module externe → Facet: Apply ratings and flags...**
3. Indiquez le fichier `facet_manifest.json`. Le chemin est mémorisé.
4. **Si Facet a analysé les photos sur une autre machine, renseignez les deux préfixes de chemin.** Le manifeste contient les chemins de la machine d'analyse (p. ex. `/volume1/photos/...` sur un NAS) ; Lightroom contient ceux du poste de travail (p. ex. `Z:\photos\...`). Saisissez le préfixe Lightroom et le préfixe Facet qui désignent le même dossier. Laissez les deux vides si les chemins coïncident. S'ils sont faux, aucune photo ne correspond.
5. Choisissez la portée : les photos sélectionnées (par défaut) ou tout le dossier courant.
6. Cliquez sur **Preview...**. **Rien n'est encore écrit.** Le module indique combien de photos correspondent, combien ne correspondent pas, et ce qu'il définirait. Si rien ne correspond, il affiche un exemple de chemin Lightroom à côté d'un exemple de chemin du manifeste pour que vous puissiez corriger les préfixes.
7. Cliquez sur **Apply**. Vous pouvez annuler pendant la progression. Un résumé indique ce qui a été défini, ignoré et non trouvé.

**Ce qu'il écrit** (jamais dans vos fichiers image) :

| État Facet | Champ Lightroom |
|---|---|
| `star_rating` 1-5 | note en étoiles |
| favori | drapeau Pick |
| rejeté | drapeau Reject |

Une note Facet de 0 signifie « pas d'avis » et n'est jamais écrite.

**Règle d'écrasement.** Par défaut, le module ne pose une note que sur une photo *non notée* dans Lightroom, et un drapeau que sur une photo *sans drapeau*. Vos propres notes et drapeaux sont conservés et comptés comme « kept as they are ». Cochez **Overwrite ratings and flags that are already set in Lightroom** pour les remplacer. L'export de sidecars suit la même règle (`xmp_export.score_to_rating.only_when_unrated`, `true` par défaut).

**Options de la boîte de dialogue** (toutes désactivées par défaut, mémorisées d'une exécution à l'autre) :

- **Fill in star ratings from Facet scores for photos you have not rated** — si le manifeste n'a pas de `star_rating` (ou s'il vaut 0), le score `aggregate` est converti en étoiles. Ce secours **n'écrase jamais une note Lightroom existante, même avec Overwrite cochée.**
- **Pick the recommended frame of each burst** — dans chaque groupe de rafale d'au moins 2 membres, chaque membre marqué `is_burst_lead` est mis en Pick (une rafale peut en garder plusieurs). Les images isolées et les groupes sans leader sont ignorés. Vos propres drapeaux Pick/Reject et les favoris/rejets Facet l'emportent toujours.
- **Reject the other frames** (uniquement avec l'option Pick) — rejette chaque membre de rafale qui n'est pas leader. Les membres d'un bracket, d'un panorama ou d'un panorama HDR ne sont jamais rejetés, et les groupes sans leader n'obtiennent aucun rejet.
- **Create Facet collections for bursts, brackets, panoramas and HDR panoramas** — pour chaque groupe d'au moins 2 photos appariées dans la portée, crée ou réutilise une collection sous `Facet › Bursts`, `Facet › Brackets`, `Facet › Panoramas` ou `Facet › HDR panoramas`.
  - Nom : `<yyyy-mm-dd HH:MM:SS> – <filename>` du membre le plus ancien, ou `~ (no date) – <filename>` s'il n'a pas d'heure de prise de vue.
  - Une rafale dont tous les membres appartiennent à un même ensemble bracket ou panorama n'obtient pas de collection Bursts séparée.
  - **Relancer n'ajoute que des photos.** Une photo qui quitte plus tard un ensemble reste dans sa collection.
  - Limite connue : deux groupes dont les membres les plus anciens partagent la même seconde de prise de vue et le même nom de fichier (p. ex. deux appareils écrivant `IMG_0001`) partagent une seule collection.
  - **Rebuild (clear and refill) Facet collections fully covered by this run** (uniquement avec l'option ci-dessus) — vide et remplit une collection, mais seulement quand la collection et tout son groupe sont dans la portée courante. Les collections partiellement couvertes et les collections intelligentes sont ignorées.
    - Elle vide aussi et supprime la collection d'un groupe dissous pendant ce lancement, mais seulement si chaque photo qu'elle contient a été appariée par ce lancement.
    - Elle ne touche que les collections dont le nom a le format propre à Facet (une date-heure ou `~ (no date)`, puis ` – <filename>`). Les collections que vous avez nommées vous-même ne sont jamais touchées.
    - Le Preview affiche une ligne `Facet collections to delete: N` quand il y a quelque chose à supprimer. Le résumé indique les collections reconstruites, supprimées, ignorées et en échec.
- **Write Facet scores/category/set-kind as Lightroom plug-in metadata fields** — écrit le score agrégé (p. ex. `8.4`), une bande entière (`0`-`10`), la catégorie et le type d'ensemble dans les champs de métadonnées propres à Facet. Ils apparaissent dans le panneau Métadonnées et servent de critères texte (`sdktext:`) dans le filtre de bibliothèque et les collections intelligentes, p. ex. la bande « n'importe lequel parmi 8, 9, 10 ». Un champ qui ne s'applique plus est effacé. Deux champs de suivi cachés (la note et le pick dérivés par ce lancement) sont aussi écrits ; ils sont exclus de la recherche mais peuvent rester visibles dans certaines versions de Lightroom Classic (non vérifié).
- **Create "Facet" keywords from Facet tags (never included on export)** — crée un mot-clé racine `Facet` avec un enfant par tag (tags IA et [tags manuels](#tags-manuels-et-mots-clés-xmp)). Les enfants `Facet ›` de chaque photo sont alignés sur ses tags : un tag retiré dans Facet disparaît donc à l'Apply suivant. `Include on Export` est désactivé pour tous, si bien qu'ils ne fuient jamais dans des exports ou des galeries client. Vos mots-clés hors de la racine `Facet` ne sont jamais modifiés. Un mot-clé `Facet` de premier niveau existant est adopté comme racine, et tout enfant que vous y avez ajouté vous-même est supprimé.

**Pourquoi des collections, et non des piles.** Le SDK de Lightroom ne sait pas créer de piles. Pour empiler les photos d'une collection, sélectionnez-les et utilisez **Photo → Empilement → Grouper en pile** (Ctrl/Cmd+G).

**Limites :**

- **Les drapeaux Pick restent dans le catalogue.** Lightroom ne les écrit jamais dans le XMP : aucune autre application ne les voit, et reconstruire le catalogue à partir des fichiers les perd. Les notes en étoiles survivent via **Métadonnées → Enregistrer les métadonnées dans le fichier**.
- **Pas de collections intelligentes numériques sur les champs Facet.** Les champs du module sont en texte seul (`sdktext:`) ; les opérateurs numériques (`>`, `<`, « compris entre ») ne fonctionnent que sur les champs intégrés de Lightroom. Utilisez le champ de bande, ou l'option de remplissage des étoiles, que Lightroom trie et filtre numériquement.
- **L'annulation** ne revient que sur un lot de 200 photos par Ctrl/Cmd+Z.
- Cochez **Write facet-apply.log next to the manifest** pour journaliser quels chemins ont correspondu et ce qui a été écrit.

### Lightroom → Facet

**Notes, picks et rejets — Lightroom gagne (via le module externe).**

1. **Library → Plug-in Extras → Facet: Export Lightroom State to Facet...** ouvre un panneau d'enregistrement. Le fichier contient un enregistrement par photo : `path`, plus `rating`/`pick` quand ils doivent voyager.
2. Importez-le avec `python facet.py --import-lightroom facet_lightroom_state.json` (`--user alice` est obligatoire sur une installation multi-utilisateur), ou avec **Import Lightroom state…** dans la boîte de dialogue **Export to editor** de la galerie.

La valeur de Lightroom l'emporte pour chaque champ d'un enregistrement. L'import rapporte les compteurs `matched`/`unmatched`/`changed`.

| État Lightroom | Résultat Facet |
|---|---|
| Drapeau Pick = Picked (`pick = 1`) | favori activé, rejet désactivé |
| Drapeau Pick = Rejected (`pick = -1`) | favori désactivé, rejet activé |
| Drapeau Pick = aucun (`pick = 0`) | favori désactivé, rejet désactivé |
| note en étoiles (`rating`, 0-5) | `star_rating` (`0` l'efface) |

- Un enregistrement sans `rating` ni `pick` laisse intacte la valeur Facet correspondante. L'export n'inclut un champ que si la valeur de Lightroom diffère de celle définie par le dernier Apply : une photo non touchée ne change donc rien.
- Les copies virtuelles sont fusionnées dans leur original avant l'export.
- Un import réussi qui modifie quelque chose rafraîchit les paires d'entraînement et arme le réentraînement automatique, comme tout changement de note.

> **Avertissement :** Comme Lightroom gagne, une photo que l'étape Apply n'a jamais touchée et qui est non notée et sans drapeau dans Lightroom (`pick = 0`, pas de `rating`) efface à l'import sa note en étoiles, son favori et son rejet dans Facet.

**Notes, libellés et mots-clés via XMP** (à sens unique) :

1. Dans Lightroom, sélectionnez les photos et choisissez **Métadonnées → Enregistrer les métadonnées dans le fichier** (Ctrl/Cmd+S). Cela écrit la note, le libellé et les mots-clés dans le sidecar XMP (RAW) ou dans le fichier (DNG/JPEG/PSD/TIFF).
2. `python facet.py --import-sidecars /path --sidecar-naming basename` lit les sidecars RAW. Les noms de base RAW/JPEG partagés sont refusés. Cette commande ne lit pas les métadonnées intégrées. Les mots-clés importés deviennent des tags manuels.

### Règles de conflit

- **Les tags et mots-clés fusionnent par défaut.** Les exports ajoutent les mots-clés Facet ; `--reconcile-keywords` retire aussi les noms obsolètes appartenant à Facet. Les imports ajoutent des tags manuels sans jamais remplacer les tags IA. Voir [Tags manuels et mots-clés XMP](#tags-manuels-et-mots-clés-xmp).
- **Multi-utilisateurs** (`--export-sidecars --user alice` / `--import-sidecars --user alice`) : les notes vont dans les notes propres à Alice (`user_preferences`) plutôt que dans les notes globales. Les mots-clés sont toujours globaux : les tags manuels sont partagés. Le sidecar est un seul fichier par photo pour tous les comptes. Un compte qui importe prend les étoiles, le libellé et la décision qu'un autre compte a exportés pour une photo qu'il n'a jamais revue lui-même, et la plus récente des deux pour une photo que les deux ont revue.
- Les mots-clés importés sont stockés dans `photo_manual_tags`, que les filtres de tags lisent directement. `python database.py --migrate-tags` n'est pas nécessaire après `--import-sidecars`.

## Capture One

Capture One conserve ses réglages dans des fichiers `.cos` (Sessions) ou dans son catalogue. Son mode « Full Sync » de **Sync Metadata** peut écraser le côté ayant écrit en dernier : une boucle bidirectionnelle peut donc perdre des modifications. Utilisez le **sens unique, Facet → Capture One** :

1. `python facet.py --export-sidecars /path/to/shoot --embed-originals`.
2. Dans Capture One, laissez **Preferences → General → Sync Metadata** à sa valeur par défaut (pas « Full Sync »).
3. Sélectionnez les images, faites un clic droit et choisissez **Load Metadata** pour faire entrer une fois la note, le libellé et les mots-clés.

Poursuivez ensuite dans Capture One sans synchronisation automatique. Pour ramener dans Facet le XMP enregistré, lancez `--import-sidecars /path/to/shoot --sidecar-naming basename` pour les sidecars RAW à extension retirée, ou `full` pour les noms complets. Les noms de base RAW/JPEG partagés sont refusés. Cette commande lit les sidecars, pas les métadonnées intégrées.

## digiKam

Les [réglages de sidecars de digiKam](https://docs.digikam.org/en/setup_application/metadata_settings.html#sidecars-settings) utilisent un seul nommage : `filename.ext.xmp` par défaut, ou `filename.xmp` avec **Sidecar file names are compatible with commercial programs** activé. digiKam n'essaie pas les deux.

- **Facet → digiKam :** utilisez le réglage de nom complet, activez **Read from sidecar files**, relisez les métadonnées des fichiers et vérifiez les champs.
- **digiKam → Facet :** passez `--sidecar-naming full` ou `basename` selon votre réglage digiKam.

Étoiles, libellés de couleur et drapeaux de sélection ont des sens légèrement différents d'une application à l'autre : vérifiez le résultat.

### Point d'ancrage Batch Queue Manager

Vous pouvez lancer un import Facet depuis l'outil **Custom Script** du Batch Queue Manager (BQM) de digiKam. Activez d'abord l'écriture des sidecars, enregistrez le réglage de nommage et appliquez les modifications de métadonnées en attente (digiKam peut différer les écritures). Cet exemple suppose des sidecars à nom complet ; n'utilisez `basename` que pour une collection sans nom de base partagé :

```bash
#!/bin/bash
python /path/to/facet.py --import-sidecars --sidecar-naming full "$(dirname "$INPUT")"
cp "$INPUT" "$OUTPUT"
```

`$INPUT` / `$OUTPUT` sont les substitutions par fichier de digiKam. BQM attend un fichier de sortie, d'où le `cp`. `--import-sidecars` parcourt tout le dossier : l'exécuter une fois par photo est redondant mais inoffensif. Pour les gros lots, exécutez `python facet.py --import-sidecars /path/to/folder` une seule fois après la fin de la file.

## darktable

Voir [Configuration — Visionneuse](CONFIGURATION.md#visionneuse) (profils et styles d'export `viewer.raw_processor.darktable`) et [Visionneuse — Téléchargement](VIEWER.md#points-daccès-api) (conversions `type=darktable`).

darktable stocke son historique de retouches dans son propre `<image><ext>.xmp`. L'écriveur ExifTool de Facet fusionne dans ce fichier et conserve les nœuds `darktable:history` et de masques. Le comportement de sidecar décrit plus haut pour Lightroom (export/import, le plus récent gagne, union des tags) s'applique tel quel, et il n'y a aucune incohérence de nommage RAW : les deux utilisent `<image><ext>.xmp`.

**Version d'ExifTool :**

- **13.28 ou plus récente** est recommandée.
- Les modifications de visages nécessitent **12.65 ou plus récente**. Les versions plus anciennes ou inconnues ignorent les changements de visages avec un avertissement et exportent le reste.
- **13.23 à 13.27** corrompent les sidecars qui contiennent l'historique de darktable : Facet refuse donc d'écrire avec elles et demande une mise à jour. L'image Docker fige une version sûre. Les paquets de distribution peuvent ne pas l'être (le `libimage-exiftool-perl` de Debian trixie est en 13.25).

> **Avertissement :** darktable lui-même peut effacer l'historique de retouches en réimportant une image déjà retouchée : il peut écraser l'historique du sidecar par un historique vierge. C'est un bug amont ouvert ([darktable#20537](https://github.com/darktable-org/darktable/issues/20537), signalé le 2026-03-15), et la préférence « check for new/updated xmp files on start » ne l'empêche pas. Après `--export-sidecars`, ne réimportez pas en bloc un dossier déjà retouché. Rechargez seulement les images que Facet a touchées et vérifiez d'abord leur historique.

## Tags manuels et mots-clés XMP

Facet conserve les tags que vous saisissez (voir [Visionneuse — Tags manuels](VIEWER.md#tags-manuels)) dans `photo_manual_tags`, séparément des tags IA de `photos.tags`. Une nouvelle analyse ou un re-tagging ne les touche jamais.

- **Export.** Chaque écrivain de mots-clés émet les tags IA, puis les tags manuels, puis les noms de personnes, dédoublonnés sans tenir compte de la casse. Cela couvre `--export-sidecars`, les actions d'export XMP et « Écrire les métadonnées dans le fichier » de la galerie, et le manifeste Lightroom (`--export-manifest`, `/api/lightroom/manifest`).
- **Import.** `--import-sidecars` lit les mots-clés à plat dans `dc:subject` et les chemins hiérarchiques séparément dans `lr:hierarchicalSubject`. Les mots-clés à plat sont normalisés comme des tags saisis : espaces retirés, minuscules, 64 caractères au plus, 50 tags manuels par photo. Chacun devient un tag manuel avec la source `xmp`, sauf s'il :
  - fait déjà partie des tags IA ou des noms de personnes de la photo,
  - reproduit un chemin explicitement présent dans `lr:hierarchicalSubject`,
  - contient une virgule ou un caractère de contrôle, ou
  - dépasserait le plafond.
- **La suppression de mots-clés est explicite.** Les exports ne font qu'ajouter par défaut. `--export-sidecars /path --reconcile-keywords` (nécessite ExifTool) retire aussi les noms que Facet a écrits plus tôt et qui ne sont plus dans Facet. Les mots-clés que Facet n'a jamais écrits ne sont jamais retirés, même si le nom correspond, et les anciens sidecars sans marqueur n'accordent aucune propriété à Facet. Si vous réajoutez un mot-clé retiré dans un autre éditeur, Facet peut le réimporter et le traite ensuite comme étranger. Les mots-clés restent partagés, même avec `--user`.
- **Les mots-clés de Facet l'emportent à l'export.** Un mot-clé toujours présent dans Facet est réécrit même si un autre éditeur l'a retiré du fichier. Pour le supprimer définitivement, retirez le tag dans Facet. La réconciliation ne supprime jamais de tags de Facet.
- Les noms comme `2024`, `1.50`, `1e3`, `true`, `false` et `null` gardent leur orthographe.
- Si Facet ne peut pas lire les métadonnées d'un fichier existant, l'export s'arrête avant d'écrire.
- **Le manifeste Lightroom, lui, répercute les suppressions.** L'option de mots-clés du module réécrit les enfants `Facet ›` de chaque photo à chaque Apply.
- **Les tags IA restent des tags IA.** Les sidecars enregistrent quels mots-clés étaient IA et lesquels manuels : un re-tagging ne transforme donc pas un ancien mot-clé IA en tag manuel. Les sidecars d'anciennes versions de Facet gardent l'ancien comportement additif.
- **Hiérarchies.** Les chemins importés sont ajoutés à la hiérarchie partagée ; un nom à plat contenant `|` ou `/` ne crée pas à lui seul de hiérarchie. Les chemins marqués comme générés par Facet ne sont pas importés comme affectations manuelles, sauf s’ils sont aussi marqués manuels. Un sidecar de Facet 1.28 ou antérieur porte `facet:KeywordState` mais pas `facet:HierarchyState` ; ses chemins `Category|` et `People|` sont traités comme générés et ignorés, y compris ceux qu’un utilisateur y a saisis, et chaque chemin ignoré est listé dans l’aperçu de l’import comme `legacy_generated_path`. Les exports incluent les affectations explicites et les chemins de catégorie/personne générés. L’export est additif par défaut ; `--reconcile-keywords` retire uniquement les chemins obsolètes appartenant à Facet et préserve les chemins étrangers.
- **Limites de propriété :** 10 000 noms par liste et 1 024 caractères par nom. Un export qui les dépasserait s'arrête avant d'écrire. Archivez et nettoyez un tel sidecar à la main avant de repartir de zéro.
- **Les mots-clés importés par une ancienne version de Facet restent où ils sont.** Les anciennes versions fusionnaient les mots-clés dans `photos.tags`, où ils ressemblent à des tags IA, et rien ne les migre. Pour en convertir un en tag manuel, videz ou re-taguez `photos.tags`, puis relancez `--import-sidecars` — ou ajoutez le tag à la main.
- **Fichiers déplacés ou renommés.** Les tags manuels sont liés au chemin du catalogue. Après avoir déplacé les fichiers vous-même, utilisez la [procédure de réassociation](RELINK.md) avec examen préalable pour mettre à jour ce chemin et conserver les tags ; scanner le nouvel emplacement seul ne les transfère pas.
- **`--export-csv` et `--export-json` restent limités à l'IA.** Leur valeur `tags` ne contient aucun tag manuel.

## Comment Facet fusionne

| Champ | Facet écrit | Facet relit | Règle de conflit |
|---|---|---|---|
| Note (étoiles / rejet) | `xmp:Rating` (`-1` = rejeté) | `xmp:Rating` | Horloges de revue suivies ; repli historique du scan |
| Libellé de couleur | `xmp:Label` (`Red` = rejeté, `Yellow` = favori) | `xmp:Label` | Horloges de revue suivies ; repli historique du scan |
| Tags / mots-clés | `dc:subject` (à plat, tags IA + tags manuels, inclut les noms des personnes identifiées) | `dc:subject` (stockés comme tags manuels) | Additif par défaut ; `--reconcile-keywords` retire seulement les noms obsolètes de Facet ; les imports restent additifs ([Tags manuels et mots-clés XMP](#tags-manuels-et-mots-clés-xmp)) |
| Tags hiérarchiques | `lr:hierarchicalSubject` (affectations explicites et chemins de catégorie/personne générés) | `lr:hierarchicalSubject` (affectations à la hiérarchie partagée) | Import additif ; la réconciliation à l’export retire uniquement les chemins obsolètes de Facet |
| Légende | `dc:description` langue par défaut (+ `IPTC:Caption-Abstract` via exiftool) | Non réimporté | Export uniquement |
| Zones de visage nommées | `mwg-rs:RegionList` MWG + `facet:RegionOwner=Facet` (centrée-normalisée, `Type=Face`) | Non réimporté | Export uniquement ; lu nativement par digiKam, **pas** lu par Lightroom (une limitation Adobe connue — Lightroom ne consomme que les zones MWG qu'il a lui-même écrites) |

Voir [Commandes — Aperçu et export](COMMANDS.md#aperçu-et-export) pour la référence CLI complète (`--export-sidecars`, `--import-sidecars`, `--embed-originals`, `--score-to-stars`, `--user`).

**Effacements GPS.** Si un sidecar contient à la fois les champs GPS standard et un ancien `facet:GPSState=cleared`, une paire latitude/longitude complète et valide l'emporte. Une paire partielle ou invalide est ignorée et n'efface jamais une position. Seule une paire absente ou vide accompagnée du marqueur d'effacement efface le GPS. Le GPS manuel reste protégé sauf si vous demandez de l'écraser.

**Légendes.** Avec ExifTool, l'export ne met à jour que la langue par défaut (`x-default`) de `dc:description` et conserve les autres langues. Une légende Facet vide laisse intactes les légendes existantes. Sans ExifTool, Facet écrit une légende en langue par défaut et, lorsqu'un sidecar d'éditeur existe, écrit plutôt dans `<image>.facet.xmp`.

**Régions de visages.** Avec ExifTool, l'export ne remplace que les rectangles MWG marqués `facet:RegionOwner=Facet`.

- Les régions non marquées, y compris celles des anciennes versions de Facet, sont conservées. Après une mise à jour, un ancien visage non marqué et sa nouvelle copie marquée peuvent apparaître ensemble, et effacer les visages laisse l'ancien.
- Les exports répétés remplacent les copies marquées ; elles ne s'accumulent pas.
- Si les dimensions de l'image diffèrent de celles sur lesquelles les régions existantes ont été dessinées (ou sont inconnues), les changements de visages sont ignorés avec un avertissement. Note, libellé, mots-clés et GPS sont néanmoins exportés.
- Des métadonnées de visages illisibles ou invalides arrêtent l'export ou l'intégration d'une photo avant d'écrire.
- L'écriveur de repli (sans ExifTool) n'exporte aucun rectangle de visage.
- Une région marquée que vous modifiez ailleurs reste gérée par Facet. Retirez son marqueur de propriété pour la conserver comme la vôtre.

> **Avertissement :** Les écritures dans des fichiers séparés ne sont pas atomiques. Une erreur d'E/S ou une modification externe pendant l'export peut laisser certains fichiers à jour et d'autres non.

Si la vérification de version d'ExifTool échoue, Facet la retente la fois suivante. Tant que la version est inconnue, les régions de visages sont ignorées et le reste est exporté. Les versions défectueuses connues sont toujours refusées.

## Prévisualiser les imports et les conflits

Lancez `--import-sidecars /path --dry-run` pour voir le plan JSON avant d'écrire : le sidecar choisi, les champs avant/après, les mots-clés à ajouter, la date de la source et les motifs d'ignorance ou de conflit. L'aperçu ouvre la base en lecture seule et ne la modifie jamais. L'application relit tout, donc l'aperçu n'est pas un jeton à rejouer.

Facet lit et analyse les sidecars avant de prendre le verrou d'écriture de la base : vous pouvez donc continuer à modifier vos photos dans le visualiseur. Il revérifie les fichiers choisis après la planification et ignore un fichier s'il détecte un changement. Quand seule la notation de secours de l'éditeur a changé, le sidecar principal peut toujours fournir les mots-clés et le GPS. Les gros imports peuvent utiliser de l'espace disque temporaire pour les métadonnées analysées.

L'application enregistre les changements en une seule transaction. Si une autre connexion enregistre une modification pendant la planification, Facet revérifie le plan avec la base à jour. Après deux plans interrompus, Facet établit le dernier en gardant le verrou d'écriture : l'import se termine donc même si vous continuez vos modifications. Celles faites dans le visualiseur attendent pendant cette étape. Lors d'un très gros import, l'une d'elles peut échouer après 5 secondes : enregistrez-la de nouveau.

Si la base est absente, illisible ou invalide, l'aperçu se termine avec le code 1 et ne la crée ni ne la répare. `--dry-run-count` limite uniquement les échantillons de scan, pas les aperçus d'import.

`--sidecar-fields review,gps,keywords` sélectionne les groupes à importer ; omettez un groupe pour l'ignorer.

- **review** importe ensemble étoiles, favori, rejet et Garder, pour qu'un conflit n'applique jamais une demi-décision.
- **gps** conserve les positions manuelles sauf si `--overwrite-manual-gps` est donné.
- **keywords** sont additifs et partagés, même avec `--user`.

**Horloges de modification.** Facet enregistre quand chaque champ de revue a été modifié pour la dernière fois, par photo et par compte, remises à zéro comprises. Un sidecar plus ancien que cette modification est un conflit `newer_local_edit`, et ce groupe de revue reste inchangé. Une valeur qui vient de ce même sidecar, à cette même date, ne compte pas comme une telle modification. `--overwrite-sidecar-review` force le remplacement, ainsi que la vérification de date du scan. Une source `local` désigne un écrivain inconnu, pas forcément une personne. Les légendes, visages et le GPS externe non marqué ne sont jamais importés.

- Les champs modifiés avant que Facet ne commence à enregistrer les modifications n'ont pas de date de modification connue. La règle de la date du scan s'applique, signalée comme `untracked_legacy_edit`. Une note effacée avant la version 1.24.0 n'a laissé aucune trace : la photo compte comme jamais revue.
- L'aperçu ouvre aussi les anciennes bases sans les mettre à niveau ; un champ Garder absent se lit comme indécis.
- La date du sidecar est `xmp:MetadataDate`, ou la date de modification du fichier si elle est absente ou invalide.
- Le détail liste les 1 000 premières photos de la portée et 100 notes par photo, avec le compte de ce qui a été omis.

Les horloges de modification restent dans leur propre base. Un nouvel export du visualiseur ne copie ni horloges de modification du scanner ni chemins de sidecars. Un export incrémental conserve les horloges propres au visualiseur : les remises à zéro faites dans le visualiseur (y compris les notes par utilisateur supprimées) survivent donc. Les valeurs du scanner que le visualiseur n'a jamais modifiées continuent de se mettre à jour.

> **Avertissement :** Une base de visualiseur construite par une version non publiée antérieure à 1.24.0 peut contenir des horloges du scanner copiées. Elles comptent désormais comme des modifications du visualiseur : ces champs cessent donc de suivre les mises à jour du scanner. Sauvegardez et examinez cette base avant de la reconstruire : une reconstruction complète ne conserve pas les modifications locales du visualiseur.
