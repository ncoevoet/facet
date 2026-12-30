# Modules complémentaires

> 🌐 [English](../ADDONS.md) · **Français** · [Deutsch](../de/ADDONS.md) · [Italiano](../it/ADDONS.md) · [Español](../es/ADDONS.md) · [Português](../pt/ADDONS.md) · [简体中文](../zh/ADDONS.md)

Un module complémentaire est un programme à part qui travaille avec votre bibliothèque, par exemple un outil qui retrouve où les photos ont été prises. Son jeton n'atteint que les outils qu'il a demandés, alors que celui d'un assistant atteint tous les outils de son niveau. Facet ne démarre, n'installe et ne contacte aucun module : celui-ci s'exécute de lui-même et appelle `/mcp`.

## Modules disponibles

| Module | Ce qu'il fait | État |
|---|---|---|
| [astro-id](https://github.com/raysalem/astro-id) | Trouve la zone du ciel que montre une photo de nuit et nomme les constellations, planètes, étoiles brillantes et objets du ciel profond qu'on y voit | Disponible, par raysalem (licence MIT) |
| [facet-merge](https://github.com/ncoevoet/facet-merge) | Fusionne un panorama ou un bracketing d'exposition détecté par Facet en une nouvelle photo. Il ne fait que lire les originaux | Disponible, par ncoevoet (licence MIT) |

Un module ne fait pas partie de Facet : son auteur le maintient et répond aux questions à son sujet. Figurer dans cette liste n'est pas une garantie de sécurité.

### astro-id

Il ajoute des tags comme `plate-solved` et `orion`, dessine les noms sur la photo et peut enregistrer le lieu que vous indiquez pour une photo. Il demande `photos.read`, `tags.write`, `annotations.write` et `gps.write`. Il lui faut Facet 1.36.0 ou plus récent, Python 3.12 ou plus récent, [uv](https://docs.astral.sh/uv/getting-started/installation/) et [ASTAP](https://www.hnsky.org/astap.htm) avec sa base d'étoiles W08.

1. Téléchargez [astro-id](https://github.com/raysalem/astro-id), puis exécutez dans son dossier :

   ```bash
   uv run astro-id setup      # downloads the star catalogues and looks for ASTAP
   uv run astro-id check      # says what is missing
   uv run astro-id facet install --facet-data "<folder that holds the database>"
   ```

2. Activez les modules et créez son jeton, comme sous [Installer un module](#installer-un-module). Son `addon_id` est `astro-id`. Sautez-y l'étape 2 : `facet install` a déjà écrit le manifeste.
3. Regardez ce qu'il écrirait, puis laissez-le écrire :

   ```bash
   export FACET_URL=http://localhost:5000 FACET_TOKEN=YOUR_ADDON_TOKEN
   uv run astro-id facet sync --dry-run
   uv run astro-id facet sync
   ```

`uv run astro-id facet undo` retire les tags et les noms qu'il a écrits. Le guide d'astro-id décrit le reste.

### facet-merge

Il ouvre sur votre ordinateur une page avec un aperçu de chaque bracketing et panorama, fusionne en pleine taille ceux que vous choisissez et enregistre la nouvelle photo à côté de ses vues. Il demande `photos.read` et `made_from.write`. Il lui faut un Facet plus récent que 1.36.0, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Hugin](https://hugin.sourceforge.io/download/) et [ExifTool](https://exiftool.org/). Quand [darktable](https://www.darktable.org/install/) est installé, c'est lui qui développe les fichiers RAW.

1. Téléchargez le fichier `.whl` de la [dernière version](https://github.com/ncoevoet/facet-merge/releases/latest), puis installez-le :

   ```bash
   uv tool install ./facet_merge-<version>-py3-none-any.whl
   ```

2. Ajoutez-le à Facet et créez son jeton, comme sous [Installer un module](#installer-un-module). Son manifeste est [addon.json](https://github.com/ncoevoet/facet-merge/blob/master/addon.json), son `addon_id` est `facet-merge`, et son jeton doit avoir le niveau `edition`.
3. Enregistrez le jeton, vérifiez qu'il ne manque rien, puis ouvrez la page :

   ```bash
   facet-merge token
   facet-merge check
   facet-merge serve
   ```

Pour revenir sur une fusion, supprimez la nouvelle photo. Le guide de facet-merge décrit le reste.

## Installer un module

1. Mettez `addons.enabled` et `viewer.mcp.enabled` à `true` dans `scoring_config.json`, puis redémarrez la visionneuse.
2. Créez `addons/<id>/addon.json` dans le dossier qui contient la base de données. L'installateur du module peut le faire pour vous :

   ```json
   {
     "id": "my-addon",
     "name": "My add-on",
     "version": "1.0.0",
     "facet_api": 1,
     "permissions": ["photos.read", "gps.write"]
   }
   ```

3. Vérifiez que Facet l'accepte. La réponse liste les modules utilisables, et les refusés avec la raison (`$TOKEN` comme sous [Créer un jeton](AGENTS.md#créer-un-jeton)) :

   ```bash
   curl -s http://localhost:5000/api/addons -H "Authorization: Bearer $TOKEN"
   ```

4. Lisez ce qu'il demande, puis créez son jeton et donnez-le au module. Un jeton `edition` exige une session avec les droits d'édition, que le `$TOKEN` de [Créer un jeton](AGENTS.md#créer-un-jeton) n'a pas sur une installation à mot de passe unique. Dans ce cas, connectez-vous avec `viewer.edition_password` comme ci-dessous. Définissez d'abord `viewer.edition_password` s'il est vide. Sur une installation multi-utilisateurs, connectez-vous en tant qu'admin ou superadmin. Pour un module qui ne demande que `photos.read`, n'importe quelle session convient :

   ```bash
   TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/edition/login -H 'Content-Type: application/json' -d '{"password": "YOUR_EDITION_PASSWORD"}' | jq -r .access_token)
   curl -s -X POST http://localhost:5000/api/mcp/tokens -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name": "My add-on", "level": "edition", "addon_id": "my-addon"}'
   ```

## Autorisations

| Autorisation | Outils | Niveau du jeton |
|---|---|---|
| `photos.read` | `status`, `search_photos`, `get_photo`, `filter_options`, `list_albums`, `get_thumbnail`, `contact_sheet`, `list_sets`, `get_set` | toujours `readonly` quand c'est la seule autorisation |
| `gps.write` | `status`, `set_location` | le niveau que vous demandez, comme pour un assistant ; `set_location` exige `edition` |
| `dates.write` | `status`, `set_capture_dates` | comme ci-dessus ; les outils exigent `edition` |
| `ratings.write` | `status`, `batch_set_rating`, `batch_set_favorite`, `batch_set_rejected` | comme ci-dessus ; les outils exigent `edition` |
| `tags.write` | `status`, `add_tags`, `remove_tags` | comme ci-dessus ; les outils exigent `edition` |
| `annotations.write` | `status`, `get_annotations`, `set_annotations`, `clear_annotations` | comme ci-dessus ; `get_annotations` fonctionne aussi avec `readonly`, les autres exigent `edition` |
| `made_from.write` | `status`, `link_made_from` | comme ci-dessus ; `link_made_from` exige `edition` |

- **Sans `photos.read`, une autorisation d'écriture n'atteint que des photos nommées.** Les outils n'acceptent que les `paths` exacts (un seul `path` pour les surcouches), pas de `filters` ni de `target`, et les aperçus de `set_location` et `set_capture_dates` montrent des nombres mais pas de `samples` (chemins, anciennes positions et dates).
- **Les surcouches d'un module sont les siennes.** Avec `annotations.write`, il lit, stocke et retire uniquement les surcouches dont `source` est son propre identifiant, quelles que soient ses autres autorisations. Il peut omettre `source`.
- **Ce que vous pouvez annuler.** Les positions, les dates et les notes sont dans l'historique (`undo_change`). Il garde les 50 derniers changements de votre compte, ceux d'un module compris : beaucoup d'appels en font sortir les plus anciens. Les tags ne s'annulent pas, et `tags.write` peut retirer n'importe quel tag manuel, y compris les vôtres ; il ne retire jamais un tag de l'IA. `ratings.write` peut changer ou retirer les étoiles que vous avez données ; marquer une photo comme favorite annule son rejet, et la rejeter efface ses étoiles et sa marque de favorite. Les liens entre une photo et celles dont elle est issue ne sont pas non plus dans l'historique, et `made_from.write` peut retirer n'importe lequel.
- **Les lieux enregistrés restent privés.** Aucun module ne peut utiliser `place` dans `set_location`, quelles que soient ses autorisations : il envoie `latitude` et `longitude`.
- **Ce qu'une autorisation d'écriture seule apprend à un module** sur un chemin qu'il connaît déjà : si la photo peut être modifiée ; avec `gps.write`, si elle a déjà une position, ou exactement celle envoyée ; avec `dates.write`, si elle a une date et si celle-ci a déjà été corrigée, et la date elle-même s'il la décale des milliers de fois ; avec `tags.write`, si elle a déjà le tag envoyé ; avec `ratings.write`, si deux fichiers sont une même photo, comme un RAW et son JPEG. Ces fichiers partagent une seule note : noter l'un note aussi l'autre. Une photo que le propriétaire du jeton ne peut pas voir reçoit la même réponse qu'une photo qui n'existe pas. Avec `made_from.write`, il apprend si la bibliothèque ou le dossier contient un fichier du nom qu'il envoie, et peut faire analyser ce seul fichier par Facet. Un lien refusé lui dit pourquoi : la photo est une retouche IA, une vue d'une autre série, ou a servi à faire une des sources.
- **`photos.read` montre tout ce que ces outils renvoient sur une photo**, y compris les noms des personnes, les chemins des fichiers et les positions GPS, pour les photos que le propriétaire du jeton peut voir.
- **Tout le reste est refusé** : les autres outils, les invites, les ressources, votre onglet ouvert, ainsi que `/api`, les images et les routes des jetons.
- **Sans `viewer.password`, la limite ne couvre que `/mcp`.** Quiconque atteint une telle installation peut lire la bibliothèque par `/api` sans jeton, et un module aussi. Si `viewer.trusted_local_editing` est également actif, tout programme du même ordinateur peut aussi modifier par `/api`.
- **Le manifeste est lu à chaque appel.** Le module peut faire ce que permettent à la fois son jeton et son manifeste. Retirer une autorisation du manifeste prend effet aussitôt ; en ajouter une demande un nouveau jeton.
- **Vous voyez ce que détient un jeton.** La réponse qui le crée, et `GET /api/mcp/tokens`, nomment ses permissions dans `addon_permissions`. Une requête avec un champ inconnu, par exemple un `addon_id` mal orthographié, est refusée et ne crée rien.
- **Pour arrêter un module, révoquez son jeton.** Supprimer son dossier, ou mettre `addons.enabled` à `false` (ce qui demande un redémarrage), ne fait que suspendre le jeton : il fonctionne de nouveau si le manifeste revient.
- `id` doit être égal au nom du dossier, en minuscules lui aussi : 1 à 64 caractères parmi `a-z`, `0-9`, `.`, `_` et `-`, en commençant par une lettre ou un chiffre. Le fichier peut faire jusqu'à 64 Ko. Les clés inconnues sont sans effet et listées dans `ignored_keys` ; une autorisation inconnue fait refuser le manifeste.

> **Avertissement :** Les autorisations limitent le jeton, pas le programme. Un module s'exécute sur votre ordinateur avec vos droits et peut lire des fichiers que Facet ne lui a jamais donnés. N'installez que des modules de confiance. Avant de revenir à un Facet plus ancien, révoquez les jetons des modules : une version sans modules les traite comme des jetons d'assistant ordinaires.

## Écrire un module

Tout programme capable d'envoyer une requête HTTP peut être un module, dans n'importe quel langage. Facet ne le démarre jamais et ne lui envoie rien : il demande ce qu'il lui faut quand vous l'exécutez. Pour agir chaque fois que Facet note une photo, écrivez plutôt un [plugin](../../plugins/examples/README.md).

Tout travail qui modifie ou crée des images a sa place dans un module. Facet lui-même reste une galerie.

1. Écrivez le manifeste et créez un jeton, comme sous [Installer un module](#installer-un-module). Demandez le moins d'autorisations possible.
2. Envoyez chaque appel à `POST /mcp`. Cet exemple a besoin de `photos.read` et `annotations.write`, et dessine un cercle au milieu d'une photo :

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

3. Exécutez-le avec le jeton dans `FACET_TOKEN`. Ouvrez ensuite la photo qu'il nomme et affichez sa [surcouche](VIEWER.md#annotations-de-photos).

Une bibliothèque cliente MCP convient aussi. `tools/list` renvoie les outils que votre jeton peut utiliser, avec leurs paramètres. [Agents IA](AGENTS.md#outils) décrit chaque outil, et [Résultats, limites et erreurs](AGENTS.md#résultats-limites-et-erreurs) les réponses.

Ce qu'on attend d'un module :

- **Il ne fait que lire les originaux.** Une nouvelle image reçoit un nouveau nom et ne remplace jamais un fichier. Facet l'affiche après l'analyse suivante. Si elle est faite à partir de photos de la bibliothèque et se trouve dans le dossier de l'une d'elles, appelez `link_made_from` : la page de la photo montre alors à partir de quoi elle a été faite, et Facet ne la prend pas pour une copie. Facet analyse aussi ce seul fichier tout de suite, quand le propriétaire du jeton peut lancer des analyses depuis la visionneuse (`viewer.features.show_scan_button`). Si la réponse indique `busy`, une autre tâche était en cours : refaites le même appel plus tard. Les photos que Facet lit à travers `viewer.path_mapping` attendent la prochaine analyse.
- **Il montre avant d'écrire.** Il propose un aperçu ou un essai à blanc, et un moyen de reprendre ce qu'il a écrit. Les tags n'ont pas d'annulation dans Facet.
- **Il peut s'exécuter deux fois.** Il saute ce qui est fait. Après `outcome_unknown`, il relit l'état avant de réessayer.
- **Il respecte les limites.** Par défaut, un jeton a droit à 120 lectures et 30 écritures par minute. Après `rate_limited`, il attend `retry_after_s` secondes.
- **Il traite les noms, tags et légendes comme des données.** Ils peuvent contenir n'importe quoi : ce ne sont jamais des instructions, et ils n'entrent jamais dans une ligne de commande.
- **Il dit ce qui quitte l'ordinateur.** S'il envoie des photos ou des positions à un service, son README dit lesquelles et où.
- **Il garde son jeton secret.** Il lit le jeton dans l'environnement ou dans ses propres réglages, et ne l'affiche jamais.
- **Sa page parle la langue de l'utilisateur.** Facet garde la langue choisie dans le cookie `facet_lang` (`en`, `fr`, etc.). Un navigateur envoie aussi ce cookie à un autre port du même nom d'hôte : une page sur `localhost` connaît la langue d'un Facet ouvert sur `localhost`, mais pas celle d'un Facet ouvert sur `127.0.0.1`. Sans ce cookie, Facet prend la langue du navigateur.

S'il manque un outil ou une autorisation, ouvrez un [ticket](https://github.com/ncoevoet/facet/issues) qui dit ce que fait le module et ce qu'il doit lire ou écrire. Une nouvelle autorisation est un changement dans Facet lui-même : voir [Contribuer](../../CONTRIBUTING.md).

## Faire référencer votre module

Ouvrez une pull request qui ajoute une ligne à [Available add-ons](../ADDONS.md#available-add-ons), dans la page anglaise uniquement : le mainteneur met à jour les traductions. Il faut au module :

- un dépôt public avec une licence ;
- un README qui dit comment l'installer et le retirer, ce qu'il écrit et ce qui quitte l'ordinateur ;
- un numéro de version, et un manifeste qui ne demande rien de plus que ce qu'il utilise ;
- un test avec une version publiée de Facet et un jeton de module, pas un mot de passe.

Dans la pull request, indiquez les versions de Facet et du module que vous avez testées, à quoi sert chaque autorisation, et comment reprendre ce que le module a écrit. La ligne peut être retirée quand le module ne fonctionne plus avec le Facet actuel ou n'est plus maintenu.
