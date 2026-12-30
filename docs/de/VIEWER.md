# Web-Galerie

> 🌐 [English](../VIEWER.md) · [Français](../fr/VIEWER.md) · **Deutsch** · [Italiano](../it/VIEWER.md) · [Español](../es/VIEWER.md) · [Português](../pt/VIEWER.md) · [简体中文](../zh/VIEWER.md)

Die Galerie ist eine Web-App aus FastAPI und Angular zum Durchsuchen, Filtern, Aussortieren und Verwalten Ihrer Fotos.

Auf dem Desktop (ab 1024 px) erscheinen aktivierte Ziele direkt in der oberen Leiste, soweit sie Platz haben. **Mehr** erscheint nur bei Platzmangel und enthält die übrigen Ziele. Fenstergröße, übersetzte Beschriftungen und Kontosteuerungen werden berücksichtigt. Kontextaktionen der aktuellen Seite stehen darunter. Die Galerie besitzt einen eigenen Sammlungskopf mit Quelle, Suchanfrage, Anzahl, Sortierung und entfernbaren Filterchips. Auf schmaleren Bildschirmen öffnet die Menüschaltfläche dieselben verfügbaren Ziele. Auf dem Smartphone zeigt die Kopfzeile sie immer, und der Titel nennt die aktuelle Seite.

Die angeheftete Sammlungskopfzeile hält Suche, Auswahl und Sortierung beim Scrollen erreichbar. Ab 1024 px Breite bleibt die Zeile der aktiven Kriterien bei ihr; auf schmaleren Bildschirmen scrollt diese Zeile mit den Fotos weg. **Filter** öffnet Suchen, Quelle, Qualität, Technik und Motiv; ein Zahlenabzeichen zählt aktive Filter, der Hintergrund zeigt den geöffneten Zustand. **Prüfen** enthält Entscheidung, Sichtbarkeit, Bewertung und Favoriten. **Anzeige** enthält Layout, Vorschaubildgröße, Fotoinformationen und Diashow. Jede Einstellung hat einen Zugang. In schmalen Sammlungen liegt die Sortierung unter Anzeige. Hilfe öffnet sich verankert, ohne die Galerie zu verschieben.

**Kopfzeilensteuerung.** Die Suche enthält nur die Textabfrage. Der Fototyp steht unter **Filter**. **Sichten** enthält vorgeschlagene Stapel und die Auswahl der besten Prozente; **Anzeige** enthält das Auf- und Zuklappen von Stapeln. Im Auswahlmodus zeigt die Auswahltaste die Anzahl ausgewählter Fotos und ein Schließen-Symbol. Auf schmalen Smartphones bleiben Sammlungsname und Beschriftungen durch zwei kompakte Zeilen lesbar.

**Anzeige zurücksetzen.** Öffnen Sie Anzeige und wählen Sie Anzeige zurücksetzen, um das konfigurierte Layout, die Vorschaubildgröße und den Inspektionsmodus sowie Seite und Breite beider Seitenleisten wiederherzustellen. Abfrage, Sortierung, Album, Auswahl und geladene Seite bleiben erhalten.

**Sammlungskriterien.** Metadaten- und Suchkriterien bleiben unter der Sammlungsabfrage sichtbar, wenn das Filterpanel geschlossen wird. Entfernen ist beschriftet; ein Bereich wird mit beiden Grenzen gemeinsam gelöscht. Die visuelle Suche erklärt Ähnlichkeitskandidaten, Metadatenfilter und Sortierung. Favoriten behält andere Kriterien. Entscheidungsfilter verlassen die visuelle Suche; Unentschieden sortiert nach Aufnahmedatum, älteste zuerst. Dies wird vor der Auswahl erläutert. Sichtbarkeitsregeln zeigen wirksame Ausblendungen und Gruppenrepräsentanten, einschließlich der besten Serienaufnahme und der Vertreter von Belichtungsreihen und Panoramen; durch einen Nur-Filter unterdrückte Regeln werden nicht als aktiv angezeigt. Feste Fotolisten verlangen vor Kriterienänderungen die Rückkehr zur üblichen Ansicht.

Escape kehrt von einem aus der Galerie geöffneten Foto über den Verlauf zur Sammlung zurück. Ein direkt geöffnetes Foto führt zur gespeicherten Galerieabfrage statt aus der Anwendung. Ein offener Dialog oder Editor behandelt Escape zuerst.

## Inhalt

- [Galerie starten](#galerie-starten) · [Authentifizierung](#authentifizierung) · [Filteroptionen](#filteroptionen) · [Sortierung](#sortierung) · [Sichtungsentscheidungen](#sichtungsentscheidungen) · [Galeriefunktionen](#galeriefunktionen)
- [Panoramen und Belichtungsreihen](#panoramen-und-belichtungsreihen)
- [Personenverwaltung](#personenverwaltung) · [Foto-Anmerkungen](#foto-anmerkungen) · [Scan auslösen](#scan-auslösen) · [Semantische Suche](#semantische-suche) · [Alben](#alben)
- [KI-Kritik](#ki-kritik) · [KI-Bildbeschreibung](#ki-bildbeschreibung-gpu-12gb16gb24gb-edition) · [Erinnerungen ("Heute vor Jahren")](#erinnerungen-heute-vor-jahren) · [Zeitleisten-Ansicht](#zeitleisten-ansicht) · [Kartenansicht](#kartenansicht) · [Kapseln](#kapseln)
- [Ordner-Ansicht](#ordner-ansicht) · [GPS-Filterdialog](#gps-filterdialog) · [Zusammenführungsvorschläge](#zusammenführungsvorschläge) · [Editor-Export](#editor-export) · [Download](#download) · [Auswahl](#auswahl) · [Müll aufräumen](#müll-aufräumen) · [Paarweiser Vergleichsmodus](#paarweiser-vergleichsmodus)
- [EXIF-Statistiken](#exif-statistiken) · [Tastenkürzel](#tastenkürzel-galerie) · [Rückgängig](#rückgängig) · [Progressive Web App](#progressive-web-app) · [Mobil](#mobil) · [Bilderrahmen / Kiosk](#bilderrahmen--kiosk) · [Automatischer Upload vom Telefon](#automatischer-upload-vom-telefon)
- [Konfiguration](#konfiguration-2) · [Performance](#performance) · [API-Endpunkte](#api-endpunkte) · [JPEG-XL-Fotos](#jpeg-xl-fotos) · [Fehlerbehebung](#fehlerbehebung)

> **Funktionsanforderungen** sind inline gekennzeichnet: `[GPU]` · `[12gb/16gb/24gb]` (VRAM-Profil) · `[Edition]` (Bearbeitungspasswort) · `[Superadmin]`. Siehe die [Funktionsmatrix](INSTALLATION.md#funktionsanforderungen).

> **KI-Assistenten**: Facet kann seine Werkzeuge MCP-fähigen Assistenten bereitstellen. Mit der passenden Token-Stufe können sie die Bibliothek durchsuchen, ändern und aussortieren. Siehe [KI-Agenten (MCP)](AGENTS.md).

## Galerie starten

### Produktion

```bash
python viewer.py
# http://localhost:5000 öffnen
```

Das stellt die API und die vorgebaute Angular-App über einen Port bereit.

Für höheren Durchsatz ergänzen Sie `--workers N` (Standard 1):

```bash
python viewer.py --workers 4
```

### Entwicklung

API-Server und Angular-Dev-Server getrennt starten:

```bash
# Terminal 1: API-Server, startet nach jeder Änderung an einer .py-Datei neu
python viewer.py --reload
# API verfügbar unter http://localhost:5000

# Terminal 2: Angular-Dev-Server mit Hot Reload
cd client && npx ng serve
# http://localhost:4200 öffnen (leitet API-Aufrufe an :5000 weiter)
```

## Authentifizierung

### Einzelbenutzermodus (Standard)

Schützen Sie die Galerie mit einem optionalen Passwort:

```json
{
  "viewer": {
    "password": "your-password-here"
  }
}
```

Zwei Passwörter steuern den Zugriff:

- **`viewer.password`** entscheidet, wer *stöbern* darf. Leer heißt: Jeder kann die gesamte Bibliothek durchsuchen. Ist es gesetzt, müssen sich Benutzer zuerst anmelden.
- **`viewer.edition_password`** ist für jede Bearbeitung erforderlich: Bewertungen, Favoriten und Ablehnungen, Aussortieren, Alben, Personen- und Gesichtsverwaltung, paarweise Trainingsvergleiche, Gewichts- und Prioritätsänderungen sowie Exporte. Leer (der ausgelieferte Standard) macht die Installation **schreibgeschützt**: Bearbeitungen werden mit `403` abgelehnt („Set viewer.edition_password to enable editing“). Der Arbeitsbereich zum Vergleichen ausgewählter Fotos ist schreibgeschützt und erfordert keinen Bearbeitungszugang.

KI-Erzeugung auf Anfrage (Bildbeschreibungen, VLM-Kritiken) braucht ebenfalls das Bearbeitungspasswort. Ohne es erhalten Sie nur, was bereits im Cache liegt (`source: "none"` oder `vlm_available: false`). Ohne Bearbeitungspasswort blendet die Galerie zudem vorhandene Sterne-, Favoriten- und Ablehnungs-Badges aus, wie bei Betrachtern ohne Edition auf einer passwortgeschützten Installation.

Starten Sie den Viewer nach dem Setzen von `viewer.edition_password` neu: Die Konfiguration wird nicht im laufenden Betrieb neu geladen.

> **Warnung:** Bei leerem `viewer.password` (Standardwert) kann jeder, der den Port des Viewers erreicht, die Bibliothek durchsuchen und die Originale herunterladen. `viewer.py` lauscht standardmäßig auf allen Schnittstellen (`--host 0.0.0.0`, worauf sich das Docker-Image stützt). Setzen Sie `viewer.password`, bevor Sie den Viewer über den eigenen Rechner hinaus erreichbar machen, oder binden Sie ihn an Loopback mit `--host 127.0.0.1`. Unter Docker veröffentlichen Sie den Port als `127.0.0.1:5000:5000`. Der Viewer protokolliert beim Start eine Warnung, solange `viewer.password` leer ist (außer er wird an Loopback gebunden).

Die Anmeldung setzt das Sitzungstoken zusätzlich in einem `HttpOnly`-`SameSite=Lax`-Cookie, damit Vorschaubilder und der Scan-Fortschrittsstrom auf passwortgeschützten Installationen laden. Das Cookie gilt nur für lesende Anfragen (GET/HEAD); Bearbeitungen brauchen weiterhin das Bearer-Token. Die Abmeldung (`POST /api/auth/logout`) löscht es.

Vorschaubilder der Bibliothek, Vollbilder und Gesichts-/Personenausschnitte werden mit privaten HTTP-Cache-Headern ausgeliefert, die eine Revalidierung verlangen. Sie umgehen den Service Worker, der keinen Offline-Cache für Vorschaubilder mehr anlegt. Bild-URLs tragen einen Query-Parameter `session`, der keine Zugangsdaten sind und sich ändert, wenn das angemeldete Konto wechselt; der Viewer verwendet daher keine dekodierten Bilder eines früheren Kontos wieder. Verlaufs-Schnappschüsse privater Fotos sind nur in ihrer ursprünglichen Sitzung nutzbar; Zurück nach Abmeldung/Anmeldung oder ein Neuladen der Seite prüft den Zugriff erneut, bevor Metadaten angezeigt werden. Das löscht weder bereits an den Browser gelieferte Bildbytes noch den Verlauf. Öffentliche Album-Freigaben und Bilderrahmen-Kioske folgen ihren eigenen Zugriffsregeln. Lehnt der Server **Bearbeitung sperren** ausdrücklich ab, bleiben die aktuellen Rechte sichtbar und es erscheint ein Fehler; eine unterbrochene Antwort muss zuerst ihr Cookie abgleichen, wie unten beschrieben.

### Mehrbenutzermodus

Für ein Familien-NAS, auf dem jedes Mitglied eigene private Fotoverzeichnisse hat. Fügen Sie der `scoring_config.json` einen `users`-Abschnitt hinzu:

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

Schreiben Sie jeden Eintrag in `directories` und `shared_directories` genau so, wie der Scanner den Pfad gespeichert hat. Unter Windows, unter macOS sowie bei UNC- oder Laufwerksbuchstaben-Einträgen ignoriert der Vergleich die ASCII-Groß-/Kleinschreibung. Überall sonst (zum Beispiel unter Linux) unterscheidet er zwischen Groß- und Kleinschreibung. Unterschiede in der Groß-/Kleinschreibung außerhalb von ASCII sowie ein zugeordnetes Laufwerk, das der Host nicht auflösen kann, passen nicht.

Benutzer legen Sie über die CLI an (es gibt keine Registrierungsseite):

```bash
python database.py --add-user alice --role superadmin --display-name "Alice"
```

Siehe [Konfiguration](CONFIGURATION.md#users) für die vollständige Referenz.

Wer den gespeicherten Passwort-Hash oder die Rolle eines Kontos ändert oder das Konto löscht, macht dessen bestehende Sitzungen ungültig, sobald der Server die neue Konfiguration lädt. Das betrifft Bild-Cookies, Scan-Stream-Tokens und den Assistenten auf der Seite. Melden Sie sich nach einer Kontoänderung neu an; bestehende Mehrbenutzer-Sitzungen brauchen nach diesem Upgrade ebenfalls eine frische Anmeldung. Wird jeder Benutzer entfernt, bleibt kein alter Administrator-Token erhalten. Das Ändern von `viewer.password` macht weiterhin alle Sitzungen ungültig; das Ändern von `viewer.edition_password` entzieht im Einzelbenutzermodus die Bearbeitungsrechte. Bearbeitungs-An-/Abmeldung gilt nur im Einzelbenutzermodus; rollenbasierte Konten melden sich ab oder bekommen eine andere Rolle. Die normale Abmeldung löscht die Zugangsdaten dieses Browsers, widerruft aber keinen kopierten Token.

Anmeldung, Bearbeitungswechsel und Abmeldung laufen innerhalb eines Tabs der Reihe nach ab, damit ihre Bild-Cookies und Bearer-Zugangsdaten einander nicht überholen; eine hängende Authentifizierungsanfrage wird nach 15 Sekunden abgebrochen. Browser mit Web Locks koordinieren diese Vorgänge auch tabübergreifend (HTTPS und localhost). Bei HTTP-Origins ohne Web Locks gilt bei gleichzeitigen Anmeldungen in mehreren Tabs die Abschlussreihenfolge; die zuletzt abgeschlossene Anmeldung wird zum gemeinsamen Browser-Konto. Schlägt eine Antwort fehl, nachdem sie ihr Bild-Cookie aktualisiert hat, gleicht Facet dieses Cookie mit der bestätigten Bearer-Sitzung ab, bevor das Konto wieder angezeigt wird. Scheitern Abgleich und Aufräumen beide, bleibt das Konto über Neuladevorgänge hinweg unbestätigt, bis ein späterer Versuch gelingt.

### Rollen

| Rolle | Eigene + geteilte ansehen | Bewerten/Favorisieren | Personen/Gesichter verwalten | Scans auslösen |
|------|:-:|:-:|:-:|:-:|
| `user` | ja | ja | nein | nein |
| `admin` | ja | ja | ja | nein |
| `superadmin` | ja | ja | ja | ja |

### Fotosichtbarkeit

Jeder Benutzer sieht Fotos aus seinen eigenen Verzeichnissen sowie aus den geteilten Verzeichnissen. Das gilt überall: Galerie, Vorschaubilder, Downloads, Statistiken, Filteroptionen und Personenseiten.

### Benutzerspezifische Bewertungen

Im Mehrbenutzermodus werden Sternebewertungen, Favoriten und Ablehnungen pro Benutzer in der Tabelle `user_preferences` gespeichert. Alices Favoriten beeinflussen Bobs Ansicht nicht.

So migrieren Sie bestehende Einzelbenutzer-Bewertungen:

```bash
python database.py --migrate-user-preferences --user alice
```

## Filteroptionen

Die Textsuche der Galerie behält Unicode-Wörter bei und behandelt Satzzeichen in Dateinamen als Wortgrenzen. So sucht `IMG_0042.JPG` gemeinsam nach den Präfixen `IMG`, `0042` und `JPG`. Kyrillische und CJK-Begriffe funktionieren. FTS-Operatoren wie `OR` werden als wörtliche Begriffe behandelt.

### Tabs der Seitenleiste

Die Filterleiste hat fünf Tabs: Suchen, Quelle, Qualität, Technik und Motiv. Sichten und Anzeige sind getrennte Popover der Werkzeugleiste. Der letzte Tab wird gespeichert (`facet_sidebar_tab`); ein früher gespeicherter Sichten-, Anzeige- oder Durchsuchen-Tab öffnet Suchen. Jeder Abschnitt merkt sich seinen aufgeklappten Zustand. Messwertverfügbarkeit steht unter den Qualitätsmetriken, mit Symbol, Pfeil und Anzahl aktiver Regeln.

| Tab | Abschnitte |
|-----|-----------|
| **Suchen** | Semantische Suche, Inhalt, Schlagwortregeln, Personen, Momente (wonach gesucht wird) |
| **Quelle** | Zeitraum, Standort, Ordner, Alben, Ausrüstung (wo, wann und womit) |
| **Qualität** | Qualität, Erweiterte Qualität, Messwertverfügbarkeit (wie gut das Bild ist) |
| **Technik** | Technik, Belichtung & Bereich, Farbe & Qualität (Schärfe, Belichtung, Farbe und Rauschen) |
| **Motiv** | Gesichtsmetriken, Komposition (Bewertungen und Kompositionsmuster), Motiverkennung (was im Bild zu sehen ist) |

Kopfzeile, **Filter suchen**, der Hinweis für Smart-Alben und die Dateinamensuche bleiben auf jedem Tab über den Tabs, daher funktioniert `/` von jedem aus. Eine Eingabe in **Filter suchen** blendet die Tabs aus und listet die passenden Regler aus allen Tabs. Das Symbol **Aktive Filter** daneben zeigt nur die Abschnitte mit einem aktiven Filter aus allen Tabs, aufgeklappt und in Tab-Reihenfolge; das Abzeichen zählt diese Filter, und die Wahl eines Tabs verlässt diese Ansicht. Ein Abschnitt, dessen Filter Sie dort löschen, bleibt bis zum Verlassen der Ansicht. Ohne Filter steht dort *Keine Filter angewendet*; sind nur Filter außerhalb der Tabs gesetzt, etwa unter Prüfen, heißt es, dass keine Filter aus diesen Tabs verwendet werden.

**Schlagwortregeln** hat je eine Chip-Zeile für *Mindestens eines davon*, *Alle davon* und *Keines davon*; die Zeilen werden mit UND verknüpft, bis zu 50 Namen. Geben Sie ein Schlagwort ein und drücken Sie die Eingabetaste, oder wählen Sie eines der Schlagwörter der Bibliothek aus den Vorschlägen; ein Komma gehört zum Namen. Die Auswahl **Tag** unter Inhalt wählt weiterhin ein einzelnes Schlagwort. Semantische Suche, Schlagwortregeln, die angehefteten Steuerelemente und die Anzahlen haben jeweils ein ?-Symbol in ihrer Kopfzeile, das ihre Hilfe in einem Popover öffnet.

Die Zahl neben **Filter** zählt alle aktiven Kriterien einschließlich nicht verfügbarer Metriken. Ein Wertebereich zählt einmal. **Filter zurücksetzen** steht bei den Sammlungskriterien bereits ab einem aktiven Kriterium; die Seitenleiste dupliziert es nicht. **X** schließt die Filter. Wo sie sich eine Leiste mit den Fotodetails teilen (in einem Fenster unter 1280 px oder auf einem Touchgerät), schließt sie auch **Escape**, solange der Fokus in den Filtern liegt, und unter 768 px ein Tippen daneben.

Im Tab Prüfen sind die Entscheidung und jede Gruppe (zum Beispiel Duplikate) eine Zeile mit ihrem aktuellen Wert (etwa Ausgeblendet, Eingeblendet oder Nur diese), die ein Menü mit Auswahlmöglichkeiten samt einzeiliger Erklärung öffnet. Eine Zeile mit ihrem Standardwert zählt nicht zum Abzeichen des Tabs oder der Kopfzeile. *Nur* und *Ausgeblendet* schließen sich gegenseitig aus. Solange eine Entscheidung gewählt ist, ist Abgelehnt gesperrt, und sein Tooltip nennt den Grund. Eine Zeile **Sternebewertung** öffnet ein Menü (Alle, 1★ und mehr bis 5★ und mehr, 0 Sterne). Darunter stehen die beschrifteten Kontrollkästchen **Nur Favoriten** und **Nur Schwarzweiß**, die Tooltips haben. In den Tabs Qualität, Technik und Motiv erklärt das Überfahren des Namens einer Einstellung, was bewertet wird und von welchem Modell, und auch die Steuerelemente im Tab Prüfen haben Tooltips. **Dateien** zeigt Fotos, die noch auf dem Datenträger liegen (Standard), nur Fotos, deren Datei Facet in den Papierkorb gelegt oder verschoben hat oder die Sie als verschwunden markiert haben, oder alle.

### Primärfilter

| Filter | Optionen |
|--------|---------|
| **Fototyp** | Beste Auswahl, Porträts, Personen in Szene, Landschaften, Architektur, Natur, Tiere, Kunst & Statuen, Schwarzweiß, Schwaches Licht, Silhouetten, Makro, Astrofotografie, Straßenfotografie, Langzeitbelichtung, Luftaufnahmen & Drohne, Konzerte |
| **Qualitätsstufe** | Gut (6+), Sehr gut (7+), Hervorragend (8+), Beste (9+) |
| **Kamera & Objektiv** | Filterung nach Ausrüstung |
| **Dateityp** | JPEG, RAW, HEIF oder andere, nach der Dateiendung; wählen Sie mehrere, um jeden davon anzuzeigen (im Bereich Ausrüstung) |
| **Mit RAW-Begleitdatei** | Ja / Nein: JPEG- und HEIF-Fotos mit einer gleichnamigen RAW-Datei im selben Ordner. Der Scan bewertet nur das JPEG/HEIF und überspringt diese RAW-Datei; so finden Sie die Aufnahmen, die Sie auch als RAW haben. Der EXIF-Tab der Detailansicht nennt die RAW-Datei; bei mehreren Benutzerkonten steht dort nur Ja. Ein geteilter Link erhält weder das eine noch das andere, und ein Freigabelink kann nicht nach RAW-Begleitdatei filtern. Wie bei der Paarung durch den Scan wird der Name ohne Rücksicht auf Groß- und Kleinschreibung verglichen (`img_1.jpg` und `IMG_1.ARW`). Auf einem Dateisystem, das Groß- und Kleinschreibung unterscheidet, etwa unter Linux, verlangt der RAW-Download auf der Fotoseite dieselbe Schreibweise im Namen und kann ein solches Paar daher übersehen. Ein noch nicht geprüftes Foto passt zu keiner der beiden Antworten. In einer bestehenden Bibliothek findet der Filter nichts, bis Sie Ihre Ordner erneut scannen oder einmal `python facet.py --backfill-raw-companions` ausführen |
| **Person** | Nach erkannter Person filtern |
| **Kategorie** | Nach Fotokategorie filtern |

### Erweiterte Filter

| Kategorie | Filter |
|----------|---------|
| **Datum** | Start- und Enddatum |
| **Wertungen** | Gesamtwertung, Ästhetik, TOPIQ-Wert, Qualitätswert |
| **Erweiterte Qualität** | Ästhetik IAA (künstlerischer Wert), Gesichtsqualität IQA, LIQE-Wert |
| **Gesichtsmetriken** | Gesichtsqualität, Augenschärfe, Gesichtsschärfe, Gesichtsanteil, Gesichtskonfidenz, Gesichteranzahl |
| **Komposition** | Kompositionswert, Kraftpunkte, Führungslinien, Freistellung, Kompositionsmuster |
| **Motiverkennung** | Motivschärfe, Motivhervorhebung, Motivplatzierung, Hintergrundtrennung |
| **Technik** | Schärfe, Kontrast, Dynamikumfang, Rauschniveau |
| **Farbe** | Farbwert, Sättigung, Helligkeit, Histogrammbreite; Farbtemperatur und Farbtongruppe (erfordern `--recompute-colors`) |
| **Belichtung** | Belichtungswert |
| **Benutzerbewertungen** | Sternebewertung |
| **Kameraeinstellungen** | ISO, Blende (F-Stop-Bereichsregler), Brennweite (Bereichsregler) |
| **Inhalt** | Tags, Monochrom-Umschalter |
| **Momente** | Narrative-Moment-Konfidenz (0–1-Bereichsregler: `min_moment_confidence` / `max_moment_confidence`) |

Manche Bereichsfilter treffen nur auf Fotos mit einem Wert zu, daher schließt selbst ein Filter, der bei 0 beginnt, nicht bewertete Fotos aus:

- **Ästhetik IAA, Gesichtsqualität IQA, LIQE, Aesthetic V2.5, Q-ReAlign, DeQA**: Ein Foto, das das Modell nicht bewerten konnte, hat keinen Wert. Eine aufsteigende Sortierung nach diesen Werten stellt es in der Galerie und in Alben ans Ende. Siehe [Ergänzende IQA-Dimensionen](SCORING.md#ergänzende-iqa-dimensionen).
- **Motivschärfe, Motivplatzierung, Hintergrundtrennung, Kraftpunkte**: Ein Foto ohne erkennbares Motiv hat keinen Wert, und der Detailbereich lässt die Zeile weg. Die Motivprominenz ist für ein solches Foto 0.0. Siehe [SCORING.md](SCORING.md).

### Kompositionsmuster

Nach den 8 von SAMP-Net erkannten Mustern filtern (aus `models/composition_patterns.py`):
- top_bottom, left_right, diagonal_down, diagonal_up
- surround, quarter, cross, rule_of_thirds

## Sortierung

Die Sortierschaltfläche in der Kopfzeile (und der mobilen Werkzeugleiste) zeigt das Symbol der aktuellen Sortierung; ihr Tooltip lautet `Sortieren nach: <aktuelle Sortierung>`. Sie öffnet ein gruppiertes Menü mit allen Sortierungen. Der Umschalter für aufsteigend/absteigend sitzt daneben. Alternative Bewertungsmodelle verwenden kurze Bezeichnungen (IAA, 2.5, Q-R, DeQA, LIQE und IQA).

**Gemerkte Sortierung.** Die Galerie öffnet mit der Sortierung, die Sie zuletzt gewählt haben, und diese Wahl hat Vorrang vor `viewer.defaults.sort`. Sie wird pro Browser im `localStorage` gespeichert, nicht pro Benutzerkonto.

- Nur eine Wahl im Sortiermenü wird gemerkt. Eine Sortierung aus einem geteilten Link oder von einem Assistenten wird es nicht, und das eigene `sort` eines Links hat Vorrang.
- Wählen Sie erneut den konfigurierten Standard oder setzen Sie die Filter zurück, wird die Wahl vergessen.
- **Relevanz** wird nie gemerkt, da sie eine Suchanfrage voraussetzt.

Verschlusszeiten werden nach Dauer sortiert, daher sind `1/250` und `0.004` gleich. Fehlende oder ungültige Werte erscheinen in beiden Richtungen zuletzt.

**Hinzugefügt am** sortiert danach, wann Facet ein Foto zum ersten Mal gescannt hat, sodass ein neuer Import in absteigender Reihenfolge unabhängig von seinem Aufnahmedatum zuerst kommt. Ein erneuter Scan, auch mit `--force`, behält es bei. Ein Foto, das Sie selbst verschoben haben, kommt als neues Foto zurück, sofern Sie nicht [`--relink-photos`](RELINK.md) ausführen. Fotos, die beim Update bereits in der Bibliothek sind, haben kein Datum, bis ein Scan sie neu schreibt (sie übernehmen dann die Zeit ihres vorherigen Scans), und erscheinen in beiden Richtungen zuletzt. Solange kein Foto ein Datum hat, fehlt die Option im Sortiermenü. In einem Album heißt sie **Zur Bibliothek hinzugefügt am**, weil es nicht der Zeitpunkt ist, zu dem das Foto ins Album kam. Links zu geteilten Alben zeigen dieses Datum weder an noch sortieren sie danach.

Sortierbare Spalten nach Gruppe (aus `viewer.sort_options`):

| Gruppe | Spalten |
|-------|---------|
| **Allgemein** | Gesamtwertung, Ästhetik, Qualitätswert, Aufnahmedatum, Hinzugefügt am, Sternebewertung, Ästhetik (IAA), LIQE-Wert, Q-ReAlign (Ästhetik), DeQA, Ästhetik v2.5 (die letzten drei erscheinen, sobald ein Foto diesen Wert hat) |
| **Gesichtsmetriken** | Gesichtsqualität, Gesichtsqualität (IQA), Augenschärfe, Gesichtsschärfe, Gesichtsanteil, Gesichteranzahl |
| **Technik** | Techn. Schärfe, Kontrast, Rauschniveau |
| **Farbe** | Farbwert, Sättigung |
| **Belichtung** | Belichtungswert, Mittlere Helligkeit, Histogrammbreite, Dynamikumfang |
| **Komposition** | Kompositionswert, Kraftpunktwert, Führungslinien, Freistellungsbonus, Kompositionsmuster |
| **Motiverkennung** | Motivschärfe, Motivhervorhebung, Motivplatzierung, Hintergrundtrennung |
| **Inhalt** | Moment-Konfidenz (NULL-Werte ans Ende) |

### Mein Geschmack

Sortiert nach dem `learned_score` des persönlichen Rankers: was er aus Ihren A/B-Vergleichen, Bewertungen und Auswahlentscheidungen gelernt hat. Ein Abzeichen neben der Sortierung zeigt die Abdeckung (% der Fotos mit gelerntem Wert) und die Held-out-Genauigkeit des Rankers, sodass Sie einschätzen können, wie sehr Sie ihm vertrauen können. Trainieren oder aktualisieren Sie den Ranker mit `python facet.py --train-ranker`. Die Genauigkeit wird nur an Entscheidungen gemessen, deren Fotos samt den übrigen Aufnahmen ihrer Serien nicht im Training waren. Das Abzeichen erscheint, sobald es „Mein Geschmack“-Werte gibt, und sagt, wenn solche Entscheidungen zum Messen noch zu wenige sind. Schlägt ein Nachtrainieren die aktuelle Bewertung nicht um mindestens 2 Prozentpunkte, ändert sich nur diese Genauigkeit: Ihre vorhandenen „Mein Geschmack“-Werte bleiben, bis ein späteres Training sie ersetzt.

Gesteuert über `viewer.features.show_my_taste` (Standard: `true`). Ranker-Status: `GET /api/ranker/status`.

### Im kommerziellen Modus ausgeblendete Metriken

Ist `licensing.mode` auf `commercial` gesetzt, blendet der Viewer die Metriken aus, deren Modelle nicht kommerziell genutzt werden dürfen: LIQE, Aesthetic IAA, Face Quality IQA (sofern OFIQ nicht installiert ist), DeQA (sofern `licensing.allow_unclear` nicht gesetzt ist) und Aesthetic V2.5. Ihre Filter, Chips und Sortieroptionen verschwinden; `/api/config` listet sie in `unavailable_metrics`. Auf der Gewichtungsseite bleiben ihre Regler sichtbar, sind aber deaktiviert, und die Bewertung lässt diese Gewichte aus und normalisiert neu. Starten Sie den Viewer nach einer Änderung des Lizenzmodus neu.

## Sichtungsentscheidungen

Wählen Sie in der Galerie **Auswahlstatus → Zu prüfen**, um unentschiedene Fotos zu bearbeiten. Diese Ansicht sortiert nach **Aufnahmedatum, älteste zuerst**; Sie können die Reihenfolge umkehren oder nach Datum, Ordner oder Album eingrenzen. Die Wahl eines Auswahlstatus beendet eine semantische Suche und die Suche nach ähnlichen Fotos.

- Mit **Behalten** markieren Sie ein gewünschtes Foto, mit **Ablehnen** ein unerwünschtes. Beides nimmt es aus „Zu prüfen“. Behaltene Fotos finden Sie mit dem Statusfilter **Behalten**.
- Behalten ist unabhängig von Favoriten und Sternebewertungen.
- Behalten und **Entscheidung zurücksetzen** stehen in der Detailansicht, im Kontextmenü und in den Sammelaktionen bereit. **K** (umbelegbar, siehe [Tastenkürzel](#tastenkürzel-galerie)) behält das aktuelle Foto. In der Detailansicht ist Behalten ein Umschalter.
- **Entscheidung zurücksetzen** löscht Behalten und Ablehnen, ohne Sterne oder Favorit zu ändern.
- Entscheidungen überstehen Neuladen, Neustarts und erneute Scans. Bei Mehrbenutzer-Installationen gehören sie dem aktuellen Benutzer.
- Das Bestätigen einer Auswahlgruppe markiert deren behaltene Fotos als Behalten. Bestehende Bewertungen und Favoriten werden nicht in Behalten-Entscheidungen umgewandelt.

**Fortschrittszahlen.** Die Galerie zeigt die Anzahl **unentschiedener**, **behaltener** und **abgelehnter** Fotos für den gesamten sichtbaren Ordner, das Album oder den gefilterten Bereich, nicht nur für die geladene Seite. Der Prozentsatz ist `(behalten + abgelehnt) / gesamt`. Der Auswahlstatus und der Schalter „Abgelehnte ausblenden“ verkleinern die Gesamtzahl nicht; andere Filter tun es.

**Eine Warteschlange fortsetzen.** **Unentschiedene sichten** beginnt eine Warteschlange. **Sichtung fortsetzen** öffnet in diesem Browser Ihre letzte Warteschlange „Zu prüfen“ erneut bei ihrem ersten noch unentschiedenen Foto.

- Das Lesezeichen gilt pro Browser und pro angemeldeter Identität (bis zu 20 Identitäten). Es wird nicht zwischen Geräten synchronisiert.
- Geänderte Filter ersetzen es nicht, solange Sie keine andere Warteschlange „Zu prüfen“ öffnen.
- Album-Warteschlangen verwenden die aktuell gespeicherten Kriterien des Albums.
- Temporäre Serien-/Sequenzgruppen werden nicht gemerkt, da ein erneuter Scan sie neu nummerieren kann.
- Das Abmelden löscht alle Warteschlangen-Lesezeichen in diesem Browser.

**Schwebende Hinweise.** Bewertungsfortschritt, **Sichtung fortsetzen**, der Hinweis zu ausgeblendeten Fotos und der Hinweis zur Vorschaubild-Migration stapeln sich unten rechts. Unter 1024 px Breite werden sie zu einer einzigen kompakten Leiste unten rechts, so breit wie ihr Text, mit der Anzahl der Hinweise und **Alle schließen** zusammengefasst: Tippen Sie auf die Anzahl, um sie aufzuklappen, und auf die Einklapp-Schaltfläche, um sie wieder zusammenzufalten. Die Leiste klappt nie von selbst zu und bleibt so, wie Sie sie verlassen haben, bis alle Hinweise verschwunden sind.

- Das × jeder Karte blendet sie für den aktuellen Browser-Tab aus. Sie kehrt in einem neuen Tab zurück oder wenn sich der Hinweis ändert (anderer Bereich oder geänderte Zahl ausgeblendeter Fotos).
- Um den Bewertungsfortschritt dauerhaft auszublenden, entfernen Sie im **Prüfen**-Popover der Galerie das Häkchen bei **Prüffortschritt anzeigen**. Das wird pro Browser gespeichert und blendet auch die Schaltfläche **Unentschiedene sichten** aus. Setzen Sie das Häkchen erneut, erscheint auch ein mit dem × geschlossenes Banner wieder.
- Ab 1024 px Breite faltet sich der Stapel nach einigen Sekunden ohne Interaktion faltet sich der Stapel zu einer kleinen Zählpille zusammen. Zeiger darüber oder ein Klick darauf entfaltet ihn.

**Alle schließen** blendet die aktuellen Hinweise für diesen Tab aus, ohne Filter, Bewertungsentscheidungen oder die gespeicherte Warteschlange zu ändern. Die kurze Animation entfällt bei reduzierter Bewegung. Ein quadratisches Kontrollkästchen und ein Rahmen markieren die Auswahl; eine dünne grüne Linie am unteren Rand kennzeichnet behaltene Fotos. **Behalten** bleibt als Tooltip und für Screenreader verfügbar.

## Galeriefunktionen

Wenn ein Dialog oder das mobile Aktionsblatt nicht geladen werden kann, versuchen Sie die Aktion erneut. Wurde die Galerie aktualisiert, während der Tab geöffnet war, speichern Sie ausstehende Änderungen und laden Sie die Seite neu, um die aktuelle Version zu erhalten.

### Manuelle Fotostapel

Wählen Sie **2–1000 konkrete Fotos**, dann **Fotos stapeln** in der Auswahlleiste oder drücken Sie **S**, um den ganzseitigen Editor unter `/stacks/edit` zu öffnen. Eine Gesamtauswahl der Ansicht erstellt keinen Stapel. S öffnet nur die Vorschau und speichert nicht. Benutzermenü → **Tastenkürzel anpassen** ändert die Galeriebelegung; Tooltip, Hilfe und `?` zeigen die aktuelle Taste. Belegt eine ältere gespeicherte Einstellung bereits S, bleibt sie erhalten und Stapeln ist **Nicht zugewiesen**, bis Sie eine freie Taste wählen. Bearbeitungsrechte sind erforderlich. Jedes Foto gehört je Eigentümer höchstens einem Stapel. Die Seite zeigt mittig eine zoombare Vorschau über einem dauerhaften Miniaturstreifen. Klicken Sie auf eine Miniatur oder verwenden Sie `←`/`→`, um ein Foto zu fokussieren; die zugehörigen Schaltflächen wählen das Titelbild, ändern die Reihenfolge oder entfernen es. Zoomtaste, Mausrad oder Doppelklick zeigen Details.

Im Stapel-Editor sind Hilfe und Quelldetails zunächst eingeklappt; Wiederholen stellt den Fokus wieder her. Culling zeigt auf schmalen Bildschirmen unterschiedliche Feldbuchstaben. In Junk Sweep bleibt ein Foto nach fehlgeschlagener Entscheidung an seiner Stelle.

Der Editor verwendet einen Seitenbildlauf; Fehler und Wiederholen stehen neben den Fußaktionen. Ablehnen setzt den Tastaturfokus auf ein verbleibendes Foto.

Im ganzseitigen Editor erreicht Tab die Bildfläche: +/− ändert die Vergrößerung, Pfeiltasten verschieben das vergrößerte Bild, Pos1 oder F passt es wieder ein. Der Miniaturstreifen hat einen Tab-Stopp; Links/Rechts und Pos1/Ende verschieben den Fokus und öffnen das erreichte Bild. Die Bildanzeige bietet bei einem Ladefehler Erneut versuchen, ohne zu speichern oder den Stapel zu ändern. Entfernt Ablehnen eine fokussierte Miniatur, erhält ein verbleibendes Mitglied den Fokus.

Mit **Cmd+Umschalt+S** oder **Strg+Umschalt+S** stapeln Sie ausdrücklich ausgewählte, ungestapelte Fotos sofort in Auswahlreihenfolge; das erste wird Titelbild. Vorhandene Stapelmitglieder öffnen den Editor. Erfolg hebt die gespeicherte Auswahl auf, Rückgängig stellt sie wieder her; Abbruch oder Fehler behalten sie. Escape im Editor kehrt ohne Speichern zur ursprünglichen Galerie zurück.

**Beim Stapeln ablehnen.** Fokussieren Sie im Seiteneditor oder Stapeldialog ein Foto und wählen Sie **Ablehnen** oder **R**. Das aktive Foto in der Dunkelkammer der Stapelvorschläge bietet dieselbe Aktion; öffnen Sie diese zuerst zur Auswahl. Ablehnen speichert sofort die gewöhnliche Sichtungsentscheidung, löscht Behalten, Favorit und Sterne und schließt nur dieses Foto aus dem vorgeschlagenen Stapel aus. Originaldateien werden weder gelöscht noch verändert. Zähler und abgedunkelte Miniaturen zeigen Ausschlüsse. Rückgängig stellt vorherige Werte und weiterhin relevante Entwurfsmitgliedschaft wieder her, ohne spätere Reihenfolge oder Titelbildwahl zu ersetzen; spätere Sichtungsänderungen können Rückgängig verhindern. Bereits abgelehnte Fotos bleiben bis zum ausdrücklichen Ausschluss enthalten, ohne weitere Sichtungsentscheidung. Gruppierung wartet auf Speichern; Verlassen ohne Speichern macht Ablehnen nicht rückgängig.

Gehören ausgewählte Fotos bereits zu Stapeln, ist **Stapel zusammenführen** die Vorgabe: Die Vorschau nimmt deren übrige Mitglieder hinzu. **Nur ausgewählte Fotos** verschiebt nur die konkrete Auswahl. Der Editor zeigt Auswahl- und Ergebnisanzahl, zusätzliche Mitglieder und eine Zusammenfassung der Folgen; klappen Sie die Details für jeden Quellstapel auf. Mindestens zwei zurückbleibende Mitglieder behalten ihren Stapel; ein einzelnes wird unabhängig und eine leere Quelle verschwindet. Aus dem neuen Stapel ausgeschlossene Fotos bleiben nach denselben Regeln in ihrer Quelle. Zielstapel und insgesamt betroffene Fotos sind jeweils auf 1000 begrenzt; nicht verfügbare oder teilweise sichtbare Quellen werden abgelehnt. Beim Moduswechsel bleiben weiterhin passende Reihenfolge, Titelbild und Ausschlüsse erhalten.

Prüfen Sie die vom Server aktualisierte Vorschau und speichern Sie mit **Fotos stapeln**. Die Seite bleibt zur Ergebniskontrolle offen; die Benachrichtigung bietet **Rückgängig**, solange sie verfügbar ist und die Revisionen passen. **Weiter bearbeiten** lädt vor erneutem Speichern eine frische Vorschau. **Zurück zur Galerie** führt zur ursprünglichen Galerie oder zum Album mit der genauen URL zurück und beendet das bisherige Rückgängig. Verlassen ohne Speichern verwirft die Gruppierung; ausdrückliches Ablehnen bleibt gespeichert. Neuladen im Browser stellt die Auswahl nur für dasselbe Konto und nach erneuter Autorisierung her; eine URL ohne gültigen Auswahlzustand bietet einen Rückweg.

Das Zählabzeichen oder ein gestapeltes Foto öffnet die Fotoansicht mit Vorschaustreifen, Vor-/Zurück-Schaltflächen und Positionsanzeige in gespeicherter Reihenfolge. `←`/`→` wechseln an den Stapelgrenzen zur Sammlung, `↑`/`↓` bewegen sich direkt durch die Sammlung. **Stapel verwalten** öffnet einen zusätzlichen Dialog: Klicken Sie auf eine Miniatur oder nutzen Sie Links/Rechts für die große Vorschau, wählen Sie **Titelbild**, ändern Sie die Reihenfolge mit den Pfeilschaltflächen oder entfernen Sie Mitglieder. Allein das Öffnen behält die normale Bearbeitung bei: Entfernte Mitglieder werden unabhängig, nach Entfernen des Titelbilds wird das erste verbleibende gewählt, und unter zwei Mitgliedern oder mit **Stapel auflösen** wird die Gruppe aufgelöst. Das ausdrückliche **Hinzufügen ausgewählter Fotos** aus einem anderen Stapel wechselt zur Gruppierungsvorschau mit beiden Modi. Gruppierungsänderungen bewahren Dateien und Sichtungswerte; ausdrückliches Ablehnen ändert Sichtungswerte sofort.

- Aktionen für Bewertung, Behalten/Ablehnen, Metadaten, Download, Album und Löschen erweitern einen Stapel nie implizit.

**In der Galerie.** Ein Stapel klappt zu einer Kachel zusammen; **Alle Stapel aufklappen** ist eine gemerkte Einstellung. Filter und Albummitgliedschaft gelten für einzelne Fotos: Das Titelbild erscheint, wenn es passt, sonst das erste passende Mitglied. Das Durchblättern eines Stapels umgeht das automatische Ausblenden von Serien/Duplikaten. Zeitleiste und Karte zeigen einzelne Fotos.

**Auswählen.** Eine eingeklappte Kachel wählt nur das angezeigte Foto. Öffnen Sie den Stapel und nutzen Sie **Alle N Mitglieder auswählen**, um alle zu wählen. **Alle in der Ansicht auswählen**, die Prozent-Auswahl und `target:view` des Assistenten umfassen jedes passende Foto, auch eingeklappte Mitglieder, und Aktionen für die ganze Ansicht zeigen vorher die tatsächliche Fotozahl. In API-/Assistenten-Zusammenfassungen zählt `total` angezeigte Kacheln und `photo_total` Fotos.

**Datenschutz und Persistenz.**

- Stapel sind privat für ihren Eigentümer (im Einzelbenutzermodus die Installation). Das Bearbeiten erfordert Edition.
- Sie fehlen in öffentlichen Freigaben und Viewer-Exporten. Ein teilweise sichtbarer Stapel ist schreibgeschützt.
- Erneute Scans behalten Titelbild, Reihenfolge und Mitgliedschaft. Normale Datenbanksicherungen bewahren Stapel.
- Vollständige Viewer-Datenbankexporte lassen Stapel und intelligente Alben weg, deren Filter einen privaten Stapel nennen, sowie intelligente Alben mit unlesbaren Filtern (ungültiges JSON, zu tiefe Verschachtelung oder über 1 MiB). Inkrementelle Aktualisierungen bewahren die eigenen Alben und Stapel des Ziels.
- [Immich-Import/Übertragung von Stapeln](IMMICH.md#manuelle-stapel-importieren-und-übertragen) ist ein getrennter CLI-Vorgang.

**Vorgeschlagene Stapel** öffnet die ganzseitige Prüfung unter `/culling?mode=stacks` mit den aktuellen Galeriefiltern und einem Rückweg zur ursprünglichen Galerie oder zum Album. Bearbeitungsrechte sind erforderlich. Vorhandene Duplikat- und Seriengruppen werden ohne Ausblenden ihrer Mitglieder geprüft.

- Im Raster wählen `↑`/`↓` eine Gruppe, **Enter** öffnet ihre Dunkelkammer und **S** stapelt sie mit dem vorgeschlagenen Titelbild. In der Dunkelkammer fokussieren `←`/`→` ein Bild; **S** oder **Enter** stapelt mit diesem Titelbild. **X** überspringt; Stapeln und Überspringen bieten Rückgängig.
- **Ablehnen** oder **R** in der Dunkelkammer schließt das aktive Foto aus. Stapeln speichert verbleibende Fotos und erfordert mindestens zwei. Überspringen verwirft den ursprünglichen Vorschlag. Bei zu wenigen Fotos können Sie ausgeschlossene Fotos prüfen, Gruppen wechseln, rückgängig machen, überspringen oder zurückgehen. Die Ablehnung bleibt nach Abschluss eines Vorschlags gespeichert. Rückgängig für Stapeln oder Überspringen stellt dessen Ausschlüsse wieder her; ein späterer Vorschlag beginnt als neuer Entwurf.
- Die Dunkelkammer behält große zoombare Vorschau, Lupe, Vergleich und Miniaturstreifen. **Z** schaltet Zoom, **P** Fokus-Peaking, **F** Vollbild um; **G** wechselt das Kompositionsraster; **Escape** führt zum Gruppenraster zurück. **Mitglieder bearbeiten** öffnet einen zusätzlichen Dialog; bei nur noch einem Foto bietet er **Diesen Stapel überspringen**.
- Übersprungene Gruppen werden je Konto bis zur Änderung ihrer Mitglieder gespeichert. Gruppen mit bereits gestapelten Fotos oder Belichtungsreihen-/Panoramabildern werden ausgeschlossen; überlappende Gruppen werden ganz ausgeschlossen, mit Vorrang für Duplikate.
- Die Kopfzeile zählt geladene Vorschläge, nicht die gesamte Bibliothek. Ein Durchgang umfasst höchstens 20 Vorschläge und 2000 Fotos (1000 je Gruppe). Der nächste lädt erst automatisch, wenn alle geladenen Vorschläge gestapelt oder übersprungen wurden. **Vorschläge neu laden** lädt denselben Bereich erneut; **Zurück zur Galerie** führt zum Ursprung.
- Nicht in angehefteten Listen, Ähnliche Fotos oder der semantischen Suche verfügbar. Stapeln und Überspringen ändern weder Sichtungsentscheidungen noch Originale. Nur ausdrückliches Ablehnen ändert die Sichtungswerte.

### Fotokarten

- Vorschaubild mit Wertungsabzeichen. Fahren Sie darüber, um zu sehen, wo der Wert in Ihrer Bibliothek liegt („Top 18 % der Bibliothek“).
- Anklickbare Tags zum schnellen Filtern
- Personen-Avatare für erkannte Gesichter
- Kategorieabzeichen
- Rechtsklick (oder Shift+F10) öffnet das [Kontextmenü](#mehrfachauswahl--sammelaktionen)

Die Fotodetails gliedern Metriken in EXIF, Qualität, Komposition, Technik und Histogramm. Der letzte Tab bleibt gespeichert. Neben jedem endlichen Wert öffnet ein Diagrammknopf dessen Verteilung bei Bedarf, markiert das aktuelle Foto und wechselt zwischen Ihrer sichtbaren Bibliothek und der aktuellen Kategorie. Galeriefilter gelten dabei nicht; unzugängliche Fotos sind ausgeschlossen. Fehler bieten Erneut versuchen. Freigegebene Alben zeigen keine Bibliotheksverteilungen. Der EXIF-Tab zeigt zusätzlich die kleinbildäquivalente Brennweite, Belichtungskorrektur, Blitz (ausgelöst oder nicht ausgelöst), Weißabgleich, Messmodus, Bildabmessungen mit Megapixeln, Dateigröße, Ordner, Künstler und Copyright; er erscheint, wenn das Foto Kamera-EXIF oder eine gespeicherte Dateigröße hat. Die Zusammenfassungszeile der Detailseite enthält das Objektiv, und ihre Seitenleiste listet die Alben, die das Foto enthalten (manuelle und intelligente, nur solche, die Sie öffnen dürfen; ausgeblendet, wenn Alben deaktiviert sind). Ein Klick auf den Ordner kopiert seinen Pfad. In einer bestehenden Bibliothek bleiben die neuen Felder leer, bis `python facet.py --backfill-exif-meta` (oder ein erneuter Scan mit `--force`) läuft. Links zu geteilten Alben lassen Künstler und Copyright weg.

**Sammlungsleiste.** Auf breiten Bildschirmen (ab 1280 px) zeigt ein Foto aus der geladenen Galeriesammlung (außer bei Navigation aus der Zeitleiste) links eine Leiste mit diesen Fotos, mit denselben Filtern und derselben Sortierung. Ein Klick auf ein Vorschaubild öffnet es. Wenn ein Vorschaubild den Fokus hat, öffnen `↑`/`↓` das vorherige oder nächste Foto (ein Foto pro Taste, in einer oder zwei Spalten); Pos1/Ende öffnen das erste/letzte Foto im sichtbaren Abschnitt. `←`/`→` verhalten sich dort wie auf der übrigen Seite. **Mehr laden** holt die nächste Seite. Die Breite ändert man durch Ziehen am Trenner oder per Fokus mit Links/Rechts, Pos1 und Ende: schmal ein Foto pro Zeile, breit zwei. Ein Doppelklick darauf stellt die Standardbreite wieder her. Der Pfeil klappt sie ein. Die Leiste ändert nie die Filter, die Auswahl oder das Ziel von Zurück. Bei großen geladenen Sammlungen wechseln die Schaltflächen für vorherige und nächste geladene Fotos zwischen den Abschnitten.

Die Sets in der Fotoansicht zeigen und zählen jede Datei, einschließlich beider Dateien eines gruppierten RAW/JPEG-Paars. Die Galerie zählt dieses Paar als ein Foto.

### Mehrfachauswahl & Sammelaktionen

Wählen Sie Fotos über die Auswahlsteuerung oder die Leertaste aus; Umschalt+Klick wählt am Desktop im Auswahlmodus einen Bereich. Tippen Sie auf dem Telefon zuerst auf Auswählen und dann auf die Fotos; Abbrechen beendet den Auswahlmodus. Die kontextbezogene Leiste benennt ihre Zielfotos und bietet Leeren und Vergleichen; mit Bearbeitungszugang kommen Behalten/Ablehnen und weitere Schreibaktionen hinzu. Am Desktop öffnet **Aktionen** ein Menü mit höchstens zwei Ebenen: Alle auswählen und Umkehren; dann **Prüfen** (Favorit, Entscheidung zurücksetzen, 1–5 Sterne, Bewertung entfernen), **Zum Album hinzufügen**, **Als Serie markieren**, **Metadaten bearbeiten** (Aufnahmedatum, Ort, Schlagwörter) und **Herunterladen**, ein Untermenü der Downloadtypen, wenn darktable-Profile existieren; dann Fotos stapeln, Dateinamen kopieren, In Editor exportieren, In Ordner aussortieren und Aktualisieren; zuletzt Aus Facet entfernen und Löschen. Ohne Bearbeitungszugang enthält es nur Auswahl, Herunterladen und Dateinamen kopieren. Ein Befehl, den die Auswahl nicht ausführen kann, etwa Löschen bei einer Auswahl der ganzen Ansicht, bleibt deaktiviert aufgeführt, und sein Tooltip nennt den Grund. Auf dem Telefon öffnet Aktionen das Aktionsblatt. Für lesende Befehle gelten weiterhin ihre üblichen Zugriffsregeln.

Der Vergleichsfilmstreifen zeigt die Referenz und erlaubt die direkte Kandidatenwahl. Das aktive Fenster ist unabhängig markiert. Aus Vergleich entfernen ändert nur diese Ansicht, nie Behalten/Ablehnen oder die Galerieauswahl; Wiederherstellen bringt entfernte Fotos zurück. Ein einzelnes verbleibendes Foto bleibt prüfbar. Rasterkarten mit Details zeigen das ganze Foto in einem einheitlichen 4:3-Rahmen; Mosaik behält justierte Zeilen.

- **Favorit** — Alle als Favorit markieren (hebt Ablehnung auf)
- **Ablehnen** — Alle als abgelehnt markieren (hebt Favorit und Bewertung auf)
- **Bewerten** — Sternebewertung (1–5) setzen oder löschen
- **Zu Album hinzufügen** — Zu einem bestehenden oder neuen Album hinzufügen
- **Schlagwörter bearbeiten** — Vorschau zum Hinzufügen/Entfernen eines [manuellen Tags](#manuelle-tags), zum Ersetzen mit einem Schlagwort pro Zeile oder zum Löschen aller manuellen Tags. KI-Tags bleiben erhalten.
- **Alle auswählen** — Bei leerer Auswahl wird jedes Foto gewählt, auf das die Filter zutreffen, nicht nur die geladenen Seiten. Sind bereits Fotos gewählt, kommen die geladenen Fotos hinzu, und es wird angeboten, auf die ganze Ansicht zu erweitern. Aktionen für die ganze Ansicht bestätigen zuerst die genaue Fotozahl.
- **Umkehren** — Die Auswahl gegen ihr Komplement tauschen. Bei leerer Auswahl ist das die ganze Ansicht. Bei nicht leerer Auswahl bleibt es auf geladene Fotos begrenzt: erst die Behalte-Kandidaten wählen, umkehren, ablehnen.

Die Auswahlleiste zählt ausgewählte Fotos außerhalb der geladenen Kacheln; Stapelaktionen betreffen die gesamte ausdrückliche Auswahl. Die Statuszeile nennt Ausschlüsse der ganzen Ansicht: „Alle passenden Fotos außer N“. Vergleichen benötigt 2–100 ausdrücklich ausgewählte, geladene Fotos und öffnet nie stillschweigend nur einen Teil.

- **Vergleichen** — öffnet 2–100 ausdrücklich ausgewählte, geladene Fotos mit höchstens vier sichtbaren Teilansichten im eigenen Arbeitsbereich `/photo-compare`. Klicken Sie auf eine Teilansicht und dann auf eine Miniatur im Filmstreifen, um dieses Foto dort anzuzeigen; der Hinweis unter den Teilansichten nennt die ersetzte Teilansicht. Die Stecknadel macht einen Kandidaten zur Referenz und verschiebt die bisherige Referenz an die Kandidatenposition. Zwei Ansichten behält diese Referenz bei, während Vorheriger/Nächster die Kandidaten durchläuft; beim Ausschalten erscheinen alle verbleibenden Teilansichten wieder. Entfernen ändert nur diese Ansicht; Wiederherstellen bringt entfernte Teilansichten zurück. Die Inspektion beginnt gekoppelt. Entkoppeln erlaubt unabhängiges Ausrichten; erneutes Koppeln erhält die Ausschnitte und überträgt nachfolgende relative Zoom- und Verschiebebewegungen auf den gesamten Satz. Zurücksetzen passt alle Fotos ein. Zoomen Sie mit dem Mausrad, per Doppelklick oder mit der Tastatur, auf Touchscreens per Pinch-Geste, Ziehen oder mit den −/Einpassen/+-Schaltflächen jeder Teilansicht; mit einer Maus sind diese Schaltflächen ausgeblendet und die Statuszeile der Teilansicht zeigt die Zoomstufe; Z schaltet die Lupe für angezeigte Pixel um. Prüfen öffnet gespeicherte Gesichts-/Motivausschnitte und Beurteilungsdetails. Gekoppelte Bewegungen richten keine Motive aus. Zurück oder Escape führt zur erfassten Sammlungsabfrage und Auswahl zurück; Escape schließt zuerst Prüfen. Die Mitglieder bleiben nur im Arbeitsspeicher dieses Tabs erhalten. Neuladen oder eine direkte URL ohne gültige Sitzung führt deshalb zur Galerie zurück. Dieser Arbeitsbereich ändert niemals Bewertungen, Behalten/Ablehnen oder die Zusammensetzung der Galerie.
- **Dateinamen kopieren** — Dateinamen in die Zwischenablage kopieren. Ein Kopieren der ganzen Ansicht bestätigt zuerst; über 10 000 Fotos wird abgelehnt.
- **Exportieren** — XMP-Sidecars neben die Dateien schreiben (siehe [Editor-Export](#editor-export))
- **In Ordner aussortieren** — Behaltene kopieren oder Abgelehnte in einen Ordner verschieben/in den Papierkorb legen (siehe [In Ordner aussortieren](#in-ordner-aussortieren))
- **Löschen** — Fotos in den Systempapierkorb legen (siehe [Löschen](#löschen)). Nur sichtbar, wenn `viewer.cull.allow_trash` an ist. Deaktiviert bei einer Auswahl „Alle in der Ansicht“: wählen Sie Fotos ausdrücklich aus.
- **Herunterladen** — Die ausgewählten Fotos herunterladen
- Heben Sie die Auswahl mit Escape oder der Schaltfläche „Löschen“ auf. Auch das Ändern von Filtern, Suche oder Album hebt sie mit einem Hinweis auf, damit keine verborgene Auswahl das Ziel einer Aktion bleibt. Nur die Sortierung zu ändern behält sie bei.

Klicken Sie auf ein Foto, um es zu öffnen. Zum Auswählen drücken Sie in der Werkzeugleiste **Auswählen** (oder die Leertaste auf einem fokussierten Foto): Im Auswahlmodus schaltet ein Klick ein Foto um und Umschalt+Klick wählt einen Bereich. Der Auswahlmodus endet, wenn Sie ihn abbrechen, wenn eine Stapelaktion (Behalten, Ablehnen, Bewertung, Album, Aussortieren …) abgeschlossen ist und die Auswahl leert, oder wenn sich Filter, Suche oder Album ändern. Ein durch direktes Auswählen gestarteter Modus endet außerdem, wenn das letzte Foto abgewählt wird.

**Kontextmenü.** Klicken Sie mit der rechten Maustaste auf ein Foto, oder fokussieren Sie es und drücken Sie Shift+F10 bzw. die Menütaste.

- Bei einem Foto innerhalb einer Auswahl mehrerer Fotos wirkt es auf die gesamte Auswahl mit den Aktionen der Leiste (außer Umkehren und Alle auswählen), einschließlich **Schlagwörter bearbeiten**.
- Bei jedem anderen Foto wirkt es nur auf dieses und bietet zusätzlich Foto öffnen, Öffnen in… (wenn ein [Add-on](#ein-foto-in-einem-add-on-öffnen) eine Seite hat), Ähnliche finden, Warum diese Bewertung?, Metadaten in Datei schreiben und Gesicht einer Person zuweisen (wenn das Foto nicht zugewiesene Gesichter hat), jeweils unter ihren Bedingungen.
- Das Aussortieren eines einzelnen Fotos aus dem Menü nimmt nur dieses Foto aus der Auswahl.
- Auf Geräten mit Touch-Bedienung (`hover: none` und `pointer: coarse`) nicht angeboten; nutzen Sie dort das Aktionsblatt.

Der Vergleich ausgewählter Fotos zeigt Teilansichten und den Ersetzungshinweis auch auf dem Handy. Lange Namen behalten ein unterscheidendes Ende; der Filmstreifen hat einen Tab-Stopp, Pfeile links/rechts, Pos1 und Ende bewegen den Fokus, Enter weist das Foto zu. Prüfen hat eine Überschrift und eine Schließen-Schaltfläche; der Fokus wechselt hinein und beim Schließen zurück. Auf schmalen Bildschirmen und mit groben Zeigegeräten sind Bedienflächen mindestens 44 Pixel groß. Bereit bleibt für Screenreader verfügbar, während Bildquelle und Fehler sichtbar bleiben. Verschieben ist auf jedes eingepasste Bild begrenzt, auch bei gekoppelten Ansichten und Größenänderungen. Einpassen, Bildwechsel oder verlorene Zeigererfassung beendet Ziehen. Diese Grenzen gelten für die Vergleichsinspektion und erhalten den Culling-Ablauf. Entfernen und Wiederherstellen ändern nur diesen schreibgeschützten Arbeitsbereich, keine Bewertungen, Behalten/Ablehnen, Galeriemitgliedschaft oder das erfasste Zurück-Ziel. Gekoppelte Ansichten halten an ihren eigenen Bildrändern an und können dadurch ihre relative Ausrichtung verlieren. Einpassen zentriert sie und richtet sie wieder aus. In schmalen Ansichten haben Bildquelle und Fehlerbehebung eine eigene Zeile, damit Wiederholen die Zoomtasten nicht überlappt. Ist die Bildunterschrift der Teilansicht für die Pinnadel zu schmal, lässt sich die Referenz weiterhin im Filmstreifen ersetzen.

### Erfasste Bearbeitungen und Inspektion

Sammelvorschauen legen vor Anwenden die Zielpfade fest. Bei einer Auswahl der gesamten Ansicht schließen sie passende eingeklappte und außerhalb des Bildschirms liegende Mitglieder ein und abgewählte Fotos aus. Sie unterscheiden geladene Beobachtungen von unbekannten Werten; ein zu großer Umfang wird abgelehnt statt gekürzt. Eine spätere Auswahl kann eine angenommene Bearbeitung nicht auf andere Fotos umlenken. Anfragen werden in begrenzten Teilmengen gespeichert, nicht als eine Transaktion über die gesamte Auswahl.

Bei Bewertungen stehen Setzen und Löschen zur Verfügung. Manuelle Tags bieten Hinzufügen, Entfernen, Ersetzen und Löschen; andere Felder und KI-Tags bleiben unverändert. Ersetzen/Löschen darf nach einer ungewissen Antwort nicht blind wiederholt werden: Laden Sie das Ergebnis neu und prüfen Sie es zuerst. Änderungen an Zugriff oder Konto stoppen neue Teilmengen. Auch beim Start einer Navigation werden keine weiteren Teilmengen manueller Tags gesendet. Eine bereits gesendete Anfrage kann noch abgeschlossen werden.

Die Inspektion gehört zum angezeigten Foto, unabhängig von der ausgewählten Sammelbearbeitung. KI-Beurteilungen, persönliche Sterne, Behalten/Ablehnen und der Vorschlag für das beste Gruppenfoto sind getrennt. Fehlende Messwerte heißen Nicht verfügbar; null ist ein gültiger Messwert. Darstellungsbeschriftungen nennen das dekodierte Bild und seine Abmessungen sowie Lade-, Fehler- und Wiederholungszustände. Vergrößerung und Lupe prüfen angezeigte Pixel, keine RAW-Sensordaten. Die Histogrammherkunft unterscheidet gespeicherte Darstellungen von Schätzungen aus Miniaturen. Gespeicherte Gesichts-/Motivausschnitte können die manuelle Prüfung unterstützen; bei fehlender oder mehrdeutiger Zuordnung bleibt manuelles Ausrichten verfügbar. Gekoppelte Bewegungen sind keine Motivausrichtung.

Unter **Benutzermenü → Anzeige** lässt sich **Informationen zur Bildquelle anzeigen** ausschalten, um auf der Fotoseite den Quellnamen und die Pixelmaße auszublenden. Zoom und Einpassen bleiben als schwebende Bedienelemente unten rechts verfügbar, ohne eine zusätzliche Zeile unter dem Bild. Ladestatus, Fehler und die Möglichkeit zum erneuten Versuch bleiben sichtbar. Die Einstellung ist standardmäßig aktiviert und wird in diesem Browser gespeichert.

Auf der geöffneten Fotoseite beginnt der Prüfbereich mit den Prüfelementen, ohne Titel und ohne Trennlinie darüber: Behalten/Unentschieden/Ablehnen, dann die Bewertungssterne mit dem Favoritenknopf in derselben Zeile. Die drei beschrifteten Entscheidungssegmente zeigen den aktuellen Zustand. Unter dem Bild stehen **−**, **Einpassen** und **+**; Einpassen beendet auch ein laufendes Verschieben. Die Pfeile wechseln zum vorherigen/nächsten Eintrag der aktuellen Galeriesammlung und laden bei Bedarf eine weitere Seite, auch beim Titelbild eines Stapels. Auf dem Smartphone darf der Dateiname umbrechen; die Einstellungen für Gesichtsrahmen stehen unter **Mehr**.

Sammlungspfeile und Positionsanzeige bleiben bei jedem Stapelmitglied sichtbar und verwenden die Sammlungsposition des geladenen Titelbilds. `←`/`→` durchsuchen den Stapel und wechseln am ersten oder letzten Mitglied zur Sammlung. Zeigt die Galerie ein Bild einer Serie, Belichtungsreihe, eines Panoramas oder einer Duplikatgruppe, durchlaufen dieselben Tasten die Bilder der Gruppe in der Reihenfolge ihres Streifens und wechseln dann zur Sammlung; ein von der Galerie ausgeblendetes Bild behält die Sammlungsposition des Bildes, das sie anzeigt. Listet die Galerie mehrere Bilder der Gruppe auf oder liegt das Foto in einem Stapel, gilt stattdessen die Reihenfolge der Sammlung. Auf breiten Bildschirmen (ab 1024 px) überspringen `↑`/`↓` die Gruppe und wechseln zum vorherigen oder nächsten Foto der Sammlung oder der Zeitleiste. Das Panel Fotodetails ist wie das Detailpanel der Galerie aufgebaut: die Prüfelemente, die Datumszeile und die Beschreibungsfelder, dann die Tabs EXIF, Qualität, Komposition, Technisch und Histogramm; der Status Bereit bleibt für Screenreader verfügbar, ohne sichtbaren Zusatztext.

Die Positionsanzeige am Bild benennt die Sammlung ausdrücklich. Aufklappbare Abschnitte zeigen Pfeile, die sich beim Öffnen drehen. Die Prüfelemente bleiben zuerst und bleiben auf breiten Bildschirmen beim Scrollen des Panels oben fixiert. Aufnahmedatum und Kategorie teilen sich eine Zeile; die Zeile darunter zeigt immer die Aufnahmeeinstellungen: Kamera, Brennweite, Blende, Verschlusszeit und ISO. Danach folgen Beschriftung, Tags, Standort und Personen, dann die Metrik-Tabs und die Gruppe, deren Leiste in Panelbreite fünf Miniaturen pro Reihe zeigt. Im Bearbeitungsmodus erscheint eine fehlende Beschriftung, ein fehlendes Schlagwort oder ein fehlender Standort als kompakte Aktion **Beschriftung**, **Schlagwort** oder **Standort** statt als leeres Feld; **Schlagwort** öffnet das Eingabefeld, das Escape wieder schließt. Schreibgeschützte Ansichten lassen leere Felder weg. **Metadatenquellen** und **Zugehörige Dateien** schließen das Panel als Akkordeon ab, das jeweils nur einen Abschnitt öffnet. Metadatenquellen zeigt Feld, Wert und Quelle in einer Tabelle; eine Quelle, die alle Felder teilen, steht einmal darunter. Zugehörige Dateien listet die RAW-, JPEG- und Sidecar-Dateien neben dem Foto auf; das Foto selbst steht nur dort, wenn seine eigene Datei fehlt, ein Link oder nicht lesbar ist. Der Abschnitt erscheint nur, wenn es eine Datei aufzulisten, eine RAW/JPEG-Gruppe, einen Hinweis oder einen fehlgeschlagenen Lesevorgang gibt; der Abschnitt enthält die Gruppierung als RAW/JPEG-Foto direkt, ohne verschachtelten Abschnitt. Hilfe ist ein ?-Symbol neben dem, was sie erklärt: Bildquellen und Vergrößerung neben der Leiste unter dem Bild, die Hilfe zu Metadaten und zugehörigen Dateien neben deren Inhalt und die Hilfe zu den Messwerten in der Zeile der KI-Bewertung. Bearbeitungs- und Tag-Steuerelemente haben auf schmalen Bildschirmen und bei groben Zeigegeräten mindestens 44 Pixel große Bedienflächen; am Desktop bleiben sie kompakt.

Auf dem Handy erhält der Dateiname eine eigene Zeile über die gesamte Breite mit bis zu zwei Textzeilen. Sehr lange Namen behalten Anfang und unterscheidendes Ende. Schmale Bildanzeigen behalten die Quellenbezeichnung sichtbar; nicht passende Abmessungen bleiben für Screenreader verfügbar. Lade- und Fehlertexte bleiben sichtbar. Favoriten-, Zoom- und Symbolschaltflächen im Kopfbereich haben bei groben Zeigegeräten mindestens 44 Pixel große Bedienflächen. Unter 1024 px Breite füllt die Schaltfläche **Vollbild** oben links auf dem Foto das ganze Fenster damit: Zwei Finger zoomen, Ziehen verschiebt und Doppeltippen zeigt die tatsächlichen Pixel, ohne dass die Seite scrollt. Dieselbe Schaltfläche oder **Escape** schließt es.

Beim Vergrößern eines Vergleichsbilds zeigt eine kleine Übersicht das ganze Foto mit einem roten Rahmen um den sichtbaren Bereich. Der Rahmen folgt Schwenken und Zoomen, auch bei gekoppelten Ansichten, und verschwindet bei „Einpassen“.

Die Fotoseite zoomt bis auf 400 % der tatsächlichen Pixel des Fotos (mindestens das 5-Fache der eingepassten Größe). Die Schaltfläche **1:1** neben **Einpassen**, ein Doppelklick oder `Z` zeigt die tatsächlichen Pixel, ein Bildpixel pro Bildschirmpixel, und die Schaltfläche leuchtet, solange sie angezeigt werden, außer bei „Einpassen“; ein Doppelklick zoomt dorthin, wohin Sie zeigen, und ein zweiter Doppelklick oder `Z` kehrt zu „Einpassen“ zurück. Mausrad und Fingerzoom zoomen um den Mauszeiger bzw. Ihre Finger. In einer Richtung, in der das Foto kleiner als die Fläche ist, bleibt es zentriert, bis es groß genug ist, um diese Stelle zu erreichen. Ein Foto, das „Einpassen“ schon in voller Größe zeigt, geht stattdessen auf 2×. Die Taste lässt sich unter **Tastenkürzel anpassen** ändern.

Fokussieren Sie die Bildfläche: +/− zoomt, Pfeiltasten verschieben das vergrößerte Bild und Pos1 passt es ein. Eingepasst zeigt die Seite ein Rendering mit bis zu 1920 px; das Bild in voller Größe lädt beim Zoomen, oder sofort auf einem Bildschirm, der mehr Pixel zeigen kann, und bei GIF, WebP oder AVIF, die animiert sein können. Auf einem HDR-Bildschirm ersetzt bei einem JPEG das Bild in voller Größe das Rendering, sobald es geladen ist. Bei eingepasstem Bild wechseln die Pfeile wieder das Foto; Tab verlässt die Bildfläche. Beim Wechsel der Darstellung wird nur ein Bildname vorgelesen. Stapelminiaturen markieren das aktive Mitglied und nennen Dateinamen statt Serverpfaden. Die Sammlungsminiaturen haben einen Tab-Stopp; `↑`/`↓`, Pos1 und Ende öffnen das erreichte Foto. Auf dem Handy bleiben Anfang und unterscheidendes Ende langer Dateinamen sichtbar. Die Prüfelemente stehen zuerst; Aufnahmedatum und Kategorie folgen, fehlende Daten werden benannt. **Analyse** in der Kopfzeile und **Warum diese Bewertung?** in der KI-Bewertungszeile öffnen beide die Bewertungserklärung. Lange Tags umbrechen im Panel. Kleine Bildanzeigen behalten die Quellenbezeichnung; nicht sichtbare Abmessungen bleiben für Screenreader verfügbar.

Liegt neben einem Foto in einem anderen Format (JPEG, HEIF, TIFF, PNG usw.) ein gleichnamiges RAW, zeigt ein Umschalter in der oberen rechten Ecke des Bildes (**JPG | RAW**, das eigene Format des Fotos zuerst) eine der beiden Dateien. Das RAW sieht so aus, wie Facet jedes RAW zeigt: die eigene Vorschau der Kamera in voller Größe, wenn die Datei eine enthält, sonst eine Konvertierung, wie unter [RAW-Dekodierung](CONFIGURATION.md#raw-dekodierung) eingestellt. Jedes Foto öffnet mit seiner eigenen Datei. Im vergrößerten Zustand behält der Umschalter denselben Teil des Bildes im Blick (ein später in einem Editor zugeschnittenes Foto kann sich verschieben), und die Zoomgrenze und **1:1** richten sich nach den Pixeln der angezeigten Datei. Gesichts- und Objektrahmen sowie die Anmerkungen eines Plugins werden über einem RAW ausgeblendet, dessen Bildausschnitt vom Foto abweicht, zum Beispiel nach einem Zuschnitt in der Kamera. Das Menü **Herunterladen** der Fotoseite bietet auch die RAW-Datei an. Bei mehreren Konten wird das RAW nur angeboten, wenn es selbst ein Foto der Bibliothek ist, das das Konto sehen kann.

Bei vergrößerter Ansicht verschieben Touch-Gesten das Bild; Einpassen stellt normales Seitenscrollen wieder her. Verschiebegrenzen folgen dem eingepassten Bild in jeder Richtung, damit bei starker Vergrößerung alle Ränder erreichbar bleiben und Herauszoomen die Grenzen einhält. Lange Bildunterschriften und Personennamen umbrechen im Detailbereich.

### Top N% behalten

Das Steuerelement **Top % behalten** in der Symbolleiste (Bearbeitungsmodus) sortiert die gesamte gefilterte Ansicht in einem Schritt aus. Legen Sie einen Prozentsatz fest. Facet ordnet die Ansicht nach der **aktuellen Sortierung** (Gesamtwertung, Mein Geschmack, Beste Auswahl, Schärfe, …), behält den oberen Anteil und **wählt den Rest aus**. Lehnen Sie ihn über die Aktionsleiste ab, nachdem Sie einzelne Fotos abgewählt haben, die Sie verschonen möchten.

- Es wird nichts verschoben oder gelöscht; es befüllt nur die Auswahl. Ablehnungen trainieren weiterhin „Mein Geschmack“.
- Die Auswahl ist auf 5000 Fotos begrenzt. Grenzen Sie bei einer größeren Ansicht den Filter ein (Album, Datum, Person…).
- Unter den Standardwerten `hide_brackets` / `hide_panoramas` zählt eine Belichtungsreihe oder ein Panorama als **ein** Foto.

### KI-Bearbeitungen

Ein KI-Werkzeug kann über das Assistenten-Werkzeug `import_ai_edit` eine bearbeitete Kopie eines Fotos in die Bibliothek bringen (siehe [KI-Agenten](AGENTS.md)). Der Assistent sendet das Bild selbst; Facet schreibt eine eigene Kopie neben das Original als `{name}_{suffix}_{revision}{ext}`, etwa `IMG_3533_agy_1.JPG`, und scannt sie einzeln. Beim Import löscht oder überschreibt Facet nie eine Datei.

- Die Galerie markiert eine Bearbeitung oben auf der Kachel mit ✨ **KI**. ✨ steht nur für das, was eine KI gemacht oder ausgewählt hat.
- Eine Bearbeitung landet immer in der Serie ihres Originals: Der Import legt sie dort ab, und jeder spätere Scan behält sie dort, unabhängig vom Aufnahmezeitpunkt. „Bestes der Serie“ zeigt die höher bewertete, Bearbeitung oder Original, sofern die Duplikaterkennung sie nicht ausblendet und Sie weder eine der beiden behalten oder abgelehnt noch die Serie aussortiert haben.
- Auf der Fotoseite listet der Serienstreifen zuerst die Aufnahmen, die die Galerie behält, dann die KI-Bearbeitungen mit ✨ **KI** und zuletzt die ausgeblendeten Blinzler mit **BLINZ**.

### Aus anderen Fotos erstellte Fotos

Ein Add-on, das Fotos zusammenfügt, etwa [facet-merge](ADDONS.md#facet-merge), teilt Facet mit, welche Fotos es verwendet hat. Die Seite des neuen Fotos zeigt dann **Aus N Fotos erstellt**, und die Seite jedes dieser Fotos **Für N Fotos verwendet**. Klicken Sie auf ein Bild, um es zu öffnen.

- Ein solches Foto steht für sich: Facet blendet es nicht als Duplikat der Fotos aus, aus denen es entstand, und legt es nicht in deren Serie, Belichtungsreihe oder Panorama, und die **Auswahl** stellt es ihnen nie gegenüber. War es beim Verknüpfen durch das Add-on schon in einer ihrer Gruppen, verlässt es diese sofort, außer einer Belichtungsreihe oder einem Panorama, dem Sie es selbst zugeordnet haben.
- Facet scannt das neue Foto sofort, wenn Sie Scans aus dem Viewer starten dürfen (`viewer.features.show_scan_button`), sonst beim nächsten Scan.
- Facet selbst fügt nichts zusammen.

### Ein Foto in einem Add-on öffnen

**Öffnen in…** übergibt ein Foto an ein [Add-on](ADDONS.md) mit eigener Seite, zum Beispiel um es zusammenzufügen. Sie finden es auf der Fotoseite, im Kontextmenü eines Fotos in der Galerie und bei den Belichtungsreihen und Panoramen in der **Auswahl**. Die Seite öffnet sich in einem neuen Tab mit dem Pfad des Fotos (bei einer Reihe dem eines ihrer Fotos) und der Sprache von Facet.

- Es erscheint, sobald ein installiertes Add-on eine Seite nennt, und nur dort, wo sich auch die Seite **Add-ons** im Benutzermenü für Sie öffnet.
- Ein Add-on, dessen Seite auf `localhost` liegt, öffnet sich nur in einem Browser auf dem Computer, auf dem es läuft.
- Facet startet kein Add-on: Lädt die Seite nicht, starten Sie zuerst das Add-on.

### Vom Assistenten angeheftete Liste

Zeigt Ihnen ein über [KI-Agenten (MCP)](AGENTS.md) verbundener Assistent eine exakte Fotoliste, zeigt die Galerie sie in der Reihenfolge des Assistenten. Eine Statuszeile nennt die Zahl der gewählten Fotos; **Zur üblichen Ansicht zurück** stellt Ihre Filter wieder her.

- Solange die Liste gezeigt wird, sind die Filterleiste, Tag-Chips, Personen-Avatare, **Ähnliche finden** und filterbezogene Aktionen (etwa **Top N % behalten**) ausgeblendet. Ein Albumwechsel ersetzt die Liste weiterhin.
- Das Anzeigen einer Liste hebt Ihre Auswahl und die Seitenleiste auf.
- Schreibvorgänge des Assistenten erscheinen ohne Neuladen: Geänderte Karten aktualisieren sich, gelöschte Fotos verlassen die Liste. Ein von `cull_apply` verschobenes oder in den Papierkorb gelegtes Foto bleibt. Pro Schub erscheint eine Meldung „Der Assistent hat N Fotos geändert“. Siehe [Live-Aktualisierung](AGENTS.md#live-aktualisierung).

**Chip „Assistent aktiv“.** Solange ein Assistent in Ihrem Tab arbeitet, zeigt die Kopfzeile nach jedem Schreibvorgang oder Befehl einige Sekunden lang einen Chip **Assistent aktiv**. Ein Klick öffnet **Assistenten-Aktivität**: die letzten 50 Aktionen dieser Sitzung (beim Neuladen verloren) mit Tool, Anzahl der Fotos und Uhrzeit. Aktionen, die Fotos benannten, haben **Fotos anzeigen**. Auf Anfrage teilt der Tab dem Assistenten mit, auf welchem Foto Ihr Cursor steht (`focused`) und was Sie seit seinem letzten Blick getan haben (`user_activity`). Von selbst wird nichts gesendet. Siehe [Den geöffneten Tab steuern](AGENTS.md#den-geöffneten-tab-steuern).

**Assistenten-Schaltfläche.** Die Roboter-Schaltfläche in der Kopfzeile (auf dem Telefon eine Zeile im Benutzermenü) lässt Assistenten Ihr Konto nutzen oder stoppt sie alle mit einem Klick. Abmelden stoppt sie ebenfalls. Siehe [Zugriff ein- und ausschalten](AGENTS.md#zugriff-ein--und-ausschalten).

### In Ordner aussortieren

**In Ordner aussortieren…** in der Sammelaktionsleiste (Bearbeitungsmodus) kopiert Behaltene oder verschiebt/entsorgt Abgelehnte in einen Zielordner. Papierkorb bedeutet den Systempapierkorb, nie ein endgültiges Löschen, und erfordert `viewer.cull.allow_trash`.

- **Jeder Lauf beginnt als Trockenlauf.** Sie sehen eine Vorschau, bevor etwas geschrieben wird; Verschieben/Papierkorb laufen nur mit einem ausdrücklichen `dry_run=false`.
- Die Vorschau zeigt eine Kachel pro Foto, die neueste Aufnahme zuerst, 24 pro Seite: Miniaturbild, Dateiname, Aufnahmedatum, KI-Bewertung, Kategorie, Größe und wie viele Begleitdateien dazugehören. Über den Kacheln stehen die Anzahl der Fotos, die Anzahl der Dateien und ihre Gesamtgröße. Klicken Sie auf ein Foto, um es neben seinen Details und jeder Datei, die die Aktion betrifft, zu vergrößern; die Pfeiltasten im Dialog oder ←/→ blättern durch die Fotos. Beim Verschieben oder Entsorgen setzt **Ablehnung aufheben**, auf einer Kachel oder in der vergrößerten Ansicht, das Foto zurück auf Offen und aktualisiert die Vorschau ohne es; **Wieder ablehnen** in der folgenden Meldung nimmt das zurück. Nach dem Ändern einer Option ist eine neue Vorschau nötig. Die Bestätigung für den Papierkorb nennt die Anzahl der Dateien, einschließlich aktivierter Begleitdateien.
- **Fotos, die schon nicht mehr auf dem Datenträger liegen,** werden in einem eigenen Kasten gezählt. **Als verschwunden markieren** blendet sie in der Galerie und in späteren Vorschauen aus; ihre Entscheidungen trainieren weiter „Mein Geschmack“. Ein Foto wird markiert, wenn der Bibliotheksordner, zu dem es gehört (sein Scan-Verzeichnis), vorhanden und nicht leer ist, auch wenn Sie seinen eigenen Unterordner geleert oder gelöscht haben; ein Foto auf einem abgezogenen Laufwerk bleibt unberührt.
- **Entsorgte oder verschobene Fotos bleiben in der Bibliothek.** Ihre Zeilen und Entscheidungen bleiben für „Mein Geschmack“ erhalten, und jede Karte zeigt **Im Papierkorb**, **Verschoben** oder **Verschwunden**. Galerie, intelligente Alben und die Dunkelkammer lassen sie aus; die Zeile **Dateien** im Tab Prüfen zeigt sie wieder (Auf dem Datenträger, Nicht mehr auf dem Datenträger, Alle; „Nicht mehr auf dem Datenträger“ und „Alle“ schließen abgelehnte Fotos ein). Ein Scan, der die Datei wiederfindet, oder das [Neuverknüpfen](RELINK.md) einer verschobenen Datei hebt die Markierung auf. Auch Zähler in der Seitenleiste, Ordner, Zeitleiste, Karte, Erinnerungen, Suche und Statistik lassen sie aus, damit ihre Zahlen zur Galerie passen. Bei einem logischen RAW/JPEG-Foto zeigen Auf dem Datenträger und Nicht mehr auf dem Datenträger jeweils eine passende Datei an, sofern vorhanden. Die gewählte Hauptdatei bleibt dieselbe.
- **Der Server wählt die Dateien anhand des Status jedes Fotos.** Kopieren wirkt nur auf Behaltene, Verschieben/Papierkorb nur auf Abgelehnte. Alles andere wird als `excluded_by_state` gemeldet. Der Client kann keine Liste zu löschender Dateien übergeben.
- **Begleitdateien sind optional.** Das Ablehnen eines JPEGs nimmt sein RAW nicht mit, solange Sie nicht **Zugehörige RAW- und Begleitdateien einbeziehen** (`include_companions`) ankreuzen.
- **Die Sicherheit der Begleitdateien gilt auch beim Löschen.** Wenn Begleitdateien aktiviert sind, verweigern Vorschau und Ausführung die gesamte Anfrage vor jeder Änderung, wenn eine Begleitdatei zu einem nicht sichtbaren indexierten Foto gehört oder der Dateibestand nicht verfügbar, verlinkt oder mehrdeutig ist. Prüfen Sie die Dateien oder deaktivieren Sie Begleitdateien, um nur die ausgewählten Fotos zu bearbeiten.
- Unter macOS und Windows behalten RAW-Begleitdateien ihre Dateinamen auf dem Datenträger, einschließlich großgeschriebener Erweiterungen; unter Windows gilt das auch für `.xmp`-Sidecars.

**Verfügbarkeit von „Abgelehnte in den Papierkorb“.** Die Option erscheint nur, wenn `viewer.cull.allow_trash` an ist *und* das Paket `send2trash` installiert ist (`/api/config` meldet `cull.trash_available: true`). Andernfalls nennt der Dialog den Grund: „das Paket `send2trash` ist nicht installiert“ oder „ein Administrator hat den Papierkorb deaktiviert“.

**Mehrbild-Sets.** Unter den Standardwerten `hide_brackets` / `hide_panoramas` enthält die Auswahl nur die Basisbelichtung einer Belichtungsreihe oder das mittlere Bild eines Panoramas. Standardmäßig wirkt das Aussortieren eines Sets daher auf diese **eine** Datei. Zwei Kontrollkästchen weiten es aus:

- **Zugehörige RAW- und Begleitdateien einbeziehen** (`include_companions`) fügt das RAW derselben Aufnahme und ihre Sidecar-Dateien hinzu: `.xmp`, `.acr` von Adobe (Camera Raw und Lightroom: Masken und KI-Bearbeitungen) und `.dtdata` von darktable (Rastermasken), auch die nach dem RAW benannten (`shot.raf.xmp`), und Facets eigene `shot.jpg.facet.xmp`.
- **Sequenzgeschwister einbeziehen** (`include_sequence_siblings`) fügt die anderen Aufnahmen des Sets hinzu, aber nur jene, deren eigener Behalten-/Ablehnen-Status zur Aktion passt. Behaltene Aufnahmen werden nie entsorgt, weil ein Geschwister abgelehnt wurde. Eine Aufnahme, die Sie abgewählt haben, wird nie wieder hinzugezogen.
- Die Vorschau meldet immer, wie viele Geschwister-Aufnahmen existieren (`sequence_siblings`). `matched` unterscheidet „nichts kam infrage“ von einem leeren Ergebnis.
- Wird das Leitfoto eines Sets verschoben oder entsorgt, rückt ein überlebendes Geschwister nach, sodass das Set sichtbar bleibt. Dasselbe gilt für das Leitfoto einer Serie (etwa eine KI-Bearbeitung, die ihre Serie anführte): Das beste verbliebene Bild wird Leitfoto.
- Um eine genaue Teilmenge eines Sets zu wählen, öffnen Sie es zuerst über die Aktion „dieses Set in der Galerie öffnen“ der Fotodetailansicht. Diese Ansicht zeigt jede Aufnahme, die die Ausblende-Schalter übrig lassen (Blinzler und abgelehnte Aufnahmen sind standardmäßig ausgeblendet); ihre Leiste nennt, wie viele ausgeblendet sind und warum, und „Alle anzeigen“ holt sie zurück, bis Sie das Set schließen, nur für diese Ansicht (die gespeicherten Anzeigeoptionen bleiben unverändert). Der Set-Kopf der Fotodetailansicht zählt Blinzler und markiert jeden.

Ein filterbasiertes Aussortieren folgt denselben Filterregeln wie die Galerie, den Fototyp eingeschlossen. Eine Ansicht mit über 10 000 Fotos wird abgelehnt statt abgeschnitten, auch bei einem Trockenlauf: Grenzen Sie sie ein (Album, Datum, Person…) und versuchen Sie es erneut. Details: [API.md](../API.md).

**Wohin Sie schreiben können.** Ohne `viewer.export.allowed_target_dirs` schreibt Facet nur in Ihre Scan-Verzeichnisse. Ein Unterordner des Fotobaums (z. B. `_rejected`) funktioniert ohne Einrichtung. Für einen Ordner anderswo fügen Sie ihn zu `viewer.export.allowed_target_dirs` hinzu. Siehe [Konfiguration — Ziele für Export und Aussortierung](CONFIGURATION.md#ziele-für-export-und-aussortierung). Unter Docker/Podman werden Pfade **innerhalb des Containers** aufgelöst — siehe [Deployment — Pfadsemantik im Container](DEPLOYMENT.md#pfadsemantik-im-container).

**„Zugriff verweigert“ bei jeder Aktion.** Das ist eine bewusste Ablehnung: Der Zielordner ist nicht erlaubt, oder Ihre Bearbeitungssitzung ist abgelaufen. Prüfen Sie im Netzwerk-Tab des Browsers das Feld `detail` der fehlgeschlagenen Anfrage. Ein echtes Dateisystemproblem sieht anders aus: Teilerfolg mit einer von null verschiedenen `errors`-Anzahl und der Betriebssystemfehler im Server-Log.

### Löschen

**Löschen** in der Fotodetailansicht und der Auswahlleiste schickt Dateien direkt in den Systempapierkorb (wiederherstellbar, über `send2trash`). Es ist getrennt von „In Ordner aussortieren“ und von der `/culling`-Dunkelkammer. Es nutzt dasselbe Flag `viewer.cull.allow_trash`.

- **Der Bibliothekseintrag verschwindet sofort.** Anders als bei „In Ordner aussortieren“ wird die Zeile des Fotos entfernt, sobald seine Datei im Papierkorb ist; kein `--cleanup-missing-photos` nötig. Eine einbezogene Begleit-RAW, die als eigenes Foto gescannt wurde, verschwindet ebenfalls.
- **Nur ausdrückliche Auswahl.** Bis zu 10000 Pfade; „Alle in der Ansicht auswählen“ ist deaktiviert.
- **Umfang.** Standardmäßig nur die benannte Datei. **Zugehörige RAW- und Begleitdateien einbeziehen** (`include_companions`) und **Sequenzgeschwister einbeziehen** (`include_sequence_siblings`) weiten es aus, wie bei „In Ordner aussortieren“. Beide sind standardmäßig aus.
- **Basisbelichtungen von Belichtungsreihen sind geschützt.** Die Basisaufnahme einer Belichtungsreihe (`sequence_ev_offset = 0`) wird abgelehnt (`refused_bracket_lead`), außer Sie beziehen Geschwister ein; dann geht die ganze Reihe zusammen. Ein gelöschtes Panorama-Leitbild lässt ein überlebendes Geschwister nachrücken.
- **Teilergebnisse.** Jeder Pfad wird einzeln gemeldet. Eine abgelehnte Bracket-Leitaufnahme stoppt den Rest nicht. Eine Datei, deren Papierkorb-Versuch fehlschlug (`errors`), behält ihre Zeile.
- **Dateien, die auf der Platte bereits fehlen.** **Bibliothekseinträge ebenfalls entfernen, deren Datei auf der Platte bereits fehlt** (standardmäßig an) entfernt auch diese Zeilen, gemeldet als `removed_missing`. Ohne Häkchen kommen sie in `skipped` zurück und behalten ihre Zeilen. Ein Pfad außerhalb der Scan-Verzeichnisse oder in einem fehlenden oder leeren Ordner (ein getrenntes Laufwerk) bleibt immer in `skipped`. Für die ganze Bibliothek blendet `--cleanup-missing-photos` jedes fehlende Foto aus; mit `--purge` entfernt es ihre Zeilen.

Antwortfelder und Statuscodes: [API.md](../API.md).

### Anzeigeoptionen

- **Layout-Modus** — **Raster** (einheitliche Karten), **Mosaik** (Zeilen mit ursprünglichen Seitenverhältnissen) oder **Liste** (Metadatenzeilen), bei jeder Bildschirmbreite.
- **Vorschaubildgröße** — Regler für die Karten-/Zeilenhöhe (120–400px, in localStorage gespeichert); die Miniaturansichten ändern ihre Größe, während Sie ihn bewegen
- **Details ausblenden** — Metadaten auf Karten ausblenden (nur im Rastermodus)
- **Vorschaubildform** — quadratischer Zuschnitt (Standard) oder das Originalformat der Foto-Kacheln ohne Details; ausgegraut, solange Mosaik aktiv ist, was das Format bereits bewahrt, oder Details angezeigt werden.
- **Tooltip** — Wie Fotodetails erscheinen: **Seitenleiste** (Standard), **Hover**, **Klick** oder **Aus**.
  - Die Seitenleiste zeigt alle Details neben den Fotos, angeordnet wie in der Fotodetailansicht. Unter **Panel-Aktivierung** wählen Sie **Hover**, **Klick** oder **Hover oder Klick** (Standard). Wählen Sie für Touch-Bildschirme eine Option mit Klick; der Klick wirkt nur im Auswahlmodus, außerhalb öffnet ein Tippen das Foto. Die Leiste öffnet sich beim ersten Foto, über das Sie fahren, auf das Sie klicken oder zu dem Sie den Tastaturcursor bewegen; bis dahin behält das Raster die volle Breite. Sie behält das letzte Foto, wenn der Zeiger das Raster verlässt.
  - Im Auswahlmodus hält ein Klick auf ein Foto die Leiste darauf fest, bis Sie **Auswahl aufheben** drücken (das auch das Foto abwählt und die Leiste schließt). **Escape** wirkt genauso und hebt die Auswahl auf. Verlässt ihr Foto die Ergebnisse (durch eine neue Sortierung oder einen Filter), bleibt die Leiste offen und leer bis zum nächsten Foto. Außerhalb des Auswahlmodus öffnet ein Klick das Foto und bewegt die Leiste nicht.
  - Eine Symbolschaltfläche **Warum diese Bewertung?** am Ende der KI-Bewertungszeile der Leiste öffnet den Bewertungserklärer (den Kritik-Dialog) für das Foto, das die Leiste hält.
  - Die Leiste erfordert ein Fenster von mindestens 1280px. Mit Maus oder Touchpad sind Details und Filter dort zwei Leisten: Das Öffnen oder Schließen der einen ändert nichts an der anderen. Die Breite ändert man durch Ziehen am inneren Rand einer Leiste oder per Fokus mit Links/Rechts, Pos1 und Ende. Ein Doppelklick darauf stellt die Standardbreite wieder her. Der Browser merkt sich die Breite; in einem kleinen Fenster werden die Leisten schmaler, damit die Fotos ihren Platz behalten. Auf einem Touch-Gerät teilen sich beide eine Schublade rechts, und das Öffnen der Filter blendet die Details aus. Wo die Leiste nicht andocken kann, zeigt eine gespeicherte **Seitenleiste** die Details stattdessen in der schwebenden Blase, und **Escape** schließt sie.
  - **Hover** und **Klick** zeigen eine kurze Blase: Kategorie, Gesamtwertung und Rang, Ästhetik, Komposition, Schärfe, Belichtung und die Aufnahmeeinstellungen. Lange Listen von Schlagwörtern oder Personen werden in der Blase umbrochen. Die **Klick**-Blase erscheint nur im Auswahlmodus; auf Telefonen, wo Tooltips beim Auswählen aus sind, ist sie nicht verfügbar – nutzen Sie dort Hover oder Panel.
  - Unter 768px ist **Hover** deaktiviert, sofern es nicht bereits ausgewählt ist; eine Größenänderung behält den gespeicherten Auslöser bei. Auf reinen Touch-Geräten ist **Hover** ebenfalls deaktiviert, hier wie unter **Panel-Aktivierung**, da ein Tipp nicht schweben kann. Unter **Panel-Aktivierung** gilt der Klick-Anteil von **Klick** und **Hover oder Klick** nur im Auswahlmodus.
- **Position der Filter / Position der Fotodetails** — die Fensterseite, auf der sich die jeweilige Leiste öffnet: **Rechts** (Standard) oder **Links**. Liegen beide auf einer Seite, stehen die Filter am Fensterrand und die Details neben den Fotos. Links behalten die Details ihren Platz, bis `I` sie schließt, damit sich die Fotos nie unter dem Zeiger verschieben: Vor dem ersten Foto ist er leer, nach **Auswahl aufheben** oder **Escape** zeigt er weiterhin das letzte. Mit `I` geschlossen, kommen sie mit `I` zurück, mit einer anderen Wahl für Seite oder **Tooltip**, nach dem Neuladen oder nach dem Besuch einer anderen Seite des Hauptmenüs. Verfügbar, wo es zwei getrennte Leisten sind, für die Details nur, solange **Tooltip** auf **Seitenleiste** steht; pro Browser gespeichert.
- **Kartenknöpfe anpassen** — Knöpfe in der Hover-Zeile einer Karte umsortieren und ein-/ausblenden. Neun Aktionen stehen bereit: Ähnliche finden, Warum diese Bewertung, Metadaten schreiben, Gesicht zuweisen, die Duplikatgruppe, Seriengruppe, Belichtungsreihe/das Panorama oder den Fotostapel öffnen und die Fotoseite öffnen. Gruppenknöpfe erscheinen nur bei Fotos in einer solchen Gruppe. Die Knöpfe für Duplikatgruppe und Fotostapel sind standardmäßig an; die übrigen müssen Sie einschalten. Pro Browser gespeichert.
- **Blinzler ausblenden** — Fotos mit erkanntem Blinzeln ausblenden
- **Nur Blinker / Nur Duplikate** — Nur Fotos mit Blinzeln bzw. jedes Mitglied jeder Duplikatgruppe zeigen. Die Ausblend-Schalter ruhen für diese Ansicht.
- **Nur Abgelehnte anzeigen** — Nur Ihre abgelehnten Fotos auflisten. Bearbeiten Sie sie mit „Alle auswählen“ und **In Ordner aussortieren** oder mit **Alle abgelehnten Fotos in den Papierkorb** im Aussortieren. Beide begrenzen den Filterbereich auf 10.000 Fotos; grenzen Sie für mehr nach Datum oder Album ein und schalten Sie die Gruppen-Ausblendfilter aus, um jede abgelehnte Aufnahme einzubeziehen. Deaktiviert, solange ein Auswahlstatus gewählt ist.
- **Beste aus Serie** — Nur das am höchsten bewertete Foto jeder Serie anzeigen, oder die Fotos, die Sie beim Aussortieren der Serie behalten haben. Wird das angezeigte Foto abgelehnt, tritt ein anderes aus der Serie oder der Duplikatgruppe an seine Stelle, sofern nicht alle abgelehnt sind: beim Aussortieren sofort, sonst bei der nächsten Serien- oder Duplikaterkennung. Mit Benutzerkonten behält ein Foto, das jemand behalten hat, diesen Platz, auch wenn Sie es ablehnen (Ihre Galerie zeigt dann unter Umständen keines aus der Gruppe), und diese Erkennung berücksichtigt keine Ablehnungen. Ist das am höchsten bewertete Foto ein ausgeblendetes Duplikat, tritt die sichtbare Kopie an seine Stelle, wenn sie in derselben Serie liegt. Die Basisbelichtung einer Belichtungsreihe und das mittlere Bild eines Panoramas bleiben ebenfalls sichtbar, auch bei **Duplikate ausblenden**.
- **Beste der Belichtungsreihe** — Nur die Basisbelichtung jeder Belichtungsreihe anzeigen. **Standardmäßig an.** Unabhängig von „Beste aus Serie“, da das Serien-Leitfoto einer Reihe nicht immer ihre Basisbelichtung ist.
- **Beste des Panoramas** — Nur das mittlere Bild jedes Panoramas oder HDR-Panoramas anzeigen. **Standardmäßig an.**
- **Endloses Scrollen** — Fotos werden beim Scrollen geladen
- **Schnelles Scrollen (virtualisiert)** — Rendert nur Zeilen nahe dem Sichtbereich, sodass tiefes Scrollen schnell bleibt. Standardmäßig an. Schalten Sie es im Popover **Anzeige** aus, falls Layoutprobleme auftreten. Der Rastermodus mit angezeigten Details rendert stets vollständig. In localStorage gespeichert (`facet_virtual_scroll`).

### Ähnliche Fotos

Klicken Sie bei einem Foto auf **Ähnliche** und wählen Sie einen Modus:

- **Visuell** (Standard) — pHash-Ähnlichkeit (30%) + CLIP/SigLIP-Ähnlichkeit (70%). Teilen zwei Fotos nur eines der beiden Signale, zählt es voll; Fotos ohne eines davon werden nie aufgeführt. Alle Treffer über dem Schwellenwert werden seitenweise geliefert. Hat das Foto keines von beiden, scannen Sie es mit `--force` neu (ein einfaches `python facet.py <dir>` überspringt bereits verarbeitete Dateien).
- **Farbe** — Histogrammschnittmenge (70%) + Sättigungsdistanz (10%) + Helligkeitsdistanz (10%) + Monochrom-Bonus (10%). Vorfilterung nach Monochrom-Flag und Sättigungsbereich.
- **Person** — Fotos mit derselben Person bzw. denselben Personen, über `person_id`, wenn verfügbar, sonst über die Ähnlichkeit der Gesichts-Embeddings.

Der **Ähnlichkeitsschwellen-Regler** (0–90%) legt fest, wie streng der Abgleich ist (nicht im Personenmodus). Die Ergebnisse scrollen endlos.

### Filter-Chips

Aktive Filter erscheinen als entfernbare Chips mit Zählern oben in der Galerie.

### Manuelle Tags

Manuelle Tags sind Tags, die Sie selbst eingeben und die neben den KI-Tags stehen. Sie werden getrennt gespeichert (`photo_manual_tags`, nicht die Spalte `tags` des Fotos), sodass erneute Scans und erneutes Tagging sie nie löschen.

- **Wo sie erscheinen.** Die Fotodetailansicht unterscheidet manuelle Tags von KI-Tags. Galeriekarten mit Details und Foto-Tooltips zeigen beide Arten in der Tag-Navigation ohne doppelte Namen.
- **Wer sie bearbeiten kann.** Benutzer mit Edition. Auf einer Installation ohne `viewer.edition_password` sind sie schreibgeschützt. KI-Tags lassen sich nicht entfernen.
- **Sammelbearbeitung.** Wählen Sie Fotos aus und nutzen Sie **Schlagwörter bearbeiten** (**Aktionen → Metadaten bearbeiten** in der Auswahlleiste, mobiles Aktionsblatt oder Kontextmenü). Hinzufügen/Entfernen ändert ein Tag; Ersetzen erwartet ein Schlagwort pro Zeile; Löschen entfernt alle manuellen Tags. Die Vorschau zeigt vor Anwenden die erfassten Zielfotos und bekannte unterschiedliche Werte, auch bei Auswahlen der ganzen Ansicht. Hinzufügen überspringt Fotos mit bereits 50 manuellen Tags; ein ungültiges Ersetzen wird abgelehnt, bevor die betreffende Anfrage etwas schreibt. `count` meldet geänderte Tag-Zeilen, nicht Fotos. KI-Tags bleiben erhalten. Jede Anfrage wird vollständig oder gar nicht angewendet, mehrere Anfragen zusammen jedoch nicht. Ein ungewisses Ergebnis von Ersetzen/Löschen muss vor einem erneuten Versuch geprüft werden.
- **Format.** Tags werden getrimmt, kleingeschrieben und von mehrfachem Leerraum befreit (NFC). Höchstens 64 Zeichen, höchstens 50 pro Foto. Leere Tags, Kommas und Steuerzeichen werden abgelehnt. Ein Tag, das einem KI-Tag des Fotos entspricht, wird nicht gespeichert.
- **Suche und Filter erfassen sie.** Der Tag-Filter, die Textsuche, die semantische Suche (`/api/search`, außer dem reinen Bildunterschrift-Bereich), die Tag-Auswahlliste, die Statistiken und die Exporte von Sidecars, eingebetteten Metadaten und Lightroom nutzen KI- plus manuelle Tags. Die Textsuche findet ein manuelles Tag als ganze Wendung.
- **Ausnahmen.** Kapseln zählen nur KI-Tags. Manuelle Tags beeinflussen nie Bewertungen, Kategorien oder narrative Momente.
- **Für Freigabelinks verborgen.** Betrachter über Freigabelinks sehen sie nie. Ein freigegebenes intelligentes Album wendet weiterhin den gespeicherten Filter des Eigentümers an.
- **Von allen Benutzern geteilt.** Im Mehrbenutzermodus kann jeder Benutzer mit Edition ein Tag entfernen, das ein anderer hinzugefügt hat.
- **Nicht rückgängig zu machen.** [Rückgängig](#rückgängig) deckt sie nicht ab. Ein entferntes Tag kann aus einem Sidecar zurückkehren; siehe [Konfliktregeln](INTEROP.md#konfliktregeln).
- **Importierte Tags.** `--import-sidecars` speichert unbekannte Sidecar-Stichwörter (keine KI-Tags, keine Personennamen) als manuelle Tags mit der Quelle `xmp`.
- **An den Dateipfad gebunden.** Eine verschobene oder umbenannte Datei verliert ihre manuellen Tags.

#### Album-Tags

Ein manuelles Tag kann sagen, **was das Foto zeigt** (`boot`, `sonnenuntergang`), oder **wie Ihre Fotos geordnet sind**: das Ereignis, ein Teil davon, wer es aufgenommen hat (`verein/messe/eröffnung`, `photographer[lee]`). Markieren Sie die zweite Art als **Album-Tag**, dann bietet Facet sie dort an, wo Sie nach Fotos suchen, statt sie beim Inhalt des Fotos aufzulisten.

- **Markieren.** Wählen Sie Fotos aus, öffnen Sie **Schlagwörter bearbeiten**, geben Sie das Tag ein, setzen Sie den Haken bei **Album-Tag** und wählen Sie **Hinzufügen**; die Vorschau zeigt, was sich ändert. **Nur die Markierung ändern** markiert ein Tag oder hebt die Markierung auf, ohne es den ausgewählten Fotos hinzuzufügen: Um eine Markierung aufzuheben, geben Sie das Tag ein, entfernen den Haken und wählen diese Option. Die Markierung gehört zum Tag, nicht zum Foto: Sie gilt für die gesamte Bibliothek und für alle Benutzer. Ein Name, der auch ein KI-Tag ist, kann nicht markiert werden. Der Tag-Filter, die Suche, Sidecars und Exporte behandeln ein Album-Tag wie jedes andere manuelle Tag.
- **Fotoseite.** Die Tag-Liste des Fotos, die Galeriekarten und die Foto-Tooltips lassen Album-Tags weg. **Schlagwörter bearbeiten** listet sie weiterhin auf und entfernt sie.
- **Teil und Fotograf.** Innerhalb eines Albums bietet der Bereich **Inhalt** der Seitenleiste zwei weitere Listen, gebildet aus den Album-Tags, die die Fotos des Albums tragen. **Teil** enthält die letzte Ebene jedes Tags, zum Beispiel *eröffnung (100)*, *stände (400)*, *konzert (500)*. **Fotograf** enthält die Namen, die als `photographer[<name>]` geschrieben sind. Beide lassen sich kombinieren: *eröffnung* und *lee* zeigt die Fotos, die lee bei der Eröffnung aufgenommen hat. Die Anzahlen folgen den anderen Filtern, nicht aber der Auswahl in der jeweils anderen dieser beiden Listen. Eine Liste mit nur einem Eintrag wird nicht angezeigt, außer sie filtert gerade. Während einer semantischen Suche werden die Listen nicht angezeigt.
- **Nicht gespeichert.** Teil und Fotograf sind eine Ansicht innerhalb des Albums. Sie werden nicht in den Regeln eines intelligenten Albums gespeichert, und beim Öffnen eines Albums sind sie nicht gesetzt.
- **Tag-Liste.** Der Filter **Tag** zeigt Album-Tags in einer eigenen Gruppe, damit sie den anderen Tags keine Plätze wegnehmen.
- **Benennung.** `/` trennt Ebenen (`gruppe/ereignis/teil`). Ein Tag, das im Album tiefere Ebenen hat, etwa das Ereignis selbst, wird nicht als Teil angeboten, ebenso wenig eine Ebene unter einem Fotografen (`photographer[kim]/handy`).
- **Umbenennen.** Ein Album-Tag, das in der Schlagwortverwaltung umbenannt wird, bleibt ein Album-Tag. Wird es in einen bereits vorhandenen Namen zusammengeführt, übernimmt es dessen Art.

## Panoramen und Belichtungsreihen

Die Aufnahmen eines Panoramas sollen zusammengefügt und die einer Belichtungsreihe verschmolzen werden; sie sind keine konkurrierenden Versionen. Allein die Serienbild-Erkennung würde sie gruppieren und alle bis auf eine ausblenden, daher erkennt Facet diese Sets getrennt.

**In der Galerie.** `Beste der Belichtungsreihe` und `Beste des Panoramas` (beide standardmäßig an) zeigen eine Aufnahme pro Set: die Basisbelichtung einer Reihe, das mittlere Bild eines Panoramas. Diese Aufnahme trägt neben Stern und Herz ein kleines Symbol: einfacher Schwenk, HDR-Schwenk oder Belichtungsreihe. Das Symbol erscheint nur, solange der Schalter den Rest des Sets ausblendet.

**Im Aussortieren.** Das Granularitätsmenü bietet `Belichtungsreihen`, `Panoramen` und `HDR-Panoramen` als eigene Feeds an, nie in `Alle` zusammengeführt. Jede Aufnahme beginnt als behalten, und das Bestätigen eines Sets erfasst keine Vergleichspaare, sodass der Ranker nicht darauf trainiert wird, wie ein Set aufgenommen wurde.

**Ein Set korrigieren.** Die Erkennung liegt bei etwa 4 % der Sets falsch. Korrekturen sind dauerhaft: Sie überstehen jeden späteren Erkennungslauf. Beide erfordern den Bearbeitungsmodus, mindestens zwei Aufnahmen und lassen sich über die Snackbar rückgängig machen.

- **Falsch erkannt** (kein Panorama, oder schlicht vs. HDR): Nutzen Sie das Korrekturmenü in der Aktionsleiste der Gruppe im Aussortieren.
- **Übersehenes Panorama**: Wählen Sie seine Aufnahmen in der Galerie und dann *Aktionen* → *Als Set markieren* → *Als ein Panorama markieren*.

**Eine übersehene Belichtungsreihe markieren.** Für eine Belichtungsleiter, die als gewöhnliche Serie erkannt wurde:

- In der Dunkelkammer bietet eine einfache Serien-Gruppe (keine Aufnahme gehört schon zu einer Belichtungsreihe oder einem Panorama) *Als Belichtungsreihe markieren*.
- In der Auswahlleiste der Galerie öffnen Sie *Aktionen* → *Als Set markieren* → *Als eine Belichtungsreihe markieren*.
- Die Aufnahmen müssen eine echte Leiter bilden: mindestens 2 Aufnahmen, jede mit Belichtungsdaten (Blende, Verschlusszeit, ISO) und Aufnahmedatum, und keine zwei mit demselben Belichtungswert. Andernfalls wird die Markierung mit einer Meldung abgelehnt und nichts gespeichert.
- Das Markieren von Aufnahmen, die sich mit einer bereits markierten Belichtungsreihe überschneiden, erweitert sie. Das kombinierte Set muss weiterhin eine gültige Leiter sein.
- Der Dunkelkammer-Feed blendet abgelehnte Aufnahmen aus, daher enthält eine Markierung dort nie eine abgelehnte Sprosse.
- Eine `bracket`-Gruppe bietet stattdessen *Korrektur verwerfen*.
- Verschwindet eine markierte Aufnahme oder verliert ihre Belichtungs- oder Datumsdaten, wartet das ganze Set, bis jedes Mitglied wieder die Voraussetzungen erfüllt.
- **Markieren hat Vorrang vor der Panorama-Erkennung**: Ein erkanntes Panorama, das markierte Aufnahmen enthält, wird beim nächsten Lauf verworfen.

**Korrekturen gelten beim nächsten Erkennungslauf.** Eine Korrektur wird sofort gespeichert und als ausstehend angezeigt: ein Uhr-Abzeichen auf der Galeriekachel, ein Chip *Korrektur ausstehend* im Aussortieren. Die Auswahlseite zeigt ein Banner mit der Schaltfläche **Erkennung erneut ausführen**. Der Filter *Panorama-Korrekturen* der Seitenleiste (nur Edition, im Tab Prüfen) listet ausstehende Korrekturen bibliotheksweit auf. *Korrektur verwerfen* entfernt eine später wieder.

Schlägt eine Statusabfrage fehl, wiederholt die Auswahlseite sie. Nach drei fehlgeschlagenen Abfragen in Folge, oder wenn der Server das Ergebnis dieses Laufs nicht bestätigen kann, bleibt die Erinnerung sichtbar. Die Erkennung läuft dann möglicherweise noch.

**Einstellen.** Der Tab Panoramen unter Vergleichen enthält die kalibrierten Schwellenwerte: Mindestanzahl Aufnahmen, minimaler Schwenk, längste Lücke und HDR-Belichtungsspanne. Das Speichern ändert nichts, bis Sie die Erkennung erneut ausführen (die Schaltfläche steht neben Speichern). Siehe [CONFIGURATION.md](CONFIGURATION.md#panorama-erkennung).

## Personenverwaltung

> Das Durchsuchen von Personen steht allen Betrachtern offen; Umbenennen, Zusammenführen, Avatar-Änderungen und Gesichtszuweisung erfordern `[Edition]`.

### Personenfilter

Die Auswahlliste zeigt Personen mit Gesichts-Thumbnails. Ein Klick filtert die Galerie.

### Personengalerie

Klicken Sie auf den Namen einer Person, um alle ihre Fotos unter `/person/<id>` zu sehen. Auf der Seite „Personen verwalten“ öffnet ein Doppelklick auf eine Personenkarte (benannt, unbenannt in „Zu benennen“ oder ignoriert) die Galerie mit den Fotos dieser Person; Doppelklicks auf Namensfeld, Kontrollkästchen und Schaltflächen bleiben diesen vorbehalten.

**Aus der Galerie benennen.** Ist die Galerie nach einer Person gefiltert (`?person_id=95`), zeigt deren Chip in der Zeile der aktiven Filter ihr Gesicht und ihren Namen, oder **Unbenannt**, als Hinweis umrandet (auf Smartphones nur das Gesicht, mit dem Namen als Tooltip); sein × (**Aus dem Filter entfernen**) nimmt die Person aus dem Filter. Für Bearbeitungsbenutzer stehen vor dem × zwei Schaltflächen. **Umbenennen** (der Stift) benennt die Person direkt um: Das Namensfeld zeigt „Wer ist das? Namen eingeben oder wählen“ bei einer unbenannten und „Umbenennen oder zusammenführen mit…“ bei einer benannten Person, seine Vorschläge zeigen zu jeder Person Gesicht, Namen und Fotoanzahl, und **Speichern** oder **Abbrechen** schließt es (Escape bricht ebenfalls ab). Der Name wird immer zuerst gespeichert (`POST /api/persons/{id}/rename`); tragen andere Gruppen ihn bereits (Groß-/Kleinschreibung und Leerzeichen werden ignoriert, ob sie unter den Vorschlägen sind oder nicht), bietet der Chip anschließend dieselbe Zusammenführung an wie die Seite „Personen verwalten“ (siehe **Umbenennen** unten), und nach einer Zusammenführung wechselt die Galerie zur verbleibenden Person. **Mehr** (⋮) öffnet das Personenmenü: **Alle Fotos von {name} ansehen**, **Weitere Gesichter von {name} finden** und **Ignorieren** (**Wiederherstellen** bei einer ignorierten Person). Halten die Ausblendoptionen der Galerie einige Fotos der Person verborgen, nennen die Hinweise der Galerie deren Zahl, aufgeschlüsselt nach Serienbild-, Blinzel-, Duplikat-, Belichtungsreihen- und Panoramafotos, damit Sie sie vor dem Benennen einblenden.

### Seite „Personen verwalten“

Im Bearbeitungsmodus hat die Seite vier Reiter: **Benannt (N)**, **Zu benennen (N)**, **Zuordnungen prüfen** und **Nicht zugewiesen**. Sie öffnet auf **Benannt**, sofern der Link keinen anderen Reiter angibt. **Zu benennen** listet die unbenannten Cluster, jeweils mit einem Namensfeld; **Benannt** enthält die benannten Personen, mit den ignorierten in einem einklappbaren Abschnitt **Ignoriert** am Ende. Schreibgeschützte Benutzer sehen nur das Raster der benannten Personen. Namensvorschläge zeigen hier wie am Personen-Chip der Galerie und im Gesichtsmenü des Fotos zu jeder Person Gesicht, Namen und Fotoanzahl. Auf **Zu benennen** bietet das Sortiermenü **Gesichteranzahl** und **Neueste**. Ist niemand mehr zu benennen, zeigt der Reiter „Alle sind benannt. Neue Gesichter, die einen Namen brauchen, erscheinen hier.“

**Zuordnungen prüfen** und **Nicht zugewiesen** zeigen jedes Gesicht als quadratische Kachel. Die Gesichter sind in einem Bereich pro vorgeschlagener Person gruppiert, mit Foto, Name und Gesichtszahl dieser Person als Überschrift; unter **Zuordnungen prüfen** stehen die Gesichter ohne Vorschlag (**Keine Person vorgeschlagen**) am Ende. Ein Klick auf eine Kachel wählt sie aus; eine Kachel ohne Person öffnet stattdessen die Personenauswahl. Eine Kachel zeigt ihre Ähnlichkeit mit der vorgeschlagenen Person und ein Warnsymbol, wenn ihr Gesicht nicht verglichen werden kann. Das ⋮-Menü jeder Kachel enthält **Foto in neuem Tab öffnen**, die übrigen vorgeschlagenen Personen, falls es mehrere gibt, **Person auswählen**, **Nicht** *Name* und **Vorerst überspringen**. **Alle auswählen** in der Kopfzeile einer Gruppe wählt alle Gesichter dieser Gruppe aus. Solange Gesichter ausgewählt sind, zeigt eine Leiste am unteren Bildschirmrand ihre Anzahl, **Auswahl aufheben** und **N Zuweisungen prüfen**, das die Bestätigung öffnet. Beim Scrollen ans Listenende wird die nächste Seite geladen; nach einem Ladefehler setzt **Erneut versuchen** bei dieser Seite fort.

Öffnen Sie sie über die Schaltfläche in der Kopfzeile oder `/persons`:

| Aktion | Vorgehen |
|--------|--------|
| **Zusammenführen** | Quellperson wählen, Zielperson anklicken, bestätigen |
| **Löschen** | **Löschen** im ⋮-Menü der Personenkarte |
| **Umbenennen** | **Umbenennen** im ⋮-Menü der Personenkarte bearbeitet den Namen direkt. Tragen andere Gruppen den Namen bereits (Groß-/Kleinschreibung und umgebende Leerzeichen ignoriert), zeigt eine Bestätigung je Person eine Kachel (Gesicht, Name, Gesichterzahl), alle ausgewählt, und markiert die Person, die bestehen bleibt: die größte der ausgewählten, die ihre Schreibweise behält. Heben Sie die Auswahl eines Namensvetters auf oder brechen Sie ab, um ihn getrennt zu halten. Eine Zusammenführung lässt sich nicht rückgängig machen |
| **Aufteilen** | **Aufteilen** im ⋮-Menü der Personenkarte: eine Teilmenge der Gesichter der Person wählen und als neue Person abspalten |
| **Weitere Gesichter finden** | **Weitere Gesichter finden** im ⋮-Menü einer Personenkarte oder **Weitere Gesichter von {name} finden** in einem Personenmenü listet Gesichter, die dieser Person ähneln, beste Treffer zuerst, verglichen mit dem Zentroid der Person (`GET /api/person/{id}/possible_faces`). Unter **Welche Gesichter einbeziehen** zeigen drei Chips jeweils ihre Anzahl: **Ohne Gruppe** und **Unbenannte Gruppen**, standardmäßig an, und **Benannte Personen**, aus. Ein Gesicht, das einer benannten Person gehört, trägt ein Abzeichen **von {name}**, und wird eines angehakt, warnt der Dialog, dass Hinzufügen es zu dieser Person verschiebt. Über den Gesichtern listet **Ähnliche Gruppen** andere Cluster, deren Zentroid dem dieser Person ähnelt (die unbenannten, dazu die benannten, solange **Benannte Personen** an ist); jede zeigt ihr Bild, ihren Namen oder **Unbenannte Gruppe**, ihre Gesichterzahl und **{percent} % ähnlich**, mit **Alle zusammenführen**, um die ganze Gruppe in diese Person zu übernehmen. Bei einer benannten Gruppe wird zuerst nachgefragt, und eine Zusammenführung lässt sich nicht rückgängig machen. Jedes Gesicht trägt **Stark** (ab 50 % Ähnlichkeit) oder **Möglich** samt Prozentwert, und **Wie ähnlich** setzt die Schwelle: eine Signalbalken-Schaltfläche mit `≥NN%`, die das Stufenmenü öffnet, mit fünf Stufen, **Sehr streng** 60 %, **Streng** 50 %, **Normal** 35 % (Standard), **Locker** 25 % und **Sehr locker** 20 %. Erfüllt kein Gesicht die Schwelle, zeigt der Dialog „Keine Gesichter ähneln {name} (am nächsten: N %).“ und bietet **Locker versuchen** oder **Benannte Personen einbeziehen** an. Müsste eine Suche zu viele Gesichter vergleichen, durchsucht sie nur Gesichter ohne Gruppe; sind es dann noch zu viele, fragt sie nach einem **Jahr** für die Suche. **Alle starken auswählen**, Umschalt-Klick für einen Bereich und die Leertaste auf einem fokussierten Gesicht beschleunigen das Anhaken; die Schaltfläche Hinzufügen zeigt, wie viele angehakt sind. Das Hinzufügen berechnet den Zentroid neu, sodass die nächste Runde nach dem gerade Bestätigten sortiert wird; nicht angehakte Gesichter werden nicht erneut angeboten, solange der Dialog offen ist |
| **Ignorieren** | Ein Cluster ignorieren (Personal, Fremde): **Ignorieren** im ⋮-Menü einer Karte, auch auf „Zu benennen“-Karten. Ignorierte Personen verschwinden aus Liste, „Zu benennen“, Filtern, Zusammenführungsvorschlägen und Gesichtersuche und stehen im einklappbaren Abschnitt **Ignoriert** am Ende des Reiters **Benannt**, mit **Wiederherstellen** (`GET /api/persons?hidden_only=true`). Es nutzt dasselbe `is_hidden`-Flag wie bisher. Ignorieren wirkt sofort und zeigt 10 Sekunden lang eine Benachrichtigung mit **Rückgängig**, hier und in jedem Personenmenü. |

### Gesichter auf dem Foto

In der Fotoansicht erscheint ein Rahmen um jedes erkannte Gesicht, solange der Zeiger über dem Foto ist; beim Überfahren eines Gesichts erscheint dessen Name (roter Rahmen: noch unbenannt). Die Rahmen folgen Zoom und Verschieben, und Ziehen oder Doppelklicken auf einem Gesicht verschiebt bzw. zoomt weiterhin. Der Rahmen eines unbenannten Gesichts ist zusätzlich gestrichelt, damit er nicht allein über die Farbe erkennbar ist, und jeder Rahmen hat eine dunkle Kontur, damit er auf jedem Hintergrund sichtbar bleibt. Sofern die Rahmen nicht auf **Aus** stehen, wechseln Sie mit der Tastatur per Tab zwischen den Gesichtern, die jeweils mit ihrem Namen (oder als unbekanntes Gesicht) angesagt werden, und öffnen mit Eingabe oder Leertaste deren Menü. Auf einem Touchscreen öffnet ein Tippen das Menü eines Gesichts nur, während die Rahmen angezeigt werden (die Rahmen stehen auf **Immer**, oder, sofern sie nicht auf **Aus** stehen, das Gesicht gehört der Person, auf die die Galerie gefiltert ist); sonst bewirkt ein Tippen auf das Foto beim Gesicht nichts. Im Bearbeitungsmodus öffnet ein Klick auf ein Gesicht ein Menü: **Person ändern…** (oder **Dieses Gesicht benennen…**), um eine vorhandene Person zu wählen oder einen neuen Namen einzugeben, **Weitere Gesichter von … finden** für diese Person und **Nicht …**, um genau dieses Gesicht von der Person zu lösen (`POST /api/face/{id}/unassign`); ihre übrigen Gesichter im Foto bleiben ihr zugeordnet. Gesichter, deren gespeicherte Abmessungen nicht vertrauenswürdig sind, werden nicht gezeichnet. Die Rahmen stammen aus `GET /api/photo/faces`, das für jedes Gesicht ein auf das Bild normiertes `box` liefert. Jedes Gesicht, das zu einer Person gehört, ob benannt oder nicht, bietet außerdem **Alle Fotos von … ansehen** (oder **Alle Fotos dieser Gruppe ansehen**), das die Galerie auf diese Person gefiltert öffnet; das funktioniert auch schreibgeschützt. Eine Schaltfläche in der Werkzeugleiste schaltet die Gesichtsrahmen reihum durch drei Zustände, pro Browser gespeichert: **Aus** (keine Rahmen, Gesichter lassen sich weder anklicken noch fokussieren), **Beim Überfahren** (die Voreinstellung, wie oben beschrieben) und **Immer** (alle Rahmen und Namen bleiben sichtbar). Ist die Galerie auf eine Person gefiltert, bleiben deren Gesichter mit dickerer Linie umrahmt, außer die Rahmen stehen auf **Aus**. **Als Bild von … verwenden** macht das angeklickte Gesicht zum Kartenbild; eine Person, die Gesichter ohne Bild erhält, bekommt automatisch das sicherste. In der Galerie hat jede ausgewählte Person einen farbigen Chip-Rand und passende Gesichtsrahmen auf den Vorschaubildern. **Anzeige → Gesichtsrahmen anzeigen** blendet die Rahmen ohne Filteränderung aus oder ein; der Browser merkt sich die Einstellung. Ein Klick auf den Avatar einer Person in der Liste **Personen** der rechten Leiste öffnet dasselbe Menü wie ein Klick auf den Rahmen dieses Gesichts, auch wenn die Rahmen auf **Aus** stehen; **Alle Fotos von … ansehen** in diesem Menü öffnet die Galerie.

Bei Werbung oder einer falschen Erkennung öffnen Sie das Menü des Gesichtsrahmens und wählen **Diese Erkennung ignorieren**. Nur diese Erkennung wird aus Gesichtsrahmen, Personen und der Wiedererkennung entfernt; Foto und Qualitätswerte bleiben unverändert. **Rückgängig** ist 10 Sekunden verfügbar. Die Korrektur bleibt bei erneuter Extraktion erhalten, solange Originalbild und Erkennungsmodell übereinstimmen. Ein ersetztes Bild oder eine ungeprüfte Pfadzuordnung wird nicht unterdrückt. Das Ignorieren einer Personengruppe bleibt eine eigene Aktion.

Für die Aktualisierung einer Viewer-Datenbank mit aktiven Erkennungskorrekturen müssen die Originalfotos eingebunden sein; konfigurierte Pfadzuordnungen werden berücksichtigt. Sind die Originale offline, wird die Aktualisierung vor Änderungen an der Zieldatenbank abgelehnt.

### Ein übersehenes Gesicht markieren

Öffnen Sie im Bearbeitungsmodus ein Foto und wählen Sie **Fehlendes Gesicht markieren**, auch wenn keine Gesichter erkannt wurden. Zeichnen Sie ein Rechteck (oder geben Sie die Koordinaten ein), wählen Sie eine bestehende Person oder geben Sie einen neuen Namen ein und wählen Sie dann **Speichern**. Abbrechen speichert nichts.

Beim Speichern, Bearbeiten oder Entfernen eines manuellen Gesichts werden die Gesichtsrahmen und Personen aktualisiert, ohne das Foto erneut zu öffnen.

- Mit demselben Editor passen Sie eine manuelle Markierung an, weisen sie neu zu oder entfernen sie.
- Manuelle Markierungen bleiben über erneute Scans und die Viewer-Synchronisierung mit ihrer Person verknüpft. Sie trainieren die Erkennung nicht und ändern keine Gesichtsqualitätswerte.
- Der Editor arbeitet mit dem Originalbild, sodass RAW- und gedrehte Fotos passen. Ohne das Original können Sie Markierungen auflisten und entfernen, aber nicht zeichnen.
- Eine Markierung, die sich nicht verifizieren lässt, erscheint als **Prüfung nötig**. Markierungen aus früheren Vorschau-Builds brauchen eine Prüfung: Öffnen Sie das Original, bearbeiten Sie die Markierung und speichern Sie sie.
- Ein ersetztes Bild kennzeichnet seine Markierungen. Eine feine Retusche oder ein kleiner Neuzuschnitt gleicher Größe bleibt womöglich unbemerkt. Metadaten-Schreibvorgänge, erneutes Einhängen und andere Hosts halten Markierungen aktuell.
- Der Editor verwendet einen dekodierten Frame von bis zu 128 MiB wieder; größere Frames brauchen womöglich eine erneute Dekodierung. Das Limit ist fest.
- Gelöschte Markierungen bleiben bei späteren Synchronisierungen gelöscht.
- Änderungen liegen in der Bibliotheksdatenbank; Originale und Sidecars werden nicht berührt.

> **Warnung:** Ein erzwungener Neuaufbau der Viewer-Datenbank ersetzt reine Viewer-Änderungen, manuelle Markierungen eingeschlossen, durch die Quelldatenbank. Exportieren oder sichern Sie sie zuvor. Die inkrementelle Synchronisierung behält manuelle Markierungen und die meisten anderen Änderungen, übernimmt aber Personen (Namen, Zusammenführungen, ausgeblendete Personen) und Bildunterschriften aus der Quelle ([Details](COMMANDS.md#datenbankpflege)).

Die veraltete Einstellung `viewer.performance.face_cache_size` wird ignoriert und kann entfernt werden.

**Objekte.** Derselbe Editor kann stattdessen ein Objekt markieren: **Objekt** wählen, das Rechteck ziehen, eine Bezeichnung eingeben (zum Beispiel „Geburtstagstorte“) und speichern. Objekte erscheinen als blaue, beschriftete Rechtecke auf dem Foto, die Galeriesuche findet sie über die Bezeichnung, und Assistenten können sie lesen (`GET /api/photo/objects` oder das Feld `objects` des Tools `get_photo`), um zu wissen, welcher Bereich gemeint ist. Markierungen zeichnen immer Sie selbst, sie werden nie automatisch erkannt: Sie zeigen einem Assistenten, wo er handeln soll, zum Beispiel ein Rechteck mit der Bezeichnung „entfernen“ um eine von drei Flaschen auf einem Foto. Ein Objekt ist nie ein Gesicht: Es berührt weder Erkennung, Clustering, Personen noch Gesichtswertungen. Lassen sich die Einblendungen für Gesichter und Objekte nicht laden, hat jede eine eigene beschriftete Schaltfläche auf dem Foto. Laden Sie eine Einblendung erneut, bleibt die andere unverändert. Sind die Gesichtsrahmen auf **Aus** gestellt, wird die Schaltfläche für Gesichter ausgeblendet.

## Foto-Anmerkungen

Ein Plugin kann Beschriftungen dafür speichern, was auf einem Foto zu sehen ist, zum Beispiel die Sterne und Planeten, die ein Plate Solver gefunden hat. Hat das geöffnete Foto welche, kann die Fotoseite sie über das Bild zeichnen.

- **Einschalten.** In der Werkzeugleiste der Fotoseite erscheint eine Schaltfläche mit einem Etikett (auf dem Telefon im Menü **Mehr**). Sie blendet die Anmerkungen ein oder aus. Dieser Browser merkt sich die Wahl für alle Fotos mit Anmerkungen. Anfangs sind die Anmerkungen ausgeblendet.
- **Was Sie sehen.** Punkte erhalten einen kleinen Ring, Bereiche einen Kreis, Figuren ihre Linien. Jede Gruppe hat eine eigene Beschriftungsfarbe. Die Zeichnung folgt Zoom und Verschieben. Zeigen Sie auf eine Markierung oder tippen Sie sie auf einem Touchscreen an, um Gruppe, Wert und weitere Angaben zu lesen. Mit der Tastatur führt Tab zu einer Markierung; von dort gehen Links und Rechts alle Markierungen quer über das Bild durch, Oben und Unten von oben nach unten, und Pos1 und Ende springen zur ersten und zur letzten. Die Pfeiltasten blättern wieder durch die Fotos, sobald Sie die Markierungen verlassen. Würden sich zwei Beschriftungen überlappen, wird nur die mit dem höheren Wert geschrieben; die andere erscheint, wenn Sie auf ihre Markierung zeigen oder mit den Pfeiltasten dorthin gehen. Anmerkungen, die für ein Bild mit anderem Seitenverhältnis erstellt wurden, werden nicht gezeichnet, und der Detailbereich weist darauf hin.
- **Filter.** Solange die Anmerkungen eingeblendet sind, hat der Detailbereich einen Block je Plugin: ein Kontrollkästchen je Gruppe, einen Regler für den niedrigsten anzuzeigenden Wert und einen Regler für jede Messgröße, die das Plugin anbietet (zum Beispiel die schwächste Helligkeit). Ein Element ohne diese Messgröße bleibt sichtbar. **Werte anzeigen** ergänzt jede Beschriftung um den Wert. **Mitglieder anzeigen** zeigt auch die Teile einer Figur, etwa die Sterne eines Sternbilds, die ausgeblendet sind, solange die Figur selbst zu sehen ist.
- **Standardwerte.** Jedes Plugin legt die Ausgangswerte fest. Ihre Änderungen gelten sofort und werden von diesem Browser je Plugin gemerkt. Die Schaltfläche zum Zurücksetzen löscht auch, was dieser Browser gespeichert hat, und kehrt zu den Werten des Plugins zurück.

Wie ein Plugin Anmerkungen speichert: [plugins/examples/README.md](../../plugins/examples/README.md#photo-annotations).

## Scan auslösen

Starten Sie einen Scan im Browser. Die Scan-Schaltfläche erscheint, wenn **beides** zutrifft:

- `viewer.features.show_scan_button` ist `true` (ausgeliefert mit **`false`**).
- Sie haben Scan-Zugriff: die Rolle `superadmin` im Mehrbenutzermodus oder eine Bearbeitungssitzung bei einer Einzelbenutzer-Installation mit nicht leerem `viewer.edition_password`.

Auf einer offenen Einzelbenutzer-Installation (leeres `viewer.edition_password`, der Standard) kann niemand im Browser scannen. Ausnahme: Unter `viewer.trusted_local_editing` kann eine vertrauenswürdige lokale Browsersitzung oder ein lokaler Assistent mit Token für volle Bearbeitung ohne `show_scan_button` oder Bearbeitungspasswort scannen.

Die leere Galerie bietet **Fotos scannen, um zu starten**. Kann diese Seite keinen Scan starten, zeigt eine Einzelbenutzer-Installation stattdessen den auszuführenden Befehl, für Docker und für eine Installation ohne Docker, sowie eine Schaltfläche zum Entsperren der Bearbeitung, wenn nur diese fehlt. **Nach neuen Fotos suchen** steht außerdem bei jeder Breite im globalen Navigationsbereich. Beide öffnen den Scan-Starter. Eine leere Galerie, die geöffnet wird, während ein vom Viewer gestarteter Scan läuft (aus einem anderen Tab oder aus der Menüleiste der macOS-App), öffnet ihn von selbst und zeigt diesen Scan (ein in einem Terminal mit `facet.py` gestarteter Lauf wird nicht angezeigt):

- Wählen Sie einen Ordner aus der Liste (zuerst sein Name, darunter sein vollständiger Pfad) und starten Sie den Scan. Ist nur ein Ordner konfiguriert, ist er bereits ausgewählt.
- Während des Scans zeigt der Dialog dessen drei Phasen (**Suchen**, **Analysieren**, **Ordnen**), was der aktuelle Schritt gerade tut, in einfachen Worten („Hauptmotiv wird gesucht“), wie viele Fotos der Scan umfasst und wie viele davon fertig sind, und wie lange die Analyse ungefähr noch dauert (für die Phase Ordnen gibt es keine Schätzung). Über den Schritten füllen die Fotos, die der Scan der Bibliothek hinzugefügt hat, nach und nach ein kleines Feld, die neuesten zuerst, sodass ein langer erster Scan zeigt, wie Ihre Bibliothek Gestalt annimmt (ein erneuter Scan bereits vorhandener Fotos lässt es leer); das Feld tritt zurück, solange das technische Protokoll offen ist, und bleibt still, wenn das System reduzierte Bewegung verlangt. Die rohen Ausgabezeilen sind unter **Technisches Protokoll** eingeklappt; es hält die neueste Zeile im Blick und öffnet sich von selbst, wenn ein Scan fehlschlägt.
- **Im Hintergrund weiterlaufen** schließt den Dialog, ohne den Scan anzuhalten; **Scan stoppen** hält ihn an.
- Die Galerie aktualisiert sich, wenn der Scan endet, und eine Meldung nennt die Anzahl der neu hinzugefügten Fotos.
- Der Scan führt `facet.py` im Hintergrund aus; es läuft jeweils nur ein Scan.
- Die Verzeichnisliste kombiniert die `directories` jedes Benutzers, geteilte Verzeichnisse, `path_mapping`-Ziele und `viewer.scan_directories`. Füllen Sie `viewer.scan_directories` (z. B. `/data/photos`), damit Einzelbenutzer- und Docker-Installationen ein Ziel haben.

Es ist keine GPU nötig — siehe [Welches Profil passt zu meiner Hardware?](INSTALLATION.md#welches-profil-passt-zu-meiner-hardware) und [Keine Grafikkarte](INSTALLATION.md#keine-grafikkarte). Der Scan läuft auf dem Rechner des Viewers und ist daher am schnellsten, wenn dieser eine GPU hat.

Um vorhandene Fotos ohne Scan neuer Dateien neu zu bewerten, nutzen Sie `POST /api/scan/recompute` (nur Edition) — siehe [Kategoriepriorität & Bewertungskontexte](#kategoriepriorität--bewertungskontexte).

## Semantische Suche

Geben Sie eine Anfrage wie „Sonnenuntergang über Bergen“ ein und erhalten Sie passende Fotos. Die Rangfolge addiert die Ähnlichkeit der CLIP/SigLIP-Embeddings und den FTS5-BM25-Textabgleich (Bildunterschriften, Tags, Dateiname, Kamera und Objektiv). Der beste Texttreffer zählt so viel wie ein fester Betrag an Ähnlichkeit, der je Modell festgelegt ist. Ein Foto, das das Motiv sehr deutlich zeigt, kann deshalb vor einem stehen, das nur das Wort im Dateinamen hat. Sieht ein Wort der Suche wie ein Dateiname, ein Kamera- oder Objektivmodell oder ein Datum aus (`IMG_0412`, `85mm`, `2024`), stehen alle Texttreffer vor den Bildtreffern. Ein genau passender manueller Tag steht immer an erster Stelle.

- **Voraussetzungen.** Fotos brauchen gespeicherte `clip_embedding`-Daten (beim Bewerten berechnet). Führen Sie `database.py --rebuild-fts` aus, um den Text-Teil für Bildunterschriften/Tags zu aktivieren.
- **Modell.** Verwendet das Embedding-Modell des aktiven VRAM-Profils (SigLIP 2 für 12gb/16gb/24gb, CLIP ViT-L-14 für legacy/8gb) oder dasjenige von `models.clip`/`clip_legacy`, das zu den gespeicherten Embeddings passt (siehe [CONFIGURATION.md](CONFIGURATION.md)).
- **Geschwindigkeit.** Die Installation von sqlite-vec beschleunigt die Suche; sonst hält Facet eine Matrix im Arbeitsspeicher. Die erste Anfrage bei einer großen Bibliothek kann einige Sekunden dauern.
- **Schwellenwert.** Der Trefferschwellenwert ist standardmäßig `models.clip.search_threshold_percent` (`5%`) bzw. `models.clip_legacy.search_threshold_percent` (15%), getrennt von `tag_threshold_percent`. Der Galerie-Regler reicht von 0–50 %; `search_threshold_default` aus `/api/config` legt seinen Start fest. Selbst `0%` lehnt negative Ähnlichkeit ab. Der SigLIP-Standard von 5 % bevorzugt den Recall — siehe `clip.search_threshold_percent` in [CONFIGURATION.md](CONFIGURATION.md).
- **Nur Text.** `scope=text` beschränkt die Anfrage auf wörtliche FTS5-Treffer in OCR-/Bildunterschrifttext.
- **Funktioniert mit jedem Galeriefilter**, den Ausblend-Schaltern eingeschlossen. Mit den Standardwerten bleiben ausgeblendete Serien-, Duplikat-, Belichtungsreihen- und Panoramamitglieder, Blinzler und Abgelehnte ausgeblendet.
- **Keine Ergebnisobergrenze.** Die Galerie blättert die Ergebnisse seitenweise und zeigt die tatsächliche Gesamtzahl.
- **Relevanz-Sortierung.** Bei aktiver Anfrage ist **Relevanz** (bester Treffer zuerst) die Standardsortierung. Das Leeren der Anfrage stellt die Standardsortierung wieder her.
- **Auswahl.** „Alle auswählen“ umfasst nur die geladenen Fotos; die Auswahl der ganzen Ansicht ist hier nicht verfügbar.
- Gesteuert über `viewer.features.show_semantic_search` (Standard: `true`).

Ergebnisse melden `similarity` (die Wertung für die Reihenfolge: Sie ordnet eine Ergebnisliste, kann über 1 liegen und ist zwischen Suchen oder Modellen nicht vergleichbar) und `embedding_similarity` (die Nähe des Bildes zur Suche von 0 bis 1, der rohe Kosinus, der gegen den Schwellenwert geprüft wird; bei reinen Texttreffern nicht vorhanden). Die Galerieparameter `semantic_q`, `semantic_threshold` und `sort=relevance` sind in [API.md](../API.md) dokumentiert.

## Alben

Organisieren Sie Fotos in benannten Alben unter `/albums`. Gesteuert über `viewer.features.show_albums` (Standard: `true`).

Bei einem Ladefehler der Albenliste oder Kundenauswahl erscheinen eine Fehlermeldung und Wiederholen; leere Ergebnisse und Filter ohne Treffer werden getrennt angezeigt. Fehler beim Erstellen, Bearbeiten oder Löschen werden gemeldet, ohne Eingaben zu verwerfen.

### Manuelle Alben

Erstellen Sie Alben und fügen Sie Fotos aus der Galerie per Mehrfachauswahl hinzu. Alben unterstützen:
- Name und Beschreibung
- Eigenes Titelbild
- Eigene Reihenfolge
- Albuminhalt unter `/album/:albumId` durchsuchen

Die Albummenüs in Szenen und Auswahl listen alle Ihre manuellen Alben auf, die zuletzt geänderten zuerst. Intelligente Alben erscheinen in diesen Menüs nicht.

### Intelligente Alben

Speichern Sie eine Filterkombination (Kamera, Tag, Person, Daten, Wertungsschwellen…) als intelligentes Album. Es aktualisiert sich, sobald neue Fotos passen. Die Filter werden als JSON in `smart_filter_json` gespeichert.

Das Filtern eines geöffneten Albums ändert nur die Arbeitsansicht. Der aufklappbare Regelbereich unterscheidet manuell festgelegte Mitglieder, gespeicherte intelligente Kriterien und temporäre Verfeinerungen. Vorschau und Speichern aktualisieren ausdrücklich die unterstützten intelligenten Regeln; Zurücksetzen stellt gespeicherte Regeln wieder her, ohne Mitglieder zu ändern. Nicht unterstützte Kriterien werden abgelehnt statt stillschweigend ausgelassen. Speichern prüft zunächst die aktuellen Serverregeln, ist aber kein serverseitiger atomarer Vergleich mit anschließender Aktualisierung. Betrachter mit Lesezugriff können die Ansicht verfeinern und zurücksetzen, ohne Regeln zu speichern.

### Bewertungskontext

Ein Album kann einen Bewertungskontext tragen, der unabhängig von der globalen Priorität entscheidet, welche Kategorie für seine Fotos gewinnt — siehe [Bewertungskontexte](CONFIGURATION.md#bewertungskontexte). Legen Sie ihn im Dialog des Albums fest (Bearbeitungsmodus).

- Das Festlegen stempelt den Kontext auf die **aktuellen** Mitglieder des Albums. Ein Foto mit eigener manueller Überschreibung bleibt unberührt.
- Die Mitglieder eines intelligenten Albums stammen aus seinem gespeicherten Filter und ignorieren die Ausblend-Schalter der Galerie, daher kann die Zahl höher sein als die der Albumansicht.
- Fotos, die später zu einem manuellen Album hinzukommen, erben den Kontext. Neue Treffer eines intelligenten Albums nicht; legen Sie den Kontext erneut fest.
- **Kontext löschen** (nicht dasselbe wie die Wahl von `default`) entfernt den Stempel. Ein Foto, das noch in einem anderen Album mit Kontext liegt, erhält stattdessen diesen Kontext.
- Facet kann einen Kontext anhand des vorherrschenden narrativen Moments des Albums vorschlagen (über `suggest_from_moments` jedes Kontexts). Es schreibt nichts, bis Sie bestätigen.
- Führen Sie eine Neuberechnung aus (`POST /api/scan/recompute`), damit der neue Kontext gespeicherte Kategorien ändert. Beim Schließen des Dialogs werden die Fortschrittsabfragen beendet, nicht die Neuberechnung auf dem Server.

Endpunkte und Antwortzähler: [API.md](../API.md#albums).

### Portfolio-Export

Verwandeln Sie ein manuelles Album in eine eigenständige statische HTML-Galerie. Ist `viewer.features.show_portfolio_export` an (Standard `true`) und Edition freigeschaltet, hat jede Karte eines manuellen Albums **Portfolio exportieren**. Wählen Sie Titel, Zielordner und ob Bildunterschriften enthalten sein sollen.

- Die Ausgabe enthält `index.html` (ein Vorschaubildraster mit eingebauter Lightbox, ohne externe oder CDN-Verweise, funktioniert offline), einen Ordner `assets/` mit fortlaufend benannten JPEGs (keine Bibliothekspfade preisgegeben) und eine `manifest.json`.
- Jedes Foto nutzt das Original, verkleinert auf `portfolio.max_edge`, oder das gespeicherte 640px-Vorschaubild, falls das Original nicht erreichbar ist.
- Der Zielordner muss in der Export-Positivliste stehen (`viewer.export.allowed_target_dirs` plus Scan-Verzeichnisse, siehe [Konfiguration — Ziele für Export und Aussortierung](CONFIGURATION.md#ziele-für-export-und-aussortierung)).
- Alben mit mehr als `portfolio.max_photos` Fotos (Standard 500) werden abgelehnt.
- Ein erneuter Export überschreibt nur die eigenen Dateien des Exports.

Siehe [Konfiguration des Portfolio-Exports](CONFIGURATION.md#portfolio-export). Endpunkt: `POST /api/albums/{album_id}/export-portfolio`.

### Fotofreigabe

Geben Sie Alben über tokenisierte Links frei. Das Ansehen eines freigegebenen Albums erfordert keine Anmeldung. Wenn der Browser das Kopieren verweigert, meldet der Dialog den Fehler und zeigt den Link weiterhin zum manuellen Kopieren an.

| Aktion | Vorgehen |
|--------|--------|
| **Freigeben** | Album öffnen, auf „Freigeben“ klicken, um einen Freigabelink zu erzeugen |
| **Widerrufen** | Auf „Freigabe aufheben“ klicken, um das Freigabe-Token ungültig zu machen |
| **Ansehen** | Empfänger öffnen den Link, um das freigegebene Album unter `/shared/album/:id` zu durchsuchen |

### Client-Proofing

Lassen Sie einen Kunden Favoriten aus einer Lieferung wählen. Ist `viewer.features.show_proofing` an (Standard `false`), kann ein Freigabelink im **Proofing-Modus** laufen: Der Kunde öffnet ihn, gibt eine PIN ein, falls gesetzt (`viewer.proofing.pin`), und vergibt dann **Herzen** und hinterlässt **Kommentare**.

- Blockiert der Browser den lokalen Speicher, können Kunden trotzdem Fotos auswählen und Kommentare hinterlassen. Nach dem Neuladen müssen sie ihren Namen eventuell erneut eingeben.
- Kundenauswahlen werden getrennt gespeichert (`album_client_picks`) und berühren nie Ihre Favoriten oder Bewertungen und trainieren den Ranker nicht.
- Lesen Sie die Auswahlen in einem `[Edition]`-Dialog auf der Albumkarte.
- Sitzungen dauern `viewer.proofing.session_minutes` (Standard 24 h) und enden, wenn die Freigabe des Albums aufgehoben oder das Proofing ausgeschaltet wird.

Siehe [Konfiguration — Client-Proofing](CONFIGURATION.md#client-proofing).

## KI-Kritik

Erklärt die Wertung eines Fotos als Stärken, Schwächen und Verbesserungsvorschläge. Gesteuert über `viewer.features.show_critique` (Standard: `true`).

### Regelbasierte Kritik

Auf jedem VRAM-Profil verfügbar. Facet berechnet die Wertung aus den gespeicherten Metriken des Fotos und der aktuellen Konfiguration neu und zeigt die Berechnung.

- Die **Kategorie** ist diejenige, die die aktuelle Formel zuweist (mit Berücksichtigung einer Kategorieüberschreibung und eines Bewertungskontexts). Sie kann bis zum nächsten `--recompute-average` von der gespeicherten Kategorie abweichen.
- **Aufschlüsselungszeilen** zeigen jeden 0–10-Eingangswert, den die Bewertung gewichtet (höher ist besser, daher lesen sich Rauschen und Dynamikumfang als Qualität), mit Gewicht und Beitrag.
- **Netto-Anpassungen und Rundung** (Bonus, Blinzel-Multiplikator, Clipping-, Rausch- und Übersättigungsabzüge, Begrenzung) gleichen die Zeilen mit der Summe der **Aktuellen Berechnung** ab, die neben der **Gespeicherten Wertung** steht.
- **Erkannte Bedingungen** listet Blinzeln und einen Hautton-Stich auf.
- Schärfe, Farbe und Augenschärfe nutzen den Perzentil-Snapshot des letzten `--recompute-average`. Eine Bibliothek, die nur gescannt wurde, verwendet die Werte des Scans.
- **Beratende Zeilen**, nur wenn berechnet: Form und Farbharmonie (Symmetrie, Balance, Kantenorientierungs-Entropie, fraktale Komplexität, Matsuda-Farbharmonie; `--recompute-form`), Verzerrungs-Chips (Bewegungsunschärfe, Farbstich, Überschärfung…; `--recompute-distortions`) und ein Hautton-Hinweis für Porträts (`--recompute-skin-tone`). Sie erklären das Foto, ändern aber den Gesamtwert nicht.

Ist die Berechnung nicht verfügbar, wird nur die gespeicherte Wertung samt Abhilfe gezeigt:

| Grund | Abhilfe |
|--------|-----|
| Veraltetes Schema | `python database.py` |
| Normalisierungs-Snapshot nicht verfügbar | Erneut versuchen, dann `python facet.py --recompute-average` |
| Ungültige gespeicherte Metriken | Mit `--force` neu scannen |

Der Dialog unterscheidet außerdem ein Foto, das *noch nicht bewertet* ist, von einem, dessen *gespeicherte Wertung unbrauchbar* ist.

### VLM-Kritik `[GPU]` `[12gb/16gb/24gb]`

Nutzt das konfigurierte VLM (Qwen3.5-2B oder Qwen3.5-4B) für eine kontextbezogene Kritik. Erfordert das Profil 12gb, 16gb oder 24gb, `viewer.features.show_vlm_critique` auf `true` (der Standard) und eine Bearbeitungssitzung zum Erzeugen. Ohne Edition wird nur eine zwischengespeicherte Kritik gezeigt, und `vlm_available` ist `false`. Der Dialog erzeugt über `POST /api/critique/vlm` (nur Edition; gleichzeitige Anfragen für ein Foto teilen sich eine einzige Erzeugung); `GET /api/critique` liest nur den Cache und erzeugt, übersetzt oder schreibt nie.

- Der Prompt (`critique.vlm`) enthält die Wertungsaufschlüsselung, gespeicherte und neu berechnete Wertungen, erkannte Bedingungen und EXIF.
- Die Antwort lautet **Beobachtung / Bewertung / Vorschläge**. Sie wird pro Foto zwischengespeichert (`photos.vlm_critique`). Das Öffnen der Erklärung liest nur den zwischengespeicherten Text; eine Bearbeitungssitzung erzeugt sie mit **KI-Kommentar erzeugen**, übersetzt eine gespeicherte Kritik mit **Gespeicherten KI-Kommentar übersetzen** in die Zielsprache (dann gespeichert und danach unverändert ausgeliefert), und **Neu erzeugen** berechnet sie neu. Ohne Bearbeitungssitzung sehen Sie den unübersetzten Text, es sei denn, es liegt bereits eine gespeicherte Übersetzung vor.
- Sie läuft auf dem gespeicherten Vorschaubild, daher funktionieren RAW-Dateien.

**Visuelles „Warum diese Bewertung“-Overlay.** Ist `viewer.features.show_saliency_overlay` an (Standard `true`), hat der Kritikdialog **Overlay anzeigen**. Es zeichnet die BiRefNet-Salienzkarte als Heatmap (`GET /api/saliency_overlay`) sowie Gesichtsrahmen und Augenmarker aus gespeicherten Landmarken (`GET /api/photo/face_markers`). Rahmen sind grün bei offenen Augen, bernsteinfarben bei einem Blinzeln. Die Heatmap hat Vorschaubild-Auflösung und ist daher ungefähr. Der Schalter ist bei Profilen ausgeblendet, die keine Salienzmaske erzeugen können.

## KI-Bildbeschreibung `[GPU]` `[12gb/16gb/24gb]` `[Edition]`

Erhalten Sie für jedes Foto eine Bildunterschrift in natürlicher Sprache. Eine Bearbeitungssitzung erzeugt sie bei der ersten Anfrage; danach liegt sie in der Spalte `caption` im Cache. Bearbeiten Sie Bildunterschriften in der Fotodetailansicht (Bearbeitungsmodus). Eine offene, schreibgeschützte Installation erzeugt nie eine. `POST /api/caption` erzeugt (und übersetzt) sie; `GET /api/caption` liefert nur die gespeicherte Bildunterschrift oder Übersetzung und erzeugt, übersetzt oder schreibt nie.

Massenerzeugung und Übersetzung über die CLI:

```bash
python facet.py --generate-captions      # Bildunterschriften für alle Fotos ohne erzeugen
python facet.py --translate-captions     # Bildunterschriften in die konfigurierte Zielsprache übersetzen
```

Die Übersetzung nutzt MarianMT auf der CPU (keine GPU nötig). Legen Sie die Sprache mit `translation.target_language` fest (Standard: `"fr"`). Unterstützt: Französisch, Deutsch, Spanisch, Italienisch.

Gesteuert über `viewer.features.show_captions` (Standard: `true`). Ohne das Profil 12gb/16gb/24gb oder ein entferntes `vlm_backend` ist die Schaltfläche „Bildunterschrift erzeugen“ ausgeblendet, und Kritiken bleiben regelbasiert.

## Erinnerungen ("Heute vor Jahren")

Sehen Sie Fotos, die an einem heutigen Datum in früheren Jahren aufgenommen wurden. Erinnerungen öffnet eine zufällig gemischte Vollbild-Diashow.

Gesteuert über `viewer.features.show_memories` (Standard: `true`).

## Häufige Arbeitsabläufe

- **Einen Urlaub aussortieren** — Öffnen Sie Kapseln und suchen Sie die `journey`-Kapsel der Reise. Jede Kapsel lässt sich als Album speichern.
- **Tag für Tag sichten** — Öffnen Sie die Zeitleiste und gehen Sie über Jahre → Monate → Tage in die Tiefe. Ein Klick auf einen Tag öffnet die darauf gefilterte Galerie.
- **Ausgeblendetes zeigen** — Die Galerie blendet standardmäßig Blinzler sowie Serien- und Duplikatmitglieder ohne Leitbild aus. Ist etwas ausgeblendet, erscheint unten rechts der Hinweis „N Fotos durch aktuelle Filter ausgeblendet · Alle anzeigen“.
- **Zu Ihren Filtern zurückkehren** — Das Fotos-Symbol der Kopfzeile führt zur Galerie mit den Filtern, der Sortierung und der Position zurück, die Sie verlassen haben. Doppeltippen Sie darauf oder setzen Sie die Filter zurück, um mit den Standardwerten zu beginnen.

## Zeitleisten-Ansicht

Durchsuchen Sie chronologisch: Jahre führen zu Monaten, dann zu einem Kalender der Tage, der die Breite und die Höhe unter der Symbolleiste ausfüllt. Jede Kachel zeigt eine Fotozahl und ein Titelfoto. Ein Klick auf einen Tag öffnet die auf dieses Datum gefilterte Galerie; sortieren Sie dort.

Die fünf Ausblend-Schalter der Galerie (`hide_blinks`, `hide_bursts`, `hide_duplicates`, `hide_brackets`, `hide_panoramas`) gelten und stehen standardmäßig auf `viewer.defaults`, sodass die Kachelzahlen mit der Galerie übereinstimmen. Ist etwas ausgeblendet, erscheint in der Symbolleiste eine `visibility_off`-Schaltfläche („Einige Fotos sind durch Ihre Filter ausgeblendet“); ein Klick setzt alle fünf zurück. Ist in der Galerie ein [Ordner](#ordnerfilter) geöffnet, gelten Zahlen und Fotos für diesen Ordner.

**Symbolleiste.** Die Leiste unter der Navigation enthält von links nach rechts: den Brotkrümelpfad und die Fotozahl des aktuellen Bereichs, den Umschalter **Fotos** / **Kalender**, **Zum Monat springen** und die Sortierrichtung (Fotoansicht), **Daten** für einen Aufnahmedatumsbereich, den Umschalter für die Datumsdichte und, wenn ein Bereich gesetzt ist, dessen Chip. Auf kleinen Bildschirmen behält die obere Zeile den Pfad, die Anzahl und den Zeitraum-Chip; die übrigen Bedienelemente wandern in eine Leiste am unteren Bildschirmrand: Zum Monat springen, die Sortierrichtung, **Daten** (mit einem Punkt markiert, solange ein Zeitraum gesetzt ist), die Datumsdichte und der Umschalter **Fotos** / **Kalender**. Die Wahl zwischen **Fotos** und **Kalender** wird pro Browser gespeichert.

**Datumsdichte.** Ein Balkenstreifen über den Fotos zählt sie pro Jahr, Monat oder Tag des aktuellen Bereichs. Klicken Sie auf einen Balken, um ihn zu öffnen. Um die Aufnahmedaten auf einen Bereich zu filtern, ziehen Sie über mehrere Balken oder klicken Sie mit Umschalt+Klick zuerst auf den ersten und dann auf den letzten Balken; mit der Tastatur wechseln die Pfeiltasten links und rechts zwischen den Balken, Umschalt plus Pfeiltaste erweitert einen Bereich, die Eingabetaste übernimmt ihn und Escape bricht ab. Innerhalb eines Jahres oder Monats schaltet **Zeitraum** zwischen Monaten (in einem Monat: Tagen) und ISO-Wochen um; die Schaltfläche `show_chart` wechselt zu einer logarithmischen Skala. Die Schaltfläche `bar_chart` in der Symbolleiste blendet den Streifen aus, pro Browser gespeichert. Unter 1024 px Breite sitzen die Steuerelemente des Streifens über den Balken, und die Balken teilen sich die Breite, statt zu scrollen, mit einer Beschriftung an jedem n-ten Balken. Auf einem Touchscreen ziehen Sie den Finger über die Balken, um jede Anzahl darüber abzulesen, und heben ihn an, um den Balken unter dem Finger zu öffnen, oder heben ihn außerhalb der Balken an, um abzubrechen; halten Sie gedrückt und ziehen Sie dann, um einen Bereich auszuwählen, der beim Anheben übernommen wird.

**Tage.** Jeder Tag ist eine Karte mit bis zu acht Vorschaubildern. Ab 1280 px Breite stehen zwei Tage nebeneinander, ab 1536 px drei; ein Tag mit mehr als vier Vorschaubildern nimmt die volle Breite ein.

Öffnen Sie `/timeline`. Gesteuert über `viewer.features.show_timeline` (Standard: `true`).

## Kartenansicht

Sehen Sie Fotos auf einer interaktiven Leaflet-Karte, nach Zoomstufe gruppiert, anhand ihrer EXIF-GPS-Koordinaten. Ist in der Galerie ein [Ordner](#ordnerfilter) geöffnet, zeigt die Karte nur dessen Fotos.

### Einrichtung

GPS-Koordinaten aus vorhandenen Fotos extrahieren:

```bash
python facet.py --extract-gps    # GPS-Breite/Länge aus EXIF in die Datenbank extrahieren
```

Neue Fotos erhalten ihre Koordinaten beim Bewerten.

Öffnen Sie `/map`. Gesteuert über `viewer.features.show_map` (Standard: `true`). Der OpenStreetMap-Standardhintergrund benötigt eine Internetverbindung, auch in der installierten App; eine selbst gehostete Quelle hinter dem eigenen Reverse-Proxy nicht. Mit gesetztem `viewer.map_tile_url` schaltet ein **Kartenquelle**-Knopf auf der Karte zwischen OpenStreetMap und Ihren selbst gehosteten Kacheln um (die Wahl wird pro Browser gespeichert, und derselbe Schalter erscheint über der Karte des Standort-Dialogs). OpenStreetMap zeichnet die WGS-84-Koordinaten, die EXIF-GPS trägt, exakt — das zählt innerhalb Festlandchinas, wo kommerzielle Basiskarten Pins um das GCJ-02-Datum verschieben. Im dunklen Modus werden die Kacheln invertiert angezeigt, passend zum Design.

### Gespeicherte Orte und manuelles GPS

**Fotos ohne Ort finden.** Öffnen Sie in den Filtern **Ort** und aktivieren Sie **Keine Geolokalisierung**. Das lässt sich in einem intelligenten Album speichern. Es schaltet sich aus, wenn Sie eine semantische/Ähnlichkeitssuche starten oder einen Kartenradius wählen.

**Den Ort eines Fotos festlegen.** Öffnen Sie im Bearbeitungsmodus bei einem Foto **Ort hinzufügen** oder **Ort bearbeiten**. Suchen Sie unter **Gespeicherte Orte**, wählen Sie einen **Letzten Ort**, setzen Sie eine Nadel oder geben Sie Koordinaten ein. **Speichern** wendet ihn an.

**Viele auf einmal festlegen.** Wählen Sie Fotos aus und wählen Sie **Ort festlegen** (Auswahlleiste, mobile Aktionen oder Kontextmenü).

- **Nur Fotos ohne Ort** ist standardmäßig an; schalten Sie es aus, um vorhandene Orte zu ersetzen.
- **Ortsänderungen vorab anzeigen** zeigt, wie viele geändert oder übersprungen werden. Ändert sich dazwischen etwas, zeigen Sie erneut vorab an.
- Bis zu 1000 sichtbare Fotos pro Stapel, Auswahlen der ganzen Ansicht eingeschlossen.

**Gespeicherte Orte.** Wählen Sie einen Punkt und nutzen Sie **Diesen Ort speichern** mit einem Namen (z. B. „Arbeit“), oder setzen Sie ein Lesezeichen auf den Punkt eines mit Geodaten versehenen Fotos. Benennen Sie in der Liste um oder löschen Sie; bereits zugewiesene Fotos verschiebt das nicht. Jeder Editor hat eine private Liste: bis zu 100 gespeicherte Orte und 20 letzte Punkte.

**Manuelle Orte bleiben.** Ein im Viewer gesetzter Ort übersteht erneute Scans und die erneute EXIF-Extraktion, auch ein gelöschter. **Ort der Datei verwenden** verwirft die Überschreibung und liest das GPS der Datei neu ein (oder löscht es, falls die Datei keines hat).

**In Dateien schreiben.** Das Speichern schreibt nie in die Bilddatei. Ein ausdrücklicher Metadatenexport schreibt manuelle Orte (und ausdrückliche Löschungen) in die XMP-Sidecar: im Viewer oder mit `--export-sidecars`. Das Einbetten (**Metadaten in Datei schreiben** oder `--embed-originals`) schreibt außerdem EXIF-GPS in unterstützte Originale. Siehe [INTEROP](INTEROP.md).

### Online-Ortssuche

Nutzen Sie **Adresse oder Geschäft → Online suchen**, um einen Ort über Photon (OpenStreetMap-Daten, © OpenStreetMap-Mitwirkende) nachzuschlagen. Die Anfrage wird nur gesendet, wenn Sie auf **Online suchen** klicken oder Enter drücken. Wählen Sie ein Ergebnis für die Vorschau und dann **Speichern**. Gespeicherte Orte und Koordinaten funktionieren offline.

- `viewer.place_search_url` (Standard `https://photon.komoot.io/api`) verweist auf den Anbieter. Nutzen Sie ein selbst gehostetes Photon oder `""`, um die Suche zu deaktivieren.
- Die öffentliche Demo hat keine Verfügbarkeitsgarantie. Verwenden Sie damit einen Viewer-Worker, da jeder Worker sein eigenes Ratenlimit hat.
- Anfragen umfassen 3–200 Unicode-Codepunkte und liefern bis zu fünf Ergebnisse innerhalb von fünf Sekunden, in einer Antwort von höchstens 64 KiB. Ergebnisbezeichnungen sind auf 600 Unicode-Zeichen begrenzt.
- Ein Cache pro Prozess hält 128 Suchen 15 Minuten lang. Im Mehrbenutzermodus sieht jedes Konto nur seine eigenen Einträge, aber die Kapazität von 128 Einträgen und die Drosselung beim Anbieter werden im ganzen Prozess geteilt.
- Facet wartet zwischen Anbieteraufrufen mindestens eine Sekunde und sendet nie zwei gleichzeitig.
- Facet protokolliert keine Anfragen. Konfigurieren Sie Ihren Reverse-Proxy so, dass er keine Query-Strings protokolliert.

### Google-Maps-Links und Koordinaten

Der Ortsdialog (ein Foto oder **Ort festlegen** für eine Auswahl oder eine ganze Albumansicht) übernimmt auch Punkte aus Google Maps. Gespeichert wird erst mit **Speichern** (bzw. Vorschau und Anwenden eines Stapels), wie bei jedem anderen Punkt.

- **Auf Google Maps wählen** öffnet Google Maps in einem neuen Tab an der aktuellen Markierung, sonst am ersten Foto der Auswahl mit Standort, sonst in der Kartenmitte. Suchen Sie dort die Stelle und kopieren Sie sie.
- **In OpenStreetMap öffnen** öffnet openstreetmap.org am selben Punkt, mit einem Marker auf den Koordinaten — die vollständigeren Karten innerhalb Festlandchinas, gezeichnet auf demselben WGS-84, das die GPS-Koordinaten tragen.
- **Google-Maps-Link oder Koordinaten**: einfügen, dann Enter drücken oder auf **Zum Punkt** klicken. Die Markierung springt zur Prüfung auf den Punkt. Akzeptiert werden:
  - das Paar, das Google per Rechtsklick auf die Karte kopiert, z. B. `32.6064, -116.3239` (ein Leerzeichen statt Komma geht auch);
  - Grad, Minuten, Sekunden wie `32°36'23.0"N 116°19'26.0"W`;
  - eine vollständige Google-Maps-URL. Die gesetzte Markierung (`!3d…!4d…`) hat Vorrang vor einem `q=`-, `query=`-, `ll=`- oder `center=`-Wert, dieser vor der Ansichtsmitte `@lat,lon`;
  - ein Kurzlink (`maps.app.goo.gl/…`, `goo.gl/maps/…`). Der Browser kann ihn nicht öffnen, daher folgt die Galerie der Weiterleitung (`POST /api/geo/resolve_maps_link`, nur im Bearbeitungsmodus).
- Die Kurzlink-Auflösung fragt nur `maps.app.goo.gl`, `goo.gl`, `maps.google.com`, `www.google.com` und `google.com` per HTTPS an, nur unter öffentlichen Adressen, mit höchstens 5 Weiterleitungen in 5 Sekunden, und liest nie einen Seiteninhalt. Jeder andere Host wird ohne Anfrage abgelehnt. Links werden nicht protokolliert.
- Facet nutzt keine Google-API, keinen API-Schlüssel und keine Google-Kartenkacheln: Googles Bedingungen erlauben die Kacheln nicht in einer fremden Karte, daher ist die Dialogkarte nie von Google — sie bleibt OpenStreetMap oder zeigt die selbst gehosteten Kacheln des Betreibers, wenn `viewer.map_tile_url` gesetzt ist.

## Kapseln

Thematische Diashows, nach Thema, Ort, Personen und Zeit gruppiert. Öffnen Sie `/capsules` und klicken Sie auf eine Kapsel, um sie abzuspielen.

### Kapseltypen

Facet erzeugt Kapseln aus Ihrer Bibliothek:

- **Reise** — per GPS-Clustering erkannte Reisen, mit rückwärts geocodierten Zielnamen („Reise nach Rom — März 2025“)
- **Momente mit [Person]** — die besten Fotos jeder erkannten Person
- **Saisonale Palette** — nach Jahreszeit + Jahr gruppierte Fotos
- **Goldene Sammlung** — die besten 1 % nach Gesamtwertung
- **Farbgeschichte** — visuell ähnliche Gruppen per CLIP-Embedding-Clustering
- **Diese Woche, vor Jahren** — „Heute vor Jahren“, erweitert auf die Kalenderwoche von Montag bis Sonntag
- **Ort** — mit Geodaten versehene Fotocluster mit Ortsnamen
- **Favoriten** — Favoriten, nach Jahr und Jahreszeit gruppiert
- **Dimensionsbasiert** — nach Kamera, Objektiv, Kategorie, Kompositionsmuster, Brennweitenbereich, Tageszeit, Sternebewertung und Kombinationen

Abgelehnte Fotos erscheinen nie in einer Kapsel: weder als Titelbild noch in der Slideshow noch in einem daraus gespeicherten Album. Im Mehrbenutzermodus zählen die eigenen Ablehnungen jedes Benutzers.

### Slideshow

Klicken Sie auf eine Kapselkarte, um eine Diashow zu starten:
- **Thematische Übergänge** — Slide (Reisen), Zoom (Porträts), Kenburns (golden/saisonal), Überblendung (Standard)
- **Automatische Verkettung** — Endet eine Kapsel, zeigt eine Karte die nächste vorab
- **Mischen & Fortsetzen** — Fotos werden gemischt; Ihre Position wird pro Kapsel gemerkt
- **Adaptive Gruppierung** — Hochformatfotos werden nebeneinander gezeigt, um den Bildschirm zu füllen
- **Als Album speichern** — Jede Kapsel als Album behalten: Ein Dialog fragt nach dem Namen und schlägt den angezeigten Titel vor
- **Steuerung** — Leertaste pausiert und setzt fort, ← → blättern zurück und vor, F schaltet den Vollbildmodus um und Esc schließt. Bewegen Sie den Zeiger, um die untere Leiste einzublenden: Der Schieberegler darin stellt 1–15 Sekunden pro Foto ein (eine Folie mit nebeneinander gezeigten Hochformatfotos dauert so lange pro Foto). Der Browser merkt sich die Dauer für jede Diashow, auch für die der Galerie und geteilter Alben.

### Aktualität

Kapseln werden nach einem Zeitplan neu erzeugt (Standard: einmal pro Woche, 168 Stunden, Wechsel am Montag) sowie beim Start des Viewers. **Neu erzeugen** in der Kopfzeile aktualisiert sie sofort. Öffnen Sie eine Kapsel erneut, um die aktualisierte Fotoauswahl abzuspielen. Fotos, die in den Papierkorb gelegt, verschoben oder als fehlend markiert wurden, füllen nie eine Kapsel. Zwischen zwei Neuerzeugungen richten sich Anzahl und Titelbild in der Liste nach dem, was sich noch öffnen lässt, und eine Kapsel, der dadurch zu wenige Fotos bleiben, wird nicht aufgeführt.

### Umgekehrte Geocodierung

Orts- und Reisekapseln zeigen Ortsnamen (z. B. „Paris, Frankreich“) über das Offline-Paket `reverse_geocoder`. Keine API-Aufrufe; die Ergebnisse werden in der Datenbank zwischengespeichert.

Installation: `pip install reverse_geocoder`

### Konfiguration

Alle Einstellungen siehe [Konfiguration — Kapseln](CONFIGURATION.md#capsules).

## Ordner-Ansicht

Durchsuchen Sie nach Verzeichnis unter `/folders`.

- Brotkrumen führen den Baum nach oben.
- Jeder Ordner zeigt sein am höchsten bewertetes Foto als Titelbild.
- Klicken Sie auf einen Ordner, um ihn zu öffnen, oder auf ein Foto, um es in der Galerie zu öffnen.
- Jede Ordnerkarte hat eine Filteraktion, die die Galerie auf diesen Ordner beschränkt öffnet.
- Im Mehrbenutzermodus sehen Sie nur Ihre Verzeichnisse.

### Ordnerfilter

Der Abschnitt **Ordner** der Filter-Seitenleiste hat **Ordner wählen…**, eine Auswahl, die den Baum durchläuft. Das Anwenden beschränkt die Galerie auf diesen Ordner **und seine Unterordner**. Er erscheint als Chip, lässt sich mit anderen Filtern kombinieren, übersteht ein Neuladen (URL-Parameter `path_prefix`) und wird in intelligenten Alben gespeichert.

Er grenzt das Fotoraster, die Typzähler und die Listen für Kameras, Objektive, Tags, Personen, Kompositionsmuster und Farben in der Seitenleiste ein, die dann den Inhalt des Ordners zeigen. Die Zahlen in den Listen zählen alle Fotos des Ordners, vor den Ausblendoptionen, wie die Bibliothekszahlen; die Typzähler folgen den Ausblendoptionen. Eine Person wird angeboten, wenn Sie in der gesamten Bibliothek genug ihrer Fotos sehen können (`min_photos_for_person`) und mindestens eines im Ordner liegt. Auch die Seiten **Statistiken**, **Zeitleiste** und **Karte** folgen dem Ordner: Ein Chip nennt ihn, und sein Kreuz zeigt wieder die ganze Bibliothek. Nach einem Neuladen oder dem nächsten Besuch der Galerie ist der Ordner wieder da; um ihn dauerhaft zu verlassen, entfernen Sie ihn dort. Die Schieberegler der Seitenleiste bleiben bibliotheksweit.

## GPS-Filterdialog

Filtern Sie Fotos nach Ort mit einer Kartenauswahl:

- Klicken Sie auf die Ortsfilter-Schaltfläche, um die Karte zu öffnen.
- Klicken oder ziehen Sie, um einen Mittelpunkt zu setzen.
- Passen Sie den Radius-Regler an.
- Fotos innerhalb des Radius erscheinen in der Galerie.
- Erfordert GPS-Koordinaten (führen Sie `--extract-gps` aus, wenn Fotos EXIF-GPS-Daten haben).

## Zusammenführungsvorschläge

Finden Sie Personen-Cluster, die dieselbe Person sein könnten. Öffnen Sie `/merge-suggestions` oder gehen Sie über die Seite „Personen verwalten“.

- **Ähnlichkeitsschwellen-Regler** — niedriger zeigt mehr Vorschläge, höher weniger
- **Zusammenführen** — einen Vorschlag annehmen
- **Sammel-Zusammenführung** — mehrere Vorschläge auf einmal zusammenführen
- Verworfene Vorschläge werden nicht erneut vorgeschlagen
- CLI: `python facet.py --suggest-person-merges`

## Editor-Export

Schreiben Sie Bewertungen, Favoriten und Ablehnungen in XMP-Sidecars, damit darktable, Lightroom und andere Editoren sie übernehmen. Erfordert den Bearbeitungsmodus.

- **Aus der Galerie** — Fotos auswählen, dann **Aktionen → Exportieren** öffnen.
- **Aus einem Album** — Exportieren Sie das ganze Album als Sidecars oder kopieren/verlinken Sie seine Dateien in einen Ordner (dieselbe Positivliste wie bei [In Ordner aussortieren](#in-ordner-aussortieren)). Alben verwenden ihre gespeicherte Mitgliedschaft, intelligente Alben eingeschlossen.
- **Metadaten in Datei schreiben** — In der Fotodetailansicht bettet es Bewertung und Stichwörter in das Original ein (JPEG/HEIC/TIFF/PNG/DNG über exiftool) und schreibt zusätzlich die Sidecar. Proprietäre RAW-Dateien werden nie verändert. Gesteuert über `viewer.features.show_embed_metadata` (Standard: `true`).
- **Lightroom** (Bearbeitungsmodus) — **Lightroom-Manifest herunterladen** speichert `facet_manifest.json` für die Auswahl des Dialogs, für den Schritt **Facet: Apply ratings and flags...** von `facet.lrplugin`. **Lightroom-Status importieren…** liest die `facet_lightroom_state.json` aus dem Menü **Facet: Export Lightroom State to Facet...** des Zusatzmoduls (Lightroom gewinnt bei Bewertung und Pick/Ablehnung) und meldet die Zähler für zugeordnet/nicht zugeordnet/geändert. Ein Lauf von `--import-lightroom` ist nicht nötig. Siehe [Lightroom Classic](INTEROP.md#lightroom-classic).

**Vorschau vor dem Schreiben.** Wählen Sie die Exportoptionen und dann **Exportvorschau erstellen**. Klappen Sie die Dateieinträge auf, um Ziele und Metadaten zu prüfen. **Export bestätigen** startet den Auftrag. Die Vorschau selbst schreibt keine Dateien. Geht die Bestätigungsantwort verloren, prüfen Sie den Beleg im Dialog, bevor Sie einen weiteren Export starten.

**Grenzen und Fortschritt.**

- Exporte sind auf 10.000 Fotos begrenzt, für Auswahlen, gefilterte Ansichten und Alben gleichermaßen. Eine größere Menge wird abgelehnt, bevor etwas geschrieben wird; grenzen Sie die Filter ein und versuchen Sie es erneut.
- Exporte laufen im Hintergrund, mit Fortschritt und Zählern für geschrieben/unverändert/übersprungen/Fehler. Ein Sidecar, das bereits alles enthält, bleibt, wie es ist, und zählt als unverändert, mit [einer Ausnahme](INTEROP.md#was-übertragen-wird); die Vorschau kennzeichnet es mit **Aktuell**. **Nach aktueller Datei stoppen** bricht zwischen Dateien ab; fertige Sidecars bleiben.
- Es läuft jeweils nur ein Bibliotheksauftrag. Während ein Export läuft, warten Scans, Neuberechnungen und automatisches Nachtrainieren oder werden abgelehnt, und ein Export wird abgelehnt, solange eines davon läuft.
- Das Schließen des Dialogs beendet nur die Fortschrittsanzeige, nicht den Export.
- Öffnen Sie „In Editor exportieren“ erneut, um Ihre 20 letzten Exporte zu sehen. **Vorschau der unerledigten Dateien** erstellt eine Vorschau für fehlgeschlagene, übersprungene und unverarbeitete Dateien. Prüfen Sie diese und wählen Sie **Export bestätigen**, um einen neuen Auftrag zu starten. Eine mitten im Schreiben unterbrochene Datei kann erneut geschrieben werden.

## Download

Laden Sie Fotos aus der Fotodetailansicht oder der Auswahlleiste herunter. Das Download-Menü pro Foto listet die für dieses Foto verfügbaren Typen, einschließlich konfigurierter darktable-Profile:

- **Original** (`original`) — die Datei unverändert (JPG/HEIF) oder ein RAW, in JPEG konvertiert mit demselben Rendering, das der Viewer zeigt. Eine Aufnahme einer Belichtungsreihe wird daher ohne Belichtungskorrektur heruntergeladen — siehe [CONFIGURATION.md](CONFIGURATION.md#belichtungsreihen-werden-unkorrigiert-gerendert).
- **darktable** (`darktable`) — das Begleit-RAW, mit einem benannten darktable-Profil konvertiert. Fällt auf das Original zurück, wenn es kein Begleit-RAW gibt.
- **RAW** (`raw`) — die Begleit-RAW-Datei unverändert. In freigegebenen Alben nicht verfügbar.

Eine neu hinzugefügte RAW-Begleitdatei kann bis zu fünf Minuten benötigen, bis sie in diesem Menü und im Umschalter JPG | RAW der Fotoseite erscheint.

Beim Herunterladen mehrerer ausgewählter Fotos — in der Galerie oder einem freigegebenen Album — erscheint eine Benachrichtigung mit dem laufenden Zähler, einem Fortschrittsbalken und **Abbrechen**, danach eine Meldung, sobald die letzte Datei gespeichert ist. Ein fehlgeschlagenes Foto (darktable-Renderfehler, Datei nicht mehr auf der Festplatte) wird übersprungen und gezählt; die übrigen werden weiter heruntergeladen. Eine verlorene Verbindung oder Sitzung oder drei Fehlschläge in Folge (ein widerrufener Freigabelink, ein nicht erreichbarer Server) beenden den Vorgang stattdessen. Die abschließende Meldung wartet, bis ein noch angezeigtes **Rückgängig**-Angebot verschwunden ist, statt es zu ersetzen.

**Salienzbewusster Social-Zuschnitt.** Ist `viewer.features.show_social_export` an (Standard `true`) und Edition freigeschaltet, hat die Download-Leiste der Fotodetailansicht ein Menü **Social-Zuschnitt**. Es listet `social_export.presets` (standardmäßig quadratisch 1:1, Hochformat 4:5, Story 9:16). Die Wahl lädt ein JPEG in voller Auflösung herunter, auf dieses Seitenverhältnis zugeschnitten und auf das Motiv zentriert. Das Motiv stammt aus dem BiRefNet-Motivrahmen (`photos.subject_bbox`, von `--recompute-saliency`), sonst aus den erkannten Gesichtern, sonst aus der Mitte. Der Tooltip des Menüs zeigt, was verwendet wurde (`saliency` / `faces` / `center`).

Endpunkte: [API.md — Download](../API.md#download).

## Auswahl

Die Dunkelkammer zeigt den fokussierten Dateinamen und bietet in der Einzelansicht Behalten, Ablehnen und Bestätigen. Behalten und Ablehnen ändern den Gruppenentwurf; Bestätigen verwendet die bestehende verzögerte Bestätigung mit Rückgängig. Pfeiltasten und Zoomkürzel funktionieren auch nach dem Fokussieren einer Werkzeugtaste; Eingaben und modifizierte Tasten behalten ihr normales Verhalten. Auf schmalen Bildschirmen und bei groben Zeigegeräten sind die Ziele 44 Pixel groß. Auf dem Handy liegt Vollbild unter Prüfen.

Abbrechen im Countdown ist berührungsgerecht und stellt den Fokus wieder her. Die Lupenvergrößerung ist beschriftet.

Ein leerer Behalten-Entwurf deaktiviert Bestätigen sowohl in der Übersicht als auch in der Dunkelkammer; Tastenkürzel erklären den fehlenden Schritt. Erneut geöffnete wartende Gruppen zeigen den Countdown und Abbrechen. Nach der letzten Bestätigung in der Dunkelkammer kehrt der Fokus zum Countdown zurück. Schmale Vierfachansichten haben kompakte Kopfzeilen; die Lupeneinstellung erhält auf dem Handy eine eigene Werkzeugzeile.

Während des Bestätigungs-Countdowns kann die erfasste Auswahl nicht geändert werden; Rückgängig erlaubt die Bearbeitung wieder. Ohne behaltene Fotos ist Bestätigen deaktiviert und zeigt einen Hinweis. Die gesamte Gruppe abzulehnen bleibt ein eigener Bestätigungsvorgang.

Die Auswahlseite (`/culling`, Bearbeitungsmodus) gruppiert beinahe identische Aufnahmen, sodass Sie von jeder das Beste behalten und den Rest ablehnen. Wählen Sie in jeder Gruppe die Behaltenen; das Bestätigen lehnt die anderen ab. Ein Foto, das Sie bereits behalten haben (**Behalten**), beginnt in jeder Gruppe als behalten, sodass das Bestätigen es nie ablehnt, solange Sie es nicht abwählen. Bestätigungen sind verzögert und lassen sich rückgängig machen (siehe [Rückgängig](#rückgängig)).

**Granularität** (das erste Steuerelement der Symbolleiste) legt fest, wie Fotos gruppiert werden:

- **Alle** (Standard) — Serien und Ähnlichkeitsgruppen zusammengeführt. Aufnahmen einer Belichtungsreihe oder eines Panoramas sind nie darin enthalten (siehe **Sets, die ganz behalten werden**).
- **Serien** — zeitlich dicht aufeinander aufgenommene Fotos.
- **Ähnliche** — Fotos, die unabhängig von der Zeit gleich aussehen, nach CLIP/SigLIP-Ähnlichkeit. Ein Regler legt die Strenge fest (niedriger findet auch lockerere Ähnlichkeiten). Eine Szene über `similarity_groups.max_group_size` wird bei strengerem Schwellenwert aufgeteilt statt verworfen; zeigt eine Karte weniger Fotos als ihre Gruppe enthält, steht dort „N von M Fotos angezeigt“.
- **Fast identisch** — ein zweiter Blick auf Beinahe-Duplikate, die die anderen Ansichten auslassen. Facet bewertet *Paare* von Fotos anhand dreier Signale: wie ähnlich sie aussehen (die gespeicherten Bild-Embeddings), nahezu identischer Inhalt (der Wahrnehmungs-Hash, der erneut gespeicherte oder verkleinerte Kopien erkennt) und wie nah sie zeitlich beieinander aufgenommen wurden (mit derselben Kamera). Es berücksichtigt auch bereits geprüfte Fotos und solche innerhalb eines Serienbilds, sodass eine neue Aufnahme, die einem früher behaltenen Foto ähnelt, endlich auf dieses trifft: Das früher behaltene Foto ist vorausgewählt, und die Karte sagt „eines früher behalten“. Jede Karte nennt ihre Belege („96 % ähnlich · 10 s Abstand · gleiche Kamera“). Eine Aufnahme aus einem Belichtungsreihen- oder Panorama-Satz wird nie gepaart (diese Sätze bleiben ganz), und Paare aus derselben Serie oder mit zwei schon entschiedenen Fotos fehlen; jedes Foto erscheint in einem Paar, der stärkste Treffer zuerst. Nichts davon geschieht automatisch: Es gibt hier weder Auto-Auswahl noch Sortierung oder Schwellenwert, und das Bestätigen eines Paars funktioniert wie bei einer Gruppe ähnlicher Fotos.
- **Szenen** — chronologische Aufnahmezeit-Abschnitte, jeweils mit Zeitspanne und wichtigstem narrativem Moment als Überschrift. Erfordert `viewer.features.show_scenes`.
- **Belichtungsreihen** — von [`--detect-sequences`](COMMANDS.md) gefundene Sets, Basisbelichtung zuerst, jede Aufnahme mit ihrer Korrektur gekennzeichnet (`-2 EV` … `+2 EV`).
- **Panoramen** — von [`--detect-panoramas`](COMMANDS.md) gefundene Schwenks in Aufnahmereihenfolge, mittleres Bild markiert.
- **HDR-Panoramen** — Panorama-Schwenks mit einer Belichtungsspanne über `hdr_min_span_stops`. Ein HDR-Satz vom Stativ erscheint zuerst unter **Belichtungsreihen** und wechselt (als `hdr_panorama`) hierher, sobald der Panorama-Durchlauf den Schwenk erkennt. Tut er das nie, bleibt er eine Belichtungsreihe.

**Sets, die ganz behalten werden.** Belichtungsreihen, Panoramen und HDR-Panoramen haben eigene Feeds. Ihre Aufnahmen erscheinen nie in Alle, Serien, Ähnliche oder Szenen, auch wenn das Set in derselben Serie wie andere Fotos aufgenommen wurde, und das Bestätigen einer dieser Gruppen behält oder lehnt nie eine Aufnahme eines Sets ab. Ein Foto, das in einer solchen Serie allein übrig bleibt, wechselt stattdessen zu **Ähnliche**. Jede Aufnahme beginnt als behalten, und das Bestätigen erfasst keine Vergleichspaare. Ein Doppelklick („nur dieses behalten“) bewirkt dort nichts. Diese Feeds ignorieren die `hide_*`-Schalter der Galerie und zeigen jede Aufnahme. Um flankierende Belichtungen zu verwerfen, nutzen Sie das Bracket-Trimmen des Auto-Culls (unten).

Eine Gruppe, die nach dem Entfernen bereits abgelehnter Fotos weniger als 2 Aufnahmen hat, wird aus dem Feed genommen. In **Serien** wechselt die verbleibende Aufnahme stattdessen zu **Ähnliche**, ebenso die einzige Aufnahme einer Serie im Album, das Sie sichten.

**Sortierung.** Der **Sortiermodus** (am einfachsten zuerst, am redundantesten, beste, neueste, braucht Vergleiche, **älteste zuerst**) sitzt neben der Granularität, mit einer Pfeilschaltfläche, die ihn umkehrt. „Älteste zuerst“ ordnet auch die Fotos *innerhalb* jeder Gruppe nach Aufnahmezeit, was zu Belichtungsreihen und Schwenks passt.

Granularität, Sortierung und Kategorie bleiben im `localStorage` erhalten. Nicht zutreffende Steuerelemente sind ausgeblendet (keine Sortierung oder kein Schwellenwert im Szenenmodus; keine Bereichsschaltfläche ohne manuelle Alben). Unter 1024 px Breite wird die Symbolleiste zu einer unteren Leiste, deren Steuerelemente in weitere Zeilen umbrechen, mit **Alle bestätigen** in der letzten.

**Rahmengröße.** Die Rahmen passen sich der verfügbaren Breite an. Eine Gruppe mit bis zu vier Rahmen steht in einer Zeile; eine größere Gruppe fließt in ein Raster aus Rahmen von mindestens 224 px Breite. Auf Smartphones werden die Rahmen untereinander gestapelt, einer pro Zeile. Jeder Rahmen zeigt das ganze Foto, ungeschnitten.

**Alle abgelehnten Fotos in den Papierkorb.** Diese Schaltfläche der Symbolleiste zeigt jedes für Sie sichtbare abgelehnte Foto der Bibliothek vorab an, ausgeblendete Aufnahmen eingeschlossen. Sie ignoriert Album-, Datums- und Galeriefilter. **Anwenden** schickt die Dateien in den Systempapierkorb des Facet-Rechners. Anders als **Löschen** bleiben Bibliothekszeilen und Entscheidungen erhalten, für „Mein Geschmack“. Die entsorgten Fotos werden als **Im Papierkorb** markiert und verschwinden aus Galerie und Dunkelkammer.

- Die Vorschau funktioniert wie bei [In Ordner aussortieren](#in-ordner-aussortieren): **Ablehnung aufheben** nimmt ein Foto wieder heraus, und **Als verschwunden markieren** blendet abgelehnte Fotos aus, deren Datei schon fehlt. **Alle Ablehnungen in der Galerie prüfen** öffnet die Galerie mit jedem abgelehnten Foto, Aufnahmen von Gruppen eingeschlossen.
- Erfordert Bearbeitungszugriff, `viewer.cull.allow_trash` und Papierkorb-Unterstützung.
- Auf 10.000 Fotos begrenzt. Für mehr nutzen Sie „Nur Abgelehnte anzeigen“ in der Galerie, grenzen nach Datum oder Album ein und verwenden In Ordner aussortieren → Abgelehnte in den Papierkorb in Stapeln. Schalten Sie die Gruppen-Ausblendfilter aus, um jede abgelehnte Aufnahme einzubeziehen.
- Zugehörige RAW- und Begleitdateien sind optional.
- Haben sich die aufgelösten Dateien, Optionen oder das Ziel seit der Vorschau geändert, wird Anwenden abgelehnt; zeigen Sie erneut vorab an. Die Prüfung vergleicht Dateinamen und Einstellungen, nicht Dateiinhalte, und sperrt die Dateien nicht.
- Ein Dateisystemfehler mittendrin lässt fertige Dateien im Papierkorb; der Dialog bleibt für eine neue Vorschau offen.
- In Containern hängen Papierkorb und Wiederherstellung vom Dateisystem des Servers ab.

> **Warnung:** In einer geteilten Bibliothek verwendet „Alle abgelehnten Fotos in den Papierkorb“ nur *Ihre* Ablehnungen. Es legt die geteilten Dateien auch dann in den Papierkorb, wenn ein anderer Benutzer sie behalten, favorisiert oder bewertet hat. Prüfen Sie die Vorschau.

**Eingegrenztes Aussortieren.** Grenzen Sie die Dunkelkammer mit URL-Parametern ein: `?group_by=scene` für Szenen, `?album=<id>` für ein Album, `?from=&to=` für ein Aufnahmezeit-Fenster (EXIF-Text oder ISO-Daten wie `2026-06-01`). Ein Banner zeigt den Bereich mit **Szene verlassen**. Serien, die über den Fensterrand hinausreichen, zeigen weiterhin alle ihre Aufnahmen.

**Datumsbereich.** Die Schaltfläche **Datumsbereich** (Symbol `date_range`) bietet **Letzte 7 Tage**, **Letzte 30 Tage**, **Dieses Jahr**, **Letztes Jahr**, **Eigener Bereich...** und **Alle Daten**. Daten erscheinen so, wie die Sprache des Viewers sie schreibt (Deutsch `1. Juli 2026`).

- Er lässt sich mit dem Albumbereich kombinieren. Fotos ohne Aufnahmedatum fallen aus einem datierten Bereich heraus.
- Voreinstellungen werden bei der Wahl aufgelöst, daher ist ein mit Lesezeichen versehenes „Letzte 7 Tage“ ein festes Fenster.
- Der Bereich liegt nur in der URL (`?from=2026-07-01&to=2026-07-31`), nicht im `localStorage`.
- Eine Änderung lädt den Feed neu: Eine ausstehende Bestätigung wird übernommen, unbestätigte Auswahlen und Überspringungen entfallen.

**Zeile „Mein Geschmack“.** Jede Bestätigung erfasst `source='culling'`-Vergleiche, die den persönlichen Ranker trainieren. Der Hilfedialog (Benutzermenü → Hilfe) zeigt „Mein Geschmack · N Vergleiche“ (`GET /api/ranker/status`) und listet die Tastenkürzel der Auswahl.

**Genre-Profile.** Die Auswahl **Profil** wendet eine Genre-Voreinstellung an, die Strenge, Behalte-Budget, Ähnlichkeitsschwelle und die Grenzwerte für geschlossene Augen / schlechten Ausdruck auf einmal setzt. Sport behält nur das schärfste Foto einer Serie, Hochzeiten behalten mehr Varianten mit offenen Augen, Konzerte und Wildtiere lockern die Gesichtsgrenzen. Die Wahl und der Strenge-Regler bleiben im `localStorage` erhalten. Das manuelle Ändern eines Reglers zeigt „Benutzerdefiniert“. Die Voreinstellungen stehen in [`cull_profiles`](CONFIGURATION.md#genre-spezifische-aussortier-profile) (`GET /api/culling/profiles`).

### Auto-Cull

Vorhandene Bewertungen, Favoriten sowie Behalten- und Ablehnen-Entscheidungen bleiben standardmäßig erhalten. API- und MCP-Clients können `decision_policy` auf `replace` setzen, um sie neu zu beurteilen.

**Auto-Cull** in der Symbolleiste sortiert einen ganzen Bereich in einem Durchgang aus.

1. Wählen Sie den Bereich: alle Gruppen oder nur Serien / Ähnliche / Szenen, optional ein Album oder Datumsfenster.
2. Legen Sie die **Strenge** fest (höher behält weniger pro Gruppe).
3. Zeigen Sie vorab an. Jede Gruppe behält ihr bestes Foto plus alles innerhalb der Strenge-Marge (mindestens ein Minimum pro Gruppe) und lehnt den Rest ab.
4. Bestätigen. Ablehnungen werden erfasst, behaltene Fotos als **Behalten** markiert, und „Mein Geschmack“ lernt daraus.

- Die Vorschau ist ein **Trockenlauf**: Es wird nichts geschrieben.
- Ein optionales Album **Highlights** sammelt das beste Foto jeder Gruppe mit mindestens `auto_cull.highlights_min`.
- Ein Abzeichen „besseres Foto in dieser Gruppe“ kennzeichnet Gruppen, in denen Auto-Cull eine andere Aufnahme behielte als das aktuelle Leitbild.
- Ist ein Keeper-Ranking-Head trainiert und besteht seine Genauigkeitsschwelle, wählt er das Behaltene (`keeper_prob`). Sonst wählt die übliche Heuristik.
- Die Schaltfläche ist in den Granularitäten ausgeblendet, die Sets ganz behalten. In einem gemischten Bereich werden Belichtungsreihen zuerst entschieden.
- Konfigurieren Sie mit dem Block [`auto_cull`](CONFIGURATION.md#auto-cull) (`POST /api/culling/auto`). Im Terminal führen Sie es mit `python facet.py --auto-cull` aus — siehe [Culling](COMMANDS.md#culling).

**Das Trimmen redundanter Belichtungsreihen** (`trim_brackets`, standardmäßig aus) ist der einzige Weg, wie Auto-Cull je ein Set verkleinert. Beschneidet die Basisbelichtung einer Reihe weder Schatten noch Lichter, bringen die flankierenden Aufnahmen nichts, daher wird nur die Basisaufnahme behalten. Sets, deren Basis-Beschnitt nie gemessen wurde, bleiben unberührt.

### Plan-Modus des Assistenten

Zeigt ein über [KI-Agenten (MCP)](AGENTS.md) verbundener Assistent einen Auto-Cull vorab an (`auto_cull` oder `ui_show_culling_plan`), lädt Ihr offener Tab diesen Plan auf `/culling`. Es ist die normale Dunkelkammer (Lupe `Z`, Vergleich 2-fach / 4-fach, Peaking), wobei die Behaltenen des Plans vorausgewählt sind.

- Ein Banner lautet **Assistenten-Plan · x/y bestätigt · Beenden**.
- Jede Gruppe hat einen Chip wie **#3 · Grund · Vorschlag: 2 behalten / 1 ablehnen**. Ein blauer Chip in der Kopfzeile ist die Notiz des Assistenten zur Gruppe.
- Ein Punkt auf einer Aufnahme bedeutet, dass Sie sie gegenüber dem Plan geändert haben.
- Ein gestricheltes Abzeichen **Assistent: behalten** / **Assistent: ablehnen** ist der Vorschlag des Assistenten, mit seinem Grund im Tooltip. Klicken Sie darauf (oder Enter/Leertaste), um ihn anzuwenden; Sie bestätigen die Gruppe weiterhin.
- Bestätigen Sie wie gewohnt Gruppe für Gruppe, mit Countdown und **Rückgängig**. Bestätigungen im Plan-Modus fügen nie einem Highlights-Album etwas hinzu.
- Eine bestätigte Serien- oder Ähnlichkeitsgruppe verlässt den Plan. Eine bestätigte Szenengruppe wird nicht erfasst, daher kann die nächste Vorschau sie erneut vorschlagen.
- Das Bestätigen einer Serie lehnt nur die gezeigten Mitglieder ab; Mitglieder außerhalb des Album- oder Datumsfensters bleiben unberührt.
- Sortierung und Schwellenwert sind gesperrt. Das Bewegen des Strenge-Reglers oder eine Änderung des **Datumsbereichs** plant neu; Ihre Änderungen und bestätigten Gruppen bleiben erhalten. **Alle Daten** kann die Plan-Obergrenze erreichen (`plan_truncated`).
- **Beenden** oder eine Änderung von Gruppierung, Bereich oder Sortierung verlässt den Plan-Modus. Verlassen Sie `/culling` und kehren zurück, wird er wiederhergestellt; Neuladen verwirft ihn.
- Hat sich die Bibliothek seit der Vorschau geändert, weist ein Hinweis darauf hin, dass der Plan veraltet ist. Übergroße Gruppen werden ausgelassen und in einem Hinweis gezählt.

Der Assistent liest Ihren Fortschritt mit `ui_get_context` (`culling`: bestätigte, ausstehende und geänderte Gruppen) und wendet aus dem Tab selbst nichts an. Siehe [Plan-Modus auf `/culling`](AGENTS.md#ergebnisse-erscheinen-in-ihrem-tab).

### Vollbild

Drücken Sie **`F`** (oder den Umschalter in der Kopfzeile), um im Vollbild ohne App-Oberfläche zu sichten. Mit `F` oder `Esc` verlassen Sie es.

Drücken Sie **`S`** (oder die Stapel-Schaltfläche der Kopfzeile), um die geöffnete Gruppe mit der fokussierten Aufnahme als Titelbild zu stapeln. Entscheidungen bleiben unberührt, und Rückgängig wird angeboten. Nicht angeboten für Gruppen mit Belichtungsreihen- oder Panoramabildern oder mit einem Foto, das bereits in einem Stapel liegt.

### Lupe / Z-Tasten-Zoom

Drücken Sie **`Z`** in der Einzelansicht, um eine Lupe umzuschalten (Einpassen ↔ 2×; Mausrad oder `+`/`-` bis 800 %). Ist über die Einpassung hinaus gezoomt, lädt das Fenster das `/image` in voller Auflösung, sodass Sie die Schärfe an echten Pixeln beurteilen. Vorschaubilder haben 640px, und die Einpassungsansicht ist ein Rendering mit bis zu 1920px; die Lupe geht darüber hinaus.

- Auf dem Kontaktstreifen der Szenen schaltet `Z` eine Hover-Lupe mit Zoom-Regler um.
- Fenster zeigen zuerst das gespeicherte Vorschaubild und wechseln dann zum scharfen Rendering. Die nächste und vorherige Aufnahme werden vorab geladen (außer bei aktivem Datensparmodus).
- Ein Rendering, das nicht innerhalb von 5 s starten kann, wird für 60 Sekunden durch das Vorschaubild ersetzt.

**Hover-Lupe der Dunkelkammer.** Eine runde Lupe folgt dem Cursor über dem Hauptbild, jedem Vergleichsfenster und den Gesichts-Nahaufnahmen und zeigt Pixel in voller Auflösung. Ein Umschalter in der Symbolleiste schaltet sie ein oder aus (standardmäßig an, pro Browser gespeichert). Sie pausiert, solange das Bild über die Einpassung hinaus gezoomt ist, funktioniert im Vollbild und folgt `←`/`→`.

### Abzeichen pro Gesicht

In der Lightbox der Auswahl trägt jedes Gesicht eigene Abzeichen: Augen offen/geschlossen, schlechter Ausdruck und Erkennungskonfidenz. So sehen Sie, welches Gesicht auf einem Gruppenfoto geschlossene Augen hat. Pro Gruppe abgerufen mit `POST /api/culling-group/faces`.

**Gesichtspanel.** Gesichtsausschnitte sind je nach Augen-offen- und Lächel-Wert grün / orange / rot gefärbt.

- Die Regler **Augen** und **Lächeln** stimmen ab, was als Blinzeln oder schwacher Ausdruck zählt. Sie beginnen bei `face_detection.eyes_closed_max` und `face_detection.poor_expression_min` (beide standardmäßig `4.0`).
- **Größe** (64–256 px, Schritte von 16, Standard `112px`) ändert die Ausschnittgröße. Reglerwerte werden pro Browser gespeichert.
- Nach der Bedienung eines Reglers mit der Maus gehen die Pfeiltasten zurück zur Dunkelkammer (`←`/`→` Aufnahme, `↑`/`↓` behalten/ablehnen). Mit Tab gelangen Sie auf einen Regler, um ihn per Tastatur anzupassen.

**Motiv-Nahaufnahmestreifen (Gruppen ohne Gesichter).** Für Gruppen ohne nennenswerte Gesichter (Wildtiere, Makro, Produkte) zeigt die Dunkelkammer das Hauptmotiv jeder Aufnahme nebeneinander, aus dem BiRefNet-Motivrahmen ausgeschnitten. Jeder Ausschnitt hat ein Schärfe-Abzeichen (10 = schärfste der Gruppe) und einen grünen / bernsteinfarbenen / roten Ring. Ein Klick auf einen Ausschnitt springt zu diesem Foto. Es läuft kein Modell (`POST /api/culling-group/subjects`). Führen Sie bei einer bestehenden Bibliothek zuerst `python facet.py --recompute-saliency` (GPU) aus; bis dahin erscheint der Streifen nicht.

**Schlüsselmotiv (Zoomziel + Schlüsselperson).** Das Zoomen (**`Z`**, Doppelklick oder der erste Mausradschritt) landet auf dem Schlüsselmotiv der Aufnahme statt in der Mitte: ihr bestes Gesicht, oder der Motivrahmen, falls es keines gibt. Sobald Sie eine Aufnahme selbst schwenken oder zoomen, richtet Facet sie nicht mehr neu aus. Eine benannte Person, die gewinnt, erhält im Gesichtsstreifen eine bernsteinfarbene Namenspille. Benannte Personen im Mittelgrund schlagen größere Fremde; ein winziges Hintergrundgesicht gewinnt nicht. Es wird nichts gespeichert. Rahmen sind Bruchteile des ganzen Bildes (`normalized_frame_xyxy`). Endpunkte: `POST /api/photos/key_subjects`, `GET /api/photo/key_subject`.

**Synchronisierter Vergleich (2-fach / 4-fach).** Die Schaltflächen Einzeln / Vergleich 2 / Vergleich 4 der Kopfzeile wechseln die Ansichten. Im Vergleichsmodus teilen alle Fenster ein Schwenken/Zoomen, sodass Sie denselben Ausschnitt vergleichen. Ein Doppelklick schaltet Einpassen ↔ Zoom um. Beim Einpassen zeigt jedes Fenster `/thumbnail?size=1920`; gezoomt lädt es das `/image` in voller Auflösung. Das Pinch-Zoomen per Touch ist noch nicht angebunden; nutzen Sie das Mausrad.

**Wischen zum Behalten oder Ablehnen (Touch).** Ziehen Sie auf einem Touch-Gerät die Aufnahme nach rechts zum Behalten oder nach links zum Ablehnen. Sie neigt sich und färbt sich grün (BEHALTEN) oder rot (ABLEHNEN).

- Über 35 % der Breite (mindestens 48px) hinaus erfasst das Loslassen dieselbe Entscheidung wie `↑` / `↓` und geht zur nächsten Aufnahme. Davor federt sie zurück.
- Ein vertikales Ziehen wird ignoriert.
- Jedes Wischen zeigt **Rückgängig**, das die Entscheidung wiederherstellt und zu dieser Aufnahme zurückkehrt.
- Nur in der Einzelansicht, bei Einpassungsskala, mit Finger oder Stift. Ein einzeiliger Hinweis erscheint, bis er geschlossen wird.

**Vorschau des bearbeiteten Looks.** In der Einzelansicht listet das **Paletten**-Menü „Original“ plus jeden konfigurierten darktable-Stil, sodass Sie am entwickelten Look aussortieren können.

- Facet rendert das Original über darktable-cli (`--style`, begrenzt auf `preview_max_edge`). Bei einem Fehler kehrt es zu Original zurück.
- Der Stil bleibt für die aktuelle Gruppe und wird zurückgesetzt, wenn Sie die Dunkelkammer erneut öffnen.
- Nur sichtbar, wenn ein Stil konfiguriert ist **und** darktable-cli gefunden wird. Stile müssen in der darktable-Konfiguration des Benutzers existieren, der den Viewer ausführt.
- Renderings werden auf der Platte zwischengespeichert.
- Endpunkt: `GET /api/photo/cull_preview?path=&style=` (Edition). Konfigurieren über [`raw_processor.darktable.cull_styles`](CONFIGURATION.md#raw-dekodierung).

## Szenen-Ansicht

Eine **schreibgeschützte** Ansicht der Bibliothek als chronologische Szenen, in Erzählreihenfolge mit Datums-/Moment-Überschriften und einer Hover-Lupe. Offen für **alle authentifizierten Benutzer**.

- Eine neue Szene beginnt, wenn mehr als `scenes.gap_minutes` zwischen Aufnahmen liegen (bei spärlichen Shootings erweitert). Sehr lange Abschnitte werden geteilt.
- Öffnen Sie **Szenen** in der Hauptnavigation für die ganze Bibliothek oder die Aktion **Szenen dieses Albums anzeigen** im Albumraster; eine Auswahl wechselt zwischen Alben. Der Navigationseintrag folgt `viewer.features.show_scenes`.
- Die Browser-Schaltflächen „Zurück“ und „Vor“ stellen das ausgewählte Album wieder her. Kann die erste Seite nicht geladen werden, laden Sie sie mit **Erneut versuchen** noch einmal, ohne das Album zu wechseln.
- Jede Szene hat eine nur für Edition verfügbare Schaltfläche **Diese Szene aussortieren**, die [Auswahl](#auswahl) für diese Szene öffnet (`/culling?group_by=scene&album=&from=&to=`). Sind alle Gruppen der Szene bestätigt, wechselt die Auswahl zur nächsten Szene dieser Liste und nennt sie; nach der letzten kehrt sie hierher zurück. Schlägt eine Bestätigung fehl, bleibt sie auf der Szene.
- Sind narrative Momente berechnet, trägt jede Szene den Titel ihres wichtigsten Moments, und `scenes.split_on_moment_change` kann einen Abschnitt teilen, wo der Moment wechselt.
- Szenen kleiner als `scenes.min_size` werden ausgelassen; es werden höchstens `scenes.max_photos` Fotos geladen.

Gesteuert über `viewer.features.show_scenes` (Standard: `true`). Siehe [Konfiguration — Szenen](CONFIGURATION.md#scenes) für `gap_minutes`, `min_size`, `max_photos`, `max_scene_size`, `adaptive` und `adaptive_k`.

## Narrative Momente

Facet kennzeichnet jedes Foto mit der Aktivität, die es zeigt. Das **allgemeine** Standardvokabular: Feier, Essen, Strand, Wasseraktivität, Berge, Natur & Wildtiere, Stadtansicht, Reisesehenswürdigkeit, Konzert, Sport, Gruppentreffen, Porträt, Kinder, Haustiere, Nachtleben, Zeremonie, Landschaft, Schnee & Winter, Wohnen drinnen, Straße & Fahrzeug oder `other`. Ein `wedding`-Vokabular steht als optionales Genre bereit.

- Es läuft lokal, ohne zusätzlichen Modelldurchlauf: Die KI-Bildunterschrift jedes Fotos wird mit den Text-Prompts jedes Moments abgeglichen (das Bild-Embedding dient, wenn es keine Bildunterschrift gibt). Eine zeitliche Glättung behebt vereinzelte Fehllesungen.
- Ein optionaler VLM-Tiebreaker (12gb/16gb/24gb) prüft Frames mit niedriger Konfidenz erneut.
- Er **läuft automatisch am Ende jedes Scans**. Der erste Durchlauf über eine bestehende Bibliothek kodiert jede Bildunterschrift (GPU empfohlen). Alles neu kennzeichnen mit `python facet.py --recompute-moments`.
- Momente erscheinen als Szenentitel und als Galeriefilter (`GET /api/photos?narrative_moment=beach`, Optionen aus `GET /api/filter_options/narrative_moments`).
- Das Vokabular ist konfigurierbar — siehe [Konfiguration — Narrative Momente](CONFIGURATION.md#narrative-moments).

**Moment-Konfidenz.** Jedes Label hat eine Konfidenz (`narrative_moment_confidence`). Labels unter `viewer.moment_confidence_min` (Standard `0` = nie abdunkeln) erscheinen abgedunkelt mit „(unsicher)“ in den Kopfzeilen von Szenen und Auswahl und im Tooltip. Die Konfidenz ist auch eine Sortierung (**Moment-Konfidenz**, unter Inhalt) und ein 0–1-Bereichsfilter (`min_moment_confidence` / `max_moment_confidence`, Abschnitt **Momente** der Seitenleiste).

## Müll aufräumen

Eine schnelle Prüfwarteschlange für Screenshots, gescannte Dokumente, Belege, Memes und Folien. Führen Sie `python facet.py --detect-junk` aus (es läuft auch nach jedem Scan), um `junk_kind` zu füllen. Gibt es nichts zu prüfen, nennt die Seite, was die Warteschlange sammelt, und gibt diesen Befehl an, um die ganze Bibliothek jetzt zu prüfen. Siehe [Konfiguration — Müll aufräumen](CONFIGURATION.md#junk-sweep).

Öffnen Sie **Müll aufräumen** in der Navigation (`/junk`, nur Edition):

- **Typmenü** — „Alle Typen“ und die verbleibenden Kandidaten je Typ (`GET /api/filter_options/junk_kinds`), ohne die für diesen Benutzer abgelehnten Fotos.

Seitentitel, Alle ablehnen und Lupenvergrößerung sind sichtbar. Ein Fehler meldet die nicht gespeicherte Entscheidung; danach oder nach Wiederholen kehrt der Fokus zur Warteschlange zurück.

- **Kandidatenanzahl** — zählt herunter, während Sie entscheiden.
- **Behalten** — nimmt das Foto **endgültig** aus der Warteschlange (`not_junk`); spätere `--detect-junk`-Läufe überspringen es.
- **Ablehnen** — markiert das Foto als abgelehnt (nichts wird gelöscht).
- **Alle angezeigten ablehnen** — lehnt nach Bestätigung jeden geladenen Kandidaten ab.
- **Lupe** — drücken Sie **`Z`** (oder den Umschalter der Symbolleiste), um feinen Text zu vergrößern.

Behalten und Ablehnen bleiben als beschriftete, berührungsgerechte Schaltflächen sichtbar. Ladefehler zeigen Erneut versuchen statt einer leeren Warteschlange. Mehr laden wiederholt die fehlgeschlagene Seite und berücksichtigt bereits entschiedene Kandidaten. Während Alle angezeigten ablehnen sind widersprüchliche Entscheidungen gesperrt. Kontowechsel oder Verlassen der Seite stoppt spätere Schreibblöcke; ein bereits vom Server angenommener Block wird nicht rückgängig gemacht.

Müll-Fotos bleiben in der normalen Galerie sichtbar. Filtern Sie sie mit `?junk_kind=<kind>` oder `?junk_kind=any` (schließt `not_junk` aus).

Gesteuert über `viewer.features.show_junk_sweep` (Standard: `true`).

## Paarweiser Vergleichsmodus

Ordnen Sie Fotos, indem Sie jeweils zwei beurteilen; die Stimmen fließen in die Gewichtsabstimmung ein. Öffnen Sie `/compare` (Schaltfläche Vergleichen in der Kopfzeile). Erfordert ein nicht leeres `edition_password` (Einzelbenutzer) oder die Rolle `admin`/`superadmin` (Mehrbenutzer). Die Seite öffnet sich auf dem Tab **Gewichte**.

### Tab „A/B-Vergleich“

Wählen Sie einen Gewinner, markieren Sie ein Unentschieden oder überspringen Sie. Ein Fortschrittsbalken zählt bis 50 Stimmen, mit Summen für A gewinnt/B gewinnt/Unentschieden. Ein Kategoriefilter begrenzt die Sitzung; eine Strategie-Auswahl wählt die Paare:

| Strategie | Beschreibung |
|----------|-------------|
| `learning` | Standard. Zuerst vielfältige Paare, dann Paare, bei denen der persönliche Ranker am stärksten abweicht (am aufschlussreichsten) |
| `uncertainty` | Fotos mit ähnlichen Wertungen (am aufschlussreichsten) |
| `boundary` | Wertungsbereich 6–8 (mehrdeutige Zone) |
| `active` | Fotos mit den wenigsten Vergleichen (stellt Abdeckung sicher) |
| `random` | Zufällige Paare (Basislinie) |

**Tastenkürzel:**

| Taste | Aktion |
|-----|--------|
| `←` | Linkes Foto gewinnt |
| `→` | Rechtes Foto gewinnt |
| `T` | Unentschieden |
| `S` | Paar überspringen |
| `Escape` | Dialog zur Kategorieüberschreibung schließen |

### Tab „Gewichtsvorschläge“

Vergleicht die aus Ihren Stimmen gelernten Gewichte mit den aktuellen, mit Modellgenauigkeit vorher/nachher und den Top-10-Fotos jetzt vs. nach der Neuberechnung.

- **Anwenden** schreibt die vorgeschlagenen Gewichte; **Neu berechnen** bewertet die Kategorie neu (beides im Bearbeitungsmodus).
- **Anwenden** erscheint nur, wenn der Vorschlag die aktuellen Gewichte bei zurückgehaltenen Vergleichen schlägt (`suggest_changes`, derselbe Test wie `--optimize-weights`, siehe [COMMANDS.md](COMMANDS.md)).
- Anders als `--optimize-weights` zentriert **Anwenden** den Bonus der Kategorie nicht neu, sodass sich ihre mittlere Wertung verschieben kann.

### Tab „Gewichte“

Ein Regler pro Metrik für die gewählte Kategorie, mit Live-Vorschau der Wertung. **Speichern** schreibt `scoring_config.json` (mit Sicherung); **Wertungen neu berechnen** wendet es an; **Zurücksetzen** lädt die gespeicherten Gewichte neu.

### Tab „Snapshots“

Speichern Sie die aktuellen Gewichte als benannten Snapshot und stellen Sie einen früheren wieder her. Ein Snapshot stellt auch den Bonus der Kategorie wieder her (`modifiers.bonus`). Snapshots von vor 1.21, von `calibrate.py` oder für `others` tragen keinen Bonus und lassen ihn unverändert.

### Kategoriepriorität & Bewertungskontexte

Kategorien werden in aufsteigender `priority`-Reihenfolge geprüft; die erste Übereinstimmung gewinnt. Siehe [Filterauswertung](SCORING.md#so-funktioniert-die-bewertung) und [Bewertungskontexte](CONFIGURATION.md#bewertungskontexte). Zwei Werkzeuge nur für Edition ändern dies, ohne `scoring_config.json` zu bearbeiten:

- **Globale Priorität** — die Basis-Auswertungsreihenfolge umordnen.
- **Bewertungskontexte** — Voreinstellungen (`default`, `action_stage`, `party_event`, `portrait_session`, `wildlife`, `landscape`, `motorsport`), die einige Kategorien vorziehen und andere ausschließen, ohne die globale Reihenfolge zu ändern. Bearbeiten Sie jede Voreinstellung außer `default` im Tab **Bewertungskontext**: Ziehen Sie die vorgezogenen Kategorien (oder verschieben Sie sie nach oben/unten), schalten Sie Ausschlüsse um, speichern Sie. Eine in beiden aufgeführte Kategorie gilt als ausgeschlossen. `label_key` und `suggest_from_moments` sind hier nicht bearbeitbar. Weisen Sie einen Kontext pro Album (siehe [Bewertungskontext](#bewertungskontext)) oder pro Foto (unten) zu.

Keines von beiden bewertet Fotos von selbst neu. Führen Sie danach eine Neuberechnung aus (`POST /api/scan/recompute`) und beobachten Sie `GET /api/scan/recompute_status`. Beim Verlassen der Ansicht werden die Fortschrittsabfragen beendet, nicht die Neuberechnung auf dem Server. Ein bereits laufender Scan oder eine Neuberechnung aus einem Terminal blockiert einen neuen aus dem Viewer. Bei aktivem `normalization.per_category` konvergiert eine Neuberechnung womöglich nicht vollständig — siehe [Normalisierung](CONFIGURATION.md#normalization) und [Die globale Priorität umordnen](CONFIGURATION.md#die-globale-priorität-neu-ordnen).

**Kategoriekollisionen** (`GET /api/stats/categories/overlap`) zeigt, welche Kategorie höherer Priorität die Fotos einer Kategorie an sich zieht. Pro Kategorie listet es **Zugewiesen**, **Passt zu Filtern** (bei alleiniger Auswertung) und **Von höherer Priorität erfasst** (`matched - assigned`, mindestens 0). **Häufigste kollidierende Paare** ordnet Kategorien nach gemeinsamen Fotos. Der Auffangwert `default` bleibt außen vor, da er alles trifft.

### Kategorieüberschreibung

Weisen Sie die Kategorie eines Fotos in der Vergleichsansicht neu zu: Bearbeiten Sie das Kategorieabzeichen, wählen Sie eine Kategorie, führen Sie „Filterkonflikte analysieren“ aus, um zu sehen, welche Filter sie ausschließen, und wenden Sie dann an. Die Überschreibung ist dauerhaft: Sie übersteht Neuberechnungen, bis Sie sie löschen (`POST /api/comparison/override_category`, `POST /api/comparison/clear_category_override`).

Die Foto-Lightbox hat dieselben Aktionen unter **Bewertungskategorie festlegen…** / **Überschreibung löschen** (nur Edition). Der Pfeil im Kategorie-Chip öffnet **warum ist das keine andere Kategorie?**: Wählen Sie eine Kategorie, und es listet die Filter, die das Foto ausschließen, und was jeder bräuchte, z. B. *„shutter_speed_max von 0.02 auf 0.033 anheben“*. Das zeigt, wann eine Kategorie für ein Foto unerreichbar ist, was ein Umordnen nicht beheben kann (`POST /api/comparison/suggest_filters`).

## EXIF-Statistiken

Die Statistikseite (`/stats`) hat 5 Tabs. Die Übersicht zeigt die Anzahl der Fotos, Personen und Gesichter sowie die durchschnittliche Bewertung; die Filter sind auch auf Mobilgeräten verfügbar. Die Auswahl für **Kategorie** und **Datumsbereich** filtert jedes Diagramm. Ist in der Galerie ein [Ordner](#ordnerfilter) geöffnet, umfasst jedes Diagramm nur diesen Ordner. Im Mehrbenutzermodus sieht jeder Benutzer Statistiken für seine eigenen sichtbaren Fotos.

### Tabs

| Tab | Beschreibung |
|-----|-------------|
| **Ausrüstung** | Kameragehäuse, Objektive und Kombinationen (jeweils die Top 20) |
| **Aufnahmeeinstellungen** | Verteilungen von ISO, Blende, Brennweite und Verschlusszeit |
| **Zeitleiste** | Fotos im Zeitverlauf |
| **Kategorien** | Kategorieanalysen, Gewichtsverwaltung und Wertungskorrelationen |
| **Korrelationen** | Eigene X/Y-Metrikkorrelationsdiagramme mit Gruppierung. Der Tab öffnet mit den Bewertungen nach Jahr, und vorgeschlagene Diagramme (Rauschen nach ISO je Kamera, Bewertung nach Kategorie, Bewertung nach Brennweite) füllen das Formular und zeichnen mit einem Klick. Solange Sie das Formular nicht ändern, zeichnet eine Filteränderung das Diagramm neu; nach einer Änderung übernimmt das die Aktualisieren-Schaltfläche **Korrelationen laden** |

Wenn Sie in **Korrelationen** eine Abfrageoption ändern, wird das vorherige Ergebnis gelöscht; drücken Sie **Korrelationen laden**, um die neue Auswahl abzurufen, bevor Sie CSV exportieren. Diagramm und CSV beschreiben dieselbe geladene Auswahl. Ein Wechsel von Diagrammstil oder Theme behält diese Auswahl.

### Tab „Kategorien“

Vier Untertabs:

| Untertab | Beschreibung |
|---------|-------------|
| **Aufschlüsselung** | Fotozahlen pro Kategorie, Durchschnittswertungen, Histogramme der Wertungsverteilung |
| **Gewichte** | Radardiagramm-Vergleich (bis zu 5 Kategorien), Gewichts-Heatmap und Gewichtseditor (Bearbeitungsmodus) |
| **Korrelationen** | Pearson-Korrelations-Heatmap, die zeigt, wie jede Dimension den Gesamtwert beeinflusst, mit Detailansicht per Klick |
| **Überlappung** | Filterüberlappungsanalyse, die zeigt, welche Kategorien passende Fotos teilen |

Jedes Diagramm hat eine Schaltfläche `?`, die erklärt, wie es zu lesen ist; ein Umschalter in der Untertab-Leiste zeigt alle Erklärungen.

### Gewichtseditor (Bearbeitungsmodus)

Im Untertab Gewichte, bei aktivem Bearbeitungsmodus:

1. Eine Kategorie aus der Auswahlliste wählen
2. Die Gewichtsregler anpassen (einer pro Metrik, Summe sollte 100 % ergeben)
3. Mit „Auf 100 normalisieren“ automatisch ausgleichen
4. Den Abschnitt Modifikatoren aufklappen, um Boni/Abzüge anzupassen
5. Die **Vorschau der Wertungsverteilung** zeigt ein Live-Histogramm vorher/nachher
6. Auf **Speichern** klicken, um `scoring_config.json` zu aktualisieren (legt eine Sicherung mit Zeitstempel an)
7. Auf **Wertungen neu berechnen** klicken (erscheint nach dem Speichern), um die Gewichte auf diese Kategorie anzuwenden

## Tastenkürzel (Galerie)

Einzeltasten-Kürzel sind inaktiv, solange der Fokus in einem Textfeld, Menü oder einer Liste liegt.

| Taste | Aktion |
|-----|--------|
| `←` `→` `↑` `↓` | Die Markierung des aktuellen Fotos zwischen Fotokarten bewegen (Rasterspalten und Mosaikzeilen) |
| `Shift` + `←` `→` `↑` `↓` | Die Auswahl bis zum erreichten Foto erweitern oder verkleinern; vorher ausgewählte Fotos bleiben ausgewählt |
| `PageUp` / `PageDown` | Um einen Bildschirm voll Fotos nach oben oder unten gehen, in derselben Spalte; mit `Shift` die Auswahl erweitern |
| `Enter` | Das fokussierte Foto öffnen |
| `Space` | Das fokussierte Foto auswählen / abwählen |
| `Ctrl+A` / `Cmd+A` | Alle auswählen — bei leerer Auswahl die ganze gefilterte Ansicht, sonst die geladenen Fotos |
| `Escape` | Auswahl aufheben (im Seitenleistenmodus auch das gehaltene Foto freigeben) |
| `Click` | Foto öffnen (im Auswahlmodus Auswahl umschalten) |
| `Shift+Click` | Fotos zwischen zuletzt ausgewähltem und angeklicktem als Bereich auswählen (im Auswahlmodus) |
| `Shift+F10` / `Menu` | Das Kontextmenü der fokussierten Fotokarte öffnen (Rechtsklick tut dasselbe) |
| `1`–`5` | Das fokussierte Foto mit 1–5 Sternen bewerten (Bearbeitungsmodus) |
| `K` | Das fokussierte Foto behalten (Bearbeitungsmodus) |
| `F` | Das fokussierte Foto favorisieren / Favorit aufheben (Bearbeitungsmodus) |
| `X` oder `0` | Das fokussierte Foto ablehnen / Ablehnung aufheben (Bearbeitungsmodus). Auf einer Karte in einer Auswahl von zwei oder mehr Fotos wird stattdessen die ganze Auswahl abgelehnt, mit [Rückgängig](#rückgängig), wenn alle Fotos geladen sind und es höchstens 500 sind |
| `/` | Die Sammlungssuche fokussieren; auf schmalen Bildschirmen zuerst einblenden |
| `S` | Den Stapel-Editor für die ausdrückliche Auswahl öffnen (Bearbeitungsmodus; umbelegbar, kann unbelegt bleiben) |
| `Strg+Umschalt+S` / `Cmd+Umschalt+S` | Die ausdrückliche, ungestapelte Auswahl sofort in Auswahlreihenfolge stapeln, das erste Foto als Titelbild (Bearbeitungsmodus; vorhandene Stapelmitglieder öffnen den Editor) |
| `A` | Die Auswahl, oder ohne Auswahl das fokussierte Foto, zu einem Album hinzufügen: zum Finden tippen, `Enter` fügt hinzu (Bearbeitungsmodus) |
| `L` | Die manuellen Tags der Auswahl, oder ohne Auswahl des fokussierten Fotos, bearbeiten (Bearbeitungsmodus) |
| `Strg+Z` / `Cmd+Z` | Macht die letzte Änderung rückgängig: löst die [Rückgängig](#rückgängig)-Snackbar aus, solange sie angezeigt wird, oder bricht eine Aussortier-Entscheidung im Countdown ab, sofern danach keine Fotos bewertet, markiert oder gestapelt wurden; sonst wird die neueste Änderung im [Änderungsverlauf](#änderungsverlauf) rückgängig gemacht, nie ersatzweise eine ältere, außer wenn kein Foto davon übrig ist (jede Seite; der Verlauf nur im Bearbeitungsmodus; nicht in Textfeldern oder Dialogen) |
| `Strg+Umschalt+Z` / `Cmd+Umschalt+Z` | Stellt die zuletzt aus dem [Änderungsverlauf](#änderungsverlauf) rückgängig gemachte Änderung wieder her (jede Seite, Bearbeitungsmodus; nicht in Textfeldern oder Dialogen) |
| `B` | Die Filter-Seitenleiste ein-/ausblenden |
| `V` | Zwischen Raster, Mosaik und Liste wechseln |
| `I` | Den Bereich mit den Fotodetails ein-/ausblenden, wenn das Fenster breit genug ist |
| `T` | Ändern, wo die Fotodetails erscheinen: Hover, Klick, Seitenleiste, aus |
| `H` | Ein Foto pro Serie zeigen, oder alle Aufnahmen |
| `Shift+H` | Ausgeblendete Blinzler, Serien, Duplikate, Belichtungsreihen und Panoramen zeigen, oder wieder ausblenden |
| `Strg+K` / `Cmd+K` | Aktionen und Seiten suchen (auf jeder Seite mit dem Hauptmenü) |
| `G`, dann `G` `P` `A` `M` `C` `S` | Zur Galerie, zu den Personen, den Alben, der Karte, der Auswahl oder den Statistiken gehen (auf jeder Seite mit dem Hauptmenü; den zweiten Buchstaben innerhalb von 1,5 Sekunden drücken) |
| `?` | Die Tastenkürzel-Referenz anzeigen (auf jeder Seite, auch in geteilten Alben; außerdem unter Benutzermenü → Hilfe) |

**Nach dem Speichern weiter** ist in den Ansichtsoptionen standardmäßig ausgeschaltet. Aktivieren Sie es, um nach einer erfolgreich gespeicherten Bewertung, Behalten- oder Ablehnen-Tastenkombination zum nächsten Foto zu wechseln. Die Einstellung gilt für die aktuelle Sitzung; ein Wechsel von Foto, Sammlung oder Konto während des Speicherns verhindert das automatische Weiterspringen.

**Tasten umbelegen.** Benutzermenü → **Tastenkürzel anpassen** listet die Aktionen nach Gruppen. Klicken Sie eine Aktion an und drücken Sie eine neue Taste (`Esc` oder `Tab` bricht ab). Ziffern, `Space` und `?` sind reserviert, und eine Taste, die eine andere Aktion auf derselben Seite schon belegt, wird abgelehnt. `G` gilt auf jeder Seite und kann nicht zu `R`, `S`, `T`, `X` oder `Z` werden: Die Vergleichsseite und die Auswahlseite benutzen diese Tasten. Eine Aktion mit `Shift` behält es: Nur ihr Buchstabe ändert sich. Benannte Tasten, Kombinationen mit `Strg` / `Cmd` und die Buchstaben nach `G` sind fest. Bringt ein Update eine Aktion mit, deren Taste Sie schon verwenden, bleibt Ihre Wahl und die neue Aktion beginnt als *Nicht zugewiesen*. **Alle zurücksetzen** stellt die Standardwerte wieder her. Die Belegung wird pro Browser gespeichert (`localStorage`). Tooltips, die Aktionssuche und die Referenz unter `?` zeigen immer die geltenden Tasten.

**Aktionen und Seiten suchen.** `Strg+K` (`Cmd+K` auf dem Mac) öffnet eine Liste dessen, was Sie gerade tun können: die Aktionen der geöffneten Seite, die für die ausgewählten Fotos und die Seiten des Menüs, jeweils mit ihrer Taste. Tippen Sie ein oder mehrere Wörter, wählen Sie mit `↑` `↓` und drücken Sie `Enter`. Was gerade nicht möglich ist, fehlt in der Liste; im Nur-Lese-Modus steht dort also nichts, was Fotos ändert.

**Geteilte Alben, Dunkelkammer und Diashows.** Ein geteiltes Album hat kein Hauptmenü: `Strg+K` und `G` bewirken dort nichts, und die Referenz unter `?` listet nur die Tasten, die funktionieren. Die Dunkelkammer der Aussortierung und eine Diashow haben eigene Tasten; `Strg+K`, `G` mit einem Buchstaben und `?` funktionieren dort daher nicht: In der Dunkelkammer zeigt `G` das Kompositionsraster und `S` stapelt die Gruppe. Die Referenz unter `?` listet diese Tasten unter *Dunkelkammer* und *Diashow*.

**Aktuelles Foto.** Das Foto, auf das die Tasten für Bewertung, Favorit und Ablehnung wirken, hat eine 4px-Kontur; andere Karten behalten ihre normale Helligkeit. Nichts ist markiert, bis Sie sich auf ein Foto bewegen. Ein Klick auf ein Foto verschiebt die Markierung darauf. Ändert eine Taste wie `H`, was das Raster zeigt, bleibt die Markierung auf ihrem Foto oder geht zum nächstgelegenen, wenn es nicht mehr zu sehen ist. Die Rückkehr von einem Foto lässt die Markierung auf dem zuletzt betrachteten. Der Hinweis zur fokussierten Karte erscheint nur im Bearbeitungsmodus bei aktivem `viewer.features.show_rating_controls`.

**Auf der Fotoseite** wirken `1`–`5`, die Favoriten-Taste und die Ablehnen-Taste (standardmäßig `F` und `X`; `0` lehnt ebenfalls ab) auf das geöffnete Foto, im Bearbeitungsmodus bei aktivem `viewer.features.show_rating_controls`. Bewertungen und Favoriten bleiben beim aktuellen Foto. Behalten/Ablehnen in einer Prüfwarteschlange der Galerie aktualisiert diese und öffnet das nächste verfügbare Foto oder kehrt zur Galerie zurück, wenn keines mehr übrig ist. Fotos aus der Zeitleiste wechseln so nicht weiter. Mit `←` `→` navigieren Sie manuell (außerhalb der Zeitleiste durchlaufen sie zuerst die Gruppe oder den Stapel des geöffneten Fotos), auf breiten Bildschirmen auch mit `↑` `↓`. Die Referenz unter `?` listet sie unter *Fotoansicht*.

| Taste auf der Fotoseite | Aktion |
|-----|--------|
| `[` / `]` | Voriges / nächstes Foto in der Gruppe des geöffneten Fotos, oder in seinem Stapel; hält an beiden Enden an |
| `O` | Zwischen einer KI-Bearbeitung und ihrem Original wechseln |
| `Z` | Auf tatsächliche Pixel zoomen, oder zurück zu Einpassen |
| `+` / `-` | Hinein- / herauszoomen |
| `Shift+F` | Die Gesichtsrahmen umschalten: beim Darüberfahren, immer, aus |
| `Backspace` | Zurückgehen |

Mit **Bild kopieren** kopieren Sie eine PNG-Darstellung zum Einfügen in eine andere App. Kopiert werden Bildpunkte, nicht die Originaldatei oder ihre Metadaten; für das Original verwenden Sie Herunterladen. Während das RAW angezeigt wird, wird die RAW-Darstellung kopiert. Die Zwischenablage erfordert einen unterstützten Browser und eine sichere Verbindung.

## Rückgängig

Sammeländerungen an Favorit/Ablehnung/Bewertung und verzögerte Auswahl-Bestätigungen zeigen etwa 7 Sekunden lang eine Snackbar mit **Rückgängig**. `Strg+Z` / `Cmd+Z` löst sie aus, solange sie angezeigt wird; in einem Textfeld behält die Taste ihre übliche Bedeutung. Sie bricht auch eine Aussortier-Entscheidung ab, deren Countdown noch läuft, die neueste zuerst. Wurden danach Fotos bewertet, markiert oder gestapelt, macht die Taste zuerst diese Änderungen über den [Änderungsverlauf](#änderungsverlauf) rückgängig. Ohne Snackbar und ohne Countdown nutzt sie ebenfalls den Verlauf.

- Sammeländerungen von Markierungen gelten sofort. **Rückgängig** wird für bis zu 500 Fotos angeboten, aber nicht, wenn die Sammeländerung nichts geändert hat.
- Rückgängig einer Sammeländerung stellt deren Eintrag im [Änderungsverlauf](#änderungsverlauf) wieder her, ganz oder gar nicht. Es wird abgelehnt und nichts geschrieben, wenn sich eines der Fotos seither geändert hat. `Strg+Umschalt+Z` / `Cmd+Umschalt+Z` wiederholt die Änderung.
- Auswahl-Bestätigungen sind verzögert: Die Gruppe verschwindet sofort, aber nichts wird gespeichert, bis das Rückgängig-Fenster endet.
- Das Abbrechen dieser verzögerten Bestätigung verhindert ihren Schreibvorgang; es ist kein Rückgängig nach einem bereits gespeicherten Schreibvorgang.
- Änderungen an [manuellen Tags](#manuelle-tags) lassen sich nicht rückgängig machen.

Für ältere Änderungen siehe [Änderungsverlauf](#änderungsverlauf).

## Progressive Web App

Produktions-Builds lassen sich auf dem Startbildschirm installieren. Die App-Shell lädt offline; Vorschaubilder und andere Bibliotheksbilder werden nicht offline zwischengespeichert. Bevor der Browser eine gespeicherte Kopie wiederverwendet, revalidiert er sie beim Server, sodass eine widerrufene Sitzung sie nicht erneut laden kann; ein bereits in einem offenen Tab angezeigtes Bild kann dort sichtbar bleiben, bis der Tab neu geladen wird. API-Antworten werden nie zwischengespeichert, außer den Übersetzungspaketen. Nach einem Upgrade wechseln offene Tabs von selbst zur neuen Version: Die App sucht beim Start danach, sobald ihr Tab wieder angezeigt wird und alle 10 Minuten. Eine Seite, die seit dem Laden niemand berührt hat, lädt sofort neu. Eine Seite in Benutzung wird Ihnen nie unter den Händen neu geladen: Die neue Version greift, wenn Sie das nächste Mal über das Hauptmenü zu einer anderen Seite wechseln, es sei denn, etwas im Speicher ginge verloren, etwa eine Auswahl, eine gescrollte Galerie, ein auf einer anderen Seite gesetzter Filter oder ein laufender Download. Bis dahin zeigt die Kopfzeile der Seite ein Aktualisierungssymbol, das die Seite neu lädt.

> **Hinweis:** Der Browser revalidiert jedes Bild beim Server, bevor er es wiederverwendet; nach einer Abmeldung oder einer widerrufenen Sitzung wird eine gespeicherte Kopie daher nicht mehr angezeigt. Bereits gelieferte Bytes werden nicht gelöscht: Konten, die die Fotos der anderen nicht sehen dürfen, sollten weiterhin kein Browserprofil teilen.

## Mobil

Auf dem Smartphone zeigt die Kopfzeile immer die Menüschaltfläche, und der Titel nennt die aktuelle Seite. Die unteren Leisten der Seiten teilen sich dieselbe 56-px-Zeile (Höhe, Einzug und Abstand); die von Auswahl und Aufräumen umbrechen in weitere Zeilen, wenn ihre Steuerelemente nicht passen. Bei Alben und Personen tragen ihre Schaltflächen ab 768 px Breite Beschriftungen. Bei **Personen** sitzt **Gesichter aktualisieren** auf dem Smartphone über den Reitern.

Auf kleinen Bildschirmen zeigt die schwebende Auswahlleiste berührungsfreundliche Schaltflächen zum Aufheben der Auswahl, zum Vergleichen (ab zwei ausgewählten Fotos) und im Bearbeitungsmodus für Behalten und Ablehnen sowie eine Schaltfläche **Aktionen**. **Aktionen** öffnet ein unteres Blatt, das das Desktop-Menü Aktionen in derselben Reihenfolge zeigt, jedes Untermenü als beschrifteten Abschnitt: Vergleichen, Alle auswählen und Umkehren; **Prüfen** (Behalten, Ablehnen, Favorit, Entscheidung zurücksetzen, 1–5 Sterne, Bewertung entfernen); **Zum Album hinzufügen**; **Als Serie markieren**; **Metadaten bearbeiten**; **Herunterladen** (nur dann ein Abschnitt, wenn darktable-Profile existieren); dann Stapeln, Dateinamen kopieren, Exportieren, In Ordner aussortieren, Aktualisieren, Aus Facet entfernen und Löschen. Ein Befehl, den die Auswahl nicht nutzen kann, ist deaktiviert; der Grund steht darunter. Passt die Auswahl nicht in den Vergleichsarbeitsbereich, bleibt die Vergleichsschaltfläche deaktiviert und ein Hinweis nennt die Grenzen.

## Bilderrahmen / Kiosk

Smarte Bilderrahmen, Home-Assistant-Dashboards und Anzeigen im Stil von ImmichFrame / Immich-Kiosk können Ihre besten Aufnahmen ohne Anmeldung abrufen. Es gibt **keine Client-Oberfläche**: Geräte rufen die Endpunkte mit einem langlebigen **Rahmen-Token** aus dem `frame`-Konfigurationsblock auf. Bei leerem `frame.tokens` (der Standard) ist die Funktion aus, und jeder Endpunkt liefert 404.

- **Was gezeigt wird.** Fotos stammen aus der gesamten Bibliothek, nicht aus den Ordnern eines Benutzers. Abgelehnte, Müll- und Blinzel-Fotos sind ausgeschlossen, ebenso solche im Papierkorb, verschobene und verschwundene. `frame.min_aggregate` (Standard 7.0) legt die Wertungsuntergrenze fest; `frame.favorites_only` und `frame.categories` grenzen weiter ein.
- **Abwechslung.** Fotos sind eine nach Wertung gewichtete Zufallsstichprobe, sodass Sie verschiedene gute Aufnahmen sehen statt immer derselben wenigen.
- **Keine Dateipfade.** Jedes Foto wird über eine undurchsichtige signierte ID angesprochen, sodass ein Token-Inhaber nicht erfahren kann, wo Ihre Dateien liegen, oder andere Zeilen durchsuchen kann.

| Endpunkt | Liefert | Cache |
|----------|---------|-------|
| `GET /api/frame/photos?token=&count=` | `{photos: [{id, caption?, date_taken?, width, height}]}` — `count` begrenzt auf `frame.max_count` (Standard 100), Vorgabe `frame.count` (20) | — |
| `GET /api/frame/image/{id}?token=&max_edge=` | das Foto-JPEG — Original, verkleinert auf `max_edge` (begrenzt durch `frame.max_edge`, Standard 1920, und durch die Obergrenze, mit der die ID ausgegeben wurde), oder das gespeicherte Vorschaubild, falls das Original nicht erreichbar ist | lang, unveränderlich |
| `GET /api/frame/next?token=` | ein zufälliges kuratiertes JPEG, bei jedem Aufruf ein anderes — für einfache Rahmen und Home Assistant | `no-store` |

### Token generieren

Ein Token ist eine beliebige Zeichenfolge Ihrer Wahl. Verwenden Sie eine lange zufällige und behandeln Sie sie wie ein Passwort:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Tragen Sie es in `frame.tokens` in `scoring_config.json` ein. Führen Sie eines pro Gerät auf; entfernen Sie eines, um es zu widerrufen:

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

### Home-Assistant-Rezept

`/api/frame/next` funktioniert als [generische Kamera](https://www.home-assistant.io/integrations/generic/) von Home Assistant; jede Aktualisierung holt eine neue Aufnahme:

```yaml
camera:
  - platform: generic
    name: Facet Frame
    still_image_url: "http://facet.local:5000/api/frame/next?token=Xu8w…your-random-token…"
    verify_ssl: false
    framerate: 0.05  # alle ~20 s aktualisieren
```

Fügen Sie die Kamera einer Karte „Picture Glance / Picture Entity“ hinzu, um einen sich selbst aktualisierenden Bilderrahmen zu erhalten.

Für einen Client im **ImmichFrame-Stil**, der eine eigene Diashow abspielt, rufen Sie `GET /api/frame/photos?token=…&count=30` für IDs ab und holen dann jedes `GET /api/frame/image/{id}?token=…&max_edge=1920`. Eine ID ändert sich nur, wenn sich die Vorschau des Fotos oder `frame.max_edge` ändert, und Bilder werden langfristig zwischengespeichert, sodass jedes Foto nur einmal geladen wird.

## Automatischer Upload vom Telefon

Schieben Sie Fotos von Ihrem Telefon in Facet. Ein kleiner **WebDAV**-Server unter `/dav` lässt PhotoSync (oder jeden WebDAV-Client) in ein **Eingangsverzeichnis** hochladen. Legen Sie das Eingangsverzeichnis in ein gescanntes Verzeichnis und führen Sie dafür `facet.py --watch` aus: Jedes Foto wird beim Eintreffen bewertet.

- **Getrennte Zugangsdaten.** Der Zugriff nutzt HTTP Basic mit einem geteilten Geräte-Login aus dem Block `upload` (`upload.username` / `upload.password`), nicht mit einem Benutzerkonto.
- **Standardmäßig aus.** `/dav` liefert **404**, bis `upload.username`, `upload.password` und `upload.inbox_dir` alle gesetzt sind.
- **Auf das Eingangsverzeichnis beschränkt.** Nichts außerhalb von `upload.inbox_dir` ist erreichbar. Dateien sind auf `upload.max_file_mb` begrenzt (Standard 500).
- **Methoden:** `OPTIONS`, `PROPFIND` (Tiefe 0/1), `MKCOL`, `PUT`, `MOVE`, `DELETE`, `GET`, `HEAD`. `LOCK`/`UNLOCK` sind nicht implementiert; Upload-Apps funktionieren ohne sie.

### Konfiguration

```json
"upload": {
  "username": "phone",
  "password": "…a-long-random-shared-secret…",
  "inbox_dir": "/photos/inbox",
  "max_file_mb": 500
}
```

Halten Sie `inbox_dir` unter einem gescannten Verzeichnis, damit `--watch` Uploads sieht:

```bash
python facet.py /photos --watch
```

### PhotoSync-Rezept

1. Fügen Sie in PhotoSync eine **WebDAV**-Konfiguration hinzu (Configure → Add Configuration → WebDAV).
2. **URL / Server**: `http://<host>:5000/dav/` (`https://` hinter einem Reverse-Proxy).
3. **Benutzername / Passwort**: Ihr `upload.username` / `upload.password`.
4. **Zielordner**: das Stammverzeichnis (`/`) des Eingangsverzeichnisses oder ein Unterordner.
5. Überwachen Sie auf dem Facet-Host das Eingangsverzeichnis, damit Uploads bewertet werden:

   ```bash
   python facet.py /photos --watch
   ```

### Curl-Schnelltest

```bash
curl -T photo.jpg -u phone:'…a-long-random-shared-secret…' http://<host>:5000/dav/photo.jpg
```

`201 Created` (oder `204 No Content` beim Überschreiben) bedeutet, dass die Datei das Eingangsverzeichnis erreicht hat; `--watch` bewertet sie kurz darauf. Ohne `watchdog`, wie im Docker-Image, oder wenn der Viewer auf einem anderen Rechner läuft, findet `--watch` sie beim nächsten Auflisten der Ordner, innerhalb von 10 Minuten ([`--watch-poll`](COMMANDS.md#scannen)).

## Konfiguration

### Anzeigeeinstellungen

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

### Paginierung

```json
{
  "viewer": {
    "pagination": {
      "default_per_page": 64
    }
  }
}
```

### Dropdown-Limits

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

Erhöhen Sie `min_photos_for_person`, um Personen mit wenigen Fotos aus der Filter-Auswahlliste auszublenden.

### Qualitätsschwellen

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

### Standardfilter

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

### Gewichte für „Beste Auswahl“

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

## Performance

### Große Datenbanken (50k+ Fotos)

Führen Sie diese für bessere Performance aus:

```bash
python database.py --migrate-tags    # 10-50x schnellere Tag-Abfragen
python database.py --refresh-stats   # Aggregationen vorberechnen
python database.py --optimize        # Datenbank defragmentieren
```

`--migrate-tags` ist nur einmal nötig. Danach halten Scans, `--recompute-tags`, `--recompute-tags-vlm` und `tag_existing.py` die Tag-Tabelle aktuell. Bis Sie es ausführen, nutzen Tag-Filter einen langsameren Ersatzweg. Ein erneuter Lauf ersetzt die Tabelle in einem Schritt: Tag-Filter und Tag-Listen nutzen die alte Tabelle, bis die neue vollständig ist, auch wenn der Lauf abgebrochen wird.

Prüfen Sie den Statistik-Cache (5 Minuten Lebensdauer) mit:

```bash
python database.py --stats-info
```

### Galerie-Indizes und Zähler-Cache

Facet legt Indizes an, die Galerieseiten und Zähler bei großen Bibliotheken schnell halten. Bei einer Bibliothek mit 130.000 Fotos senkten sie die Standardseite von etwa 1,2 s auf 26 bis 38 ms bei zwischengespeichertem Zähler und auf etwa 104 ms direkt nach einer Datenbankänderung.

- **Einmal im Hintergrund gebaut.** Der erste Viewer-Start nach einem Upgrade baut fehlende Indizes, während der Viewer bereits arbeitet. Bei einer Bibliothek mit 130.000 Fotos brauchte der größte Index 45 bis 55 s zum Bauen und etwa 106 bis 111 MB zusätzliche Datenbankgröße. Während ein Index geschrieben wird, wird das Speichern kurz mit der Meldung „gleich nochmal versuchen“ abgelehnt. Ein Scan mit `python facet.py` oder ein Lauf von `python database.py` baut sie stattdessen zuerst. Siehe [DEPLOYMENT.md](DEPLOYMENT.md#viewer-start-und-die-galerie-indizes) für Schreibvorgänge während des Aufbaus, Herunterfahren, `--workers N` und Docker.
- **Schreiben wird etwas langsamer**: etwa 0,5 bis 0,7 ms mehr pro Zeile, wenn sich eine von diesen Indizes getragene Spalte ändert.
- **Zähler-Cache.** Galerie-Zähler werden 5 Minuten zwischengespeichert. Jede Änderung durch einen Prozess auf demselben Host (auch `--detect-junk` und `--recompute-*`) aktualisiert sie.

## API-Endpunkte

Die Referenz der HTTP-API steht in [API.md](../API.md). Interaktive Dokumentation liefert `/api/docs`, wenn der Viewer mit `FACET_ENABLE_API_DOCS=1` gestartet wird.

## JPEG-XL-Fotos

Facet scannt JPEG XL (`.jxl`) mit der Kernabhängigkeit `imagecodecs`, die in Standardinstallationen und Docker enthalten ist. Es ist kein Zusatzpaket nötig; Scans überspringen `.jxl` nur, wenn dieser Codec fehlt.

- **Anzeige.** Für das Bild in voller Größe erhalten Browser, die `image/jxl` akzeptieren, die Originaldatei, andere ein JPEG. Galerie-Vorschaubilder und das eingepasste Bild der Fotoseite sind JPEGs.
- **Metadaten.** Originale bleiben `.jxl`. Bewertungsänderungen gehen in Sidecars, nicht in die Datei.
- **Animationen.** Nur das erste Bild wird verwendet.
- **Farbe.** Eine JXL, die ein JPEG rekonstruiert, behält ihr ICC-Profil, und Vorschauen werden nach sRGB konvertiert. Bei nativem JXL ist das eingebettete Farbprofil nicht verfügbar, sodass Bewertungen und Vorschauen von Wide-Gamut- oder HDR-Dateien farblich ungenau sein können. Original-Downloads behalten Bittiefe und Profil.
- **Grenzen.** Die Dekodierung prüft das Pillow-Pixellimit, bevor Pixel angelegt werden, und die Prüfung des Container-Headers stoppt bei 4.096 Boxen. Kodiertes und entpacktes EXIF sind jeweils auf 16 MiB begrenzt; zu großes EXIF wird verworfen, das Bild bleibt lesbar. Es werden höchstens fünf JPEG-Konvertierungen zwischengespeichert. Dateien mit nicht unterstützten Zusatzkanal-Layouts werden abgelehnt.

## Fehlerbehebung

| Problem | Lösung |
|-------|----------|
| Langsames Laden der Seite | `--migrate-tags` und `--optimize` ausführen |
| Filter werden nicht angezeigt | `--stats-info` prüfen, `--refresh-stats` ausführen |
| Personenfilter leer | `--cluster-faces-incremental` ausführen |
| Vergleichen-Schaltfläche fehlt | Ein nicht leeres `edition_password` setzen (Einzelbenutzer) oder die Rolle `admin`/`superadmin` verwenden (Mehrbenutzer) |
| Passwort funktioniert nicht | `viewer.password` prüfen (Einzelbenutzer) oder Passwort-Hash verifizieren (Mehrbenutzer) |
| Benutzer sieht keine Fotos | `directories` in seiner Benutzerkonfiguration und `shared_directories` prüfen |
| Scan-Schaltfläche fehlt | Erfordert `viewer.features.show_scan_button: true` plus Scan-Zugriff — siehe [Scan auslösen](#scan-auslösen) |
| Suche liefert keine Ergebnisse | Sicherstellen, dass Fotos `clip_embedding`-Daten haben (zuerst Bewertung ausführen) |
| Suche meldet, die Apple-Silicon-Beschleunigung sei ausgelastet | Erneut versuchen, sobald die aktuelle Modellaufgabe endet |
| VLM-Kritik nicht verfügbar | Erfordert das Profil 12gb/16gb/24gb, `viewer.features.show_vlm_critique: true` und eine Bearbeitungssitzung |
| Karte zeigt keine Fotos | `--extract-gps` ausführen; prüfen, ob Fotos EXIF-GPS-Daten haben |
| Bildunterschriften werden nicht erzeugt | Erfordert das VRAM-Profil 12gb/16gb/24gb für VLM-Bildbeschreibung |
| Zeitleiste leer | Sicherstellen, dass Fotos `date_taken`-Werte haben |
| Port 5000 belegt | `python viewer.py --port 5001` ausführen (oder `PORT=5001` setzen). Unter macOS belegt der AirPlay-Empfänger 5000: Wählen Sie einen anderen Port oder schalten Sie ihn unter Systemeinstellungen → Allgemein → AirDrop & Handoff aus. |

### Gespeicherte manuelle Gesichtsmarkierungen prüfen

Finden Sie Fotos, deren gespeicherte Gesichtsrechtecke eine Prüfung brauchen. Aktivieren Sie im Tab Prüfen der Galerie-Seitenleiste **Manuelle Gesichter prüfen** (Editoren). Öffnen Sie den Gesichtseditor eines Fotos und passen Sie jedes markierte Rechteck an und speichern Sie es, oder löschen Sie es. Das Foto verlässt dann die Liste. Der Filter funktioniert in intelligenten Alben und bei Auswahlen der ganzen Ansicht und erscheint als entfernbarer Chip.

- Die Liste spiegelt den letzten Scan oder die letzte Editor-Prüfung, keine Live-Dateiüberwachung. Scans prüfen Fotos mit manuellen Markierungen auch bei ausgeschalteter Gesichtserkennung.
- Das Öffnen des Editors prüft das Original erneut und ist maßgeblich.
- Durch ein Neuverknüpfen übernommene Markierungen (`relink_unverified`) bleiben markiert, bis sie im Editor erneut gespeichert werden.
- Das Prüfen ändert nie Originaldateien. Exporte und Aktualisierungen der Viewer-Datenbank behalten den Prüfstatus.

## Aufnahmedatum korrigieren

Beheben Sie eine falsch gehende Kamerauhr. Wählen Sie im Bearbeitungsmodus **Aufnahmedatum korrigieren** über das Kalendersymbol neben dem Datum des Fotos oder über die Auswahlleiste der Galerie. Bis zu 1000 sichtbare Fotos, „Alle in der Ansicht auswählen“ eingeschlossen.

- **Verschieben um** (Standard): Wählen Sie **Früher** oder **Später** und geben Sie Tage, Stunden, Minuten und Sekunden ein. Standard: 1 Stunde später. Die Schnellschaltflächen −1 h, +1 h, −1 d und +1 d addieren sich zur Verschiebung.
- **Genaue Zeit festlegen**: Geben Sie das richtige Datum und die richtige Uhrzeit ein. Mit einem Referenzfoto (das geöffnete Foto oder das erste datierte Foto der Auswahl; nicht bei „Alle in der Ansicht auswählen“) wird die Verschiebung daraus abgeleitet und auf jedes ausgewählte Foto angewendet. Ohne Referenz (ein Foto ohne Datum, „Alle in der Ansicht auswählen“ oder eine Auswahl ohne datiertes Foto) erhalten nur die Fotos ohne verwendbares Aufnahmedatum das eingegebene Datum und die Uhrzeit; datierte Fotos behalten ihres. Ein einzelnes Foto ohne Datum öffnet in diesem Modus.
- Die Verschiebung muss ungleich null und höchstens ±366 Tage sein.
- Eine Zusammenfassung nennt die Verschiebung („1 h 30 min später“) oder die festgelegte Zeit, und die Vorschau zeigt die Zähler für geändert/übersprungen und die ersten 20 alten/neuen Zeitstempel.
- **Korrektur anwenden (N)** wendet sie an. Hat sich zwischenzeitlich etwas geändert, bietet ein Fehler **Vorschau** zum Aktualisieren an.

**Was sich ändert.**

- Die Kamerazeit wird unverändert verschoben: keine Zeitzonen- oder Sommerzeitlogik.
- Die eigene Zeit der Kamera bleibt erhalten. Vor der ersten Korrektur eines Fotos legt Facet sie beiseite; eine spätere Korrektur überschreibt sie nie. Auf seiner eigenen Seite zeigt ein korrigiertes Foto **Korrigierte Zeit** mit der Korrektur, etwa **(+3m)**, und darunter **Kamerazeit** (**nicht erfasst** bei einem Foto, das korrigiert wurde, bevor Facet sie aufbewahrte, bis ein erneuter Scan sie aus der Datei ergänzt; dafür muss die Datei ein anderes Datum als die Korrektur enthalten). Wurde ein solches Foto vor dem Upgrade zweimal korrigiert und dazwischen **Metadaten in Datei schreiben** ausgeführt, enthält die Datei die erste Korrektur, und der erneute Scan erfasst diese als Kamerazeit: Facet kann beide nicht unterscheiden. Die Vorschautabelle listet die Kamerazeit jedes Fotos auf.
- Sortierung, Filter, Zeitleiste, Szenen und Serien verwenden die korrigierte Zeit.
- Nur vollständige Daten der Form `YYYY:MM:DD HH:MM:SS` oder `YYYY-MM-DD[T oder Leerzeichen]HH:MM:SS` werden unterstützt. Eine Verschiebung überspringt unbekannte, reine Datums-, Zeitzonen-/Subsekunden- und ungültige Daten; eine genaue Zeit ohne Referenz füllt nur diese aus und überspringt jedes datierte Foto.
- Korrigierte Daten überstehen erneute Scans und inkrementelle Exporte der Viewer-Datenbank.
- **Dateidatum verwenden** entfernt die Korrektur und liest die Datei neu ein. Kein Dateidatum bedeutet ein unbekanntes Aufnahmedatum. Enthält die Datei eine der Korrekturen des Fotos, weil **Metadaten in Datei schreiben** sie dort eingetragen hat, erhält das Foto stattdessen die erfasste Kamerazeit. Ist keine Kamerazeit erfasst, behält es diese Korrektur als Datum, und die Kamerazeit bleibt unbekannt. Ein Foto, das vor seiner ersten Korrektur kein Datum hatte, ist danach wieder undatiert.
- Eine Verschiebung wird zu der Zeit addiert, die ein Foto jetzt hat. Haben einige ausgewählte Fotos bereits eine Korrektur, nennt die Vorschau ihre Anzahl, weil die Verschiebung zur früheren Korrektur hinzukommt. Eine für ein einzelnes Foto eingegebene genaue Zeit ersetzt dessen Zeit und zeigt daher keinen solchen Hinweis.
- Das Anwenden einer Korrektur schreibt nie das Original und ändert nicht dessen Dateizeit. Der XMP-Export schreibt `exif:DateTimeOriginal`; **Metadaten in Datei schreiben** schreibt sie in das XMP der Datei und lässt deren EXIF `DateTimeOriginal`, die Zeit der Kamera, unverändert.
- Alle Aufnahmezeiten sind lokale Uhrzeiten mit unbekannter Zeitzone.
- Serien- und Sequenzgruppen werden nicht neu berechnet; führen Sie die Erkennung erneut aus, wenn Sie eine neue Gruppierung brauchen.

Endpunkte: `POST /api/photos/capture_date/preview`, `POST /api/photos/capture_date/apply`, `DELETE /api/photo/capture_date?path=` — siehe [API.md](../API.md).

## Änderungsverlauf

Prüfen Sie die letzten Änderungen in der gesamten Bibliothek und stellen Sie frühere Werte wieder her. Öffnen Sie im Bearbeitungsmodus **Änderungsverlauf** über die Navigation. Jeder Eintrag nennt, was sich geändert hat, und zeigt bis zu sechs seiner Fotos, die sich in einem neuen Tab öffnen; klappen Sie ihn auf, um die geänderten Felder Foto für Foto zu sehen. Wählen Sie **Wiederherstellen…** und dann **Wiederherstellen** oder **Abbrechen**. Ein Konflikt wird am betreffenden Eintrag angezeigt und schreibt nichts; bei einem Ladefehler wird Neu laden angeboten, statt einen leeren Verlauf vorzutäuschen.

- **Was erfasst wird:** GPS, Aufnahmedaten, Sichtungsentscheidungen, Sterne, Favoriten und manuelle Stapel. Nicht manuelle Tags, Dateien oder Gesichtserkennung. Eine bestätigte Aussortier-Gruppe ist ein Eintrag, behaltene und abgelehnte Fotos zusammen. Beim Rückgängigmachen kehren die Markierungen zurück, aber eine Serien- oder Ähnlichkeitsgruppe bleibt als geprüft markiert und erscheint nicht wieder auf der Auswahlseite, anders als eine Szene, eine Belichtungsreihe oder ein Panorama. Auch was „Mein Geschmack“ aus der Bestätigung gelernt hat, bleibt.
- GPS und Aufnahmedaten sind geteilte Bibliothekswerte. Sichtungsentscheidungen, Sterne und Favoriten gehören Ihnen.
- Die Assistenten-Aktivitätsliste ist davon getrennt.
- **Grenzen.** Die letzten **50 Einträge pro Konto**, jeder mit bis zu **1000 Fotos und 1 MiB** an Werten. Größere gefilterte Sichtungsaktionen werden in Teile aufgeteilt; ein Wiederherstellen umfasst einen Teil. Ein Ersatz eines Stapels kann in einem Eintrag bis zu 2000 Fotos umfassen.
- Der Verlauf übersteht Neustarts und inkrementelle Aktualisierungen der Viewer-Datenbank. Ein frischer/vollständiger Viewer-Export beginnt leer. Er wird nicht mit einer anderen Datenbank synchronisiert.
- **Das Wiederherstellen gilt ganz oder gar nicht.** Es wird abgelehnt, wenn sich der Wert irgendeines Fotos seither geändert hat, auch wenn er zurückgeändert wurde. Die private Sichtungsänderung eines anderen Kontos blockiert Ihre nicht. Erneute Scans, Importe und Rückgängig können ältere Einträge ebenfalls ungültig machen. Über den Verlauf rückgängig gemachte Änderungen zählen nicht: Nach dem Rückgängigmachen einer neueren Änderung lässt sich eine ältere Änderung derselben Fotos weiterhin wiederherstellen und erneut wiederholen.
- Ein Eintrag zählt seine Fotos, die gelöscht wurden oder für Sie nicht mehr sichtbar sind; das Wiederherstellen umfasst die übrigen, und seine Meldung nennt die Zahl der ausgelassenen. Ein Stapel oder ein gruppiertes Foto wird nur als Ganzes wiederhergestellt, und ein Eintrag, von dem kein Foto übrig ist, gar nicht.
- Ein Wiederherstellen fügt einen eigenen Eintrag hinzu und markiert das Original als wiederhergestellt.
- **Rückgängig und Wiederherstellen per Tastatur.** Im Bearbeitungsmodus macht `Strg+Z` / `Cmd+Z` die neueste noch geltende Änderung rückgängig. Eine angezeigte Rückgängig-Snackbar oder eine Aussortier-Entscheidung im Countdown kommt zuerst, sofern danach keine Fotos bewertet, markiert oder gestapelt wurden. Einträge, die ein Rückgängigmachen hinzugefügt hat, werden übersprungen. `Strg+Umschalt+Z` / `Cmd+Umschalt+Z` setzt die zuletzt rückgängig gemachte Änderung wieder ein. Eine Änderung, die noch gespeichert wird, wird zuerst gespeichert; schlägt das fehl oder dauert es länger als 15 Sekunden, wird nichts rückgängig gemacht. Eine neue Änderung beendet die Wiederherstellungskette, und `Strg+Umschalt+Z` bewirkt nichts, solange eine Rückgängig-Snackbar angezeigt wird oder eine Aussortier-Entscheidung im Countdown ist. Ein in Teile aufgeteilter Eintrag wird pro Tastendruck um einen Teil rückgängig gemacht, und die Meldung nennt die Zahl der verbleibenden Fotos. Schnelle Tastendrücke werden nacheinander ausgeführt; eine neue Änderung verwirft die noch wartenden, damit sie nicht diese rückgängig machen. Rückgängigmachen und Wiederherstellen warten höchstens 15 Sekunden auf den Server. Danach werden die wartenden Tastendrücke verworfen, neue Änderungen gespeichert, und eine Meldung mit **Verlauf anzeigen** sagt, dass Facet nicht weiß, ob die Änderung rückgängig gemacht wurde. Lässt sich die neueste Änderung nicht wiederherstellen, ändert die Taste nichts und geht nicht zu einer älteren Änderung über: Eine Meldung nennt den Grund, und **Verlauf anzeigen** öffnet diese Liste. Nur ein Eintrag, von dem kein Foto übrig ist, wird übergangen. Bei einer Änderung, die nach der Uhr des Servers älter als 12 Stunden ist oder von einer älteren Facet-Version erfasst wurde, öffnet sich stattdessen diese Liste; dort können Sie sie weiterhin wiederherstellen. Die Galerie wird nach jedem Wiederherstellen aktualisiert. **Rückgängig** in der Snackbar einer Sammel- oder Stapeländerung zählt hier ebenfalls: Ein weiteres `Strg+Z` geht zur Änderung davor über, und `Strg+Umschalt+Z` setzt die rückgängig gemachte Änderung wieder ein. Im Nur-Lese-Modus bewirken die Tasten nichts.

### Verarbeitung und Belege

Öffnen Sie **Verarbeitungs- und Exportbelege** über das Untermenü **Aufgaben & Diagnose** des Benutzermenüs, um unterstützte Hintergrundvorgänge, ihre Belegkennungen, tatsächlichen Zustände und Elementzahlen zu prüfen. Abgeschlossene Aufträge mit unerledigten Einträgen bleiben entsprechend gekennzeichnet; eine Warteschlangenposition wird nicht erfunden. Abbrechen greift zwischen Dateien. Erneut versuchen wiederholt den unterstützten Vorgang für seine fehlgeschlagenen Einträge, keine andere Aktion. Ein fehlgeschlagener Statusabruf bietet eine Möglichkeit zur Wiederherstellung. Dateiexporte behalten ihre eigenen Prüfungen für Vorschau, Ziel und Zuständigkeit. Belege beschreiben bereits versuchte Schreibvorgänge und versprechen nicht, dass separate Dateischreibvorgänge insgesamt atomar sind.

## Gesichter ohne Namen

Finden Sie nicht zugewiesene Gesichter und unbenannte Personengruppen: `Filter → Personen → Gesichter ohne Namen` (`faces_need_names=true`). Mit + weisen Sie ein Gesicht zu, oder benennen Sie eine Gruppe unter Personen. Fotos ohne erkannte Gesichter sind ausgeschlossen.

Nur-Lese-Benutzer können diesen Filter durchsuchen; Zuweisen oder Benennen erfordert Bearbeitungszugriff.

## Personen zuweisen

Die Auswahl **Gesicht einer Person zuweisen** listet zuerst bis zu 12 Personen, die Sie in diesem Browser zuletzt zugewiesen haben (pro angemeldeter Identität). Andere benannte Personen folgen nach Gesichtsanzahl in Fotos, die Sie sehen können. Suche und Blättern umfassen alle.

- Eine Person gilt erst nach einer erfolgreichen Zuweisung oder dem Speichern eines manuellen Gesichts als zuletzt verwendet.
- Lokal werden nur Personen-IDs gespeichert. Das Abmelden leert die Liste.

## Metadaten und Vorschau aktualisieren

Lesen Sie die Metadaten eines Fotos neu ein und bauen Sie seine Vorschau ohne vollständigen erneuten Scan neu auf. Manuelle Anmerkungen, Bewertungen, Gesichter und KI-Wertungen bleiben. Originale werden nie beschrieben. Scannen Sie neu, wenn geänderte Pixel neue Wertungen oder eine neue Gesichtserkennung brauchen.

- Bis zu 100 ausgewählte Fotos; Auswahlen der ganzen Ansicht werden nicht unterstützt.
- Fehlende Quellwerte löschen gespeicherte nicht. Ohne `exiftool` wird nur die Vorschau aktualisiert.
- Eine RAW-Datei, die seit dem Scan mehr als 8 KB verloren hat, aber dasselbe Bild zeigt, wird nicht aktualisiert: Wahrscheinlich wurde sie durch einen abgebrochenen Kopiervorgang abgeschnitten. Kopieren Sie sie erneut. Hat ein Programm die vollständige Datei verkleinert, scannen Sie ihren Ordner mit `--force`.
- Manuelles GPS und manuelle Daten bleiben erhalten.
- Es wird abgelehnt, solange ein anderer Bibliotheksauftrag läuft; versuchen Sie es später erneut.
- Jedes Foto wird einzeln gespeichert; ein erneuter Versuch verarbeitet die Fehlschläge.
- Bis zum nächsten erneuten Scan verwenden Histogramme die neue Vorschau, und die Farbähnlichkeitssuche überspringt das Foto.
- Hat sich das Bild selbst geändert, bewertet der nächste Scan seines Ordners das Foto neu. Bis dahin wird keine Dateigröße angezeigt.
