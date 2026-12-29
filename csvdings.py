from __future__ import annotations

import csv
import datetime
import json
import os
import sqlite3
import sys
import tkinter as tk
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

APP_NAME = "CSVDings"
APP_VERSION = "v1.2"
FOOTER_TEXT = "Designed by 🔨"
ICON_FILENAME = "csvpiep.ico"
SPLASH_IMAGE_FILENAME = "csvpiep.png"
SPLASH_DURATION_MS = 5000
DEFAULT_REPO_URL = "https://github.com/"

DEFAULT_DELIMITER = ";"
DEFAULT_ENCODING = "utf-8-sig"
DEFAULT_INCLUDE_HEADER = True

DELIMITER_CHOICES = [";", ",", "\t"]
ENCODING_CHOICES = ["utf-8-sig", "utf-8", "cp1252", "latin-1", "utf-16"]


def resource_path(filename: str) -> Path:
    """Findet gebündelte Ressourcen sowohl im Skript-Ordner als auch in der PyInstaller-EXE."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / filename)
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / filename)
    script_dir = Path(__file__).resolve().parent
    candidates.append(script_dir / filename)
    candidates.append(Path.cwd() / filename)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return script_dir / filename


def get_repo_url() -> str:
    """Liest den ersten gültigen Repo-Link aus repositorys.txt (ohne Platzhalter), sonst GitHub."""
    repo_file = resource_path("repositorys.txt")
    if repo_file.exists():
        try:
            for line in repo_file.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if "=" in stripped:
                    _, url = stripped.split("=", 1)
                    url = url.strip()
                    if url.startswith("http") and "<dein-user>" not in url:
                        return url
        except Exception:
            pass
    return DEFAULT_REPO_URL


def get_app_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    target = base / APP_NAME
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_templates_json_path() -> Path:
    return get_app_data_dir() / "templates.json"


def get_db_path() -> Path:
    return get_app_data_dir() / "csvdings.db"


def connect_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db(db_path: Path) -> None:
    conn = connect_db(db_path)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS templates (
                    name TEXT PRIMARY KEY,
                    delimiter TEXT NOT NULL DEFAULT ';',
                    encoding TEXT NOT NULL DEFAULT 'utf-8-sig',
                    include_header INTEGER NOT NULL DEFAULT 1,
                    source_delimiter TEXT NOT NULL DEFAULT ';',
                    source_encoding TEXT NOT NULL DEFAULT 'utf-8-sig',
                    columns_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(templates)").fetchall()}
            if "source_delimiter" not in cols:
                conn.execute("ALTER TABLE templates ADD COLUMN source_delimiter TEXT NOT NULL DEFAULT ';'")
            if "source_encoding" not in cols:
                conn.execute("ALTER TABLE templates ADD COLUMN source_encoding TEXT NOT NULL DEFAULT 'utf-8-sig'")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS export_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    source_csv TEXT NOT NULL,
                    target_csv TEXT NOT NULL,
                    template_name TEXT NOT NULL DEFAULT '',
                    exported_rows INTEGER NOT NULL,
                    exported_cols INTEGER NOT NULL
                )
                """
            )
    finally:
        conn.close()


@dataclass
class ColumnSpec:
    source: str
    alias: str
    enabled: bool = True
    missing: bool = False
    blank: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "source": self.source,
            "alias": self.alias,
            "enabled": self.enabled,
        }
        if self.blank:
            payload["blank"] = True
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ColumnSpec":
        is_blank = bool(data.get("blank", False))
        src = str(data.get("source") or "")
        alias = str(data.get("alias") or ("Leerspalte" if is_blank else src))
        return cls(
            source=src,
            alias=alias,
            enabled=bool(data.get("enabled", True)),
            missing=False,
            blank=is_blank,
        )


def display_delimiter(delim: str) -> str:
    return "\t" if delim == "\t" else delim


def parse_delimiter_choice(val: str) -> str:
    return "\t" if val == "\t" else (val or DEFAULT_DELIMITER)


def detect_delimiter(sample: str) -> str:
    counts = {
        ";": sample.count(";"),
        ",": sample.count(","),
        "\t": sample.count("\t"),
    }
    best = max(counts.items(), key=lambda kv: kv[1])
    return best[0] if best[1] > 0 else DEFAULT_DELIMITER


def read_csv_file(path: Path) -> tuple[list[str], list[dict[str, str]], str, str]:
    raw_bytes = path.read_bytes()
    used_encoding = DEFAULT_ENCODING
    text = ""
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1", "utf-16"):
        try:
            text = raw_bytes.decode(enc)
            used_encoding = enc
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw_bytes.decode("utf-8", errors="replace")
        used_encoding = "utf-8"

    sample = text[:4096]
    delimiter = detect_delimiter(sample)

    lines = text.splitlines()
    if not lines:
        return [], [], delimiter, used_encoding

    reader = csv.reader(lines, delimiter=delimiter)
    raw_headers = next(reader, [])
    while raw_headers and not raw_headers[-1].strip():
        raw_headers.pop()

    headers: list[str] = []
    seen: dict[str, int] = {}
    for idx, h in enumerate(raw_headers, start=1):
        clean = h.strip() or f"Spalte_{idx}"
        if clean in seen:
            seen[clean] += 1
            clean = f"{clean}_{seen[clean]}"
        else:
            seen[clean] = 1
        headers.append(clean)

    rows: list[dict[str, str]] = []
    for r in reader:
        if not any((c or "").strip() for c in r):
            continue
        padded = list(r[: len(headers)]) + [""] * max(0, len(headers) - len(r))
        rows.append({h: (val or "").strip() for h, val in zip(headers, padded)})

    return headers, rows, delimiter, used_encoding


class TemplateStore:
    def __init__(self, json_path: Path, db_path: Path) -> None:
        self.json_path = json_path
        self.db_path = db_path
        init_db(self.db_path)
        self._bootstrap_from_json_if_needed()

    def _read_json(self) -> dict[str, Any]:
        if not self.json_path.exists():
            return {"version": 2, "last_template": "", "templates": {}}
        try:
            data = json.loads(self.json_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("templates"), dict):
                return data
        except Exception:
            pass
        return {"version": 2, "last_template": "", "templates": {}}

    def _write_json(self, data: dict[str, Any]) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        self.json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def _bootstrap_from_json_if_needed(self) -> None:
        data = self._read_json()
        templates = data.get("templates", {})
        if not templates:
            return
        conn = connect_db(self.db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM templates").fetchone()[0]
            if count == 0:
                with conn:
                    for name, tpl in templates.items():
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO templates(
                                name, delimiter, encoding, include_header,
                                source_delimiter, source_encoding, columns_json, updated_at
                            )
                            VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                name,
                                str(tpl.get("delimiter") or DEFAULT_DELIMITER),
                                str(tpl.get("encoding") or DEFAULT_ENCODING),
                                1 if tpl.get("include_header", True) else 0,
                                str(tpl.get("source_delimiter") or DEFAULT_DELIMITER),
                                str(tpl.get("source_encoding") or DEFAULT_ENCODING),
                                json.dumps(tpl.get("columns") or [], ensure_ascii=False),
                                str(tpl.get("updated_at") or datetime.datetime.now().isoformat(timespec="seconds")),
                            ),
                        )
        finally:
            conn.close()

    def list_names(self) -> list[str]:
        conn = connect_db(self.db_path)
        try:
            rows = conn.execute("SELECT name FROM templates ORDER BY name COLLATE NOCASE").fetchall()
            return [str(r["name"]) for r in rows]
        finally:
            conn.close()

    def get(self, name: str) -> dict[str, Any] | None:
        conn = connect_db(self.db_path)
        try:
            row = conn.execute("SELECT * FROM templates WHERE name = ?", (name,)).fetchone()
            if not row:
                return None
            keys = set(row.keys())
            return {
                "name": row["name"],
                "delimiter": row["delimiter"],
                "encoding": row["encoding"],
                "include_header": bool(row["include_header"]),
                "source_delimiter": row["source_delimiter"] if "source_delimiter" in keys else DEFAULT_DELIMITER,
                "source_encoding": row["source_encoding"] if "source_encoding" in keys else DEFAULT_ENCODING,
                "columns": json.loads(row["columns_json"] or "[]"),
                "updated_at": row["updated_at"],
            }
        finally:
            conn.close()

    def save(
        self,
        name: str,
        delimiter: str,
        encoding: str,
        include_header: bool,
        source_delimiter: str,
        source_encoding: str,
        columns: list[ColumnSpec],
    ) -> None:
        now = datetime.datetime.now().isoformat(timespec="seconds")
        cols_payload = [c.to_dict() for c in columns if not c.missing or c.blank]

        conn = connect_db(self.db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO templates(
                        name, delimiter, encoding, include_header,
                        source_delimiter, source_encoding, columns_json, updated_at
                    )
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(name) DO UPDATE SET
                        delimiter=excluded.delimiter,
                        encoding=excluded.encoding,
                        include_header=excluded.include_header,
                        source_delimiter=excluded.source_delimiter,
                        source_encoding=excluded.source_encoding,
                        columns_json=excluded.columns_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        name,
                        delimiter,
                        encoding,
                        1 if include_header else 0,
                        source_delimiter,
                        source_encoding,
                        json.dumps(cols_payload, ensure_ascii=False),
                        now,
                    ),
                )
        finally:
            conn.close()

        payload = self._read_json()
        payload["version"] = 2
        payload["last_template"] = name
        payload["templates"][name] = {
            "delimiter": delimiter,
            "encoding": encoding,
            "include_header": include_header,
            "source_delimiter": source_delimiter,
            "source_encoding": source_encoding,
            "columns": cols_payload,
            "updated_at": now,
        }
        self._write_json(payload)

    def delete(self, name: str) -> None:
        conn = connect_db(self.db_path)
        try:
            with conn:
                conn.execute("DELETE FROM templates WHERE name = ?", (name,))
        finally:
            conn.close()

        payload = self._read_json()
        payload["templates"].pop(name, None)
        if payload.get("last_template") == name:
            payload["last_template"] = ""
        self._write_json(payload)

    def log_export(
        self,
        source_csv: Path,
        target_csv: Path,
        template_name: str,
        rows_count: int,
        cols_count: int,
    ) -> None:
        conn = connect_db(self.db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO export_runs(created_at, source_csv, target_csv, template_name, exported_rows, exported_cols)
                    VALUES(?, ?, ?, ?, ?, ?)
                    """,
                    (
                        datetime.datetime.now().isoformat(timespec="seconds"),
                        str(source_csv),
                        str(target_csv),
                        template_name,
                        rows_count,
                        cols_count,
                    ),
                )
        finally:
            conn.close()


class CSVDingsApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} {APP_VERSION}")
        self.geometry("1260x760")
        self.minsize(960, 580)

        self._icon_path = resource_path(ICON_FILENAME)
        self._splash_path = resource_path(SPLASH_IMAGE_FILENAME)
        self._window_icon_img = None
        self._icon_status_note = ""
        self._apply_window_icon()

        self.store = TemplateStore(get_templates_json_path(), get_db_path())
        self.source_path: Path | None = None
        self.source_delimiter: str = DEFAULT_DELIMITER
        self.source_encoding: str = DEFAULT_ENCODING
        self.headers: list[str] = []
        self.rows: list[dict[str, str]] = []
        self.checked_indices: set[int] = set()
        self.filtered_indices: list[int] = []
        self.columns: list[ColumnSpec] = []
        self._splash_img = None

        self.v_template = tk.StringVar()
        self.v_delimiter = tk.StringVar(value=DEFAULT_DELIMITER)
        self.v_encoding = tk.StringVar(value=DEFAULT_ENCODING)
        self.v_header = tk.BooleanVar(value=DEFAULT_INCLUDE_HEADER)
        self.v_source_info = tk.StringVar(value="Quelle: —")
        self.v_search = tk.StringVar()
        status_text = f"Bereit · Ablage: {get_app_data_dir()}"
        if self._icon_status_note:
            status_text = f"{status_text} · {self._icon_status_note}"
        self.v_status = tk.StringVar(value=status_text)
        self.v_summary = tk.StringVar(value="0 markiert von 0 Zeilen")

        self._build_ui()
        self._refresh_template_combo()
        self._update_deviation_borders()
        self._show_splash_screen()

    def _apply_window_icon(self, target_win: tk.Misc | None = None) -> None:
        win = target_win if target_win is not None else self
        ico_applied = False
        ico_error = ""

        if self._icon_path.exists():
            try:
                if win is self:
                    self.iconbitmap(default=str(self._icon_path))
                else:
                    win.wm_iconbitmap(str(self._icon_path))
                ico_applied = True
            except Exception as exc:
                ico_error = str(exc)
                try:
                    win.wm_iconbitmap(str(self._icon_path))
                    ico_applied = True
                except Exception as exc2:
                    ico_error = str(exc2)
        else:
            ico_error = f"{ICON_FILENAME} nicht gefunden"

        if not ico_applied or not sys.platform.startswith("win"):
            try:
                from PIL import Image, ImageTk  # type: ignore

                src = self._splash_path if self._splash_path.exists() else self._icon_path
                if src.exists():
                    img = Image.open(src).convert("RGBA")
                    img = img.resize((32, 32), Image.Resampling.LANCZOS)
                    self._window_icon_img = ImageTk.PhotoImage(img)
                    win.iconphoto(True, self._window_icon_img)
            except Exception:
                if self._splash_path.exists():
                    try:
                        self._window_icon_img = tk.PhotoImage(file=str(self._splash_path))
                        win.iconphoto(True, self._window_icon_img)
                    except tk.TclError:
                        pass

        if ico_applied:
            self._icon_status_note = ""
        elif ico_error:
            self._icon_status_note = f"Icon-Hinweis: {ico_error}"

    def _load_splash_photo(self) -> tk.PhotoImage | None:
        """Lädt bevorzugt csvpiep.png für das Popup, sonst Fallback auf csvpiep.ico."""
        candidates = [p for p in (self._splash_path, self._icon_path) if p.exists()]
        for path in candidates:
            try:
                from PIL import Image, ImageTk  # type: ignore

                img = Image.open(path).convert("RGBA")
                img.thumbnail((190, 190), Image.Resampling.LANCZOS)
                return ImageTk.PhotoImage(img)
            except Exception:
                try:
                    photo = tk.PhotoImage(file=str(path))
                    while photo.width() > 220 or photo.height() > 220:
                        photo = photo.subsample(2, 2)
                    return photo
                except Exception:
                    continue
        return None

    def _show_splash_screen(self) -> None:
        self.withdraw()
        splash = tk.Toplevel(self)
        splash.overrideredirect(True)
        splash.attributes("-topmost", True)
        splash.configure(bg="#ffffff", highlightthickness=1, highlightbackground="#cbd5e1")
        self._apply_window_icon(splash)

        w, h = 420, 380
        sw = splash.winfo_screenwidth()
        sh = splash.winfo_screenheight()
        splash.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        footer = tk.Frame(splash, bg="#ffffff", padx=16, pady=8)
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Label(
            footer,
            text=FOOTER_TEXT,
            font=("Segoe UI", 8),
            fg="#64748b",
            bg="#ffffff",
        ).pack(side=tk.RIGHT)

        container = tk.Frame(splash, bg="#ffffff", padx=20, pady=16)
        container.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            container,
            text=f"{APP_NAME} {APP_VERSION}",
            font=("Segoe UI", 16, "bold"),
            fg="#1e3a8a",
            bg="#ffffff",
        ).pack(pady=(0, 10))

        self._splash_img = self._load_splash_photo()

        if self._splash_img is not None:
            tk.Label(container, image=self._splash_img, bg="#ffffff").pack(pady=(4, 12))
        else:
            tk.Label(
                container,
                text="CSV",
                font=("Segoe UI", 28, "bold"),
                fg="#2563eb",
                bg="#ffffff",
            ).pack(pady=(24, 24))

        tk.Label(
            container,
            text="Standalone CSV-Converter mit Vorlagenmanager",
            font=("Segoe UI", 9),
            fg="#475569",
            bg="#ffffff",
        ).pack(pady=(0, 10))

        repo_url = get_repo_url()
        link = tk.Label(
            container,
            text="→ Zu den *Dings-Repositories auf GitHub",
            font=("Segoe UI", 9, "underline"),
            fg="#2563eb",
            bg="#ffffff",
            cursor="hand2",
        )
        link.pack(pady=(0, 6))
        link.bind("<Button-1>", lambda _e: webbrowser.open(repo_url))

        def close_splash(_event: tk.Event | None = None) -> None:
            if splash.winfo_exists():
                splash.destroy()
            self.deiconify()
            self._apply_window_icon(self)
            self.after(60, lambda: self._apply_window_icon(self))
            self.lift()
            self.focus_force()

        splash.bind("<Button-1>", close_splash)
        splash.after(SPLASH_DURATION_MS, close_splash)

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(10, 8, 10, 4))
        top.pack(fill=tk.X)

        ttk.Button(top, text="CSV öffnen…", command=self._open_csv).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(top, text="Vorlage:").pack(side=tk.LEFT)
        self.cmb_templates = ttk.Combobox(top, textvariable=self.v_template, state="readonly", width=26)
        self.cmb_templates.pack(side=tk.LEFT, padx=(4, 4))
        self.cmb_templates.bind("<<ComboboxSelected>>", lambda _e: self._on_template_selected())

        self.btn_tpl_overwrite = ttk.Button(
            top, text="Überschreiben", command=self._overwrite_template, state=tk.DISABLED
        )
        self.btn_tpl_overwrite.pack(side=tk.LEFT, padx=2)
        ttk.Button(top, text="Neu speichern…", command=self._save_template_as).pack(side=tk.LEFT, padx=2)
        self.btn_tpl_delete = ttk.Button(top, text="Löschen", command=self._delete_template, state=tk.DISABLED)
        self.btn_tpl_delete.pack(side=tk.LEFT, padx=2)

        fmt = ttk.Frame(self, padding=(10, 2, 10, 6))
        fmt.pack(fill=tk.X)

        self.lbl_source_info = ttk.Label(
            fmt, textvariable=self.v_source_info, foreground="#374151", font=("Segoe UI", 9, "bold")
        )
        self.lbl_source_info.pack(side=tk.LEFT, padx=(0, 14))

        ttk.Separator(fmt, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14))

        ttk.Label(fmt, text="Export-Trenner:").pack(side=tk.LEFT, padx=(0, 4))
        self.delim_wrap = tk.Frame(fmt, bg="#cbd5e1", padx=2, pady=2)
        self.delim_wrap.pack(side=tk.LEFT, padx=(0, 12))
        self.cmb_delimiter = ttk.Combobox(
            self.delim_wrap, textvariable=self.v_delimiter, values=DELIMITER_CHOICES, width=5, state="readonly"
        )
        self.cmb_delimiter.pack()
        self.cmb_delimiter.bind("<<ComboboxSelected>>", lambda _e: self._update_deviation_borders())

        ttk.Label(fmt, text="Export-Encoding:").pack(side=tk.LEFT, padx=(0, 4))
        self.enc_wrap = tk.Frame(fmt, bg="#cbd5e1", padx=2, pady=2)
        self.enc_wrap.pack(side=tk.LEFT, padx=(0, 12))
        self.cmb_encoding = ttk.Combobox(
            self.enc_wrap, textvariable=self.v_encoding, values=ENCODING_CHOICES, width=11, state="readonly"
        )
        self.cmb_encoding.pack()
        self.cmb_encoding.bind("<<ComboboxSelected>>", lambda _e: self._update_deviation_borders())

        ttk.Checkbutton(fmt, text="Kopfzeile exportieren", variable=self.v_header).pack(side=tk.LEFT, padx=(0, 10))

        self.lbl_deviation = ttk.Label(fmt, text="", foreground="#b91c1c", font=("Segoe UI", 9))
        self.lbl_deviation.pack(side=tk.LEFT, padx=(4, 0))

        pane = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        col_frame = ttk.LabelFrame(pane, text="Export-Spalten (Reihenfolge & Namen)", padding=8)
        pane.add(col_frame, weight=1)

        col_btns = ttk.Frame(col_frame)
        col_btns.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(col_btns, text="↑ Hoch", command=lambda: self._move_column(-1)).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(col_btns, text="↓ Runter", command=lambda: self._move_column(1)).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(col_btns, text="Umbenennen…", command=self._rename_column).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(col_btns, text="An/Aus", command=self._toggle_column).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(col_btns, text="+ Leerspalte…", command=self._add_blank_column).pack(side=tk.LEFT)

        self.col_tree = ttk.Treeview(col_frame, columns=("use", "source", "alias"), show="headings", selectmode="browse")
        self.col_tree.heading("use", text="Export")
        self.col_tree.heading("source", text="Quelle")
        self.col_tree.heading("alias", text="Export-Name")
        self.col_tree.column("use", width=56, anchor=tk.CENTER, stretch=False)
        self.col_tree.column("source", width=140, anchor=tk.W)
        self.col_tree.column("alias", width=155, anchor=tk.W)
        self.col_tree.tag_configure("missing", foreground="#b91c1c")
        self.col_tree.tag_configure("blank", foreground="#6b7280")
        self.col_tree.pack(fill=tk.BOTH, expand=True)
        self.col_tree.bind("<Button-1>", self._on_col_tree_click)
        self.col_tree.bind("<Double-1>", lambda _e: self._rename_column())

        row_frame = ttk.LabelFrame(pane, text="Datensätze (Markierte fließen in den Export)", padding=8)
        pane.add(row_frame, weight=3)

        filter_bar = ttk.Frame(row_frame)
        filter_bar.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(filter_bar, text="Filter:").pack(side=tk.LEFT)
        ent_search = ttk.Entry(filter_bar, textvariable=self.v_search, width=28)
        ent_search.pack(side=tk.LEFT, padx=(4, 10))
        ent_search.bind("<KeyRelease>", lambda _e: self._apply_filter())

        ttk.Button(filter_bar, text="Alle markieren", command=self._check_all).pack(side=tk.LEFT, padx=2)
        ttk.Button(filter_bar, text="Markierung aufheben", command=self._uncheck_all).pack(side=tk.LEFT, padx=2)
        ttk.Button(filter_bar, text="Auswahl umschalten", command=self._toggle_selected_rows).pack(side=tk.LEFT, padx=2)

        wrap = ttk.Frame(row_frame)
        wrap.pack(fill=tk.BOTH, expand=True)
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)

        self.data_tree = ttk.Treeview(wrap, show="headings", selectmode="extended")
        self.data_tree.grid(row=0, column=0, sticky="nsew")
        self.data_tree.bind("<Button-1>", self._on_data_tree_click)
        self.data_tree.bind("<space>", self._on_space_toggle)

        ysb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=self.data_tree.yview)
        xsb = ttk.Scrollbar(wrap, orient=tk.HORIZONTAL, command=self.data_tree.xview)
        self.data_tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")

        bottom = ttk.Frame(self, padding=(10, 4, 10, 10))
        bottom.pack(fill=tk.X)

        ttk.Label(bottom, textvariable=self.v_summary, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        ttk.Button(bottom, text="Exportieren…", command=self._export_csv).pack(side=tk.RIGHT)

        footer_bar = ttk.Frame(self, padding=(10, 2, 10, 6))
        footer_bar.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Separator(footer_bar, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 4))
        ttk.Label(footer_bar, textvariable=self.v_status, foreground="#4b5563").pack(side=tk.LEFT)
        ttk.Label(footer_bar, text=FOOTER_TEXT, foreground="#555555").pack(side=tk.RIGHT)

    def _update_deviation_borders(self) -> None:
        delim = parse_delimiter_choice(self.v_delimiter.get())
        enc = self.v_encoding.get() or DEFAULT_ENCODING
        notes: list[str] = []

        if delim != DEFAULT_DELIMITER:
            self.delim_wrap.configure(bg="#dc2626")
            notes.append(f"Trenner ≠ Standard ({display_delimiter(DEFAULT_DELIMITER)})")
        else:
            self.delim_wrap.configure(bg="#cbd5e1")

        if enc != DEFAULT_ENCODING:
            self.enc_wrap.configure(bg="#dc2626")
            notes.append(f"Encoding ≠ Standard ({DEFAULT_ENCODING})")
        else:
            self.enc_wrap.configure(bg="#cbd5e1")

        self.lbl_deviation.configure(text=" · ".join(notes))

    def _sync_template_buttons(self) -> None:
        has_sel = bool(self.v_template.get().strip())
        state = tk.NORMAL if has_sel else tk.DISABLED
        self.btn_tpl_overwrite.configure(state=state)
        self.btn_tpl_delete.configure(state=state)

    def _refresh_template_combo(self, select_name: str | None = None) -> None:
        names = self.store.list_names()
        self.cmb_templates["values"] = names
        if select_name and select_name in names:
            self.v_template.set(select_name)
        elif self.v_template.get() not in names:
            self.v_template.set("")
        self._sync_template_buttons()

    def _on_template_selected(self) -> None:
        self._sync_template_buttons()
        self._apply_selected_template()

    def _open_csv(self) -> None:
        p = filedialog.askopenfilename(
            parent=self,
            title="CSV-Datei öffnen",
            filetypes=[("CSV-Dateien", "*.csv"), ("Alle Dateien", "*.*")],
        )
        if not p:
            return
        path = Path(p)
        try:
            headers, rows, delim, enc = read_csv_file(path)
        except Exception as exc:
            messagebox.showerror("Fehler beim Lesen", str(exc), parent=self)
            return

        self.source_path = path
        self.source_delimiter = delim
        self.source_encoding = enc
        self.headers = headers
        self.rows = rows
        self.checked_indices = set(range(len(rows)))
        self.v_source_info.set(f"Quelle: {enc} / '{display_delimiter(delim)}'")

        if not self.v_template.get().strip():
            self.v_delimiter.set(display_delimiter(delim))
            self.v_encoding.set(enc if enc in ENCODING_CHOICES else DEFAULT_ENCODING)
            self.columns = [ColumnSpec(source=h, alias=h, enabled=True) for h in headers]
        else:
            self._apply_selected_template()
            self._update_deviation_borders()
            self.v_status.set(
                f"Geladen: {path.name} ({len(rows)} Zeilen, {len(headers)} Spalten) · Vorlage „{self.v_template.get()}“ aktiv."
            )
            return

        self._update_deviation_borders()
        self._render_columns()
        self._rebuild_data_columns()
        self._apply_filter()
        self.v_status.set(
            f"Geladen: {path.name} ({len(rows)} Zeilen, {len(headers)} Spalten, Quelle: {enc} / '{display_delimiter(delim)}')"
        )

    def _render_columns(self) -> None:
        self.col_tree.delete(*self.col_tree.get_children())
        for idx, col in enumerate(self.columns):
            if col.blank:
                mark = "☑" if col.enabled else "☐"
                src_label = "[Leerspalte]"
                tags = ("blank",)
            elif col.missing:
                mark = "⚠"
                src_label = f"{col.source} (fehlt)"
                tags = ("missing",)
            else:
                mark = "☑" if col.enabled else "☐"
                src_label = col.source
                tags = ()
            self.col_tree.insert("", tk.END, iid=str(idx), values=(mark, src_label, col.alias), tags=tags)

    def _on_col_tree_click(self, event: tk.Event) -> None:
        region = self.col_tree.identify("region", event.x, event.y)
        col_id = self.col_tree.identify_column(event.x)
        row_id = self.col_tree.identify_row(event.y)
        if region == "cell" and col_id == "#1" and row_id:
            idx = int(row_id)
            if not self.columns[idx].missing or self.columns[idx].blank:
                self.columns[idx].enabled = not self.columns[idx].enabled
                self._render_columns()
                self.col_tree.selection_set(row_id)
                self._rebuild_data_columns()
                self._render_data_rows()

    def _selected_col_index(self) -> int | None:
        sel = self.col_tree.selection()
        return int(sel[0]) if sel else None

    def _add_blank_column(self) -> None:
        idx = self._selected_col_index()
        insert_pos = (idx + 1) if idx is not None else len(self.columns)
        alias = simpledialog.askstring(
            "Leerspalte hinzufügen",
            "Export-Name für die Leerspalte (z. B. Bemerkung, Freigabe):",
            initialvalue="Leerspalte",
            parent=self,
        )
        if alias is None:
            return
        clean_alias = alias.strip() or "Leerspalte"
        spec = ColumnSpec(source="", alias=clean_alias, enabled=True, missing=False, blank=True)
        self.columns.insert(insert_pos, spec)
        self._render_columns()
        self.col_tree.selection_set(str(insert_pos))
        self._rebuild_data_columns()
        self._render_data_rows()
        self.v_status.set(f"Leerspalte „{clean_alias}“ an Position {insert_pos + 1} eingefügt.")

    def _move_column(self, delta: int) -> None:
        idx = self._selected_col_index()
        if idx is None:
            return
        target = idx + delta
        if not (0 <= target < len(self.columns)):
            return
        self.columns[idx], self.columns[target] = self.columns[target], self.columns[idx]
        self._render_columns()
        self.col_tree.selection_set(str(target))
        self._rebuild_data_columns()
        self._render_data_rows()

    def _rename_column(self) -> None:
        idx = self._selected_col_index()
        if idx is None:
            return
        col = self.columns[idx]
        new_alias = simpledialog.askstring(
            "Spalte umbenennen",
            f"Export-Name für „{col.source}“:",
            initialvalue=col.alias,
            parent=self,
        )
        if new_alias is None:
            return
        col.alias = new_alias.strip() or col.source
        self._render_columns()
        self.col_tree.selection_set(str(idx))
        self._rebuild_data_columns()
        self._render_data_rows()

    def _toggle_column(self) -> None:
        idx = self._selected_col_index()
        if idx is None or (self.columns[idx].missing and not self.columns[idx].blank):
            return
        self.columns[idx].enabled = not self.columns[idx].enabled
        self._render_columns()
        self.col_tree.selection_set(str(idx))
        self._rebuild_data_columns()
        self._render_data_rows()

    def _rebuild_data_columns(self) -> None:
        active_cols = [c for c in self.columns if c.enabled and (not c.missing or c.blank)]
        keys = [
            f"__blank_{i}" if c.blank else f"{c.source}__{i}"
            for i, c in enumerate(active_cols)
        ]
        tree_cols = ["__mark__"] + keys
        self.data_tree["columns"] = tree_cols
        self.data_tree.heading("__mark__", text="Mark.")
        self.data_tree.column("__mark__", width=60, anchor=tk.CENTER, stretch=False)
        for key, c in zip(keys, active_cols):
            if c.blank:
                title = f"{c.alias} [leer]"
            else:
                title = c.alias if c.alias == c.source else f"{c.alias} ({c.source})"
            self.data_tree.heading(key, text=title)
            self.data_tree.column(key, width=140, anchor=tk.W, stretch=False)

    def _apply_filter(self) -> None:
        needle = self.v_search.get().strip().lower()
        if not needle:
            self.filtered_indices = list(range(len(self.rows)))
        else:
            self.filtered_indices = [
                i for i, r in enumerate(self.rows) if needle in " ".join(r.values()).lower()
            ]
        self._render_data_rows()

    def _render_data_rows(self) -> None:
        self.data_tree.delete(*self.data_tree.get_children())
        active_cols = [c for c in self.columns if c.enabled and (not c.missing or c.blank)]
        for idx in self.filtered_indices:
            rec = self.rows[idx]
            mark = "☑" if idx in self.checked_indices else "☐"
            vals = [mark] + [("" if c.blank else rec.get(c.source, "")) for c in active_cols]
            self.data_tree.insert("", tk.END, iid=str(idx), values=vals)
        self.v_summary.set(
            f"{len(self.checked_indices)} markiert von {len(self.rows)} Zeilen · "
            f"{len(active_cols)} Export-Spalten"
        )

    def _on_data_tree_click(self, event: tk.Event) -> None:
        region = self.data_tree.identify("region", event.x, event.y)
        col_id = self.data_tree.identify_column(event.x)
        row_id = self.data_tree.identify_row(event.y)
        if region == "cell" and col_id == "#1" and row_id:
            idx = int(row_id)
            if idx in self.checked_indices:
                self.checked_indices.discard(idx)
            else:
                self.checked_indices.add(idx)
            self._render_data_rows()
            if self.data_tree.exists(row_id):
                self.data_tree.selection_set(row_id)

    def _on_space_toggle(self, _event: tk.Event) -> str:
        self._toggle_selected_rows()
        return "break"

    def _toggle_selected_rows(self) -> None:
        sel = [int(iid) for iid in self.data_tree.selection()]
        if not sel:
            return
        all_checked = all(i in self.checked_indices for i in sel)
        for i in sel:
            if all_checked:
                self.checked_indices.discard(i)
            else:
                self.checked_indices.add(i)
        self._render_data_rows()

    def _check_all(self) -> None:
        self.checked_indices.update(self.filtered_indices)
        self._render_data_rows()

    def _uncheck_all(self) -> None:
        for i in self.filtered_indices:
            self.checked_indices.discard(i)
        self._render_data_rows()

    def _overwrite_template(self) -> None:
        name = self.v_template.get().strip()
        if not name:
            return
        if not self.columns:
            messagebox.showinfo("Vorlage", "Bitte zuerst eine CSV-Datei laden.", parent=self)
            return
        if not messagebox.askyesno("Vorlage überschreiben", f"Vorlage „{name}“ mit dem aktuellen Stand überschreiben?", parent=self):
            return
        self.store.save(
            name=name,
            delimiter=parse_delimiter_choice(self.v_delimiter.get()),
            encoding=self.v_encoding.get() or DEFAULT_ENCODING,
            include_header=bool(self.v_header.get()),
            source_delimiter=self.source_delimiter,
            source_encoding=self.source_encoding,
            columns=self.columns,
        )
        self.v_status.set(f"Vorlage „{name}“ überschrieben (templates.json & csvdings.db).")

    def _save_template_as(self) -> None:
        if not self.columns:
            messagebox.showinfo("Vorlage", "Bitte zuerst eine CSV-Datei laden.", parent=self)
            return
        name = simpledialog.askstring(
            "Neue Vorlage speichern",
            "Name der Vorlage (z. B. SAP_Monatsliste):",
            initialvalue=self.source_path.stem if self.source_path else "",
            parent=self,
        )
        if not name or not name.strip():
            return
        clean = name.strip()
        self.store.save(
            name=clean,
            delimiter=parse_delimiter_choice(self.v_delimiter.get()),
            encoding=self.v_encoding.get() or DEFAULT_ENCODING,
            include_header=bool(self.v_header.get()),
            source_delimiter=self.source_delimiter,
            source_encoding=self.source_encoding,
            columns=self.columns,
        )
        self._refresh_template_combo(select_name=clean)
        self.v_status.set(f"Vorlage „{clean}“ gespeichert (templates.json & csvdings.db).")

    def _apply_selected_template(self) -> None:
        name = self.v_template.get().strip()
        if not name:
            return
        tpl = self.store.get(name)
        if not tpl:
            return
        self.v_delimiter.set(display_delimiter(tpl.get("delimiter") or DEFAULT_DELIMITER))
        enc = tpl.get("encoding") or DEFAULT_ENCODING
        self.v_encoding.set(enc if enc in ENCODING_CHOICES else DEFAULT_ENCODING)
        self.v_header.set(bool(tpl.get("include_header", True)))
        self._update_deviation_borders()

        if self.headers:
            tpl_cols = [ColumnSpec.from_dict(c) for c in tpl.get("columns", [])]
            ordered: list[ColumnSpec] = []
            seen: set[str] = set()
            missing_count = 0
            for tc in tpl_cols:
                if tc.blank:
                    tc.missing = False
                    ordered.append(tc)
                elif tc.source in self.headers and tc.source not in seen:
                    tc.missing = False
                    ordered.append(tc)
                    seen.add(tc.source)
                elif tc.source not in seen:
                    tc.missing = True
                    tc.enabled = False
                    ordered.append(tc)
                    seen.add(tc.source)
                    missing_count += 1
            for h in self.headers:
                if h not in seen:
                    ordered.append(ColumnSpec(source=h, alias=h, enabled=False, missing=False))
            self.columns = ordered
            self._render_columns()
            self._rebuild_data_columns()
            self._apply_filter()
            if missing_count:
                self.v_status.set(f"Vorlage „{name}“ angewendet · {missing_count} Spalte(n) fehlen in dieser CSV.")
            else:
                self.v_status.set(f"Vorlage „{name}“ angewendet.")

    def _delete_template(self) -> None:
        name = self.v_template.get().strip()
        if not name:
            return
        if not messagebox.askyesno("Vorlage löschen", f"Vorlage „{name}“ wirklich löschen?", parent=self):
            return
        self.store.delete(name)
        self._refresh_template_combo()
        self.v_status.set(f"Vorlage „{name}“ gelöscht.")

    @staticmethod
    def _write_csv_rows(
        target_path: Path,
        headers: list[str],
        rows_to_write: list[list[str]],
        delimiter: str,
        encoding: str,
        include_header: bool,
    ) -> None:
        with target_path.open("w", encoding=encoding, newline="") as f:
            writer = csv.writer(f, delimiter=delimiter, quoting=csv.QUOTE_MINIMAL)
            if include_header:
                writer.writerow(headers)
            for row in rows_to_write:
                writer.writerow(row)

    def _export_csv(self) -> None:
        active_cols = [c for c in self.columns if c.enabled and (not c.missing or c.blank)]
        if not active_cols:
            messagebox.showwarning("Export", "Bitte mindestens eine Export-Spalte aktivieren.", parent=self)
            return

        indices = sorted(i for i in self.checked_indices if 0 <= i < len(self.rows))
        if not indices:
            messagebox.showinfo("Export", "Es sind keine Zeilen markiert.", parent=self)
            return

        default_name = f"{self.source_path.stem}_export.csv" if self.source_path else "export.csv"
        target = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV-Datei", "*.csv"), ("Alle Dateien", "*.*")],
        )
        if not target:
            return

        target_path = Path(target)
        delim = parse_delimiter_choice(self.v_delimiter.get())
        enc = self.v_encoding.get() or DEFAULT_ENCODING
        include_header = bool(self.v_header.get())
        header_row = [c.alias for c in active_cols]
        data_rows = [
            [("" if c.blank else self.rows[idx].get(c.source, "")) for c in active_cols]
            for idx in indices
        ]

        try:
            self._write_csv_rows(target_path, header_row, data_rows, delim, enc, include_header)
        except UnicodeEncodeError as exc:
            msg = (
                f"Die Codierung „{enc}“ kann nicht alle Zeichen exportieren:\n{exc}\n\n"
                "Soll stattdessen „utf-8-sig“ verwendet werden?"
            )
            if not messagebox.askyesno("Codierungsfehler", msg, parent=self):
                return
            enc = "utf-8-sig"
            self.v_encoding.set(enc)
            self._update_deviation_borders()
            try:
                self._write_csv_rows(target_path, header_row, data_rows, delim, enc, include_header)
            except Exception as retry_exc:
                messagebox.showerror("Export-Fehler", str(retry_exc), parent=self)
                return
        except Exception as exc:
            messagebox.showerror("Export-Fehler", str(exc), parent=self)
            return

        self.store.log_export(
            source_csv=self.source_path or Path(""),
            target_csv=target_path,
            template_name=self.v_template.get().strip(),
            rows_count=len(indices),
            cols_count=len(active_cols),
        )
        messagebox.showinfo("Export fertig", f"{len(indices)} Zeilen nach\n{target_path}\nexportiert.", parent=self)
        self.v_status.set(f"Exportiert: {target_path.name} ({len(indices)} Zeilen, {len(active_cols)} Spalten)")


def main() -> int:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = CSVDingsApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
