# CSVDings v1.1

Eigenständiger CSV-Converter als Single-File-EXE (`CSVDings.exe`, gebaut mit PyInstaller `--onefile`).
Nur Python-Standardbibliothek (`tkinter`, `sqlite3`, `csv`, `json`, `webbrowser`) + optional `pillow` für scharfes Splash-Logo.

## Neu in diesem Paket
- **EXE-Icon & Titelleisten-Icon:** Nutzt `csvpiep.ico` aus dem Repository-Root (wird per PyInstaller gebündelt).
- **3-Sekunden-Startpopup (Splash Screen):** Zentriertes Fenster beim Start mit Logo, Titel und klickbarem Link zu den `*Dings`-Repositories (aus `repositorys.txt`).

## Funktionen
- **CSV-Import mit Auto-Erkennung:** Trennzeichen (`;`, `,`, `	`) und Codierung (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`, `utf-16`), bereinigt überhängende Leerspalten.
- **Format- & Abweichungsanzeige:** Zeigt das erkannte Quellformat direkt neben den Export-Feldern; Abweichungen vom Standard (`;` / `utf-8-sig`) werden rot eingerahmt.
- **Spaltenmanager:** Klick-Checkboxen (`☑`/`☐`), Reihenfolge verschieben (`↑ Hoch` / `↓ Runter`), Export-Namen ändern (`Umbenennen…`), Schutz bei fehlenden/neuen Spalten (z. B. SAP-Vorexporte).
- **Datensatz-Auswahl:** Filter, Klick-Checkboxen, `Leertaste` und Massenaktionen – nur markierte Zeilen fließen in den Export.
- **Vorlagenmanager:** Laden, **Überschreiben**, **Neu speichern…** und **Löschen** (synchron in `templates.json` und `csvdings.db`).
- **Export:** Speicherdialog (`asksaveasfilename`), `UnicodeEncodeError`-Fallback auf `utf-8-sig` und Export-Protokoll in `export_runs`.

## Speicherort
- `%LOCALAPPDATA%\CSVDings\templates.json`
- `%LOCALAPPDATA%\CSVDings\csvdings.db`

## Build
Lokal (Windows):
```bat
build_exe.bat
```
GitHub Actions:
- Workflow `.github/workflows/build-csvc.yml` (über `workflow_dispatch` optional mit `console_mode: true` für Diagnose).
