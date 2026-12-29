from __future__ import annotations

import datetime
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

APP_NAME = "DokuDings"
APP_VERSION = "v2.0"
DEFAULT_DB_NAME = "me.db"
DEFAULT_DATA_DB_NAME = "data.db"
PORTABLE_MARKER = "portable.txt"
DEFAULT_BACKUP_KEEP = 15

KUNDEN_EXTRA_COLUMNS: dict[str, str] = {
    "extern_key": "TEXT UNIQUE",
    "firma": "TEXT DEFAULT ''",
    "person": "TEXT DEFAULT ''",
    "abteilung": "TEXT DEFAULT ''",
    "strasse": "TEXT DEFAULT ''",
    "plz": "TEXT DEFAULT ''",
    "ort": "TEXT DEFAULT ''",
    "region": "TEXT DEFAULT ''",
    "telefon": "TEXT DEFAULT ''",
    "mail": "TEXT DEFAULT ''",
    "klasse_code": "INTEGER DEFAULT 1",
    "kategorie": "TEXT DEFAULT ''",
    "sendung_aktiv": "INTEGER DEFAULT 1",
    "alter_preis": "REAL DEFAULT 0",
    "kostensteigerung_pct": "REAL DEFAULT 0",
    "steigerung_prozent": "REAL DEFAULT 0",
    "neuer_preis": "REAL DEFAULT 0",
    "differenz": "REAL DEFAULT 0",
    "hinweis": "TEXT DEFAULT ''",
}


def get_app_root() -> Path:
    """Liefert den Programmordner (funktioniert als .py und als PyInstaller --onedir/--onefile)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def is_dir_writable(path: Path) -> bool:
    """Prüft sicher, ob in einen Ordner geschrieben werden darf (z. B. C:\Programme vs. USB-Stick)."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".dokudings_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def is_portable_mode() -> bool:
    """Prüft, ob der portable Modus über portable.txt im Programmordner aktiviert ist."""
    return (get_app_root() / PORTABLE_MARKER).exists()


def enable_portable_mode(target_dir: Path | None = None) -> Path:
    """Erstellt den portable.txt-Marker im Ziel- bzw. Programmordner."""
    root = target_dir or get_app_root()
    marker = root / PORTABLE_MARKER
    marker.write_text(
        "DokuDings Portable-Modus aktiv.\n"
        "Einstellungen (bootstrap.json), Log (pc.log) und Standard-me.db liegen in diesem Ordner.\n",
        encoding="utf-8",
    )
    return marker


def get_local_state_dir() -> Path:
    """Liefert den Ordner für bootstrap.json & pc.log.

    - Portable-Modus: direkt im Programmordner (falls beschreibbar)
    - Standard-/Team-Modus: %LOCALAPPDATA%\DokuDings
    """
    if is_portable_mode():
        root = get_app_root()
        if is_dir_writable(root):
            return root
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home()
    cfg_dir = base / APP_NAME
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir


def get_bootstrap_path() -> Path:
    return get_local_state_dir() / "bootstrap.json"


def get_log_path() -> Path:
    return get_local_state_dir() / "pc.log"


def needs_first_run() -> bool:
    """True, wenn noch keine bootstrap.json existiert."""
    return not get_bootstrap_path().exists()


def load_bootstrap() -> dict[str, Any]:
    path = get_bootstrap_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            return {}
    return {}


def save_bootstrap(data: dict[str, Any]) -> None:
    path = get_bootstrap_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def resolve_default_dirs() -> tuple[Path, Path]:
    """Liefert (data_dir, images_dir).

    Legt Ordner nicht blind in schreibgeschützten Programmordnern an.
    """
    cfg = load_bootstrap()
    mode = cfg.get("mode", "portable" if is_portable_mode() else "standard")
    base = get_app_root() if mode == "portable" else get_local_state_dir()
    data_dir = base / "data"
    images_dir = base / "images"
    if is_dir_writable(base):
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            images_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return data_dir, images_dir


def resolve_me_db_path() -> Path:
    """Liefert den Pfad zu me.db (aus bootstrap.json oder Standard-Ablage)."""
    cfg = load_bootstrap()
    custom = cfg.get("me_db_path")
    if isinstance(custom, str) and custom.strip():
        return Path(custom.strip())
    if is_portable_mode():
        root = get_app_root()
        if is_dir_writable(root):
            return root / DEFAULT_DB_NAME
    return get_local_state_dir() / DEFAULT_DB_NAME


def connect_sqlite(db_path: Path, timeout: float = 15.0) -> sqlite3.Connection:
    """Öffnet eine SQLite-Verbindung mit sinnvollen Timeouts und Foreign Keys."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=timeout)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_me_db(db_path: Path | None = None) -> Path:
    """Initialisiert me.db für App-Konfiguration und Verlauf."""
    target = db_path or resolve_me_db_path()
    conn = connect_sqlite(target)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS run_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT ''
                )
                """
            )
    finally:
        conn.close()
    return target


def init_data_db(db_path: Path) -> Path:
    """Initialisiert data.db für Kunden-/Stammdaten und Preise."""
    conn = connect_sqlite(db_path)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kunden (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kundennummer TEXT UNIQUE,
                    name TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                )
                """
            )
            existing = {str(r["name"]) for r in conn.execute("PRAGMA table_info(kunden)").fetchall()}
            for col_name, col_def in KUNDEN_EXTRA_COLUMNS.items():
                if col_name not in existing:
                    conn.execute(f"ALTER TABLE kunden ADD COLUMN {col_name} {col_def};")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kunden_preise (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kunde_id INTEGER NOT NULL,
                    gueltig_ab TEXT NOT NULL DEFAULT '',
                    preis REAL NOT NULL DEFAULT 0,
                    bemerkung TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (kunde_id) REFERENCES kunden(id) ON DELETE CASCADE
                )
                """
            )
    finally:
        conn.close()
    return db_path
