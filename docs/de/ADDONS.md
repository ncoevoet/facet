# Add-ons

> 🌐 [English](../ADDONS.md) · [Français](../fr/ADDONS.md) · **Deutsch** · [Italiano](../it/ADDONS.md) · [Español](../es/ADDONS.md) · [Português](../pt/ADDONS.md) · [简体中文](../zh/ADDONS.md)

Ein Add-on ist ein eigenständiges Programm, das mit Ihrer Bibliothek arbeitet, etwa ein Werkzeug, das herausfindet, wo Fotos aufgenommen wurden. Sein Token erreicht nur die Werkzeuge, um die es gebeten hat, während das Token eines Assistenten jedes Werkzeug seiner Stufe erreicht. Facet startet, installiert und kontaktiert kein Add-on: Es läuft eigenständig und ruft `/mcp` auf.

## Verfügbare Add-ons

| Add-on | Was es tut | Stand |
|---|---|---|
| [astro-id](https://github.com/raysalem/astro-id) | Findet heraus, welchen Teil des Himmels ein Nachtfoto zeigt, und benennt die Sternbilder, Planeten, hellen Sterne und Deep-Sky-Objekte darin | Verfügbar, von raysalem (MIT-Lizenz) |
| [facet-merge](https://github.com/ncoevoet/facet-merge) | Fügt ein Panorama oder eine Belichtungsreihe, die Facet erkannt hat, zu einem neuen Foto zusammen. Die Originale liest es nur | Verfügbar, von ncoevoet (MIT-Lizenz) |

Ein Add-on ist kein Teil von Facet: Der Autor pflegt es und beantwortet Fragen dazu. Ein Platz in dieser Liste ist keine Sicherheitsprüfung.

### astro-id

Es fügt Tags wie `plate-solved` und `orion` hinzu, zeichnet die Namen über das Foto und kann den Ort speichern, den Sie für ein Foto festlegen. Es verlangt `photos.read`, `tags.write`, `annotations.write` und `gps.write`. Es braucht Facet ab 1.36.0, Python ab 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/) und [ASTAP](https://www.hnsky.org/astap.htm) mit der Sterndatenbank W08.

1. Laden Sie [astro-id](https://github.com/raysalem/astro-id) herunter und führen Sie in seinem Ordner aus:

   ```bash
   uv run astro-id setup      # downloads the star catalogues and looks for ASTAP
   uv run astro-id check      # says what is missing
   uv run astro-id facet install --facet-data "<folder that holds the database>"
   ```

2. Schalten Sie Add-ons ein und erstellen Sie sein Token wie unter [Ein Add-on installieren](#ein-add-on-installieren). Überspringen Sie dort Schritt 2: `facet install` hat das Manifest schon geschrieben.
3. Sehen Sie sich an, was es schreiben würde, und lassen Sie es dann schreiben:

   ```bash
   export FACET_URL=http://localhost:5000 FACET_TOKEN=YOUR_ADDON_TOKEN
   uv run astro-id facet sync --dry-run
   uv run astro-id facet sync
   ```

`uv run astro-id facet undo` entfernt die Tags und Himmelsbeschriftungen, die es geschrieben hat. Alles Weitere steht in der Anleitung von astro-id.

### facet-merge

Es öffnet auf Ihrem Computer eine Seite mit einer Vorschau jeder Belichtungsreihe und jedes Panoramas, fügt die von Ihnen gewählten in voller Größe zusammen und speichert das neue Foto neben seinen Aufnahmen. Es verlangt `photos.read` und `made_from.write`. Es braucht Facet ab 1.37.0, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Hugin](https://hugin.sourceforge.io/download/) und [ExifTool](https://exiftool.org/). Ist [darktable](https://www.darktable.org/install/) installiert, entwickelt es damit die RAW-Dateien.

1. Laden Sie die `.whl`-Datei der [neuesten Version](https://github.com/ncoevoet/facet-merge/releases/latest) herunter und installieren Sie sie:

   ```bash
   uv tool install ./facet_merge-<version>-py3-none-any.whl
   ```

2. Fügen Sie es zu Facet hinzu und erstellen Sie sein Token wie unter [Ein Add-on installieren](#ein-add-on-installieren). Sein Manifest ist [addon.json](https://github.com/ncoevoet/facet-merge/blob/master/addon.json), sein Ordner ist `addons/facet-merge`.
3. Speichern Sie das Token, prüfen Sie, ob etwas fehlt, und öffnen Sie dann die Seite:

   ```bash
   facet-merge token
   facet-merge check
   facet-merge serve
   ```

Ab Facet 1.38.0 und facet-merge 1.1.0 öffnet **Öffnen in…** bei einem Foto oder einer erkannten Reihe diese Seite mit nur dieser Reihe, solange `facet-merge serve` läuft. Wenn Sie von facet-merge 1.0.0 kommen, kopieren Sie dessen `addon.json` noch einmal: Die alte nennt die Seite nicht.

Um eine Zusammenführung zurückzunehmen, löschen Sie das neue Foto. Alles Weitere steht in der Anleitung von facet-merge.

## Ein Add-on installieren

1. Setzen Sie `addons.enabled` und `viewer.mcp.enabled` in `scoring_config.json` auf `true` und starten Sie den Viewer neu.
2. Legen Sie `addons/<id>/addon.json` in dem Ordner an, der die Datenbank enthält. Das Installationsprogramm eines Add-ons kann das übernehmen:

   ```json
   {
     "id": "my-addon",
     "name": "My add-on",
     "version": "1.0.0",
     "facet_api": 1,
     "permissions": ["photos.read", "gps.write"]
   }
   ```

3. Öffnen Sie **Add-ons** im Benutzermenü. Die Seite listet die installierten Add-ons mit dem auf, was jedes darf, und die von Facet abgelehnten mit dem Grund. Bei einer Einzelbenutzer-Installation ohne `viewer.password` öffnet sie sich auf dem Computer, auf dem Facet läuft, oder sobald die Bearbeitung entsperrt ist.
4. Lesen Sie, was das Add-on verlangt, klicken Sie dann auf **Token erstellen** und fügen Sie das Token in das Add-on ein. Es wird nur einmal angezeigt. Kann das Add-on Ihre Bibliothek ändern, entsperren Sie zuerst die Bearbeitung (legen Sie `viewer.edition_password` fest, falls es leer ist), oder melden Sie sich bei einer Mehrbenutzer-Installation als Admin oder Superadmin an.

   Ohne Browser fragen Sie Liste und Token selbst ab. Bei einer Mehrbenutzer-Installation nehmen Sie stattdessen das `$TOKEN` der Anmeldung unter [Token erstellen](AGENTS.md#token-erstellen):

   ```bash
   TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/edition/login -H 'Content-Type: application/json' -d '{"password": "YOUR_EDITION_PASSWORD"}' | jq -r .access_token)
   curl -s http://localhost:5000/api/addons -H "Authorization: Bearer $TOKEN"
   curl -s -X POST http://localhost:5000/api/mcp/tokens -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name": "My add-on", "level": "edition", "addon_id": "my-addon"}'
   ```

Hat das Add-on eine eigene Seite, führt **Öffnen** neben ihm dorthin, ebenso **Öffnen in…** bei einem Foto oder einer erkannten Reihe: siehe [Ein Foto in einem Add-on öffnen](VIEWER.md#ein-foto-in-einem-add-on-öffnen).

## Berechtigungen

| Berechtigung | Werkzeuge | Token-Stufe |
|---|---|---|
| `photos.read` | `status`, `search_photos`, `get_photo`, `filter_options`, `list_albums`, `get_thumbnail`, `contact_sheet`, `list_sets`, `get_set`, `semantic_search` | immer `readonly`, wenn es die einzige Berechtigung ist |
| `gps.write` | `status`, `set_location` | die angeforderte Stufe, wie bei einem Assistenten; `set_location` braucht `edition` |
| `dates.write` | `status`, `set_capture_dates` | wie oben; die Werkzeuge brauchen `edition` |
| `ratings.write` | `status`, `batch_set_rating`, `batch_set_favorite`, `batch_set_rejected` | wie oben; die Werkzeuge brauchen `edition` |
| `tags.write` | `status`, `add_tags`, `remove_tags` | wie oben; die Werkzeuge brauchen `edition` |
| `annotations.write` | `status`, `get_annotations`, `set_annotations`, `clear_annotations` | wie oben; `get_annotations` geht auch mit `readonly`, die anderen brauchen `edition` |
| `made_from.write` | `status`, `link_made_from` | wie oben; `link_made_from` braucht `edition` |
| `captions.write` | `status`, `set_caption` | wie oben; `set_caption` braucht `edition` |
| `albums.write` | `status`, `create_album`, `album_add_photos`, `album_remove_photos` | wie oben; die Werkzeuge brauchen `edition` |
| `sets.write` | `status`, `override_sequence`, `clear_sequence_override` | wie oben; die Werkzeuge brauchen `edition` |

- **Ohne `photos.read` erreicht eine Schreibberechtigung nur benannte Fotos.** Die Werkzeuge nehmen genaue `paths` an (für Overlays und Beschriftungen einen `path`), weder `filters` noch `target`, und die Vorschauen von `set_location` und `set_capture_dates` zeigen Anzahlen, aber keine `samples` (Pfade, alte Standorte und Aufnahmedaten). `set_caption` sagt nicht, ob die Beschriftung schon da war, und die Album-Werkzeuge nicht, wie viele Fotos das Album enthält.
- **Die Overlays eines Add-ons sind seine eigenen.** Mit `annotations.write` liest, speichert und entfernt es nur Overlays, deren `source` seine eigene ID ist, egal welche Berechtigungen es sonst hat. Es kann `source` weglassen.
- **Was Sie zurücknehmen können.** Standorte, Aufnahmedaten und Bewertungen stehen im Verlauf (`undo_change`). Er behält die letzten 50 Änderungen Ihres Kontos, die eines Add-ons eingeschlossen; viele Aufrufe verdrängen also ältere. Tags lassen sich nicht rückgängig machen, und `tags.write` kann jedes manuelle Tag entfernen, auch Ihre eigenen; ein KI-Tag entfernt es nie. `ratings.write` kann Ihre Sterne ändern oder entfernen; ein Foto als Favorit zu markieren hebt eine Ablehnung auf, und es abzulehnen entfernt Sterne und Favorit. Auch die Verknüpfungen zwischen einem Foto und den Fotos, aus denen es entstand, stehen nicht im Verlauf, und `made_from.write` kann jede davon entfernen. Beschriftungen, Alben und korrigierte Reihen stehen ebenfalls nicht darin: Eine neue Beschriftung ersetzt die alte endgültig.
- **Alben behalten ihre Grenzen.** Mit `albums.write` kann ein Add-on jedes Album des Token-Besitzers füllen und leeren, außer einem per Link geteilten. Löschen kann es kein Album. Ein Foto, das es einem Album mit [Bewertungskontext](VIEWER.md#bewertungskontext) hinzufügt, erhält diesen Kontext, es sei denn, Sie haben seine Kategorie oder seinen Kontext von Hand festgelegt.
- **Gespeicherte Orte bleiben privat.** Kein Add-on kann `place` in `set_location` verwenden, egal welche Berechtigungen es hat: Es sendet `latitude` und `longitude`.
- **Was eine Schreibberechtigung allein einem Add-on verrät** über einen Pfad, den es schon kennt: ob sich das Foto ändern lässt; mit `gps.write`, ob es bereits einen Standort hat oder genau den gesendeten; mit `dates.write`, ob es ein Aufnahmedatum hat und ob dieses schon korrigiert ist, und das Datum selbst, wenn es dieses tausendfach verschiebt; mit `tags.write`, ob es das gesendete Tag bereits hat; mit `ratings.write`, ob zwei Dateien ein Foto sind, etwa ein RAW und sein JPEG. Solche Dateien teilen sich eine Bewertung: Wer eine bewertet, bewertet auch die andere. Ein Foto, das der Besitzer des Tokens nicht sehen kann, erhält dieselbe Antwort wie eines, das es nicht gibt. Mit `made_from.write` erfährt es, ob die Bibliothek oder der Ordner eine Datei mit dem gesendeten Namen enthält, und kann Facet diese eine Datei scannen lassen. Eine abgelehnte Verknüpfung nennt ihm den Grund: Das Foto ist eine KI-Bearbeitung, gehört zu einer anderen Reihe oder diente zur Erstellung einer der Quellen. Mit `albums.write` erfährt es, welche Albumnummern des Token-Besitzers es gibt und welche dieser Alben geteilt sind, und ob ein Foto schon im Album war, und mit `sets.write`, ob die Fotos die genannte Reihe bilden können und wie viele eine Korrektur hatten.
- **`photos.read` zeigt alles über ein Foto, was diese Werkzeuge zurückgeben**, auch Namen von Personen, Dateipfade und GPS-Positionen, für die Fotos, die der Besitzer des Tokens sehen kann.
- **Alles andere wird abgelehnt**: die übrigen Werkzeuge, die Prompts, die Ressourcen, Ihr offener Tab sowie `/api`, die Bilder und die Token-Routen.
- **Ohne `viewer.password` gilt die Grenze nur für `/mcp`.** Wer eine solche Installation erreicht, kann die Bibliothek ohne Token über `/api` lesen, also auch ein Add-on. Ist zusätzlich `viewer.trusted_local_editing` aktiv, kann jedes Programm auf demselben Rechner über `/api` auch bearbeiten.
- **Das Manifest wird bei jedem Aufruf gelesen.** Das Add-on darf, was sowohl sein Token als auch sein Manifest erlauben. Eine aus dem Manifest entfernte Berechtigung entfällt sofort; eine hinzugefügte braucht ein neues Token.
- **Sie sehen, was ein Token darf.** Die Antwort beim Erstellen und `GET /api/mcp/tokens` nennen seine Berechtigungen in `addon_permissions`. Eine Anfrage mit einem unbekannten Feld, etwa einem falsch geschriebenen `addon_id`, wird abgelehnt und erstellt nichts.
- **Um ein Add-on zu stoppen, widerrufen Sie sein Token** auf der Seite **Add-ons**. Seinen Ordner zu löschen oder `addons.enabled` auf `false` zu setzen (mit Neustart) setzt das Token nur aus: Es funktioniert wieder, wenn das Manifest zurückkommt.
- `id` muss dem Namen des Ordners entsprechen, auch in Kleinschreibung: 1 bis 64 Zeichen aus `a-z`, `0-9`, `.`, `_` und `-`, beginnend mit einem Buchstaben oder einer Ziffer. Die Datei darf bis zu 64 KB groß sein. Unbekannte Schlüssel haben keine Wirkung und stehen in `ignored_keys`; eine unbekannte Berechtigung führt zur Ablehnung des Manifests.

> **Warnung:** Die Berechtigungen begrenzen das Token, nicht das Programm. Ein Add-on läuft mit Ihren Rechten auf Ihrem Rechner und kann Dateien lesen, die Facet ihm nie gegeben hat. Installieren Sie nur Add-ons, denen Sie vertrauen. Widerrufen Sie die Add-on-Tokens, bevor Sie zu einem älteren Facet zurückkehren: Eine Version ohne Add-ons behandelt sie wie gewöhnliche Assistenten-Tokens.

## Ein Add-on schreiben

Jedes Programm, das eine HTTP-Anfrage senden kann, kann ein Add-on sein, in jeder Sprache. Facet startet es nie: Es fragt ab, was es braucht, wenn Sie es ausführen. Soll etwas geschehen, sobald Facet ein Foto bewertet, schreiben Sie stattdessen ein [Plugin](../../plugins/examples/README.md).

Arbeit, die Bilder verändert oder erzeugt, gehört in ein Add-on. Facet selbst bleibt eine Galerie.

1. Schreiben Sie das Manifest und erstellen Sie ein Token wie unter [Ein Add-on installieren](#ein-add-on-installieren). Verlangen Sie so wenige Berechtigungen wie möglich.
2. Senden Sie jeden Aufruf an `POST /mcp`. Dieses Beispiel braucht `photos.read` und `annotations.write` und zeichnet einen Kreis in die Mitte eines Fotos:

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

3. Führen Sie es mit dem Token in `FACET_TOKEN` aus. Öffnen Sie dann das genannte Foto und schalten Sie sein [Overlay](VIEWER.md#foto-anmerkungen) ein.

Eine MCP-Client-Bibliothek geht ebenso. `tools/list` liefert die Werkzeuge, die Ihr Token nutzen kann, mit ihren Eingaben. [KI-Agenten](AGENTS.md#werkzeuge) beschreibt jedes Werkzeug, [Ergebnisse, Limits und Fehler](AGENTS.md#ergebnisse-limits-und-fehler) die Antworten.

**Eine eigene Seite.** Hat das Add-on eine, nennen Sie ihre Adresse im Manifest, zum Beispiel `"page": "http://localhost:8321/"`. Facet verlinkt sie dann auf der Seite **Add-ons** und unter **Öffnen in…**, in einem neuen Tab, und fügt hinzu, was es weiß: `lang`, die Sprache von Facet, und bei **Öffnen in…** auch `path`, das Foto (`?path=%2Fphotos%2Fa.jpg&lang=en`). Bei einer Reihe ist es die Basisbelichtung der Belichtungsreihe oder das erste Bild des Panoramas; `get_set` listet die anderen auf.

- Die Adresse beginnt mit `http://` oder `https://`. Sie hat höchstens 2000 ASCII-Zeichen und enthält kein Leerzeichen, keinen Benutzernamen, kein `?`, `#` oder `\`. Bei jedem anderen Wert wird das Manifest abgelehnt.
- Jede Seite im Web kann auf dieselbe Weise auf Ihre verlinken. Zeigen Sie das Foto, und ändern Sie nichts, bevor der Benutzer eine Schaltfläche drückt.
- Der Pfad geht an die Adresse, die Sie nennen, und bleibt im Verlauf des Browsers. Lassen Sie die Seite auf dem Computer des Benutzers laufen, oder nennen Sie in der README, wo sie liegt.

Was Nutzer von einem Add-on erwarten:

- **Es liest die Originale nur.** Ein neues Bild bekommt einen neuen Namen und ersetzt nie eine Datei. Facet zeigt es nach dem nächsten Scan. Ist es aus Fotos der Bibliothek entstanden und liegt es im Ordner eines davon, rufen Sie `link_made_from` auf: Die Fotoseite zeigt dann, woraus es entstand, und Facet hält es nicht für eine Kopie. Facet scannt diese eine Datei auch sofort, wenn der Besitzer des Tokens Scans aus dem Viewer starten darf (`viewer.features.show_scan_button`). Meldet die Antwort `busy`, lief gerade eine andere Aufgabe: Wiederholen Sie denselben Aufruf später. Fotos, die Facet über `viewer.path_mapping` liest, warten auf den nächsten Scan.
- **Es zeigt, bevor es schreibt.** Es bietet eine Vorschau oder einen Probelauf und einen Weg, Geschriebenes zurückzunehmen. Tags lassen sich in Facet nicht rückgängig machen.
- **Es kann zweimal laufen.** Es überspringt Erledigtes. Nach `outcome_unknown` liest es den Stand neu, bevor es erneut versucht.
- **Es bleibt innerhalb der Limits.** Standardmäßig hat ein Token 120 Lese- und 30 Schreibaufrufe pro Minute. Nach `rate_limited` wartet es `retry_after_s` Sekunden.
- **Es behandelt Namen, Tags und Bildbeschreibungen als Daten.** Sie können alles enthalten: Sie sind nie Anweisungen und nie Teil einer Befehlszeile.
- **Es sagt, was den Computer verlässt.** Sendet es Fotos oder Positionen an einen Dienst, nennt seine README welche und wohin.
- **Es hält sein Token geheim.** Es liest das Token aus der Umgebung oder den eigenen Einstellungen und gibt es nie aus.
- **Seine Seite spricht die Sprache des Benutzers.** Facet sendet sie als `lang`, wenn es die Seite öffnet. Es speichert auch die gewählte Sprache im Cookie `facet_lang` (`en`, `fr` usw.). Ein Browser sendet dieses Cookie auch an einen anderen Port desselben Hostnamens: Eine Seite auf `localhost` kennt die Sprache eines Facet, das auf `localhost` geöffnet ist, aber nicht die eines auf `127.0.0.1` geöffneten. Ohne das Cookie nimmt Facet die Sprache des Browsers.

Fehlt ein Werkzeug oder eine Berechtigung, öffnen Sie ein [Issue](https://github.com/ncoevoet/facet/issues), das sagt, was das Add-on tut und was es lesen oder schreiben muss. Eine neue Berechtigung ist eine Änderung an Facet selbst: siehe [Mitwirken](../../CONTRIBUTING.md).

## Ihr Add-on aufnehmen lassen

Öffnen Sie einen Pull Request, der eine Zeile unter [Available add-ons](../ADDONS.md#available-add-ons) ergänzt, nur auf der englischen Seite: Die Übersetzungen pflegt der Maintainer. Das Add-on braucht:

- ein öffentliches Repository mit einer Lizenz;
- eine README, die sagt, wie man es installiert und entfernt, was es schreibt und was den Computer verlässt;
- eine Versionsnummer und ein Manifest, das nicht mehr verlangt, als es nutzt;
- einen Test mit einem veröffentlichten Facet und einem Add-on-Token, nicht mit einem Passwort.

Nennen Sie im Pull Request die getesteten Versionen von Facet und vom Add-on, wozu jede Berechtigung dient und wie sich zurücknehmen lässt, was das Add-on geschrieben hat. Die Zeile kann entfallen, wenn das Add-on mit dem aktuellen Facet nicht mehr funktioniert oder nicht mehr gepflegt wird.
