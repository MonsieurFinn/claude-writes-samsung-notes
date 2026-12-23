# Samsung Notes für normale claude.ai-Chats

**Deutsch** · [English](#english)

Diese Fassung des Skills läuft direkt auf **claude.ai** (Browser, Desktop-App, Handy- und Tablet-App), ohne Claude Code. Claude erstellt die `.sdocx`-Datei zum Herunterladen, du öffnest sie in Samsung Notes.

## Installation
1. ZIP herunterladen: [samsung-notes.zip](https://github.com/MonsieurFinn/claude-writes-samsung-notes/releases/latest/download/samsung-notes.zip). Nicht entpacken.
2. Auf claude.ai **Einstellungen → Funktionen** öffnen und **„Code-Ausführung und Dateierstellung“** einschalten. Skills gibt es ab dem Pro-Tarif.
3. **Anpassen → Skills** öffnen (https://claude.ai/customize/skills), dann **„+“ → „Skill erstellen“ → „Skill hochladen“** und die ZIP auswählen.
4. Falls der Skill aus ist: einschalten.

## Ausprobieren
- „Mach mir einen Lernzettel zur Photosynthese im Samsung-Notes-Stil.“
- PDF-Arbeitsblatt anhängen: „Füll das als Samsung Notiz aus.“
- Oder im Eingabefeld `/` tippen und **samsung-notes** wählen.

Ein- und ausschalten geht unter **Anpassen → Skills** über den Schalter beim Skill.

## Was diese Fassung zusätzlich kann
- Schreiblinien („……“ und „____“) auch auf eingescannten Blättern finden und ausfüllen.
- Vorhandene Einträge in einer Notiz lesen und nicht überschreiben.
- Melden, welche Lücken noch leer sind.

## Grenzen
- Inoffiziell, nicht von Samsung. Das Dateiformat kann sich mit Updates ändern.
- Ob alles in deinem claude.ai-Konto genauso läuft (z. B. ob `pdfplumber` verfügbar ist), hängt von der Sandbox ab. Ohne `pdfplumber` gehen nur Einträge mit `rect`.
- Der Ordner `samsung-notes/` hier ist der Inhalt der ZIP. Eigene ZIP bauen: den Ordner `samsung-notes` selbst (nicht seinen Inhalt) zippen.

---

<a name="english"></a>
## English

This version runs directly on **claude.ai** (browser, desktop and mobile apps) without Claude Code. Claude creates a `.sdocx` file to download; open it in Samsung Notes.

1. Download [samsung-notes.zip](https://github.com/MonsieurFinn/claude-writes-samsung-notes/releases/latest/download/samsung-notes.zip) (do not unzip).
2. On claude.ai open **Settings → Capabilities** and turn on **"Code execution and file creation"** (Pro plan or higher).
3. Open **Customize → Skills**, then **"+" → "Create skill" → "Upload a skill"** and pick the ZIP.
4. Ask e.g. "Make a study sheet about photosynthesis as a Samsung note."

Unofficial, not affiliated with Samsung.
