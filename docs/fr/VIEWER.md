# Visionneuse web

> 🌐 [English](../VIEWER.md) · **Français** · [Deutsch](../de/VIEWER.md) · [Italiano](../it/VIEWER.md) · [Español](../es/VIEWER.md) · [Português](../pt/VIEWER.md) · [简体中文](../zh/VIEWER.md)

La visionneuse est une application web FastAPI + Angular pour parcourir, filtrer, trier et gérer vos photos.

Sur ordinateur (à partir de 1024 px), les destinations activées apparaissent directement dans la barre supérieure selon la place disponible. **Plus** apparaît uniquement lorsque certaines destinations ne tiennent pas et contient celles qui débordent. Le calcul tient compte du redimensionnement, des libellés traduits et des commandes du compte. Les actions contextuelles de la page se trouvent juste en dessous. La galerie possède son en-tête de collection avec la source, la recherche, le nombre, le tri et les filtres actifs supprimables. Sur les écrans plus étroits, le bouton de menu ouvre les mêmes destinations disponibles. Sur téléphone, l’en-tête l’affiche toujours, et le titre nomme la page courante.

L’en-tête de collection reste visible pendant le défilement, avec recherche, sélection et tri. À partir de 1024 px de large, la rangée des critères actifs reste avec lui ; sur les écrans plus étroits, cette rangée défile avec les photos. **Filtres** ouvre Recherche, Source, Qualité, Technique et Sujet ; son badge numérique compte les filtres actifs et son fond indique si le panneau est ouvert. **Revue** ouvre les décisions, la visibilité, les étoiles et les favoris. **Affichage** regroupe disposition, taille des vignettes, informations photo et diaporama. Chaque réglage a un seul point d’accès. Dans une collection étroite, le tri passe dans Affichage. L’aide s’ouvre dans des fenêtres ancrées sans déplacer la galerie.

**Commandes de l’en-tête.** La recherche contient uniquement la requête textuelle. Le type de photo se trouve dans **Filtres**. **Revue** contient les piles suggérées et la conservation des meilleurs pourcentages ; **Affichage** permet de développer ou réduire les piles. En mode sélection, le bouton indique le nombre sélectionné et une icône de fermeture. Sur les petits téléphones, deux lignes compactes préservent la lisibilité du nom de la collection et des commandes.

**Rétablir l’affichage.** Ouvrez Affichage et choisissez Rétablir l’affichage pour rétablir la disposition, la taille des vignettes et le mode d’inspection configurés, ainsi que le côté et la largeur des deux panneaux latéraux. La requête, le tri, l’album, la sélection et la page chargée restent inchangés.

**Critères de la collection.** Les critères de métadonnées et de recherche visuelle restent sous la requête lorsque le panneau est fermé. Chaque retrait est nommé ; effacer une plage retire ses deux bornes ensemble. La recherche visuelle explique la combinaison similarité, filtres et tri. Favoris conserve les autres critères. Les filtres de décision quittent la recherche visuelle ; Indécis trie par date de prise de vue, les plus anciennes d’abord, comme indiqué avant le choix. Les règles de visibilité indiquent les masquages et représentants de groupes effectifs, dont la meilleure photo de rafale et les représentants de bracketing ou panorama ; celles neutralisées par un filtre Uniquement ne sont pas présentées comme actives. Une liste fixe demande de revenir à la vue habituelle avant de modifier les critères.

Échap revient par l’historique depuis une photo ouverte dans la galerie, en conservant le contexte. Une photo ouverte directement revient à la requête enregistrée au lieu de quitter l’application. Un dialogue ou éditeur ouvert traite Échap en premier.

## Sommaire

- [Démarrer la visionneuse](#démarrer-la-visionneuse) · [Authentification](#authentification) · [Options de filtrage](#options-de-filtrage) · [Tri](#tri) · [Décisions de revue](#décisions-de-revue) · [Fonctionnalités de la galerie](#fonctionnalités-de-la-galerie)
- [Panoramas et bracketings d'exposition](#panoramas-et-bracketings-dexposition)
- [Gestion des personnes](#gestion-des-personnes) · [Annotations de photos](#annotations-de-photos) · [Déclenchement d'un scan](#déclenchement-dun-scan) · [Recherche sémantique](#recherche-sémantique) · [Albums](#albums)
- [Critique IA](#critique-ia) · [Légendage IA](#légendage-ia-gpu-12gb16gb24gb-edition) · [Souvenirs (« Ce jour-là »)](#souvenirs-ce-jour-là) · [Vue Chronologie](#vue-chronologie) · [Vue Carte](#vue-carte) · [Capsules](#capsules)
- [Vue Dossiers](#vue-dossiers) · [Boîte de dialogue Filtre GPS](#boîte-de-dialogue-filtre-gps) · [Suggestions de fusion](#suggestions-de-fusion) · [Export vers éditeur](#export-vers-éditeur) · [Téléchargement](#téléchargement) · [Tri sélectif](#tri-sélectif) · [Nettoyage des indésirables](#nettoyage-des-indésirables) · [Mode de comparaison par paires](#mode-de-comparaison-par-paires)
- [Statistiques EXIF](#statistiques-exif) · [Raccourcis clavier](#raccourcis-clavier-galerie) · [Annuler](#annuler) · [Application web progressive](#application-web-progressive) · [Mobile](#mobile) · [Cadre photo / Kiosque](#cadre-photo--kiosque) · [Envoi automatique depuis le téléphone](#envoi-automatique-depuis-le-téléphone)
- [Configuration](#configuration-3) · [Performances](#performances) · [Points d'accès API](#points-daccès-api) · [Photos JPEG XL](#photos-jpeg-xl) · [Dépannage](#dépannage)

> **Les prérequis des fonctionnalités** sont indiqués en ligne : `[GPU]` · `[12gb/16gb/24gb]` (profil VRAM) · `[Edition]` (mot de passe d'édition) · `[Superadmin]`. Voir la [matrice des fonctionnalités](INSTALLATION.md#exigences-par-fonctionnalité).

> **Assistants IA** : Facet peut fournir ses outils aux assistants compatibles MCP. Avec le bon niveau de jeton, ils peuvent chercher dans la bibliothèque, la modifier et la trier. Voir [Agents IA (MCP)](AGENTS.md).

## Démarrer la visionneuse

### Production

```bash
python viewer.py
# Ouvrez http://localhost:5000
```

Cela sert l'API et l'application Angular pré-compilée sur un seul port.

Pour un débit plus élevé, ajoutez `--workers N` (1 par défaut) :

```bash
python viewer.py --workers 4
```

### Développement

Lancez séparément le serveur d'API et le serveur de développement Angular :

```bash
# Terminal 1 : serveur d'API, relancé après chaque modification d'un fichier .py
python viewer.py --reload
# API disponible sur http://localhost:5000

# Terminal 2 : serveur de développement Angular avec rechargement à chaud
cd client && npx ng serve
# Ouvrez http://localhost:4200 (redirige les appels d'API vers :5000)
```

## Authentification

### Mode mono-utilisateur (par défaut)

Protégez la visionneuse avec un mot de passe facultatif :

```json
{
  "viewer": {
    "password": "your-password-here"
  }
}
```

Deux mots de passe contrôlent l'accès :

- **`viewer.password`** décide qui peut *parcourir*. Vide, tout le monde peut parcourir toute la bibliothèque. Défini, les utilisateurs doivent d'abord se connecter.
- **`viewer.edition_password`** est requis pour toute modification : notes, favoris et rejets, tri, albums, gestion des personnes et des visages, comparaisons d’entraînement par paires, changements de poids et de priorités, et exports. Vide (la valeur livrée par défaut), l’installation est en **lecture seule** : les modifications sont refusées avec `403` (« Set viewer.edition_password to enable editing »). L’espace de comparaison des photos sélectionnées est en lecture seule et ne nécessite pas l’accès à l’édition.

La génération IA à la demande (légendes, critiques VLM) exige aussi le mot de passe d'édition. Sans lui, vous n'obtenez que ce qui est déjà en cache (`source: "none"` ou `vlm_available: false`). Sans mot de passe d'édition, la galerie masque aussi les badges d'étoiles, de favori et de rejet existants, comme pour les visiteurs sans édition d'une installation protégée par mot de passe.

Redémarrez la visionneuse après avoir défini `viewer.edition_password` : la configuration n'est pas rechargée à chaud.

> **Avertissement :** avec un `viewer.password` vide (la valeur livrée par défaut), toute personne pouvant atteindre le port de la visionneuse peut parcourir la bibliothèque et télécharger les originaux. `viewer.py` écoute sur toutes les interfaces par défaut (`--host 0.0.0.0`, dont dépend l'image Docker). Définissez `viewer.password` avant de l'exposer au-delà de votre propre machine, ou liez-la au loopback avec `--host 127.0.0.1`. Dans Docker, publiez le port avec `127.0.0.1:5000:5000`. La visionneuse journalise un avertissement au démarrage tant que `viewer.password` est vide (sauf si on lui demande de se lier au loopback).

La connexion place aussi le jeton de session dans un cookie `HttpOnly` `SameSite=Lax`, afin que les miniatures et le flux de progression du scan se chargent sur les installations protégées par mot de passe. Le cookie n'est accepté que pour les requêtes en lecture seule (GET/HEAD) ; les modifications exigent toujours le jeton Bearer. La déconnexion (`POST /api/auth/logout`) l'efface.

Les miniatures de la bibliothèque, les images pleine taille et les vignettes de visages/personnes sont servies avec des en-têtes de cache HTTP privés qui exigent une revalidation. Elles contournent le service worker, qui n'enregistre plus de cache hors ligne des miniatures. Les URL d'images portent un paramètre de requête `session`, qui n'est pas un identifiant d'authentification et change lorsque le compte connecté change ; le visualiseur ne réutilise donc pas les images décodées d'un compte précédent. Les instantanés d'historique de photos privées ne sont utilisables que dans leur session d'origine ; Précédent après une déconnexion/reconnexion, ou un rechargement de page, revérifie l'accès avant d'afficher les métadonnées. Cela n'efface pas les octets d'image ni l'historique déjà livrés au navigateur. Les partages d'albums publics et les cadres photo ont leurs propres règles d'accès. Si le serveur refuse explicitement **Verrouiller l'édition**, les privilèges actuels restent visibles et une erreur s'affiche ; une réponse interrompue doit d'abord réconcilier son cookie, comme décrit plus bas.

### Mode multi-utilisateurs

Pour un NAS familial où chaque membre a ses dossiers de photos privés. Ajoutez une section `users` à `scoring_config.json` :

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

Écrivez chaque entrée de `directories` et `shared_directories` exactement comme le scanner a enregistré le chemin. La correspondance ignore la casse ASCII sous Windows, macOS, et pour les entrées UNC ou à lettre de lecteur. Elle distingue la casse partout ailleurs (Linux, par exemple). Les différences de casse non ASCII, et un lecteur mappé que l'hôte ne peut pas résoudre, ne correspondent pas.

Créez les utilisateurs depuis la CLI (il n'y a pas de page d'inscription) :

```bash
python database.py --add-user alice --role superadmin --display-name "Alice"
```

Voir [Configuration](CONFIGURATION.md#utilisateurs) pour la référence complète.

La modification du hachage de mot de passe ou du rôle d'un compte, ou sa suppression, invalide ses sessions existantes dès que le serveur charge la nouvelle configuration. Cela inclut les cookies d'image, les jetons du flux de scan et l'assistant intégré à la page. Reconnectez-vous après toute modification de compte ; les sessions multi-utilisateurs existantes exigent aussi une nouvelle connexion après cette mise à niveau. Supprimer tous les utilisateurs ne conserve pas un ancien jeton d'administrateur. Faire tourner `viewer.password` invalide toujours toutes les sessions ; faire tourner `viewer.edition_password` retire les droits d'édition en mode mono-utilisateur. La connexion/déconnexion d'édition ne s'applique qu'au mode mono-utilisateur ; les comptes à rôles se déconnectent ou changent de rôle à la place. La déconnexion ordinaire efface les identifiants de ce navigateur sans révoquer un jeton copié.

La connexion, les changements d'édition et la déconnexion s'exécutent dans l'ordre au sein d'un onglet, afin que leurs cookies d'image et leurs identifiants Bearer ne se doublent pas ; une requête d'authentification bloquée est abandonnée après 15 secondes. Les navigateurs dotés de Web Locks coordonnent aussi ces opérations entre les onglets (HTTPS et localhost). Sur les origines HTTP sans Web Locks, des connexions simultanées dans plusieurs onglets suivent l'ordre d'achèvement ; la dernière connexion terminée devient le compte partagé du navigateur. Si une réponse échoue après avoir mis à jour son cookie d'image, Facet réconcilie ce cookie avec la session Bearer confirmée avant de ré-afficher le compte. Si la réconciliation et le nettoyage échouent tous deux, le compte reste non confirmé après rechargement jusqu'à ce qu'une nouvelle tentative réussisse.

### Rôles

| Rôle | Voir ses photos + partagées | Noter/mettre en favori | Gérer personnes/visages | Lancer des scans |
|------|:-:|:-:|:-:|:-:|
| `user` | oui | oui | non | non |
| `admin` | oui | oui | oui | non |
| `superadmin` | oui | oui | oui | oui |

### Visibilité des photos

Chaque utilisateur voit les photos de ses propres répertoires plus celles des répertoires partagés. Cela s'applique partout : galerie, miniatures, téléchargements, statistiques, options de filtre et pages de personnes.

### Notes par utilisateur

En mode multi-utilisateurs, les notes en étoiles, favoris et rejets sont stockés par utilisateur dans la table `user_preferences`. Les favoris d'Alice n'affectent pas la vue de Bob.

Pour migrer des notes mono-utilisateur existantes :

```bash
python database.py --migrate-user-preferences --user alice
```

## Options de filtrage

La recherche textuelle de la galerie conserve les mots Unicode et traite la ponctuation des noms de fichiers comme des séparateurs de mots. `IMG_0042.JPG` recherche ensemble les préfixes `IMG`, `0042` et `JPG`. Les termes cyrilliques et CJK fonctionnent. Les opérateurs FTS comme `OR` sont traités comme des mots littéraux.

### Onglets de la barre latérale

Le panneau de filtres a cinq onglets : Recherche, Source, Qualité, Technique et Sujet. Revue et Affichage sont des fenêtres distinctes de la barre d’outils. Le dernier onglet est mémorisé (`facet_sidebar_tab`) ; un ancien onglet Tri, Affichage ou Parcourir ouvre Recherche. Chaque section mémorise son état déplié. La disponibilité des mesures se trouve sous les métriques Qualité, avec une icône, un chevron et le nombre de règles actives.

| Onglet | Sections |
|--------|----------|
| **Recherche** | Recherche sémantique, Contenu, Règles d’étiquettes, Personnes, Moments (ce que l'on cherche) |
| **Source** | Plage de dates, Localisation, Dossier, Albums, Équipement (où, quand et avec quoi) |
| **Qualité** | Qualité, Qualité étendue, Disponibilité des mesures (la qualité de l'image) |
| **Technique** | Technique, Exposition & Plage, Couleur et qualité (netteté, exposition, couleur et bruit) |
| **Sujet** | Métriques visage, Composition (scores et motif de composition), Saillance du sujet (ce qui est dans le cadre) |

L'en-tête, **Rechercher un filtre**, l'avis d'album intelligent et la recherche par nom de fichier restent au-dessus des onglets sur chacun d'eux, donc `/` fonctionne depuis n'importe lequel. Saisir dans **Rechercher un filtre** masque les onglets et liste les curseurs correspondants de tous les onglets. L'icône **Filtres actifs**, à côté, n'affiche que les sections ayant un filtre actif, de tous les onglets, dépliées et dans l'ordre des onglets ; son badge compte ces filtres, et choisir un onglet quitte cette vue. Une section dont vous effacez le filtre y reste jusqu'à ce que vous quittiez la vue. Sans filtre, il indique *Aucun filtre appliqué* ; si les seuls filtres utilisés sont hors des onglets, par exemple dans Revue, il indique qu'aucun filtre de ces onglets n'est utilisé.

**Règles d’étiquettes** propose une ligne de puces pour *Au moins une de celles-ci*, *Toutes celles-ci* et *Aucune de celles-ci* ; les lignes se combinent par ET, jusqu’à 50 noms. Saisissez une étiquette puis appuyez sur Entrée, ou choisissez l’une des étiquettes de la bibliothèque parmi les suggestions ; une virgule fait partie du nom. Le sélecteur **Tag** de Contenu choisit toujours une seule étiquette. Recherche sémantique, Règles d’étiquettes, les commandes épinglées et les nombres ont chacun une icône ? sur leur ligne d’en-tête, qui ouvre leur aide dans une fenêtre contextuelle.

Le nombre à côté de **Filtres** inclut tous les critères actifs, même les métriques indisponibles. Une plage compte une fois. **Réinitialiser** apparaît près des critères de collection dès le premier critère actif ; le panneau ne le duplique pas. **X** ferme les filtres. Là où ils partagent un seul panneau avec les détails de la photo (dans une fenêtre de moins de 1280 px ou sur un appareil tactile), **Échap**, quand le focus est dans les filtres, et, sous 768 px, un appui à côté du panneau les ferment aussi.

Dans la fenêtre Revue, la décision et chaque série (par exemple Doublons) est une ligne affichant sa valeur actuelle (comme Masqués, Affichés ou Seulement ceux-ci) qui ouvre un menu de choix, chacun avec une explication d'une ligne. Une ligne laissée sur sa valeur par défaut ne compte pas dans le badge de l'onglet ni de l'en-tête. *Seulement* et *Masqués* s'excluent mutuellement. Tant qu'une décision est choisie, Rejetées est verrouillé, et son infobulle en donne la raison. Une ligne **Étoiles** ouvre un menu (Toutes, de 1★ et plus à 5★ et plus, 0 étoile). Dessous, les cases à cocher libellées **Favoris uniquement** et **Monochrome uniquement** ont des infobulles. Dans les onglets Qualité, Technique et Sujet, survoler le nom d'un réglage explique ce qui est noté et par quel modèle, et les contrôles de Revue ont aussi des infobulles. **Fichiers** affiche les photos encore sur le disque (par défaut), seulement les photos dont Facet a mis le fichier à la corbeille ou déplacé, ou que vous avez marquées comme disparues, ou toutes.

### Filtres principaux

| Filtre | Options |
|--------|---------|
| **Type de photo** | Coups de cœur, Portraits, Personnes en scène, Paysages, Architecture, Nature, Animaux, Art & statues, Noir & blanc, Faible luminosité, Silhouettes, Macro, Astrophotographie, Rue, Pose longue, Aérien & drone, Concerts |
| **Niveau de qualité** | Bon (6+), Très bon (7+), Excellent (8+), Meilleur (9+) |
| **Appareil & objectif** | Filtrage basé sur l'équipement |
| **Type de fichier** | JPEG, RAW, HEIF ou autre, d'après l'extension du fichier ; choisissez-en plusieurs pour afficher l'un ou l'autre (dans le panneau Équipement) |
| **Avec RAW associé** | Oui / Non : les photos JPEG et HEIF accompagnées d'un RAW du même nom dans le même dossier. L'analyse ne note que le JPEG/HEIF et ignore ce RAW ; ce filtre permet donc de retrouver les prises de vue que vous avez aussi en RAW. L'onglet EXIF du panneau de détail nomme le fichier RAW ; avec plusieurs comptes utilisateur, il indique seulement Oui. Un lien partagé ne reçoit ni l'un ni l'autre, et un lien de partage ne permet pas de filtrer par RAW associé. Comme pour l'appariement fait par l'analyse, le nom est comparé sans tenir compte de la casse (`img_1.jpg` et `IMG_1.ARW`). Sur un système de fichiers sensible à la casse, comme sous Linux, le téléchargement du RAW depuis la page photo exige la même casse dans le nom et peut donc manquer une telle paire. Une photo pas encore vérifiée ne correspond à aucune des deux réponses. Dans une bibliothèque existante, le filtre ne trouve rien tant que vous n'avez pas réanalysé vos dossiers ou lancé une fois `python facet.py --backfill-raw-companions` |
| **Personne** | Filtrer par personne reconnue |
| **Catégorie** | Filtrer par catégorie de photo |

### Filtres avancés

| Catégorie | Filtres |
|----------|---------|
| **Date** | Date de début et de fin |
| **Scores** | Agrégat, esthétique, score TOPIQ, score de qualité |
| **Qualité étendue** | Esthétique IAA (mérite artistique), Qualité du visage IQA, score LIQE |
| **Métriques de visage** | Qualité du visage, netteté des yeux, netteté du visage, proportion du visage, confiance de détection, nombre de visages |
| **Composition** | Score de composition, points de force, lignes directrices, isolation, motif de composition |
| **Saillance du sujet** | Netteté du sujet, prééminence du sujet, placement du sujet, séparation de l'arrière-plan |
| **Technique** | Netteté, contraste, plage dynamique, niveau de bruit |
| **Couleur** | Score de couleur, saturation, luminance, étalement de l'histogramme ; température de couleur et tranche de teinte (nécessitent `--recompute-colors`) |
| **Exposition** | Score d'exposition |
| **Notes utilisateur** | Note en étoiles |
| **Réglages de l'appareil** | ISO, ouverture (curseur de plage de diaphragme), focale (curseur de plage) |
| **Contenu** | Tags, bascule monochrome |
| **Moments** | Confiance du moment narratif (curseur 0–1 : `min_moment_confidence` / `max_moment_confidence`) |

Certains filtres de plage ne retiennent que les photos qui ont une valeur : même un filtre qui commence à 0 exclut donc les photos non notées :

- **Esthétique IAA, Qualité du visage IQA, LIQE, Aesthetic V2.5, Q-ReAlign, DeQA** : une photo que le modèle n'a pas pu noter n'a pas de valeur. Un tri croissant sur ces colonnes la place en dernier, dans la galerie comme dans les albums. Voir [Dimensions IQA supplémentaires](SCORING.md#dimensions-iqa-supplémentaires).
- **Netteté du sujet, Placement du sujet, Séparation de l'arrière-plan, Points de force** : une photo sans sujet détectable n'a pas de valeur, et le panneau de détail omet la ligne. La prééminence du sujet vaut 0.0 pour une telle photo. Voir [SCORING.md](SCORING.md).

### Motifs de composition

Filtrer par les 8 motifs détectés par SAMP-Net (dans `models/composition_patterns.py`) :
- top_bottom, left_right, diagonal_down, diagonal_up
- surround, quarter, cross, rule_of_thirds

## Tri

Le bouton de tri de l'en-tête (et de la barre d'outils mobile) affiche l'icône du tri actuel ; son infobulle indique `Trier par : <tri actuel>`. Il ouvre un menu groupé de tous les tris. Le bouton croissant/décroissant se trouve à côté. Les modèles de notation alternatifs utilisent des libellés courts (IAA, 2.5, Q-R, DeQA, LIQE et IQA).

**Tri mémorisé.** La galerie s'ouvre sur le dernier tri choisi, ce qui l'emporte sur `viewer.defaults.sort`. Le choix est enregistré par navigateur dans `localStorage`, et non par compte.

- Seul un choix fait dans le menu de tri est mémorisé. Un tri venant d'un lien partagé ou d'un assistant ne l'est pas, et le `sort` propre à un lien l'emporte.
- Choisir de nouveau le tri par défaut configuré, ou réinitialiser les filtres, oublie ce choix.
- **Pertinence** n'est jamais mémorisé, car il exige une requête de recherche.

Les vitesses d'obturation sont triées par durée, donc `1/250` et `0.004` sont égales. Les valeurs manquantes ou invalides apparaissent en dernier dans les deux sens.

**Date d'ajout** trie selon le moment où Facet a scanné une photo pour la première fois : un nouvel import arrive en tête en ordre décroissant, quelle que soit sa date de prise de vue. Un nouveau scan, même avec `--force`, la conserve. Une photo que vous avez déplacée vous-même revient comme une nouvelle photo, sauf si vous lancez [`--relink-photos`](RELINK.md). Les photos déjà présentes dans la bibliothèque lors de la mise à jour n'ont pas de date tant qu'un scan ne les réécrit pas (elles prennent alors l'heure de leur scan précédent), et apparaissent en dernier dans les deux sens. Tant qu'aucune photo n'a de date, l'option n'apparaît pas dans le menu de tri. Dans un album, elle s'intitule **Date d'ajout à la bibliothèque**, car ce n'est pas le moment où la photo a rejoint l'album. Les liens d'albums partagés n'affichent pas cette date et ne permettent pas de trier selon elle.

Colonnes triables par groupe (d'après `viewer.sort_options`) :

| Groupe | Colonnes |
|-------|---------|
| **Général** | Score global, Esthétique, Score de qualité, Date de prise de vue, Date d'ajout, Note en étoiles, Esthétique (IAA), Score LIQE, Q-ReAlign (Esthétique), DeQA, Esthétique v2.5 (les trois derniers apparaissent dès qu'une photo a ce score) |
| **Métriques de visage** | Qualité du visage, Qualité du visage (IQA), Netteté des yeux, Netteté du visage, Proportion du visage, Nombre de visages |
| **Technique** | Netteté technique, Contraste, Niveau de bruit |
| **Couleur** | Score de couleur, Saturation |
| **Exposition** | Score d'exposition, Luminance moyenne, Étalement de l'histogramme, Plage dynamique |
| **Composition** | Score de composition, Score des points de force, Lignes directrices, Bonus d'isolation, Motif de composition |
| **Saillance du sujet** | Netteté du sujet, Prééminence du sujet, Placement du sujet, Séparation de l'arrière-plan |
| **Contenu** | Confiance du moment (les NULL en dernier) |

### My Taste

Trie selon le `learned_score` du classeur personnel : ce qu'il a appris de vos comparaisons A/B, de vos notes et de vos décisions de tri. Un badge à côté du tri indique la couverture (% de photos ayant un score appris) et la précision du classeur sur données écartées, pour que vous puissiez juger dans quelle mesure lui faire confiance. Entraînez ou rafraîchissez le classeur avec `python facet.py --train-ranker`. La précision est mesurée uniquement sur des choix dont les photos ont été tenues à l'écart de l'entraînement, avec les autres vues de leurs rafales. Le badge apparaît dès que des scores « Mes goûts » existent et indique quand ces choix sont trop peu nombreux pour la mesurer. Si un ré-entraînement ne dépasse pas le score actuel d'au moins 2 points de pourcentage, seule cette précision change : vos scores « Mes goûts » existants restent jusqu'à ce qu'un entraînement ultérieur les remplace.

Contrôlé par `viewer.features.show_my_taste` (par défaut : `true`). État du classeur : `GET /api/ranker/status`.

### Métriques masquées en mode commercial

Avec `licensing.mode` défini sur `commercial`, la visionneuse masque les métriques dont les modèles ne peuvent pas être utilisés commercialement : LIQE, Esthétique IAA, Qualité du visage IQA (sauf si OFIQ est installé), DeQA (sauf si `licensing.allow_unclear` est défini) et Aesthetic V2.5. Leurs filtres, puces et options de tri disparaissent ; `/api/config` les liste dans `unavailable_metrics`. Dans la page de réglage des poids, leurs curseurs restent visibles mais désactivés, et la notation écarte ces poids puis renormalise. Redémarrez la visionneuse après avoir changé le mode de licence.

## Décisions de revue

Utilisez **Décision → Indécises** dans la fenêtre Revue de la galerie pour parcourir les photos sans décision. Cette vue est triée par **Date de prise de vue, la plus ancienne d'abord** ; vous pouvez l'inverser ou la restreindre par date, dossier ou album. Choisir une décision quitte les recherches sémantiques et de photos similaires.

- **Gardez** une photo que vous voulez ; **Rejetez** celle dont vous ne voulez pas. Les deux la retirent de À examiner. Retrouvez les photos conservées avec le filtre de statut **Conservées**.
- Garder est indépendant des favoris et des notes en étoiles.
- Garder et **Réinitialiser la décision** sont dans le détail de la photo, le menu contextuel et les actions groupées. Appuyez sur **K** (réassignable, voir [Raccourcis clavier](#raccourcis-clavier-galerie)) pour garder la photo courante. Dans le détail de la photo, Garder bascule.
- **Réinitialiser la décision** efface Garder et Rejeter sans toucher aux étoiles ni au favori.
- Les décisions survivent aux rechargements, redémarrages et rescans. Sur les installations multi-utilisateurs, elles appartiennent à l'utilisateur courant.
- Confirmer un groupe de tri marque ses photos conservées comme Conservées. Les notes et favoris existants ne sont pas convertis en décisions Garder.

**Compteurs de progression.** La galerie affiche les compteurs **indécises**, **conservées** et **rejetées** pour tout le dossier, album ou périmètre filtré visible, et pas seulement la page chargée. Le pourcentage est `(conservées + rejetées) / total`. Les bascules Décision et Masquer rejetés ne réduisent pas le total ; les autres filtres le font.

**Reprendre une file.** **Examiner les indécises** lance une file. **Reprendre la revue** rouvre votre file À examiner la plus récente sur ce navigateur, à sa première photo indécise restante.

- Le signet est propre au navigateur et à l'identité connectée (jusqu'à 20 identités). Il ne se synchronise pas entre appareils.
- Changer de filtres ne le remplace pas, sauf si vous ouvrez une autre file À examiner.
- Les files d'album utilisent les critères enregistrés actuels de l'album.
- Les groupes temporaires de rafales/séries ne sont pas mis en signet, car un rescan peut les renuméroter.
- La déconnexion efface tous les signets de files de revue sur ce navigateur.

**Notifications flottantes.** La progression de la revue, **Reprendre la revue**, la notification de photos masquées et celle de migration des miniatures s'empilent en bas à droite. En dessous de 1024 px de large, elles se regroupent en une seule barre compacte en bas à droite, aussi large que son texte, avec le nombre de notifications et **Tout fermer** : touchez le nombre pour les déplier, et le bouton de réduction pour les replier. La barre ne se replie jamais seule et reste comme vous l'avez laissée jusqu'à ce qu'il n'y ait plus aucune notification.

- Le × de chaque carte la masque pour l'onglet courant du navigateur. Elle revient dans un nouvel onglet, ou quand la notification change (autre périmètre ou nombre de photos masquées modifié).
- Pour masquer définitivement la progression de la revue, décochez **Afficher la progression de la revue** dans le panneau **Revue** de la galerie. Ce choix est enregistré par navigateur et masque aussi le bouton **Examiner les indécises**. La cocher de nouveau fait aussi réapparaître une bannière fermée avec sa ×.
- À partir de 1024 px de large, après quelques secondes d'inactivité, la pile se replie en une petite pastille avec un compteur. Survolez-la ou cliquez dessus pour la déplier.

**Tout fermer** masque les notifications actuelles pour cet onglet sans modifier les filtres, les décisions de revue ou la file enregistrée. Leur courte animation respecte la préférence de réduction des mouvements. Une case carrée et un contour indiquent la sélection ; une fine ligne verte sur le bord inférieur indique les photos conservées. Le libellé **Conservée** reste dans l’infobulle et pour les lecteurs d’écran.

## Fonctionnalités de la galerie

Si une boîte de dialogue ou la feuille Actions mobile ne se charge pas, relancez l’action. Si la visionneuse a été mise à jour alors que l’onglet était ouvert, enregistrez vos modifications en attente, puis rechargez la page pour obtenir la version actuelle.

### Piles de photos manuelles

Sélectionnez **2 à 1000 photos explicites**, puis **Empiler les photos** dans la barre de sélection ou appuyez sur **S** pour ouvrir l’éditeur pleine page à `/stacks/edit`. Une sélection de toute la vue ne crée pas de pile. S ouvre un aperçu sans enregistrer. Le menu utilisateur → **Personnaliser les raccourcis** permet de modifier cette touche ; l’infobulle, l’Aide et la référence `?` affichent la touche actuelle. Si un ancien réglage utilise déjà S, il est conservé et l’action Empiler reste **Non attribuée** jusqu’au choix d’une touche libre. Les droits d’édition sont nécessaires. Une photo appartient à une seule pile par propriétaire. La page centre un aperçu avec zoom au-dessus d’une bande de vignettes permanente. Cliquez sur une vignette ou utilisez `←`/`→` pour cibler une photo, puis ses commandes de couverture, d’ordre ou de retrait. Le bouton de zoom, la molette ou un double-clic permettent d’examiner les détails.

Dans l’éditeur de pile, l’aide et les détails de source sont initialement repliés ; Réessayer rétablit le focus. Le tri affiche des lettres distinctes sur écran étroit. Dans Junk Sweep, un échec replace la photo à sa position.

L’éditeur utilise un seul défilement ; les erreurs et Réessayer restent près des actions de bas de page. Rejeter rend le focus à une photo restante.

Dans l’éditeur pleine page, Tab atteint l’image : +/− change le grossissement, les flèches déplacent l’image agrandie et Début ou F rétablit l’ajustement. La bande de miniatures comporte un seul arrêt Tab ; Gauche/Droite et Début/Fin déplacent le focus et ouvrent l’image atteinte. L’état de l’image propose Réessayer après un échec de chargement, sans enregistrer ni modifier la pile. Si Rejeter retire la miniature ciblée, le focus passe à un membre restant.

Utilisez **Cmd+Maj+S** ou **Ctrl+Maj+S** pour empiler immédiatement les photos explicites non empilées dans l’ordre de sélection, la première servant de couverture. Les membres de piles existantes ouvrent l’éditeur. Une réussite efface la sélection validée et Annuler la rétablit ; une annulation ou un échec la conserve. Échap dans l’éditeur revient à la galerie d’origine sans enregistrer.

**Rejeter pendant l’empilage.** Activez une photo dans l’éditeur pleine page ou son dialogue et utilisez **Rejeter** ou **R**. La photo active dans la chambre noire des piles suggérées propose la même action ; ouvrez-la d’abord pour choisir la photo. Rejeter enregistre immédiatement la décision habituelle, efface Conserver, favori et étoiles, et exclut uniquement cette photo de la pile proposée. Les fichiers originaux ne sont ni supprimés ni modifiés. Le compteur et les miniatures assombries montrent les exclusions. Annuler restaure les valeurs antérieures et l’appartenance au brouillon encore pertinent sans remplacer les choix ultérieurs d’ordre ou de couverture ; une décision ultérieure peut empêcher l’annulation. Les photos déjà rejetées restent présentes jusqu’à leur exclusion explicite, sans nouvelle décision. Le regroupement attend Enregistrer ; quitter sans enregistrer n’annule pas Rejeter.

Si les photos sélectionnées appartiennent déjà à des piles, **Combiner les piles** est le choix par défaut : l’aperçu inclut leurs autres membres. **Photos sélectionnées uniquement** déplace seulement la sélection explicite. L’éditeur affiche les nombres sélectionné et final, les membres supplémentaires et un résumé des effets ; développez les détails pour examiner chaque pile source. Au moins deux membres restants conservent leur pile ; un seul redevient indépendant et une source vide disparaît. Exclure une photo de la nouvelle pile la laisse dans sa source selon ces mêmes règles. La pile finale et l’ensemble des photos concernées sont chacun limités à 1000 ; une source indisponible ou partiellement visible est refusée. Changer de mode conserve l’ordre, la couverture et les exclusions encore applicables.

Vérifiez l’aperçu actualisé par le serveur puis choisissez **Empiler les photos** pour enregistrer. La page reste ouverte pour examiner le résultat ; la notification propose **Annuler** tant qu’elle reste disponible et que les révisions correspondent. **Continuer la modification** récupère un nouvel aperçu avant tout autre enregistrement. **Retour à la galerie** revient à la galerie ou à l’album d’origine avec son URL exacte et invalide l’annulation précédente. Partir sans enregistrer abandonne le regroupement ; un rejet explicite persiste. Recharger le navigateur restaure la sélection uniquement pour le même compte, après une nouvelle autorisation ; ouvrir l’URL sans sélection valide permet de revenir en arrière.

Le badge ou une photo empilée ouvre la visionneuse : bande de vignettes, boutons précédent/suivant et compteur suivent l’ordre enregistré. `←`/`→` passent à la collection aux extrémités de la pile, tandis que `↑`/`↓` parcourent directement la collection. **Gérer la pile** ouvre une boîte de dialogue secondaire : cliquez sur une vignette ou utilisez Gauche/Droite pour son grand aperçu, choisissez **Couverture**, réordonnez avec les boutons fléchés ou retirez des membres. L’ouverture seule conserve l’édition ordinaire : un membre retiré devient indépendant, retirer la couverture choisit le premier membre restant, et moins de deux membres ou **Dissocier** dissout la pile. **Ajouter les photos sélectionnées** depuis une autre pile active explicitement l’aperçu de regroupement et ses deux modes. Les changements de regroupement préservent fichiers et valeurs de tri ; l’action Rejeter explicite change immédiatement les valeurs de tri.

- Les actions de notation, Garder/Rejeter, métadonnées, téléchargement, album et suppression n'étendent jamais implicitement une pile.

**Dans la galerie.** Une pile se replie en une seule vignette ; **Développer toutes les piles** est une préférence mémorisée. Les filtres et l'appartenance aux albums s'appliquent aux photos individuelles : la couverture s'affiche si elle correspond, sinon le premier membre correspondant. Le parcours d'une pile contourne le masquage automatique des rafales/doublons. La chronologie et la carte affichent les photos individuelles.

**Sélection.** Sélectionner une vignette repliée ne sélectionne que la photo affichée. Ouvrez la pile et utilisez **Sélectionner les N membres** pour tous les sélectionner. **Tout sélectionner dans la vue**, la sélection par percentile et `target:view` de l'assistant incluent toutes les photos correspondantes, membres repliés compris, et les actions sur toute la vue affichent d'abord le nombre réel de photos. Dans les résumés API/assistant, `total` compte les vignettes affichées et `photo_total` les photos.

**Confidentialité et persistance.**

- Les piles sont privées à leur propriétaire (l'installation, en mode mono-utilisateur). La modification exige l'accès édition.
- Elles sont absentes des partages publics et des exports de la visionneuse. Une pile partiellement visible est en lecture seule.
- Les rescans conservent couverture, ordre et appartenance. Les sauvegardes ordinaires de la base de données conservent les piles.
- Les exports complets de la base de données de la visionneuse omettent les piles et les albums intelligents dont les filtres nomment une pile privée, ainsi que les albums intelligents aux filtres illisibles (JSON invalide, imbrication excessive ou plus de 1 Mio). Les mises à jour incrémentales conservent les albums et piles propres à la destination.
- L'[import/envoi de piles Immich](IMMICH.md#piles-manuelles-import-et-envoi) est une opération CLI distincte.

**Piles suggérées** ouvre la revue pleine page à `/culling?mode=stacks`, avec les filtres courants et un retour à la galerie ou à l’album d’origine. Les droits d’édition sont nécessaires. Elle examine les groupes de doublons et de rafales existants sans masquer leurs membres.

- Dans la grille, `↑`/`↓` sélectionnent un groupe, **Entrée** ouvre sa chambre noire et **S** l’empile avec la couverture proposée. Dans la chambre noire, `←`/`→` ciblent une image et **S** ou **Entrée** l’empile avec cette couverture. **X** ignore le groupe ; empiler et ignorer proposent Annuler.
- **Rejeter** ou **R** dans la chambre noire exclut la photo active. Empiler enregistre les photos restantes et en exige au moins deux. Ignorer écarte la proposition originale. S’il en reste trop peu, vous pouvez examiner les photos exclues, changer de groupe, annuler, ignorer ou revenir. Le rejet reste enregistré après avoir terminé une proposition. Annuler Empiler ou Ignorer rétablit ses exclusions ; une suggestion ultérieure commence un nouveau brouillon.
- La chambre noire conserve le grand aperçu avec zoom, la loupe, la comparaison et la bande de vignettes. **Z** bascule le zoom, **P** l’accentuation de mise au point, **G** fait défiler les grilles de composition, **F** le plein écran et **Échap** revient à la grille des groupes. **Modifier les membres** ouvre une boîte de dialogue secondaire ; réduire une suggestion à une photo propose **Passer cette pile**.
- Les groupes ignorés sont mémorisés par compte jusqu’au changement de leurs membres. Les groupes contenant des photos déjà empilées ou des vues de bracketing/panorama sont exclus ; les groupes qui se chevauchent sont exclus en entier, en privilégiant les doublons.
- L’en-tête compte les suggestions chargées, pas le total de la bibliothèque. Un lot contient au plus 20 propositions et 2000 photos (1000 par groupe). Le suivant se charge automatiquement seulement après avoir empilé ou ignoré toutes les suggestions chargées. **Recharger les suggestions** recharge le même périmètre ; **Retour à la galerie** revient à l’origine.
- Indisponible dans les listes épinglées, Photos similaires ou la recherche sémantique. Empiler et Ignorer ne modifient ni décisions de revue ni originaux. Seul Rejeter explicitement change les valeurs de revue.

### Cartes de photo

- Miniature avec badge de score. Survolez-la pour voir où se situe le score dans votre bibliothèque (« Top 18 % de la bibliothèque »).
- Tags cliquables pour un filtrage rapide
- Avatars de personnes pour les visages reconnus
- Badge de catégorie
- Le clic droit (ou Maj+F10) ouvre le [menu contextuel](#sélection-multiple--actions-groupées)

Les métriques du détail photo sont réparties entre EXIF, Qualité, Composition, Technique et Histogramme. Le dernier onglet est mémorisé. Un bouton graphique à côté de chaque score fini charge sa distribution à la demande, marque la photo actuelle et permet de choisir votre bibliothèque visible ou sa catégorie. Les filtres de galerie sont ignorés et les photos inaccessibles exclues. Une erreur propose Réessayer. Les albums partagés ne proposent pas les distributions de bibliothèque. L'onglet EXIF affiche aussi la focale équivalente 35 mm, la compensation d'exposition, le flash (déclenché ou non), la balance des blancs, le mode de mesure, les dimensions de l'image avec les mégapixels, la taille du fichier, le dossier, l'artiste et le copyright ; il apparaît quand la photo a des EXIF d'appareil ou une taille de fichier enregistrée. La ligne de résumé de la page de détail inclut l'objectif, et sa barre latérale liste les albums qui contiennent la photo (manuels et intelligents, seulement ceux que vous pouvez ouvrir ; masquée quand les albums sont désactivés). Un clic sur le dossier copie son chemin. Sur une bibliothèque existante, les nouveaux champs restent vides jusqu'à l'exécution de `python facet.py --backfill-exif-meta` (ou d'un nouveau scan forcé avec `--force`). Les liens d'albums partagés omettent l'artiste et le copyright.

**Panneau de collection.** Sur grand écran (1280 px et plus), une photo qui appartient à la collection chargée de la galerie (hors navigation depuis Chronologie) affiche ces photos à sa gauche, avec les mêmes filtres et le même tri. Cliquez sur une miniature pour l’ouvrir ; lorsqu’elle a le focus, `↑`/`↓` ouvrent la photo précédente ou suivante (une photo par touche, sur une ou deux colonnes) et Début/Fin ouvrent la première/dernière photo de la section visible. `←`/`→` s’y comportent comme sur le reste de la page. **Charger plus** récupère la page suivante. Faites glisser le séparateur, ou donnez-lui le focus et utilisez Gauche/Droite, Début et Fin, pour le redimensionner : une photo par ligne s'il est étroit, deux s'il est large. Un double-clic dessus rétablit la largeur par défaut. Le chevron le replie. Le panneau ne change jamais les filtres, la sélection ni la destination de Retour. Pour les grandes collections chargées, utilisez les commandes de photos précédentes et suivantes pour parcourir les sections.

Les ensembles du détail photo affichent et comptent chaque fichier, y compris les deux fichiers d’une paire RAW/JPEG regroupée. La galerie compte cette paire comme une seule photo.

### Sélection multiple & actions groupées

Sélectionnez les photos avec les commandes de sélection ou la barre d’espace ; Maj+clic sélectionne une plage sur ordinateur, en mode de sélection. Sur téléphone, touchez Sélectionner avant de toucher les photos, et Annuler pour quitter le mode de sélection. La barre contextuelle nomme ses cibles et propose Effacer et Comparer ; l’accès à l’édition ajoute Conserver/Rejeter et les autres actions d’écriture. Sur ordinateur, **Actions** ouvre un menu de deux niveaux au plus : Tout sélectionner et Inverser ; puis **Revue** (favori, réinitialiser la décision, 1 à 5 étoiles, Effacer la note), **Ajouter à un album**, **Marquer comme série**, **Modifier les métadonnées** (date de prise de vue, lieu, mots-clés) et **Télécharger**, un sous-menu des types de téléchargement quand des profils darktable existent ; puis Empiler les photos, Copier les noms, Exporter vers l'éditeur, Trier vers un dossier et l’actualisation ; enfin Retirer de Facet et Supprimer. Sans accès à l’édition, il ne contient que la sélection, le téléchargement et Copier les noms. Une commande que la sélection ne peut pas piloter, comme Supprimer sur une sélection de toute la vue, reste listée mais désactivée, et son infobulle dit pourquoi. Sur téléphone, Actions ouvre la feuille d’actions. Les commandes de lecture conservent leurs contrôles d’accès habituels.

La bande de miniatures identifie la référence et permet de choisir directement une candidate. Le volet actif est signalé séparément. Retirer de la comparaison ne change que cette vue, jamais Garder/Rejeter ni la sélection de galerie ; Restaurer rétablit les photos retirées. Une photo restante reste consultable. Avec détails, la grille ajuste toute la photo dans un cadre uniforme 4:3 ; Mosaïque conserve ses rangées justifiées.

La barre compte les photos sélectionnées hors des vignettes chargées ; les actions concernent toute la sélection explicite. La ligne d’état nomme les exclusions de toute la vue : « Toutes les photos correspondantes, sauf N ». Comparer nécessite 2 à 100 photos explicitement sélectionnées et toutes chargées, sans ouvrir silencieusement une sélection partielle.

- **Favori** — marque toutes les photos comme favorites (efface le rejet)
- **Rejeter** — marque toutes les photos comme rejetées (efface le favori et la note)
- **Noter** — définit ou efface une note de 1 à 5 étoiles
- **Ajouter à un album** — ajoute à un album existant ou nouveau
- **Modifier les mots-clés** — prévisualise l’ajout ou le retrait d’un [tag manuel](#tags-manuels), le remplacement avec un tag par ligne ou l’effacement de tous les tags manuels. Les tags IA sont conservés.
- **Tout sélectionner** — avec une sélection vide, sélectionne toutes les photos que les filtres retiennent, pas seulement les pages chargées. Avec des photos déjà sélectionnées, ajoute les photos chargées et propose d'élargir à toute la vue. Les actions sur toute la vue confirment d'abord le nombre exact de photos.
- **Inverser** — remplace la sélection par son complément. À partir d'une sélection vide, c'est toute la vue. À partir d'une sélection non vide, cela reste dans les photos chargées : choisissez les gardées, inversez, rejetez.
- **Comparer** — ouvre 2 à 100 photos explicitement sélectionnées et chargées, avec au plus quatre volets visibles dans l’espace dédié `/photo-compare`. Cliquez sur un volet, puis sur une miniature du bandeau, pour y afficher cette photo ; l’indication sous les volets nomme le volet remplacé. L’épingle promeut une candidate et place l’ancienne référence dans la position de candidate. Deux vues conserve cette référence tandis que Précédente/Suivante parcourt les candidates ; sa désactivation rétablit toutes les vues restantes. Retirer ne change que cette vue ; Restaurer rétablit les vues retirées. L’inspection commence avec les vues liées. Déliez pour cadrer les photos indépendamment ; relier conserve ces cadrages et applique les mouvements relatifs de zoom et de déplacement suivants à l’ensemble. Réinitialiser ajuste toutes les photos au cadre. Zoomez avec la molette, un double-clic ou le clavier, et sur écran tactile en pinçant, en glissant ou avec les boutons −/Ajuster/+ de chaque volet ; avec une souris, ces boutons sont masqués et la ligne d’état du volet affiche le niveau de zoom ; Z active ou désactive la loupe des pixels affichés. Inspecter ouvre les choix de cadrages de visages/sujets enregistrés et les détails d’évaluation. Le mouvement lié n’aligne pas les sujets. Retour ou Échap revient à la requête et à la sélection de collection capturées ; Échap ferme d’abord Inspecter. Les membres sont conservés uniquement en mémoire dans cet onglet : un rechargement ou une URL directe sans session valide renvoie donc à la galerie. Cet espace ne modifie jamais les notes, Conserver/Rejeter ni les membres de la galerie.
- **Copier les noms** — copie les noms de fichiers dans le presse-papiers. Une copie de toute la vue demande d'abord confirmation ; au-delà de 10 000 photos, elle est refusée.
- **Exporter** — écrit des sidecars XMP à côté des fichiers (voir [Export vers éditeur](#export-vers-éditeur))
- **Trier vers un dossier** — copie les gardées, ou déplace/met à la corbeille les rejetées, vers un dossier (voir [Trier vers un dossier](#trier-vers-un-dossier))
- **Supprimer** — envoie les photos à la corbeille du système (voir [Supprimer](#supprimer)). Affiché seulement quand `viewer.cull.allow_trash` est activé. Désactivé pour une sélection « tout sélectionner dans la vue » : sélectionnez les photos explicitement.
- **Télécharger** — télécharge les photos sélectionnées
- Effacez la sélection avec Échap ou le bouton Effacer. Modifier les filtres, la recherche ou l’album l’efface aussi, avec un avis, afin qu’aucune sélection masquée ne reste la cible d’une action. Changer uniquement le tri la conserve.

Cliquez sur une photo pour l'ouvrir. Pour sélectionner, appuyez sur **Sélectionner** dans la barre d’outils (ou sur la barre d’espace sur une photo ciblée) : en mode de sélection, un clic bascule une photo et Maj+clic sélectionne une plage. Le mode de sélection prend fin quand vous l’annulez, quand une action groupée (Garder, Rejeter, note, album, tri…) se termine et vide la sélection, ou quand les filtres, la recherche ou l’album changent. Un mode lancé en sélectionnant directement prend aussi fin quand la dernière photo est désélectionnée.

**Menu contextuel.** Clic droit sur une photo, ou donnez-lui le focus et appuyez sur Maj+F10 / la touche Menu.

- Sur une photo faisant partie d'une sélection de plusieurs photos, il agit sur toute la sélection avec les actions de la barre (sauf Inverser et Tout sélectionner), y compris **Modifier les mots-clés**.
- Sur toute autre photo, il agit sur cette photo seule et ajoute Ouvrir la photo, Ouvrir dans… (quand un [module](#ouvrir-une-photo-dans-un-module) a une page), Similaires, Pourquoi ce score ?, Écrire les métadonnées dans le fichier et Assigner un visage à une personne (quand la photo a des visages non assignés), selon leurs conditions d'accès.
- Trier une photo depuis le menu ne retire que cette photo de la sélection.
- Non proposé sur les appareils tactiles (`hover: none` et `pointer: coarse`) ; utilisez-y la feuille Actions.

La comparaison des photos sélectionnées affiche les panneaux et l’indication de remplacement sur téléphone. Les noms longs gardent une fin distinctive. Le filmstrip a un arrêt Tab ; gauche/droite, Début et Fin déplacent le focus, Entrée affecte la photo. Inspecter a un titre et un bouton Fermer ; le focus entre dans le panneau puis revient à sa fermeture. Les cibles sont d’au moins 44 pixels sur écran étroit ou avec un pointeur grossier. Prêt reste accessible aux lecteurs d’écran, tandis que la source et les erreurs restent visibles. Le déplacement est limité à chaque image ajustée, même dans les panneaux liés ou redimensionnés. Ajuster, changer de photo ou perdre la capture du pointeur termine le glissement. Ces limites préservent le flux de tri. Retirer et Restaurer ne modifient que cet espace en lecture seule, sans changer notes, décisions, collection ni destination Retour. Les volets liés s’arrêtent à leurs propres bords et peuvent perdre leur alignement relatif. Ajuster les recentre et les réaligne. Dans les volets étroits, la source et la récupération ont leur propre ligne pour que Réessayer ne chevauche pas les commandes de zoom. La référence reste remplaçable dans le bandeau de miniatures quand le bouton d’épinglage ne tient pas dans la légende du volet.

### Modifications capturées et inspection

Les aperçus groupés figent les chemins cibles avant Appliquer. Dans une sélection de toute la vue, ils incluent les membres correspondants repliés ou hors écran et excluent les photos désélectionnées. Ils distinguent les observations chargées des valeurs inconnues ; un périmètre trop grand est refusé au lieu d’être tronqué. Une sélection ultérieure ne peut pas rediriger une modification acceptée vers d’autres photos. Les requêtes sont enregistrées par blocs de taille limitée, et non dans une transaction unique couvrant toute la sélection.

La notation permet d’attribuer ou d’effacer des étoiles. Les tags manuels proposent Ajouter, Retirer, Remplacer et Effacer ; les autres champs et les tags IA restent inchangés. Remplacer/Effacer ne peut pas être relancé aveuglément après une réponse incertaine : rechargez et inspectez d’abord le résultat. Un changement d’accès ou de compte arrête l’envoi de nouveaux blocs. Le démarrage d’une navigation arrête aussi les nouveaux blocs de tags manuels. Une requête déjà envoyée peut encore se terminer.

L’inspection concerne la photo affichée, indépendamment du lot sélectionné. Les évaluations IA, les étoiles personnelles, Conserver/Rejeter et la meilleure photo suggérée d’un groupe sont distincts. Une mesure absente est indiquée comme Indisponible ; zéro est une mesure valide. Les libellés de rendu indiquent l’image décodée et ses dimensions, avec les états de chargement, d’échec et de nouvel essai. Le grossissement et la loupe inspectent les pixels affichés, pas les données RAW du capteur. La provenance de l’histogramme distingue les rendus enregistrés des estimations de miniatures. Les cadrages de visages/sujets enregistrés peuvent aider l’inspection manuelle ; si la correspondance est indisponible ou ambiguë, le cadrage manuel reste possible. Lier les mouvements n’aligne pas les sujets.

Dans **Menu utilisateur → Affichage**, désactivez **Afficher les informations sur la source de l’image** pour masquer le nom de la source et les dimensions en pixels sur la page photo. Le zoom et l’ajustement restent accessibles dans des commandes flottantes en bas à droite, sans ligne séparée sous l’image. Les états de chargement, les erreurs et la possibilité de réessayer restent visibles. Cette préférence est activée par défaut et enregistrée dans ce navigateur.

Sur la page d’une photo ouverte, le panneau d’inspection commence par les commandes de révision, sans titre ni filet au-dessus : Conserver/Indécis/Rejeter, puis les étoiles de note avec le bouton favori sur la même ligne. Les trois segments de décision sont libellés et indiquent l’état actuel. Sous l’image, **−**, **Ajuster** et **+** commandent le zoom ; Ajuster termine aussi un déplacement en cours. Précédent/Suivant parcourt la collection actuelle de la galerie et charge une autre page si nécessaire, y compris depuis la couverture d’une pile. Sur téléphone, le nom du fichier peut revenir à la ligne et les réglages des cadres de visages sont dans **Plus**.

Les flèches et la position dans la collection restent disponibles sur chaque membre de pile, à la position de sa couverture chargée. `←`/`→` parcourent la pile, puis la collection à ses extrémités. Lorsque la galerie affiche une seule image d’une rafale, d’un bracketing, d’un panorama ou d’un groupe de doublons, les mêmes touches parcourent les images du groupe dans l’ordre de sa bande, puis la collection ; une image que la galerie masque garde la position de collection de celle qu’elle affiche. Lorsque la galerie liste plusieurs images du groupe, ou que la photo est dans une pile, l’ordre de la collection s’applique à la place. Sur grand écran (1024 px et plus), `↑`/`↓` sautent l’ensemble et passent à la photo précédente ou suivante de la collection ou de la chronologie. Le panneau Détails de la photo est organisé comme celui de la galerie : les commandes de révision, la ligne de date et les champs de description, puis les onglets EXIF, Qualité, Composition, Technique et Histogramme ; l’état Prêt reste accessible aux lecteurs d’écran sans texte visuel supplémentaire.

Lorsqu’une image de comparaison est agrandie, une miniature montre la photo entière et un cadre rouge délimite la zone visible. Le cadre suit le déplacement et le zoom, y compris dans les volets liés, et disparaît en vue ajustée.

L’indicateur de position sur l’image identifie la collection. Les sections repliables affichent des chevrons qui tournent à l’ouverture. Les commandes de révision restent en premier et, sur grand écran, restent fixées en haut pendant le défilement du panneau. La date de prise de vue et la catégorie partagent une ligne ; la ligne suivante affiche toujours les réglages de prise de vue : boîtier, focale, ouverture, vitesse d’obturation et ISO. Viennent ensuite la légende, les mots-clés, la localisation et les personnes, puis les onglets de métriques et l’ensemble, dont la bande affiche cinq vignettes par rangée à la largeur du panneau. En mode édition, une légende, un mot-clé ou une localisation manquants deviennent une action compacte **Légende**, **Mot-clé** ou **Localisation** plutôt qu’un champ vide ; **Mot-clé** ouvre le champ de saisie, qu’Échap referme. Les vues en lecture seule omettent les champs vides. **Sources des métadonnées** et **Fichiers associés** ferment le panneau sous forme d’accordéon qui n’ouvre qu’une section à la fois. Sources des métadonnées présente Champ, Valeur et Source dans un tableau ; une source commune à tous les champs est indiquée une seule fois en dessous. Fichiers associés liste les fichiers RAW, JPEG et sidecar placés à côté de la photo ; la photo elle-même n’y figure que si son propre fichier est absent, est un lien ou est illisible. La section n’apparaît que s’il y a un fichier à lister, un groupe RAW/JPEG, un avis ou une lecture en échec ; la section inclut directement le regroupement Photo RAW/JPEG, sans section imbriquée. L’aide est une icône ? placée à côté de ce qu’elle explique : sources des images et grossissement à côté de la barre sous l’image, aide des métadonnées et des fichiers associés à côté de leur contenu, aide des mesures sur la ligne du score IA. Les commandes d’édition et d’étiquettes offrent des cibles d’au moins 44 pixels sur les écrans étroits et avec un pointeur grossier, tout en restant compactes sur ordinateur.

Sur téléphone, le nom du fichier occupe sa propre ligne pleine largeur, sur deux lignes au maximum. Les noms très longs gardent leur début et leur fin distinctive. L’indicateur étroit conserve le type d’image visible ; les dimensions qui ne tiennent pas restent accessibles aux lecteurs d’écran. Les textes de chargement et d’erreur restent visibles. Favori, zoom et icônes d’en-tête offrent des cibles d’au moins 44 pixels avec un pointeur grossier. En dessous de 1024 px de large, le bouton **Plein écran** en haut à gauche de la photo l’affiche dans toute la fenêtre : pincez pour zoomer, faites glisser pour vous déplacer et touchez deux fois pour les pixels réels, sans que la page défile. Le même bouton ou **Échap** la referme.

La page d’une photo zoome jusqu’à 400 % des pixels réels de la photo (au moins 5× la taille ajustée). Le bouton **1:1** à côté d’**Ajuster**, un double-clic ou `Z` affiche les pixels réels, un pixel de l’image pour un pixel de l’écran, et le bouton reste allumé tant qu’ils sont affichés, sauf à la vue ajustée ; un double-clic zoome à l’endroit visé, et un second double-clic ou `Z` revient à la vue ajustée. La molette et le pincement zooment autour du curseur ou de vos doigts. Dans une direction où la photo est plus petite que le panneau, elle reste centrée jusqu’à être assez grande pour atteindre ce point. Une photo que la vue ajustée montre déjà en taille réelle passe à 2×. Vous pouvez changer la touche dans **Personnaliser les raccourcis**.

Focalisez l’image : +/− zoome, les flèches déplacent l’image agrandie et Début l’ajuste. À la taille ajustée, la page montre un rendu jusqu’à 1920 px ; l’image en taille réelle se charge au zoom, ou tout de suite sur un écran qui peut afficher plus de pixels et pour un GIF, WebP ou AVIF, qui peut être animé. Sur un écran HDR, l’image en taille réelle d’un JPEG remplace le rendu dès qu’elle est chargée. À la taille ajustée, les flèches reprennent la navigation ; Tab quitte l’image. Un seul nom d’image est annoncé lors des changements de rendu. Les miniatures de pile marquent le membre actif et utilisent le nom du fichier, sans chemin serveur. La collection n’a qu’un arrêt Tab ; `↑`/`↓`, Début et Fin ouvrent la photo atteinte. Sur téléphone, le début et la fin distinctive des noms longs restent visibles. Les commandes de révision viennent en premier ; la date de prise de vue et la catégorie les suivent, avec une mention explicite de date manquante. **Analyse** dans l’en-tête et **Pourquoi ce score ?** sur la ligne du score IA ouvrent tous deux l’explication du score. Les étiquettes longues passent à la ligne. Les petits indicateurs gardent le type d’image ; les dimensions masquées restent accessibles aux lecteurs d’écran.

Quand un RAW du même nom se trouve à côté d’une photo d’un autre format (JPEG, HEIF, TIFF, PNG, etc.), un sélecteur dans le coin supérieur droit de l’image (**JPG | RAW**, le format propre de la photo en premier) affiche l’un ou l’autre fichier. Le RAW a l’apparence que Facet donne à tout RAW : l’aperçu pleine taille de l’appareil quand le fichier en contient un, sinon une conversion, selon les réglages de [Décodage RAW](CONFIGURATION.md#décodage-raw). Chaque photo s’ouvre sur son propre fichier. En vue agrandie, le sélecteur garde la même partie de l’image à l’écran (une photo recadrée ensuite dans un éditeur peut se décaler), et la limite de zoom et **1:1** suivent les pixels du fichier affiché. Les cadres des visages et des objets, ainsi que les annotations d’un plugin, se masquent sur un RAW cadré différemment de la photo, par exemple après un recadrage dans l’appareil. Le menu **Télécharger** de la page de la photo propose aussi le fichier RAW. Avec plusieurs comptes, le RAW n’est proposé que s’il est lui-même une photo de la bibliothèque que le compte peut voir.

L’inspection agrandie réserve les gestes tactiles au déplacement de l’image ; Ajuster rétablit le défilement de la page. Les limites suivent l’image ajustée dans chaque direction pour atteindre tous les bords à fort grossissement et rester dans les limites au dézoom. Les légendes et noms longs passent à la ligne dans le panneau.

### Garder le top N%

Le contrôle **Garder le top %** de la barre d'outils (mode édition) trie toute la vue filtrée en une étape. Définissez un pourcentage. Facet classe la vue selon le **tri courant** (agrégat, My Taste, Coups de cœur, netteté…), garde la part supérieure et **sélectionne le reste**. Rejetez-les depuis la barre d'actions, après avoir désélectionné celles que vous voulez épargner.

- Rien n'est déplacé ni supprimé ; cela ne fait que remplir la sélection. Les rejets entraînent toujours My Taste.
- La sélection est plafonnée à 5000 photos. Sur une vue plus grande, restreignez le filtre (album, date, personne…).
- Avec les valeurs par défaut `hide_brackets` / `hide_panoramas`, un bracketing ou un panorama compte pour **une** photo.

### Retouches IA

Un outil d'IA peut ajouter à la bibliothèque une copie retouchée d'une photo avec l'outil d'assistant `import_ai_edit` (voir [Agents IA](AGENTS.md)). L'assistant envoie l'image elle-même, et Facet écrit sa propre copie à côté de l'original sous le nom `{name}_{suffix}_{revision}{ext}`, par exemple `IMG_3533_agy_1.JPG`, puis l'analyse seule. Pendant un import, Facet ne supprime ni n'écrase jamais de fichier.

- La galerie marque une retouche d'un ✨ **IA** en haut de sa vignette. ✨ est réservé à ce qu'une IA a produit ou choisi.
- Une retouche rejoint toujours la rafale de son original : l'import l'y place et chaque scan suivant l'y garde, quelle que soit son heure de prise de vue. « Meilleure de la rafale » montre la mieux notée, la retouche ou l'original, sauf si la détection des doublons la masque, si vous avez gardé ou rejeté l'une des deux ou si vous avez déjà trié la rafale.
- Sur la page de la photo, la bande de la rafale montre d'abord les vues que la galerie garde, puis les retouches IA, marquées ✨ **IA**, et enfin les clignements qu'elle masque, marqués **CLIN**.

### Photos faites à partir d'autres

Un module qui fusionne des photos, comme [facet-merge](ADDONS.md#facet-merge), indique à Facet celles qu'il a utilisées. La page de la nouvelle photo montre alors **Créée à partir de N photos**, et la page de chacune de celles-ci **A servi à créer N photos**. Cliquez sur une image pour l'ouvrir.

- Une telle photo reste seule : Facet ne la masque pas comme doublon des photos dont elle est issue et ne la met pas dans leur rafale, leur bracketing ou leur panorama, et le **Tri** ne la propose jamais comme choix face à elles. Si elle était déjà dans un de leurs groupes quand le module la relie, elle en sort aussitôt, sauf d'un bracketing ou d'un panorama où vous l'avez mise vous-même.
- Facet analyse la nouvelle photo tout de suite si vous pouvez lancer des analyses depuis la visionneuse (`viewer.features.show_scan_button`), sinon à la prochaine analyse.
- Facet lui-même ne fusionne rien.

### Ouvrir une photo dans un module

**Ouvrir dans…** confie une photo à un [module](ADDONS.md) qui a sa propre page, par exemple pour la fusionner. Vous le trouvez sur la page de la photo, dans le menu contextuel d'une photo de la galerie, et sur les bracketings et panoramas du **Tri**. La page s'ouvre dans un nouvel onglet avec le chemin de la photo (pour une série, celui d'une de ses photos) et la langue de Facet.

- Il apparaît dès qu'un module installé indique une page, et seulement là où la page **Modules complémentaires** du menu utilisateur s'ouvre aussi pour vous.
- Un module dont la page est sur `localhost` ne s'ouvre que dans un navigateur de l'ordinateur qui l'exécute.
- Facet ne démarre aucun module : si la page ne se charge pas, démarrez d'abord le module.

### Liste épinglée par l'assistant

Quand un assistant connecté via [Agents IA (MCP)](AGENTS.md) vous montre une liste exacte de photos, la galerie l'affiche dans l'ordre de l'assistant. Une ligne d'état indique combien de photos ont été choisies ; **Revenir à la vue habituelle** rétablit vos filtres.

- Tant que la liste est affichée, la barre de filtres, les puces de tags, les avatars de personnes, **Similaires** et les actions liées au filtre (comme **Garder le top N%**) sont masqués. Changer d'album remplace quand même la liste.
- Afficher une liste efface votre sélection et le panneau latéral.
- Les écritures de l'assistant apparaissent sans rechargement : les cartes modifiées se rafraîchissent et les photos supprimées quittent la liste. Une photo que `cull_apply` a déplacée ou mise à la corbeille reste. Une seule notification « L'assistant a modifié N photos » apparaît par rafale de changements. Voir [Mises à jour en direct](AGENTS.md#mises-à-jour-en-direct).

**Pastille Assistant actif.** Pendant qu'un assistant travaille dans votre onglet, une pastille **Assistant actif** s'affiche dans l'en-tête pendant quelques secondes après chaque écriture ou commande. Cliquez dessus pour ouvrir **Activité de l'assistant** : les 50 dernières actions de cette session (perdues au rechargement), avec l'outil, le nombre de photos et l'heure. Les actions qui désignaient des photos ont **Afficher les photos**. Quand l'assistant le demande, l'onglet lui indique sur quelle photo se trouve votre curseur (`focused`) et ce que vous avez fait depuis son dernier coup d'œil (`user_activity`). Rien n'est envoyé sans sollicitation. Voir [Contrôler votre onglet ouvert](AGENTS.md#piloter-votre-onglet-ouvert).

**Bouton des assistants.** Le bouton robot de l'en-tête (sur un téléphone, une ligne du menu utilisateur) laisse les assistants utiliser votre compte ou les arrête tous d'une seule pression. Se déconnecter les arrête aussi. Voir [Activer et couper l'accès](AGENTS.md#activer-et-couper-laccès).

### Trier vers un dossier

**Trier vers un dossier…** dans la barre d'actions groupées (mode édition) copie les gardées, ou déplace/met à la corbeille les rejetées, vers un dossier cible. La corbeille est celle du système, jamais une suppression définitive, et exige `viewer.cull.allow_trash`.

- **Chaque exécution commence en simulation.** Vous voyez un aperçu avant que quoi que ce soit soit écrit ; déplacer/mettre à la corbeille ne s'exécutent qu'avec un `dry_run=false` explicite.
- L’aperçu présente une vignette par photo, la prise de vue la plus récente d’abord, 24 par page : miniature, nom de fichier, date de prise de vue, score IA, catégorie, taille et nombre de fichiers associés. Au-dessus des vignettes figurent le nombre de photos, le nombre de fichiers et leur taille totale. Cliquez sur une photo pour l’agrandir à côté de ses détails et de chaque fichier concerné par l’action ; les boutons fléchés ou les touches ←/→ font défiler les photos. Pour un déplacement ou une mise à la corbeille, **Annuler le rejet**, sur une vignette ou dans la vue agrandie, remet la photo en Indécise et actualise l’aperçu sans elle ; **Rejeter à nouveau** dans le message qui suit l’annule. Changer une option exige un nouvel aperçu. La confirmation de la corbeille indique le nombre de fichiers, fichiers associés activés compris.
- **Les photos déjà absentes du disque** sont comptées dans un encadré à part. **Marquer comme disparues** les masque de la galerie et des aperçus suivants ; leurs décisions continuent d’entraîner My Taste. Une photo est marquée quand le dossier de bibliothèque dont elle fait partie (son dossier de scan) est présent et non vide, même si vous avez vidé ou supprimé son propre sous-dossier ; une photo sur un disque débranché n’est pas touchée.
- **Les photos mises à la corbeille ou déplacées restent dans la bibliothèque.** Leurs lignes et leurs décisions sont gardées pour My Taste, et chaque carte affiche **À la corbeille**, **Déplacée** ou **Disparue**. La galerie, les albums intelligents et la chambre noire les excluent ; la ligne **Fichiers** de la fenêtre Revue les affiche à nouveau (Sur le disque, Plus sur le disque, Toutes ; « Plus sur le disque » et « Toutes » incluent les photos rejetées). Un scan qui retrouve le fichier, ou la [réassociation](RELINK.md) d’un fichier déplacé, retire la marque. Les compteurs de la barre latérale, les dossiers, la chronologie, la carte, les souvenirs, la recherche et les statistiques les écartent aussi, pour que leurs chiffres correspondent à la galerie. Pour une photo logique RAW/JPEG, les vues Sur disque et Disparues du disque utilisent chacune un fichier correspondant s’il existe. Le fichier principal choisi reste le même.
- **Le serveur choisit les fichiers d'après l'état propre de chaque photo.** Copier n'agit que sur les gardées, déplacer/corbeille que sur les rejetées. Tout le reste est signalé comme `excluded_by_state`. Le client ne peut pas fournir une liste de fichiers à supprimer.
- **Les compagnons sont optionnels.** Rejeter un JPEG n'emporte pas son RAW, sauf si vous cochez **Inclure le RAW et les fichiers annexes associés** (`include_companions`).
- **La protection des fichiers compagnons s’applique aussi à Supprimer.** Si cette option est activée, l’aperçu et l’exécution refusent toute la demande avant modification lorsqu’un compagnon appartient à une photo indexée masquée ou que l’inventaire est indisponible, contient des liens ou est ambigu. Vérifiez les fichiers ou désactivez les compagnons pour agir uniquement sur les photos sélectionnées.
- Sous macOS et Windows, les fichiers RAW compagnons gardent leurs noms sur disque, y compris les extensions en majuscules ; sous Windows, les sidecars `.xmp` aussi.

**Disponibilité de la corbeille pour les rejetées.** L'option « Mettre les rejetées à la corbeille » n'apparaît que lorsque `viewer.cull.allow_trash` est activé *et* que le paquet `send2trash` est installé (`/api/config` indique `cull.trash_available: true`). Sinon la boîte de dialogue en donne la raison : « le paquet `send2trash` n'est pas installé » ou « un administrateur a désactivé la mise à la corbeille ».

**Séries multi-images.** Avec les valeurs par défaut `hide_brackets` / `hide_panoramas`, la sélection ne contient que l'exposition de référence d'un bracketing ou la vue centrale d'un panorama. Par défaut, trier une série agit donc sur **un seul** fichier. Deux cases optionnelles élargissent la portée :

- **Inclure le RAW et les fichiers annexes associés** (`include_companions`) ajoute le RAW de la même vue et ses fichiers sidecar : `.xmp`, `.acr` d'Adobe (Camera Raw et Lightroom : masques et retouches par IA) et `.dtdata` de darktable (masques raster), y compris ceux qui portent le nom du RAW (`shot.raf.xmp`), et le `shot.jpg.facet.xmp` propre à Facet.
- **Inclure les vues de la série** (`include_sequence_siblings`) ajoute les autres vues de la série, mais seulement celles dont l'état garder/rejeter correspond à l'action. Les vues gardées ne sont jamais mises à la corbeille parce qu'une voisine a été rejetée. Une vue que vous avez désélectionnée n'est jamais réintégrée.
- L'aperçu indique toujours combien de vues voisines existent (`sequence_siblings`). `matched` distingue « rien n'était éligible » d'un résultat vide.
- Déplacer ou mettre à la corbeille la tête d'une série promeut une voisine survivante, de sorte que la série reste visible. Il en va de même pour la tête d'une rafale (par exemple une retouche IA qui menait sa rafale) : la meilleure vue restante devient la tête.
- Pour choisir un sous-ensemble exact d'une série, ouvrez-la d'abord avec l'action « ouvrir cette série dans la galerie » du détail de la photo. Cette vue montre chaque image que les options de masquage laissent passer (les clignements et les images rejetées sont masqués par défaut) ; sa barre indique combien sont masquées et pourquoi, et « Tout afficher » les fait revenir jusqu'à ce que vous quittiez la série, pour cette vue seulement (les préférences d'affichage enregistrées ne changent pas). L'en-tête de série du détail de la photo compte les clignements et marque chacun.

Un tri limité par un filtre suit les mêmes règles de filtre que la galerie, Type de photo compris. Une vue de plus de 10 000 photos est refusée plutôt que tronquée, même pour une simulation : restreignez-la (album, date, personne…) et réessayez. Détails : [API.md](../API.md).

**Où vous pouvez écrire.** Sans `viewer.export.allowed_target_dirs`, Facet n'écrit que dans vos répertoires de scan. Un sous-dossier de l'arborescence de photos (par ex. `_rejected`) fonctionne sans configuration. Pour un dossier ailleurs, ajoutez-le à `viewer.export.allowed_target_dirs`. Voir [Configuration — Destinations d'export et de tri](CONFIGURATION.md#destinations-dexport-et-de-tri). Dans Docker/Podman, les chemins se résolvent **à l'intérieur du conteneur** — voir [Déploiement — Sémantique des chemins dans les conteneurs](DEPLOYMENT.md#sémantique-des-chemins-en-conteneur).

**« Accès refusé » sur chaque action.** C'est un refus volontaire : le dossier cible n'est pas autorisé, ou votre session d'édition a expiré. Vérifiez le champ `detail` de la requête en échec dans l'onglet Réseau du navigateur. Un vrai problème de système de fichiers a un autre aspect : succès partiel avec un compteur `errors` non nul, et l'erreur de l'OS dans le journal du serveur.

### Supprimer

**Supprimer** dans le détail de la photo et sur la barre de sélection envoie les fichiers directement à la corbeille du système (récupérable, via `send2trash`). C'est distinct de Trier vers un dossier et de la chambre noire `/culling`. Cela utilise le même indicateur `viewer.cull.allow_trash`.

- **L'entrée de la bibliothèque disparaît aussitôt.** Contrairement à Trier vers un dossier, la ligne de la photo est supprimée dès que son fichier est mis à la corbeille ; pas besoin de `--cleanup-missing-photos`. Un RAW compagnon entraîné qui avait été analysé comme photo à part entière disparaît aussi.
- **Sélection explicite uniquement.** Jusqu'à 10000 chemins ; « tout sélectionner dans la vue » est désactivé.
- **Portée.** Par défaut, uniquement le fichier nommé. **Inclure le RAW et les fichiers annexes associés** (`include_companions`) et **Inclure les vues de la série** (`include_sequence_siblings`) l'élargissent, comme dans Trier vers un dossier. Les deux sont désactivés par défaut.
- **Les expositions de référence des bracketings sont protégées.** La vue de référence d'un bracketing (`sequence_ev_offset = 0`) est refusée (`refused_bracket_lead`) sauf si vous incluez les voisines ; tout le bracketing part alors ensemble. La tête d'un panorama supprimé promeut une voisine survivante.
- **Résultats partiels.** Chaque chemin est rapporté séparément. Une tête de bracketing refusée n'arrête pas le reste. Un fichier dont la mise à la corbeille a échoué (`errors`) conserve sa ligne.
- **Fichiers déjà absents du disque.** **Supprimer aussi les entrées de la bibliothèque dont le fichier est déjà absent du disque** (activé par défaut) supprime aussi ces lignes, rapportées comme `removed_missing`. Décoché, elles reviennent dans `skipped` et leurs lignes sont conservées. Un chemin hors des répertoires de scan, ou dans un dossier absent ou vide (un volume hors ligne), reste toujours dans `skipped`. Utilisez `--cleanup-missing-photos` pour masquer toutes les photos manquantes de la bibliothèque, ou ajoutez `--purge` pour supprimer leurs lignes.

Champs de réponse et codes de statut : [API.md](../API.md).

### Options d'affichage

- **Mode de disposition** — **Grille** (cartes uniformes), **Mosaïque** (rangées respectant les proportions) ou **Liste** (lignes de métadonnées), à toutes les largeurs d’écran.
- **Taille des vignettes** — curseur de hauteur des cartes/rangées (120–400 px, enregistré dans localStorage) ; les vignettes changent de taille pendant que vous le déplacez
- **Masquer détails** — masque les métadonnées sur les cartes (mode grille uniquement)
- **Forme des vignettes** — recadrage carré (par défaut) ou ratio d'origine de la photo pour les vignettes sans détails ; grisée tant que le mode mosaïque est actif, qui conserve déjà le ratio, ou que les détails sont affichés.
- **Infobulle** — comment les détails d'une photo s'affichent : **Panneau latéral** (par défaut), **Survol**, **Clic** ou **Désactivée**.
  - Le panneau latéral montre tous les détails à côté des photos, disposés comme le détail de la photo. Dans **Activation du panneau**, choisissez **Survol**, **Clic** ou **Survol ou clic** (par défaut). Choisissez une option avec clic pour les écrans tactiles ; le clic ne s'applique qu'en mode de sélection, en dehors un appui ouvre la photo. Le panneau s'ouvre sur la première photo que vous survolez, sur laquelle vous cliquez ou vers laquelle vous déplacez le curseur clavier ; jusque-là, la grille garde toute sa largeur. Il garde la dernière photo quand le curseur quitte la grille.
  - En mode de sélection, cliquer sur une photo maintient le panneau sur elle jusqu'à ce que vous appuyiez sur **Désélectionner** (ce qui désélectionne aussi la photo et ferme le panneau). **Échap** fait la même chose et efface la sélection. Quand sa photo quitte les résultats (un nouveau tri ou un filtre), le panneau reste ouvert, vide jusqu'à la photo suivante. Hors du mode de sélection, un clic ouvre la photo et ne déplace pas le panneau.
  - Un bouton-icône **Pourquoi ce score ?** à la fin de la ligne du score IA du panneau ouvre l'explication du score (la boîte de dialogue de critique) pour la photo que le panneau maintient.
  - Le panneau exige une fenêtre d'au moins 1280 px de large. Avec une souris ou un pavé tactile, les détails et les filtres y sont deux panneaux : ouvrir ou fermer l'un ne change rien à l'autre. Faites glisser le bord intérieur d'un panneau, ou donnez-lui le focus et utilisez Gauche/Droite, Début et Fin, pour le redimensionner. Un double-clic dessus rétablit la largeur par défaut. Le navigateur retient la largeur ; une petite fenêtre rétrécit les panneaux pour laisser leur place aux photos. Sur un appareil tactile, les deux partagent un seul tiroir à droite, et ouvrir les filtres masque les détails. Là où le panneau ne peut pas se docker, un réglage **Panneau latéral** enregistré affiche les détails dans la bulle flottante, et **Échap** la ferme.
  - **Survol** et **Clic** affichent une courte bulle : catégorie, agrégat et rang, esthétique, composition, netteté, exposition et les réglages de prise de vue. Les longues listes de mots-clés ou de personnes passent à la ligne dans la bulle. La bulle **Clic** n'apparaît qu'en mode de sélection ; sur téléphone, où les infobulles sont désactivées pendant la sélection, elle est indisponible, utilisez donc Survol ou Panneau.
  - En dessous de 768px, **Survol** est désactivé sauf s’il est déjà sélectionné ; redimensionner la fenêtre conserve le déclencheur enregistré. Sur les appareils tactiles, **Survol** est aussi désactivé, ici comme dans **Activation du panneau**, car un appui ne peut pas survoler. Dans **Activation du panneau**, la partie clic de **Clic** et **Survol ou clic** ne s'applique qu'en mode de sélection.
- **Position des filtres / Position des détails de la photo** — le côté de la fenêtre où s'ouvre chaque panneau : **À droite** (par défaut) ou **À gauche**. Si les deux sont du même côté, les filtres sont au bord de la fenêtre et les détails à côté des photos. À gauche, les détails gardent leur place tant que `I` ne les ferme pas, pour que les photos ne bougent jamais sous le pointeur : elle est vide avant la première photo et montre encore la dernière après **Désélectionner** ou **Échap**. Fermés avec `I`, ils reviennent avec `I`, avec un autre choix de côté ou d'**Infobulle**, après un rechargement ou après la visite d'une autre page du menu principal. Proposé là où ce sont deux panneaux séparés, et pour les détails seulement quand **Infobulle** est sur **Panneau latéral** ; enregistré par navigateur.
- **Personnaliser les boutons des cartes** — réordonnez et affichez/masquez les boutons de la ligne qui apparaît au survol d'une carte. Neuf actions sont disponibles : trouver des similaires, pourquoi ce score, écrire les métadonnées, assigner un visage, ouvrir le groupe de doublons, le groupe de rafale, la série bracketing/panorama ou la pile de photos, et ouvrir la page de la photo. Les boutons de groupe n'apparaissent que sur les photos d'un tel groupe. Les boutons de groupe de doublons et de pile de photos sont activés par défaut ; les autres sont optionnels. Enregistré par navigateur.
- **Masquer clignements** — masque les photos avec clignements détectés
- **Clignements uniquement / Doublons uniquement** — n'affiche que les photos avec clignement, ou tous les membres de chaque groupe de doublons. Les bascules de masquage sont suspendues pour cette vue.
- **Rejetés uniquement** — liste uniquement vos photos rejetées. Traitez-les avec tout sélectionner et **Trier vers un dossier**, ou avec **Tout mettre à la corbeille (corbeille du système)** dans Tri sélectif. Les deux plafonnent la portée du filtre à 10 000 photos ; restreignez par date ou album pour en traiter davantage, et désactivez les filtres qui masquent des groupes pour inclure chaque vue rejetée. Désactivé tant qu'une décision de tri est sélectionnée.
- **Meilleure de la rafale** — n'affiche que la photo la mieux notée de chaque rafale, ou celles que vous avez gardées en la triant. Quand la photo affichée est rejetée, une autre de la rafale ou des doublons prend sa place, sauf si toutes sont rejetées : aussitôt lors du tri, sinon à la prochaine détection des rafales ou des doublons. Avec des comptes utilisateur, une photo que quelqu'un a gardée conserve cette place même si vous la rejetez (votre galerie peut alors n'en montrer aucune du groupe), et cette détection ne tient pas compte des rejets. Si la photo la mieux notée est un doublon masqué, la copie visible prend sa place quand elle est dans la même rafale. L'exposition de référence d'un bracketing et la vue centrale d'un panorama restent aussi visibles, de même avec **Masquer doublons**.
- **Meilleure du bracketing** — n'affiche que l'exposition de référence de chaque bracketing. **Activé par défaut.** Indépendant de Meilleure de la rafale, car la tête de rafale d'un bracketing n'est pas toujours son exposition de référence.
- **Meilleure du panorama** — n'affiche que la vue centrale de chaque panorama ou panorama HDR. **Activé par défaut.**
- **Défilement infini** — les photos se chargent au fil du défilement
- **Défilement rapide (virtualisé)** — ne rend que les rangées proches de la fenêtre, ce qui garde un défilement profond rapide. Activé par défaut. Désactivez-le dans la fenêtre **Affichage** si vous rencontrez des problèmes de mise en page. Le mode grille avec détails affichés se rend toujours en entier. Enregistré dans localStorage (`facet_virtual_scroll`).

### Photos similaires

Cliquez sur **Similaires** sur une photo et choisissez un mode :

- **Visuel** (par défaut) — similarité pHash (30 %) + similarité CLIP/SigLIP (70 %). Quand deux photos ne partagent qu'un des deux signaux, il compte à plein poids ; les photos qui n'en partagent aucun ne sont jamais listées. Toutes les correspondances au-dessus du seuil sont renvoyées, page par page. Si la photo n'a aucun des deux signaux, réanalysez-la avec `--force` (un simple `python facet.py <dir>` ignore les fichiers déjà traités).
- **Couleur** — intersection d'histogrammes (70 %) + distance de saturation (10 %) + distance de luminance (10 %) + bonus monochrome (10 %). Préfiltre par indicateur monochrome et plage de saturation.
- **Personne** — photos avec la ou les mêmes personnes, par `person_id` quand disponible, sinon par similarité des embeddings de visage.

Le **curseur de seuil de similarité** (0–90 %) règle la rigueur de la correspondance (pas en mode personne). Les résultats défilent à l'infini.

### Puces de filtre

Les filtres actifs apparaissent comme des puces amovibles avec compteurs en haut de la galerie.

### Tags manuels

Les tags manuels sont des tags que vous saisissez vous-même, conservés à côté des tags IA. Ils sont stockés à part (`photo_manual_tags`, et non la colonne `tags` de la photo), si bien que les rescans et ré-étiquetages ne les effacent jamais.

- **Où ils s'affichent.** Le détail de la photo distingue les tags manuels des tags IA. Les cartes avec détails et les infobulles incluent les deux dans la navigation par tags, sans doublons.
- **Qui peut les modifier.** Les utilisateurs en mode édition. Sur une installation sans `viewer.edition_password`, ils sont en lecture seule. Les tags IA ne peuvent pas être retirés.
- **Modification groupée.** Sélectionnez des photos et utilisez **Modifier les mots-clés** (**Actions → Modifier les métadonnées** dans la barre de sélection, feuille Actions mobile ou menu contextuel). Ajouter/Retirer change un tag ; Remplacer attend un tag par ligne ; Effacer retire tous les tags manuels. L’aperçu montre les cibles capturées et les valeurs différentes connues avant Appliquer, y compris pour les sélections de toute la vue. Ajouter ignore les photos qui ont déjà 50 tags manuels ; un remplacement invalide est refusé avant toute écriture par cette requête. `count` rapporte les lignes de tags modifiées, pas les photos. Les tags IA sont conservés. Chaque requête est atomique, mais un lot de plusieurs requêtes ne l’est pas ; un résultat incertain de Remplacer/Effacer impose d’inspecter le résultat avant un nouvel essai.
- **Format.** Les tags sont rognés, mis en minuscules et leurs espaces réduits (NFC). 64 caractères max, 50 max par photo. Les tags vides, les virgules et les caractères de contrôle sont refusés. Un tag égal à l'un des tags IA de la photo n'est pas stocké.
- **La recherche et les filtres les voient.** Le filtre de tags, la recherche textuelle, la recherche sémantique (`/api/search`, sauf la portée texte limitée aux légendes), la liste déroulante des tags, les statistiques et les exports sidecar/intégré/Lightroom utilisent tous les tags IA + manuels. La recherche textuelle fait correspondre un tag manuel comme une expression entière.
- **Exceptions.** Les capsules ne comptent que les tags IA. Les tags manuels n'affectent jamais les scores, les catégories ni les moments narratifs.
- **Masqués des liens de partage.** Les visiteurs d'un lien de partage ne les voient jamais. Un album intelligent partagé applique quand même le filtre enregistré du propriétaire.
- **Partagés par tous les utilisateurs.** En mode multi-utilisateurs, tout utilisateur en mode édition peut retirer un tag ajouté par un autre.
- **Non annulables.** [Annuler](#annuler) ne les couvre pas. Un tag retiré peut revenir depuis un sidecar ; voir [Règles de conflit](INTEROP.md#règles-de-conflit).
- **Tags importés.** `--import-sidecars` stocke les mots-clés de sidecar inconnus (ni tags IA, ni noms de personnes) comme tags manuels avec la source `xmp`.
- **Liés au chemin du fichier.** Déplacer ou renommer un fichier lui fait perdre ses tags manuels.

#### Tags d'album

Un tag manuel peut dire **ce que montre la photo** (`bateau`, `coucher de soleil`) ou **comment vos photos sont organisées** : l'événement, une partie de celui-ci, qui l'a prise (`club/foire/ouverture`, `photographer[lee]`). Marquez ceux de la seconde catégorie comme **tags d'album** : Facet les propose alors là où vous cherchez des photos, au lieu de les lister avec le contenu de la photo.

- **Marquage.** Sélectionnez des photos, ouvrez **Modifier les mots-clés**, saisissez le tag, cochez **Tag d'album** et choisissez **Ajouter** ; l'aperçu indique ce qui va changer. **Changer seulement la marque** marque ou démarque un tag sans l'ajouter aux photos sélectionnées : pour annuler une marque, saisissez le tag, décochez la case et choisissez cette option. La marque appartient au tag, pas à la photo : elle s'applique à toute la bibliothèque, pour tous les utilisateurs. Un nom qui est aussi un tag IA ne peut pas être marqué. Le filtre de tags, la recherche, les sidecars et les exports traitent un tag d'album comme n'importe quel tag manuel.
- **Page de la photo.** La liste des tags de la photo, les cartes de la galerie et les infobulles laissent de côté les tags d'album. **Modifier les mots-clés** les liste et les retire toujours.
- **Partie et Photographe.** Dans un album, le panneau **Contenu** de la barre latérale propose deux listes de plus, construites à partir des tags d'album que portent ses photos. **Partie** contient le dernier niveau de chaque tag, par exemple *ouverture (100)*, *stands (400)*, *concert (500)*. **Photographe** contient les noms écrits sous la forme `photographer[<nom>]`. Les deux se combinent : *ouverture* et *lee* affiche les photos de l'ouverture prises par lee. Les nombres suivent les autres filtres, mais pas le choix fait dans l'autre de ces deux listes. Une liste qui n'a qu'une entrée n'est pas affichée, sauf si elle filtre. Ces listes ne s'affichent pas pendant une recherche sémantique.
- **Non enregistrées.** Partie et Photographe sont une vue à l'intérieur de l'album. Elles ne sont pas enregistrées dans les règles d'un album intelligent, et un album s'ouvre sans elles.
- **Liste des tags.** Le filtre **Tag** affiche les tags d'album dans un groupe à part, pour qu'ils ne prennent pas la place des autres tags.
- **Nommage.** `/` sépare les niveaux (`groupe/événement/partie`). Un tag qui a des niveaux plus profonds dans l'album, comme l'événement lui-même, n'est pas proposé comme partie, pas plus qu'un niveau placé sous un photographe (`photographer[kim]/téléphone`).
- **Renommage.** Un tag d'album renommé dans le gestionnaire de mots-clés reste un tag d'album. Fusionné dans un nom qui existe déjà, il prend le type de ce nom.

## Panoramas et bracketings d'exposition

Les vues d'un panorama sont destinées à être assemblées et celles d'un bracketing à être fusionnées ; ce ne sont pas des prises concurrentes. La seule détection de rafales les regrouperait et n'en laisserait qu'une visible, donc Facet détecte ces séries séparément.

**Dans la galerie.** `Meilleure du bracketing` et `Meilleure du panorama` (tous deux activés par défaut) montrent une vue par série : l'exposition de référence d'un bracketing, la vue centrale d'un panorama. Cette vue porte une petite icône à côté de l'étoile et du cœur : balayage simple, balayage HDR ou bracketing d'exposition. L'icône n'apparaît que tant que la bascule masque le reste de la série.

**Dans le tri.** Le menu de granularité propose `Bracketings d'exposition`, `Panoramas` et `Panoramas HDR` comme flux distincts, jamais fusionnés dans `Tout`. Chaque vue commence gardée, et confirmer une série n'enregistre aucune paire de comparaison, de sorte que le classeur n'est pas entraîné sur la façon dont une série a été prise.

**Corriger une série.** La détection se trompe sur environ 4 % des séries. Les corrections sont persistantes : elles survivent à toute exécution de détection ultérieure. Les deux exigent le mode édition, au moins deux vues, et peuvent être annulées depuis la barre de notification.

- **Faux positif** (pas un panorama, ou simple vs HDR) : utilisez le menu de correction de la barre d'actions du groupe dans le tri.
- **Panorama manqué** : sélectionnez ses vues dans la galerie et choisissez *Actions* → *Marquer comme série* → *Marquer comme un panorama*.

**Marquer un bracketing manqué.** Pour une échelle d'expositions détectée comme une rafale ordinaire :

- Dans la chambre noire, un groupe de rafale simple (aucune vue déjà dans un bracketing ou un panorama) propose *Marquer comme bracket*.
- Dans la barre de sélection de la galerie, ouvrez *Actions* → *Marquer comme série* → *Marquer comme un seul bracket*.
- Les vues doivent former une vraie échelle : au moins 2 vues, chacune avec des données d'exposition (ouverture, vitesse d'obturation, ISO) et une date de prise de vue, et deux vues ne peuvent pas avoir la même valeur d'exposition. Sinon le marquage est refusé avec un message et rien n'est enregistré.
- Marquer des vues qui chevauchent un bracketing déjà marqué l'étend. L'ensemble combiné doit rester une échelle valide.
- Le flux de la chambre noire masque les vues rejetées, donc un marquage dans la chambre noire n'inclut jamais un échelon rejeté.
- Un groupe `bracket` propose à la place *Abandonner la correction*.
- Si une vue marquée disparaît ou perd ses données d'exposition ou de date, toute la série attend que chaque membre soit de nouveau éligible.
- **Le marquage l'emporte sur la détection de panoramas** : un panorama détecté contenant des vues marquées est abandonné à l'exécution suivante.

**Les corrections s'appliquent à la prochaine exécution de détection.** Une correction est enregistrée aussitôt et affichée comme en attente : un badge d'horloge sur la vignette de la galerie, une puce *Correction en attente* dans le tri. La page de tri affiche une bannière avec un bouton **Relancer la détection**. Le filtre *Corrections de panorama* de la barre d'outils (édition uniquement, dans Revue) liste les corrections en attente sur toute la bibliothèque. *Abandonner la correction* en retire une plus tard.

Si une vérification d'état échoue, la page de tri la relance. Après trois échecs consécutifs, ou si le serveur ne peut pas confirmer le résultat de cette exécution, le rappel reste visible. La détection est peut-être encore en cours.

**Le régler.** L'onglet Panoramas sous Comparer contient les seuils calibrés : nombre minimal de vues, balayage minimal, plus grand écart et écart d'exposition HDR. Les enregistrer ne change rien tant que vous ne relancez pas la détection (le bouton est à côté d'Enregistrer). Voir [CONFIGURATION.md](CONFIGURATION.md#détection-de-panoramas).

## Gestion des personnes

> Parcourir les personnes est ouvert à tous les visiteurs ; renommer, fusionner, changer d'avatar et assigner des visages exigent `[Edition]`.

### Filtre par personne

La liste déroulante présente les personnes avec leurs miniatures de visage. Cliquez sur l'une d'elles pour filtrer la galerie.

### Galerie d'une personne

Cliquez sur le nom d'une personne pour voir toutes ses photos sur `/person/<id>`. Sur la page Gérer les personnes, un double-clic sur une carte (nommée, non nommée dans « À nommer », ou ignorée) ouvre la galerie sur les photos de cette personne ; les doubles-clics sur le champ de nom, la case et les boutons leur restent réservés.

**Nommer depuis la galerie.** Quand la galerie est filtrée sur une personne (`?person_id=95`), sa pastille dans la rangée des filtres actifs affiche son visage et son nom, ou **Sans nom**, entouré pour inciter à le nommer (sur téléphone, le visage seul, avec le nom en infobulle) ; son × (**Retirer du filtre**) retire la personne du filtre. Pour les utilisateurs en mode édition, deux boutons précèdent le ×. **Renommer** (le crayon) renomme la personne sur place : le champ de nom affiche « Qui est-ce ? Saisissez ou choisissez un nom » pour une personne sans nom et « Renommer ou fusionner dans… » pour une personne nommée, ses suggestions montrent le visage, le nom et le nombre de photos de chaque personne, et **Enregistrer** ou **Annuler** le ferme (Échap annule aussi). Le nom est toujours enregistré d'abord (`POST /api/persons/{id}/rename`) ; si d'autres groupes le portent déjà (casse et espaces ignorés, qu'ils figurent ou non parmi les suggestions), la pastille propose ensuite la même fusion que la page Gérer les personnes (voir **Renommer** plus bas), et après une fusion la galerie passe à la personne conservée. **Plus** (⋮) ouvre le menu de la personne : **Voir toutes les photos de {name}**, **Trouver d'autres visages de {name}** et **Ignorer** (**Rétablir** pour une personne ignorée). Quand les options de masquage de la galerie cachent certaines photos de la personne, les avis de la galerie en donnent le nombre, réparti entre photos de rafale, de clignement, en double, de bracketing et de panorama, pour que vous les affichiez avant de nommer.

### Page Gérer les personnes

En mode édition, la page a quatre onglets : **Nommées (N)**, **À nommer (N)**, **Examiner les correspondances** et **Non attribués**. Elle s'ouvre sur **Nommées**, sauf si le lien indique un autre onglet. **À nommer** liste les clusters sans nom, chacun avec un champ de nom ; **Nommées** regroupe les personnes nommées, avec les personnes ignorées dans une section repliable **Ignorés** en bas. Les utilisateurs en lecture seule ne voient que la grille des personnes nommées. Les suggestions de nom, ici comme sur la pastille de personne de la galerie et le menu des visages de la photo, montrent le visage, le nom et le nombre de photos de chaque personne. Sur **À nommer**, le menu de tri propose **Nombre de visages** et **Plus récents**. Quand il ne reste personne à nommer, l'onglet affiche « Tout le monde est nommé. Les nouveaux visages à nommer apparaîtront ici. »

**Examiner les correspondances** et **Non attribués** affichent chaque visage sous forme de vignette carrée. Les visages sont regroupés dans un panneau par personne suggérée, avec en tête la photo, le nom et le nombre de visages de cette personne ; sur **Examiner les correspondances**, les visages sans personne suggérée (**Aucune personne suggérée**) viennent en dernier. Cliquez sur une vignette pour la sélectionner ; une vignette sans personne ouvre à la place le sélecteur de personne. Une vignette indique sa similarité avec la personne suggérée, et une icône d'avertissement quand son visage ne peut pas être comparé. Le menu ⋮ de chaque vignette propose **Ouvrir la photo dans un nouvel onglet**, les autres personnes suggérées quand il y en a plusieurs, **Choisir une personne**, **Pas** *nom* et **Ignorer pour le moment**. **Tout sélectionner** dans l'en-tête d'un groupe sélectionne tous les visages de ce groupe. Tant que des visages sont sélectionnés, une barre en bas de l'écran affiche leur nombre, **Effacer** et **Examiner N attributions**, qui ouvre la confirmation. Faire défiler jusqu'à la fin de la liste charge la page suivante ; après un échec de lecture, **Réessayer** reprend à cette page.

Ouvrez-la depuis le bouton de l'en-tête ou `/persons` :

| Action | Comment |
|--------|--------|
| **Fusionner** | Sélectionnez la personne source, cliquez sur la cible, confirmez |
| **Supprimer** | **Supprimer** dans le menu ⋮ de la carte de la personne |
| **Renommer** | **Renommer** dans le menu ⋮ de la carte de la personne modifie le nom sur place. Si d'autres groupes portent déjà ce nom (casse et espaces autour ignorés), une confirmation affiche une vignette par personne (visage, nom, nombre de visages), toutes sélectionnées, et marque la personne conservée : la plus grande des sélectionnées, qui garde son orthographe. Désélectionnez un homonyme, ou annulez, pour le garder à part. Une fusion ne peut pas être annulée |
| **Scinder** | **Scinder** dans le menu ⋮ de la carte de la personne : sélectionnez un sous-ensemble de ses visages et scindez-le en une nouvelle personne |
| **Trouver d'autres visages** | **Trouver d'autres visages** dans le menu ⋮ de la carte d'une personne, ou **Trouver d'autres visages de {name}** dans un menu de personne, liste les visages qui lui ressemblent, les plus proches en premier, comparés au centroïde de la personne (`GET /api/person/{id}/possible_faces`). Sous **Visages à inclure**, trois puces affichent chacune leur nombre : **Hors groupe** et **Groupes sans nom**, activées par défaut, et **Personnes nommées**, désactivée. Un visage qui appartient à une personne nommée porte un badge **de {name}**, et en cocher un affiche un avertissement : l'ajouter le déplace vers cette personne. Au-dessus des visages, **Groupes qui se ressemblent** liste d'autres clusters dont le centroïde ressemble à celui de la personne (ceux sans nom, plus les nommés tant que **Personnes nommées** est activée) ; chacun affiche sa photo, son nom ou **Groupe sans nom**, son nombre de visages et **{percent} % de ressemblance**, avec **Tout fusionner** pour intégrer le groupe entier à cette personne. Fusionner un groupe nommé demande confirmation, et une fusion est irréversible. Chaque visage porte **Forte** (50 % de ressemblance ou plus) ou **Possible**, avec son pourcentage, et **Degré de ressemblance** fixe le seuil : un bouton à barres de signal qui affiche `≥NN%` et ouvre le menu des niveaux, avec cinq niveaux, **Très strict** 60 %, **Strict** 50 %, **Normal** 35 % (par défaut), **Large** 25 % et **Très large** 20 %. Quand aucun visage n'atteint le seuil, la boîte de dialogue affiche « Aucun visage ne ressemble à {name} (le plus proche : N %). » et propose **Essayer Large** ou **Inclure les personnes nommées**. Quand une recherche devrait comparer trop de visages, elle cherche parmi les seuls visages hors groupe ; s'il y en a encore trop, elle demande une **Année** où chercher. **Sélectionner les fortes**, Maj+clic pour une plage et Espace sur un visage ciblé accélèrent la sélection, et le bouton Ajouter affiche combien sont cochés. L'ajout recalcule le centroïde, donc le tour suivant est classé selon ce que vous venez de confirmer ; les visages laissés décochés ne sont plus proposés tant que la boîte de dialogue reste ouverte |
| **Ignorer** | Ignorer un cluster (personnel, inconnus) : **Ignorer** dans le menu ⋮ d'une carte, aussi sur les cartes « À nommer ». Les personnes ignorées quittent la liste, « À nommer », les filtres, les suggestions de fusion et la recherche de visages, et sont listées dans la section repliable **Ignorés** en bas de l'onglet **Nommées**, avec **Rétablir** (`GET /api/persons?hidden_only=true`). Il utilise le même indicateur `is_hidden` qu'avant. Ignorer s'applique aussitôt et affiche pendant 10 secondes une notification avec **Annuler**, ici et dans chaque menu de personne. |

### Visages sur la photo

Dans la vue photo, un cadre apparaît autour de chaque visage détecté quand le pointeur survole la photo, et survoler un visage affiche son nom (cadre rouge : pas encore nommé). Les cadres suivent le zoom et le déplacement, et faire glisser ou double-cliquer sur un visage continue de déplacer la vue ou de zoomer. Le cadre d'un visage sans nom est en plus en pointillés, pour ne pas reposer sur la seule couleur, et chaque cadre a un contour sombre pour rester visible sur tout fond. Sauf si les cadres sont sur **Désactivé**, au clavier, Tab passe d'un visage à l'autre, chacun annoncé par son nom (ou comme visage inconnu), et Entrée ou Espace ouvre son menu. Sur un écran tactile, un appui n'ouvre le menu d'un visage que lorsque les cadres sont affichés (cadres sur **Toujours**, ou, hors **Désactivé**, visage de la personne sur laquelle la galerie est filtrée) ; sinon, toucher la photo ne fait rien au visage. En mode édition, cliquer sur un visage ouvre un menu : **Changer de personne…** (ou **Nommer ce visage…**) pour choisir une personne existante ou saisir un nouveau nom, **Trouver d'autres visages de …** pour cette personne, et **Pas …** pour détacher ce seul visage de cette personne (`POST /api/face/{id}/unassign`) ; ses autres visages sur la photo lui restent attribués. Les visages dont les dimensions enregistrées ne sont pas fiables ne sont pas dessinés. Les cadres viennent de `GET /api/photo/faces`, qui renvoie le `box` de chaque visage normalisé au cadre. Tout visage rattaché à une personne, nommée ou non, propose aussi **Voir toutes les photos de …** (ou **Voir toutes les photos de ce groupe**), qui ouvre la galerie filtrée sur cette personne ; cette action fonctionne aussi en lecture seule. Un bouton de la barre d'outils fait passer les cadres par trois états, mémorisés par navigateur : **Désactivé** (aucun cadre, et les visages ne peuvent être ni cliqués ni atteints au clavier), **Au survol** (par défaut, comme décrit ci-dessus) et **Toujours** (tous les cadres et noms restent affichés). Quand la galerie est filtrée sur une personne, ses visages restent encadrés d'un trait plus épais, sauf si les cadres sont sur **Désactivé**. **Utiliser comme photo de …** fait du visage cliqué la photo de la carte ; une personne qui reçoit des visages sans avoir de photo prend automatiquement le plus fiable. Dans la galerie, chaque personne sélectionnée a une bordure de pastille colorée et des cadres de visage assortis sur les vignettes. **Affichage → Afficher les contours des visages** masque ou rétablit ces cadres sans changer les filtres ; ce choix est mémorisé dans le navigateur. Dans la liste **Personnes** du panneau de droite, cliquer sur l'avatar d'une personne ouvre le même menu que cliquer sur le cadre de ce visage, même quand les cadres sont sur **Désactivé** ; **Voir toutes les photos de …** dans ce menu ouvre la galerie.

Pour une publicité ou une fausse détection, ouvrez le menu du cadre du visage et choisissez **Ignorer cette détection**. Seule cette détection est retirée des cadres, des personnes et de la reconnaissance ; la photo et ses scores restent inchangés. **Annuler** est proposé pendant 10 secondes. La correction persiste lors de l’extraction si l’image originale et le modèle de reconnaissance correspondent. Une image remplacée ou un chemin réassocié sans vérification n’est pas masqué. Ignorer un groupe de personnes reste une action distincte.

La mise à jour d’une base de visualisation contenant des corrections actives exige que les photos originales soient montées ; les correspondances de chemins configurées sont respectées. Si les originaux sont hors ligne, la mise à jour est refusée avant toute modification de la base cible.

### Marquer un visage non détecté

En mode édition, ouvrez une photo et choisissez **Marquer un visage manquant**, même si aucun visage n'a été détecté. Tracez un rectangle (ou saisissez ses coordonnées), choisissez une personne existante ou saisissez un nouveau nom, puis **Enregistrer**. Annuler n'enregistre rien.

Enregistrer, modifier ou supprimer un visage manuel actualise les cadres et les personnes de la photo sans la rouvrir.

- Utilisez le même éditeur pour ajuster, réassigner ou supprimer une marque manuelle.
- Les marques manuelles restent liées à leur personne à travers les rescans et la synchronisation de la visionneuse. Elles n'entraînent pas la reconnaissance et ne changent pas les scores de qualité des visages.
- L'éditeur travaille à partir de l'image originale, de sorte que les photos RAW et pivotées s'alignent. Sans l'original, vous pouvez lister et supprimer des marques, mais pas en tracer.
- Une marque qui ne peut pas être vérifiée s'affiche comme **À vérifier**. Les marques issues des premières versions de prévisualisation exigent une vérification : ouvrez l'original, modifiez et enregistrez la marque.
- Une image remplacée signale ses marques. Une retouche subtile ou un petit recadrage de même taille peut passer inaperçu. Les écritures de métadonnées, remontages de volume et autres hôtes gardent les marques à jour.
- L'éditeur réutilise une image décodée de 128 Mio au plus ; des images plus grandes peuvent nécessiter un nouveau décodage. La limite est fixe.
- Les marques supprimées restent supprimées lors des synchronisations suivantes.
- Les changements vivent dans la base de données de la bibliothèque ; les originaux et les sidecars ne sont pas touchés.

> **Avertissement :** une reconstruction forcée de la base de données de la visionneuse remplace les modifications propres à la visionneuse, marques manuelles comprises, par la base source. Exportez-les ou sauvegardez-les d'abord. La synchronisation incrémentale conserve les marques manuelles et la plupart des autres modifications, mais reprend de la source les personnes (noms, fusions, personnes masquées) et les légendes ([détails](COMMANDS.md#maintenance-de-la-base-de-données)).

L'ancien réglage `viewer.performance.face_cache_size` est ignoré et peut être retiré.

**Objets.** Le même éditeur peut marquer un objet à la place : choisissez **Objet**, tracez le rectangle, saisissez un libellé (par exemple « gâteau d'anniversaire ») et enregistrez. Les objets s'affichent en rectangles bleus légendés sur la photo, la recherche de la galerie les trouve par leur libellé, et les assistants peuvent les lire (`GET /api/photo/objects`, ou le champ `objects` de l'outil `get_photo`) pour savoir quelle zone est visée. Les marques sont toujours tracées par vous, jamais détectées automatiquement : elles indiquent à un assistant où agir, par exemple un rectangle libellé « supprimer » sur l'une des trois bouteilles d'une photo. Un objet n'est jamais un visage : il ne touche ni la détection, ni le regroupement, ni les personnes, ni les scores de visage. Si les calques de visages et d’objets ne se chargent pas, chacun a sur la photo son propre bouton de relance, avec un libellé distinct. Réessayer l’un ne recharge pas l’autre. Le bouton de nouvel essai des visages est masqué lorsque les cadres de visages sont désactivés.

## Annotations de photos

Un plugin peut enregistrer des libellés pour ce que contient une photo, par exemple les étoiles et les planètes trouvées par une résolution astrométrique. Quand la photo ouverte en a, la page photo peut les dessiner par-dessus l'image.

- **Les activer.** Un bouton en forme d'étiquette apparaît dans la barre d'outils de la page photo (dans le menu **Plus** sur un téléphone). Il affiche ou masque les annotations. Ce navigateur retient le choix pour toutes les photos annotées. Les annotations sont masquées au départ.
- **Ce que vous voyez.** Les points reçoivent un petit anneau, les régions un cercle, les figures leurs lignes. Chaque groupe a sa propre couleur de libellé. Le dessin suit le zoom et le déplacement. Pointez un repère, ou touchez-le sur un écran tactile, pour lire son groupe, son score et ses valeurs. Au clavier, Tab atteint un repère ; de là, Gauche et Droite parcourent tous les repères en travers de l'image, Haut et Bas de haut en bas, et Début et Fin vont au premier et au dernier. Les flèches font de nouveau défiler les photos une fois les repères quittés. Quand deux libellés se chevaucheraient, seul celui au score le plus élevé est écrit ; l'autre apparaît quand vous pointez son repère ou que vous l'atteignez avec les flèches. Les annotations créées pour une image d'un autre format ne sont pas dessinées, et le panneau de détails le signale.
- **Filtres.** Tant que les annotations sont affichées, le panneau de détails a un bloc par plugin : une case à cocher par groupe, un curseur pour le score minimal à afficher et un curseur pour chaque valeur proposée par le plugin (par exemple la magnitude la plus faible). Un élément sans cette valeur reste visible. **Afficher les scores** ajoute le score à chaque libellé. **Afficher les membres** montre aussi les parties d'une figure, comme les étoiles d'une constellation, qui sont masquées tant que la figure elle-même est affichée.
- **Valeurs par défaut.** Chaque plugin fixe les valeurs de départ. Vos changements s'appliquent aussitôt, ce navigateur les retient par plugin. Le bouton de réinitialisation efface aussi ce que ce navigateur a enregistré et revient aux valeurs du plugin.

Comment un plugin enregistre des annotations : [plugins/examples/README.md](../../plugins/examples/README.md#photo-annotations).

## Déclenchement d'un scan

Lancez un scan depuis le navigateur. Le bouton Scan apparaît quand **les deux** conditions sont réunies :

- `viewer.features.show_scan_button` vaut `true` (livré à **`false`**).
- Vous avez l'accès scan : le rôle `superadmin` en mode multi-utilisateurs, ou une session d'édition sur une installation mono-utilisateur avec un `viewer.edition_password` non vide.

Sur une installation mono-utilisateur ouverte (`viewer.edition_password` vide, valeur par défaut), personne ne peut lancer de scan depuis le navigateur. Exception : avec `viewer.trusted_local_editing`, une session de navigateur local de confiance, ou un assistant local avec un jeton Édition complète, peut lancer un scan sans `show_scan_button` ni mot de passe d'édition.

La galerie vide propose **Lancer un scan pour commencer**. Quand cette page ne peut pas lancer de scan, une installation mono-utilisateur affiche à la place la commande à exécuter, pour Docker et pour une installation sans Docker, ainsi qu'un bouton pour déverrouiller l'édition si c'est tout ce qui manque. **Scanner de nouvelles photos** est aussi disponible dans la zone de navigation globale à toute largeur. Les deux ouvrent le lanceur de scan. Une galerie vide ouverte pendant qu'un scan lancé par la visionneuse est en cours (depuis un autre onglet, ou depuis la barre des menus de l'application macOS) l'ouvre d'elle-même et affiche ce scan (un scan lancé avec `facet.py` dans un terminal n'est pas affiché) :

- Choisissez un dossier dans la liste (son nom d'abord, son chemin complet en dessous) et lancez le scan. Lorsqu'un seul dossier est configuré, il est déjà sélectionné.
- Pendant le scan, la boîte de dialogue affiche ses trois étapes (**Recherche**, **Analyse**, **Organisation**), ce que fait l'étape en cours en langage courant (« Recherche du sujet principal »), le nombre de photos que contient le scan et le nombre de photos traitées, et une estimation du temps d'analyse restant (l'étape Organisation n'en a pas). Au-dessus des étapes, les photos que le scan a ajoutées à la bibliothèque remplissent un petit panneau au fil de leur arrivée, les plus récentes d'abord, si bien qu'un long premier scan montre votre bibliothèque prendre forme (un nouveau scan de photos déjà présentes le laisse vide) ; le panneau s'efface tant que le journal technique est ouvert et reste immobile quand le système demande de réduire les animations. Les lignes de sortie brutes sont repliées sous **Journal technique**, qui garde la dernière ligne visible et s'ouvre de lui-même si le scan échoue.
- **Continuer en arrière-plan** ferme la boîte de dialogue sans arrêter le scan ; **Arrêter le scan** l'arrête.
- La galerie se rafraîchit à la fin du scan, et un message indique combien de nouvelles photos ont été ajoutées.
- Le scan exécute `facet.py` en arrière-plan ; un seul scan à la fois.
- La liste des répertoires combine les `directories` de chaque utilisateur, les répertoires partagés, les cibles de `path_mapping` et `viewer.scan_directories`. Renseignez `viewer.scan_directories` (par ex. `/data/photos`) pour que les installations mono-utilisateur et Docker aient une cible.

Aucun GPU n'est requis — voir [Quel profil convient à mon matériel ?](INSTALLATION.md#quel-profil-correspond-à-mon-matériel) et [Pas de carte graphique](INSTALLATION.md#pas-de-carte-graphique). Le scan s'exécute sur la machine de la visionneuse, il est donc plus rapide quand celle-ci a un GPU.

Pour recalculer les scores des photos existantes sans scanner de nouveaux fichiers, utilisez `POST /api/scan/recompute` (édition uniquement) — voir [Priorité des catégories et contextes de notation](#priorité-des-catégories-et-contextes-de-notation).

## Recherche sémantique

Saisissez une requête comme « coucher de soleil sur des montagnes » et obtenez les photos correspondantes. Le classement additionne la similarité des embeddings CLIP/SigLIP et la correspondance textuelle FTS5 BM25 (légendes, tags, nom de fichier, appareil et objectif). La meilleure correspondance textuelle vaut une quantité fixe de similarité, propre à chaque modèle : une photo qui montre très clairement le sujet peut donc passer avant une photo qui n'a que le mot dans son nom de fichier. Si un mot de la recherche ressemble à un nom de fichier, à un modèle d'appareil ou d'objectif ou à une date (`IMG_0412`, `85mm`, `2024`), toutes les correspondances textuelles passent avant les correspondances d'image. Un tag manuel exact passe toujours en premier.

- **Prérequis.** Les photos doivent avoir des données `clip_embedding` stockées (calculées pendant la notation). Lancez `database.py --rebuild-fts` pour activer la partie texte légendes/tags.
- **Modèle.** Utilise le modèle d'embedding du profil VRAM actif (SigLIP 2 pour 12gb/16gb/24gb, CLIP ViT-L-14 pour legacy/8gb), ou celui de `models.clip`/`clip_legacy` qui correspond aux embeddings stockés (voir [CONFIGURATION.md](CONFIGURATION.md)).
- **Vitesse.** Installer sqlite-vec accélère la recherche ; sinon Facet garde une matrice en mémoire. La première requête sur une grande bibliothèque peut prendre plusieurs secondes.
- **Seuil.** Le seuil de correspondance vaut par défaut `models.clip.search_threshold_percent` (`5%`) ou `models.clip_legacy.search_threshold_percent` (15 %), distinct de `tag_threshold_percent`. Le curseur de la galerie couvre 0–50 % ; `search_threshold_default` de `/api/config` définit sa position de départ. Même `0%` rejette une similarité négative. Le défaut SigLIP de 5 % favorise le rappel — voir `clip.search_threshold_percent` dans [CONFIGURATION.md](CONFIGURATION.md).
- **Texte seul.** `scope=text` limite la requête aux correspondances FTS5 littérales dans le texte OCR/des légendes.
- **Fonctionne avec tous les filtres de la galerie**, bascules de masquage comprises. Avec les valeurs par défaut, les membres masqués de rafales, doublons, bracketings et panoramas, les clignements et les rejets restent masqués.
- **Aucun plafond de résultats.** La galerie pagine les résultats et affiche le vrai total.
- **Tri par pertinence.** Quand une requête est active, le tri passe par défaut à **Pertinence** (meilleure correspondance d'abord). Effacer la requête rétablit le tri par défaut.
- **Sélection.** Tout sélectionner ne couvre que les photos chargées ; la portée toute la vue n'est pas disponible ici.
- Contrôlé par `viewer.features.show_semantic_search` (par défaut : `true`).

Les résultats rapportent `similarity` (le score de classement : il ordonne une liste de résultats, peut dépasser 1 et n'est pas comparable entre recherches ou modèles) et `embedding_similarity` (la proximité de l'image avec la recherche, de 0 à 1, soit le cosinus brut testé par rapport au seuil ; absent pour les correspondances texte seul). Les paramètres de galerie `semantic_q`, `semantic_threshold` et `sort=relevance` sont documentés dans [API.md](../API.md).

## Albums

Organisez les photos en albums nommés sur `/albums`. Contrôlé par `viewer.features.show_albums` (par défaut : `true`).

Un échec de chargement des albums ou de la sélection client affiche une erreur et Réessayer ; une liste vide et un filtre sans résultat sont distingués. Les erreurs de création, modification ou suppression sont signalées sans effacer la saisie.

### Albums manuels

Créez des albums et ajoutez-y des photos depuis la galerie par sélection multiple. Les albums prennent en charge :
- Nom et description
- Photo de couverture personnalisée
- Ordre personnalisé
- Parcourir le contenu de l'album sur `/album/:albumId`

Les menus d'album de Scènes et de Tri listent tous vos albums manuels, du plus récemment modifié au plus ancien. Les albums intelligents restent hors de ces menus.

### Albums intelligents

Enregistrez une combinaison de filtres (appareil, tag, personne, dates, seuils de score…) comme album intelligent. Il se met à jour quand de nouvelles photos correspondent. Les filtres sont stockés en JSON dans `smart_filter_json`.

Filtrer un album ouvert ne modifie que la vue de travail. Son panneau de règles distingue les membres choisis manuellement, les critères intelligents enregistrés et les affinages temporaires. Aperçu et Enregistrer mettent explicitement à jour les règles intelligentes prises en charge ; Réinitialiser rétablit les règles enregistrées sans modifier les membres. Les critères non pris en charge sont refusés au lieu d’être omis silencieusement. L’enregistrement vérifie d’abord les règles actuelles du serveur, mais ne constitue pas une comparaison et mise à jour atomique côté serveur. Les visiteurs en lecture seule peuvent affiner et réinitialiser la vue sans enregistrer les règles.

### Contexte de notation

Un album peut porter un contexte de notation qui décide quelle catégorie l'emporte pour ses photos, indépendamment de la priorité globale — voir [Contextes de notation](CONFIGURATION.md#contextes-de-notation). Définissez-le depuis la boîte de dialogue de l'album (mode édition).

- Le définir applique le contexte aux membres **actuels** de l'album. Une photo ayant son propre remplacement manuel est laissée telle quelle.
- Les membres d'un album intelligent viennent de son filtre enregistré, en ignorant les bascules de masquage de la galerie, si bien que le compte peut dépasser ce que la vue de l'album affiche.
- Les photos ajoutées plus tard à un album manuel héritent du contexte. Les nouvelles correspondances d'un album intelligent non ; redéfinissez le contexte.
- **Effacer le contexte** (différent de choisir `default`) retire l'empreinte. Une photo encore dans un autre album ayant un contexte reçoit ce contexte à la place.
- Facet peut suggérer un contexte à partir du moment narratif dominant de l'album (via le `suggest_from_moments` de chaque contexte). Il n'écrit rien tant que vous ne confirmez pas.
- Lancez un recalcul (`POST /api/scan/recompute`) pour que le nouveau contexte change les catégories stockées. Fermer la boîte de dialogue arrête ses vérifications de progression, pas le recalcul en cours sur le serveur.

Points d'accès et compteurs de réponse : [API.md](../API.md#albums).

### Export de portfolio

Transformez un album manuel en galerie HTML statique autonome. Avec `viewer.features.show_portfolio_export` activé (`true` par défaut) et l'édition déverrouillée, chaque carte d'album manuel a **Exporter le portfolio**. Choisissez un titre, un dossier cible et si les légendes sont incluses.

- La sortie contient `index.html` (une grille de miniatures avec visionneuse intégrée, sans référence externe ni CDN, fonctionne hors ligne), un dossier `assets/` de JPEG à noms séquentiels (aucun chemin de bibliothèque ne fuit) et un `manifest.json`.
- Chaque photo utilise l'original, réduit à `portfolio.max_edge`, ou la miniature stockée de 640 px si l'original est inaccessible.
- Le dossier cible doit figurer dans la liste d'autorisation d'export (`viewer.export.allowed_target_dirs` plus les répertoires de scan, voir [Configuration — Destinations d'export et de tri](CONFIGURATION.md#destinations-dexport-et-de-tri)).
- Les albums de plus de `portfolio.max_photos` (500 par défaut) sont refusés.
- Réexporter ne réécrit que les fichiers propres à l'export.

Voir [Configuration de l'export de portfolio](CONFIGURATION.md#export-de-portfolio). Point d'accès : `POST /api/albums/{album_id}/export-portfolio`.

### Partage de photos

Partagez des albums par liens à jeton. Voir un album partagé ne demande aucune connexion. Si le navigateur refuse de copier le lien, la boîte de dialogue signale l’échec et laisse le lien visible pour le copier manuellement.

| Action | Comment |
|--------|--------|
| **Partager** | Ouvrez l'album, cliquez sur le bouton « Partager » pour générer un lien partageable |
| **Révoquer** | Cliquez sur « Ne plus partager » pour invalider le jeton de partage |
| **Voir** | Les destinataires ouvrent le lien pour parcourir l'album partagé sur `/shared/album/:id` |

### Épreuvage client

Laissez un client choisir ses favorites dans une livraison. Avec `viewer.features.show_proofing` activé (`false` par défaut), un lien de partage peut fonctionner en **mode épreuvage** : le client l'ouvre, saisit un code PIN s'il est défini (`viewer.proofing.pin`), puis met des **cœurs** aux photos et laisse des **commentaires**.

- Si le navigateur bloque le stockage local, les clients peuvent quand même choisir des photos et laisser des commentaires. Ils devront peut-être ressaisir leur nom après un rechargement de la page.
- Les choix du client sont stockés à part (`album_client_picks`) et ne touchent jamais vos favoris ni vos notes, ni n'entraînent le classeur.
- Lisez les choix depuis une boîte de dialogue `[Edition]` sur la carte de l'album.
- Les sessions durent `viewer.proofing.session_minutes` (24 h par défaut) et prennent fin quand l'album n'est plus partagé ou que l'épreuvage est désactivé.

Voir [Configuration — Épreuvage client](CONFIGURATION.md#épreuvage-client).

## Critique IA

Explique le score d'une photo sous forme de points forts, de points faibles et de suggestions. Contrôlé par `viewer.features.show_critique` (par défaut : `true`).

### Critique basée sur des règles

Disponible sur tous les profils VRAM. Facet recalcule le score à partir des métriques stockées de la photo et de la configuration actuelle, et montre le calcul.

- **La catégorie** est celle que la formule actuelle attribue (en tenant compte d'un remplacement de catégorie et du contexte de notation). Elle peut différer de la catégorie stockée jusqu'au prochain `--recompute-average`.
- **Les lignes de détail** montrent chaque entrée 0–10 que le scoreur pondère (plus haut est mieux, donc bruit et plage dynamique se lisent comme de la qualité), avec poids et contribution.
- **Ajustements nets et arrondi** (bonus, multiplicateur de clignement, écrêtage, pénalités de bruit et de sursaturation, bornage) réconcilie les lignes avec le total du **Calcul actuel**, affiché à côté du **Score stocké**.
- **Conditions détectées** liste le clignement et une dominante de teint.
- La netteté, la couleur et la netteté des yeux utilisent l'instantané de percentiles du dernier `--recompute-average`. Une bibliothèque seulement scannée utilise les valeurs du scan.
- **Lignes indicatives**, affichées seulement quand calculées : forme et harmonie colorimétrique (symétrie, équilibre, entropie d'orientation des contours, complexité fractale, harmonie colorimétrique de Matsuda ; `--recompute-form`), puces de distorsion (flou de bougé, dominante colorée, suraccentuation… ; `--recompute-distortions`) et une note de teint pour les portraits (`--recompute-skin-tone`). Elles expliquent la photo mais ne changent pas l'agrégat.

Si le calcul n'est pas disponible, seul le score stocké est affiché, avec le correctif :

| Raison | Correctif |
|--------|-----|
| Schéma obsolète | `python database.py` |
| Instantané de normalisation indisponible | Réessayez, puis `python facet.py --recompute-average` |
| Métriques stockées invalides | Réanalysez avec `--force` |

La boîte de dialogue distingue aussi une photo *pas encore notée* d'une photo dont le *score stocké est inutilisable*.

### Critique VLM `[GPU]` `[12gb/16gb/24gb]`

Utilise le VLM configuré (Qwen3.5-2B ou Qwen3.5-4B) pour une critique contextuelle. Nécessite le profil 12gb, 16gb ou 24gb, `viewer.features.show_vlm_critique` à `true` (la valeur par défaut) et une session d'édition pour la générer. Sans édition, seule une critique en cache est affichée et `vlm_available` vaut `false`. La boîte de dialogue génère via `POST /api/critique/vlm` (édition uniquement ; les requêtes simultanées pour une même photo partagent une seule génération) ; `GET /api/critique` ne fait que lire le cache et ne génère, ne traduit ni n'écrit jamais.

- Le prompt (`critique.vlm`) inclut le détail du score, les scores stocké et recalculé, les conditions détectées et l'EXIF.
- La réponse se lit **Observation / Évaluation / Suggestions**. Elle est mise en cache par photo (`photos.vlm_critique`). L'ouverture de l'explication ne fait que lire le texte en cache ; une session d'édition la génère avec **Générer un commentaire IA**, traduit une critique enregistrée dans la langue cible avec **Traduire le commentaire IA enregistré** (puis enregistrée et servie telle quelle), et **Régénérer** la recalcule. Sans session d'édition, vous voyez le texte non traduit, sauf si une traduction enregistrée existe déjà.
- Elle s'exécute sur la miniature stockée, donc les fichiers RAW fonctionnent.

**Superposition visuelle « pourquoi ce score ».** Avec `viewer.features.show_saliency_overlay` activé (`true` par défaut), la boîte de dialogue de critique a **Afficher la superposition**. Elle dessine la carte de saillance BiRefNet sous forme de carte thermique (`GET /api/saliency_overlay`), plus des cadres de visages et des marqueurs d'yeux issus des points de repère stockés (`GET /api/photo/face_markers`). Les cadres sont verts pour des yeux ouverts, ambre pour un clignement. La carte thermique a la résolution de la miniature, elle est donc approximative. La bascule est masquée sur les profils qui ne peuvent pas produire de masque de saillance.

## Légendage IA `[GPU]` `[12gb/16gb/24gb]` `[Edition]`

Obtenez une légende en langage naturel pour n'importe quelle photo. Une session d'édition la génère à la première demande ; elle est ensuite mise en cache dans la colonne `caption`. Modifiez les légendes dans le détail de la photo (mode édition). Une installation ouverte en lecture seule n'en génère jamais. `POST /api/caption` la génère (et la traduit) ; `GET /api/caption` ne renvoie que la légende ou la traduction enregistrée et ne génère, ne traduit ni n'écrit jamais.

Génération et traduction en masse depuis la CLI :

```bash
python facet.py --generate-captions      # Génère les légendes de toutes les photos sans légende
python facet.py --translate-captions     # Traduit les légendes vers la langue cible configurée
```

La traduction utilise MarianMT sur CPU (pas de GPU nécessaire). Définissez la langue avec `translation.target_language` (par défaut : `"fr"`). Langues prises en charge : français, allemand, espagnol, italien.

Contrôlé par `viewer.features.show_captions` (par défaut : `true`). Sans le profil 12gb/16gb/24gb ni `vlm_backend` distant, le bouton Générer une légende est masqué et les critiques restent basées sur des règles.

## Souvenirs (« Ce jour-là »)

Voyez les photos prises à la date du jour les années précédentes. Souvenirs ouvre un diaporama plein écran aléatoire.

Contrôlé par `viewer.features.show_memories` (par défaut : `true`).

## Workflows courants

- **Trier des vacances** — ouvrez Capsules et trouvez la capsule `journey` du voyage. Chaque capsule peut être enregistrée comme album.
- **Passer en revue jour par jour** — ouvrez Chronologie et descendez années → mois → jours. Cliquez sur un jour pour ouvrir la galerie filtrée sur ce jour.
- **Montrer ce qui est masqué** — la galerie masque par défaut les clignements et les rafales et doublons hors tête. Quand quelque chose est masqué, une notification « N photos masquées par les filtres actuels · Tout afficher » apparaît en bas à droite.
- **Retrouver vos filtres** — l'icône de photos de l'en-tête ramène à la galerie avec les filtres, le tri et la position que vous aviez laissés. Double-touchez-la, ou réinitialisez les filtres, pour repartir des valeurs par défaut.

## Vue Chronologie

Parcourez chronologiquement : les années descendent vers les mois, puis vers un calendrier des jours qui occupe la largeur et la hauteur restant sous la barre d’outils. Chaque tuile montre un nombre de photos et une photo de couverture. Cliquez sur un jour pour ouvrir la galerie filtrée sur cette date ; triez-y.

Les cinq bascules de masquage de la galerie (`hide_blinks`, `hide_bursts`, `hide_duplicates`, `hide_brackets`, `hide_panoramas`) s'appliquent, avec `viewer.defaults` pour valeurs par défaut, de sorte que les compteurs des tuiles correspondent à ce que montre la galerie. Quand quelque chose est masqué, un bouton `visibility_off` apparaît dans la barre d'outils (« Certaines photos sont masquées par vos filtres ») ; cliquez dessus pour effacer les cinq. Avec un [dossier](#filtre-par-dossier) ouvert dans la galerie, les compteurs et les photos sont ceux de ce dossier.

**Barre d’outils.** La barre sous la navigation contient, de gauche à droite : le fil d’Ariane et le nombre de photos du périmètre courant, la bascule **Photos** / **Calendrier**, **Aller au mois** et le sens du tri (vue Photos), **Dates** pour une plage de dates de prise de vue, la bascule de densité par date et, quand une plage est définie, sa pastille. Sur petit écran, la ligne du haut garde le fil d’Ariane, le nombre de photos et la pastille de période, et les autres commandes passent dans une barre en bas de l’écran : Aller au mois, le sens du tri, **Dates** (marqué d’un point tant qu’une période est définie), l’affichage de la densité et la bascule **Photos** / **Calendrier**. Le choix entre **Photos** et **Calendrier** est mémorisé par navigateur.

**Densité par date.** Une bande de barres au-dessus des photos les compte par année, mois ou jour du périmètre courant. Cliquez sur une barre pour l’explorer. Pour filtrer les dates de prise de vue sur une plage, faites glisser la souris sur plusieurs barres, ou faites Maj+clic sur la première puis sur la dernière barre ; au clavier, les flèches gauche et droite passent d’une barre à l’autre, Maj plus une flèche étend une plage, Entrée l’applique et Échap l’annule. Dans une année ou un mois, **Période** bascule entre les mois (les jours, dans un mois) et les semaines ISO ; le bouton `show_chart` passe à une échelle logarithmique. Le bouton `bar_chart` de la barre d’outils masque la bande, ce choix est mémorisé par navigateur. En dessous de 1024 px de large, les contrôles de la bande se placent au-dessus des barres, et les barres se partagent la largeur au lieu de défiler, avec une étiquette toutes les quelques barres. Sur un écran tactile, glissez le doigt le long des barres pour lire chaque nombre au-dessus d’elles, puis levez-le pour explorer la barre sous votre doigt, ou levez-le hors des barres pour annuler ; maintenez, puis glissez, pour sélectionner une plage, appliquée quand vous levez le doigt.

**Jours.** Chaque jour est une carte de huit aperçus au plus. À partir de 1280 px de large, les jours se placent deux côte à côte, trois à partir de 1536 px ; un jour de plus de quatre aperçus prend toute la largeur.

Ouvrez `/timeline`. Contrôlé par `viewer.features.show_timeline` (par défaut : `true`).

## Vue Carte

Voyez les photos sur une carte Leaflet interactive, regroupées selon le niveau de zoom, à partir de leurs coordonnées GPS EXIF. Avec un [dossier](#filtre-par-dossier) ouvert dans la galerie, la carte ne montre que ses photos.

### Configuration

Extrayez les coordonnées GPS des photos existantes :

```bash
python facet.py --extract-gps    # Extrait lat/lng GPS de l'EXIF vers la base de données
```

Les nouvelles photos obtiennent leurs coordonnées pendant la notation.

Ouvrez `/map`. Contrôlé par `viewer.features.show_map` (par défaut : `true`). Le fond de carte OpenStreetMap par défaut nécessite une connexion internet, même dans l'application installée ; une source auto-hébergée même-origine n'en a pas besoin. Avec `viewer.map_tile_url` configuré, un bouton **Source de la carte** sur la carte bascule entre OpenStreetMap et vos tuiles auto-hébergées (le choix est mémorisé par navigateur, et le même commutateur apparaît au-dessus de la carte du dialogue de localisation). OpenStreetMap trace exactement les coordonnées WGS-84 que porte le GPS EXIF — ce qui compte en Chine continentale, où les fonds commerciaux décalent les repères du datum GCJ-02. Contrôlé par `viewer.features.show_map` (par défaut : `true`). En mode sombre, les tuiles sont affichées inversées pour s'accorder au thème.

### Lieux enregistrés et GPS manuel

**Trouver les photos sans lieu.** Dans les filtres, ouvrez **Localisation** et activez **Sans géolocalisation**. Cela peut être enregistré dans un album intelligent. Cela se désactive quand vous lancez une recherche sémantique/de similaires ou choisissez un rayon sur la carte.

**Définir le lieu d'une photo.** En mode édition, ouvrez **Ajouter une position** ou **Modifier la position** sur une photo. Cherchez dans **Lieux enregistrés**, choisissez un **Lieu récent**, placez une épingle ou saisissez des coordonnées. **Enregistrer** l'applique.

**En définir plusieurs d'un coup.** Sélectionnez des photos et choisissez **Définir le lieu** (barre de sélection, actions mobiles ou menu contextuel).

- **Uniquement les photos sans lieu** est activé par défaut ; désactivez-le pour remplacer les lieux existants.
- **Aperçu des changements de lieu** montre combien seront modifiés ou ignorés. Si quoi que ce soit change entre-temps, prévisualisez de nouveau.
- Jusqu'à 1000 photos visibles par lot, sélections de toute la vue comprises.

**Lieux enregistrés.** Choisissez un point et utilisez **Enregistrer ce lieu** avec un nom (par ex. « Travail »), ou mettez en favori le point d'une photo géolocalisée. Renommez ou supprimez depuis la liste ; cela ne déplace pas les photos déjà assignées. Chaque éditeur a une liste privée : jusqu'à 100 lieux enregistrés et 20 points récents.

**Les lieux manuels persistent.** Un lieu défini dans la visionneuse survit aux rescans et à la réextraction EXIF, y compris un lieu effacé. **Utiliser le lieu du fichier** abandonne le remplacement et relit le GPS du fichier (ou l'efface si le fichier n'en a pas).

**Écriture dans les fichiers.** L'enregistrement n'écrit jamais le fichier image. Un export de métadonnées explicite écrit les lieux manuels (et les effacements explicites) dans le sidecar XMP : dans la visionneuse ou avec `--export-sidecars`. L'intégration (**Écrire les métadonnées dans le fichier**, ou `--embed-originals`) écrit aussi le GPS EXIF dans les originaux pris en charge. Voir [INTEROP](INTEROP.md).

### Recherche en ligne de lieux

Utilisez **Adresse ou établissement → Rechercher en ligne** pour chercher un lieu avec Photon (données OpenStreetMap, © contributeurs OpenStreetMap). La requête n'est envoyée que lorsque vous cliquez sur **Rechercher en ligne** ou appuyez sur Entrée. Choisissez un résultat pour le prévisualiser, puis **Enregistrer**. Les lieux enregistrés et les coordonnées fonctionnent hors ligne.

- `viewer.place_search_url` (par défaut `https://photon.komoot.io/api`) désigne le fournisseur. Utilisez un Photon auto-hébergé, ou `""` pour désactiver la recherche.
- La démo publique n'offre aucune garantie de disponibilité. Utilisez un seul worker de visionneuse avec elle, car chaque worker a sa propre limite de débit.
- Les requêtes font de 3 à 200 points de code Unicode et renvoient jusqu'à cinq résultats en moins de cinq secondes, dans une réponse d'au plus 64 Kio. Les libellés de résultat sont plafonnés à 600 caractères Unicode.
- Un cache par processus conserve 128 recherches pendant 15 minutes. En mode multi-utilisateurs, chaque compte ne voit que ses propres entrées, mais la capacité de 128 entrées et la limitation du fournisseur sont partagées par tout le processus.
- Facet attend au moins une seconde entre deux appels au fournisseur et n'en envoie jamais deux à la fois.
- Facet ne journalise pas les requêtes. Configurez votre reverse proxy pour qu'il ne journalise pas les chaînes de requête.

### Liens et coordonnées Google Maps

La boîte de localisation (une photo, ou **Définir le lieu** pour une sélection ou toute une vue d'album) accepte aussi des points venant de Google Maps. Rien n'est enregistré avant de cliquer sur **Enregistrer** (ou de prévisualiser puis appliquer un lot), comme pour tout autre point.

- **Choisir sur Google Maps** ouvre Google Maps dans un nouvel onglet sur l'épingle actuelle, sinon sur la première photo géolocalisée de la sélection, sinon au centre de la carte. Trouvez l'endroit et copiez-le.
- **Ouvrir dans OpenStreetMap** ouvre openstreetmap.org au même point, avec un repère sur les coordonnées — le fond de carte plus complet en Chine continentale, tracé sur le même WGS-84 que celui des coordonnées GPS.
- **Lien Google Maps ou coordonnées** : collez, puis appuyez sur Entrée ou cliquez sur **Aller au point**. L'épingle se place sur le point pour vérification. Formats acceptés :
  - la paire que Google copie au clic droit sur la carte, p. ex. `32.6064, -116.3239` (un espace au lieu de la virgule fonctionne aussi) ;
  - degrés, minutes, secondes comme `32°36'23.0"N 116°19'26.0"W` ;
  - une URL Google Maps complète. L'épingle posée (`!3d…!4d…`) l'emporte sur une valeur `q=`, `query=`, `ll=` ou `center=`, qui l'emporte sur le centre de vue `@lat,lon` ;
  - un lien court (`maps.app.goo.gl/…`, `goo.gl/maps/…`). Le navigateur ne peut pas les ouvrir ; la galerie suit donc la redirection (`POST /api/geo/resolve_maps_link`, mode édition uniquement).
- La résolution des liens courts ne contacte que `maps.app.goo.gl`, `goo.gl`, `maps.google.com`, `www.google.com` et `google.com` en HTTPS, sur des adresses publiques uniquement, avec au plus 5 redirections en 5 secondes, sans jamais lire le corps d'une page. Tout autre hôte est refusé sans requête. Les liens ne sont pas journalisés.
- Facet n'utilise ni API Google, ni clé d'API, ni tuiles Google : les conditions de Google interdisent ses tuiles dans une autre carte, la carte de la boîte n'est donc jamais celle de Google — elle reste OpenStreetMap ou affiche les tuiles auto-hébergées de l'opérateur quand `viewer.map_tile_url` est configuré.

## Capsules

Diaporamas thématiques regroupés par thème, lieu, personnes et période. Ouvrez `/capsules` et cliquez sur une capsule pour la lire.

### Types de capsules

Facet génère des capsules à partir de votre bibliothèque :

- **Voyage** — voyages détectés par regroupement GPS, avec des noms de destination issus du géocodage inverse (« Voyage à Rome — mars 2025 »)
- **Moments avec [Personne]** — les meilleures photos de chaque personne reconnue
- **Palette saisonnière** — photos regroupées par saison + année
- **Collection d'or** — le top 1 % par score global
- **Histoire de couleurs** — groupes visuellement proches par regroupement d'embeddings CLIP
- **Cette semaine, il y a des années** — « Ce jour-là » étendu à la semaine civile, du lundi au dimanche
- **Lieu** — groupes de photos géolocalisées avec noms de lieux
- **Favoris** — photos favorites regroupées par année et saison
- **Par dimension** — par appareil, objectif, catégorie, motif de composition, plage de focale, moment de la journée, note en étoiles, et leurs combinaisons

Les photos que vous avez rejetées n'apparaissent jamais dans une capsule : ni en couverture, ni dans son diaporama, ni dans un album enregistré à partir d'elle. En mode multi-utilisateur, ce sont les rejets de chaque utilisateur qui comptent.

### Diaporama

Cliquez sur une carte de capsule pour lancer un diaporama :
- **Transitions thématiques** — glissement (voyages), zoom (portraits), kenburns (or/saisonnier), fondu enchaîné (par défaut)
- **Enchaînement automatique** — quand une capsule se termine, une carte présente la suivante
- **Aléatoire et reprise** — les photos sont mélangées ; votre position est conservée par capsule
- **Regroupement adaptatif** — les photos en portrait sont affichées côte à côte pour remplir l'écran
- **Enregistrer comme album** — gardez n'importe quelle capsule comme album : une boîte de dialogue demande son nom, pré-rempli avec le titre affiché
- **Commandes** — Espace met en pause et relance, ← → reculent et avancent, F active ou quitte le plein écran et Échap ferme. Bougez le pointeur pour afficher la barre du bas : son curseur règle de 1 à 15 secondes par photo (une diapositive de portraits côte à côte dure autant par photo). Le navigateur mémorise la durée pour tous les diaporamas, y compris ceux de la galerie et des albums partagés.

### Fraîcheur

Les capsules sont reconstruites selon un calendrier (par défaut : une fois par semaine, 168 heures, avec bascule le lundi) et au démarrage de la visionneuse. **Régénérer** dans l'en-tête les rafraîchit tout de suite. Rouvrez une capsule pour lancer le diaporama avec sa sélection de photos actualisée. Les photos mises à la corbeille, déplacées ou marquées manquantes ne remplissent jamais une capsule. Entre deux reconstructions, les nombres et les couvertures de la liste suivent ce que vous pouvez encore ouvrir, et une capsule à laquelle il reste trop peu de photos n'est plus affichée.

### Géocodage inverse

Les capsules de lieu et de voyage affichent des noms de lieux (par ex. « Paris, France ») grâce au paquet hors ligne `reverse_geocoder`. Aucun appel d'API ; les résultats sont mis en cache dans la base de données.

Installation : `pip install reverse_geocoder`

### Configuration

Voir [Configuration — Capsules](CONFIGURATION.md#capsules) pour tous les réglages.

## Vue Dossiers

Parcourez par répertoire sur `/folders`.

- Le fil d'Ariane permet de remonter dans l'arborescence.
- Chaque dossier montre sa photo la mieux notée comme couverture.
- Cliquez sur un dossier pour l'ouvrir, ou sur une photo pour l'ouvrir dans la galerie.
- Chaque carte de dossier a une action de filtre qui ouvre la galerie restreinte à ce dossier.
- En mode multi-utilisateurs, vous ne voyez que vos répertoires.

### Filtre par dossier

La section **Dossier** de la barre latérale de filtres a **Choisir un dossier…**, un sélecteur qui parcourt l'arborescence. L'appliquer restreint la galerie à ce dossier **et à ses sous-dossiers**. Il s'affiche comme une puce, se combine avec les autres filtres, survit à un rechargement (paramètre d'URL `path_prefix`) et s'enregistre dans les albums intelligents.

Il réduit la grille de photos, les compteurs de types et les listes d'appareils, d'objectifs, d'étiquettes, de personnes, de motifs de composition et de couleurs de la barre latérale, qui montrent alors le contenu du dossier. Les nombres des listes comptent toutes les photos du dossier, avant les options de masquage, comme ceux de la bibliothèque ; les compteurs de types suivent les options de masquage. Une personne est proposée quand vous pouvez voir assez de ses photos dans toute la bibliothèque (`min_photos_for_person`) et qu'au moins une est dans le dossier. Les pages **Statistiques**, **Chronologie** et **Carte** suivent aussi le dossier : une puce le nomme, et sa croix affiche de nouveau toute la bibliothèque. Le dossier revient après un rechargement ou à la prochaine visite de la galerie ; pour le quitter vraiment, retirez-le à cet endroit. Les curseurs de la barre latérale restent sur toute la bibliothèque.

## Boîte de dialogue Filtre GPS

Filtrez les photos par lieu avec un sélecteur sur carte :

- Cliquez sur le bouton de filtre de localisation pour ouvrir la carte.
- Cliquez ou glissez pour définir un point central.
- Ajustez le curseur de rayon.
- Les photos dans le rayon apparaissent dans la galerie.
- Nécessite des coordonnées GPS (lancez `--extract-gps` si les photos ont des données GPS EXIF).

## Suggestions de fusion

Trouvez les groupes de personnes qui pourraient être la même personne. Ouvrez `/merge-suggestions` ou passez par la page Gérer les personnes.

- **Curseur de seuil de similarité** — plus bas montre plus de suggestions, plus haut en montre moins
- **Fusionner** — accepter une suggestion
- **Fusion par lot** — fusionner plusieurs suggestions à la fois
- Les suggestions écartées ne sont plus proposées
- CLI : `python facet.py --suggest-person-merges`

## Export vers éditeur

Écrivez notes, favoris et rejets dans des sidecars XMP pour que darktable, Lightroom et d'autres éditeurs les prennent en compte. Nécessite le mode édition.

- **Depuis la galerie** — sélectionnez des photos, puis ouvrez **Actions → Exporter**.
- **Depuis un album** — exportez tout l'album en sidecars, ou copiez/liez symboliquement ses fichiers vers un dossier (même liste d'autorisation que [Trier vers un dossier](#trier-vers-un-dossier)). Les albums utilisent leur appartenance enregistrée, albums intelligents compris.
- **Écrire les métadonnées dans le fichier** — dans le détail de la photo, intègre la note et les mots-clés dans l'original (JPEG/HEIC/TIFF/PNG/DNG via exiftool) en plus d'écrire le sidecar. Les fichiers RAW propriétaires ne sont jamais modifiés. Contrôlé par `viewer.features.show_embed_metadata` (par défaut : `true`).
- **Lightroom** (mode édition) — **Télécharger le manifeste Lightroom** enregistre `facet_manifest.json` pour la sélection de la boîte de dialogue, pour l'étape **Facet: Apply ratings and flags...** de `facet.lrplugin`. **Importer l'état Lightroom…** lit le `facet_lightroom_state.json` du menu **Facet: Export Lightroom State to Facet...** du module externe (Lightroom gagne pour la note et le pick/rejet) et rapporte les compteurs apparié/non apparié/modifié. Aucune exécution de `--import-lightroom` n'est nécessaire. Voir [Lightroom Classic](INTEROP.md#lightroom-classic).

**Vérifier avant d’écrire.** Choisissez les options, puis **Prévisualiser l’export**. Dépliez les entrées des fichiers pour vérifier les destinations et les métadonnées, puis choisissez **Confirmer l’export** pour lancer le travail. L’aperçu n’écrit aucun fichier. Si la réponse de confirmation est perdue, vérifiez son reçu dans la boîte de dialogue avant de lancer un autre export.

**Limites et progression.**

- Les exports sont plafonnés à 10 000 photos, pour les sélections, les vues filtrées et les albums. Un ensemble plus grand est refusé avant toute écriture ; restreignez les filtres et réessayez.
- Les exports s'exécutent en arrière-plan, avec progression et compteurs écrits/inchangés/ignorés/erreurs. Un sidecar qui contient déjà tout reste tel quel et compte comme inchangé, avec [une exception](INTEROP.md#ce-qui-voyage) ; l'aperçu le marque **À jour**. **Arrêter après le fichier actuel** annule entre deux fichiers ; les sidecars terminés restent.
- Un seul travail de bibliothèque s'exécute à la fois. Pendant un export, les scans, recalculs et réentraînements automatiques attendent ou sont refusés, et un export est refusé pendant que l'un d'eux s'exécute.
- Fermer la boîte de dialogue arrête le suivi de la progression, pas l'export.
- Rouvrez Export vers l'éditeur pour voir vos 20 exports les plus récents. **Aperçu des fichiers restants** affiche un aperçu des fichiers en échec, ignorés et non traités. Vérifiez cet aperçu, puis choisissez **Confirmer l’export** pour lancer un nouveau travail. Un fichier interrompu en cours d'écriture peut être réécrit.

## Téléchargement

Téléchargez des photos depuis le détail de la photo ou la barre de sélection. Le menu de téléchargement par photo liste les types disponibles pour cette photo, y compris les profils darktable configurés :

- **Original** (`original`) — le fichier tel quel (JPG/HEIF), ou un RAW converti en JPEG avec le même rendu que celui de la visionneuse. Une vue de bracketing se télécharge donc sans correction d'exposition — voir [CONFIGURATION.md](CONFIGURATION.md#les-vues-dun-bracketing-saffichent-sans-correction).
- **darktable** (`darktable`) — le RAW compagnon converti avec un profil darktable nommé. Se rabat sur l'original s'il n'y a pas de RAW compagnon.
- **RAW** (`raw`) — le fichier RAW compagnon tel quel. Non disponible dans les albums partagés.

Un fichier RAW associé nouvellement ajouté peut mettre jusqu’à cinq minutes à apparaître dans ce menu, et dans le sélecteur JPG | RAW de la page de la photo.

Le téléchargement de plusieurs photos sélectionnées — dans la galerie ou un album partagé — affiche une notification avec le compteur en cours, une barre de progression et **Annuler**, puis un message une fois le dernier fichier enregistré. Une photo en échec (erreur de rendu darktable, fichier disparu du disque) est ignorée et comptée, et les autres continuent de se télécharger. Une connexion ou une session perdue, ou trois échecs d’affilée (un lien de partage révoqué, un serveur hors service), arrêtent le lot. Le message final attend qu’une offre **Annuler** encore affichée disparaisse au lieu de la remplacer.

**Recadrage social tenant compte de la saillance.** Avec `viewer.features.show_social_export` activé (`true` par défaut) et l'édition déverrouillée, la barre de téléchargement du détail de la photo a un menu **Recadrage social**. Il liste `social_export.presets` (carré 1:1, portrait 4:5, story 9:16 par défaut). En choisir un télécharge un JPEG pleine résolution recadré à ce format et centré sur le sujet. Le sujet vient du cadre de sujet BiRefNet (`photos.subject_bbox`, issu de `--recompute-saliency`), sinon des visages détectés, sinon du centre. L'infobulle du menu indique lequel a été utilisé (`saliency` / `faces` / `center`).

Points d'accès : [API.md — Téléchargement](../API.md#download).

## Tri sélectif

La chambre noire affiche le fichier actif et propose Garder, Rejeter et Confirmer en vue simple. Garder et Rejeter modifient le brouillon du groupe ; Confirmer conserve la validation différée et Annuler. Les flèches et raccourcis de zoom fonctionnent après le focus sur un bouton, sans intercepter les champs ni les touches modifiées. Les cibles font 44 pixels sur écran étroit et avec un pointeur grossier. Sur téléphone, Plein écran se trouve dans Inspecter.

Annuler le compte à rebours est adapté au tactile et rétablit le focus. Le grossissement de la loupe est indiqué.

Un brouillon sans photo gardée désactive Confirmer dans la grille comme dans la chambre noire ; les raccourcis expliquent ce qui manque. Rouvrir un groupe en attente affiche son compte à rebours et Annuler. Après la dernière confirmation, le focus revient à ce compte à rebours. Les vues quadruples étroites ont des en-têtes compacts ; le réglage de loupe dispose de sa propre ligne sur téléphone.

Pendant le compte à rebours de confirmation, la sélection capturée ne peut plus être modifiée ; Annuler réactive la modification. Sans photo conservée, Confirmer est désactivé avec une explication. Rejeter tout le groupe reste une confirmation distincte.

La page de tri (`/culling`, mode édition) regroupe les prises quasi identiques pour que vous gardiez la meilleure de chacune et rejetiez les autres. Choisissez la ou les photos à garder dans chaque groupe ; confirmer rejette les autres. Une photo que vous avez déjà gardée (**Gardée**) démarre gardée dans chaque groupe, donc confirmer ne la rejette jamais, sauf si vous la désélectionnez. Les confirmations sont différées et peuvent être annulées (voir [Annuler](#annuler)).

La **granularité** (premier contrôle de la barre d'outils) choisit comment les photos sont regroupées :

- **Tout** (par défaut) — rafales et groupes de similaires fusionnés. Les vues d'un bracketing d'exposition ou d'un panorama n'y figurent jamais (voir **Séries à garder entières**).
- **Rafales** — photos prises rapprochées dans le temps.
- **Similaires** — photos qui se ressemblent quel que soit le moment, par similarité CLIP/SigLIP. Un curseur règle la rigueur (plus bas : ressemblances plus larges). Une scène plus grande que `similarity_groups.max_group_size` est scindée avec un seuil plus strict au lieu d'être écartée, et une carte qui montre moins de photos que son groupe n'en contient indique « N sur M photos affichées ».
- **Quasi identiques** — un second regard sur les quasi-doublons que les autres vues laissent de côté. Facet note des *paires* de photos selon trois signaux : leur ressemblance visuelle (les embeddings d'image stockés), un contenu quasi identique (le hash perceptuel, qui repère les réenregistrements et redimensionnements) et leur proximité dans le temps (avec le même appareil). Il lit aussi les photos déjà examinées ou prises dans une rafale, si bien qu'une nouvelle prise qui ressemble à une photo gardée plus tôt la rencontre enfin : celle gardée plus tôt démarre conservée et la carte indique « une gardée plus tôt ». Chaque carte liste ses indices (« 96 % de ressemblance · 10 s d'écart · même appareil »). Une vue d'un jeu d'expositions ou d'un panorama n'est jamais appariée (ces jeux restent entiers), et les paires qui partagent une rafale ou dont les deux photos sont déjà tranchées sont écartées ; chaque photo figure dans une seule paire, la correspondance la plus forte en premier. Rien n'est automatique : ni sélection automatique, ni tri, ni seuil ici, et confirmer une paire fonctionne comme confirmer un groupe de photos similaires.
- **Scènes** — séquences chronologiques d'heures de prise de vue, chacune coiffée de sa plage horaire et de son moment narratif principal. Nécessite `viewer.features.show_scenes`.
- **Bracketings d'exposition** — séries trouvées par [`--detect-sequences`](COMMANDS.md), exposition de référence d'abord, chaque vue étiquetée de sa compensation (`-2 EV` … `+2 EV`).
- **Panoramas** — balayages trouvés par [`--detect-panoramas`](COMMANDS.md), dans l'ordre de prise de vue, vue centrale marquée.
- **Panoramas HDR** — balayages de panorama avec un écart d'exposition supérieur à `hdr_min_span_stops`. Une série HDR sur trépied apparaît d'abord sous **Bracketings d'exposition** et passe ici (comme `hdr_panorama`) une fois que la passe panorama reconnaît le balayage. Si elle ne le reconnaît jamais, elle reste un bracketing.

**Séries à garder entières.** Les bracketings d'exposition, panoramas et panoramas HDR ont chacun leur propre flux. Leurs vues n'apparaissent jamais dans Tout, Rafales, Similaires ni Scènes, même quand la série a été prise dans la même rafale que d'autres photos, et confirmer l'un de ces groupes ne garde ni ne rejette jamais une vue d'une série. Une photo restée seule dans une telle rafale rejoint **Similaires** à la place. Chaque vue commence gardée et confirmer n'enregistre aucune paire de comparaison. Le double-clic (« garder seulement celle-ci ») n'y fait rien. Ces flux ignorent les bascules `hide_*` de la galerie et montrent chaque vue. Pour écarter les expositions latérales, utilisez l'élagage des bracketings du tri automatique (ci-dessous).

Un groupe qui compte moins de 2 vues une fois les photos déjà rejetées retirées est écarté du flux. Dans **Rafales**, la vue restante rejoint **Similaires** à la place, tout comme la seule vue d'une rafale comprise dans l'album que vous triez.

**Tri.** Le **mode de tri** (les plus faciles d'abord, les plus redondantes, les meilleures, les plus récentes, nécessite des comparaisons, **les plus anciennes d'abord**) se trouve à côté de la granularité, avec un bouton fléché qui l'inverse. Les plus anciennes d'abord ordonne aussi les photos *à l'intérieur* de chaque groupe par heure de prise de vue, ce qui convient aux bracketings et aux panoramas.

La granularité, le tri et la catégorie persistent dans `localStorage`. Les contrôles qui ne s'appliquent pas sont masqués (ni tri ni seuil en mode scène ; pas de bouton de portée sans albums manuels). En dessous de 1024 px de large, la barre d'outils devient une barre du bas dont les contrôles passent sur des rangées supplémentaires, avec **Tout confirmer** sur la dernière.

**Taille des cadres.** Les cadres s'adaptent à la largeur disponible. Un groupe de quatre au plus tient sur une rangée ; un groupe plus grand s'étale en une grille de cadres d'au moins 224 px de large. Sur téléphone, les cadres s'empilent, un par rangée. Chaque cadre montre la photo entière, sans recadrage.

**Mettre toutes les rejetées à la corbeille (corbeille du système).** Ce bouton de la barre d'outils prévisualise chaque photo rejetée visible pour vous dans toute la bibliothèque, vues masquées comprises. Il ignore l'album, la date et les filtres de la galerie. **Appliquer** envoie les fichiers à la corbeille du système sur la machine Facet. Contrairement à **Supprimer**, les lignes de la bibliothèque et les décisions restent, pour My Taste. Les photos mises à la corbeille sont marquées **À la corbeille** et quittent la galerie et la chambre noire.

- L’aperçu fonctionne comme celui de [Trier vers un dossier](#trier-vers-un-dossier) : **Annuler le rejet** retire une photo, et **Marquer comme disparues** masque les photos rejetées dont le fichier manque déjà. **Revoir tous les rejets dans la galerie** ouvre la galerie sur toutes les photos rejetées, images des séries comprises.
- Nécessite l'accès édition, `viewer.cull.allow_trash` et la prise en charge de la corbeille.
- Plafonné à 10 000 photos. Pour davantage, utilisez Rejetés uniquement dans la galerie, restreignez par date ou album, et utilisez Trier vers un dossier → Mettre les rejetées à la corbeille par lots. Désactivez les filtres qui masquent des groupes pour inclure chaque vue rejetée.
- Les fichiers RAW et annexes associés sont optionnels.
- Si les fichiers résolus, les options ou la destination ont changé depuis l'aperçu, Appliquer est refusé ; prévisualisez de nouveau. La vérification compare les noms de fichiers et les réglages, pas le contenu des fichiers, et ne verrouille pas les fichiers.
- Un échec du système de fichiers en cours de route laisse à la corbeille les fichiers déjà traités ; la boîte de dialogue reste ouverte pour un nouvel aperçu.
- Dans les conteneurs, la corbeille et la récupération dépendent du système de fichiers du serveur.

> **Avertissement :** sur une bibliothèque partagée, Mettre toutes les rejetées à la corbeille n'utilise que *vos* rejets. Elle met à la corbeille les fichiers partagés même si un autre utilisateur les a gardés, mis en favori ou notés. Vérifiez l'aperçu.

**Tri limité à un périmètre.** Restreignez la chambre noire avec des paramètres d'URL : `?group_by=scene` pour les scènes, `?album=<id>` pour un album, `?from=&to=` pour une fenêtre d'heures de prise de vue (texte EXIF ou dates ISO comme `2026-06-01`). Une bannière montre le périmètre avec **Quitter la scène**. Les rafales qui franchissent le bord de la fenêtre montrent quand même toutes leurs vues.

**Plage de dates.** Le bouton **plage de dates** (icône `date_range`) propose **7 derniers jours**, **30 derniers jours**, **Cette année**, **Année dernière**, **Plage personnalisée...** et **Toutes les dates**. Les dates s'écrivent comme les écrit la langue du visualiseur (français `1 juil. 2026`).

- Elle se combine avec la portée d'album. Les photos sans date de prise de vue sortent d'une plage datée.
- Les préréglages se résolvent au moment du choix, donc un « 7 derniers jours » mis en signet est une fenêtre fixe.
- La plage ne vit que dans l'URL (`?from=2026-07-01&to=2026-07-31`), pas dans `localStorage`.
- La changer recharge le flux : une confirmation en attente est validée, les sélections et sauts non confirmés sont abandonnés.

**Ligne My Taste.** Chaque confirmation enregistre des comparaisons `source='culling'` qui entraînent le classeur personnel. La boîte de dialogue Aide (menu utilisateur → Aide) affiche « My Taste · N comparaisons » (`GET /api/ranker/status`) et liste les raccourcis du tri.

**Profils par genre.** Le sélecteur **Profil** applique un préréglage de genre qui fixe d'un coup la rigueur, le budget de photos conservées, le seuil de similarité et les seuils de visage yeux fermés / mauvaise expression. Le sport ne garde que la plus nette d'une rafale, les mariages gardent davantage de variantes yeux ouverts, les concerts et la faune assouplissent les barrières de visage. Le choix et le curseur de rigueur persistent dans `localStorage`. Modifier un réglage à la main affiche « Personnalisé ». Les préréglages vivent dans [`cull_profiles`](CONFIGURATION.md#profils-de-tri-par-genre) (`GET /api/culling/profiles`).

### Tri automatique

Les notes, favoris et décisions de conservation ou de rejet existants sont préservés par défaut. Les clients API et MCP peuvent définir `decision_policy` sur `replace` pour les réexaminer.

**Tri automatique** dans la barre d'outils trie tout un périmètre en une passe.

1. Choisissez le périmètre : tous les groupes, ou seulement rafales / similaires / scènes, éventuellement un album ou une fenêtre de dates.
2. Réglez la **rigueur** (plus haut garde moins de photos par groupe).
3. Prévisualisez. Chaque groupe garde sa meilleure photo plus tout ce qui se trouve dans la marge de rigueur (au moins un minimum par groupe), et rejette le reste.
4. Confirmez. Les rejets sont enregistrés, les photos conservées sont marquées **Conservées**, et My Taste en apprend.

- L'aperçu est une **simulation** : rien n'est écrit.
- Un album **Coups de cœur** facultatif rassemble la meilleure photo de chaque groupe dont le score atteint au moins `auto_cull.highlights_min`.
- Un badge « meilleure photo dans ce groupe » signale les groupes où le tri automatique garderait une autre vue que la tête actuelle.
- Quand une tête de classement des photos à conserver est entraînée et passe son seuil de précision, elle choisit la photo à garder (`keeper_prob`). Sinon l'heuristique habituelle le fait.
- Le bouton est masqué dans les granularités à garder entières. Dans un périmètre mixte, les bracketings sont décidés en premier.
- Configurez avec le bloc [`auto_cull`](CONFIGURATION.md#tri-automatique) (`POST /api/culling/auto`). Lancez-le depuis le terminal avec `python facet.py --auto-cull` — voir [Tri en ligne de commande](COMMANDS.md#tri-en-ligne-de-commande).

**L'élagage des bracketings redondants** (`trim_brackets`, désactivé par défaut) est la seule façon dont le tri automatique réduit jamais une série. Quand l'exposition de référence d'un bracketing n'écrête ni les ombres ni les hautes lumières, les vues latérales n'apportent rien, donc seule la vue de référence est gardée. Les séries dont l'écrêtage de référence n'a jamais été mesuré sont laissées telles quelles.

### Mode plan de l'assistant

Quand un assistant connecté via [Agents IA (MCP)](AGENTS.md) prévisualise un tri automatique (`auto_cull`, ou `ui_show_culling_plan`), votre onglet ouvert charge ce plan sur `/culling`. C'est la chambre noire normale (loupe `Z`, comparaison 2 / 4 vues, focus peaking), avec les photos à garder du plan présélectionnées.

- Une bannière indique **Plan de l'assistant · x/y confirmés · Quitter**.
- Chaque groupe a une puce comme **#3 · raison · garder 2 / rejeter 1 suggérés**. Une puce d'en-tête bleue est la note de l'assistant sur le groupe.
- Un point sur une vue signifie que vous l'avez modifiée par rapport au plan.
- Un badge en pointillés **Assistant : garder** / **Assistant : rejeter** est la suggestion de l'assistant, avec sa raison dans l'infobulle. Cliquez dessus (ou Entrée/Espace) pour l'appliquer ; vous confirmez toujours le groupe.
- Confirmez groupe par groupe comme d'habitude, avec le compte à rebours et **Annuler**. Les confirmations en mode plan n'ajoutent jamais à un album de coups de cœur.
- Un groupe de rafale ou de similaires confirmé quitte le plan. Un groupe de scène confirmé n'est pas enregistré, donc l'aperçu suivant peut le proposer à nouveau.
- Confirmer une rafale ne rejette que les membres affichés ; les membres hors de l'album ou de la fenêtre de dates ne sont pas touchés.
- Le tri et le seuil sont verrouillés. Déplacer le curseur de rigueur ou changer la **plage de dates** replanifie ; vos inversions et groupes confirmés sont conservés. **Toutes les dates** peut atteindre le plafond du plan (`plan_truncated`).
- **Quitter**, ou changer le regroupement, le périmètre ou le tri, sort du mode plan. Quitter `/culling` et revenir le restaure ; recharger l'abandonne.
- Si la bibliothèque a changé depuis l'aperçu, une notification indique que le plan est périmé. Les groupes trop volumineux sont écartés et comptés dans une notification.

L'assistant lit votre progression avec `ui_get_context` (`culling` : groupes confirmés, en attente et modifiés) et n'applique rien depuis l'onglet lui-même. Voir [Mode plan sur `/culling`](AGENTS.md#les-résultats-saffichent-dans-votre-onglet).

### Plein écran

Appuyez sur **`F`** (ou la bascule de l'en-tête) pour trier en plein écran sans interface. Appuyez sur `F` ou `Échap` pour quitter.

Appuyez sur **`S`** (ou le bouton de pile de l'en-tête) pour empiler le groupe ouvert avec la vue ciblée comme couverture. Les décisions ne sont pas touchées et Annuler est proposé. Non proposé pour les groupes contenant des vues de bracketing ou de panorama, ou une photo déjà dans une pile.

### Loupe / zoom touche Z

Appuyez sur **`Z`** en vue simple pour basculer une loupe (ajusté ↔ 2× ; molette ou `+`/`-` jusqu'à 800 %). Au-delà de l'ajustement, le volet charge le `/image` pleine résolution, pour que vous jugiez la netteté sur les vrais pixels. Les miniatures font 640 px et la vue ajustée est un rendu jusqu'à 1920 px ; la loupe va au-delà.

- Sur la bande de contacts des Scènes, `Z` bascule une loupe au survol avec un curseur de zoom.
- Les volets montrent d'abord la miniature stockée, puis passent au rendu net. Les vues suivante et précédente sont préchargées (sauf avec l'économiseur de données).
- Un rendu qui ne peut pas démarrer en 5 s est remplacé par la miniature pendant 60 secondes.

**Loupe au survol de la chambre noire.** Une loupe ronde suit le curseur sur la vue principale, chaque volet de comparaison et les gros plans de visages, en montrant des pixels pleine résolution. Une bascule de la barre d'outils l'active ou la désactive (activée par défaut, enregistrée par navigateur). Elle se met en pause quand la vue est zoomée au-delà de l'ajustement, fonctionne en plein écran et suit `←`/`→`.

### Badges par visage

Dans la visionneuse du tri, chaque visage porte ses propres badges : yeux ouverts/fermés, mauvaise expression et confiance de détection. Vous voyez quel visage d'une photo de groupe a les yeux fermés. Récupérés par groupe avec `POST /api/culling-group/faces`.

**Panneau des visages.** Les vignettes de visages sont colorées en vert / orange / rouge d'après leurs scores d'yeux ouverts et de sourire.

- Les curseurs **Yeux** et **Sourire** règlent ce qui compte comme clignement ou expression faible. Ils partent de `face_detection.eyes_closed_max` et `face_detection.poor_expression_min` (tous deux `4.0` par défaut).
- **Taille** (64–256 px, par pas de 16, `112px` par défaut) redimensionne les vignettes. Les valeurs des curseurs sont enregistrées par navigateur.
- Après avoir utilisé un curseur à la souris, les touches fléchées reviennent à la chambre noire (`←`/`→` vue, `↑`/`↓` garder/rejeter). Passez à un curseur avec Tab pour l'ajuster au clavier.

**Bande de gros plans du sujet (groupes sans visage).** Pour les groupes sans visages significatifs (faune, macro, produits), la chambre noire montre côte à côte le sujet principal de chaque vue, recadré d'après le cadre de sujet BiRefNet. Chaque recadrage a un badge de netteté (10 = la plus nette du groupe) et un anneau vert / ambre / rouge. Cliquez sur un recadrage pour aller à cette photo. Aucun modèle ne s'exécute (`POST /api/culling-group/subjects`). Pour une bibliothèque existante, lancez d'abord `python facet.py --recompute-saliency` (GPU) ; d'ici là la bande n'apparaît pas.

**Sujet clé (cible du zoom + personne clé).** Zoomer (**`Z`**, double-clic ou premier cran de molette) se place sur le sujet clé de la vue plutôt que sur le centre : son meilleur visage, ou le cadre du sujet s'il n'en a pas. Dès que vous déplacez ou zoomez une vue vous-même, Facet cesse de la recadrer. Une personne nommée qui l'emporte reçoit une pastille de nom ambre dans la bande des visages. Les personnes nommées à mi-distance l'emportent sur de plus grands inconnus ; un minuscule visage d'arrière-plan ne gagne pas. Rien n'est stocké. Les cadres sont des fractions de l'image entière (`normalized_frame_xyxy`). Points d'accès : `POST /api/photos/key_subjects`, `GET /api/photo/key_subject`.

**Comparaison synchronisée (2 / 4 vues).** Les boutons Simple / Comparer 2 / Comparer 4 de l'en-tête changent de vue. En mode comparaison, tous les volets partagent un même panoramique/zoom, vous comparez donc exactement le même recadrage. Un double-clic bascule ajusté ↔ zoom. À l'ajustement, chaque volet montre `/thumbnail?size=1920` ; zoomé, il charge le `/image` pleine résolution. Le pincement tactile n'est pas encore branché ; utilisez la molette de la souris.

**Glisser pour garder ou rejeter (tactile).** Sur un appareil tactile, glissez la vue vers la droite pour garder ou vers la gauche pour rejeter. Elle s'incline et se teinte de vert (GARDER) ou de rouge (REJETER).

- Au-delà de 35 % de la largeur (au moins 48 px), relâcher valide la même décision que `↑` / `↓` et passe à la vue suivante. En deçà, elle revient en place.
- Un glissement vertical est ignoré.
- Chaque glissement affiche **Annuler**, qui restaure la décision et revient à cette vue.
- Uniquement en vue simple, à l'échelle ajustée, avec un doigt ou un stylet. Une indication d'une ligne s'affiche jusqu'à ce qu'elle soit fermée.

**Aperçu du rendu édité.** En vue simple, le menu **palette** liste « Original » plus chaque style darktable configuré, pour que vous triiez sur le rendu développé.

- Facet rend l'original via darktable-cli (`--style`, borné à `preview_max_edge`). En cas d'échec, il revient à Original.
- Le style reste pour le groupe courant et se réinitialise quand vous rouvrez la chambre noire.
- Affiché seulement quand un style est configuré **et** que darktable-cli est trouvé. Les styles doivent exister dans la configuration darktable de l'utilisateur qui exécute la visionneuse.
- Les rendus sont mis en cache sur disque.
- Point d'accès : `GET /api/photo/cull_preview?path=&style=` (édition). Configurez via [`raw_processor.darktable.cull_styles`](CONFIGURATION.md#décodage-raw).

## Vue Scènes

Une vue en **lecture seule** de la bibliothèque sous forme de scènes chronologiques, dans l'ordre de l'histoire avec des en-têtes de date/moment et une loupe au survol. Ouverte à **tous les utilisateurs authentifiés**.

- Une nouvelle scène commence quand plus de `scenes.gap_minutes` s'écoulent entre deux prises (élargi sur les prises clairsemées). Les séquences très longues sont scindées.
- Ouvrez **Scènes** dans la navigation principale pour toute la bibliothèque, ou l'action **Afficher les scènes de cet album** d'un album dans la grille des Albums ; un sélecteur change d'album. L'entrée de navigation suit `viewer.features.show_scenes`.
- Les boutons Précédent et Suivant du navigateur restaurent l’album sélectionné. Si la première page ne se charge pas, utilisez **Réessayer** pour la recharger sans changer d’album.
- Chaque scène a un bouton **Trier cette scène** réservé à l'édition, qui ouvre le [Tri sélectif](#tri-sélectif) sur cette scène (`/culling?group_by=scene&album=&from=&to=`). Une fois tous les groupes de la scène confirmés, le Tri sélectif passe à la scène suivante de cette liste et l'indique ; après la dernière, il revient ici. Une confirmation qui échoue reste sur la scène.
- Quand les moments narratifs sont calculés, chaque scène est titrée d'après son moment principal, et `scenes.split_on_moment_change` peut scinder une séquence là où le moment change.
- Les scènes plus petites que `scenes.min_size` sont omises ; au plus `scenes.max_photos` photos se chargent.

Contrôlé par `viewer.features.show_scenes` (par défaut : `true`). Voir [Configuration — Scènes](CONFIGURATION.md#scènes) pour `gap_minutes`, `min_size`, `max_photos`, `max_scene_size`, `adaptive` et `adaptive_k`.

## Moments narratifs

Facet étiquette chaque photo avec l'activité qu'elle montre. Le vocabulaire **général** par défaut : fête, repas, plage, activité nautique, montagne, nature et faune, paysage urbain, site touristique, concert, sport, rassemblement, portrait, enfants, animaux de compagnie, vie nocturne, cérémonie, paysage, neige et hiver, intérieur, route et véhicule, ou `other`. Un vocabulaire `wedding` est disponible en option de genre.

- Il s'exécute localement, sans passe de modèle supplémentaire : la légende IA de chaque photo est comparée aux prompts textuels de chaque moment (l'embedding de l'image est utilisé quand il n'y a pas de légende). Un lissage temporel corrige les erreurs de lecture isolées.
- Un arbitre VLM facultatif (12gb/16gb/24gb) revérifie les images à faible confiance.
- Il **s'exécute automatiquement à la fin de chaque scan**. La première passe sur une bibliothèque existante encode chaque légende (GPU recommandé). Ré-étiquetez tout avec `python facet.py --recompute-moments`.
- Les moments apparaissent comme titres de scènes et comme filtre de galerie (`GET /api/photos?narrative_moment=beach`, options depuis `GET /api/filter_options/narrative_moments`).
- Le vocabulaire est configurable — voir [Configuration — Moments narratifs](CONFIGURATION.md#moments-narratifs).

**Confiance du moment.** Chaque étiquette a une confiance (`narrative_moment_confidence`). Les étiquettes en dessous de `viewer.moment_confidence_min` (par défaut `0` = jamais atténué) apparaissent atténuées avec « (incertain) » dans les en-têtes des Scènes et du Tri et dans l'infobulle. La confiance est aussi un tri (**Confiance du moment**, sous Contenu) et un filtre de plage 0–1 (`min_moment_confidence` / `max_moment_confidence`, section **Moments** de la barre latérale).

## Nettoyage des indésirables

Une file de revue rapide pour les captures d'écran, documents numérisés, reçus, mèmes et diapositives. Lancez `python facet.py --detect-junk` (il s'exécute aussi après chaque scan) pour remplir `junk_kind`. Quand il n'y a rien à examiner, la page indique ce que la file rassemble et donne cette commande pour vérifier dès maintenant toute la bibliothèque. Voir [Configuration — Nettoyage des indésirables](CONFIGURATION.md#nettoyage-des-indésirables).

Ouvrez **Nettoyage** dans la navigation (`/junk`, édition uniquement) :

- **Menu de type** — « Tous les types » et le nombre de candidats restants par type (`GET /api/filter_options/junk_kinds`), hors photos rejetées par cet utilisateur.

Le titre, Tout rejeter et le grossissement de la loupe sont visibles. Une décision non enregistrée est signalée ; le focus revient à la file après une décision ou Réessayer.

- **Nombre de candidates** — décroît au fil de vos décisions.
- **Conserver** — retire la photo de la file **définitivement** (`not_junk`) ; les exécutions ultérieures de `--detect-junk` l'ignorent.
- **Rejeter** — marque la photo rejetée (rien n'est supprimé).
- **Tout rejeter** — rejette chaque candidate chargée, après confirmation.
- **Loupe** — appuyez sur **`Z`** (ou la bascule de la barre d'outils) pour agrandir un texte fin.

Conserver et Rejeter restent visibles, avec des commandes nommées adaptées au tactile. Un échec de lecture affiche Réessayer plutôt qu’une file vide. Charger plus reprend la page échouée et tient compte des candidats déjà traités. Pendant le rejet de tous les candidats affichés, les décisions contradictoires sont désactivées. Changer de compte ou quitter la page arrête les lots suivants ; un lot déjà accepté par le serveur n’est pas annulé.

Les photos indésirables restent visibles dans la galerie normale. Filtrez-les avec `?junk_kind=<kind>` ou `?junk_kind=any` (exclut `not_junk`).

Contrôlé par `viewer.features.show_junk_sweep` (par défaut : `true`).

## Mode de comparaison par paires

Classez les photos en en jugeant deux à la fois ; les votes alimentent le réglage des poids. Ouvrez `/compare` (bouton Comparer dans l'en-tête). Nécessite un `edition_password` non vide (mono-utilisateur) ou le rôle `admin`/`superadmin` (multi-utilisateurs). La page s'ouvre sur l'onglet **Poids**.

### Onglet Comparaison A/B

Choisissez un gagnant, marquez une égalité ou passez. Une barre de progression compte jusqu'à 50 votes, avec les totaux A gagne/B gagne/égalité. Un filtre de catégorie délimite la session ; une liste déroulante de stratégie choisit les paires :

| Stratégie | Description |
|----------|-------------|
| `learning` | Par défaut. D'abord des paires variées, puis les paires sur lesquelles le classeur personnel est le plus en désaccord (les plus informatives) |
| `uncertainty` | Photos aux scores proches (les plus informatives) |
| `boundary` | Plage de score 6–8 (zone ambiguë) |
| `active` | Photos ayant le moins de comparaisons (garantit la couverture) |
| `random` | Paires aléatoires (référence) |

**Raccourcis clavier :**

| Touche | Action |
|-----|--------|
| `←` | La photo de gauche gagne |
| `→` | La photo de droite gagne |
| `T` | Égalité |
| `S` | Passer la paire |
| `Escape` | Fermer la fenêtre de remplacement de catégorie |

### Onglet Suggestions de poids

Compare les poids appris de vos votes avec les poids actuels, avec la précision du modèle avant/après et les 10 meilleures photos maintenant vs. après recalcul.

- **Appliquer** écrit les poids suggérés ; **Recalculer** recalcule les scores de la catégorie (tous deux en mode édition).
- **Appliquer** n'apparaît que lorsque la suggestion bat les poids actuels sur des comparaisons écartées (`suggest_changes`, le même test que `--optimize-weights`, voir [COMMANDS.md](COMMANDS.md)).
- Contrairement à `--optimize-weights`, **Appliquer** ne recentre pas le bonus de la catégorie, donc son score moyen peut bouger.

### Onglet Poids

Un curseur par métrique pour la catégorie sélectionnée, avec aperçu du score en direct. **Enregistrer** écrit `scoring_config.json` (avec une sauvegarde) ; **Recalculer les scores** l'applique ; **Réinitialiser** recharge les poids stockés.

### Onglet Instantanés

Enregistrez les poids actuels comme instantané nommé et restaurez n'importe quel instantané antérieur. Un instantané restaure aussi le bonus de la catégorie (`modifiers.bonus`). Les instantanés antérieurs à la 1.21, issus de `calibrate.py`, ou pour `others` n'ont pas de bonus et le laissent inchangé.

### Priorité des catégories et contextes de notation

Les catégories sont examinées par ordre de `priority` croissante ; la première qui correspond l'emporte. Voir [Évaluation des filtres](SCORING.md#fonctionnement-du-scoring) et [Contextes de notation](CONFIGURATION.md#contextes-de-notation). Deux outils réservés à l'édition modifient cela sans éditer `scoring_config.json` :

- **Priorité globale** — réordonnez l'ordre d'évaluation de base.
- **Contextes de notation** — préréglages (`default`, `action_stage`, `party_event`, `portrait_session`, `wildlife`, `landscape`, `motorsport`) qui promeuvent certaines catégories et en excluent d'autres, sans changer l'ordre global. Modifiez tout préréglage autre que `default` dans l'onglet **Contexte de notation** : glissez (ou montez/descendez) les catégories promues, basculez les exclusions, enregistrez. Une catégorie listée dans les deux l'emporte comme exclue. `label_key` et `suggest_from_moments` ne sont pas modifiables ici. Assignez un contexte par album (voir [Contexte de notation](#contexte-de-notation)) ou par photo (ci-dessous).

Aucun des deux ne recalcule les scores par lui-même. Ensuite, lancez un recalcul (`POST /api/scan/recompute`) et surveillez `GET /api/scan/recompute_status`. Quitter la vue arrête ses vérifications de progression, pas le recalcul en cours sur le serveur. Un scan ou un recalcul déjà en cours depuis un terminal bloque un nouveau lancement depuis la visionneuse. Avec `normalization.per_category` activé, un recalcul peut ne pas converger complètement — voir [Normalisation](CONFIGURATION.md#normalisation) et [Réordonner la priorité globale](CONFIGURATION.md#réorganiser-la-priorité-globale).

**Collisions de catégories** (`GET /api/stats/categories/overlap`) montre quelle catégorie de priorité supérieure capte les photos d'une catégorie. Par catégorie, il liste **Assignées**, **Correspond aux filtres** (si évaluée seule) et **Captées par une priorité supérieure** (`matched - assigned`, plancher à 0). **Principales paires en collision** classe les catégories par photos partagées. Le fourre-tout `default` est exclu, puisqu'il correspond à tout.

### Remplacement de catégorie

Réassignez la catégorie d'une photo depuis la vue de comparaison : modifiez le badge de catégorie, choisissez une catégorie, lancez « Analyser les conflits de filtres » pour voir quels filtres l'excluent, puis appliquez. Le remplacement est persistant : il survit aux recalculs jusqu'à ce que vous l'effaciez (`POST /api/comparison/override_category`, `POST /api/comparison/clear_category_override`).

La visionneuse de la photo a les mêmes actions sous **Définir la catégorie de notation…** / **Effacer le remplacement** (édition uniquement). Le chevron de la puce de catégorie ouvre **pourquoi n'est-ce pas une autre catégorie ?** : choisissez une catégorie et il liste les filtres qui excluent la photo et ce que chacun exigerait, par ex. *« Augmentez shutter_speed_max de 0.02 à 0.033 »*. Cela montre quand une catégorie est inatteignable pour une photo, ce qu'un réordonnancement ne peut pas corriger (`POST /api/comparison/suggest_filters`).

## Statistiques EXIF

La page Stats (`/stats`) a 5 onglets. Le résumé affiche le nombre de photos, de personnes et de visages ainsi que le score moyen ; les filtres sont aussi disponibles sur mobile. Les sélecteurs de **catégorie** et de **plage de dates** filtrent chaque graphique. Avec un [dossier](#filtre-par-dossier) ouvert dans la galerie, chaque graphique ne porte que sur ce dossier. En mode multi-utilisateurs, chaque utilisateur voit les statistiques de ses propres photos visibles.

### Onglets

| Onglet | Description |
|-----|-------------|
| **Équipement** | Boîtiers, objectifs et combinaisons (top 20 chacun) |
| **Paramètres de prise de vue** | Distributions d'ISO, d'ouverture, de focale, de vitesse d'obturation |
| **Chronologie** | Photos dans le temps |
| **Catégories** | Analyses par catégorie, gestion des poids et corrélations de scores |
| **Corrélations** | Graphiques de corrélation X/Y personnalisés avec regroupement. L’onglet s’ouvre sur les scores par année, et des graphiques suggérés (bruit selon l’ISO par appareil, score par catégorie, score par focale) remplissent le formulaire et s’affichent en un clic. Tant que vous ne modifiez pas le formulaire, un changement de filtre redessine le graphique ; après une modification, c’est le bouton d’actualisation **Charger les corrélations** qui le fait |

Dans **Corrélations**, modifier une option de requête efface le résultat précédent ; appuyez sur **Charger les corrélations** pour récupérer la nouvelle sélection avant d'exporter le CSV. Le graphique et le CSV décrivent la même sélection chargée. Changer le style ou le thème du graphique conserve cette sélection.

### Onglet Catégories

Quatre sous-onglets :

| Sous-onglet | Description |
|---------|-------------|
| **Répartition** | Nombre de photos par catégorie, scores moyens, histogrammes de distribution des scores |
| **Poids** | Comparaison par graphique radar (jusqu'à 5 catégories), carte thermique des poids et éditeur de poids (mode édition) |
| **Corrélations** | Carte thermique de corrélation de Pearson montrant comment chaque dimension influence l'agrégat, vue détaillée au clic |
| **Chevauchement** | Analyse du chevauchement des filtres montrant quelles catégories partagent des photos correspondantes |

Chaque graphique a un bouton `?` qui explique comment le lire ; une bascule dans la barre des sous-onglets affiche toutes les explications.

### Éditeur de poids (mode édition)

Dans le sous-onglet Poids, avec le mode édition activé :

1. Sélectionnez une catégorie dans la liste déroulante
2. Ajustez les curseurs de poids (un par métrique, la somme devrait être de 100 %)
3. Utilisez « Normaliser à 100 » pour équilibrer automatiquement
4. Développez la section Modificateurs pour ajuster les bonus/pénalités
5. L'**Aperçu de la distribution des scores** montre un histogramme avant/après en direct
6. Cliquez sur **Enregistrer** pour mettre à jour `scoring_config.json` (crée une sauvegarde horodatée)
7. Cliquez sur **Recalculer les scores** (apparaît après l'enregistrement) pour appliquer les poids à cette catégorie

## Raccourcis clavier (galerie)

Les raccourcis à touche unique sont inactifs quand le focus est dans un champ de texte, un menu ou une liste.

| Touche | Action |
|-----|--------|
| `←` `→` `↑` `↓` | Déplace le repère de photo courante entre les cartes (colonnes de la grille et rangées de la mosaïque) |
| `Shift` + `←` `→` `↑` `↓` | Étend ou réduit la sélection jusqu'à la photo atteinte ; les photos déjà sélectionnées le restent |
| `PageUp` / `PageDown` | Monte ou descend d'un écran de photos, dans la même colonne ; avec `Shift`, étend la sélection |
| `Enter` | Ouvre la photo ciblée |
| `Space` | Sélectionne / désélectionne la photo ciblée |
| `Ctrl+A` / `Cmd+A` | Tout sélectionner — toute la vue filtrée à partir d'une sélection vide, sinon les photos chargées |
| `Escape` | Efface la sélection (en mode panneau latéral, libère aussi la photo retenue) |
| `Click` | Ouvre la photo (bascule la sélection en mode de sélection) |
| `Shift+Click` | Sélectionne une plage de photos entre la dernière sélectionnée et celle cliquée, en mode de sélection |
| `Shift+F10` / `Menu` | Ouvre le menu contextuel de la carte de photo ciblée (le clic droit fait de même) |
| `1`–`5` | Note la photo ciblée de 1 à 5 étoiles (mode édition) |
| `K` | Garde la photo ciblée (mode édition) |
| `F` | Met en favori / retire des favoris la photo ciblée (mode édition) |
| `X` ou `0` | Rejette / annule le rejet de la photo ciblée (mode édition). Sur une carte faisant partie d'une sélection de deux photos ou plus, rejette plutôt toute la sélection, avec [Annuler](#annuler) quand toutes les photos sont chargées et qu'il y en a au plus 500 |
| `/` | Place le focus dans la recherche de la collection ; l’affiche d’abord sur un écran étroit |
| `S` | Ouvre l'éditeur de piles pour la sélection explicite (mode édition ; réassignable, peut rester non assignée) |
| `Ctrl+Maj+S` / `Cmd+Maj+S` | Empile aussitôt la sélection explicite non empilée dans l’ordre de sélection, la première photo servant de couverture (mode édition ; les membres de piles existantes ouvrent l’éditeur) |
| `A` | Ajoute la sélection, ou la photo ciblée quand rien n'est sélectionné, à un album : tapez pour le trouver, `Enter` ajoute (mode édition) |
| `L` | Modifie les tags manuels de la sélection, ou de la photo ciblée quand rien n'est sélectionné (mode édition) |
| `Ctrl+Z` / `Cmd+Z` | Annule la dernière modification : actionne la barre de notification [Annuler](#annuler) tant qu’elle est affichée ou annule une décision de tri dont le compte à rebours est en cours, sauf si vous avez noté, marqué ou empilé des photos depuis ; sinon, annule la modification la plus récente de l’[Historique des modifications](#historique-des-modifications), sans jamais passer à une plus ancienne, sauf s’il n’en reste aucune photo (toutes les pages ; l’historique en mode édition uniquement ; pas dans les champs de texte ni les dialogues) |
| `Ctrl+Shift+Z` / `Cmd+Shift+Z` | Rétablit la dernière modification annulée depuis l’[Historique des modifications](#historique-des-modifications) (toutes les pages, mode édition ; pas dans les champs de texte ni les dialogues) |
| `B` | Affiche / masque la barre latérale de filtres |
| `V` | Parcourt les dispositions grille, mosaïque et liste |
| `I` | Affiche / masque le panneau des détails de la photo, dans une fenêtre assez large |
| `T` | Change l'endroit où s'ouvrent les détails : survol, clic, panneau latéral, désactivés |
| `H` | Affiche une photo par rafale, ou toutes les vues |
| `Shift+H` | Affiche les clignements, rafales, doublons, bracketings et panoramas masqués, ou les masque à nouveau |
| `Ctrl+K` / `Cmd+K` | Recherche des actions et des pages (sur chaque page dotée du menu principal) |
| `G`, puis `G` `P` `A` `M` `C` `S` | Va à la galerie, aux personnes, aux albums, à la carte, au tri ou aux statistiques (sur chaque page dotée du menu principal ; appuyez sur la deuxième lettre dans les 1,5 seconde) |
| `?` | Affiche la référence des raccourcis clavier (sur chaque page, albums partagés compris ; aussi dans menu utilisateur → Aide) |

**Avancer après enregistrement**, dans les options d’affichage, est désactivé par défaut. Activez-le pour passer à la photo suivante après l’enregistrement réussi d’une note ou d’un raccourci de conservation ou de rejet. Ce choix vaut pour la session en cours ; changer de photo, de collection ou de compte pendant l’enregistrement empêche l’avancement automatique.

**Réassigner les touches.** Menu utilisateur → **Personnaliser les raccourcis** présente les actions par groupe. Cliquez sur une action et appuyez sur une nouvelle touche (`Esc` ou `Tab` annule). Les chiffres, `Space` et `?` sont réservés, et une touche déjà utilisée par une autre action de la même page est refusée. `G` fonctionne sur toutes les pages et ne peut pas devenir `R`, `S`, `T`, `X` ou `Z` : les pages de comparaison et de tri utilisent ces touches. Une action affichée avec `Shift` le garde : seule sa lettre change. Les touches nommées, les combinaisons avec `Ctrl` / `Cmd` et les lettres après `G` ne peuvent pas être changées. Si une mise à jour apporte une action dont vous utilisez déjà la touche, votre choix reste et la nouvelle action commence *Non attribué*. **Tout réinitialiser** restaure les valeurs par défaut. L'association est enregistrée par navigateur (`localStorage`). Les infobulles, la recherche d'actions et la référence `?` montrent toujours les touches en vigueur.

**Rechercher des actions et des pages.** `Ctrl+K` (`Cmd+K` sur Mac) ouvre la liste de ce que vous pouvez faire maintenant : les actions de la page ouverte, celles des photos sélectionnées et les pages du menu, chacune avec sa touche. Tapez un ou plusieurs mots, choisissez avec `↑` `↓` et appuyez sur `Enter`. Les actions impossibles pour l'instant n'y figurent pas : en lecture seule, aucune ne modifie les photos.

**Albums partagés, chambre noire et diaporamas.** Un album partagé n'a pas de menu principal : `Ctrl+K` et `G` n'y font rien, et la référence `?` n'y liste que les touches qui fonctionnent. La chambre noire du tri et un diaporama ont leurs propres touches ; `Ctrl+K`, `G` suivi d'une lettre et `?` n'y fonctionnent donc pas : dans la chambre noire, `G` affiche la grille de composition et `S` empile le groupe. La référence `?` liste ces touches sous *Chambre noire* et *Diaporama*.

**Photo courante.** La photo sur laquelle agissent les touches de note, de favori et de rejet a un contour de 4 px ; les autres cartes conservent leur luminosité normale. Rien n'est marqué tant que vous ne vous placez pas sur une photo. Cliquer sur une photo y déplace le repère. Quand une touche change ce que montre la grille, comme `H`, le repère reste sur sa photo, ou passe à la plus proche si elle n'est plus affichée. Revenir d'une photo laisse le repère sur la dernière consultée. L'indication de carte ciblée n'apparaît qu'en mode édition avec `viewer.features.show_rating_controls` activé.

**Sur la page de photo**, `1`–`5`, la touche de favori et la touche de rejet (`F` et `X` par défaut ; `0` rejette aussi) agissent sur la photo ouverte, en mode édition avec `viewer.features.show_rating_controls` activé. Les notes et favoris restent sur la photo actuelle. Conserver/Rejeter dans une file de révision de la galerie actualise la file et ouvre la prochaine photo disponible, ou revient à la galerie s’il n’en reste aucune. Les photos de la chronologie n’avancent pas ainsi. Utilisez `←` `→` pour naviguer manuellement (hors chronologie, ils parcourent d’abord le groupe ou la pile de la photo ouverte), ou `↑` `↓` sur grand écran. La référence `?` les liste sous *Vue photo*.

| Touche sur la page de photo | Action |
|-----|--------|
| `[` / `]` | Photo précédente / suivante du groupe de la photo ouverte, ou de sa pile ; s'arrête aux deux bouts |
| `O` | Passe d'une retouche IA à l'original, et inversement |
| `Z` | Zoome aux pixels réels, ou revient à la vue ajustée |
| `+` / `-` | Zoome / dézoome |
| `Shift+F` | Change l'affichage des cadres de visage : au survol, toujours, désactivés |
| `Backspace` | Revient en arrière |

Utilisez **Copier l’image** pour copier un rendu PNG à coller dans une autre application. Les pixels sont copiés, pas le fichier original ni ses métadonnées ; utilisez Télécharger pour obtenir l’original. Quand le RAW est affiché, c’est le rendu du RAW qui est copié. Le presse-papiers nécessite un navigateur compatible et une connexion sécurisée.

## Annuler

Les changements groupés de favori/rejet/note et les confirmations différées de tri affichent une barre de notification avec **Annuler** pendant environ 7 secondes. `Ctrl+Z` / `Cmd+Z` l’actionne tant qu’elle est affichée ; dans un champ de texte, la touche garde son rôle habituel. Elle annule aussi une décision de tri dont le compte à rebours est en cours, la plus récente d’abord. Si vous avez noté, marqué ou empilé des photos depuis, la touche annule d’abord ces modifications depuis l’[Historique des modifications](#historique-des-modifications). Sans barre ni compte à rebours, elle annule aussi depuis l’historique.

- Les changements groupés d’indicateurs s’appliquent aussitôt. **Annuler** est proposé jusqu’à 500 photos, et pas si le changement groupé n’a rien modifié.
- Annuler un changement groupé restaure son entrée de l’[Historique des modifications](#historique-des-modifications), tout ou rien. L’annulation est refusée, sans rien écrire, si l’une des photos a changé depuis. `Ctrl+Shift+Z` / `Cmd+Shift+Z` rétablit le changement.
- Les confirmations de tri sont différées : le groupe disparaît aussitôt, mais rien n’est enregistré avant la fin de la fenêtre d’annulation.
- Annuler cette confirmation différée empêche son écriture ; ce n’est pas une annulation après validation de l’écriture.
- Les modifications de [tags manuels](#tags-manuels) ne sont pas annulables.

Pour des changements plus anciens, voir l’[Historique des modifications](#historique-des-modifications).

## Application web progressive

Les builds de production peuvent être installées sur l'écran d'accueil. La coque de l'application se charge hors ligne ; les miniatures et les autres images de la bibliothèque ne sont pas mises en cache hors ligne. Avant de réutiliser une copie stockée, le navigateur la revalide auprès du serveur, si bien qu'une session révoquée ne peut pas la recharger ; une image déjà affichée dans un onglet ouvert peut y rester visible jusqu'au rechargement de l'onglet. Les réponses de l'API ne sont jamais mises en cache, sauf les paquets de traduction. Après une mise à niveau, les onglets ouverts passent d’eux-mêmes à la nouvelle version : l’application la cherche au démarrage, lorsque son onglet est de nouveau affiché et toutes les 10 minutes. Une page que personne n’a touchée depuis son chargement se recharge aussitôt. Une page en cours d’utilisation n’est jamais rechargée sous vos yeux : la nouvelle version s’applique à votre prochain passage à une autre page par le menu principal, sauf si quelque chose en mémoire risque d’être perdu, comme une sélection, une galerie que vous avez fait défiler, un filtre posé sur une autre page ou un téléchargement en cours. D’ici là, l’en-tête de la page affiche une icône de mise à jour qui recharge la page.

> **Remarque :** le navigateur revalide chaque image auprès du serveur avant de la réutiliser ; après une déconnexion ou une session révoquée, une copie stockée n'est donc plus affichée. Les octets déjà livrés ne sont pas effacés : les comptes qui ne doivent pas voir les photos les uns des autres ne devraient toujours pas partager un profil de navigateur.

## Mobile

Sur téléphone, l'en-tête affiche toujours le bouton de menu, et le titre nomme la page courante. Les barres du bas des pages partagent la même rangée de 56 px (hauteur, marge intérieure et espacement) ; celles de Tri et de Nettoyage passent sur d’autres rangées quand leurs commandes ne tiennent pas. Sur Albums et Personnes, leurs boutons portent des libellés à partir de 768 px de large. Sur **Personnes**, **Mettre à jour les visages** se place au-dessus des onglets sur téléphone.

Sur petits écrans, la barre de sélection flottante affiche des boutons tactiles pour effacer la sélection, comparer (dès deux photos sélectionnées) et, en mode édition, Conserver et Rejeter, plus un bouton **Actions**. **Actions** ouvre une feuille du bas qui reprend le menu Actions du bureau dans le même ordre, chaque sous-menu devenant une section titrée : comparer, tout sélectionner et inverser ; **Revue** (Conserver, Rejeter, favori, réinitialiser la décision, 1 à 5 étoiles, effacer la note) ; **Ajouter à un album** ; **Marquer comme série** ; **Modifier les métadonnées** ; **Télécharger** (une section seulement quand des profils darktable existent) ; puis empiler, copier les noms, exporter, trier vers un dossier, actualiser, retirer de Facet et supprimer. Une commande que la sélection ne peut pas utiliser est désactivée, avec la raison en dessous. Quand la sélection ne tient pas dans l'espace de comparaison, le bouton de comparaison reste désactivé et une note indique les limites.

## Cadre photo / Kiosque

Les cadres photo connectés, les tableaux de bord Home Assistant et les affichages de type ImmichFrame / Immich-Kiosk peuvent récupérer vos meilleures prises sans connexion. Il n'y a **aucune interface client** : les appareils appellent les points d'accès avec un **jeton de cadre** de longue durée issu du bloc de configuration `frame`. Avec `frame.tokens` vide (la valeur par défaut), la fonctionnalité est désactivée et chaque point d'accès renvoie 404.

- **Ce qui est affiché.** Les photos viennent de toute la bibliothèque, pas des dossiers d'un seul utilisateur. Les photos rejetées, indésirables et avec clignement sont exclues, tout comme celles mises à la corbeille, déplacées ou disparues. `frame.min_aggregate` (7.0 par défaut) fixe le plancher de score ; `frame.favorites_only` et `frame.categories` restreignent davantage.
- **Variété.** Les photos sont un échantillon aléatoire pondéré par le score, pour que vous voyiez de bonnes prises différentes plutôt que toujours les mêmes.
- **Aucun chemin de fichier.** Chaque photo est adressée par un identifiant signé opaque, si bien qu'un détenteur de jeton ne peut pas savoir où se trouvent vos fichiers ni parcourir d'autres lignes.

| Point d'accès | Renvoie | Cache |
|----------|---------|-------|
| `GET /api/frame/photos?token=&count=` | `{photos: [{id, caption?, date_taken?, width, height}]}` — `count` plafonné à `frame.max_count` (100 par défaut), vaut par défaut `frame.count` (20) | — |
| `GET /api/frame/image/{id}?token=&max_edge=` | le JPEG de la photo — original réduit à `max_edge` (plafonné par `frame.max_edge`, 1920 par défaut, et par le plafond avec lequel l'identifiant a été émis), ou la miniature stockée si l'original est inaccessible | immuable longue durée |
| `GET /api/frame/next?token=` | un JPEG sélectionné au hasard, différent à chaque appel — pour les cadres simples et Home Assistant | `no-store` |

### Générer un jeton

Un jeton est n'importe quelle chaîne de votre choix. Utilisez-en une longue et aléatoire et traitez-la comme un mot de passe :

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Ajoutez-le à `frame.tokens` dans `scoring_config.json`. Listez-en un par appareil ; retirez-en un pour le révoquer :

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

### Recette Home Assistant

`/api/frame/next` fonctionne comme [caméra générique](https://www.home-assistant.io/integrations/generic/) Home Assistant ; chaque rafraîchissement tire une nouvelle prise :

```yaml
camera:
  - platform: generic
    name: Facet Frame
    still_image_url: "http://facet.local:5000/api/frame/next?token=Xu8w…your-random-token…"
    verify_ssl: false
    framerate: 0.05  # rafraîchit toutes les ~20 s
```

Ajoutez la caméra à une carte Picture Glance / Picture Entity pour obtenir un cadre photo qui se met à jour tout seul.

Pour un client de type **ImmichFrame** qui gère son propre diaporama, interrogez `GET /api/frame/photos?token=…&count=30` pour obtenir les identifiants, puis récupérez chacun avec `GET /api/frame/image/{id}?token=…&max_edge=1920`. Un identifiant ne change que si l'aperçu de la photo ou `frame.max_edge` change, et les images sont mises en cache longtemps, donc chaque photo n'est téléchargée qu'une fois.

## Envoi automatique depuis le téléphone

Poussez les photos de votre téléphone vers Facet. Un petit serveur **WebDAV** sur `/dav` permet à PhotoSync (ou à tout client WebDAV) d'envoyer vers un **répertoire de dépôt**. Placez ce dépôt dans un répertoire scanné et lancez `facet.py --watch` dessus : chaque photo est notée dès son arrivée.

- **Identifiants séparés.** L'accès utilise HTTP Basic avec un identifiant d'appareil partagé du bloc `upload` (`upload.username` / `upload.password`), pas un compte utilisateur.
- **Désactivé par défaut.** `/dav` renvoie **404** tant que `upload.username`, `upload.password` et `upload.inbox_dir` ne sont pas tous définis.
- **Confiné au dépôt.** Rien en dehors de `upload.inbox_dir` n'est accessible. Les fichiers sont plafonnés à `upload.max_file_mb` (500 par défaut).
- **Méthodes :** `OPTIONS`, `PROPFIND` (profondeur 0/1), `MKCOL`, `PUT`, `MOVE`, `DELETE`, `GET`, `HEAD`. `LOCK`/`UNLOCK` ne sont pas implémentées ; les applications d'envoi fonctionnent sans.

### Configuration

```json
"upload": {
  "username": "phone",
  "password": "…a-long-random-shared-secret…",
  "inbox_dir": "/photos/inbox",
  "max_file_mb": 500
}
```

Gardez `inbox_dir` sous un répertoire scanné pour que `--watch` voie les envois :

```bash
python facet.py /photos --watch
```

### Recette PhotoSync

1. Dans PhotoSync, ajoutez une configuration **WebDAV** (Configurer → Ajouter une configuration → WebDAV).
2. **URL / Serveur** : `http://<host>:5000/dav/` (`https://` derrière un reverse proxy).
3. **Nom d'utilisateur / Mot de passe** : vos `upload.username` / `upload.password`.
4. **Dossier cible** : la racine (`/`) pour le dépôt, ou un sous-dossier.
5. Sur l'hôte Facet, surveillez le dépôt pour que les envois soient notés :

   ```bash
   python facet.py /photos --watch
   ```

### Test rapide avec curl

```bash
curl -T photo.jpg -u phone:'…a-long-random-shared-secret…' http://<host>:5000/dav/photo.jpg
```

`201 Created` (ou `204 No Content` en cas d'écrasement) signifie que le fichier a atteint le dépôt ; `--watch` le note peu après. Sans `watchdog`, comme dans l’image Docker, ou si la visionneuse tourne sur une autre machine, `--watch` le trouve la prochaine fois qu’il liste les dossiers, dans les 10 minutes ([`--watch-poll`](COMMANDS.md#analyse)).

## Configuration

### Paramètres d'affichage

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

### Pagination

```json
{
  "viewer": {
    "pagination": {
      "default_per_page": 64
    }
  }
}
```

### Limites des menus déroulants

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

Augmentez `min_photos_for_person` pour masquer de la liste du filtre les personnes ayant peu de photos.

### Seuils de qualité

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

### Filtres par défaut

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

### Poids des coups de cœur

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

## Performances

### Grandes bases de données (50k+ photos)

Lancez ceci pour de meilleures performances :

```bash
python database.py --migrate-tags    # Requêtes de tags 10 à 50 fois plus rapides
python database.py --refresh-stats   # Précalcule les agrégations
python database.py --optimize        # Défragmente la base de données
```

`--migrate-tags` est une mise en place unique. Ensuite, les scans, `--recompute-tags`, `--recompute-tags-vlm` et `tag_existing.py` tiennent la table de tags à jour. Tant que vous ne l'avez pas lancé, les filtres de tags utilisent un repli plus lent. Relancer la commande remplace la table en une seule étape : les filtres et les listes de tags utilisent l'ancienne table jusqu'à ce que la nouvelle soit complète, même si l'exécution est interrompue.

Vérifiez le cache de statistiques (durée de vie de 5 minutes) avec :

```bash
python database.py --stats-info
```

### Index de la galerie et cache des comptages

Facet ajoute des index qui gardent rapides les pages et compteurs de la galerie sur de grandes bibliothèques. Sur une bibliothèque de 130k photos, ils ont fait passer la page par défaut d'environ 1,2 s à 26–38 ms avec le compte en cache, et environ 104 ms juste après un changement de la base de données.

- **Construits une fois, en arrière-plan.** Le premier démarrage de la visionneuse après une mise à jour construit les index manquants alors qu'elle sert déjà. Sur une bibliothèque de 130k photos, le plus gros index a pris 45 à 55 s à construire et environ 106 à 111 Mo de taille de base de données supplémentaire. Pendant l'écriture d'un index, les enregistrements sont brièvement refusés avec un message « réessayez dans un instant ». Un scan `python facet.py` ou une exécution de `python database.py` les construit d'abord à la place. Voir [DEPLOYMENT.md](DEPLOYMENT.md#démarrage-de-la-visionneuse-et-index-de-la-galerie) pour les écritures pendant la construction, l'arrêt, `--workers N` et Docker.
- **Les écritures deviennent légèrement plus lentes** : environ 0,5 à 0,7 ms de plus par ligne quand une colonne portée par ces index change.
- **Cache des comptages.** Les compteurs de la galerie sont mis en cache 5 minutes. Tout changement venant d'un processus du même hôte (y compris `--detect-junk` et `--recompute-*`) les rafraîchit.

## Points d'accès API

La référence de l'API HTTP se trouve dans [API.md](../API.md). La documentation interactive est servie sur `/api/docs` lorsque le visualiseur démarre avec `FACET_ENABLE_API_DOCS=1`.

## Photos JPEG XL

Facet analyse le JPEG XL (`.jxl`) grâce à la dépendance principale `imagecodecs`, incluse dans les installations standard et Docker. Aucun paquet supplémentaire n'est nécessaire ; les scans n'ignorent `.jxl` que si ce codec est indisponible.

- **Affichage.** Pour l’image en taille réelle, les navigateurs qui acceptent `image/jxl` reçoivent le fichier original ; les autres reçoivent un JPEG. Les miniatures de la galerie et l’image ajustée de la page photo sont des JPEG.
- **Métadonnées.** Les originaux restent en `.jxl`. Les modifications de revue vont dans des sidecars, pas dans le fichier.
- **Animations.** Seule la première image est utilisée.
- **Couleur.** Un JXL qui reconstruit un JPEG conserve son profil ICC et les aperçus sont convertis en sRGB. Pour un JXL natif, le profil de couleur intégré n'est pas disponible, donc les scores et aperçus de fichiers à gamut étendu ou HDR peuvent ne pas être fidèles en couleurs. Les téléchargements d'originaux conservent leur profondeur et leur profil.
- **Limites.** Le décodage vérifie la limite de pixels de Pillow avant d'allouer les pixels, et l'inspection des en-têtes de conteneur s'arrête à 4 096 boîtes. L'EXIF encodé et décompressé est limité à 16 Mio chacun ; un EXIF trop volumineux est ignoré et l'image reste lisible. Au plus cinq conversions JPEG sont mises en cache. Les fichiers aux canaux supplémentaires non pris en charge sont refusés.

## Dépannage

| Problème | Solution |
|-------|----------|
| Chargement de page lent | Lancez `--migrate-tags` et `--optimize` |
| Filtres qui n'apparaissent pas | Vérifiez `--stats-info`, lancez `--refresh-stats` |
| Filtre de personnes vide | Lancez `--cluster-faces-incremental` |
| Bouton Comparer absent | Définissez un `edition_password` non vide (mono-utilisateur) ou utilisez le rôle `admin`/`superadmin` (multi-utilisateurs) |
| Le mot de passe ne fonctionne pas | Vérifiez `viewer.password` (mono-utilisateur) ou le hachage du mot de passe (multi-utilisateurs) |
| Un utilisateur ne voit pas de photos | Vérifiez `directories` dans sa configuration utilisateur et `shared_directories` |
| Bouton Scan absent | Nécessite `viewer.features.show_scan_button: true` plus l'accès scan — voir [Déclenchement d'un scan](#déclenchement-dun-scan) |
| La recherche ne renvoie aucun résultat | Assurez-vous que les photos ont des données `clip_embedding` (lancez d'abord la notation) |
| La recherche indique que l'accélération Apple Silicon est occupée | Réessayez une fois la tâche de modèle en cours terminée |
| Critique VLM indisponible | Nécessite le profil 12gb/16gb/24gb, `viewer.features.show_vlm_critique: true` et une session d'édition |
| La carte n'affiche aucune photo | Lancez `--extract-gps` ; vérifiez que les photos ont des données GPS EXIF |
| Les légendes ne se génèrent pas | Nécessite le profil VRAM 12gb/16gb/24gb pour le légendage VLM |
| Chronologie vide | Assurez-vous que les photos ont des valeurs `date_taken` |
| Port 5000 occupé | Lancez `python viewer.py --port 5001` (ou définissez `PORT=5001`). Sous macOS, AirPlay Receiver utilise 5000 : choisissez un autre port ou désactivez-le dans Réglages Système → Général → AirDrop et Handoff. |

### Vérifier les repères manuels de visages enregistrés

Trouvez les photos dont les rectangles de visages enregistrés doivent être vérifiés. Dans la fenêtre Revue de la barre d'outils de la galerie, activez **Visages manuels à vérifier** (éditeurs). Ouvrez l'éditeur de visages d'une photo et ajustez puis enregistrez, ou supprimez, chaque rectangle signalé. La photo quitte alors la liste. Le filtre fonctionne dans les albums intelligents et les sélections de toute la vue, et s'affiche comme une puce amovible.

- La liste reflète le dernier scan ou la dernière vérification de l'éditeur, pas une surveillance de fichiers en direct. Les scans vérifient les photos avec marques manuelles même quand la détection de visages est désactivée.
- Ouvrir l'éditeur revérifie l'original et fait foi.
- Les marques reprises par un relink (`relink_unverified`) restent signalées jusqu'à un nouvel enregistrement dans l'éditeur.
- La revue ne modifie jamais les fichiers originaux. Les exports et mises à jour de la base de données de la visionneuse conservent le statut de revue.

## Correction de la date de prise de vue

Corrigez une horloge d'appareil erronée. En mode édition, choisissez **Corriger la date de prise de vue** depuis l'icône de calendrier près de la date de la photo, ou depuis la barre de sélection de la galerie. Jusqu'à 1000 photos visibles, « Tout sélectionner dans la vue » compris.

- **Décaler de** (par défaut) : choisissez **Plus tôt** ou **Plus tard** et saisissez Jours, Heures, Minutes et Secondes. Par défaut : 1 heure plus tard. Les boutons rapides −1 h, +1 h, −1 j et +1 j s'ajoutent au décalage.
- **Définir l'heure exacte** : saisissez la date et l'heure correctes. Avec une photo de référence (la photo ouverte, ou la première photo datée de la sélection ; pas pour « Tout sélectionner dans la vue »), le décalage en est déduit et appliqué à chaque photo sélectionnée. Sans référence (une photo sans date, « Tout sélectionner dans la vue », ou une sélection sans photo datée), la date et l'heure saisies ne vont qu'aux photos sans date de prise de vue exploitable ; les photos datées gardent la leur. Une photo seule sans date s'ouvre dans ce mode.
- Le décalage doit être non nul et d'au plus ±366 jours.
- Un résumé énonce le décalage (« 1 h 30 min plus tard ») ou l'heure définie, et l'aperçu montre les compteurs de photos modifiées/ignorées et les 20 premiers horodatages ancien/nouveau.
- **Appliquer la correction (N)** l'applique. Si quelque chose a changé entre-temps, une erreur propose **Aperçu** pour rafraîchir.

**Ce qui change.**

- L'heure de l'appareil est décalée telle quelle : aucune logique de fuseau horaire ni d'heure d'été.
- L'heure d'origine de l'appareil est conservée. Avant la première correction d'une photo, Facet la copie à part ; une correction ultérieure ne l'écrase jamais. Sur sa propre page, une photo corrigée affiche **Heure corrigée** avec la correction, par exemple **(+3m)**, et en dessous **Heure de l’appareil** (**non enregistrée** pour une photo corrigée avant que Facet ne la conserve, jusqu'à ce qu'un rescan la remplisse depuis le fichier ; il faut pour cela que le fichier contienne une autre date que la correction). Si une telle photo a été corrigée deux fois avant la mise à niveau, et que **Écrire les métadonnées dans le fichier** a été lancé entre les deux, son fichier contient la première correction et le rescan l'enregistre comme heure de l'appareil : Facet ne peut pas distinguer les deux. Le tableau d'aperçu donne l'heure de l'appareil de chaque photo.
- Le tri, les filtres, la chronologie, les scènes et les rafales utilisent l'heure corrigée.
- Seules les dates complètes `YYYY:MM:DD HH:MM:SS` ou `YYYY-MM-DD[T ou espace]HH:MM:SS` sont prises en charge. Un décalage ignore les dates inconnues, sans heure, avec fuseau/sous-seconde et invalides ; une heure exacte définie sans référence ne complète que celles-ci et ignore toute photo datée.
- Les dates corrigées survivent aux rescans et aux exports incrémentaux de la base de données de la visionneuse.
- **Utiliser la date du fichier** retire la correction et relit le fichier. Pas de date de fichier signifie une date de prise de vue inconnue. Quand le fichier contient l'une des corrections de la photo, parce que **Écrire les métadonnées dans le fichier** l'y a inscrite, la photo reçoit à la place l'heure de l'appareil enregistrée. Si aucune n'est enregistrée, elle garde cette correction comme date et l'heure de l'appareil reste inconnue. Une photo sans date avant sa première correction redevient sans date.
- Un décalage s'ajoute à l'heure que la photo a actuellement. Quand certaines photos sélectionnées portent déjà une correction, l'aperçu indique combien, car le décalage s'ajoute à leur correction précédente. Une heure exacte saisie pour une seule photo remplace son heure, il n'affiche donc pas cette remarque.
- Appliquer une correction n'écrit jamais l'original et ne change pas son horodatage de fichier. L'export XMP écrit `exif:DateTimeOriginal` ; **Écrire les métadonnées dans le fichier** l'écrit dans le XMP du fichier et ne touche pas à son EXIF `DateTimeOriginal`, l'heure de l'appareil.
- Toutes les heures de prise de vue sont des heures locales, au fuseau inconnu.
- Les groupes de rafales et de séries ne sont pas recalculés ; relancez la détection si vous avez besoin d'un nouveau regroupement.

Points d'accès : `POST /api/photos/capture_date/preview`, `POST /api/photos/capture_date/apply`, `DELETE /api/photo/capture_date?path=` — voir [API.md](../API.md).

## Historique des modifications

Passez en revue et restaurez vos modifications récentes dans toute la bibliothèque. En mode édition, ouvrez **Historique des modifications** depuis la navigation. Chaque entrée indique ce qui a changé et montre jusqu’à six de ses photos, qui s’ouvrent dans un nouvel onglet ; développez-la pour voir les champs modifiés photo par photo. Choisissez **Restaurer…**, puis **Restaurer** ou **Annuler**. Un conflit est signalé sur l’entrée concernée sans aucune écriture ; un échec de chargement propose Recharger au lieu de présenter un historique faussement vide.

- **Ce qui est enregistré :** GPS, dates de prise de vue, décisions de revue, étoiles, favoris et piles manuelles. Pas les tags manuels, les fichiers ni la reconnaissance de visages. Un groupe de tri confirmé forme une seule entrée, photos gardées et rejetées ensemble. L’annuler remet les marques, mais un groupe de rafale ou de photos similaires reste marqué comme examiné et ne revient pas sur la page de tri, contrairement à une scène, un bracketing ou un panorama. Ce que My Taste a appris de la confirmation est conservé aussi.
- Le GPS et les dates de prise de vue sont des valeurs partagées de la bibliothèque. Les décisions de revue, étoiles et favoris sont les vôtres.
- La liste d'activité de l'assistant est distincte.
- **Limites.** Les **50 dernières entrées par compte**, chacune jusqu'à **1000 photos et 1 Mio** de valeurs. Les actions de revue filtrées plus grandes sont scindées en parties ; une restauration en couvre une. Un remplacement de pile peut couvrir jusqu'à 2000 photos en une entrée.
- L'historique survit aux redémarrages et aux mises à jour incrémentales de la base de données de la visionneuse. Un export de visionneuse neuf/complet repart vide. Il ne se synchronise pas vers une autre base de données.
- **La restauration est tout ou rien.** Elle est refusée si la valeur d'une photo a changé depuis, même si elle est revenue en arrière. La modification de revue privée d'un autre compte ne bloque pas la vôtre. Les rescans, imports et Annuler peuvent aussi invalider des entrées plus anciennes. Les modifications annulées depuis l’historique ne comptent pas : après avoir annulé une modification plus récente, une modification plus ancienne des mêmes photos peut encore être restaurée, puis rétablie.
- Une entrée compte ses photos supprimées ou qui ne sont plus visibles pour vous ; la restauration porte sur les autres, et son message indique combien ont été laissées de côté. Une pile ou une photo regroupée revient entière ou pas du tout, et une entrée dont il ne reste aucune photo ne peut pas être restaurée.
- Une restauration ajoute sa propre entrée et marque l'originale comme restaurée.
- **Annuler et rétablir au clavier.** En mode édition, `Ctrl+Z` / `Cmd+Z` annule la modification la plus récente encore en place. Une barre Annuler affichée ou une décision de tri en compte à rebours passe d’abord, sauf si vous avez noté, marqué ou empilé des photos depuis. Les entrées ajoutées par une annulation sont ignorées. `Ctrl+Shift+Z` / `Cmd+Shift+Z` remet la dernière modification annulée. Une modification en cours d’enregistrement est d’abord enregistrée ; si cela échoue ou prend plus de 15 secondes, rien n’est annulé. Une nouvelle modification met fin à la chaîne de rétablissement, et `Ctrl+Shift+Z` ne fait rien tant qu’une barre Annuler est affichée ou qu’une décision de tri est en compte à rebours. Une entrée scindée en parties est annulée une partie par appui, et le message indique combien de photos il reste. Des appuis rapides sont exécutés l’un après l’autre ; une nouvelle modification écarte ceux qui attendent encore, pour qu’ils ne l’annulent pas. L’annulation et le rétablissement attendent le serveur 15 secondes au plus. Ensuite, les appuis en attente sont écartés, les nouvelles modifications sont enregistrées, et un message avec **Voir l’historique** dit que Facet ne sait pas si la modification a été annulée. Quand la modification la plus récente ne peut pas être restaurée, la touche ne change rien et ne passe pas à une modification plus ancienne : un message en donne la raison, et **Voir l’historique** ouvre cette liste. Seule une entrée dont il ne reste aucune photo est ignorée. Une modification de plus de 12 heures selon l’horloge du serveur, ou enregistrée par une ancienne version de Facet, ouvre cette liste à la place ; vous pouvez encore l’y restaurer. La galerie se rafraîchit après chaque restauration. **Annuler** dans la barre d’un changement groupé ou d’une pile compte aussi ici : un nouveau `Ctrl+Z` passe à la modification précédente, et `Ctrl+Shift+Z` remet la modification annulée. En lecture seule, les touches ne font rien.

### Traitement et reçus

Ouvrez **Reçus de traitement et d’export** depuis le sous-menu **Tâches et diagnostics** du menu utilisateur pour consulter les opérations d’arrière-plan prises en charge, leurs identifiants de reçu, leur état réel et leurs nombres d’éléments. Les tâches terminées avec des éléments inachevés restent signalées comme telles ; aucune position dans une file n’est inventée. L’annulation prend effet entre les fichiers. Réessayer relance l’opération prise en charge pour ses éléments en échec, pas une autre action. Un échec de lecture de l’état propose une récupération. Les exports de fichiers conservent leurs propres vérifications d’aperçu, de destination et de propriété ; les reçus décrivent les écritures déjà tentées, sans promettre que les écritures de fichiers distinctes sont globalement atomiques.

## Visages sans nom

Trouvez les visages non assignés et les groupes de personnes sans nom : `Filtres → Personnes → Visages sans nom` (`faces_need_names=true`). Utilisez + pour assigner un visage, ou nommez un groupe dans Personnes. Les photos sans visages détectés sont exclues.

Les utilisateurs en lecture seule peuvent parcourir ce filtre ; assigner ou nommer exige l'accès édition.

## Assigner des personnes

Le sélecteur **Assigner un visage à une personne** liste d'abord jusqu'à 12 personnes que vous avez récemment assignées dans ce navigateur (par identité connectée). Les autres personnes nommées suivent par nombre de visages dans les photos que vous pouvez voir. La recherche et la pagination couvrent tout le monde.

- Une personne ne devient récente qu'après une assignation réussie ou un enregistrement de visage manuel.
- Seuls les identifiants de personnes sont stockés localement. La déconnexion vide la liste.

## Actualiser les métadonnées et l'aperçu

Relisez les métadonnées d'une photo et reconstruisez son aperçu sans rescan complet. Les annotations manuelles, notes, visages et scores IA sont conservés. Les originaux ne sont jamais écrits. Réanalysez si des pixels modifiés nécessitent de nouveaux scores ou une nouvelle détection de visages.

- Jusqu'à 100 photos sélectionnées ; les sélections de toute la vue ne sont pas prises en charge.
- Les valeurs sources manquantes n'effacent pas les valeurs stockées. Sans `exiftool`, seul l'aperçu est rafraîchi.
- Un fichier RAW qui a perdu plus de 8 Ko depuis son analyse mais montre la même image n'est pas rafraîchi : il a probablement été tronqué par une copie interrompue. Copiez-le à nouveau. Si un programme a réduit le fichier complet, analysez son dossier avec `--force`.
- Le GPS et les dates manuels sont conservés.
- Refusé tant qu'un autre travail de bibliothèque s'exécute ; réessayez plus tard.
- Chaque photo est enregistrée séparément ; un nouvel essai traite les échecs.
- Jusqu'au prochain rescan, les histogrammes utilisent le nouvel aperçu et la recherche par similarité de couleur ignore la photo.
- Si l'image elle-même a changé, le prochain scan de son dossier note à nouveau la photo. D'ici là, aucune taille de fichier n'est affichée.
