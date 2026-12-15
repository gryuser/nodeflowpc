from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from app.firewall import open_lan_port_in_firewall
from app.lite_i18n import LANGUAGES, tr
from app.lite_icons import build_icons
from app.monitor import PortRouterController
from app.parsers import parse_subscription_content
from app.paths import get_app_home_dir, get_data_dir, get_runtime_dir, get_singbox_bin, get_xray_bin
from app.singbox import SingBoxManager
from app.state import StateStore, get_local_lan_ip
from app.version import APP_VERSION

LITE_MUTEX_PREFIX = "Local\\NodeFlowPCLiteMutex"
ERROR_ALREADY_EXISTS = 183

PALETTES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#f0f0f0",
        "toolbar": "#f5f6f7",
        "panel": "#f5f6f7",
        "surface": "#ffffff",
        "row_odd": "#ffffff",
        "row_even": "#f7f9fc",
        "sel_bg": "#cce8ff",
        "sel_fg": "#000000",
        "head_bg": "#f3f4f6",
        "fg": "#1e1e1e",
        "muted": "#666666",
        "border": "#c8cdd4",
        "sep": "#d0d5dd",
        "btn_bg": "#f0f0f0",
        "btn_hover": "#e2eefb",
        "btn_hover_bd": "#99c1f1",
        "tab_active_bg": "#dceeff",
        "tab_active_bd": "#5b9bd5",
        "accent": "#0078d7",
        "row_active_fg": "#1a5fb4",
        "row_disabled_fg": "#7a7a7a",
        "row_error_fg": "#c62828",
        "green": "#15803d",
        "red": "#c62828",
        "input_bg": "#ffffff",
        "log_bg": "#ffffff",
        "log_fg": "#1e1e1e",
        "tooltip_bg": "#ffffe1",
        "tooltip_fg": "#111111",
    },
    "dark": {
        "bg": "#1e1e1e",
        "toolbar": "#252526",
        "panel": "#252526",
        "surface": "#1b1b1c",
        "row_odd": "#1b1b1c",
        "row_even": "#212123",
        "sel_bg": "#264f78",
        "sel_fg": "#ffffff",
        "head_bg": "#2d2d30",
        "fg": "#e2e2e2",
        "muted": "#9a9a9a",
        "border": "#3c3c3c",
        "sep": "#3a3a3c",
        "btn_bg": "#2d2d30",
        "btn_hover": "#37373d",
        "btn_hover_bd": "#52525b",
        "tab_active_bg": "#264f78",
        "tab_active_bd": "#4fc1ff",
        "accent": "#3794ff",
        "row_active_fg": "#6cb6ff",
        "row_disabled_fg": "#7c7c7c",
        "row_error_fg": "#f48771",
        "green": "#4ade80",
        "red": "#f87171",
        "input_bg": "#141414",
        "log_bg": "#141414",
        "log_fg": "#dcdcdc",
        "tooltip_bg": "#2d2d30",
        "tooltip_fg": "#f0f0f0",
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


def _open_folder_in_os(path: Path) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass


def run_gui() -> int:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, simpledialog, ttk

    store = StateStore()
    engine = SingBoxManager()
    ctrl = PortRouterController(store, engine)
    ctrl.auto_start_if_enabled()
    ctrl.start_background_tasks()

    root = tk.Tk()
    root.geometry("1120x680")
    root.minsize(820, 520)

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

    icons = build_icons(root)

    settings = store.get_settings()
    lang_code = str(settings.get("language") or "ru")
    if lang_code not in {c for c, _ in LANGUAGES}:
        lang_code = "ru"
    raw_theme = str(settings.get("theme") or "light")
    theme_mode = "dark" if raw_theme == "dark" else "light"

    def t(key: str, **kw: object) -> str:
        return tr(lang_code, key, **kw)

    # --- UI State ---
    log_paused = False
    last_log_seq = 0
    snapshot: dict[str, Any] = {}
    selected_port_id: str | None = None
    active_bottom_tab = "general"  # general | servers | subs | logs
    filter_status = "all"          # all | active | disabled | empty | lan | error
    filter_group = "__all__"       # __all__ | __manual__ | <source_name>
    filter_proto = "__all__"       # __all__ | vless | vmess | trojan | ss | socks | http
    sort_col = "port"
    sort_rev = False

    show_sidebar_var = tk.BooleanVar(value=True)
    show_dock_var = tk.BooleanVar(value=True)
    status_msg = tk.StringVar(value=t("ready"))
    search_var = tk.StringVar()
    srv_search_var = tk.StringVar()
    sub_url_var = tk.StringVar()
    sub_name_var = tk.StringVar()
    lang_menu_var = tk.StringVar(value=lang_code)

    # Tooltip helper
    class Tooltip:
        def __init__(self, widget: Any, text_fn: Any) -> None:
            self.widget = widget
            self.text_fn = text_fn
            self.tw: tk.Toplevel | None = None
            self.after_id: str | None = None
            widget.bind("<Enter>", self._schedule, add="+")
            widget.bind("<Leave>", self._hide, add="+")
            widget.bind("<ButtonPress>", self._hide, add="+")

        def _schedule(self, _ev: Any = None) -> None:
            self._cancel()
            self.after_id = self.widget.after(420, self._show)

        def _cancel(self) -> None:
            if self.after_id:
                try:
                    self.widget.after_cancel(self.after_id)
                except Exception:
                    pass
                self.after_id = None

        def _show(self) -> None:
            self._hide()
            txt = self.text_fn() if callable(self.text_fn) else str(self.text_fn)
            if not txt:
                return
            p = PALETTES[theme_mode]
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
            tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(f"+{x}+{y}")
            lbl = tk.Label(
                tw,
                text=txt,
                bg=p["tooltip_bg"],
                fg=p["tooltip_fg"],
                relief="solid",
                bd=1,
                padx=6,
                pady=2,
                font=("Segoe UI", 8),
            )
            lbl.pack()
            self.tw = tw

        def _hide(self, _ev: Any = None) -> None:
            self._cancel()
            if self.tw is not None:
                try:
                    self.tw.destroy()
                except Exception:
                    pass
                self.tw = None

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    # ------------------------------------------------------------------
    # 1. MENU BAR (Classic Desktop Client)
    # ------------------------------------------------------------------
    menubar = tk.Menu(root)
    root.configure(menu=menubar)

    menu_ports = tk.Menu(menubar, tearoff=0)
    menu_engine = tk.Menu(menubar, tearoff=0)
    menu_view = tk.Menu(menubar, tearoff=0)
    menu_lang = tk.Menu(menu_view, tearoff=0)
    menu_tools = tk.Menu(menubar, tearoff=0)
    menu_help = tk.Menu(menubar, tearoff=0)

    def rebuild_menus() -> None:
        menubar.delete(0, "end")
        for m in (menu_ports, menu_engine, menu_view, menu_lang, menu_tools, menu_help):
            m.delete(0, "end")

        menu_ports.add_command(label=t("menu_add_port"), command=lambda: open_port_dialog(None))
        menu_ports.add_command(label=t("menu_add_links"), command=open_links_dialog)
        menu_ports.add_command(label=t("menu_sync_subs"), command=lambda: run_bg(ctrl.sync_subscriptions))
        menu_ports.add_separator()
        menu_ports.add_command(label=t("menu_exit"), command=on_close)

        menu_engine.add_command(label=t("menu_start"), command=lambda: run_bg(ctrl.start_engine))
        menu_engine.add_command(label=t("menu_stop"), command=lambda: run_bg(ctrl.stop_engine))
        menu_engine.add_command(label=t("menu_restart"), command=lambda: run_bg(ctrl.restart_engine_if_running))
        menu_engine.add_separator()
        menu_engine.add_command(label=t("menu_check_ports"), command=lambda: run_bg(ctrl.check_ports))
        menu_engine.add_command(label=t("menu_ping_profs"), command=lambda: run_bg(ctrl.ping_profiles))
        menu_engine.add_separator()
        menu_engine.add_command(label=t("menu_clear_logs"), command=clear_logs)

        for code, lbl in LANGUAGES:
            menu_lang.add_radiobutton(
                label=f"{lbl} ({code})",
                variable=lang_menu_var,
                value=code,
                command=lambda c=code: set_language(c),
            )
        menu_view.add_command(label=t("menu_toggle_theme"), command=toggle_theme)
        menu_view.add_cascade(label=t("menu_language"), menu=menu_lang)
        menu_view.add_separator()
        menu_view.add_checkbutton(label=t("menu_show_sidebar"), variable=show_sidebar_var, command=apply_layout_visibility)
        menu_view.add_checkbutton(label=t("menu_show_dock"), variable=show_dock_var, command=apply_layout_visibility)

        menu_tools.add_command(label=t("menu_settings"), command=open_settings_dialog)
        menu_tools.add_separator()
        menu_tools.add_command(label=t("menu_open_data"), command=lambda: _open_folder_in_os(get_data_dir()))
        menu_tools.add_command(label=t("menu_copy_lan_ip"), command=lambda: copy_to_clipboard(get_local_lan_ip() or "127.0.0.1"))

        menu_help.add_command(
            label=t("menu_about"),
            command=lambda: messagebox.showinfo(t("app_title"), t("about_text", ver=APP_VERSION), parent=root),
        )

        menubar.add_cascade(label=t("menu_ports"), menu=menu_ports)
        menubar.add_cascade(label=t("menu_engine"), menu=menu_engine)
        menubar.add_cascade(label=t("menu_view"), menu=menu_view)
        menubar.add_cascade(label=t("menu_tools"), menu=menu_tools)
        menubar.add_cascade(label=t("menu_help"), menu=menu_help)

    # ------------------------------------------------------------------
    # 2. ICON TOOLBAR (Qt / Classic Desktop style + right Search)
    # ------------------------------------------------------------------
    toolbar = tk.Frame(root, height=34)
    toolbar.pack(fill="x", side="top")
    toolbar_sep = tk.Frame(root, height=1)
    toolbar_sep.pack(fill="x", side="top")

    toolbar_buttons: list[tk.Button] = []

    def make_tb_btn(parent: Any, icon_key: str, cmd: Any, tip_key: str) -> tk.Button:
        btn = tk.Button(
            parent,
            image=icons[icon_key],
            command=cmd,
            relief="flat",
            bd=1,
            padx=5,
            pady=4,
            cursor="hand2",
            takefocus=False,
        )
        btn.pack(side="left", padx=2, pady=3)
        Tooltip(btn, lambda k=tip_key: t(k))

        def _enter(_e: Any) -> None:
            p = PALETTES[theme_mode]
            btn.configure(bg=p["btn_hover"], highlightbackground=p["btn_hover_bd"], relief="solid")

        def _leave(_e: Any) -> None:
            p = PALETTES[theme_mode]
            btn.configure(bg=p["toolbar"], relief="flat")

        btn.bind("<Enter>", _enter)
        btn.bind("<Leave>", _leave)
        toolbar_buttons.append(btn)
        return btn

    def make_tb_sep(parent: Any) -> tk.Frame:
        s = tk.Frame(parent, width=1, height=20)
        s.pack(side="left", padx=5, pady=5)
        return s

    tb_seps: list[tk.Frame] = []

    # Order adapted for NodeFlowPC (Core controls -> Port/Link -> Sync/Ping -> Delete/Settings)
    tb_start = make_tb_btn(toolbar, "play", lambda: run_bg(ctrl.start_engine), "btn_start")
    tb_stop = make_tb_btn(toolbar, "stop", lambda: run_bg(ctrl.stop_engine), "btn_stop")
    tb_seps.append(make_tb_sep(toolbar))
    tb_add_port = make_tb_btn(toolbar, "add_port", lambda: open_port_dialog(None), "btn_add_port")
    tb_add_link = make_tb_btn(toolbar, "add_link", lambda: open_links_dialog(), "btn_add_link")
    tb_sync = make_tb_btn(toolbar, "sync", lambda: run_bg(ctrl.sync_subscriptions), "btn_sync_subs")
    tb_ping = make_tb_btn(toolbar, "ping", lambda: smart_ping(), "btn_ping")
    tb_seps.append(make_tb_sep(toolbar))
    tb_del = make_tb_btn(toolbar, "delete", lambda: delete_selected_item(), "btn_delete")
    tb_settings = make_tb_btn(toolbar, "settings", lambda: open_settings_dialog(), "btn_settings")

    # Right side of toolbar: LAN indicator, Theme icon, Filter input
    tb_lan_btn = tk.Button(
        toolbar,
        image=icons["lock_local"],
        command=lambda: open_settings_dialog(),
        relief="flat",
        bd=1,
        padx=4,
        pady=4,
        cursor="hand2",
        takefocus=False,
    )
    tb_lan_btn.pack(side="right", padx=(2, 6), pady=3)
    Tooltip(tb_lan_btn, lambda: t("set_global_lan"))
    toolbar_buttons.append(tb_lan_btn)

    tb_theme_btn = tk.Button(
        toolbar,
        image=icons["theme_moon"],
        command=lambda: toggle_theme(),
        relief="flat",
        bd=1,
        padx=4,
        pady=4,
        cursor="hand2",
        takefocus=False,
    )
    tb_theme_btn.pack(side="right", padx=2, pady=3)
    Tooltip(tb_theme_btn, lambda: t("theme_dark") if theme_mode == "light" else t("theme_light"))
    toolbar_buttons.append(tb_theme_btn)

    search_wrap = tk.Frame(toolbar, bd=1, relief="solid")
    search_wrap.pack(side="right", padx=(6, 6), pady=4)
    search_icon_lbl = tk.Label(search_wrap, image=icons["search"], padx=3)
    search_icon_lbl.pack(side="left")
    search_entry = tk.Entry(search_wrap, textvariable=search_var, width=24, bd=0, font=("Segoe UI", 9))
    search_entry.pack(side="left", padx=(2, 2), pady=2)
    search_clear_btn = tk.Button(
        search_wrap,
        text="×",
        bd=0,
        relief="flat",
        padx=4,
        cursor="hand2",
        font=("Segoe UI", 9, "bold"),
        command=lambda: search_var.set(""),
    )
    search_clear_btn.pack(side="right")

    # ------------------------------------------------------------------
    # 3. MAIN 3-PANE WORKSPACE (Sidebar | Top Ports Table / Bottom Dock)
    # ------------------------------------------------------------------
    main_pane = tk.PanedWindow(root, orient="horizontal", sashwidth=4, sashrelief="flat", bd=0)
    main_pane.pack(fill="both", expand=True)

    # --- LEFT SIDEBAR (Filters with counters) ---
    sidebar_frame = tk.Frame(main_pane, width=205)
    sidebar_tree = ttk.Treeview(sidebar_frame, show="tree", selectmode="browse", style="Sidebar.Treeview")
    sidebar_vsb = ttk.Scrollbar(sidebar_frame, orient="vertical", command=sidebar_tree.yview)
    sidebar_tree.configure(yscrollcommand=sidebar_vsb.set)
    sidebar_tree.pack(side="left", fill="both", expand=True)
    sidebar_vsb.pack(side="right", fill="y")

    # --- RIGHT VERTICAL PANED WINDOW (Ports Table + Bottom Inspector Dock) ---
    right_pane = tk.PanedWindow(main_pane, orient="vertical", sashwidth=5, sashrelief="flat", bd=0)

    main_pane.add(sidebar_frame, minsize=150, width=205)
    main_pane.add(right_pane, minsize=520)

    # --- TOP: PORTS TABLE ---
    ports_panel = tk.Frame(right_pane, bd=1, relief="solid")
    ports_cols = ("on", "port", "label", "server", "group", "ping", "status")
    ports_tree = ttk.Treeview(ports_panel, columns=ports_cols, show="headings", selectmode="browse")
    ports_vsb = ttk.Scrollbar(ports_panel, orient="vertical", command=ports_tree.yview)
    ports_hsb = ttk.Scrollbar(ports_panel, orient="horizontal", command=ports_tree.xview)
    ports_tree.configure(yscrollcommand=ports_vsb.set, xscrollcommand=ports_hsb.set)
    ports_vsb.pack(side="right", fill="y")
    ports_hsb.pack(side="bottom", fill="x")
    ports_tree.pack(side="left", fill="both", expand=True)

    ports_tree.column("on", width=86, anchor="w", stretch=False)
    ports_tree.column("port", width=155, anchor="w", stretch=False)
    ports_tree.column("label", width=130, anchor="w")
    ports_tree.column("server", width=215, anchor="w")
    ports_tree.column("group", width=135, anchor="w")
    ports_tree.column("ping", width=75, anchor="e", stretch=False)
    ports_tree.column("status", width=180, anchor="w")

    # --- BOTTOM: INSPECTOR DOCK (with tabs along bottom edge like qBittorrent) ---
    dock_panel = tk.Frame(right_pane, bd=1, relief="solid")
    dock_body = tk.Frame(dock_panel)
    dock_body.pack(fill="both", expand=True)

    dock_tab_sep = tk.Frame(dock_panel, height=1)
    dock_tab_sep.pack(fill="x", side="top")

    dock_tabbar = tk.Frame(dock_panel, height=30)
    dock_tabbar.pack(fill="x", side="bottom")

    right_pane.add(ports_panel, minsize=180, height=310)
    right_pane.add(dock_panel, minsize=150, height=230)

    # --- Dock Tab 1: General (Selected Port Details + Quick Actions) ---
    page_general = tk.Frame(dock_body)
    gen_empty_lbl = tk.Label(page_general, font=("Segoe UI", 9), anchor="w", padx=12, pady=12)
    gen_content = tk.Frame(page_general)

    gen_grid = tk.Frame(gen_content)
    gen_grid.pack(fill="both", expand=True, padx=10, pady=(8, 4))

    gen_labels_k: dict[str, tk.Label] = {}
    gen_labels_v: dict[str, tk.Label] = {}
    gen_fields = [
        ("port_addr", "gen_port_addr", 0, 0),
        ("lan_addr", "gen_lan_addr", 0, 2),
        ("server", "gen_server", 1, 0),
        ("group", "gen_group", 1, 2),
        ("proto", "gen_proto", 2, 0),
        ("auth", "gen_auth", 2, 2),
        ("exit_ip", "gen_exit_ip", 3, 0),
        ("ping", "gen_ping", 3, 2),
    ]
    for fid, tkey, r, c in gen_fields:
        lk = tk.Label(gen_grid, font=("Segoe UI", 9, "bold"), anchor="w")
        lk.grid(row=r, column=c, sticky="w", padx=(0, 8), pady=3)
        lv = tk.Label(gen_grid, font=("Segoe UI", 9), anchor="w")
        lv.grid(row=r, column=c + 1, sticky="w", padx=(0, 24), pady=3)
        gen_labels_k[fid] = lk
        gen_labels_v[fid] = lv
    gen_grid.columnconfigure(1, weight=1)
    gen_grid.columnconfigure(3, weight=1)

    gen_actions = tk.Frame(gen_content)
    gen_actions.pack(fill="x", padx=10, pady=(4, 8))
    btn_gen_pick = ttk.Button(gen_actions, style="Qt.TButton")
    btn_gen_toggle = ttk.Button(gen_actions, style="Qt.TButton")
    btn_gen_check = ttk.Button(gen_actions, style="Qt.TButton")
    btn_gen_edit = ttk.Button(gen_actions, style="Qt.TButton")
    btn_gen_copy = ttk.Button(gen_actions, style="Qt.TButton")
    btn_gen_lan = ttk.Button(gen_actions, style="Qt.TButton")
    btn_gen_fw = ttk.Button(gen_actions, style="Qt.TButton")
    for b in (btn_gen_pick, btn_gen_toggle, btn_gen_check, btn_gen_edit, btn_gen_copy, btn_gen_lan, btn_gen_fw):
        b.pack(side="left", padx=(0, 5))

    # --- Dock Tab 2: Servers (Profiles list with quick assign to selected port) ---
    page_servers = tk.Frame(dock_body)
    srv_bar = tk.Frame(page_servers)
    srv_bar.pack(fill="x", padx=6, pady=4)
    btn_srv_assign = ttk.Button(srv_bar, style="Qt.TButton")
    btn_srv_assign.pack(side="left", padx=(0, 5))
    btn_srv_ping = ttk.Button(srv_bar, style="Qt.TButton")
    btn_srv_ping.pack(side="left", padx=(0, 5))

    srv_search_wrap = tk.Frame(srv_bar, bd=1, relief="solid")
    srv_search_wrap.pack(side="right")
    srv_search_icon = tk.Label(srv_search_wrap, image=icons["search"], padx=2)
    srv_search_icon.pack(side="left")
    srv_search_entry = tk.Entry(srv_search_wrap, textvariable=srv_search_var, width=22, bd=0, font=("Segoe UI", 9))
    srv_search_entry.pack(side="left", padx=2, pady=1)

    profs_wrap = tk.Frame(page_servers)
    profs_wrap.pack(fill="both", expand=True)
    profs_cols = ("name", "proto", "group", "bound", "ping")
    profs_tree = ttk.Treeview(profs_wrap, columns=profs_cols, show="headings", selectmode="browse")
    profs_vsb = ttk.Scrollbar(profs_wrap, orient="vertical", command=profs_tree.yview)
    profs_tree.configure(yscrollcommand=profs_vsb.set)
    profs_vsb.pack(side="right", fill="y")
    profs_tree.pack(side="left", fill="both", expand=True)

    profs_tree.column("name", width=270, anchor="w")
    profs_tree.column("proto", width=75, anchor="center", stretch=False)
    profs_tree.column("group", width=165, anchor="w")
    profs_tree.column("bound", width=110, anchor="w")
    profs_tree.column("ping", width=90, anchor="e", stretch=False)

    # --- Dock Tab 3: Subscriptions ---
    page_subs = tk.Frame(dock_body)
    sub_form = tk.Frame(page_subs)
    sub_form.pack(fill="x", padx=6, pady=4)
    lbl_sub_url = tk.Label(sub_form, font=("Segoe UI", 9))
    lbl_sub_url.pack(side="left")
    ent_sub_url = tk.Entry(sub_form, textvariable=sub_url_var, width=34, font=("Segoe UI", 9))
    ent_sub_url.pack(side="left", padx=(4, 8), fill="x", expand=True)
    lbl_sub_name = tk.Label(sub_form, font=("Segoe UI", 9))
    lbl_sub_name.pack(side="left")
    ent_sub_name = tk.Entry(sub_form, textvariable=sub_name_var, width=14, font=("Segoe UI", 9))
    ent_sub_name.pack(side="left", padx=(4, 6))
    btn_sub_add = ttk.Button(sub_form, style="Qt.TButton")
    btn_sub_add.pack(side="left", padx=(0, 4))
    btn_sub_links = ttk.Button(sub_form, style="Qt.TButton")
    btn_sub_links.pack(side="left", padx=(0, 4))
    btn_sub_sync = ttk.Button(sub_form, style="Qt.TButton")
    btn_sub_sync.pack(side="left", padx=(0, 4))
    btn_sub_rename = ttk.Button(sub_form, style="Qt.TButton")
    btn_sub_rename.pack(side="left", padx=(0, 4))
    btn_sub_copy = ttk.Button(sub_form, style="Qt.TButton")
    btn_sub_copy.pack(side="left", padx=(0, 4))
    btn_sub_del = ttk.Button(sub_form, style="Qt.TButton")
    btn_sub_del.pack(side="left")

    subs_wrap = tk.Frame(page_subs)
    subs_wrap.pack(fill="both", expand=True)
    subs_cols = ("name", "url", "count", "sync")
    subs_tree = ttk.Treeview(subs_wrap, columns=subs_cols, show="headings", selectmode="browse")
    subs_vsb = ttk.Scrollbar(subs_wrap, orient="vertical", command=subs_tree.yview)
    subs_tree.configure(yscrollcommand=subs_vsb.set)
    subs_vsb.pack(side="right", fill="y")
    subs_tree.pack(side="left", fill="both", expand=True)
    subs_tree.column("name", width=180, anchor="w")
    subs_tree.column("url", width=390, anchor="w")
    subs_tree.column("count", width=75, anchor="center", stretch=False)
    subs_tree.column("sync", width=130, anchor="w", stretch=False)

    # --- Dock Tab 4: Core Logs ---
    page_logs = tk.Frame(dock_body)
    log_bar = tk.Frame(page_logs)
    log_bar.pack(fill="x", padx=6, pady=3)
    btn_log_pause = ttk.Button(log_bar, style="Qt.TButton")
    btn_log_copy = ttk.Button(log_bar, style="Qt.TButton")
    btn_log_clear = ttk.Button(log_bar, style="Qt.TButton")
    for b in (btn_log_pause, btn_log_copy, btn_log_clear):
        b.pack(side="left", padx=(0, 5))
    log_box = scrolledtext.ScrolledText(page_logs, wrap="none", font=("Consolas", 9), state="disabled", bd=0)
    log_box.pack(fill="both", expand=True)

    dock_pages: dict[str, tk.Frame] = {
        "general": page_general,
        "servers": page_servers,
        "subs": page_subs,
        "logs": page_logs,
    }

    # Bottom tab buttons (qBittorrent bottom bar style)
    dock_tab_btns: dict[str, tk.Button] = {}
    tab_defs = [
        ("general", "info", "btab_general"),
        ("servers", "servers", "btab_servers"),
        ("subs", "subs", "btab_subs"),
        ("logs", "logs", "btab_logs"),
    ]

    def switch_bottom_tab(tab_key: str) -> None:
        nonlocal active_bottom_tab
        active_bottom_tab = tab_key
        for k, fr in dock_pages.items():
            fr.pack_forget()
        dock_pages[tab_key].pack(fill="both", expand=True)
        style_dock_tabs()

    for tkey, ikey, lkey in tab_defs:
        b = tk.Button(
            dock_tabbar,
            image=icons[ikey],
            compound="left",
            padx=8,
            pady=3,
            bd=1,
            relief="flat",
            font=("Segoe UI", 9),
            cursor="hand2",
            takefocus=False,
            command=lambda k=tkey: switch_bottom_tab(k),
        )
        b.pack(side="left", padx=(4, 2), pady=3)
        dock_tab_btns[tkey] = b

    # ------------------------------------------------------------------
    # 4. SEGMENTED STATUS BAR (Bottom Edge)
    # ------------------------------------------------------------------
    status_sep = tk.Frame(root, height=1)
    status_sep.pack(fill="x", side="bottom")
    statusbar = tk.Frame(root, height=24)
    statusbar.pack(fill="x", side="bottom")

    sb_msg_lbl = tk.Label(statusbar, textvariable=status_msg, anchor="w", font=("Segoe UI", 8), padx=8)
    sb_msg_lbl.pack(side="left", fill="x", expand=True)

    sb_divs: list[tk.Frame] = []

    def add_sb_segment(text: str = "", icon_key: str | None = None, width: int | None = None, cmd: Any = None) -> tk.Label:
        div = tk.Frame(statusbar, width=1, height=14)
        div.pack(side="right", padx=2, pady=4)
        sb_divs.append(div)
        kw: dict[str, Any] = {"text": text, "font": ("Segoe UI", 8), "padx": 8}
        if icon_key:
            kw["image"] = icons[icon_key]
            kw["compound"] = "left"
        if width:
            kw["width"] = width
        lbl = tk.Label(statusbar, **kw)
        if cmd:
            lbl.configure(cursor="hand2")
            lbl.bind("<Button-1>", lambda _e: cmd())
        lbl.pack(side="right")
        return lbl

    # Added right-to-left
    sb_lan_lbl = add_sb_segment("Local", "lock_local", cmd=lambda: open_settings_dialog())
    sb_engine_lbl = add_sb_segment(t("status_stopped"), "dot_gray", cmd=lambda: run_bg(ctrl.stop_engine if engine.is_running() else ctrl.start_engine))
    sb_profs_lbl = add_sb_segment("0")
    sb_ports_lbl = add_sb_segment("0/0")
    sb_core_lbl = add_sb_segment("Xray", cmd=lambda: open_settings_dialog())

    # ------------------------------------------------------------------
    # HELPERS, THEME & LOCALIZATION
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

    def style_dock_tabs() -> None:
        p = PALETTES[theme_mode]
        for k, b in dock_tab_btns.items():
            if k == active_bottom_tab:
                b.configure(
                    bg=p["tab_active_bg"],
                    fg=p["fg"],
                    activebackground=p["tab_active_bg"],
                    activeforeground=p["fg"],
                    relief="solid",
                    highlightbackground=p["tab_active_bd"],
                )
            else:
                b.configure(
                    bg=p["toolbar"],
                    fg=p["fg"],
                    activebackground=p["btn_hover"],
                    activeforeground=p["fg"],
                    relief="flat",
                )

    def apply_layout_visibility() -> None:
        panes_h = main_pane.panes()
        sb_str = str(sidebar_frame)
        if show_sidebar_var.get():
            if sb_str not in panes_h:
                main_pane.add(sidebar_frame, before=right_pane, minsize=150, width=205)
        else:
            if sb_str in panes_h:
                main_pane.forget(sidebar_frame)

        panes_v = right_pane.panes()
        dk_str = str(dock_panel)
        if show_dock_var.get():
            if dk_str not in panes_v:
                right_pane.add(dock_panel, minsize=150, height=230)
        else:
            if dk_str in panes_v:
                right_pane.forget(dock_panel)

    def apply_theme() -> None:
        p = PALETTES[theme_mode]
        root.configure(bg=p["bg"])
        main_pane.configure(bg=p["sep"])
        right_pane.configure(bg=p["sep"])

        style.configure(".", background=p["bg"], foreground=p["fg"], fieldbackground=p["input_bg"], bordercolor=p["border"])
        style.configure(
            "Treeview",
            background=p["row_odd"],
            fieldbackground=p["row_odd"],
            foreground=p["fg"],
            rowheight=23,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=p["head_bg"],
            foreground=p["fg"],
            relief="flat",
            borderwidth=1,
            font=("Segoe UI", 9),
            padding=(4, 3),
        )
        style.map("Treeview.Heading", background=[("active", p["btn_hover"])])
        style.map("Treeview", background=[("selected", p["sel_bg"])], foreground=[("selected", p["sel_fg"])])

        style.configure(
            "Sidebar.Treeview",
            background=p["panel"],
            fieldbackground=p["panel"],
            foreground=p["fg"],
            rowheight=22,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.map("Sidebar.Treeview", background=[("selected", p["sel_bg"])], foreground=[("selected", p["sel_fg"])])

        style.configure(
            "Qt.TButton",
            background=p["btn_bg"],
            foreground=p["fg"],
            bordercolor=p["border"],
            focuscolor=p["border"],
            padding=(8, 3),
            relief="raised",
            font=("Segoe UI", 9),
        )
        style.map(
            "Qt.TButton",
            background=[("active", p["btn_hover"]), ("pressed", p["tab_active_bg"])],
            bordercolor=[("active", p["btn_hover_bd"])],
            foreground=[("active", p["fg"])],
        )
        style.configure("Lite.TCheckbutton", background=p["bg"], foreground=p["fg"], focuscolor=p["bg"])
        style.map("Lite.TCheckbutton", background=[("active", p["bg"])], foreground=[("active", p["fg"])])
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

        # Chrome frames
        toolbar.configure(bg=p["toolbar"])
        toolbar_sep.configure(bg=p["sep"])
        status_sep.configure(bg=p["sep"])
        statusbar.configure(bg=p["toolbar"])
        sidebar_frame.configure(bg=p["panel"])
        ports_panel.configure(bg=p["border"])
        dock_panel.configure(bg=p["border"])
        dock_body.configure(bg=p["surface"])
        dock_tab_sep.configure(bg=p["sep"])
        dock_tabbar.configure(bg=p["toolbar"])

        for s in tb_seps:
            s.configure(bg=p["sep"])
        for d in sb_divs:
            d.configure(bg=p["sep"])

        for btn in toolbar_buttons:
            btn.configure(bg=p["toolbar"], activebackground=p["btn_hover"])
        tb_theme_btn.configure(image=icons["theme_sun"] if theme_mode == "dark" else icons["theme_moon"])

        for wrap, icon_l, ent in (
            (search_wrap, search_icon_lbl, search_entry),
            (srv_search_wrap, srv_search_icon, srv_search_entry),
        ):
            wrap.configure(bg=p["input_bg"], highlightbackground=p["border"])
            icon_l.configure(bg=p["input_bg"])
            ent.configure(bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"])
        search_clear_btn.configure(bg=p["input_bg"], fg=p["muted"], activebackground=p["input_bg"], activeforeground=p["fg"])

        for fr in (page_general, gen_content, gen_grid, gen_actions, page_servers, srv_bar, profs_wrap, page_subs, sub_form, subs_wrap, page_logs, log_bar):
            fr.configure(bg=p["surface"])
        gen_empty_lbl.configure(bg=p["surface"], fg=p["muted"])
        for lk in gen_labels_k.values():
            lk.configure(bg=p["surface"], fg=p["muted"])
        for lv in gen_labels_v.values():
            lv.configure(bg=p["surface"], fg=p["fg"])
        for lbl in (lbl_sub_url, lbl_sub_name):
            lbl.configure(bg=p["surface"], fg=p["fg"])
        for ent in (ent_sub_url, ent_sub_name):
            ent.configure(bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"], relief="solid", bd=1, highlightbackground=p["border"])

        log_box.configure(bg=p["log_bg"], fg=p["log_fg"], insertbackground=p["fg"])

        for lbl in (sb_msg_lbl, sb_core_lbl, sb_ports_lbl, sb_profs_lbl, sb_engine_lbl, sb_lan_lbl):
            lbl.configure(bg=p["toolbar"], fg=p["fg"])
        sb_msg_lbl.configure(fg=p["muted"])

        # Tree row tags
        for tree in (ports_tree, profs_tree, subs_tree):
            tree.tag_configure("odd", background=p["row_odd"])
            tree.tag_configure("even", background=p["row_even"])
        ports_tree.tag_configure("st_active", foreground=p["row_active_fg"])
        ports_tree.tag_configure("st_disabled", foreground=p["row_disabled_fg"])
        ports_tree.tag_configure("st_empty", foreground=p["muted"])
        ports_tree.tag_configure("st_error", foreground=p["row_error_fg"])

        sidebar_tree.tag_configure("section", font=("Segoe UI", 8, "bold"), foreground=p["muted"])
        style_dock_tabs()

    def apply_texts() -> None:
        root.title(f"{t('app_title')} v{APP_VERSION}")
        rebuild_menus()

        for col, key in (
            ("on", "col_on"),
            ("port", "col_port"),
            ("label", "col_label"),
            ("server", "col_server"),
            ("group", "col_group"),
            ("ping", "col_ping"),
            ("status", "col_status"),
        ):
            arrow = ""
            if col == sort_col:
                arrow = " ▾" if sort_rev else " ▴"
            ports_tree.heading(col, text=t(key) + arrow, command=lambda c=col: on_sort_ports(c))

        for col, key in (
            ("name", "col_server"),
            ("proto", "col_proto"),
            ("group", "col_group"),
            ("bound", "col_bound"),
            ("ping", "col_ping"),
        ):
            profs_tree.heading(col, text=t(key))

        for col, key in (
            ("name", "col_sub_name"),
            ("url", "col_sub_url"),
            ("count", "col_sub_count"),
            ("sync", "col_sub_sync"),
        ):
            subs_tree.heading(col, text=t(key))

        for tkey, _ikey, lkey in tab_defs:
            dock_tab_btns[tkey].configure(text=" " + t(lkey))

        gen_empty_lbl.configure(text=t("gen_no_selection"))
        for fid, tkey, _r, _c in gen_fields:
            gen_labels_k[fid].configure(text=t(tkey))

        btn_gen_pick.configure(text=t("gen_btn_pick"))
        btn_gen_toggle.configure(text=t("gen_btn_toggle"))
        btn_gen_check.configure(text=t("gen_btn_check"))
        btn_gen_edit.configure(text=t("gen_btn_edit"))
        btn_gen_copy.configure(text=t("gen_btn_copy"))
        btn_gen_lan.configure(text=t("gen_btn_lan"))
        btn_gen_fw.configure(text=t("gen_btn_fw"))

        btn_srv_assign.configure(text=t("srv_assign_btn"))
        btn_srv_ping.configure(text=t("srv_ping_btn"))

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

    def set_language(code: str) -> None:
        nonlocal lang_code
        lang_code = code
        lang_menu_var.set(code)
        store.update_settings({"language": lang_code})
        apply_texts()
        refresh_ui()

    def on_sort_ports(col: str) -> None:
        nonlocal sort_col, sort_rev
        if sort_col == col:
            sort_rev = not sort_rev
        else:
            sort_col = col
            sort_rev = False
        apply_texts()
        render_ports_table()

    # ------------------------------------------------------------------
    # SIDEBAR & FILTERING
    # ------------------------------------------------------------------
    def _port_group_key(slot: dict[str, Any]) -> str:
        if not slot.get("profile_id"):
            return ""
        if slot.get("profile_source_type") == "manual":
            return "__manual__"
        return str(slot.get("profile_source_name") or "")

    def _profile_by_id(pid: str | None) -> dict[str, Any] | None:
        if not pid:
            return None
        for pr in snapshot.get("profiles") or []:
            if pr["id"] == pid:
                return pr
        return None

    def _slot_status_kind(slot: dict[str, Any]) -> str:
        chk = slot.get("last_check") or {}
        if not slot.get("enabled"):
            return "disabled"
        if not slot.get("profile_id"):
            return "empty"
        if chk.get("error"):
            return "error"
        return "active"

    def render_sidebar() -> None:
        ports = snapshot.get("ports") or []
        profs = snapshot.get("profiles") or []
        global_lan = bool((snapshot.get("settings") or {}).get("allow_lan", False))

        cnt_all = len(ports)
        cnt_active = sum(1 for s in ports if _slot_status_kind(s) == "active")
        cnt_disabled = sum(1 for s in ports if _slot_status_kind(s) == "disabled")
        cnt_empty = sum(1 for s in ports if _slot_status_kind(s) == "empty")
        cnt_lan = sum(1 for s in ports if global_lan or bool(s.get("allow_lan")))
        cnt_err = sum(1 for s in ports if _slot_status_kind(s) == "error")

        # Count profiles per group
        group_counts: dict[str, int] = {}
        manual_cnt = 0
        proto_counts: dict[str, int] = {}
        for pr in profs:
            if pr.get("source_type") == "manual":
                manual_cnt += 1
            else:
                gn = str(pr.get("source_name") or "")
                if gn:
                    group_counts[gn] = group_counts.get(gn, 0) + 1
            proto = str(pr.get("protocol") or "").lower()
            if proto:
                proto_counts[proto] = proto_counts.get(proto, 0) + 1

        # Preserve open/closed state of sections
        sec_open = {
            "sec:status": True,
            "sec:groups": True,
            "sec:protos": True,
        }
        for sid in list(sec_open):
            if sidebar_tree.exists(sid):
                sec_open[sid] = bool(sidebar_tree.item(sid, "open"))

        cur_sel = sidebar_tree.selection()
        cur_iid = cur_sel[0] if cur_sel else f"st:{filter_status}"

        sidebar_tree.delete(*sidebar_tree.get_children())

        # Section: STATUS
        sidebar_tree.insert("", "end", iid="sec:status", text=t("sb_status"), open=sec_open["sec:status"], tags=("section",))
        for key, label, icon_k in (
            ("all", t("sb_all", n=cnt_all), "dot_blue"),
            ("active", t("sb_active", n=cnt_active), "dot_green"),
            ("disabled", t("sb_disabled", n=cnt_disabled), "dot_gray"),
            ("empty", t("sb_empty", n=cnt_empty), "dot_orange"),
            ("lan", t("sb_lan", n=cnt_lan), "lock_lan"),
            ("error", t("sb_error", n=cnt_err), "dot_red"),
        ):
            sidebar_tree.insert("sec:status", "end", iid=f"st:{key}", text=" " + label, image=icons[icon_k])

        # Section: GROUPS / SUBSCRIPTIONS
        sidebar_tree.insert("", "end", iid="sec:groups", text=t("sb_groups"), open=sec_open["sec:groups"], tags=("section",))
        sidebar_tree.insert("sec:groups", "end", iid="grp:__all__", text=" " + t("sb_all_groups", n=len(profs)), image=icons["subs"])
        if manual_cnt > 0:
            sidebar_tree.insert("sec:groups", "end", iid="grp:__manual__", text=f" {t('source_manual')} ({manual_cnt})", image=icons["tag"])
        for gn in sorted(group_counts.keys(), key=str.lower):
            sidebar_tree.insert("sec:groups", "end", iid=f"grp:{gn}", text=f" {gn} ({group_counts[gn]})", image=icons["tag"])

        # Section: PROTOCOLS
        sidebar_tree.insert("", "end", iid="sec:protos", text=t("sb_protocols"), open=sec_open["sec:protos"], tags=("section",))
        sidebar_tree.insert("sec:protos", "end", iid="pro:__all__", text=" " + t("sb_all_protos", n=len(profs)), image=icons["servers"])
        for pk in sorted(proto_counts.keys()):
            sidebar_tree.insert("sec:protos", "end", iid=f"pro:{pk}", text=f" {pk.upper()} ({proto_counts[pk]})", image=icons["dot_blue"])

        if cur_iid and sidebar_tree.exists(cur_iid):
            sidebar_tree.selection_set(cur_iid)

    def on_sidebar_select(_ev: Any = None) -> None:
        nonlocal filter_status, filter_group, filter_proto
        sel = sidebar_tree.selection()
        if not sel:
            return
        iid = sel[0]
        if iid.startswith("st:"):
            filter_status = iid[3:]
            filter_group = "__all__"
            filter_proto = "__all__"
        elif iid.startswith("grp:"):
            filter_group = iid[4:]
            filter_status = "all"
            filter_proto = "__all__"
        elif iid.startswith("pro:"):
            filter_proto = iid[4:]
            filter_status = "all"
            filter_group = "__all__"
        else:
            return
        render_ports_table()
        render_profiles_table()

    # ------------------------------------------------------------------
    # RENDER TABLES & GENERAL INSPECTOR
    # ------------------------------------------------------------------
    def render_ports_table() -> None:
        nonlocal selected_port_id
        ports = list(snapshot.get("ports") or [])
        global_lan = bool((snapshot.get("settings") or {}).get("allow_lan", False))
        q = search_var.get().strip().lower()

        filtered: list[dict[str, Any]] = []
        for s in ports:
            sk = _slot_status_kind(s)
            is_lan = global_lan or bool(s.get("allow_lan"))
            if filter_status == "active" and sk != "active":
                continue
            elif filter_status == "disabled" and sk != "disabled":
                continue
            elif filter_status == "empty" and sk != "empty":
                continue
            elif filter_status == "lan" and not is_lan:
                continue
            elif filter_status == "error" and sk != "error":
                continue

            if filter_group != "__all__":
                if _port_group_key(s) != filter_group:
                    continue

            if filter_proto != "__all__":
                pr = _profile_by_id(s.get("profile_id"))
                if not pr or str(pr.get("protocol") or "").lower() != filter_proto:
                    continue

            if q:
                hay = " ".join(
                    [
                        str(s.get("port", "")),
                        str(s.get("label") or ""),
                        str(s.get("profile_name") or ""),
                        str(s.get("profile_source_name") or ""),
                        str((s.get("last_check") or {}).get("ip") or ""),
                    ]
                ).lower()
                if q not in hay:
                    continue
            filtered.append(s)

        def _sort_key(s: dict[str, Any]) -> Any:
            if sort_col == "port":
                return int(s.get("port") or 0)
            if sort_col == "on":
                return _slot_status_kind(s)
            if sort_col == "label":
                return str(s.get("label") or "").lower()
            if sort_col == "server":
                return str(s.get("profile_name") or "").lower()
            if sort_col == "group":
                return str(s.get("profile_source_name") or "").lower()
            if sort_col == "ping":
                ms = (s.get("last_check") or {}).get("ping_ms")
                return int(ms) if ms is not None else 999999
            return str((s.get("last_check") or {}).get("ip") or "")

        filtered.sort(key=_sort_key, reverse=sort_rev)

        prev_sel = ports_tree.selection()
        keep_id = prev_sel[0] if prev_sel else selected_port_id

        ports_tree.delete(*ports_tree.get_children())
        for idx, s in enumerate(filtered):
            is_lan = global_lan or bool(s.get("allow_lan"))
            host = "0.0.0.0" if is_lan else "127.0.0.1"
            port_txt = f"{host}:{s['port']}" + (" [LAN]" if is_lan else "")
            srv_txt = s.get("profile_name") or t("empty_slot")
            grp_txt = "—"
            if s.get("profile_id"):
                grp_txt = t("source_manual") if s.get("profile_source_type") == "manual" else (s.get("profile_source_name") or "—")

            sk = _slot_status_kind(s)
            chk = s.get("last_check") or {}
            if sk == "active":
                on_txt = f"▲ {t('st_active')}"
                st_tag = "st_active"
            elif sk == "disabled":
                on_txt = f"⏸ {t('st_disabled')}"
                st_tag = "st_disabled"
            elif sk == "error":
                on_txt = f"✕ {t('st_error')}"
                st_tag = "st_error"
            else:
                on_txt = f"○ {t('st_empty')}"
                st_tag = "st_empty"

            ping_txt = f"{chk['ping_ms']} ms" if chk.get("ping_ms") is not None else "—"
            if chk.get("ok"):
                cc = f" [{chk['country_code']}]" if chk.get("country_code") else ""
                info_txt = f"{chk.get('ip', 'OK')}{cc}"
            elif chk.get("error"):
                info_txt = str(chk["error"])[:48]
            else:
                info_txt = "—"

            zebra = "odd" if idx % 2 == 0 else "even"
            ports_tree.insert(
                "",
                "end",
                iid=s["id"],
                values=(on_txt, port_txt, s.get("label") or "", srv_txt, grp_txt, ping_txt, info_txt),
                tags=(zebra, st_tag),
            )

        if keep_id and ports_tree.exists(keep_id):
            ports_tree.selection_set(keep_id)
            selected_port_id = keep_id
        elif filtered:
            first_id = filtered[0]["id"]
            ports_tree.selection_set(first_id)
            selected_port_id = first_id
        else:
            selected_port_id = None

        render_general_inspector()

    def render_general_inspector() -> None:
        slot = next((s for s in (snapshot.get("ports") or []) if s["id"] == selected_port_id), None)
        if not slot:
            gen_content.pack_forget()
            gen_empty_lbl.pack(fill="both", expand=True)
            return

        gen_empty_lbl.pack_forget()
        gen_content.pack(fill="both", expand=True)

        global_lan = bool((snapshot.get("settings") or {}).get("allow_lan", False))
        is_lan = global_lan or bool(slot.get("allow_lan"))
        lan_ip = get_local_lan_ip() or "127.0.0.1"
        pr = _profile_by_id(slot.get("profile_id"))
        chk = slot.get("last_check") or {}

        gen_labels_v["port_addr"].configure(text=f"127.0.0.1:{slot['port']}  (HTTP + SOCKS5)")
        gen_labels_v["lan_addr"].configure(text=f"{lan_ip}:{slot['port']}" if is_lan else "— (127.0.0.1 only)")
        gen_labels_v["server"].configure(text=slot.get("profile_name") or t("empty_slot"))
        if slot.get("profile_id"):
            grp_txt = t("source_manual") if slot.get("profile_source_type") == "manual" else (slot.get("profile_source_name") or "—")
        else:
            grp_txt = "—"
        gen_labels_v["group"].configure(text=grp_txt)
        gen_labels_v["proto"].configure(text=str(pr.get("protocol")).upper() if pr else "—")
        if is_lan and slot.get("lan_auth_enabled") and slot.get("lan_user"):
            gen_labels_v["auth"].configure(text=t("gen_auth_yes", user=slot["lan_user"]))
        else:
            gen_labels_v["auth"].configure(text=t("gen_auth_no"))

        if chk.get("ok"):
            cc = f" [{chk['country_code']}]" if chk.get("country_code") else ""
            gen_labels_v["exit_ip"].configure(text=f"{chk.get('ip', 'OK')}{cc}")
        elif chk.get("error"):
            gen_labels_v["exit_ip"].configure(text=f"✕ {chk['error'][:60]}")
        else:
            gen_labels_v["exit_ip"].configure(text="—")
        gen_labels_v["ping"].configure(text=f"{chk['ping_ms']} ms" if chk.get("ping_ms") is not None else "—")

    def render_profiles_table() -> None:
        profs = list(snapshot.get("profiles") or [])
        q = (srv_search_var.get() or search_var.get()).strip().lower()

        sel_prof = profs_tree.selection()
        profs_tree.delete(*profs_tree.get_children())
        idx = 0
        for pr in profs:
            if filter_group == "__manual__" and pr.get("source_type") != "manual":
                continue
            elif filter_group not in ("__all__", "__manual__") and str(pr.get("source_name") or "") != filter_group:
                continue
            if filter_proto != "__all__" and str(pr.get("protocol") or "").lower() != filter_proto:
                continue

            grp = t("source_manual") if pr.get("source_type") == "manual" else (pr.get("source_name") or "—")
            if q:
                hay = f"{pr.get('name', '')} {pr.get('protocol', '')} {grp}".lower()
                if q not in hay:
                    continue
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
            idx += 1
        if sel_prof and profs_tree.exists(sel_prof[0]):
            profs_tree.selection_set(sel_prof[0])

    def render_subs_table() -> None:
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

    def refresh_ui() -> None:
        nonlocal snapshot, last_log_seq
        st = engine.status()
        logs = engine.get_logs()
        snapshot = store.get_public_snapshot(st, logs)
        p = PALETTES[theme_mode]

        # Status bar & toolbar indicators
        eng_name = st.get("engine_version") or st.get("engine_kind") or str((snapshot.get("settings") or {}).get("core_engine") or "xray")
        sb_core_lbl.configure(text=t("sb_bar_core", core=eng_name))

        ports_list = snapshot.get("ports") or []
        active_cnt = sum(1 for s in ports_list if s.get("enabled") and s.get("profile_id"))
        sb_ports_lbl.configure(text=t("sb_bar_ports", active=active_cnt, total=len(ports_list)))
        sb_profs_lbl.configure(text=t("sb_bar_profs", count=len(snapshot.get("profiles") or [])))

        if st.get("running"):
            sb_engine_lbl.configure(text=" " + t("status_running", engine=st.get("engine_kind") or "core"), image=icons["dot_green"], fg=p["green"])
        else:
            sb_engine_lbl.configure(text=" " + t("status_stopped"), image=icons["dot_gray"], fg=p["muted"])

        global_lan = bool((snapshot.get("settings") or {}).get("allow_lan", False))
        any_lan = global_lan or any(bool(s.get("allow_lan")) for s in ports_list)
        if any_lan:
            lan_ip = get_local_lan_ip() or "0.0.0.0"
            sb_lan_lbl.configure(text=f" {t('lan_badge_on')}: {lan_ip}", image=icons["lock_lan"], fg=p["green"])
            tb_lan_btn.configure(image=icons["lock_lan"])
        else:
            sb_lan_lbl.configure(text=f" {t('lan_badge_local')}", image=icons["lock_local"], fg=p["muted"])
            tb_lan_btn.configure(image=icons["lock_local"])

        render_sidebar()
        render_ports_table()
        render_profiles_table()
        render_subs_table()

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
        root.after(2200, poll_loop)

    # ------------------------------------------------------------------
    # DIALOGS & ACTIONS
    # ------------------------------------------------------------------
    def get_selected_slot() -> dict[str, Any] | None:
        sel = ports_tree.selection()
        sid = sel[0] if sel else selected_port_id
        if not sid:
            return None
        return next((s for s in (snapshot.get("ports") or []) if s["id"] == sid), None)

    def build_lan_link(slot: dict[str, Any]) -> str:
        host = get_local_lan_ip() or "127.0.0.1"
        remark = urllib.parse.quote(str(slot.get("label") or f"Port {slot['port']}"), safe="")
        if slot.get("lan_auth_enabled") and slot.get("lan_user") and slot.get("lan_pass"):
            u = urllib.parse.quote(str(slot["lan_user"]).strip(), safe="")
            pw = urllib.parse.quote(str(slot["lan_pass"]).strip(), safe="")
            return f"socks5://{u}:{pw}@{host}:{slot['port']}#{remark}"
        return f"socks5://{host}:{slot['port']}#{remark}"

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

        ttk.Checkbutton(dlg, text=t("dlg_allow_lan"), variable=lan_var, style="Lite.TCheckbutton").grid(row=2, column=0, columnspan=2, sticky="w", **pad)
        ttk.Checkbutton(dlg, text=t("dlg_lan_auth"), variable=auth_var, style="Lite.TCheckbutton").grid(row=3, column=0, columnspan=2, sticky="w", **pad)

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

        ttk.Button(dlg, text=t("dlg_firewall_btn"), command=do_fw, style="Qt.TButton").grid(row=6, column=0, columnspan=2, sticky="w", **pad)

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
        ttk.Button(bf, text=t("dlg_cancel"), command=dlg.destroy, style="Qt.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(bf, text=t("dlg_save"), command=on_save, style="Qt.TButton").pack(side="left")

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
            if raw.lower().startswith(("http://", "https://")) and "\n" not in raw:
                try:
                    sub = store.add_subscription("", raw)
                    dlg.destroy()
                    refresh_ui()
                    run_bg(lambda: ctrl.sync_subscriptions(sub_id=sub["id"]))
                    return
                except Exception as exc:
                    messagebox.showerror(t("msg_error"), str(exc), parent=dlg)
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
        ttk.Button(bf, text=t("dlg_links_btn"), command=on_add, style="Qt.TButton").pack(side="right")
        ttk.Button(bf, text=t("dlg_cancel"), command=dlg.destroy, style="Qt.TButton").pack(side="right", padx=(0, 6))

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
        ttk.Checkbutton(dlg, text=t("set_global_lan"), variable=glan_var, style="Lite.TCheckbutton").grid(row=2, column=0, columnspan=2, sticky="w", **pad)
        ttk.Checkbutton(dlg, text=t("set_sync"), variable=sync_var, style="Lite.TCheckbutton").grid(row=3, column=0, columnspan=2, sticky="w", **pad)

        def on_save() -> None:
            store.update_settings(
                {
                    "core_engine": core_var.get(),
                    "utls_fingerprint": fp_var.get(),
                    "allow_lan": glan_var.get(),
                    "sync_enabled": sync_var.get(),
                }
            )
            if engine.is_running():
                run_bg(ctrl.restart_engine_if_running)
            dlg.destroy()
            refresh_ui()
            status_msg.set(t("msg_done"))

        bf = tk.Frame(dlg, bg=p["bg"])
        bf.grid(row=4, column=0, columnspan=2, sticky="e", padx=10, pady=10)
        ttk.Button(bf, text=t("dlg_cancel"), command=dlg.destroy, style="Qt.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(bf, text=t("dlg_save"), command=on_save, style="Qt.TButton").pack(side="left")

    def show_pick_server_popup(slot: dict[str, Any], x_root: int, y_root: int) -> None:
        pick_menu = tk.Menu(root, tearoff=0)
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
                command=lambda pid=pr["id"], pn=pr["name"]: (
                    store.update_port(slot["id"], profile_id=pid, enabled=True),
                    run_bg(ctrl.restart_engine_if_running),
                    refresh_ui(),
                    status_msg.set(t("msg_assigned", srv=pn, port=slot["port"])),
                ),
            )
        pick_menu.tk_popup(x_root, y_root)

    # --- Context menus ---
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
                command=lambda pid=pr["id"], pn=pr["name"]: (
                    store.update_port(slot["id"], profile_id=pid, enabled=True),
                    run_bg(ctrl.restart_engine_if_running),
                    refresh_ui(),
                    status_msg.set(t("msg_assigned", srv=pn, port=slot["port"])),
                ),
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
            )
            if messagebox.askyesno(t("ctx_delete"), t("msg_confirm_del", name=f":{slot['port']}"))
            else None,
        )
        menu.tk_popup(ev.x_root, ev.y_root)

    def on_ports_select(_ev: Any = None) -> None:
        nonlocal selected_port_id
        sel = ports_tree.selection()
        selected_port_id = sel[0] if sel else None
        render_general_inspector()

    def on_ports_dblclick(ev: Any) -> None:
        iid = ports_tree.identify_row(ev.y)
        slot = next((s for s in (snapshot.get("ports") or []) if s["id"] == iid), None)
        if slot:
            open_port_dialog(slot)

    def assign_selected_profile_to_selected_port() -> None:
        slot = get_selected_slot()
        if not slot:
            status_msg.set(t("srv_no_port_sel"))
            return
        psel = profs_tree.selection()
        if not psel:
            return
        prof = _profile_by_id(psel[0])
        if not prof:
            return
        store.update_port(slot["id"], profile_id=prof["id"], enabled=True)
        run_bg(ctrl.restart_engine_if_running)
        refresh_ui()
        status_msg.set(t("msg_assigned", srv=prof["name"], port=slot["port"]))

    def on_profs_rclick(ev: Any) -> None:
        iid = profs_tree.identify_row(ev.y)
        if not iid:
            return
        profs_tree.selection_set(iid)
        prof = _profile_by_id(iid)
        if not prof:
            return
        menu = tk.Menu(root, tearoff=0)
        assign_menu = tk.Menu(menu, tearoff=0)
        for s in snapshot.get("ports") or []:
            assign_menu.add_command(
                label=f":{s['port']} ({s.get('label') or ''})",
                command=lambda sid=s["id"], sp=s["port"]: (
                    store.update_port(sid, profile_id=prof["id"], enabled=True),
                    run_bg(ctrl.restart_engine_if_running),
                    refresh_ui(),
                    status_msg.set(t("msg_assigned", srv=prof["name"], port=sp)),
                ),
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
            )
            if messagebox.askyesno(t("ctx_delete"), t("msg_confirm_del", name=prof["name"]))
            else None,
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

    def delete_selected_item() -> None:
        # Deletes focused/selected port in main table
        slot = get_selected_slot()
        if not slot:
            return
        if messagebox.askyesno(t("ctx_delete"), t("msg_confirm_del", name=f":{slot['port']}")):
            store.delete_port(slot["id"])
            run_bg(ctrl.restart_engine_if_running)
            refresh_ui()

    def smart_ping() -> None:
        if active_bottom_tab == "servers":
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

    # --- General Inspector Quick Buttons ---
    def gen_pick_server() -> None:
        slot = get_selected_slot()
        if not slot:
            return
        x = btn_gen_pick.winfo_rootx()
        y = btn_gen_pick.winfo_rooty() + btn_gen_pick.winfo_height()
        show_pick_server_popup(slot, x, y)

    def gen_toggle_port() -> None:
        slot = get_selected_slot()
        if not slot:
            return
        store.update_port(slot["id"], enabled=not bool(slot.get("enabled")))
        run_bg(ctrl.restart_engine_if_running)
        refresh_ui()

    def gen_check_port() -> None:
        slot = get_selected_slot()
        if slot:
            run_bg(lambda: ctrl.check_ports(slot_id=slot["id"]))

    def gen_edit_port() -> None:
        slot = get_selected_slot()
        if slot:
            open_port_dialog(slot)

    def gen_copy_addr() -> None:
        slot = get_selected_slot()
        if slot:
            copy_to_clipboard(f"127.0.0.1:{slot['port']}")

    def gen_copy_lan() -> None:
        slot = get_selected_slot()
        if slot:
            copy_to_clipboard(build_lan_link(slot))

    def gen_open_fw() -> None:
        slot = get_selected_slot()
        if not slot:
            return
        pnum = int(slot["port"])

        def _work() -> dict[str, Any]:
            return open_lan_port_in_firewall(pnum)

        def _done(res: Any, err: Any) -> None:
            if err or not (res and res.get("ok")):
                messagebox.showerror(t("msg_error"), err or (res or {}).get("error", "Error"), parent=root)
            else:
                messagebox.showinfo(t("msg_done"), f"Firewall OK (port {pnum})", parent=root)

        run_bg(_work, _done)

    # Wire controls
    btn_gen_pick.configure(command=gen_pick_server)
    btn_gen_toggle.configure(command=gen_toggle_port)
    btn_gen_check.configure(command=gen_check_port)
    btn_gen_edit.configure(command=gen_edit_port)
    btn_gen_copy.configure(command=gen_copy_addr)
    btn_gen_lan.configure(command=gen_copy_lan)
    btn_gen_fw.configure(command=gen_open_fw)

    btn_srv_assign.configure(command=assign_selected_profile_to_selected_port)
    btn_srv_ping.configure(command=lambda: run_bg(ctrl.ping_profiles))

    btn_sub_add.configure(command=add_sub_action)
    btn_sub_links.configure(command=open_links_dialog)
    btn_sub_sync.configure(command=sync_selected_sub)
    btn_sub_rename.configure(command=rename_selected_sub)
    btn_sub_copy.configure(command=copy_selected_sub)
    btn_sub_del.configure(command=delete_selected_sub)

    btn_log_pause.configure(command=toggle_log_pause)
    btn_log_copy.configure(command=lambda: copy_to_clipboard(log_box.get("1.0", "end").strip()))
    btn_log_clear.configure(command=clear_logs)

    sidebar_tree.bind("<<TreeviewSelect>>", on_sidebar_select)
    ports_tree.bind("<<TreeviewSelect>>", on_ports_select)
    ports_tree.bind("<Button-3>", on_ports_rclick)
    ports_tree.bind("<Button-2>", on_ports_rclick)
    ports_tree.bind("<Double-1>", on_ports_dblclick)
    profs_tree.bind("<Button-3>", on_profs_rclick)
    profs_tree.bind("<Button-2>", on_profs_rclick)
    profs_tree.bind("<Double-1>", lambda _e: assign_selected_profile_to_selected_port())

    search_var.trace_add("write", lambda *_: (render_ports_table(), render_profiles_table()))
    srv_search_var.trace_add("write", lambda *_: render_profiles_table())

    def on_close() -> None:
        ctrl.stop_background_tasks()
        engine.stop()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    apply_theme()
    apply_texts()
    switch_bottom_tab("general")
    refresh_ui()
    root.after(2200, poll_loop)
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
