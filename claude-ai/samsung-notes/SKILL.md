---
name: samsung-notes
description: Erzeugt echte Samsung-Notes-Dateien (.sdocx) - PDFs/Arbeitsblaetter ausfuellen (Text in Zellen, Kreuze) oder Lernzettel/Notizen. Bei "Samsung Notes", "Notes-Stil", ".sdocx" oder Arbeitsblatt-PDFs.
---

# Samsung-Notes-Ausgabe (claude.ai)

Ergebnis ist immer eine **.sdocx-Datei zum Herunterladen**, die der Nutzer in Samsung Notes (Galaxy-Tablet) oeffnet.
Antworte auf Deutsch.

## 0. Vorbereitung (einmal pro Chat)
- Skill-Ordner = der Ordner, in dem diese SKILL.md liegt (enthaelt `scripts/`, `vorlagen/`, `fonts/`, `beispiele/`).
  Alle Befehle mit `cd <Skill-Ordner>` ausfuehren. Ist der Pfad unklar: `find / -name pdf_note.py -path '*samsung-notes*' 2>/dev/null`.
- Pakete pruefen: `python3 -c "import pypdf, PIL, numpy; print('ok')"` und `python3 -c "import pdfplumber"`.
  - Fehlt etwas: `pip install pdfplumber pypdf pillow numpy` versuchen (geht nur, wenn die Sandbox Paketdownloads erlaubt).
  - Fehlt pdfplumber dauerhaft: der **Ersatzweg** laeuft automatisch (nur pypdf): keine Tabellenerkennung,
    also in der Antworten-Datei `rect` statt `zelle` benutzen (Seite rendern und ausmessen, siehe 2a).
- Hochgeladene Dateien liegen meist in `/mnt/user-data/uploads/`, Projektdateien in `/mnt/project/`. Arbeitsdateien (JSON, PNG) nach `/tmp/` schreiben.

## 1. Wann automatisch, wann fragen
- Nutzer erwaehnt Samsung Notes / Samsung-Stil / Notes-Stil / .sdocx: **ohne Rueckfrage** als .sdocx liefern.
- Nutzer schickt nur eine PDF/ein Arbeitsblatt ("loes das", "fuell das aus"): **zuerst kurz fragen**
  "Soll ich das als Samsung-Notes-Datei (.sdocx) machen oder normal hier im Chat?" (Empfehlung zuerst: Samsung Notiz).
- Inhaltlich Unklares (Begruendungen gewuenscht? welche Seiten? wie gross ein Kreuz?) nachfragen statt raten,
  moeglichst mit konkreten Vorschlaegen.

## 2. Werkzeuge
### a) PDF / Arbeitsblatt ausfuellen -> `scripts/pdf_note.py`
1. `python3 scripts/pdf_note.py info <datei.pdf|datei.sdocx>` -> JSON: Seiten (ab 1), Text, Tabellen mit
   Zellen in PDF-Punkten, `eingescannt` (true = Seite ist ein Bild; `text` ist dann nur grobe Texterkennung mit
   Fehlern -> Seite immer als Bild ansehen), dazu:
   - `schon_eingetragen`: Textfelder, die der Nutzer **schon selbst ausgefuellt** hat.
   - `luecken`: gefundene Schreiblinien ("......", "____") mit Nummer `nr`; `steht_schon` = was dort schon steht.
2. **Luecken ansehen (Pflicht, sobald `luecken` nicht leer ist):**
   `python3 scripts/pdf_note.py luecken <datei> <seite> /tmp/luecken1.png` fuer jede Seite, Bild ansehen:
   **rot = noch leer, gruen = schon ausgefuellt**. Nummer und Ueberschrift/Satz im Bild einander zuordnen (nicht raten).
   Aufgabe loesen. Seite ansehen/ausmessen: `python3 scripts/pdf_note.py bild <datei> <seite> /tmp/seite1.png 150`
   (Bild ansehen, Kaestchen per Pixelanalyse mit PIL finden). PDF-Punkte = Pixel * 72 / 150.
3. Antworten-JSON schreiben (Beispiel: `beispiele/antworten.json`):
   ```json
   {"eintraege": [
     {"seite": 1, "luecke": 3, "text": "8"},
     {"seite": 1, "luecke": 7, "text": "Gefaehrliche Arbeiten:\n- Unfallgefahren\n- Hitze, Kaelte, Naesse"},
     {"seite": 1, "neben": [120, 378], "text": "§§ 22, 23"},
     {"seite": 1, "hervorheben": "450 Betten"},
     {"seite": 1, "nach": "Begriff „Eiserne Reserve“!", "text": "Mindestbestand, der nicht unterschritten werden darf;
sichert die Versorgung bei Lieferverzoegerung."},
     {"seite": 1, "nach": "c) den Meldebestand in Kistenanzahl!", "text": "30 × 2 + 90 = 150 Kisten"},
     {"seite": 2, "nach": "Lieferantenauswahl beachten sollte.", "text": "- quantitativ:
  - Preis
  - Lieferzeit
- qualitativ:
  - Service"},
     {"seite": 2, "markiere": "b) Die optimale Bestellmenge", "art": "kreuz", "farbe": "blau"},
     {"seite": 2, "markiere": "e) Skonto von 2", "art": "kreis", "farbe": "blau"},
     {"seite": 1, "zelle": [0, 3, 2], "text": "MUSS"},
     {"seite": 1, "zelle": [0, 5, 1], "kreuz": true},
     {"seite": 2, "rect": [500, 190, 512, 202], "kreuz": true, "kreuz_groesse": 42}
   ]}
   ```
   **Jede Aufgabe auf jeder Seite bearbeiten** (Tabellen, Ankreuzen, Fragen, Luecken) - nichts auslassen.

   **Vorhandene Eintraege des Nutzers NIE wiederholen, ueberschreiben oder aendern** - nur ergaenzen, was fehlt.
   Haelt man einen davon fuer falsch: stehen lassen und dem Nutzer im Chat sagen.

   **Schreiblinien / Luecken: IMMER `"luecke": <nr>`**, nie `rect` mit geschaetzten Koordinaten.
   - Pro Luecke genau **EIN** Eintrag mit dem ganzen Text. Nie jede Zeile als eigenes Feld.
   - `art: "im Satz"`: nur das fehlende Wort / die Zahl ("max. ...... Std." -> `"8"`, ohne "Std.").
   - `art: "Schreiblinien"`: Stichworte, mit `\n` an sinnvollen Stellen, Punkte mit `- `. Platz: `linien` Zeilen mit
     etwa `zeichen_je_zeile_ca` Zeichen in Groesse 7 (bei Groesse 5 rund 40 % mehr). Lieber kurz als klein.
   - Schrift, Lage und Feldgroesse macht das Werkzeug - **keine `size` angeben**: Alle Schreiblinien-Kaesten einer
     Seite bekommen dieselbe Schrift (hoechstens 5.5; die laengste Antwort bestimmt sie), jede Textzeile sitzt auf
     ihrer Linie, mit Abstand zum Rahmen. Steht "kuerzer formulieren": die genannte Luecke kuerzer fassen.
   - Eigene Zeilenumbrueche (`\n`) so setzen, dass jede Zeile etwa `zeichen_je_zeile_ca` x 1.3 Zeichen hat
     und es nicht mehr Zeilen als `linien` sind.
   - **Paragraphen/Quellen nicht in den Antworttext**, sondern klein neben die Ueberschrift des Kastens - so wie der
     Nutzer es auf dem Blatt schon macht (z.B. "§ 11" neben "Ruhepausen"): `{"seite": 1, "neben": [x, y],
     "text": "§ 15"}` mit [x, y] = ein Punkt auf der Ueberschrift in PDF-Punkten (aus dem Luecken-Bild:
     Pixel * 72 / 130). Das Werkzeug setzt es rechts daneben oder, wenn dort kein Platz ist, oben rechts an den Kasten.
     Mehrere Paragraphen eines Kastens in eine Angabe ("§§ 22, 23"). Ueberschriften, bei denen schon eine steht: nichts.

   **Frage-/Rechenaufgaben ohne Tabelle: IMMER `"nach"`** = die letzten Worte der Aufgabe, woertlich aus `info`
   (eindeutig, z.B. mit "b)" davor). Das Werkzeug waehlt die uebersichtlichere Stelle: **rechts hinter die
   Aufgabenzeile**, wenn die Antwort dort einzeilig passt; **darunter** (buendig mit dem Aufgabentext), wenn dort
   frei ist; sonst rechts mehrzeilig bis zum Rand. Es weicht PDF-Text und anderen Antworten aus (Schrift bis 5) und
   bleibt innerhalb der Seite. Erzwingen nur wenn noetig: `"wo": "rechts"` / `"wo": "unter"`.
   - **NIE** Antworten gesammelt unten auf die Seite oder mit selbst geschaetzten Koordinaten setzen.
   - **Zeilenumbrueche an sinnvollen Stellen selbst setzen** (`
`): Definition und Formel, verschiedene
     Rechenschritte oder Saetze jeweils in eine eigene Zeile, z.B.
     `"Bestand, bei dem spaetestens nachbestellt wird.
Meldebestand = Tagesverbrauch × Lieferzeit + Eiserne Reserve"`.
     Kurz und stichwortartig formulieren.
   - **Aufzaehlungen** (mehrere Kriterien/Beispiele/Gruende) als Punkt-Liste: jede Zeile `- Punkt`,
     Unterpunkte mit zwei Leerzeichen davor `  - Unterpunkt` (Oberbegriff als Punkt, Einzelnes darunter eingerueckt).
     Listen kommen bevorzugt unter die Aufgabe.

   **Ankreuzen / Markieren** (echte, radierbare Stiftstriche, Standardstift Groesse 15):
   - Kaestchen oder Tabellenzelle: `"kreuz": true` mit `zelle` oder `rect`. Groesse automatisch (Kaestchen < 60 px
     -> 90 % des Kaestchens, genau ausmessen; groessere Zelle -> 55 % der kleineren Seite, max. 90 px),
     optional `"kreuz_groesse"`.
   - Aussagen ohne Kaestchen ("Kreuzen Sie an", a) b) c) ...): **`"markiere"`** = Anfang der Aussage woertlich.
     Das Zeichen kommt **direkt auf/um deren Buchstaben bzw. Nummer**. `"art": "kreuz"` (Kreuz ueber dem
     Buchstaben) oder `"art": "kreis"` (Buchstaben umkreisen) - selbst entscheiden, was im Fall besser passt
     (z.B. Kreis, wenn "markieren/umkreisen" verlangt ist oder Kreuze schlecht lesbar waeren).
   - **Wichtige Angaben mit Textmarker hervorheben:** bei Sachverhalten/Rechenaufgaben die Angaben, die fuer die
     Loesung gebraucht werden (Zahlen mit Einheit, Fristen, Prozente), mit `"hervorheben": "<woertlicher Text>"`
     -> echter Textmarker (eckiger Markierer, Deckkraft 50 %, je Zeile ein Strich) quer ueber den Text.
     Sparsam: nur das Noetige, kurze Stellen (z.B. "450 Betten", "zu 80 %").
     Farbe mit `"markerfarbe"`: `orange` (Standard), `rot`, `tuerkis`, `hellblau`, `lila`, `dunkelblau` (selten),
     `gelb` nur auf Wunsch, oder `"#RRGGBB"` - nie Schwarz. Deckkraft optional mit `"deckkraft": 50` (Prozent).
     `"unterstreiche"` (Stiftstrich unter dem Text) nur, wenn ausdruecklich Unterstreichen verlangt ist.
   - **Farbe** (`"farbe"`): `"blau"` (#1447FF) oder `"schwarz"` (#000000, Standard) - selbst entscheiden.
     Blau, wenn sich die Markierung vom schwarzen Druck abheben soll (Kreuz/Kreis auf gedruckten Buchstaben,
     Unterstreichungen); schwarz z.B. fuer Kreuze in leeren Kaestchen. Bei Textfeldern ist `farbe` die Schriftfarbe
     (Antworttext normal ohne Farbe lassen).
   - Unklare Felder (Linien, Lueckentexte, ungewoehnliche Felder) -> Nutzer mit Vorschlaegen fragen.

   `zelle` = [Tabelle, Zeile, Spalte] aus `info`; `rect` = [x0, oben, x1, unten] in PDF-Punkten.
   Schriftgroesse sonst NICHT angeben (automatisch 7, nur wenn noetig bis 5). Optional `"bold": true`, `"align": "links"`.
4. `python3 scripts/pdf_note.py fill <datei.pdf|datei.sdocx> /tmp/antworten.json <ausgabe.sdocx>`
   - Eingabe .pdf: neue Notiz, jede nicht-leere PDF-Seite untereinander (leere Seiten fallen weg).
   - Eingabe .sdocx: vorhandene Samsung-Notiz (mit importierter PDF) wird ergaenzt, auch mehrseitige
     Notizen (Seitenmodus); `seite` = PDF-Seite wie in `info`.
   - Steht bei einem Eintrag `WARNUNG`: Antwort kuerzer formulieren und neu erzeugen.
   - `UEBERSPRUNGEN, dort steht schon ...`: dort hat der Nutzer etwas eingetragen oder die Nummer ist falsch -> pruefen.
   - `NOCH LEER sind die Luecken [...]`: fehlende Antworten ergaenzen und neu erzeugen, bis die Meldung weg ist
     (ausser die Stelle ist gar kein Antwortfeld, z.B. Name/Datum).
   - Immer von der **urspruenglichen** Datei des Nutzers aus neu erzeugen, nicht von der eigenen Ausgabe.
5. **Kontrolle (Pflicht):** `python3 scripts/pdf_note.py vorschau <ausgabe.sdocx> <seite> /tmp/vorschau1.png`
   fuer jede ausgefuellte Seite und das Bild ansehen. Jede Antwort muss neben/unter ihrer Aufgabe stehen und
   darf keinen gedruckten Text und keine andere Antwort ueberdecken; Kreuze/Kreise muessen auf dem richtigen
   Buchstaben sitzen. Sonst JSON korrigieren und Schritt 4 wiederholen.

### b) Notiz ohne PDF (Lernzettel, Zusammenfassung) -> `scripts/text_note.py`
`python3 scripts/text_note.py /tmp/notiz.json <ausgabe.sdocx>`; Format im Dateikopf von `scripts/text_note.py`,
Beispiel `beispiele/lernzettel.json`. Fliesstext Groesse 7 (Standard), Ueberschriften 11-12 fett,
Listen (`punkt`/`nummer`/`check`/`check_erledigt`), Markierungen, freie Textfelder, Bilder (`"datei"` = Pfad
zu einem PNG/JPG in der Sandbox, z.B. ein Upload).

## 3. Ausgabe
- Datei mit sprechendem Namen nach `/mnt/user-data/outputs/<name>.sdocx` schreiben (Ordner ggf. anlegen) und
  dem Nutzer als Download-Datei bereitstellen (falls es ein Werkzeug zum Praesentieren von Dateien gibt, damit).
- Bei einer .sdocx des Nutzers den Dateinamen aendern (z.B. "... ausgefuellt"), das Original bleibt unberuehrt.
- Kurz sagen, was ausgefuellt wurde und wo Unsicherheiten sind.
- Hinweis fuer den Nutzer beim ersten Mal: Datei auf dem Tablet herunterladen und mit Samsung Notes oeffnen.

## 4. Grenzen (ehrlich sagen)
- Stiftstriche: Kreuze, Kreise, Unterstreichungen, Textmarker; freie Handschrift (Woerter) ist nicht eingebaut.
- Notizen mit eigener Handschrift des Nutzers: neue Striche gehen, sind dort aber noch nicht am Geraet bestaetigt.
- PDFs mit mehr als 2 Seiten sind noch nicht am Geraet bestaetigt - dem Nutzer sagen.
- Luecken-Erkennung braucht numpy; Linien, die in Bildern/grauen Flaechen liegen, werden evtl. nicht gefunden.
- Ohne pdfplumber keine automatische Tabellenerkennung (dann `rect`).
