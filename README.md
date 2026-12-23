# Claude writes Samsung Notes

**Claude schreibt echte Samsung-Notes-Dateien selbst** – nicht nur lesen, sondern neue Notizen erstellen und PDFs ausfüllen.

**Deutsch** · [English](#english)

> **Inoffiziell.** Dieses Projekt steht in keiner Verbindung zu Samsung und wird von Samsung weder unterstützt noch geprüft. „Samsung“, „Galaxy“ und „Samsung Notes“ sind Marken der Samsung Electronics Co., Ltd. Das Dateiformat `.sdocx` ist nicht offiziell dokumentiert; die Werkzeuge beruhen auf eigener Analyse von Beispieldateien.

Ein [Claude-Code](https://claude.com/claude-code)-Skill, mit dem Claude **echte Samsung-Notes-Dateien (`.sdocx`)** erzeugt. Du öffnest sie auf deinem Galaxy-Tablet oder -Handy direkt in Samsung Notes und kannst dort alles weiter bearbeiten.

## Was es kann

- **PDFs und Arbeitsblätter ausfüllen:** Die PDF wird wie beim Import in Samsung Notes als Hintergrund eingebettet. Antworten landen als Textfelder genau in den Tabellenzellen.
- **Ankreuzen mit echten Stiftstrichen:** Kreuze, Haken, Kreise, Rahmen, Unter- und Durchstreichen sowie Pfeile bestehen aus echten Strichen des Standardstifts und lassen sich mit dem Radierer entfernen.
- **Textmarker:** Textstellen der PDF oder eigene Antworten werden mit dem echten (radierbaren) Markierer hervorgehoben, in sieben Farben.
- **Lernzettel und Notizen ohne PDF:** Fließtext, Überschriften, Fett/Kursiv/Unterstrichen, Farben, Markierungen, Aufzählungen, nummerierte Listen, Checklisten, freie Textfelder und Bilder.
- **Vorhandene Notizen ergänzen:** Eine Samsung-Notiz mit importierter PDF kann um Textfelder erweitert werden.
- Textfelder werden so bemessen, dass der Text knapp hineinpasst.

## Installation

Voraussetzungen: [Claude Code](https://claude.com/claude-code) (Desktop-App oder CLI), Python 3.10 oder neuer, Git.

```bash
git clone https://github.com/MonsieurFinn/claude-writes-samsung-notes.git ~/.claude/skills/samsung-notes
pip install -r ~/.claude/skills/samsung-notes/requirements.txt
```

Unter Windows ist `~` dein Benutzerordner, also `C:\Users\<Name>\.claude\skills\samsung-notes`.

Danach Claude Code neu starten. Der Skill heißt `samsung-notes`.

## Für normale claude.ai-Chats

Ohne Claude Code geht es mit dem Paket im Ordner [`claude-ai/`](claude-ai/README.md): ZIP herunterladen ([samsung-notes.zip](https://github.com/MonsieurFinn/claude-writes-samsung-notes/releases/latest/download/samsung-notes.zip)) und auf claude.ai unter **Anpassen → Skills** hochladen. Die Anleitung steht dort.

## Benutzung

- Schreib z. B. „Mach mir einen Lernzettel zur Photosynthese **als Samsung Notiz**“. Claude erzeugt eine `.sdocx`-Datei im Ordner `ausgaben/` deines Arbeitsordners.
- Schick eine PDF mit „Füll das aus“. Claude fragt, ob du es als Samsung-Notiz möchtest.
- Ein- und ausschalten: `/samsung-notes aus` und `/samsung-notes an`.
- Die Datei aufs Gerät bringen, z. B. per Remote Control von Claude Code, Cloud-Speicher oder USB. Dann in Samsung Notes öffnen.

Zum Ausprobieren ohne Claude:

```bash
cd ~/.claude/skills/samsung-notes
python tools/text_note.py beispiele/lernzettel.json lernzettel.sdocx
python tools/pdf_note.py info beispiele/arbeitsblatt.pdf
python tools/pdf_note.py fill beispiele/arbeitsblatt.pdf beispiele/arbeitsblatt_antworten.json arbeitsblatt.sdocx
```

## Grenzen

- **Inoffizielles Format:** Ein Update von Samsung Notes kann die Dateien unlesbar machen. Getestet mit Samsung Notes auf einem Galaxy-Tablet (Stand November 2026).
- **Keine freie Handschrift:** Stiftstriche gibt es nur als Formen (Kreuz, Haken, Kreis, Rahmen, Linien, Pfeile) und Textmarker, keine geschriebenen Wörter.
- PDFs mit **mehr als 2 Seiten** sind noch nicht auf dem Gerät bestätigt.
- Läuft nur dort, wo Claude lokale Python-Skripte ausführen darf (Claude Code). Für die Weboberfläche claude.ai ist dieses Paket nicht gedacht.
- Kein Schreiben in Samsung Cloud; die Dateien werden lokal erzeugt.

## Aufbau

| Pfad | Inhalt |
|---|---|
| `SKILL.md` | Anleitung für Claude |
| `tools/sdocx.py` | Lesen und Schreiben des `.sdocx`-Formats |
| `tools/pdf_note.py` | PDF → Notiz mit Textfeldern und Kreuzen |
| `tools/text_note.py` | Notiz aus Text, Listen, Textfeldern, Bildern |
| `tools/strokes.py` | Echte Stiftstriche (Kreuze und Formen) |
| `tools/layout.py` | Größe von Textfeldern berechnen |
| `tools/selbsttest.py` | Selbsttest ohne Tablet (`python tools/selbsttest.py`) |
| `vorlagen/` | Neutrale Vorlagen, aus denen die Werkzeuge bauen |
| `beispiele/` | Beispiel-Arbeitsblatt und JSON-Dateien |
| `claude-ai/` | Paket für normale claude.ai-Chats (Inhalt der ZIP) |
| `fonts/` | Noto Sans für die Textbreiten-Messung (SIL OFL 1.1); optional `Roboto-Regular.ttf` und `Roboto-Bold.ttf` selbst hineinlegen, dann misst der Textmarker genauer |

## Lizenz

MIT, siehe [LICENSE](LICENSE). Die Schriften in `fonts/` stehen unter der SIL Open Font License 1.1 ([fonts/OFL.txt](fonts/OFL.txt)).

---

<a name="english"></a>
# Claude writes Samsung Notes (English)

**Claude creates real Samsung Notes files itself** – not just reading them, but writing new notes and filling in PDFs.

> **Unofficial.** This project is not affiliated with, endorsed by or reviewed by Samsung. "Samsung", "Galaxy" and "Samsung Notes" are trademarks of Samsung Electronics Co., Ltd. The `.sdocx` file format is not officially documented; these tools are based on independent analysis of sample files.

A [Claude Code](https://claude.com/claude-code) skill that lets Claude create **real Samsung Notes files (`.sdocx`)**. Open them on your Galaxy tablet or phone in Samsung Notes and keep editing there.

The skill's instructions and messages are in German, but Claude will answer you in your own language.

## Features

- **Fill in PDFs and worksheets:** the PDF is embedded as a background just like a Samsung Notes import. Answers are placed as text boxes inside the table cells.
- **Real pen-stroke check marks:** crosses, ticks, circles, boxes, underline/strike-through and arrows are real strokes of the default pen and can be erased with the eraser.
- **Highlighter:** text in the PDF or your own answers can be highlighted with the real (erasable) highlighter, in seven colours.
- **Study notes without a PDF:** body text, headings, bold/italic/underline, colours, highlights, bullet and numbered lists, checklists, free text boxes and images.
- **Extend existing notes:** a Samsung note with an imported PDF can get extra text boxes.
- Text boxes are sized to fit their text tightly.

## Installation

Requirements: [Claude Code](https://claude.com/claude-code) (desktop app or CLI), Python 3.10 or newer, Git.

```bash
git clone https://github.com/MonsieurFinn/claude-writes-samsung-notes.git ~/.claude/skills/samsung-notes
pip install -r ~/.claude/skills/samsung-notes/requirements.txt
```

On Windows, `~` is your user folder, e.g. `C:\Users\<name>\.claude\skills\samsung-notes`. Restart Claude Code afterwards. The skill is called `samsung-notes`.

## For regular claude.ai chats

Without Claude Code, use the package in [`claude-ai/`](claude-ai/README.md): download [samsung-notes.zip](https://github.com/MonsieurFinn/claude-writes-samsung-notes/releases/latest/download/samsung-notes.zip) and upload it on claude.ai under **Customize → Skills**.

## Usage

- Ask e.g. "Make me a summary of photosynthesis **as a Samsung note**". Claude writes a `.sdocx` file to `ausgaben/` in your working folder.
- Send a PDF and ask Claude to fill it in. Claude asks whether you want it as a Samsung note.
- Turn the skill off and on with `/samsung-notes aus` and `/samsung-notes an`.
- Copy the file to your device (Claude Code Remote Control, cloud storage, USB) and open it in Samsung Notes.

## Limitations

- **Unofficial format:** a Samsung Notes update may break compatibility. Tested with Samsung Notes on a Galaxy tablet (November 2026).
- **No free handwriting:** pen strokes are limited to shapes (cross, tick, circle, box, lines, arrows) and the highlighter, no written words.
- PDFs with **more than 2 pages** are not yet confirmed on a device.
- Needs an environment where Claude can run local Python scripts (Claude Code). Not intended for the claude.ai web interface.
- Files are created locally; nothing is uploaded to Samsung Cloud.

## License

MIT, see [LICENSE](LICENSE). The fonts in `fonts/` are licensed under the SIL Open Font License 1.1 ([fonts/OFL.txt](fonts/OFL.txt)). Optional: put `Roboto-Regular.ttf` and `Roboto-Bold.ttf` into `fonts/` for a more precise highlighter width.
