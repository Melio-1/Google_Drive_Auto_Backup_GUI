"""
Drive Auto Backup
watches one folder (default ~/Backup) and pushes every file that lands there
into a Drive folder called BackupFolder. local files are never moved or
deleted, drive just gets a copy.

run it:
    python3 Drive_Auto_Backup.py            # gui
    python3 Drive_Auto_Backup.py --worker   # headless, prints to terminal
    python3 Drive_Auto_Backup.py --dir /some/Backup

gui needs:   pip install customtkinter tkinterdnd2   (tkinterdnd2 = drag & drop)
headless mode works without any of that.
"""

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

try:
    from tkinter import filedialog, messagebox, font as tkfont
    import customtkinter as ctk
    GUI_OK = True
except Exception:
    GUI_OK = False

DND_OK = False
if GUI_OK:
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD
        DND_OK = True
    except Exception:
        pass  # drag & drop is a bonus, not a requirement

# --------------------------------- settings ------------------------------

BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_PATH = BASE_DIR / "credentials.json"
TOKEN_PATH = BASE_DIR / "token.json"
SETTINGS_PATH = BASE_DIR / "settings.json"
DEFAULT_WATCH_DIR = Path.home() / "Backup"

SCOPES = ["https://www.googleapis.com/auth/drive"]
DRIVE_FOLDER_NAME = "AutoBackupFolder"

SCAN_INTERVAL = 2.0     # seconds between folder scans
STABLE_SECONDS = 2.0    # file must be unchanged this long before we ship it

TEMP_PREFIXES = ("~$", ".")   # office lock files and hidden junk
TEMP_SUFFIXES = (".tmp", ".part", ".crdownload", ".partial", ".download", ".opdownload")

LOCK = threading.Lock()

# window + type sizes, all in one spot so they're easy to tweak
WINDOW_W, WINDOW_H = 1080, 720
FONT_CANDIDATES = ["Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans", "Segoe UI", "Arial"]
MONO_CANDIDATES = ["JetBrains Mono", "Fira Code", "Ubuntu Mono", "DejaVu Sans Mono", "Courier New"]
SIZE_TITLE, SIZE_HEADER, SIZE_BASE, SIZE_LOG = 20, 18, 16, 16

# dark palette (github-dark vibes)
BG        = "#0d1117"
CARD      = "#161b22"
CARD_HI   = "#1d2330"
BORDER    = "#2b3240"
TEXT      = "#e6edf3"
MUTED     = "#8b949e"
ACCENT    = "#4c8dff"
ACCENT_HI = "#66a3ff"
GREEN     = "#3fb950"
GREEN_HI  = "#56d364"
AMBER     = "#d29922"
RED       = "#f85149"

DOC = ("*.pdf", "*.doc", "*.docx", "*.xls", "*.xlsx", "*.ppt", "*.pptx", "*.txt",
       "*.md", "*.csv", "*.rtf", "*.odt", "*.ods", "*.odp", "*.epub")
IMG = ("*.jpg", "*.jpeg", "*.png", "*.gif", "*.webp", "*.bmp", "*.svg", "*.tif",
       "*.tiff", "*.ico", "*.heic", "*.JPG", "*.JPEG", "*.PNG")
VID = ("*.mp4", "*.mkv", "*.avi", "*.mov", "*.webm", "*.wmv", "*.flv", "*.m4v",
       "*.mpg", "*.mpeg", "*.3gp", "*.MP4", "*.MOV", "*.AVI")
AUD = ("*.mp3", "*.wav", "*.flac", "*.aac", "*.ogg", "*.m4a", "*.wma", "*.opus")
ARC = ("*.zip", "*.rar", "*.7z", "*.tar", "*.gz", "*.bz2", "*.xz", "*.iso", "*.apk", "*.deb")
CODE = ("*.py", "*.js", "*.ts", "*.html", "*.css", "*.json", "*.xml", "*.yml",
        "*.yaml", "*.sh", "*.sql", "*.ipynb", "*.c", "*.cpp", "*.h", "*.java")

FILETYPES = [
    ("All supported files", " ".join(DOC + IMG + VID + AUD + ARC + CODE)),
    ("Documents",  " ".join(DOC)),
    ("Images",     " ".join(IMG)),
    ("Videos",     " ".join(VID)),
    ("Audio",      " ".join(AUD)),
    ("Archives",   " ".join(ARC)),
    ("Code",       " ".join(CODE)),
    ("All files",  "*"),
]

# --------------------------- drive plumbing ------------------------------

def escape_for_query(text):
    # drive queries treat ' and \ as special, so sneak a backslash in front
    return text.replace("\\", "\\\\").replace("'", "\\'")


def short_err(e, limit=180):
    text = str(e).strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def get_credentials(log=print):
    creds = None
    if TOKEN_PATH.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        except Exception:
            creds = None  # corrupt token, just start over
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        log("token expired, refreshing …")
        creds.refresh(Request())
    else:
        if not CREDENTIALS_PATH.exists():
            raise RuntimeError(f"credentials.json not found at {CREDENTIALS_PATH}")
        log("first run — a browser window will pop up for the google login")
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_PATH), SCOPES)
        creds = flow.run_local_server(port=0)
    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return creds


def get_or_create_backup_folder(service, log=print):
    q = (f"name = '{escape_for_query(DRIVE_FOLDER_NAME)}' and "
         f"mimeType = 'application/vnd.google-apps.folder' and trashed = false")
    found = service.files().list(q=q, fields="files(id, name)", pageSize=5).execute().get("files", [])
    if found:
        log(f"using existing drive folder '{DRIVE_FOLDER_NAME}'")
        return found[0]["id"]
    log(f"creating drive folder '{DRIVE_FOLDER_NAME}'")
    made = service.files().create(
        body={"name": DRIVE_FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"},
        fields="id").execute()
    return made["id"]


def find_file_id(service, folder_id, name):
    q = f"name = '{escape_for_query(name)}' and '{folder_id}' in parents and trashed = false"
    found = service.files().list(q=q, fields="files(id)", pageSize=1).execute().get("files", [])
    return found[0]["id"] if found else None


def upload_to_drive(service, folder_id, path, progress=None):
    # resumable + chunked so big files show real progress and survive hiccups
    media = MediaFileUpload(str(path), resumable=True, chunksize=512 * 1024)
    existing = find_file_id(service, folder_id, path.name)
    if existing:
        req = service.files().update(fileId=existing, media_body=media)
        verb = "updated"     # same name already there -> overwrite, no duplicates
    else:
        req = service.files().create(
            body={"name": path.name, "parents": [folder_id]},
            media_body=media, fields="id")
        verb = "uploaded"
    done = False
    while not done:
        status, done = req.next_chunk(num_retries=3)
        if status and progress:
            progress(status.progress() or 0.0)
    return verb


def is_temp_file(name):
    low = name.lower()
    return name.startswith(TEMP_PREFIXES) or low.endswith(TEMP_SUFFIXES)

# -------------------------- the watcher ---------------------------------

class BackupWatcher(threading.Thread):
    """polls the folder every couple of seconds. no inotify drama — a plain
    scan is plenty for a backup folder and works everywhere."""

    def __init__(self, service, folder_id, watch_dir, emit):
        super().__init__(daemon=True)
        self.service = service
        self.folder_id = folder_id
        self.dir = Path(watch_dir)
        self.emit = emit
        self.stop_evt = threading.Event()
        self.seen = {}    # path -> fingerprint already pushed to drive
        self.fresh = {}   # path -> fingerprint from the previous scan

    def stop(self):
        self.stop_evt.set()

    def run(self):
        while not self.stop_evt.wait(SCAN_INTERVAL):
            try:
                self.scan_once()
            except Exception as e:
                self.emit(("log", f"scan hiccup: {short_err(e)}", "warn"))
        self.emit(("log", "watching stopped", "dim"))

    def scan_once(self):
        live = {}
        now = time.time()
        try:
            with os.scandir(self.dir) as it:
                for entry in it:
                    if not entry.is_file() or is_temp_file(entry.name):
                        continue
                    st = entry.stat()
                    if now - st.st_mtime < STABLE_SECONDS:
                        continue  # written seconds ago, probably still going
                    live[entry.path] = (st.st_size, st.st_mtime)
        except FileNotFoundError:
            return  # folder vanished mid-run, catch it on the next pass

        for p in list(self.fresh):
            if p not in live:
                del self.fresh[p]  # deleted before we shipped it, forget it

        for path, fp in live.items():
            if self.seen.get(path) == fp:
                continue            # already on drive, unchanged
            if self.fresh.get(path) != fp:
                self.fresh[path] = fp   # first sighting — wait a round to be safe
                continue
            if fp[0] == 0:
                continue            # zero bytes = still copying, wait for content
            if self.upload(path, fp):
                self.fresh.pop(path, None)

    def upload(self, path, fp):
        name = Path(path).name
        self.emit(("progress_start", name))
        try:
            with LOCK:
                verb = upload_to_drive(self.service, self.folder_id, Path(path),
                                       progress=lambda f: self.emit(("progress", f)))
            self.seen[path] = fp
            self.emit(("log", f"{verb} {name}", "ok"))
            self.emit(("count", 1))
            self.emit(("sync", datetime.now().strftime("%H:%M:%S")))
            self.emit(("progress_done", True))
            return True
        except Exception as e:
            self.emit(("log", f"upload failed: {name} — {short_err(e)}", "err"))
            self.emit(("progress_done", False))
            return False  # stays in fresh, we retry on the next scan

# ----------------------------------------------------------------- the gui

if GUI_OK:
    ctk.set_appearance_mode("dark")

    # mixin drag & drop only if tkinterdnd2 is installed
    if DND_OK:
        class _Root(ctk.CTk, TkinterDnD.DnDWrapper):
            pass
    else:
        _Root = ctk.CTk

    class BackupApp(_Root):
        STATES = {
            "offline":    ("●  offline",      MUTED),
            "connecting": ("●  connecting …", AMBER),
            "watching":   ("●  watching",     GREEN),
            "paused":     ("●  paused",       AMBER),
            "error":      ("●  error",        RED),
        }

        def __init__(self, watch_dir):
            super().__init__()
            self.watch_dir = watch_dir
            self.q = queue.Queue()
            self.service = None
            self.folder_id = None
            self.watcher = None
            self.session_uploads = 0
            self._pulse_job = None
            self._bar_reset_job = None

            self.title("Drive Auto Backup")
            self.geometry(f"{WINDOW_W}x{WINDOW_H}")
            self.minsize(WINDOW_W, WINDOW_H)
            self.configure(fg_color=BG)
            self._center()

            # grab the nicest font that actually exists on this machine
            fam = self._pick_family(FONT_CANDIDATES, "DejaVu Sans")
            mono = self._pick_family(MONO_CANDIDATES, "DejaVu Sans Mono")
            self.f_title  = ctk.CTkFont(family=fam, size=SIZE_TITLE, weight="bold")
            self.f_header = ctk.CTkFont(family=fam, size=SIZE_HEADER, weight="bold")
            self.f_bold   = ctk.CTkFont(family=fam, size=SIZE_BASE, weight="bold")
            self.f_base   = ctk.CTkFont(family=fam, size=SIZE_BASE)
            self.f_mono   = ctk.CTkFont(family=mono, size=SIZE_LOG)

            self._build_ui()
            self.protocol("WM_DELETE_WINDOW", self._on_close)
            self.after(80, self._poll_queue)

            if DND_OK:
                self._enable_drag_drop()
            else:
                self._append_log("tip: pip install tkinterdnd2 to unlock drag & drop", "dim")

            # got a token from last time? connect without bugging the user
            if TOKEN_PATH.exists():
                self.after(200, self.connect)

        # ---- layout ----

        def _center(self):
            self.update_idletasks()
            x = max(0, (self.winfo_screenwidth() - WINDOW_W) // 2)
            y = max(0, (self.winfo_screenheight() - WINDOW_H) // 2)
            self.geometry(f"{WINDOW_W}x{WINDOW_H}+{x}+{y}")

        def _pick_family(self, candidates, fallback):
            have = set(tkfont.families(self))
            for name in candidates:
                if name in have:
                    return name
            return fallback

        def _build_ui(self):
            self.grid_columnconfigure(0, weight=0)
            self.grid_columnconfigure(1, weight=1)
            self.grid_rowconfigure(1, weight=1)
            self._build_header()
            self._build_sidebar()
            self._build_log()
            self._build_footer()

        def _build_header(self):
            head = ctk.CTkFrame(self, fg_color="transparent")
            head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=24, pady=(16, 10))

            left = ctk.CTkFrame(head, fg_color="transparent")
            left.pack(side="left")
            ctk.CTkLabel(left, text="Drive Auto Backup", font=self.f_title,
                         text_color=TEXT).pack(anchor="w")
            ctk.CTkLabel(left, text=f"auto-syncs a local folder into drive/{DRIVE_FOLDER_NAME}",
                         font=self.f_base, text_color=MUTED).pack(anchor="w")

            right = ctk.CTkFrame(head, fg_color="transparent")
            right.pack(side="right")
            self.account_label = ctk.CTkLabel(right, text="not connected",
                                              font=self.f_base, text_color=MUTED)
            self.account_label.pack(side="left", padx=(0, 14))
            self.pill = ctk.CTkLabel(right, text="●  offline", font=self.f_bold,
                                     text_color=MUTED, fg_color=CARD, corner_radius=16)
            self.pill.configure(padx=8)  # not a real option, harmless; spacing below
            self.pill.pack(side="right")
            self.pill.configure(text="  ●  offline  ")  # padding via spaces, tk style

        def _build_sidebar(self):
            side = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14,
                                border_width=1, border_color=BORDER, width=310)
            side.grid(row=1, column=0, sticky="ns", padx=(24, 12), pady=4)
            side.pack_propagate(False)

            self.btn_connect = self._button(side, "Connect to Google Drive",
                                            self.connect, primary=True)
            self.btn_add = self._button(side, "Add files to Backup…", self.add_files)
            self.btn_open = self._button(side, "Open Backup folder",
                                         lambda: self._open_folder(self.watch_dir))
            self.btn_change = self._button(side, "Change folder…", self.change_folder)

            ctk.CTkFrame(side, height=1, fg_color=BORDER).pack(fill="x", padx=18, pady=(4, 14))

            self.watch_switch = ctk.CTkSwitch(side, text="auto-upload watching",
                                              command=self.on_switch, font=self.f_base,
                                              progress_color=GREEN)
            self.watch_switch.pack(fill="x", padx=18, pady=(0, 16))
            self.watch_switch.configure(state="disabled")

            self.progress_label = ctk.CTkLabel(side, text="idle", font=self.f_base,
                                               text_color=MUTED, anchor="w")
            self.progress_label.pack(fill="x", padx=18, pady=(0, 4))
            self.bar = ctk.CTkProgressBar(side, height=8, corner_radius=4,
                                          fg_color=CARD_HI, progress_color=ACCENT)
            self.bar.set(0)
            self.bar.pack(fill="x", padx=18, pady=(0, 10))

            self.stat_label = ctk.CTkLabel(side, text="uploaded this session: 0",
                                           font=self.f_base, text_color=MUTED, anchor="w")
            self.stat_label.pack(fill="x", padx=18, pady=(0, 8))

            ctk.CTkLabel(side, text="nothing ever gets deleted from Backup —\ndrive just gets a copy",
                         font=self.f_base, text_color=MUTED, justify="left"
                         ).pack(side="bottom", padx=18, pady=(6, 16))

        def _button(self, parent, text, cmd, primary=False):
            if primary:
                b = ctk.CTkButton(parent, text=text, command=cmd, font=self.f_bold,
                                  height=46, corner_radius=10, fg_color=ACCENT,
                                  hover_color=ACCENT_HI, text_color="#ffffff")
            else:
                b = ctk.CTkButton(parent, text=text, command=cmd, font=self.f_base,
                                  height=42, corner_radius=10, fg_color=CARD_HI,
                                  hover_color=BORDER, text_color=TEXT)
            b.pack(fill="x", padx=18, pady=(0, 10))
            return b

        def _build_log(self):
            card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14,
                                border_width=1, border_color=BORDER)
            card.grid(row=1, column=1, sticky="nsew", padx=(12, 24), pady=4)
            card.grid_rowconfigure(1, weight=1)
            card.grid_columnconfigure(0, weight=1)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 8))
            ctk.CTkLabel(top, text="Activity", font=self.f_header,
                         text_color=TEXT).pack(side="left")
            ctk.CTkButton(top, text="clear", width=70, height=28, corner_radius=8,
                          fg_color="transparent", hover_color=CARD_HI,
                          text_color=MUTED, font=self.f_base,
                          command=self.clear_log).pack(side="right")

            self.log_box = ctk.CTkTextbox(card, font=self.f_mono, fg_color=BG,
                                          text_color=TEXT, corner_radius=10,
                                          wrap="word", state="disabled")
            self.log_box.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 16))

            for tag, color in (("ok", GREEN), ("err", RED), ("warn", AMBER), ("dim", MUTED)):
                try:
                    self.log_box.tag_config(tag, foreground=color)
                except Exception:
                    # older customtkinter builds keep tag_config on the raw textbox
                    self.log_box._textbox.tag_config(tag, foreground=color)

            self._append_log(f"backup folder: {self.watch_dir}", "dim")
            self._append_log("hit Connect — with a saved token it won't even open a browser", "dim")

        def _build_footer(self):
            foot = ctk.CTkFrame(self, fg_color="transparent")
            foot.grid(row=2, column=0, columnspan=2, sticky="ew", padx=24, pady=(4, 14))
            self.folder_label = ctk.CTkLabel(foot, text=f"folder: {self.watch_dir}",
                                             font=self.f_base, text_color=MUTED, anchor="w")
            self.folder_label.pack(side="left", fill="x", expand=True)
            self.sync_label = ctk.CTkLabel(foot, text="last sync: —",
                                           font=self.f_base, text_color=MUTED)
            self.sync_label.pack(side="right")

        # ---- drag & drop (optional, needs tkinterdnd2) ----

        def _enable_drag_drop(self):
            TkinterDnD._require(self)
            self.drop_target_register(DND_FILES)
            self.dnd_bind("<<Drop>>", self._on_drop)
            self._append_log("tip: drag files straight onto this window", "dim")

        def _on_drop(self, event):
            # splitlist handles paths with spaces (tk wraps those in braces)
            self._copy_into_backup([Path(p) for p in self.tk.splitlist(event.data)])

        # ---- actions ----

        def connect(self):
            if not CREDENTIALS_PATH.exists():
                messagebox.showerror(
                    "credentials.json missing",
                    f"put your OAuth client file next to the script:\n{CREDENTIALS_PATH}",
                    parent=self)
                return
            self.btn_connect.configure(state="disabled")
            self._set_state("connecting")
            self._append_log("connecting to google drive …", "dim")
            threading.Thread(target=self._connect_worker, daemon=True).start()

        def _connect_worker(self):
            try:
                creds = get_credentials(log=lambda m: self.q.put(("log", m, "dim")))
                service = build("drive", "v3", credentials=creds, cache_discovery=False)
                folder_id = get_or_create_backup_folder(
                    service, log=lambda m: self.q.put(("log", m, "dim")))
                email = service.about().get(fields="user").execute() \
                              .get("user", {}).get("emailAddress", "unknown")
                self.q.put(("log", f"connected as {email}", "ok"))
                self.q.put(("connected", service, folder_id, email))
            except Exception as e:
                self.q.put(("log", f"connect failed: {short_err(e)}", "err"))
                self.q.put(("state", "error"))
                self.q.put(("connect_done",))

        def on_switch(self):
            if self.service is None:
                self.watch_switch.deselect()
                self._append_log("connect to drive first, then flip the switch", "warn")
                return
            if self.watch_switch.get():
                self._start_watching()
            else:
                self._stop_watching()
                self._set_state("paused")

        def _start_watching(self):
            self._stop_watching()  # just in case one is already running
            self.watcher = BackupWatcher(self.service, self.folder_id,
                                         self.watch_dir, self.q.put)
            self.watcher.start()
            self._set_state("watching")
            self._append_log(f"watching {self.watch_dir} — new and changed files upload on their own", "ok")

        def _stop_watching(self):
            if self.watcher and self.watcher.is_alive():
                self.watcher.stop()
                self.watcher.join(timeout=3)
            self.watcher = None

        def add_files(self):
            picks = filedialog.askopenfilenames(
                parent=self, title="pick files to copy into Backup",
                initialdir=str(self.watch_dir), filetypes=FILETYPES)
            if picks:
                self._copy_into_backup([Path(p) for p in picks])

        def _copy_into_backup(self, paths):
            copied = skipped = 0
            for src in paths:
                if src.is_dir():
                    self._append_log(f"{src.name} is a folder — drop files, not folders", "warn")
                    continue
                dst = self.watch_dir / src.name
                try:
                    if src.resolve() == dst.resolve():
                        skipped += 1  # already home, watcher has it covered
                        continue
                    shutil.copy2(src, dst)
                    copied += 1
                except Exception as e:
                    self._append_log(f"could not copy {src.name}: {short_err(e)}", "err")
            if copied:
                self._append_log(f"copied {copied} file(s) into Backup — upload starts on its own", "ok")
            if skipped:
                self._append_log(f"{skipped} file(s) already live in Backup", "dim")

        def change_folder(self):
            chosen = filedialog.askdirectory(parent=self, title="pick the folder to watch",
                                             initialdir=str(self.watch_dir))
            if not chosen:
                return
            new_dir = Path(chosen).expanduser().resolve()
            if new_dir == self.watch_dir:
                return
            was_watching = bool(self.watcher and self.watcher.is_alive())
            self._stop_watching()
            self.watch_dir = new_dir
            self.watch_dir.mkdir(parents=True, exist_ok=True)  # don't be shy about creating it
            save_settings({"watch_dir": str(self.watch_dir)})
            self.folder_label.configure(text=f"folder: {self.watch_dir}")
            self._append_log(f"now watching {self.watch_dir}", "ok")
            if was_watching and self.service:
                self._start_watching()
            elif self.service:
                self._set_state("paused")

        def _open_folder(self, path):
            try:
                if sys.platform.startswith("win"):
                    os.startfile(path)
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", str(path)])
                else:
                    subprocess.Popen(["xdg-open", str(path)])
            except Exception as e:
                self._append_log(f"couldn't open the folder: {short_err(e)}", "err")

        def clear_log(self):
            self.log_box.configure(state="normal")
            self.log_box.delete("1.0", "end")
            self.log_box.configure(state="disabled")

        def _on_close(self):
            try:
                self._stop_watching()
            except Exception:
                pass
            self.destroy()

        # ---- event pump: worker threads talk through the queue ----

        def _poll_queue(self):
            try:
                while True:
                    self._handle(self.q.get_nowait())
            except queue.Empty:
                pass
            self.after(80, self._poll_queue)

        def _handle(self, ev):
            kind = ev[0]
            if kind == "log":
                self._append_log(ev[1], ev[2])
            elif kind == "connected":
                _, service, folder_id, email = ev
                self.service, self.folder_id = service, folder_id
                self.account_label.configure(text=email, text_color=TEXT)
                self.btn_connect.configure(text="Reconnect", state="normal")
                self.watch_switch.configure(state="normal")
                self.watch_switch.select()
                self.on_switch()  # watching on by default, that's the whole point
            elif kind == "state":
                self._set_state(ev[1])
            elif kind == "connect_done":
                self.btn_connect.configure(state="normal")
            elif kind == "progress_start":
                self.progress_label.configure(text=f"uploading {ev[1]} …")
                self.bar.set(0.01)
            elif kind == "progress":
                self.bar.set(max(0.01, ev[1]))
            elif kind == "progress_done":
                self.bar.set(1.0 if ev[1] else 0.0)
                if self._bar_reset_job:
                    self.after_cancel(self._bar_reset_job)
                self._bar_reset_job = self.after(
                    900, lambda: (self.bar.set(0),
                                  self.progress_label.configure(text="idle")))
            elif kind == "count":
                self.session_uploads += ev[1]
                self.stat_label.configure(text=f"uploaded this session: {self.session_uploads}")
            elif kind == "sync":
                self.sync_label.configure(text=f"last sync: {ev[1]}")

        # ---- little visual niceties ----

        def _set_state(self, key):
            text, color = self.STATES[key]
            if self._pulse_job:
                self.after_cancel(self._pulse_job)
                self._pulse_job = None
            self.pill.configure(text=f"  {text}  ", text_color=color)
            if key == "watching":
                self._pulse(color)  # gentle breathing effect while live

        def _pulse(self, color):
            other = GREEN_HI if color == GREEN else GREEN
            self.pill.configure(text_color=color)
            self._pulse_job = self.after(700, lambda: self._pulse(other))

        def _append_log(self, text, kind="info"):
            stamp = datetime.now().strftime("%H:%M:%S")
            tag = {"ok": "ok", "error": "err", "err": "err",
                   "warn": "warn", "dim": "dim"}.get(kind, "info")
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"[{stamp}] {text}\n", tag)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

# ------------------------------------------------------- headless worker

def run_worker(watch_dir):
    def out(text):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {text}", flush=True)

    creds = get_credentials(log=out)
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    folder_id = get_or_create_backup_folder(service, log=out)
    out(f"connected. watching {watch_dir} — ctrl+c to quit")
    watcher = BackupWatcher(service, folder_id, watch_dir,
                            emit=lambda ev: out(ev[1]) if ev[0] == "log" else None)
    watcher.start()
    try:
        while watcher.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        out("stopping …")
        watcher.stop()
        watcher.join(timeout=3)

# ----------------------------------------------------------------- glue

def load_settings():
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(data):
    try:
        SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass  # not the end of the world if we can't remember it


def resolve_watch_dir(cli_dir):
    if cli_dir:
        d = Path(cli_dir).expanduser().resolve()
    else:
        saved = load_settings().get("watch_dir")
        d = (Path(saved) if saved else DEFAULT_WATCH_DIR).expanduser().resolve()
    d.mkdir(parents=True, exist_ok=True)  # make sure it exists before we stare at it
    return d


def main():
    ap = argparse.ArgumentParser(description="watch a folder and auto-upload everything to Google Drive")
    ap.add_argument("--worker", action="store_true", help="headless mode, no window")
    ap.add_argument("--dir", type=str, default=None,
                    help="folder to watch (default: ~/Backup, remembered between runs)")
    args = ap.parse_args()
    watch_dir = resolve_watch_dir(args.dir)

    if args.worker:
        run_worker(watch_dir)
        return

    if not GUI_OK:
        print("the gui needs tkinter + customtkinter:")
        print("    sudo apt install python3-tk        # only if tkinter itself is missing")
        print("    pip install customtkinter tkinterdnd2")
        print("or run headless:  python3 Drive_Auto_Backup.py --worker")
        sys.exit(1)

    BackupApp(watch_dir).mainloop()


if __name__ == "__main__":
    main()