from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from app.firewall import open_lan_port_in_firewall
from app.lite_i18n import LANGUAGES, tr
from app.monitor import PortRouterController
from app.parsers import parse_subscription_content
from app.paths import get_app_home_dir, get_runtime_dir, get_singbox_bin, get_xray_bin
from app.singbox import SingBoxManager
from app.state import StateStore, get_local_lan_ip
from app.version import APP_VERSION

LITE_MUTEX_PREFIX = "Local\\NodeFlowPCLiteMutex"
ERROR_ALREADY_EXISTS = 183

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#1e1e1e",
        "bar": "#252525",
        "panel": "#1e1e1e",
        "row_odd": "#141414",
        "row_even": "#1a1a1a",
        "sel": "#484848",
        "fg": "#e4e4e4",
        "muted": "#8f8f8f",
        "border": "#464646",
        "bevel_hi": "#3b3b3b",
        "bevel_lo": "#0d0d0d",
        "btn_bg": "#2a2a2a",
        "btn_active": "#363636",
        "input_bg": "#141414",
        "green": "#e4e4e4",
        "red": "#e4e4e4",
        "log_bg": "#141414",
        "log_fg": "#dcdcdc",
    },
    "light": {
        "bg": "#f0f0f0",
        "bar": "#e4e4e4",
        "panel": "#f0f0f0",
        "row_odd": "#ffffff",
        "row_even": "#f7f7f7",
        "sel": "#525252",
        "fg": "#111111",
        "muted": "#555555",
        "border": "#9e9e9e",
        "bevel_hi": "#ffffff",
        "bevel_lo": "#7a7a7a",
        "btn_bg": "#e8e8e8",
        "btn_active": "#dadada",
        "input_bg": "#ffffff",
        "green": "#111111",
        "red": "#111111",
        "log_bg": "#ffffff",
        "log_fg": "#111111",
    },
}


def run_lite_smoke_test(report_path: str | None = None) -> int:
    store = StateStore()
    engine = SingBoxManager()
    ctrl = PortRouterController(store, engine)
    snap = store.get_public_snapshot(engine.status(), engine.get_logs())
    report = {
        "ok": True,
        "edition": "lite",
        "version": APP_VERSION,
        "platform": sys.platform,
        "xray_exists": get_xray_bin().exists(),
        "singbox_exists": get_singbox_bin().exists(),
        "ports_count": len(snap.get("ports") or []),
        "profiles_count": len(snap.get("profiles") or []),
    }
    if report_path:
        Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    ctrl.stop_background_tasks()
    engine.stop()
    return 0


class LiteSingleInstance:
    def __init__(self) -> None:
        self._mutex = None
        self._lock_fp = None

    def acquire(self) -> bool:
        if sys.platform != "win32":
            try:
                import fcntl
                fp = open(get_runtime_dir() / "nodeflowpc_lite.lock", "a+", encoding="utf-8")
                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._lock_fp = fp
                return True
            except Exception:
                return False
        home = os.path.normcase(str(get_app_home_dir().resolve()))
        digest = hashlib.sha1(home.encode("utf-8")).hexdigest()[:12]
        name = f"{LITE_MUTEX_PREFIX}_{digest}"
        kernel32 = ctypes.windll.kernel32
        self._mutex = kernel32.CreateMutexW(None, False, name)
        return kernel32.GetLastError() != ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self._lock_fp is not None:
            try:
                self._lock_fp.close()
            except Exception:
                pass
            self._lock_fp = None
        if self._mutex:
            try:
                ctypes.windll.kernel32.CloseHandle(self._mutex)
            except Exception:
                pass
            self._mutex = None


def run_gui() -> int:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, simpledialog, ttk

    store = StateStore()
    engine = SingBoxManager()
    ctrl = PortRouterController(store, engine)
    ctrl.auto_start_if_enabled()
    ctrl.start_background_tasks()

    root = tk.Tk()
    root.geometry("980x620")
    root.minsize(780, 480)

    # Set window icon if bundled
    for ico_cand in (
        Path(__file__).resolve().parent / "ui" / "nodeflow.ico",
        Path(getattr(sys, "_MEIPASS", "")) / "ui" / "nodeflow.ico",
    ):
        if sys.platform == "win32" and ico_cand.is_file():
            try:
                root.iconbitmap(str(ico_cand))
            except Exception:
                pass
            break

    settings = store.get_settings()
    lang_code = str(settings.get("language") or "ru")
    if lang_code not in {c for c, _ in LANGUAGES}:
        lang_code = "ru"
    raw_theme = str(settings.get("theme") or "dark")
    theme_mode = "light" if raw_theme == "light" else "dark"

    def t(key: str, **kw: object) -> str:
        return tr(lang_code, key, **kw)

    log_paused = False
    last_log_seq = 0
    snapshot: dict[str, Any] = {}
    status_msg = tk.StringVar(value=t("ready"))
    engine_status_var = tk.StringVar(value=t("status_stopped"))
    lang_var = tk.StringVar(value=dict(LANGUAGES).get(lang_code, "RU"))
    sub_url_var = tk.StringVar()
    sub_name_var = tk.StringVar()

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    # --- Top Bar ---
    topbar = tk.Frame(root)
    topbar.pack(fill="x", padx=8, pady=(6, 4))

    title_lbl = tk.Label(topbar, text=f"NodeFlowPC Lite v{APP_VERSION}", font=("Segoe UI", 11, "bold"))
    title_lbl.pack(side="left")

    engine_lbl = tk.Label(topbar, textvariable=engine_status_var, font=("Segoe UI", 9, "bold"), padx=10)
    engine_lbl.pack(side="left")

    theme_btn = ttk.Button(topbar, style="Lite.TButton")
    theme_btn.pack(side="right", padx=(4, 0))

    lang_box = ttk.Combobox(
        topbar,
        textvariable=lang_var,
        values=[label for _, label in LANGUAGES],
        width=4,
        state="readonly",
    )
    lang_box.pack(side="right")

    # --- Action Bar ---
    actbar = tk.Frame(root)
    actbar.pack(fill="x", padx=8, pady=(0, 6))

    btn_add_port = ttk.Button(actbar, style="Lite.TButton")
    btn_add_link = ttk.Button(actbar, style="Lite.TButton")
    btn_sync_subs = ttk.Button(actbar, style="Lite.TButton")
    btn_ping = ttk.Button(actbar, style="Lite.TButton")
    btn_settings = ttk.Button(actbar, style="Lite.TButton")
    btn_stop = ttk.Button(actbar, style="LiteStop.TButton")
    btn_start = ttk.Button(actbar, style="LiteStart.TButton")

    for b in (btn_add_port, btn_add_link, btn_sync_subs, btn_ping, btn_settings):
        b.pack(side="left", padx=(0, 5))
    btn_stop.pack(side="right", padx=(4, 0))
    btn_start.pack(side="right")

    # --- Notebook (4 tabs) ---
    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=8, pady=(0, 4))

    tab_ports = tk.Frame(notebook)
    tab_profiles = tk.Frame(notebook)
    tab_subs = tk.Frame(notebook)
    tab_logs = tk.Frame(notebook)
    notebook.add(tab_ports, text=t("tab_ports"))
    notebook.add(tab_profiles, text=t("tab_profiles"))
    notebook.add(tab_subs, text=t("tab_subs"))
    notebook.add(tab_logs, text=t("tab_logs"))

    # --- Tab 1: Ports Treeview ---
    ports_cols = ("on", "port", "label", "server", "group", "status")
    ports_tree = ttk.Treeview(tab_ports, columns=ports_cols, show="headings", selectmode="browse")
    ports_vsb = ttk.Scrollbar(tab_ports, orient="vertical", command=ports_tree.yview)
    ports_tree.configure(yscrollcommand=ports_vsb.set)
    ports_tree.pack(side="left", fill="both", expand=True)
    ports_vsb.pack(side="right", fill="y")

    ports_tree.column("on", width=48, anchor="center", stretch=False)
    ports_tree.column("port", width=135, anchor="w", stretch=False)
    ports_tree.column("label", width=130, anchor="w")
    ports_tree.column("server", width=210, anchor="w")
    ports_tree.column("group", width=155, anchor="w")
    ports_tree.column("status", width=220, anchor="w")

    # --- Tab 2: Profiles Treeview ---
    profs_cols = ("name", "proto", "group", "bound", "ping")
    profs_tree = ttk.Treeview(tab_profiles, columns=profs_cols, show="headings", selectmode="browse")
    profs_vsb = ttk.Scrollbar(tab_profiles, orient="vertical", command=profs_tree.yview)
    profs_tree.configure(yscrollcommand=profs_vsb.set)
    profs_tree.pack(side="left", fill="both", expand=True)
    profs_vsb.pack(side="right", fill="y")

    profs_tree.column("name", width=260, anchor="w")
    profs_tree.column("proto", width=75, anchor="center", stretch=False)
    profs_tree.column("group", width=180, anchor="w")
    profs_tree.column("bound", width=120, anchor="w")
    profs_tree.column("ping", width=120, anchor="w")

    # --- Tab 3: Subscriptions ---
    sub_form = tk.Frame(tab_subs)
    sub_form.pack(fill="x", padx=6, pady=6)
    lbl_sub_url = tk.Label(sub_form)
    lbl_sub_url.pack(side="left")
    ent_sub_url = tk.Entry(sub_form, textvariable=sub_url_var, width=38)
    ent_sub_url.pack(side="left", padx=(4, 8), fill="x", expand=True)
    lbl_sub_name = tk.Label(sub_form)
    lbl_sub_name.pack(side="left")
    ent_sub_name = tk.Entry(sub_form, textvariable=sub_name_var, width=18)
    ent_sub_name.pack(side="left", padx=(4, 8))
    btn_sub_add = ttk.Button(sub_form, style="Lite.TButton")
    btn_sub_add.pack(side="left", padx=(0, 4))
    btn_sub_links = ttk.Button(sub_form, style="Lite.TButton")
    btn_sub_links.pack(side="left")

    subs_bar = tk.Frame(tab_subs)
    subs_bar.pack(fill="x", padx=6, pady=(0, 4))
    btn_sub_sync = ttk.Button(subs_bar, style="Lite.TButton")
    btn_sub_rename = ttk.Button(subs_bar, style="Lite.TButton")
    btn_sub_copy = ttk.Button(subs_bar, style="Lite.TButton")
    btn_sub_del = ttk.Button(subs_bar, style="Lite.TButton")
    for b in (btn_sub_sync, btn_sub_rename, btn_sub_copy, btn_sub_del):
        b.pack(side="left", padx=(0, 5))

    subs_wrap = tk.Frame(tab_subs)
    subs_wrap.pack(fill="both", expand=True)
    subs_cols = ("name", "url", "count", "sync")
    subs_tree = ttk.Treeview(subs_wrap, columns=subs_cols, show="headings", selectmode="browse")
    subs_vsb = ttk.Scrollbar(subs_wrap, orient="vertical", command=subs_tree.yview)
    subs_tree.configure(yscrollcommand=subs_vsb.set)
    subs_tree.pack(side="left", fill="both", expand=True)
    subs_vsb.pack(side="right", fill="y")
    subs_tree.column("name", width=200, anchor="w")
    subs_tree.column("url", width=400, anchor="w")
    subs_tree.column("count", width=80, anchor="center", stretch=False)
    subs_tree.column("sync", width=130, anchor="w", stretch=False)

    # --- Tab 4: Logs ---
    log_bar = tk.Frame(tab_logs)
    log_bar.pack(fill="x", padx=6, pady=4)
    btn_log_pause = ttk.Button(log_bar, style="Lite.TButton")
    btn_log_copy = ttk.Button(log_bar, style="Lite.TButton")
    btn_log_clear = ttk.Button(log_bar, style="Lite.TButton")
    for b in (btn_log_pause, btn_log_copy, btn_log_clear):
        b.pack(side="left", padx=(0, 5))
    log_box = scrolledtext.ScrolledText(tab_logs, wrap="none", font=("Consolas", 9), state="disabled", bd=0)
    log_box.pack(fill="both", expand=True, padx=4, pady=(0, 4))

    # --- Status Bar ---
    statusbar = tk.Frame(root)
    statusbar.pack(fill="x", padx=8, pady=(0, 5))
    status_lbl = tk.Label(statusbar, textvariable=status_msg, anchor="w", font=("Segoe UI", 9))
    status_lbl.pack(side="left", fill="x", expand=True)

    # ------------------------------------------------------------------
    # HELPERS & THEME / LANGUAGE
    # ------------------------------------------------------------------
    def copy_to_clipboard(text: str) -> None:
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update_idletasks()
        status_msg.set(t("msg_copied", val=text))

    def run_bg(fn: Any, on_done: Any = None) -> None:
        def _worker() -> None:
            try:
                res = fn()
                root.after(0, lambda: (on_done(res, None) if on_done else refresh_ui()))
            except Exception as exc:
                err_s = str(exc)
                root.after(0, lambda: (on_done(None, err_s) if on_done else status_msg.set(f"{t('msg_error')}: {err_s}")))

        threading.Thread(target=_worker, daemon=True).start()

    def apply_theme() -> None:
        p = PALETTES[theme_mode]
        root.configure(bg=p["bg"])
        style.configure(".", background=p["bg"], foreground=p["fg"], fieldbackground=p["input_bg"], bordercolor=p["border"])
        style.configure("TNotebook", background=p["bg"], borderwidth=0)
        style.configure("TNotebook.Tab", background=p["bar"], foreground=p["muted"], padding=(10, 4))
        style.map("TNotebook.Tab", background=[("selected", p["panel"])], foreground=[("selected", p["fg"])])
        style.configure(
            "Treeview",
            background=p["row_odd"],
            fieldbackground=p["row_odd"],
            foreground=p["fg"],
            rowheight=24,
            borderwidth=0,
        )
        style.configure("Treeview.Heading", background=p["bar"], foreground=p["fg"], relief="flat")
        style.map("Treeview", background=[("selected", p["sel"])], foreground=[("selected", "#ffffff")])

        style.configure(
            "Lite.TButton",
            background=p["btn_bg"],
            foreground=p["fg"],
            bordercolor=p["border"],
            lightcolor=p["bevel_hi"],
            darkcolor=p["bevel_lo"],
            focuscolor=p["border"],
            padding=(9, 4),
            relief="raised",
        )
        style.map(
            "Lite.TButton",
            background=[("active", p["btn_active"]), ("pressed", p["btn_active"])],
            foreground=[("active", p["fg"])],
            relief=[("pressed", "sunken")],
        )
        style.configure(
            "LiteStart.TButton",
            background=p["btn_bg"],
            foreground=p["fg"],
            bordercolor=p["border"],
            lightcolor=p["bevel_hi"],
            darkcolor=p["bevel_lo"],
            focuscolor=p["border"],
            padding=(10, 4),
            relief="raised",
        )
        style.map(
            "LiteStart.TButton",
            background=[("active", p["btn_active"]), ("pressed", p["btn_active"])],
            foreground=[("active", p["fg"])],
            relief=[("pressed", "sunken")],
        )
        style.configure(
            "LiteStop.TButton",
            background=p["btn_bg"],
            foreground=p["fg"],
            bordercolor=p["border"],
            lightcolor=p["bevel_hi"],
            darkcolor=p["bevel_lo"],
            focuscolor=p["border"],
            padding=(10, 4),
            relief="raised",
        )
        style.map(
            "LiteStop.TButton",
            background=[("active", p["btn_active"]), ("pressed", p["btn_active"])],
            foreground=[("active", p["fg"])],
            relief=[("pressed", "sunken")],
        )
        style.configure(
            "LitePrimary.TButton",
            background=p["btn_bg"],
            foreground=p["fg"],
            bordercolor=p["border"],
            lightcolor=p["bevel_hi"],
            darkcolor=p["bevel_lo"],
            focuscolor=p["border"],
            padding=(11, 4),
            relief="raised",
        )
        style.map(
            "LitePrimary.TButton",
            background=[("active", p["btn_active"]), ("pressed", p["btn_active"])],
            foreground=[("active", p["fg"])],
            relief=[("pressed", "sunken")],
        )
        style.configure(
            "Lite.TCheckbutton",
            background=p["bg"],
            foreground=p["fg"],
            focuscolor=p["bg"],
        )
        style.map(
            "Lite.TCheckbutton",
            background=[("active", p["bg"])],
            foreground=[("active", p["fg"])],
        )
        style.configure(
            "TCombobox",
            fieldbackground=p["input_bg"],
            background=p["btn_bg"],
            foreground=p["fg"],
            arrowcolor=p["fg"],
            bordercolor=p["border"],
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", p["input_bg"])],
            foreground=[("readonly", p["fg"])],
            selectbackground=[("readonly", p["input_bg"])],
            selectforeground=[("readonly", p["fg"])],
        )

        for f in (topbar, actbar, statusbar, tab_ports, tab_profiles, tab_subs, tab_logs, sub_form, subs_bar, subs_wrap, log_bar):
            f.configure(bg=p["bg"])
        for lbl in (title_lbl, engine_lbl, lbl_sub_url, lbl_sub_name, status_lbl):
            lbl.configure(bg=p["bg"], fg=p["fg"])
        status_lbl.configure(fg=p["muted"])
        for ent in (ent_sub_url, ent_sub_name):
            ent.configure(bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"], highlightbackground=p["border"], relief="solid", bd=1)
        log_box.configure(bg=p["log_bg"], fg=p["log_fg"], insertbackground=p["fg"])

        for tree in (ports_tree, profs_tree, subs_tree):
            tree.tag_configure("odd", background=p["row_odd"])
            tree.tag_configure("even", background=p["row_even"])

    def apply_texts() -> None:
        root.title(f"{t('app_title')} v{APP_VERSION}")
        theme_btn.configure(text=t("theme_dark") if theme_mode == "dark" else t("theme_light"))
        btn_add_port.configure(text=t("btn_add_port"))
        btn_add_link.configure(text=t("btn_add_link"))
        btn_sync_subs.configure(text=t("btn_sync_subs"))
        btn_ping.configure(text=t("btn_ping"))
        btn_settings.configure(text=t("btn_settings"))
        btn_start.configure(text=t("btn_start"))
        btn_stop.configure(text=t("btn_stop"))

        notebook.tab(tab_ports, text=t("tab_ports"))
        notebook.tab(tab_profiles, text=t("tab_profiles"))
        notebook.tab(tab_subs, text=t("tab_subs"))
        notebook.tab(tab_logs, text=t("tab_logs"))

        for col, key in (
            ("on", "col_on"), ("port", "col_port"), ("label", "col_label"),
            ("server", "col_server"), ("group", "col_group"), ("status", "col_status"),
        ):
            ports_tree.heading(col, text=t(key))
        for col, key in (
            ("name", "col_server"), ("proto", "col_proto"), ("group", "col_group"),
            ("bound", "col_bound"), ("ping", "col_ping"),
        ):
            profs_tree.heading(col, text=t(key))
        for col, key in (
            ("name", "col_sub_name"), ("url", "col_sub_url"),
            ("count", "col_sub_count"), ("sync", "col_sub_sync"),
        ):
            subs_tree.heading(col, text=t(key))

        lbl_sub_url.configure(text=t("sub_add_url"))
        lbl_sub_name.configure(text=t("sub_add_name"))
        btn_sub_add.configure(text=t("sub_btn_add"))
        btn_sub_links.configure(text=t("sub_btn_add_links"))
        btn_sub_sync.configure(text=t("sub_btn_sync"))
        btn_sub_rename.configure(text=t("sub_btn_rename"))
        btn_sub_copy.configure(text=t("sub_btn_copy"))
        btn_sub_del.configure(text=t("sub_btn_del"))
        btn_log_pause.configure(text=t("log_resume") if log_paused else t("log_pause"))
        btn_log_copy.configure(text=t("log_copy"))
        btn_log_clear.configure(text=t("log_clear"))

    def toggle_theme() -> None:
        nonlocal theme_mode
        theme_mode = "light" if theme_mode == "dark" else "dark"
        store.update_settings({"theme": theme_mode})
        apply_theme()
        apply_texts()
        refresh_ui()

    def on_lang_change(_ev: Any = None) -> None:
        nonlocal lang_code
        chosen_label = lang_var.get()
        for code, lbl in LANGUAGES:
            if lbl == chosen_label:
                lang_code = code
                break
        store.update_settings({"language": lang_code})
        apply_texts()
        refresh_ui()

    # ------------------------------------------------------------------
    # REFRESH SNAPSHOT & LOGS
    # ------------------------------------------------------------------
    def refresh_ui() -> None:
        nonlocal snapshot, last_log_seq
        st = engine.status()
        logs = engine.get_logs()
        snapshot = store.get_public_snapshot(st, logs)
        p = PALETTES[theme_mode]

        if st.get("running"):
            eng_name = st.get("engine_version") or st.get("engine_kind") or "Xray"
            engine_status_var.set(t("status_running", engine=eng_name, count=len(st.get("active_ports") or [])))
            engine_lbl.configure(fg=p["green"])
        else:
            engine_status_var.set(t("status_stopped"))
            engine_lbl.configure(fg=p["muted"])

        global_lan = bool((snapshot.get("settings") or {}).get("allow_lan", False))

        # Refresh Ports
        sel_port = ports_tree.selection()
        ports_tree.delete(*ports_tree.get_children())
        for idx, s in enumerate(snapshot.get("ports") or []):
            is_lan = global_lan or bool(s.get("allow_lan"))
            host = "0.0.0.0" if is_lan else "127.0.0.1"
            port_txt = f"{host}:{s['port']}" + (" [LAN]" if is_lan else "")
            srv_txt = s.get("profile_name") or t("empty_slot")
            grp_txt = "—"
            if s.get("profile_id"):
                grp_txt = t("source_manual") if s.get("profile_source_type") == "manual" else (s.get("profile_source_name") or "—")
            chk = s.get("last_check") or {}
            if chk.get("ok"):
                cc = f" [{chk['country_code']}]" if chk.get("country_code") else ""
                ms = f" {chk['ping_ms']} ms" if chk.get("ping_ms") is not None else ""
                st_txt = f"● {chk.get('ip', 'OK')}{cc}{ms}"
            elif chk.get("error"):
                st_txt = f"✕ {chk['error'][:40]}"
            else:
                st_txt = t("ready")
            tag = "odd" if idx % 2 == 0 else "even"
            ports_tree.insert(
                "",
                "end",
                iid=s["id"],
                values=("●" if s.get("enabled") else "○", port_txt, s.get("label") or "", srv_txt, grp_txt, st_txt),
                tags=(tag,),
            )
        if sel_port and ports_tree.exists(sel_port[0]):
            ports_tree.selection_set(sel_port[0])

        # Refresh Profiles
        sel_prof = profs_tree.selection()
        profs_tree.delete(*profs_tree.get_children())
        for idx, pr in enumerate(snapshot.get("profiles") or []):
            grp = t("source_manual") if pr.get("source_type") == "manual" else (pr.get("source_name") or "—")
            bound = ", ".join(f":{b['port']}" for b in (pr.get("bound_ports") or [])) or "—"
            pchk = pr.get("last_check") or {}
            ping_txt = f"{pchk['ping_ms']} ms" if pchk.get("ping_ms") is not None else "—"
            tag = "odd" if idx % 2 == 0 else "even"
            profs_tree.insert(
                "",
                "end",
                iid=pr["id"],
                values=(pr["name"], str(pr["protocol"]).upper(), grp, bound, ping_txt),
                tags=(tag,),
            )
        if sel_prof and profs_tree.exists(sel_prof[0]):
            profs_tree.selection_set(sel_prof[0])

        # Refresh Subscriptions
        sel_sub = subs_tree.selection()
        subs_tree.delete(*subs_tree.get_children())
        for idx, sub in enumerate(snapshot.get("subscriptions") or []):
            tag = "odd" if idx % 2 == 0 else "even"
            subs_tree.insert(
                "",
                "end",
                iid=sub["id"],
                values=(sub["name"], sub["url"], sub.get("last_count", 0), sub.get("last_sync") or "—"),
                tags=(tag,),
            )
        if sel_sub and subs_tree.exists(sel_sub[0]):
            subs_tree.selection_set(sel_sub[0])

        # Refresh Logs
        if not log_paused:
            log_payload = engine.get_logs_since(last_log_seq)
            new_entries = log_payload.get("items") or []
            if new_entries:
                log_box.configure(state="normal")
                for e in new_entries:
                    txt_line = e.get("text", "") if isinstance(e, dict) else str(e)
                    log_box.insert("end", str(txt_line) + "\n")
                last_log_seq = int(log_payload.get("seq", last_log_seq))
                log_box.see("end")
                log_box.configure(state="disabled")

    def poll_loop() -> None:
        try:
            refresh_ui()
        except Exception:
            pass
        root.after(2000, poll_loop)

    # ------------------------------------------------------------------
    # DIALOGS & ACTIONS
    # ------------------------------------------------------------------
    def open_port_dialog(slot: dict[str, Any] | None = None) -> None:
        p = PALETTES[theme_mode]
        dlg = tk.Toplevel(root)
        dlg.title(t("dlg_port_edit") if slot else t("dlg_port_add"))
        dlg.configure(bg=p["bg"])
        dlg.resizable(False, False)
        dlg.transient(root)
        dlg.grab_set()

        port_var = tk.StringVar(value=str(slot["port"]) if slot else str(snapshot.get("next_free_port") or 10801))
        label_var = tk.StringVar(value=str(slot.get("label") or "") if slot else "")
        lan_var = tk.BooleanVar(value=bool(slot.get("allow_lan", False)) if slot else False)
        auth_var = tk.BooleanVar(value=bool(slot.get("lan_auth_enabled", False)) if slot else False)
        user_var = tk.StringVar(value=str(slot.get("lan_user") or "nodeflow") if slot else "nodeflow")
        pass_var = tk.StringVar(value=str(slot.get("lan_pass") or "") if slot else "")

        pad = {"padx": 10, "pady": 4}
        tk.Label(dlg, text=t("dlg_port_num"), bg=p["bg"], fg=p["fg"]).grid(row=0, column=0, sticky="w", **pad)
        tk.Entry(dlg, textvariable=port_var, bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"]).grid(row=0, column=1, sticky="ew", **pad)
        tk.Label(dlg, text=t("dlg_port_label"), bg=p["bg"], fg=p["fg"]).grid(row=1, column=0, sticky="w", **pad)
        tk.Entry(dlg, textvariable=label_var, bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"]).grid(row=1, column=1, sticky="ew", **pad)

        ttk.Checkbutton(
            dlg, text=t("dlg_allow_lan"), variable=lan_var, style="Lite.TCheckbutton",
        ).grid(row=2, column=0, columnspan=2, sticky="w", **pad)
        ttk.Checkbutton(
            dlg, text=t("dlg_lan_auth"), variable=auth_var, style="Lite.TCheckbutton",
        ).grid(row=3, column=0, columnspan=2, sticky="w", **pad)

        tk.Label(dlg, text=t("dlg_lan_user"), bg=p["bg"], fg=p["fg"]).grid(row=4, column=0, sticky="w", **pad)
        tk.Entry(dlg, textvariable=user_var, bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"]).grid(row=4, column=1, sticky="ew", **pad)
        tk.Label(dlg, text=t("dlg_lan_pass"), bg=p["bg"], fg=p["fg"]).grid(row=5, column=0, sticky="w", **pad)
        tk.Entry(dlg, textvariable=pass_var, show="*", bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"]).grid(row=5, column=1, sticky="ew", **pad)

        def do_fw() -> None:
            def _work() -> dict[str, Any]:
                return open_lan_port_in_firewall(int(port_var.get()))

            def _done(res: Any, err: Any) -> None:
                if err or not (res and res.get("ok")):
                    messagebox.showerror(t("msg_error"), err or (res or {}).get("error", "Error"), parent=dlg)
                else:
                    messagebox.showinfo(t("msg_done"), f"Firewall OK (port {port_var.get()})", parent=dlg)

            run_bg(_work, _done)

        ttk.Button(
            dlg, text=t("dlg_firewall_btn"), command=do_fw, style="Lite.TButton",
        ).grid(row=6, column=0, columnspan=2, sticky="w", **pad)

        def on_save() -> None:
            try:
                pnum = int(port_var.get().strip())
                if slot:
                    store.update_port(
                        slot["id"],
                        port=pnum,
                        label=label_var.get(),
                        allow_lan=lan_var.get(),
                        lan_auth_enabled=auth_var.get(),
                        lan_user=user_var.get().strip(),
                        lan_pass=pass_var.get().strip(),
                    )
                else:
                    store.add_port(
                        pnum,
                        label=label_var.get(),
                        allow_lan=lan_var.get(),
                        lan_auth_enabled=auth_var.get(),
                        lan_user=user_var.get().strip(),
                        lan_pass=pass_var.get().strip(),
                    )
                if engine.is_running():
                    run_bg(ctrl.restart_engine_if_running)
                dlg.destroy()
                refresh_ui()
            except Exception as exc:
                messagebox.showerror(t("msg_error"), str(exc), parent=dlg)

        bf = tk.Frame(dlg, bg=p["bg"])
        bf.grid(row=7, column=0, columnspan=2, sticky="e", padx=10, pady=10)
        ttk.Button(bf, text=t("dlg_cancel"), command=dlg.destroy, style="Lite.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(bf, text=t("dlg_save"), command=on_save, style="LitePrimary.TButton").pack(side="left")

    def open_links_dialog() -> None:
        p = PALETTES[theme_mode]
        dlg = tk.Toplevel(root)
        dlg.title(t("dlg_links_title"))
        dlg.geometry("540x280")
        dlg.configure(bg=p["bg"])
        dlg.transient(root)
        dlg.grab_set()
        txt = scrolledtext.ScrolledText(dlg, bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"], font=("Consolas", 9))
        txt.pack(fill="both", expand=True, padx=10, pady=10)

        def on_add() -> None:
            raw = txt.get("1.0", "end").strip()
            if not raw:
                return
            parsed, errs = parse_subscription_content(raw)
            if not parsed:
                messagebox.showerror(t("msg_error"), errs[0] if errs else "No valid links found", parent=dlg)
                return
            store.add_manual_profiles(parsed, auto_assign=False, create_slots=False)
            dlg.destroy()
            refresh_ui()
            status_msg.set(f"+{len(parsed)}")

        bf = tk.Frame(dlg, bg=p["bg"])
        bf.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(bf, text=t("dlg_links_btn"), command=on_add, style="LitePrimary.TButton").pack(side="right")
        ttk.Button(bf, text=t("dlg_cancel"), command=dlg.destroy, style="Lite.TButton").pack(side="right", padx=(0, 6))

    def open_settings_dialog() -> None:
        p = PALETTES[theme_mode]
        cur = store.get_settings()
        dlg = tk.Toplevel(root)
        dlg.title(t("dlg_settings_title"))
        dlg.configure(bg=p["bg"])
        dlg.resizable(False, False)
        dlg.transient(root)
        dlg.grab_set()

        core_var = tk.StringVar(value=str(cur.get("core_engine") or "xray"))
        fp_var = tk.StringVar(value=str(cur.get("utls_fingerprint") or "ios"))
        glan_var = tk.BooleanVar(value=bool(cur.get("allow_lan", False)))
        sync_var = tk.BooleanVar(value=bool(cur.get("sync_enabled", True)))

        pad = {"padx": 10, "pady": 5}
        tk.Label(dlg, text=t("set_core"), bg=p["bg"], fg=p["fg"]).grid(row=0, column=0, sticky="w", **pad)
        ttk.Combobox(dlg, textvariable=core_var, values=["xray", "sing-box"], state="readonly", width=16).grid(row=0, column=1, sticky="ew", **pad)
        tk.Label(dlg, text=t("set_fp"), bg=p["bg"], fg=p["fg"]).grid(row=1, column=0, sticky="w", **pad)
        ttk.Combobox(dlg, textvariable=fp_var, values=["ios", "chrome", "firefox", "safari", "edge", "random", "keep"], state="readonly", width=16).grid(row=1, column=1, sticky="ew", **pad)
        ttk.Checkbutton(
            dlg, text=t("set_global_lan"), variable=glan_var, style="Lite.TCheckbutton",
        ).grid(row=2, column=0, columnspan=2, sticky="w", **pad)
        ttk.Checkbutton(
            dlg, text=t("set_sync"), variable=sync_var, style="Lite.TCheckbutton",
        ).grid(row=3, column=0, columnspan=2, sticky="w", **pad)

        def on_save() -> None:
            store.update_settings({
                "core_engine": core_var.get(),
                "utls_fingerprint": fp_var.get(),
                "allow_lan": glan_var.get(),
                "sync_enabled": sync_var.get(),
            })
            if engine.is_running():
                run_bg(ctrl.restart_engine_if_running)
            dlg.destroy()
            refresh_ui()
            status_msg.set(t("msg_done"))

        bf = tk.Frame(dlg, bg=p["bg"])
        bf.grid(row=4, column=0, columnspan=2, sticky="e", padx=10, pady=10)
        ttk.Button(bf, text=t("dlg_cancel"), command=dlg.destroy, style="Lite.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(bf, text=t("dlg_save"), command=on_save, style="LitePrimary.TButton").pack(side="left")

    def build_lan_link(slot: dict[str, Any]) -> str:
        host = get_local_lan_ip() or "127.0.0.1"
        remark = urllib.parse.quote(str(slot.get("label") or f"Port {slot['port']}"), safe="")
        if slot.get("lan_auth_enabled") and slot.get("lan_user") and slot.get("lan_pass"):
            u = urllib.parse.quote(str(slot["lan_user"]).strip(), safe="")
            pw = urllib.parse.quote(str(slot["lan_pass"]).strip(), safe="")
            return f"socks5://{u}:{pw}@{host}:{slot['port']}#{remark}"
        return f"socks5://{host}:{slot['port']}#{remark}"

    # --- Context menu for Ports ---
    def on_ports_rclick(ev: Any) -> None:
        iid = ports_tree.identify_row(ev.y)
        if not iid:
            return
        ports_tree.selection_set(iid)
        slot = next((s for s in (snapshot.get("ports") or []) if s["id"] == iid), None)
        if not slot:
            return
        menu = tk.Menu(root, tearoff=0)
        pick_menu = tk.Menu(menu, tearoff=0)
        pick_menu.add_command(
            label=t("empty_slot"),
            command=lambda: (store.update_port(slot["id"], profile_id=None), run_bg(ctrl.restart_engine_if_running), refresh_ui()),
        )
        pick_menu.add_separator()
        for pr in snapshot.get("profiles") or []:
            grp = t("source_manual") if pr.get("source_type") == "manual" else (pr.get("source_name") or "")
            lbl = f"{pr['name']}  [{grp}]" if grp else pr["name"]
            pick_menu.add_command(
                label=lbl,
                command=lambda pid=pr["id"]: (store.update_port(slot["id"], profile_id=pid, enabled=True), run_bg(ctrl.restart_engine_if_running), refresh_ui()),
            )
        menu.add_cascade(label=t("ctx_pick_server"), menu=pick_menu)
        menu.add_command(
            label=t("ctx_toggle"),
            command=lambda: (store.update_port(slot["id"], enabled=not bool(slot.get("enabled"))), run_bg(ctrl.restart_engine_if_running), refresh_ui()),
        )
        menu.add_command(label=t("ctx_check"), command=lambda: run_bg(lambda: ctrl.check_ports(slot_id=slot["id"])))
        menu.add_command(label=t("ctx_edit"), command=lambda: open_port_dialog(slot))
        menu.add_separator()
        menu.add_command(label=t("ctx_copy_local", port=slot["port"]), command=lambda: copy_to_clipboard(f"127.0.0.1:{slot['port']}"))
        global_lan = bool((snapshot.get("settings") or {}).get("allow_lan", False))
        if global_lan or slot.get("allow_lan"):
            menu.add_command(label=t("ctx_copy_lan_link"), command=lambda: copy_to_clipboard(build_lan_link(slot)))
        menu.add_separator()
        menu.add_command(
            label=t("ctx_delete"),
            command=lambda: (
                store.delete_port(slot["id"]),
                run_bg(ctrl.restart_engine_if_running),
                refresh_ui(),
            ) if messagebox.askyesno(t("ctx_delete"), t("msg_confirm_del", name=f":{slot['port']}")) else None,
        )
        menu.tk_popup(ev.x_root, ev.y_root)

    def on_ports_dblclick(ev: Any) -> None:
        iid = ports_tree.identify_row(ev.y)
        slot = next((s for s in (snapshot.get("ports") or []) if s["id"] == iid), None)
        if slot:
            open_port_dialog(slot)

    # --- Context menu for Profiles ---
    def on_profs_rclick(ev: Any) -> None:
        iid = profs_tree.identify_row(ev.y)
        if not iid:
            return
        profs_tree.selection_set(iid)
        prof = next((p for p in (snapshot.get("profiles") or []) if p["id"] == iid), None)
        if not prof:
            return
        menu = tk.Menu(root, tearoff=0)
        assign_menu = tk.Menu(menu, tearoff=0)
        for s in snapshot.get("ports") or []:
            assign_menu.add_command(
                label=f":{s['port']} ({s.get('label') or ''})",
                command=lambda sid=s["id"]: (store.update_port(sid, profile_id=prof["id"], enabled=True), run_bg(ctrl.restart_engine_if_running), refresh_ui()),
            )
        menu.add_cascade(label=t("ctx_assign_port"), menu=assign_menu)
        menu.add_command(label=t("ctx_ping_prof"), command=lambda: run_bg(lambda: ctrl.ping_profiles(profile_id=prof["id"])))
        menu.add_command(
            label=t("ctx_rename"),
            command=lambda: (
                (new_n := simpledialog.askstring(t("ctx_rename"), t("dlg_port_label"), initialvalue=prof["name"], parent=root))
                and (store.rename_profile(prof["id"], new_n), refresh_ui())
            ),
        )
        menu.add_command(
            label=t("ctx_delete"),
            command=lambda: (
                store.delete_profile(prof["id"]),
                run_bg(ctrl.restart_engine_if_running),
                refresh_ui(),
            ) if messagebox.askyesno(t("ctx_delete"), t("msg_confirm_del", name=prof["name"])) else None,
        )
        menu.tk_popup(ev.x_root, ev.y_root)

    # --- Subscription Actions ---
    def add_sub_action() -> None:
        url = sub_url_var.get().strip()
        name = sub_name_var.get().strip()
        if not url:
            return
        if url.lower().startswith(("vless://", "vmess://", "trojan://", "ss://", "socks://", "socks5://")):
            parsed, errs = parse_subscription_content(url)
            if not parsed:
                messagebox.showerror(t("msg_error"), errs[0] if errs else "Invalid link")
                return
            store.add_manual_profiles(parsed, auto_assign=False, create_slots=False)
            sub_url_var.set("")
            refresh_ui()
            return
        try:
            sub = store.add_subscription(name, url)
            sub_url_var.set("")
            sub_name_var.set("")
            refresh_ui()
            run_bg(lambda: ctrl.sync_subscriptions(sub_id=sub["id"]))
        except Exception as exc:
            messagebox.showerror(t("msg_error"), str(exc))

    def get_selected_sub() -> dict[str, Any] | None:
        sel = subs_tree.selection()
        if not sel:
            return None
        return next((s for s in (snapshot.get("subscriptions") or []) if s["id"] == sel[0]), None)

    def sync_selected_sub() -> None:
        sub = get_selected_sub()
        run_bg(lambda: ctrl.sync_subscriptions(sub_id=sub["id"] if sub else None))

    def rename_selected_sub() -> None:
        sub = get_selected_sub()
        if not sub:
            return
        new_n = simpledialog.askstring(t("sub_btn_rename"), t("col_sub_name"), initialvalue=sub["name"], parent=root)
        if new_n and new_n.strip():
            store.rename_subscription(sub["id"], new_n.strip())
            refresh_ui()

    def copy_selected_sub() -> None:
        sub = get_selected_sub()
        if sub:
            copy_to_clipboard(sub["url"])

    def delete_selected_sub() -> None:
        sub = get_selected_sub()
        if sub and messagebox.askyesno(t("sub_btn_del"), t("msg_confirm_del", name=sub["name"])):
            store.delete_subscription(sub["id"], remove_profiles=True)
            run_bg(ctrl.restart_engine_if_running)
            refresh_ui()

    def smart_ping() -> None:
        cur_tab = notebook.index(notebook.select())
        if cur_tab == 1:
            run_bg(ctrl.ping_profiles)
        else:
            run_bg(ctrl.check_ports)

    def toggle_log_pause() -> None:
        nonlocal log_paused
        log_paused = not log_paused
        apply_texts()

    def clear_logs() -> None:
        nonlocal last_log_seq
        last_log_seq = engine.clear_logs()
        log_box.configure(state="normal")
        log_box.delete("1.0", "end")
        log_box.configure(state="disabled")

    # Wire controls
    theme_btn.configure(command=toggle_theme)
    lang_box.bind("<<ComboboxSelected>>", on_lang_change)
    btn_add_port.configure(command=lambda: open_port_dialog(None))
    btn_add_link.configure(command=open_links_dialog)
    btn_sync_subs.configure(command=lambda: run_bg(ctrl.sync_subscriptions))
    btn_ping.configure(command=smart_ping)
    btn_settings.configure(command=open_settings_dialog)
    btn_start.configure(command=lambda: run_bg(ctrl.start_engine))
    btn_stop.configure(command=lambda: run_bg(ctrl.stop_engine))
    btn_sub_add.configure(command=add_sub_action)
    btn_sub_links.configure(command=open_links_dialog)
    btn_sub_sync.configure(command=sync_selected_sub)
    btn_sub_rename.configure(command=rename_selected_sub)
    btn_sub_copy.configure(command=copy_selected_sub)
    btn_sub_del.configure(command=delete_selected_sub)
    btn_log_pause.configure(command=toggle_log_pause)
    btn_log_copy.configure(command=lambda: copy_to_clipboard(log_box.get("1.0", "end").strip()))
    btn_log_clear.configure(command=clear_logs)

    ports_tree.bind("<Button-3>", on_ports_rclick)
    ports_tree.bind("<Button-2>", on_ports_rclick)
    ports_tree.bind("<Double-1>", on_ports_dblclick)
    profs_tree.bind("<Button-3>", on_profs_rclick)
    profs_tree.bind("<Button-2>", on_profs_rclick)

    def on_close() -> None:
        ctrl.stop_background_tasks()
        engine.stop()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    apply_theme()
    apply_texts()
    refresh_ui()
    root.after(2000, poll_loop)
    root.mainloop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="NodeFlowPC Lite (Pure Python tkinter)")
    parser.add_argument("--allow-multiple", action="store_true")
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--smoke-report", type=str, default=None)
    args = parser.parse_args()

    if args.smoke_test:
        return run_lite_smoke_test(args.smoke_report)

    try:
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except Exception:
        pass

    guard = LiteSingleInstance()
    if not args.allow_multiple and not guard.acquire():
        return 0
    try:
        return run_gui()
    finally:
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
