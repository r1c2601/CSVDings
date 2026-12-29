# CSVDings

Eigenständiger CSV-Converter mit Vorlagenmanager, Spaltenzuordnung, Datenvorschau und Export-Historie (reine Python-Standardbibliothek für den Kern, optional `Pillow` für Icon/Splash).

## Funktionen

- **Auto-Erkennung beim Laden:** Erkennt Encoding (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`, `utf-16`) und Trennzeichen (`;`, `,`, `\t`), trimmt überhängende Leerspalten am Zeilenende und macht doppelte Kopfzeilen eindeutig.
- **Spalten-Studio:** Spalten aktivieren/deaktivieren, verschieben (`↑ Hoch` / `↓ Runter`), umbenennen und **Leerspalten** (`+ Leerspalte…`) einfügen.
- **Schutz beim Re-Import (`id`-Spalte):** Ausgeblendete oder als Leerspalte geführte `id`-Spalten helfen dabei, beim Re-Import in Zielsysteme keine alten Primärschlüssel versehentlich zu überschreiben. Bei Systemen mit `UPSERT` sollte stattdessen ein fachlicher Schlüssel (z. B. Kundennummer oder E-Mail) genutzt werden.
- **Abweichungswarnung:** Weicht der gewählte Export-Trenner oder das Encoding vom Standard (`;` / `utf-8-sig`) ab, wird dies visuell hervorgehoben.
- **Vorlagen & Protokoll:** Speichert Vorlagen parallel in `templates.json` und `csvdings.db` (inkl. `export_runs`-Historie) unter `%LOCALAPPDATA%\CSVDings`.
- **Encoding-Fehlerhandling:** Warnt bei Zeichen, die im Ziel-Encoding nicht darstellbar sind, und bietet den Wechsel auf `utf-8-sig` an.

## Projektstruktur

- `csvdings.py` – GUI, CSV-Parser, `TemplateStore`, Vorlagen- & Export-Logik
- `csvpiep.ico` / `csvpiep.png` – optionales App-Icon und Splash-Screen
- `repositorys.txt` – optionaler Link-Eintrag für den Startbildschirm

## Start & Build

```bash
python csvdings.py


---

## README (English)

```markdown
# CSVDings

Standalone CSV converter with template management, column mapping, data preview, and export history (built on the Python standard library, with optional `Pillow` support for icon and splash rendering).

## Features

- **Automatic Detection on Load:** Detects encodings (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`, `utf-16`) and delimiters (`;`, `,`, `\t`), trims trailing empty header columns, and deduplicates duplicate headers.
- **Column Studio:** Toggle columns, reorder them (`↑ Hoch` / `↓ Runter`), rename aliases, and insert **blank columns** (`+ Leerspalte…`).
- **Re-Import Guard (`id` Columns):** Turning an `id` column into a blank/omitted column helps prevent accidental primary-key overwrites during re-imports. For `UPSERT` workflows, rely on a natural/business key (such as customer number or email) instead.
- **Format Deviation Highlighting:** Visually flags export delimiters or encodings that differ from the defaults (`;` / `utf-8-sig`).
- **Templates & Audit Log:** Persists templates in both `templates.json` and `csvdings.db` (including `export_runs`) under `%LOCALAPPDATA%\CSVDings`.
- **Encoding Safeguard:** Prompts before failing if characters cannot be encoded in the target charset and offers switching to `utf-8-sig`.

## Project Structure

- `csvdings.py` – GUI, CSV reader, `TemplateStore`, template persistence, and export logging
- `csvpiep.ico` / `csvpiep.png` – optional application icon and splash image
- `repositorys.txt` – optional repository URL entry for the splash screen

## Run & Build

```bash
python csvdings.py


pyinstaller --onefile --windowed --name CSVDings csvdings.py
