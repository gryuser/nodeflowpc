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
from app.lite_icons import build_qt_icons
from app.monitor import PortRouterController
from app.parsers import parse_subscription_content
from app.paths import get_app_home_dir, get_data_dir, get_runtime_dir, get_singbox_bin, get_xray_bin
from app.singbox import SingBoxManager
from app.state import StateStore, get_local_lan_ip
from app.updater import apply_staged_update, check_github_lite_release, stage_update_from_zip
from app.version import APP_VERSION, DEFAULT_UPDATE_REPO, LITE_BUILD_TAG

LITE_MUTEX_PREFIX = "Local\\NodeFlowPCLiteMutex"
ERROR_ALREADY_EXISTS = 183


def run_lite_smoke_test(report_path: str | None = None) -> int:
    store = StateStore()
    engine = SingBoxManager()
    ctrl = PortRouterController(store, engine)
    snap = store.get_public_snapshot(engine.status(), engine.get_logs())
    report = {
        "ok": True,
        "edition": "lite-qt",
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


LIGHT_QSS = """
QMainWindow, QDialog {
    background-color: #f3f4f6;
    color: #1e1e1e;
}
QLabel {
    color: #1e1e1e;
    background: transparent;
}
QCheckBox {
    color: #1e1e1e;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid #8c959f;
    border-radius: 3px;
    background-color: #ffffff;
}
QCheckBox::indicator:hover {
    border-color: #0078d7;
}
QCheckBox::indicator:checked {
    background-color: #0078d7;
    border-color: #005a9e;
}
QMenuBar {
    background-color: #f5f6f7;
    color: #1e1e1e;
    border-bottom: 1px solid #d5d9e0;
}
QMenuBar::item {
    padding: 4px 9px;
    background: transparent;
}
QMenuBar::item:selected {
    background: #e2eefb;
}
QMenu {
    background-color: #ffffff;
    color: #1e1e1e;
    border: 1px solid #c8cdd4;
}
QMenu::item:selected {
    background-color: #cce8ff;
    color: #000000;
}
QToolBar {
    background-color: #f5f6f7;
    border: none;
    border-bottom: 1px solid #d0d5dd;
    spacing: 3px;
    padding: 3px 6px;
}
QToolBar::separator {
    background: #d0d5dd;
    width: 1px;
    margin: 4px 6px;
}
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px;
}
QToolButton:hover {
    background: #e2eefb;
    border: 1px solid #99c1f1;
}
QToolButton:pressed {
    background: #cce4f7;
    border: 1px solid #5b9bd5;
}
QToolButton:disabled {
    opacity: 0.4;
}
QLineEdit {
    background-color: #ffffff;
    color: #1e1e1e;
    border: 1px solid #c8cdd4;
    border-radius: 3px;
    padding: 3px 6px;
    selection-background-color: #0078d7;
    selection-color: #ffffff;
}
QLineEdit:focus {
    border: 1px solid #0078d7;
}
QTreeWidget {
    background-color: #ffffff;
    alternate-background-color: #f7f9fc;
    color: #1e1e1e;
    border: 1px solid #d0d5dd;
    outline: 0;
}
QTreeWidget::item {
    padding: 2px 4px;
    border: none;
}
QTreeWidget::item:selected {
    background-color: #cce8ff;
    color: #000000;
}
QTreeWidget::item:hover:!selected {
    background-color: #eef5fc;
}
QTreeWidget#sidebarTree {
    background-color: #f5f6f7;
    border: none;
    border-right: 1px solid #d0d5dd;
    outline: 0;
}
QTreeWidget#sidebarTree::branch {
    background: transparent;
    border: none;
}
QTreeWidget#sidebarTree::branch:selected {
    background-color: #cce8ff;
    border: none;
}
QTreeWidget#sidebarTree::branch:hover:!selected {
    background-color: #eef5fc;
}
QTreeWidget#sidebarTree::item {
    padding: 3px 6px;
    border: none;
    outline: 0;
}
QTreeWidget#sidebarTree::item:focus {
    border: none;
    outline: 0;
}
QHeaderView::section {
    background-color: #f3f4f6;
    color: #333333;
    border: none;
    border-right: 1px solid #d8dde4;
    border-bottom: 1px solid #d0d5dd;
    padding: 4px 7px;
    font-weight: 500;
}
QHeaderView::section:hover {
    background-color: #e8edf4;
}
QSplitter::handle {
    background-color: #e2e5ea;
}
QSplitter::handle:hover {
    background-color: #99c1f1;
}
QTabWidget::pane {
    border: 1px solid #d0d5dd;
    background-color: #ffffff;
}
QTabBar::tab {
    background: #f3f4f6;
    color: #1e1e1e;
    border: 1px solid #c8cdd4;
    border-top: none;
    padding: 4px 12px;
    margin-right: 2px;
    border-bottom-left-radius: 4px;
    border-bottom-right-radius: 4px;
}
QTabBar::tab:selected {
    background: #dceeff;
    border: 1px solid #5b9bd5;
    border-top: 2px solid #0078d7;
    font-weight: 500;
}
QTabBar::tab:hover:!selected {
    background: #e8eef6;
}
QPushButton {
    background-color: #f4f5f7;
    color: #1e1e1e;
    border: 1px solid #c5cbd3;
    border-radius: 4px;
    padding: 4px 10px;
}
QPushButton:hover {
    background-color: #e2eefb;
    border: 1px solid #7ab3ef;
}
QPushButton:pressed {
    background-color: #cce4f7;
}
QPushButton#updatePill {
    background-color: #0078d7;
    color: #ffffff;
    border: 1px solid #005a9e;
    border-radius: 11px;
    padding: 3px 10px;
    font-weight: 600;
}
QPushButton#updatePill:hover {
    background-color: #106ebe;
}
QPlainTextEdit {
    background-color: #ffffff;
    color: #1e1e1e;
    border: 1px solid #d0d5dd;
}
QScrollBar:vertical, QScrollBar:horizontal {
    background: #f0f2f5;
    border: none;
    width: 11px;
    height: 11px;
    margin: 0;
}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: #c5cbd3;
    border-radius: 4px;
    min-height: 24px;
    min-width: 24px;
    margin: 2px;
}
QScrollBar::handle:hover {
    background: #9aa3af;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QStatusBar {
    background-color: #f3f4f6;
    color: #555555;
    border-top: 1px solid #d0d5dd;
}
QStatusBar::item {
    border: none;
}
QComboBox {
    background-color: #ffffff;
    color: #1e1e1e;
    border: 1px solid #c8cdd4;
    border-radius: 3px;
    padding: 3px 8px;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1e1e1e;
    selection-background-color: #cce8ff;
    selection-color: #000000;
}
"""

DARK_QSS = """
QMainWindow, QDialog {
    background-color: #1e1e1e;
    color: #e4e4e4;
}
QLabel {
    color: #e4e4e4;
    background: transparent;
}
QCheckBox {
    color: #e4e4e4;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid #52525b;
    border-radius: 3px;
    background-color: #141414;
}
QCheckBox::indicator:hover {
    border-color: #3794ff;
}
QCheckBox::indicator:checked {
    background-color: #264f78;
    border-color: #4fc1ff;
}
QMenuBar {
    background-color: #252526;
    color: #e4e4e4;
    border-bottom: 1px solid #3a3a3d;
}
QMenuBar::item {
    padding: 4px 9px;
    background: transparent;
}
QMenuBar::item:selected {
    background: #37373d;
}
QMenu {
    background-color: #252526;
    color: #e4e4e4;
    border: 1px solid #3f3f46;
}
QMenu::item:selected {
    background-color: #264f78;
    color: #ffffff;
}
QToolBar {
    background-color: #252526;
    border: none;
    border-bottom: 1px solid #3a3a3d;
    spacing: 3px;
    padding: 3px 6px;
}
QToolBar::separator {
    background: #3f3f46;
    width: 1px;
    margin: 4px 6px;
}
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px;
}
QToolButton:hover {
    background: #37373d;
    border: 1px solid #52525b;
}
QToolButton:pressed {
    background: #264f78;
    border: 1px solid #3794ff;
}
QToolButton:disabled {
    opacity: 0.35;
}
QLineEdit {
    background-color: #141414;
    color: #e4e4e4;
    border: 1px solid #3f3f46;
    border-radius: 3px;
    padding: 3px 6px;
    selection-background-color: #264f78;
    selection-color: #ffffff;
}
QLineEdit:focus {
    border: 1px solid #3794ff;
}
QTreeWidget {
    background-color: #1b1b1c;
    alternate-background-color: #212124;
    color: #e4e4e4;
    border: 1px solid #3a3a3d;
    outline: 0;
}
QTreeWidget::item {
    padding: 2px 4px;
    border: none;
}
QTreeWidget::item:selected {
    background-color: #264f78;
    color: #ffffff;
}
QTreeWidget::item:hover:!selected {
    background-color: #2a2d2e;
}
QTreeWidget#sidebarTree {
    background-color: #252526;
    border: none;
    border-right: 1px solid #3a3a3d;
    outline: 0;
}
QTreeWidget#sidebarTree::branch {
    background: transparent;
    border: none;
}
QTreeWidget#sidebarTree::branch:selected {
    background-color: #264f78;
    border: none;
}
QTreeWidget#sidebarTree::branch:hover:!selected {
    background-color: #2a2d2e;
}
QTreeWidget#sidebarTree::item {
    padding: 3px 6px;
    border: none;
    outline: 0;
}
QTreeWidget#sidebarTree::item:focus {
    border: none;
    outline: 0;
}
QHeaderView::section {
    background-color: #2d2d30;
    color: #d4d4d4;
    border: none;
    border-right: 1px solid #3f3f46;
    border-bottom: 1px solid #3a3a3d;
    padding: 4px 7px;
    font-weight: 500;
}
QHeaderView::section:hover {
    background-color: #37373d;
}
QSplitter::handle {
    background-color: #2d2d30;
}
QSplitter::handle:hover {
    background-color: #3794ff;
}
QTabWidget::pane {
    border: 1px solid #3a3a3d;
    background-color: #1b1b1c;
}
QTabBar::tab {
    background: #252526;
    color: #cccccc;
    border: 1px solid #3f3f46;
    border-top: none;
    padding: 4px 12px;
    margin-right: 2px;
    border-bottom-left-radius: 4px;
    border-bottom-right-radius: 4px;
}
QTabBar::tab:selected {
    background: #264f78;
    color: #ffffff;
    border: 1px solid #3794ff;
    border-top: 2px solid #4fc1ff;
    font-weight: 500;
}
QTabBar::tab:hover:!selected {
    background: #333337;
}
QPushButton {
    background-color: #2d2d30;
    color: #e4e4e4;
    border: 1px solid #46464a;
    border-radius: 4px;
    padding: 4px 10px;
}
QPushButton:hover {
    background-color: #37373d;
    border: 1px solid #606068;
}
QPushButton:pressed {
    background-color: #264f78;
}
QPushButton#updatePill {
    background-color: #0078d7;
    color: #ffffff;
    border: 1px solid #3794ff;
    border-radius: 11px;
    padding: 3px 10px;
    font-weight: 600;
}
QPushButton#updatePill:hover {
    background-color: #1a85e0;
}
QPlainTextEdit {
    background-color: #141414;
    color: #dcdcdc;
    border: 1px solid #3a3a3d;
}
QScrollBar:vertical, QScrollBar:horizontal {
    background: #1e1e1e;
    border: none;
    width: 11px;
    height: 11px;
    margin: 0;
}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: #46464a;
    border-radius: 4px;
    min-height: 24px;
    min-width: 24px;
    margin: 2px;
}
QScrollBar::handle:hover {
    background: #606068;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QStatusBar {
    background-color: #252526;
    color: #a0a0a0;
    border-top: 1px solid #3a3a3d;
}
QStatusBar::item {
    border: none;
}
QComboBox {
    background-color: #141414;
    color: #e4e4e4;
    border: 1px solid #3f3f46;
    border-radius: 3px;
    padding: 3px 8px;
}
QComboBox QAbstractItemView {
    background-color: #252526;
    color: #e4e4e4;
    selection-background-color: #264f78;
    selection-color: #ffffff;
}
"""


def run_gui() -> int:
    from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
    from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFont, QIcon, QPalette
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QHeaderView,
        QInputDialog,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMenu,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QSizePolicy,
        QSplitter,
        QStatusBar,
        QSystemTrayIcon,
        QTabWidget,
        QToolBar,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    app = QApplication(sys.argv)
    app.setApplicationName("NodeFlowPC Lite")
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)

    # App icon
    for icon_cand in (
        Path(__file__).resolve().parent / "ui" / "nodeflow.png",
        Path(__file__).resolve().parent / "ui" / "nodeflow.ico",
        Path(getattr(sys, "_MEIPASS", "")) / "ui" / "nodeflow.png",
        Path(getattr(sys, "_MEIPASS", "")) / "ui" / "nodeflow.ico",
    ):
        if icon_cand.is_file():
            app.setWindowIcon(QIcon(str(icon_cand)))
            break

    store = StateStore()
    engine = SingBoxManager()
    ctrl = PortRouterController(store, engine)
    ctrl.auto_start_if_enabled()
    ctrl.start_background_tasks()

    class BgDispatcher(QObject):
        done = Signal(object, object, object)  # callback, result, error

    class NumericTreeItem(QTreeWidgetItem):
        """Tree item supporting numeric sorting via Qt.UserRole."""

        def __lt__(self, other: QTreeWidgetItem) -> bool:
            col = self.treeWidget().sortColumn() if self.treeWidget() else 0
            a = self.data(col, Qt.ItemDataRole.UserRole)
            b = other.data(col, Qt.ItemDataRole.UserRole)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                return a < b
            return self.text(col).lower() < other.text(col).lower()

    class NodeFlowLiteWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.resize(1120, 690)
            self.setMinimumSize(820, 520)

            self.icons = build_qt_icons()
            self.dispatcher = BgDispatcher()
            self.dispatcher.done.connect(self._on_bg_done)

            cur_settings = store.get_settings()
            self.lang_code = str(cur_settings.get("language") or "ru")
            if self.lang_code not in {c for c, _ in LANGUAGES}:
                self.lang_code = "ru"
            raw_theme = str(cur_settings.get("theme") or "light")
            self.theme_mode = "dark" if raw_theme == "dark" else "light"

            self.snapshot: dict[str, Any] = {}
            self.selected_port_id: str | None = None
            self.filter_status = "all"
            self.filter_group = "__all__"
            self.filter_proto = "__all__"
            self.log_paused = False
            self.last_log_seq = 0
            self._updating_sidebar = False
            self._force_quit = False
            self._tray_hint_shown = False
            self.update_info: dict[str, Any] | None = None
            self.staged_update_tag: str | None = None

            self._build_menus()
            self._build_toolbar()
            self._build_workspace()
            self._build_statusbar()
            self._build_tray()

            self._apply_theme()
            self._apply_texts()
            self.refresh_ui()

            self.poll_timer = QTimer(self)
            self.poll_timer.timeout.connect(self.refresh_ui)
            self.poll_timer.start(2200)

            self.update_timer = QTimer(self)
            self.update_timer.timeout.connect(lambda: self.check_updates_bg(silent=True))
            self.update_timer.start(1800 * 1000)  # 30 minutes
            QTimer.singleShot(3000, lambda: self.check_updates_bg(silent=True))

        def t(self, key: str, **kw: object) -> str:
            return tr(self.lang_code, key, **kw)

        # ------------------------------------------------------------------
        # BACKGROUND WORKER DISPATCH
        # ------------------------------------------------------------------
        def run_bg(self, fn: Any, on_done: Any = None) -> None:
            def _worker() -> None:
                try:
                    res = fn()
                    self.dispatcher.done.emit(on_done, res, None)
                except Exception as exc:
                    self.dispatcher.done.emit(on_done, None, str(exc))

            threading.Thread(target=_worker, daemon=True).start()

        def _on_bg_done(self, cb: Any, res: Any, err: Any) -> None:
            if cb is not None:
                cb(res, err)
            elif err:
                self.set_status(f"{self.t('msg_error')}: {err}")
            else:
                self.refresh_ui()

        def set_status(self, msg: str) -> None:
            self.status_msg_lbl.setText(msg)

        def copy_to_clipboard(self, text: str) -> None:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(text)
            self.set_status(self.t("msg_copied", val=text))

        # ------------------------------------------------------------------
        # 1. MENU BAR
        # ------------------------------------------------------------------
        def _build_menus(self) -> None:
            mb = self.menuBar()
            self.m_ports = mb.addMenu("")
            self.m_engine = mb.addMenu("")
            self.m_view = mb.addMenu("")
            self.m_tools = mb.addMenu("")
            self.m_help = mb.addMenu("")

            self.act_m_add_port = QAction(self.icons["add_port"], "", self)
            self.act_m_add_port.triggered.connect(lambda: self.open_port_dialog(None))
            self.act_m_add_links = QAction(self.icons["add_link"], "", self)
            self.act_m_add_links.triggered.connect(self.open_links_dialog)
            self.act_m_sync = QAction(self.icons["sync"], "", self)
            self.act_m_sync.triggered.connect(lambda: self.run_bg(ctrl.sync_subscriptions))
            self.act_m_exit = QAction("", self)
            self.act_m_exit.triggered.connect(self.quit_app)

            self.m_ports.addAction(self.act_m_add_port)
            self.m_ports.addAction(self.act_m_add_links)
            self.m_ports.addAction(self.act_m_sync)
            self.m_ports.addSeparator()
            self.m_ports.addAction(self.act_m_exit)

            self.act_m_start = QAction(self.icons["play"], "", self)
            self.act_m_start.triggered.connect(self.start_engine_action)
            self.act_m_stop = QAction(self.icons["stop"], "", self)
            self.act_m_stop.triggered.connect(self.stop_engine_action)
            self.act_m_restart = QAction(self.icons["sync"], "", self)
            self.act_m_restart.triggered.connect(lambda: self.run_bg(ctrl.restart_engine_if_running))
            self.act_m_chk_ports = QAction(self.icons["ping"], "", self)
            self.act_m_chk_ports.triggered.connect(lambda: self.run_bg(ctrl.check_ports))
            self.act_m_ping_profs = QAction(self.icons["ping"], "", self)
            self.act_m_ping_profs.triggered.connect(lambda: self.run_bg(ctrl.ping_profiles))
            self.act_m_clear_logs = QAction("", self)
            self.act_m_clear_logs.triggered.connect(self.clear_logs)

            self.m_engine.addAction(self.act_m_start)
            self.m_engine.addAction(self.act_m_stop)
            self.m_engine.addAction(self.act_m_restart)
            self.m_engine.addSeparator()
            self.m_engine.addAction(self.act_m_chk_ports)
            self.m_engine.addAction(self.act_m_ping_profs)
            self.m_engine.addSeparator()
            self.m_engine.addAction(self.act_m_clear_logs)

            self.act_m_theme = QAction("", self)
            self.act_m_theme.triggered.connect(self.toggle_theme)
            self.m_view.addAction(self.act_m_theme)

            self.m_lang = self.m_view.addMenu("")
            self.lang_group = QActionGroup(self)
            self.lang_group.setExclusive(True)
            self.lang_actions: dict[str, QAction] = {}
            for code, lbl in LANGUAGES:
                a = QAction(f"{lbl} ({code})", self, checkable=True)
                a.setChecked(code == self.lang_code)
                a.triggered.connect(lambda checked, c=code: self.set_language(c) if checked else None)
                self.lang_group.addAction(a)
                self.m_lang.addAction(a)
                self.lang_actions[code] = a

            self.m_view.addSeparator()
            self.act_m_show_sb = QAction("", self, checkable=True, checked=True)
            self.act_m_show_sb.triggered.connect(lambda ch: self.sidebar_tree.setVisible(ch))
            self.act_m_show_dock = QAction("", self, checkable=True, checked=True)
            self.act_m_show_dock.triggered.connect(lambda ch: self.dock_tabs.setVisible(ch))
            self.m_view.addAction(self.act_m_show_sb)
            self.m_view.addAction(self.act_m_show_dock)

            self.act_m_settings = QAction(self.icons["settings"], "", self)
            self.act_m_settings.triggered.connect(self.open_settings_dialog)
            self.act_m_open_data = QAction("", self)
            self.act_m_open_data.triggered.connect(lambda: _open_folder_in_os(get_data_dir()))
            self.act_m_copy_lan = QAction("", self)
            self.act_m_copy_lan.triggered.connect(lambda: self.copy_to_clipboard(get_local_lan_ip() or "127.0.0.1"))

            self.m_tools.addAction(self.act_m_settings)
            self.m_tools.addSeparator()
            self.m_tools.addAction(self.act_m_open_data)
            self.m_tools.addAction(self.act_m_copy_lan)

            self.act_m_check_updates = QAction(self.icons["sync"], "", self)
            self.act_m_check_updates.triggered.connect(self.open_updates_dialog)
            self.act_m_about = QAction(self.icons["info"], "", self)
            self.act_m_about.triggered.connect(
                lambda: QMessageBox.information(self, self.t("app_title"), self.t("about_text", ver=f"{APP_VERSION} ({LITE_BUILD_TAG})"))
            )
            self.m_help.addAction(self.act_m_check_updates)
            self.m_help.addSeparator()
            self.m_help.addAction(self.act_m_about)

        # ------------------------------------------------------------------
        # 2. ICON TOOLBAR
        # ------------------------------------------------------------------
        def _build_toolbar(self) -> None:
            tb = QToolBar("MainToolbar", self)
            tb.setMovable(False)
            tb.setFloatable(False)
            tb.setIconSize(QSize(20, 20))
            self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
            self.toolbar = tb

            self.tb_start = tb.addAction(self.icons["play"], "")
            self.tb_start.triggered.connect(self.start_engine_action)
            self.tb_stop = tb.addAction(self.icons["stop"], "")
            self.tb_stop.triggered.connect(self.stop_engine_action)
            tb.addSeparator()

            self.tb_add_port = tb.addAction(self.icons["add_port"], "")
            self.tb_add_port.triggered.connect(lambda: self.open_port_dialog(None))
            self.tb_add_link = tb.addAction(self.icons["add_link"], "")
            self.tb_add_link.triggered.connect(self.open_links_dialog)
            self.tb_sync = tb.addAction(self.icons["sync"], "")
            self.tb_sync.triggered.connect(lambda: self.run_bg(ctrl.sync_subscriptions))
            self.tb_ping = tb.addAction(self.icons["ping"], "")
            self.tb_ping.triggered.connect(self.smart_ping)
            tb.addSeparator()

            self.tb_del = tb.addAction(self.icons["delete"], "")
            self.tb_del.triggered.connect(self.delete_selected_port)
            self.tb_settings = tb.addAction(self.icons["settings"], "")
            self.tb_settings.triggered.connect(self.open_settings_dialog)

            spacer = QWidget(self)
            spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            tb.addWidget(spacer)

            self.btn_update_pill = QPushButton("", self)
            self.btn_update_pill.setObjectName("updatePill")
            self.btn_update_pill.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_update_pill.clicked.connect(self.open_updates_dialog)
            self.btn_update_pill_act = tb.addWidget(self.btn_update_pill)
            self.btn_update_pill_act.setVisible(False)

            self.search_input = QLineEdit(self)
            self.search_input.setFixedWidth(235)
            self.search_input.setClearButtonEnabled(True)
            self.search_input.addAction(self.icons["search"], QLineEdit.ActionPosition.LeadingPosition)
            self.search_input.textChanged.connect(self._on_filter_text_changed)
            tb.addWidget(self.search_input)

            self.tb_theme = tb.addAction(self.icons["theme_moon"], "")
            self.tb_theme.triggered.connect(self.toggle_theme)
            self.tb_lan = tb.addAction(self.icons["lock_local"], "")
            self.tb_lan.triggered.connect(self.open_settings_dialog)

        # ------------------------------------------------------------------
        # 3. 3-PANE WORKSPACE (Sidebar | Top Ports Table / Bottom Inspector)
        # ------------------------------------------------------------------
        def _build_workspace(self) -> None:
            self.h_splitter = QSplitter(Qt.Orientation.Horizontal, self)
            self.h_splitter.setHandleWidth(4)
            self.setCentralWidget(self.h_splitter)

            # Left Sidebar
            self.sidebar_tree = QTreeWidget(self)
            self.sidebar_tree.setObjectName("sidebarTree")
            self.sidebar_tree.setHeaderHidden(True)
            self.sidebar_tree.setIndentation(14)
            self.sidebar_tree.setIconSize(QSize(15, 15))
            self.sidebar_tree.setMinimumWidth(160)
            self.sidebar_tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.sidebar_tree.itemSelectionChanged.connect(self._on_sidebar_selected)
            self.h_splitter.addWidget(self.sidebar_tree)

            # Right Vertical Splitter
            self.v_splitter = QSplitter(Qt.Orientation.Vertical, self)
            self.v_splitter.setHandleWidth(5)
            self.h_splitter.addWidget(self.v_splitter)
            self.h_splitter.setSizes([210, 910])

            # Top: Ports Table
            self.ports_tree = QTreeWidget(self)
            self.ports_tree.setColumnCount(7)
            self.ports_tree.setRootIsDecorated(False)
            self.ports_tree.setAlternatingRowColors(True)
            self.ports_tree.setUniformRowHeights(True)
            self.ports_tree.setSortingEnabled(True)
            self.ports_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.ports_tree.customContextMenuRequested.connect(self._on_ports_context_menu)
            self.ports_tree.itemSelectionChanged.connect(self._on_ports_selected)
            self.ports_tree.itemDoubleClicked.connect(self._on_ports_double_click)

            hdr = self.ports_tree.header()
            hdr.setStretchLastSection(True)
            hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            self.ports_tree.setColumnWidth(0, 92)
            self.ports_tree.setColumnWidth(1, 160)
            self.ports_tree.setColumnWidth(2, 130)
            self.ports_tree.setColumnWidth(3, 220)
            self.ports_tree.setColumnWidth(4, 130)
            self.ports_tree.setColumnWidth(5, 76)
            self.ports_tree.sortByColumn(1, Qt.SortOrder.AscendingOrder)

            self.v_splitter.addWidget(self.ports_tree)

            # Bottom: Inspector Tabs (Tabs positioned on South edge like qBittorrent)
            self.dock_tabs = QTabWidget(self)
            self.dock_tabs.setTabPosition(QTabWidget.TabPosition.South)
            self.dock_tabs.setIconSize(QSize(15, 15))
            self.dock_tabs.setDocumentMode(False)

            self._build_tab_general()
            self._build_tab_servers()
            self._build_tab_subs()
            self._build_tab_logs()

            self.dock_tabs.addTab(self.page_general, self.icons["info"], "")
            self.dock_tabs.addTab(self.page_servers, self.icons["servers"], "")
            self.dock_tabs.addTab(self.page_subs, self.icons["subs"], "")
            self.dock_tabs.addTab(self.page_logs, self.icons["logs"], "")

            self.v_splitter.addWidget(self.dock_tabs)
            self.v_splitter.setSizes([360, 250])

        def _build_tab_general(self) -> None:
            self.page_general = QWidget(self)
            lay = QVBoxLayout(self.page_general)
            lay.setContentsMargins(12, 10, 12, 8)
            lay.setSpacing(8)

            self.gen_empty_lbl = QLabel(self.page_general)
            self.gen_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            lay.addWidget(self.gen_empty_lbl)

            self.gen_content = QWidget(self.page_general)
            gl = QVBoxLayout(self.gen_content)
            gl.setContentsMargins(0, 0, 0, 0)
            gl.setSpacing(10)

            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(6)

            self.gen_k: dict[str, QLabel] = {}
            self.gen_v: dict[str, QLabel] = {}
            self.gen_spec = [
                ("port_addr", "gen_port_addr", 0, 0),
                ("lan_addr", "gen_lan_addr", 0, 2),
                ("server", "gen_server", 1, 0),
                ("group", "gen_group", 1, 2),
                ("proto", "gen_proto", 2, 0),
                ("auth", "gen_auth", 2, 2),
                ("exit_ip", "gen_exit_ip", 3, 0),
                ("ping", "gen_ping", 3, 2),
            ]
            bold_font = QFont()
            bold_font.setBold(True)
            for fid, _tkey, r, c in self.gen_spec:
                lk = QLabel(self.gen_content)
                lk.setFont(bold_font)
                lv = QLabel("—", self.gen_content)
                lv.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                grid.addWidget(lk, r, c)
                grid.addWidget(lv, r, c + 1)
                self.gen_k[fid] = lk
                self.gen_v[fid] = lv
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(3, 1)
            gl.addLayout(grid)

            act_row = QHBoxLayout()
            act_row.setSpacing(6)
            self.btn_gen_pick = QPushButton(self.gen_content)
            self.btn_gen_toggle = QPushButton(self.gen_content)
            self.btn_gen_check = QPushButton(self.gen_content)
            self.btn_gen_edit = QPushButton(self.gen_content)
            self.btn_gen_copy = QPushButton(self.gen_content)
            self.btn_gen_lan = QPushButton(self.gen_content)
            self.btn_gen_fw = QPushButton(self.gen_content)

            self.btn_gen_pick.clicked.connect(self._gen_pick_server)
            self.btn_gen_toggle.clicked.connect(self._gen_toggle_port)
            self.btn_gen_check.clicked.connect(self._gen_check_port)
            self.btn_gen_edit.clicked.connect(self._gen_edit_port)
            self.btn_gen_copy.clicked.connect(self._gen_copy_addr)
            self.btn_gen_lan.clicked.connect(self._gen_copy_lan)
            self.btn_gen_fw.clicked.connect(self._gen_open_fw)

            for b in (
                self.btn_gen_pick,
                self.btn_gen_toggle,
                self.btn_gen_check,
                self.btn_gen_edit,
                self.btn_gen_copy,
                self.btn_gen_lan,
                self.btn_gen_fw,
            ):
                act_row.addWidget(b)
            act_row.addStretch(1)
            gl.addLayout(act_row)
            gl.addStretch(1)
            lay.addWidget(self.gen_content)

        def _build_tab_servers(self) -> None:
            self.page_servers = QWidget(self)
            lay = QVBoxLayout(self.page_servers)
            lay.setContentsMargins(6, 6, 6, 6)
            lay.setSpacing(5)

            bar = QHBoxLayout()
            bar.setSpacing(6)
            self.btn_srv_assign = QPushButton(self.page_servers)
            self.btn_srv_assign.clicked.connect(self.assign_selected_profile_to_selected_port)
            self.btn_srv_ping = QPushButton(self.page_servers)
            self.btn_srv_ping.clicked.connect(lambda: self.run_bg(ctrl.ping_profiles))
            bar.addWidget(self.btn_srv_assign)
            bar.addWidget(self.btn_srv_ping)
            bar.addStretch(1)

            self.srv_search = QLineEdit(self.page_servers)
            self.srv_search.setFixedWidth(220)
            self.srv_search.setClearButtonEnabled(True)
            self.srv_search.addAction(self.icons["search"], QLineEdit.ActionPosition.LeadingPosition)
            self.srv_search.textChanged.connect(lambda _: self.render_profiles_table())
            bar.addWidget(self.srv_search)
            lay.addLayout(bar)

            self.profs_tree = QTreeWidget(self.page_servers)
            self.profs_tree.setColumnCount(5)
            self.profs_tree.setRootIsDecorated(False)
            self.profs_tree.setAlternatingRowColors(True)
            self.profs_tree.setUniformRowHeights(True)
            self.profs_tree.setSortingEnabled(True)
            self.profs_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.profs_tree.customContextMenuRequested.connect(self._on_profs_context_menu)
            self.profs_tree.itemDoubleClicked.connect(lambda *_: self.assign_selected_profile_to_selected_port())
            self.profs_tree.header().setStretchLastSection(True)
            self.profs_tree.setColumnWidth(0, 290)
            self.profs_tree.setColumnWidth(1, 80)
            self.profs_tree.setColumnWidth(2, 165)
            self.profs_tree.setColumnWidth(3, 110)
            lay.addWidget(self.profs_tree)

        def _build_tab_subs(self) -> None:
            self.page_subs = QWidget(self)
            lay = QVBoxLayout(self.page_subs)
            lay.setContentsMargins(6, 6, 6, 6)
            lay.setSpacing(5)

            bar = QHBoxLayout()
            bar.setSpacing(5)
            self.lbl_sub_url = QLabel(self.page_subs)
            self.ent_sub_url = QLineEdit(self.page_subs)
            self.lbl_sub_name = QLabel(self.page_subs)
            self.ent_sub_name = QLineEdit(self.page_subs)
            self.ent_sub_name.setFixedWidth(130)
            self.btn_sub_add = QPushButton(self.page_subs)
            self.btn_sub_links = QPushButton(self.page_subs)
            self.btn_sub_sync = QPushButton(self.page_subs)
            self.btn_sub_rename = QPushButton(self.page_subs)
            self.btn_sub_copy = QPushButton(self.page_subs)
            self.btn_sub_del = QPushButton(self.page_subs)

            self.btn_sub_add.clicked.connect(self.add_sub_action)
            self.btn_sub_links.clicked.connect(self.open_links_dialog)
            self.btn_sub_sync.clicked.connect(self.sync_selected_sub)
            self.btn_sub_rename.clicked.connect(self.rename_selected_sub)
            self.btn_sub_copy.clicked.connect(self.copy_selected_sub)
            self.btn_sub_del.clicked.connect(self.delete_selected_sub)

            bar.addWidget(self.lbl_sub_url)
            bar.addWidget(self.ent_sub_url, 1)
            bar.addWidget(self.lbl_sub_name)
            bar.addWidget(self.ent_sub_name)
            for b in (
                self.btn_sub_add,
                self.btn_sub_links,
                self.btn_sub_sync,
                self.btn_sub_rename,
                self.btn_sub_copy,
                self.btn_sub_del,
            ):
                bar.addWidget(b)
            lay.addLayout(bar)

            self.subs_tree = QTreeWidget(self.page_subs)
            self.subs_tree.setColumnCount(4)
            self.subs_tree.setRootIsDecorated(False)
            self.subs_tree.setAlternatingRowColors(True)
            self.subs_tree.setUniformRowHeights(True)
            self.subs_tree.header().setStretchLastSection(True)
            self.subs_tree.setColumnWidth(0, 180)
            self.subs_tree.setColumnWidth(1, 410)
            self.subs_tree.setColumnWidth(2, 80)
            lay.addWidget(self.subs_tree)

        def _build_tab_logs(self) -> None:
            self.page_logs = QWidget(self)
            lay = QVBoxLayout(self.page_logs)
            lay.setContentsMargins(6, 6, 6, 6)
            lay.setSpacing(5)

            bar = QHBoxLayout()
            bar.setSpacing(6)
            self.btn_log_pause = QPushButton(self.page_logs)
            self.btn_log_copy = QPushButton(self.page_logs)
            self.btn_log_clear = QPushButton(self.page_logs)
            self.btn_log_pause.clicked.connect(self.toggle_log_pause)
            self.btn_log_copy.clicked.connect(lambda: self.copy_to_clipboard(self.log_box.toPlainText().strip()))
            self.btn_log_clear.clicked.connect(self.clear_logs)
            bar.addWidget(self.btn_log_pause)
            bar.addWidget(self.btn_log_copy)
            bar.addWidget(self.btn_log_clear)
            bar.addStretch(1)
            lay.addLayout(bar)

            self.log_box = QPlainTextEdit(self.page_logs)
            self.log_box.setReadOnly(True)
            self.log_box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            mono = QFont("Consolas" if sys.platform == "win32" else "Menlo", 9)
            mono.setStyleHint(QFont.StyleHint.Monospace)
            self.log_box.setFont(mono)
            lay.addWidget(self.log_box)

        # ------------------------------------------------------------------
        # 4. SEGMENTED STATUS BAR
        # ------------------------------------------------------------------
        def _build_statusbar(self) -> None:
            sb = QStatusBar(self)
            self.setStatusBar(sb)

            self.status_msg_lbl = QLabel(self.t("ready"), self)
            sb.addWidget(self.status_msg_lbl, 1)

            def add_sep() -> None:
                line = QFrame(self)
                line.setFrameShape(QFrame.Shape.VLine)
                line.setFrameShadow(QFrame.Shadow.Sunken)
                sb.addPermanentWidget(line)

            add_sep()
            self.sb_core_lbl = QLabel("Xray", self)
            self.sb_core_lbl.setContentsMargins(6, 0, 6, 0)
            sb.addPermanentWidget(self.sb_core_lbl)

            add_sep()
            self.sb_ports_lbl = QLabel("0/0", self)
            self.sb_ports_lbl.setContentsMargins(6, 0, 6, 0)
            sb.addPermanentWidget(self.sb_ports_lbl)

            add_sep()
            self.sb_profs_lbl = QLabel("0", self)
            self.sb_profs_lbl.setContentsMargins(6, 0, 6, 0)
            sb.addPermanentWidget(self.sb_profs_lbl)

            add_sep()
            self.sb_engine_icon = QLabel(self)
            self.sb_engine_lbl = QLabel("", self)
            self.sb_engine_lbl.setContentsMargins(2, 0, 6, 0)
            sb.addPermanentWidget(self.sb_engine_icon)
            sb.addPermanentWidget(self.sb_engine_lbl)

            add_sep()
            self.sb_lan_icon = QLabel(self)
            self.sb_lan_lbl = QLabel("", self)
            self.sb_lan_lbl.setContentsMargins(2, 0, 8, 0)
            sb.addPermanentWidget(self.sb_lan_icon)
            sb.addPermanentWidget(self.sb_lan_lbl)

        # ------------------------------------------------------------------
        # THEME & LOCALIZATION
        # ------------------------------------------------------------------
        def _apply_theme(self) -> None:
            try:
                hints = app.styleHints()
                if hasattr(hints, "setColorScheme") and hasattr(Qt, "ColorScheme"):
                    hints.setColorScheme(
                        Qt.ColorScheme.Dark if self.theme_mode == "dark" else Qt.ColorScheme.Light
                    )
            except Exception:
                pass

            pal = QPalette()
            if self.theme_mode == "dark":
                pal.setColor(QPalette.ColorRole.Window, QColor("#1e1e1e"))
                pal.setColor(QPalette.ColorRole.WindowText, QColor("#e4e4e4"))
                pal.setColor(QPalette.ColorRole.Base, QColor("#1b1b1c"))
                pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#212124"))
                pal.setColor(QPalette.ColorRole.Text, QColor("#e4e4e4"))
                pal.setColor(QPalette.ColorRole.Button, QColor("#2d2d30"))
                pal.setColor(QPalette.ColorRole.ButtonText, QColor("#e4e4e4"))
                pal.setColor(QPalette.ColorRole.Highlight, QColor("#264f78"))
                pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
                pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#888888"))
                pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#2d2d30"))
                pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#f0f0f0"))
            else:
                pal.setColor(QPalette.ColorRole.Window, QColor("#f3f4f6"))
                pal.setColor(QPalette.ColorRole.WindowText, QColor("#1e1e1e"))
                pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
                pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f7f9fc"))
                pal.setColor(QPalette.ColorRole.Text, QColor("#1e1e1e"))
                pal.setColor(QPalette.ColorRole.Button, QColor("#f4f5f7"))
                pal.setColor(QPalette.ColorRole.ButtonText, QColor("#1e1e1e"))
                pal.setColor(QPalette.ColorRole.Highlight, QColor("#cce8ff"))
                pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#000000"))
                pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#888888"))
                pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#ffffe1"))
                pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#111111"))
            app.setPalette(pal)
            app.setStyleSheet(DARK_QSS if self.theme_mode == "dark" else LIGHT_QSS)
            self.tb_theme.setIcon(self.icons["theme_sun"] if self.theme_mode == "dark" else self.icons["theme_moon"])

        def _apply_texts(self) -> None:
            self.setWindowTitle(f"{self.t('app_title')} v{APP_VERSION}")

            self.m_ports.setTitle(self.t("menu_ports"))
            self.m_engine.setTitle(self.t("menu_engine"))
            self.m_view.setTitle(self.t("menu_view"))
            self.m_tools.setTitle(self.t("menu_tools"))
            self.m_help.setTitle(self.t("menu_help"))

            self.act_m_add_port.setText(self.t("menu_add_port"))
            self.act_m_add_links.setText(self.t("menu_add_links"))
            self.act_m_sync.setText(self.t("menu_sync_subs"))
            self.act_m_exit.setText(self.t("menu_exit"))
            self.act_m_start.setText(self.t("menu_start"))
            self.act_m_stop.setText(self.t("menu_stop"))
            self.act_m_restart.setText(self.t("menu_restart"))
            self.act_m_chk_ports.setText(self.t("menu_check_ports"))
            self.act_m_ping_profs.setText(self.t("menu_ping_profs"))
            self.act_m_clear_logs.setText(self.t("menu_clear_logs"))
            self.act_m_theme.setText(self.t("menu_toggle_theme"))
            self.m_lang.setTitle(self.t("menu_language"))
            self.act_m_show_sb.setText(self.t("menu_show_sidebar"))
            self.act_m_show_dock.setText(self.t("menu_show_dock"))
            self.act_m_settings.setText(self.t("menu_settings"))
            self.act_m_open_data.setText(self.t("menu_open_data"))
            self.act_m_copy_lan.setText(self.t("menu_copy_lan_ip"))
            self.act_m_check_updates.setText(self.t("menu_check_updates"))
            self.act_m_about.setText(self.t("menu_about"))
            self._refresh_update_pill()

            self.tb_start.setToolTip(self.t("btn_start"))
            self.tb_stop.setToolTip(self.t("btn_stop"))
            self.tb_add_port.setToolTip(self.t("btn_add_port"))
            self.tb_add_link.setToolTip(self.t("btn_add_link"))
            self.tb_sync.setToolTip(self.t("btn_sync_subs"))
            self.tb_ping.setToolTip(self.t("btn_ping"))
            self.tb_del.setToolTip(self.t("btn_delete"))
            self.tb_settings.setToolTip(self.t("btn_settings"))
            self.tb_theme.setToolTip(self.t("theme_dark") if self.theme_mode == "light" else self.t("theme_light"))
            self.tb_lan.setToolTip(self.t("set_global_lan"))

            self.search_input.setPlaceholderText(self.t("filter_placeholder"))
            self.srv_search.setPlaceholderText(self.t("srv_filter_ph"))

            self.ports_tree.setHeaderLabels([
                self.t("col_on"),
                self.t("col_port"),
                self.t("col_label"),
                self.t("col_server"),
                self.t("col_group"),
                self.t("col_ping"),
                self.t("col_status"),
            ])
            self.profs_tree.setHeaderLabels([
                self.t("col_server"),
                self.t("col_proto"),
                self.t("col_group"),
                self.t("col_bound"),
                self.t("col_ping"),
            ])
            self.subs_tree.setHeaderLabels([
                self.t("col_sub_name"),
                self.t("col_sub_url"),
                self.t("col_sub_count"),
                self.t("col_sub_sync"),
            ])

            self.dock_tabs.setTabText(0, self.t("btab_general"))
            self.dock_tabs.setTabText(1, self.t("btab_servers"))
            self.dock_tabs.setTabText(2, self.t("btab_subs"))
            self.dock_tabs.setTabText(3, self.t("btab_logs"))

            self.gen_empty_lbl.setText(self.t("gen_no_selection"))
            for fid, tkey, _r, _c in self.gen_spec:
                self.gen_k[fid].setText(self.t(tkey))

            self.btn_gen_pick.setText(self.t("gen_btn_pick"))
            self.btn_gen_toggle.setText(self.t("gen_btn_toggle"))
            self.btn_gen_check.setText(self.t("gen_btn_check"))
            self.btn_gen_edit.setText(self.t("gen_btn_edit"))
            self.btn_gen_copy.setText(self.t("gen_btn_copy"))
            self.btn_gen_lan.setText(self.t("gen_btn_lan"))
            self.btn_gen_fw.setText(self.t("gen_btn_fw"))

            self.btn_srv_assign.setText(self.t("srv_assign_btn"))
            self.btn_srv_ping.setText(self.t("srv_ping_btn"))

            self.lbl_sub_url.setText(self.t("sub_add_url"))
            self.lbl_sub_name.setText(self.t("sub_add_name"))
            self.btn_sub_add.setText(self.t("sub_btn_add"))
            self.btn_sub_links.setText(self.t("sub_btn_add_links"))
            self.btn_sub_sync.setText(self.t("sub_btn_sync"))
            self.btn_sub_rename.setText(self.t("sub_btn_rename"))
            self.btn_sub_copy.setText(self.t("sub_btn_copy"))
            self.btn_sub_del.setText(self.t("sub_btn_del"))

            self.btn_log_pause.setText(self.t("log_resume") if self.log_paused else self.t("log_pause"))
            self.btn_log_copy.setText(self.t("log_copy"))
            self.btn_log_clear.setText(self.t("log_clear"))

        def toggle_theme(self) -> None:
            self.theme_mode = "light" if self.theme_mode == "dark" else "dark"
            store.update_settings({"theme": self.theme_mode})
            self._apply_theme()
            self._apply_texts()
            self.refresh_ui()

        def set_language(self, code: str) -> None:
            self.lang_code = code
            store.update_settings({"language": self.lang_code})
            self._apply_texts()
            self.refresh_ui()

        # ------------------------------------------------------------------
        # DATA HELPERS & RENDERING
        # ------------------------------------------------------------------
        def _profile_by_id(self, pid: str | None) -> dict[str, Any] | None:
            if not pid:
                return None
            for pr in self.snapshot.get("profiles") or []:
                if pr["id"] == pid:
                    return pr
            return None

        def _port_group_key(self, slot: dict[str, Any]) -> str:
            if not slot.get("profile_id"):
                return ""
            if slot.get("profile_source_type") == "manual":
                return "__manual__"
            return str(slot.get("profile_source_name") or "")

        def _slot_status_kind(self, slot: dict[str, Any]) -> str:
            chk = slot.get("last_check") or {}
            if not slot.get("profile_id"):
                return "empty"
            if not slot.get("enabled"):
                return "disabled"
            engine_running = bool((self.snapshot.get("engine") or {}).get("running"))
            if not engine_running:
                return "disabled"
            if chk.get("error"):
                return "error"
            return "active"

        def _get_selected_slot(self) -> dict[str, Any] | None:
            items = self.ports_tree.selectedItems()
            sid = items[0].data(0, Qt.ItemDataRole.UserRole + 1) if items else self.selected_port_id
            if not sid:
                return None
            return next((s for s in (self.snapshot.get("ports") or []) if s["id"] == sid), None)

        def _build_lan_link(self, slot: dict[str, Any]) -> str:
            host = get_local_lan_ip() or "127.0.0.1"
            remark = urllib.parse.quote(str(slot.get("label") or f"Port {slot['port']}"), safe="")
            if slot.get("lan_auth_enabled") and slot.get("lan_user") and slot.get("lan_pass"):
                u = urllib.parse.quote(str(slot["lan_user"]).strip(), safe="")
                pw = urllib.parse.quote(str(slot["lan_pass"]).strip(), safe="")
                return f"socks5://{u}:{pw}@{host}:{slot['port']}#{remark}"
            return f"socks5://{host}:{slot['port']}#{remark}"

        def render_sidebar(self) -> None:
            ports = self.snapshot.get("ports") or []
            profs = self.snapshot.get("profiles") or []
            global_lan = bool((self.snapshot.get("settings") or {}).get("allow_lan", False))

            cnt_all = len(ports)
            cnt_active = sum(1 for s in ports if self._slot_status_kind(s) == "active")
            cnt_disabled = sum(1 for s in ports if self._slot_status_kind(s) == "disabled")
            cnt_empty = sum(1 for s in ports if self._slot_status_kind(s) == "empty")
            cnt_lan = sum(1 for s in ports if global_lan or bool(s.get("allow_lan")))
            cnt_err = sum(1 for s in ports if self._slot_status_kind(s) == "error")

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

            # Remember active sidebar key & expanded sections
            cur_key = f"st:{self.filter_status}"
            if self.filter_group != "__all__":
                cur_key = f"grp:{self.filter_group}"
            elif self.filter_proto != "__all__":
                cur_key = f"pro:{self.filter_proto}"

            expanded = {"sec:status": True, "sec:groups": True, "sec:protos": True}
            for i in range(self.sidebar_tree.topLevelItemCount()):
                top = self.sidebar_tree.topLevelItem(i)
                if top is not None:
                    k = top.data(0, Qt.ItemDataRole.UserRole)
                    if k in expanded:
                        expanded[k] = top.isExpanded()

            self._updating_sidebar = True
            self.sidebar_tree.clear()

            sec_font = QFont()
            sec_font.setBold(True)
            sec_font.setPointSize(max(8, sec_font.pointSize() - 1))
            sec_fg = QColor("#666666" if self.theme_mode == "light" else "#9a9a9a")

            def add_section(sec_key: str, title: str) -> QTreeWidgetItem:
                it = QTreeWidgetItem([title])
                it.setData(0, Qt.ItemDataRole.UserRole, sec_key)
                it.setFont(0, sec_font)
                it.setForeground(0, sec_fg)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.sidebar_tree.addTopLevelItem(it)
                it.setExpanded(expanded.get(sec_key, True))
                return it

            def add_child(parent: QTreeWidgetItem, key: str, label: str, icon_key: str) -> None:
                ch = QTreeWidgetItem([label])
                ch.setData(0, Qt.ItemDataRole.UserRole, key)
                ch.setIcon(0, self.icons[icon_key])
                parent.addChild(ch)
                if key == cur_key:
                    ch.setSelected(True)

            s_st = add_section("sec:status", self.t("sb_status"))
            for key, label, ik in (
                ("st:all", self.t("sb_all", n=cnt_all), "dot_blue"),
                ("st:active", self.t("sb_active", n=cnt_active), "dot_green"),
                ("st:disabled", self.t("sb_disabled", n=cnt_disabled), "dot_gray"),
                ("st:empty", self.t("sb_empty", n=cnt_empty), "dot_orange"),
                ("st:lan", self.t("sb_lan", n=cnt_lan), "lock_lan"),
                ("st:error", self.t("sb_error", n=cnt_err), "dot_red"),
            ):
                add_child(s_st, key, label, ik)

            s_grp = add_section("sec:groups", self.t("sb_groups"))
            add_child(s_grp, "grp:__all__", self.t("sb_all_groups", n=len(profs)), "subs")
            if manual_cnt > 0:
                add_child(s_grp, "grp:__manual__", f"{self.t('source_manual')} ({manual_cnt})", "tag")
            for gn in sorted(group_counts.keys(), key=str.lower):
                add_child(s_grp, f"grp:{gn}", f"{gn} ({group_counts[gn]})", "tag")

            s_pro = add_section("sec:protos", self.t("sb_protocols"))
            add_child(s_pro, "pro:__all__", self.t("sb_all_protos", n=len(profs)), "servers")
            for pk in sorted(proto_counts.keys()):
                add_child(s_pro, f"pro:{pk}", f"{pk.upper()} ({proto_counts[pk]})", "dot_blue")

            self._updating_sidebar = False

        def _on_sidebar_selected(self) -> None:
            if self._updating_sidebar:
                return
            items = self.sidebar_tree.selectedItems()
            if not items:
                return
            key = str(items[0].data(0, Qt.ItemDataRole.UserRole) or "")
            if key.startswith("st:"):
                self.filter_status = key[3:]
                self.filter_group = "__all__"
                self.filter_proto = "__all__"
            elif key.startswith("grp:"):
                self.filter_group = key[4:]
                self.filter_status = "all"
                self.filter_proto = "__all__"
            elif key.startswith("pro:"):
                self.filter_proto = key[4:]
                self.filter_status = "all"
                self.filter_group = "__all__"
            else:
                return
            self.render_ports_table()
            self.render_profiles_table()

        def _on_filter_text_changed(self, _txt: str) -> None:
            self.render_ports_table()
            self.render_profiles_table()

        def render_ports_table(self) -> None:
            ports = list(self.snapshot.get("ports") or [])
            global_lan = bool((self.snapshot.get("settings") or {}).get("allow_lan", False))
            q = self.search_input.text().strip().lower()

            prev_sel = self.ports_tree.selectedItems()
            keep_id = prev_sel[0].data(0, Qt.ItemDataRole.UserRole + 1) if prev_sel else self.selected_port_id

            was_sorting = self.ports_tree.isSortingEnabled()
            self.ports_tree.setSortingEnabled(False)
            self.ports_tree.blockSignals(True)
            self.ports_tree.clear()

            c_active = QColor("#1a5fb4" if self.theme_mode == "light" else "#6cb6ff")
            c_disabled = QColor("#7a7a7a")
            c_empty = QColor("#666666" if self.theme_mode == "light" else "#9a9a9a")
            c_error = QColor("#c62828" if self.theme_mode == "light" else "#f48771")

            selected_item: QTreeWidgetItem | None = None
            first_item: QTreeWidgetItem | None = None

            for s in ports:
                sk = self._slot_status_kind(s)
                is_lan = global_lan or bool(s.get("allow_lan"))
                if self.filter_status == "active" and sk != "active":
                    continue
                elif self.filter_status == "disabled" and sk != "disabled":
                    continue
                elif self.filter_status == "empty" and sk != "empty":
                    continue
                elif self.filter_status == "lan" and not is_lan:
                    continue
                elif self.filter_status == "error" and sk != "error":
                    continue

                if self.filter_group != "__all__" and self._port_group_key(s) != self.filter_group:
                    continue

                if self.filter_proto != "__all__":
                    pr = self._profile_by_id(s.get("profile_id"))
                    if not pr or str(pr.get("protocol") or "").lower() != self.filter_proto:
                        continue

                if q:
                    hay = " ".join([
                        str(s.get("port", "")),
                        str(s.get("label") or ""),
                        str(s.get("profile_name") or ""),
                        str(s.get("profile_source_name") or ""),
                        str((s.get("last_check") or {}).get("ip") or ""),
                    ]).lower()
                    if q not in hay:
                        continue

                host = "0.0.0.0" if is_lan else "127.0.0.1"
                port_txt = f"{host}:{s['port']}" + (" [LAN]" if is_lan else "")
                srv_txt = s.get("profile_name") or self.t("empty_slot")
                grp_txt = "—"
                if s.get("profile_id"):
                    grp_txt = (
                        self.t("source_manual")
                        if s.get("profile_source_type") == "manual"
                        else (s.get("profile_source_name") or "—")
                    )

                chk = s.get("last_check") or {}
                if sk == "active":
                    st_txt, st_icon, fg = self.t("st_active"), "dot_green", c_active
                elif sk == "disabled":
                    st_txt, st_icon, fg = self.t("st_disabled"), "dot_gray", c_disabled
                elif sk == "error":
                    st_txt, st_icon, fg = self.t("st_error"), "dot_red", c_error
                else:
                    st_txt, st_icon, fg = self.t("st_empty"), "dot_orange", c_empty

                ms_val = chk.get("ping_ms")
                ping_txt = f"{ms_val} ms" if ms_val is not None else "—"
                if chk.get("ok"):
                    cc = f" [{chk['country_code']}]" if chk.get("country_code") else ""
                    info_txt = f"{chk.get('ip', 'OK')}{cc}"
                elif chk.get("error"):
                    info_txt = str(chk["error"])[:56]
                else:
                    info_txt = "—"

                item = NumericTreeItem([st_txt, port_txt, s.get("label") or "", srv_txt, grp_txt, ping_txt, info_txt])
                item.setIcon(0, self.icons[st_icon])
                item.setData(0, Qt.ItemDataRole.UserRole + 1, s["id"])
                item.setData(1, Qt.ItemDataRole.UserRole, int(s.get("port") or 0))
                item.setData(5, Qt.ItemDataRole.UserRole, int(ms_val) if ms_val is not None else 999999)
                item.setTextAlignment(5, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                for col in range(7):
                    item.setForeground(col, fg)

                self.ports_tree.addTopLevelItem(item)
                if first_item is None:
                    first_item = item
                if s["id"] == keep_id:
                    selected_item = item

            self.ports_tree.setSortingEnabled(was_sorting)
            target = selected_item or first_item
            if target is not None:
                target.setSelected(True)
                self.selected_port_id = target.data(0, Qt.ItemDataRole.UserRole + 1)
            else:
                self.selected_port_id = None
            self.ports_tree.blockSignals(False)
            self.render_general_inspector()

        def render_general_inspector(self) -> None:
            slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == self.selected_port_id), None)
            if not slot:
                self.gen_content.hide()
                self.gen_empty_lbl.show()
                return

            self.gen_empty_lbl.hide()
            self.gen_content.show()

            global_lan = bool((self.snapshot.get("settings") or {}).get("allow_lan", False))
            is_lan = global_lan or bool(slot.get("allow_lan"))
            lan_ip = get_local_lan_ip() or "127.0.0.1"
            pr = self._profile_by_id(slot.get("profile_id"))
            chk = slot.get("last_check") or {}

            self.gen_v["port_addr"].setText(f"127.0.0.1:{slot['port']}  (HTTP + SOCKS5)")
            self.gen_v["lan_addr"].setText(f"{lan_ip}:{slot['port']}" if is_lan else "— (127.0.0.1 only)")
            self.gen_v["server"].setText(slot.get("profile_name") or self.t("empty_slot"))
            if slot.get("profile_id"):
                grp_txt = (
                    self.t("source_manual")
                    if slot.get("profile_source_type") == "manual"
                    else (slot.get("profile_source_name") or "—")
                )
            else:
                grp_txt = "—"
            self.gen_v["group"].setText(grp_txt)
            self.gen_v["proto"].setText(str(pr.get("protocol")).upper() if pr else "—")
            if is_lan and slot.get("lan_auth_enabled") and slot.get("lan_user"):
                self.gen_v["auth"].setText(self.t("gen_auth_yes", user=slot["lan_user"]))
            else:
                self.gen_v["auth"].setText(self.t("gen_auth_no"))

            if chk.get("ok"):
                cc = f" [{chk['country_code']}]" if chk.get("country_code") else ""
                self.gen_v["exit_ip"].setText(f"{chk.get('ip', 'OK')}{cc}")
            elif chk.get("error"):
                self.gen_v["exit_ip"].setText(f"✕ {chk['error'][:64]}")
            else:
                self.gen_v["exit_ip"].setText("—")
            self.gen_v["ping"].setText(f"{chk['ping_ms']} ms" if chk.get("ping_ms") is not None else "—")

        def render_profiles_table(self) -> None:
            profs = list(self.snapshot.get("profiles") or [])
            q = (self.srv_search.text() or self.search_input.text()).strip().lower()

            prev_sel = self.profs_tree.selectedItems()
            keep_id = prev_sel[0].data(0, Qt.ItemDataRole.UserRole + 1) if prev_sel else None

            was_sorting = self.profs_tree.isSortingEnabled()
            self.profs_tree.setSortingEnabled(False)
            self.profs_tree.clear()

            for pr in profs:
                if self.filter_group == "__manual__" and pr.get("source_type") != "manual":
                    continue
                elif self.filter_group not in ("__all__", "__manual__") and str(pr.get("source_name") or "") != self.filter_group:
                    continue
                if self.filter_proto != "__all__" and str(pr.get("protocol") or "").lower() != self.filter_proto:
                    continue

                grp = self.t("source_manual") if pr.get("source_type") == "manual" else (pr.get("source_name") or "—")
                if q:
                    hay = f"{pr.get('name', '')} {pr.get('protocol', '')} {grp}".lower()
                    if q not in hay:
                        continue

                bound = ", ".join(f":{b['port']}" for b in (pr.get("bound_ports") or [])) or "—"
                pchk = pr.get("last_check") or {}
                ms = pchk.get("ping_ms")
                ping_txt = f"{ms} ms" if ms is not None else "—"

                it = NumericTreeItem([pr["name"], str(pr["protocol"]).upper(), grp, bound, ping_txt])
                it.setData(0, Qt.ItemDataRole.UserRole + 1, pr["id"])
                it.setData(4, Qt.ItemDataRole.UserRole, int(ms) if ms is not None else 999999)
                it.setTextAlignment(4, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.profs_tree.addTopLevelItem(it)
                if pr["id"] == keep_id:
                    it.setSelected(True)

            self.profs_tree.setSortingEnabled(was_sorting)

        def render_subs_table(self) -> None:
            prev_sel = self.subs_tree.selectedItems()
            keep_id = prev_sel[0].data(0, Qt.ItemDataRole.UserRole + 1) if prev_sel else None
            self.subs_tree.clear()
            for sub in self.snapshot.get("subscriptions") or []:
                it = QTreeWidgetItem([sub["name"], sub["url"], str(sub.get("last_count", 0)), sub.get("last_sync") or "—"])
                it.setData(0, Qt.ItemDataRole.UserRole + 1, sub["id"])
                self.subs_tree.addTopLevelItem(it)
                if sub["id"] == keep_id:
                    it.setSelected(True)

        def refresh_ui(self) -> None:
            st = engine.status()
            logs = engine.get_logs()
            self.snapshot = store.get_public_snapshot(st, logs)

            eng_name = st.get("engine_version") or st.get("engine_kind") or str((self.snapshot.get("settings") or {}).get("core_engine") or "xray")
            self.sb_core_lbl.setText(self.t("sb_bar_core", core=eng_name))

            ports_list = self.snapshot.get("ports") or []
            is_running = bool(st.get("running"))
            active_cnt = sum(1 for s in ports_list if is_running and s.get("enabled") and s.get("profile_id"))
            self.sb_ports_lbl.setText(self.t("sb_bar_ports", active=active_cnt, total=len(ports_list)))
            self.sb_profs_lbl.setText(self.t("sb_bar_profs", count=len(self.snapshot.get("profiles") or [])))

            self.tb_start.setEnabled(not is_running)
            self.act_m_start.setEnabled(not is_running)
            self.tb_stop.setEnabled(is_running)
            self.act_m_stop.setEnabled(is_running)

            if is_running:
                self.sb_engine_icon.setPixmap(self.icons["dot_green"].pixmap(14, 14))
                self.sb_engine_lbl.setText(self.t("status_running", engine=st.get("engine_kind") or "core"))
            else:
                self.sb_engine_icon.setPixmap(self.icons["dot_gray"].pixmap(14, 14))
                self.sb_engine_lbl.setText(self.t("status_stopped"))

            global_lan = bool((self.snapshot.get("settings") or {}).get("allow_lan", False))
            any_lan = global_lan or any(bool(s.get("allow_lan")) for s in ports_list)
            if any_lan:
                lan_ip = get_local_lan_ip() or "0.0.0.0"
                self.sb_lan_icon.setPixmap(self.icons["lock_lan"].pixmap(14, 14))
                self.sb_lan_lbl.setText(f"{self.t('lan_badge_on')}: {lan_ip}")
                self.tb_lan.setIcon(self.icons["lock_lan"])
            else:
                self.sb_lan_icon.setPixmap(self.icons["lock_local"].pixmap(14, 14))
                self.sb_lan_lbl.setText(self.t("lan_badge_local"))
                self.tb_lan.setIcon(self.icons["lock_local"])

            self.render_sidebar()
            self.render_ports_table()
            self.render_profiles_table()
            self.render_subs_table()

            if not self.log_paused:
                log_payload = engine.get_logs_since(self.last_log_seq)
                new_entries = log_payload.get("items") or []
                if new_entries:
                    lines = [str(e.get("text", "") if isinstance(e, dict) else e) for e in new_entries]
                    self.log_box.appendPlainText("\n".join(lines))
                    self.last_log_seq = int(log_payload.get("seq", self.last_log_seq))
                    sb = self.log_box.verticalScrollBar()
                    if sb is not None:
                        sb.setValue(sb.maximum())

        # ------------------------------------------------------------------
        # INTERACTIONS & CONTEXT MENUS
        # ------------------------------------------------------------------
        def _on_ports_selected(self) -> None:
            items = self.ports_tree.selectedItems()
            self.selected_port_id = items[0].data(0, Qt.ItemDataRole.UserRole + 1) if items else None
            self.render_general_inspector()

        def _on_ports_double_click(self, item: QTreeWidgetItem, _col: int) -> None:
            sid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == sid), None)
            if slot:
                self.open_port_dialog(slot)

        def _populate_pick_server_menu(self, menu: QMenu, slot: dict[str, Any]) -> None:
            act_empty = menu.addAction(self.t("empty_slot"))
            act_empty.triggered.connect(
                lambda: (store.update_port(slot["id"], profile_id=None), self.run_bg(ctrl.restart_engine_if_running), self.refresh_ui())
            )
            menu.addSeparator()
            for pr in self.snapshot.get("profiles") or []:
                grp = self.t("source_manual") if pr.get("source_type") == "manual" else (pr.get("source_name") or "")
                lbl = f"{pr['name']}  [{grp}]" if grp else pr["name"]
                act = menu.addAction(lbl)
                act.triggered.connect(
                    lambda _ch=False, pid=pr["id"], pn=pr["name"]: (
                        store.update_port(slot["id"], profile_id=pid, enabled=True),
                        self.run_bg(ctrl.restart_engine_if_running),
                        self.refresh_ui(),
                        self.set_status(self.t("msg_assigned", srv=pn, port=slot["port"])),
                    )
                )

        def _on_ports_context_menu(self, pos: Any) -> None:
            item = self.ports_tree.itemAt(pos)
            if item is None:
                return
            sid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == sid), None)
            if not slot:
                return

            menu = QMenu(self)
            pick_menu = menu.addMenu(self.t("ctx_pick_server"))
            self._populate_pick_server_menu(pick_menu, slot)

            a_toggle = menu.addAction(self.t("ctx_toggle"))
            a_toggle.triggered.connect(
                lambda: (store.update_port(slot["id"], enabled=not bool(slot.get("enabled"))), self.run_bg(ctrl.restart_engine_if_running), self.refresh_ui())
            )
            a_check = menu.addAction(self.t("ctx_check"))
            a_check.triggered.connect(lambda: self.run_bg(lambda: ctrl.check_ports(slot_id=slot["id"])))
            a_edit = menu.addAction(self.t("ctx_edit"))
            a_edit.triggered.connect(lambda: self.open_port_dialog(slot))

            menu.addSeparator()
            a_copy = menu.addAction(self.t("ctx_copy_local", port=slot["port"]))
            a_copy.triggered.connect(lambda: self.copy_to_clipboard(f"127.0.0.1:{slot['port']}"))
            global_lan = bool((self.snapshot.get("settings") or {}).get("allow_lan", False))
            if global_lan or slot.get("allow_lan"):
                a_lan = menu.addAction(self.t("ctx_copy_lan_link"))
                a_lan.triggered.connect(lambda: self.copy_to_clipboard(self._build_lan_link(slot)))

            menu.addSeparator()
            a_del = menu.addAction(self.icons["delete"], self.t("ctx_delete"))
            a_del.triggered.connect(lambda: self._confirm_delete_port(slot))
            menu.exec(self.ports_tree.viewport().mapToGlobal(pos))

        def _on_profs_context_menu(self, pos: Any) -> None:
            item = self.profs_tree.itemAt(pos)
            if item is None:
                return
            pid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            prof = self._profile_by_id(pid)
            if not prof:
                return

            menu = QMenu(self)
            assign_menu = menu.addMenu(self.t("ctx_assign_port"))
            for s in self.snapshot.get("ports") or []:
                act = assign_menu.addAction(f":{s['port']} ({s.get('label') or ''})")
                act.triggered.connect(
                    lambda _ch=False, sid=s["id"], sp=s["port"]: (
                        store.update_port(sid, profile_id=prof["id"], enabled=True),
                        self.run_bg(ctrl.restart_engine_if_running),
                        self.refresh_ui(),
                        self.set_status(self.t("msg_assigned", srv=prof["name"], port=sp)),
                    )
                )

            a_ping = menu.addAction(self.t("ctx_ping_prof"))
            a_ping.triggered.connect(lambda: self.run_bg(lambda: ctrl.ping_profiles(profile_id=prof["id"])))
            a_ren = menu.addAction(self.t("ctx_rename"))
            a_ren.triggered.connect(lambda: self._rename_profile(prof))
            menu.addSeparator()
            a_del = menu.addAction(self.icons["delete"], self.t("ctx_delete"))
            a_del.triggered.connect(lambda: self._delete_profile(prof))
            menu.exec(self.profs_tree.viewport().mapToGlobal(pos))

        def _rename_profile(self, prof: dict[str, Any]) -> None:
            new_n, ok = QInputDialog.getText(self, self.t("ctx_rename"), self.t("dlg_port_label"), text=prof["name"])
            if ok and new_n.strip():
                store.rename_profile(prof["id"], new_n.strip())
                self.refresh_ui()

        def _delete_profile(self, prof: dict[str, Any]) -> None:
            if QMessageBox.question(self, self.t("ctx_delete"), self.t("msg_confirm_del", name=prof["name"])) == QMessageBox.StandardButton.Yes:
                store.delete_profile(prof["id"])
                self.run_bg(ctrl.restart_engine_if_running)
                self.refresh_ui()

        def assign_selected_profile_to_selected_port(self) -> None:
            slot = self._get_selected_slot()
            if not slot:
                self.set_status(self.t("srv_no_port_sel"))
                return
            items = self.profs_tree.selectedItems()
            if not items:
                return
            prof = self._profile_by_id(items[0].data(0, Qt.ItemDataRole.UserRole + 1))
            if not prof:
                return
            store.update_port(slot["id"], profile_id=prof["id"], enabled=True)
            self.run_bg(ctrl.restart_engine_if_running)
            self.refresh_ui()
            self.set_status(self.t("msg_assigned", srv=prof["name"], port=slot["port"]))

        def _confirm_delete_port(self, slot: dict[str, Any]) -> None:
            if QMessageBox.question(self, self.t("ctx_delete"), self.t("msg_confirm_del", name=f":{slot['port']}")) == QMessageBox.StandardButton.Yes:
                store.delete_port(slot["id"])
                self.run_bg(ctrl.restart_engine_if_running)
                self.refresh_ui()

        def delete_selected_port(self) -> None:
            slot = self._get_selected_slot()
            if slot:
                self._confirm_delete_port(slot)

        def start_engine_action(self) -> None:
            ports = store.get_ports()
            bound_ports = [s for s in ports if s.get("profile_id")]
            if bound_ports and not any(s.get("enabled") for s in bound_ports):
                for s in bound_ports:
                    store.update_port(s["id"], enabled=True)

            def _done(res: Any, err: Any) -> None:
                self.refresh_ui()
                if err:
                    self.set_status(f"{self.t('msg_error')}: {err}")
                    QMessageBox.warning(self, self.t("msg_error"), str(err))
                    return
                if isinstance(res, dict) and res.get("last_error"):
                    self.set_status(f"{self.t('msg_error')}: {res['last_error']}")
                    QMessageBox.warning(self, self.t("msg_error"), str(res["last_error"]))
                elif isinstance(res, dict) and res.get("running"):
                    self.set_status(self.t("status_running", engine=res.get("engine_kind") or "core"))
                else:
                    self.set_status(self.t("status_stopped"))

            self.run_bg(ctrl.start_engine, _done)

        def stop_engine_action(self) -> None:
            def _done(_res: Any, err: Any) -> None:
                self.refresh_ui()
                if err:
                    self.set_status(f"{self.t('msg_error')}: {err}")
                    QMessageBox.warning(self, self.t("msg_error"), str(err))
                else:
                    self.set_status(self.t("status_stopped"))

            self.run_bg(ctrl.stop_engine, _done)

        def smart_ping(self) -> None:
            if self.dock_tabs.currentIndex() == 1:
                self.run_bg(ctrl.ping_profiles)
            else:
                self.run_bg(ctrl.check_ports)

        # --- General Inspector buttons ---
        def _gen_pick_server(self) -> None:
            slot = self._get_selected_slot()
            if not slot:
                return
            menu = QMenu(self)
            self._populate_pick_server_menu(menu, slot)
            menu.exec(self.btn_gen_pick.mapToGlobal(self.btn_gen_pick.rect().bottomLeft()))

        def _gen_toggle_port(self) -> None:
            slot = self._get_selected_slot()
            if not slot:
                return
            store.update_port(slot["id"], enabled=not bool(slot.get("enabled")))
            self.run_bg(ctrl.restart_engine_if_running)
            self.refresh_ui()

        def _gen_check_port(self) -> None:
            slot = self._get_selected_slot()
            if slot:
                self.run_bg(lambda: ctrl.check_ports(slot_id=slot["id"]))

        def _gen_edit_port(self) -> None:
            slot = self._get_selected_slot()
            if slot:
                self.open_port_dialog(slot)

        def _gen_copy_addr(self) -> None:
            slot = self._get_selected_slot()
            if slot:
                self.copy_to_clipboard(f"127.0.0.1:{slot['port']}")

        def _gen_copy_lan(self) -> None:
            slot = self._get_selected_slot()
            if slot:
                self.copy_to_clipboard(self._build_lan_link(slot))

        def _gen_open_fw(self) -> None:
            slot = self._get_selected_slot()
            if not slot:
                return
            pnum = int(slot["port"])

            def _done(res: Any, err: Any) -> None:
                if err or not (res and res.get("ok")):
                    QMessageBox.critical(self, self.t("msg_error"), err or (res or {}).get("error", "Error"))
                else:
                    QMessageBox.information(self, self.t("msg_done"), f"Firewall OK (port {pnum})")

            self.run_bg(lambda: open_lan_port_in_firewall(pnum), _done)

        # --- Subscription actions ---
        def add_sub_action(self) -> None:
            url = self.ent_sub_url.text().strip()
            name = self.ent_sub_name.text().strip()
            if not url:
                return
            if url.lower().startswith(("vless://", "vmess://", "trojan://", "ss://", "socks://", "socks5://")):
                parsed, errs = parse_subscription_content(url)
                if not parsed:
                    QMessageBox.critical(self, self.t("msg_error"), errs[0] if errs else "Invalid link")
                    return
                store.add_manual_profiles(parsed, auto_assign=False, create_slots=False)
                self.ent_sub_url.clear()
                self.refresh_ui()
                return
            try:
                sub = store.add_subscription(name, url)
                self.ent_sub_url.clear()
                self.ent_sub_name.clear()
                self.refresh_ui()
                self.run_bg(lambda: ctrl.sync_subscriptions(sub_id=sub["id"]))
            except Exception as exc:
                QMessageBox.critical(self, self.t("msg_error"), str(exc))

        def _get_selected_sub(self) -> dict[str, Any] | None:
            items = self.subs_tree.selectedItems()
            if not items:
                return None
            sid = items[0].data(0, Qt.ItemDataRole.UserRole + 1)
            return next((s for s in (self.snapshot.get("subscriptions") or []) if s["id"] == sid), None)

        def sync_selected_sub(self) -> None:
            sub = self._get_selected_sub()
            self.run_bg(lambda: ctrl.sync_subscriptions(sub_id=sub["id"] if sub else None))

        def rename_selected_sub(self) -> None:
            sub = self._get_selected_sub()
            if not sub:
                return
            new_n, ok = QInputDialog.getText(self, self.t("sub_btn_rename"), self.t("col_sub_name"), text=sub["name"])
            if ok and new_n.strip():
                store.rename_subscription(sub["id"], new_n.strip())
                self.refresh_ui()

        def copy_selected_sub(self) -> None:
            sub = self._get_selected_sub()
            if sub:
                self.copy_to_clipboard(sub["url"])

        def delete_selected_sub(self) -> None:
            sub = self._get_selected_sub()
            if sub and QMessageBox.question(self, self.t("sub_btn_del"), self.t("msg_confirm_del", name=sub["name"])) == QMessageBox.StandardButton.Yes:
                store.delete_subscription(sub["id"], remove_profiles=True)
                self.run_bg(ctrl.restart_engine_if_running)
                self.refresh_ui()

        # --- Logs ---
        def toggle_log_pause(self) -> None:
            self.log_paused = not self.log_paused
            self._apply_texts()

        def clear_logs(self) -> None:
            self.last_log_seq = engine.clear_logs()
            self.log_box.clear()

        # ------------------------------------------------------------------
        # DIALOGS
        # ------------------------------------------------------------------
        def open_port_dialog(self, slot: dict[str, Any] | None = None) -> None:
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("dlg_port_edit") if slot else self.t("dlg_port_add"))
            dlg.setMinimumWidth(360)

            form = QFormLayout(dlg)
            port_ed = QLineEdit(str(slot["port"]) if slot else str(self.snapshot.get("next_free_port") or 10801), dlg)
            label_ed = QLineEdit(str(slot.get("label") or "") if slot else "", dlg)
            lan_cb = QCheckBox(self.t("dlg_allow_lan"), dlg)
            lan_cb.setChecked(bool(slot.get("allow_lan", False)) if slot else False)
            auth_cb = QCheckBox(self.t("dlg_lan_auth"), dlg)
            auth_cb.setChecked(bool(slot.get("lan_auth_enabled", False)) if slot else False)
            user_ed = QLineEdit(str(slot.get("lan_user") or "nodeflow") if slot else "nodeflow", dlg)
            pass_ed = QLineEdit(str(slot.get("lan_pass") or "") if slot else "", dlg)
            pass_ed.setEchoMode(QLineEdit.EchoMode.Password)

            fw_btn = QPushButton(self.t("dlg_firewall_btn"), dlg)

            def do_fw() -> None:
                try:
                    pnum = int(port_ed.text().strip())
                except Exception:
                    return

                def _done(res: Any, err: Any) -> None:
                    if err or not (res and res.get("ok")):
                        QMessageBox.critical(dlg, self.t("msg_error"), err or (res or {}).get("error", "Error"))
                    else:
                        QMessageBox.information(dlg, self.t("msg_done"), f"Firewall OK (port {pnum})")

                self.run_bg(lambda: open_lan_port_in_firewall(pnum), _done)

            fw_btn.clicked.connect(do_fw)

            form.addRow(self.t("dlg_port_num"), port_ed)
            form.addRow(self.t("dlg_port_label"), label_ed)
            form.addRow(lan_cb)
            form.addRow(auth_cb)
            form.addRow(self.t("dlg_lan_user"), user_ed)
            form.addRow(self.t("dlg_lan_pass"), pass_ed)
            form.addRow(fw_btn)

            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, dlg)
            btns.accepted.connect(dlg.accept)
            btns.rejected.connect(dlg.reject)
            form.addRow(btns)

            if dlg.exec() == QDialog.DialogCode.Accepted:
                try:
                    pnum = int(port_ed.text().strip())
                    if slot:
                        store.update_port(
                            slot["id"],
                            port=pnum,
                            label=label_ed.text(),
                            allow_lan=lan_cb.isChecked(),
                            lan_auth_enabled=auth_cb.isChecked(),
                            lan_user=user_ed.text().strip(),
                            lan_pass=pass_ed.text().strip(),
                        )
                    else:
                        store.add_port(
                            pnum,
                            label=label_ed.text(),
                            allow_lan=lan_cb.isChecked(),
                            lan_auth_enabled=auth_cb.isChecked(),
                            lan_user=user_ed.text().strip(),
                            lan_pass=pass_ed.text().strip(),
                        )
                    if engine.is_running():
                        self.run_bg(ctrl.restart_engine_if_running)
                    self.refresh_ui()
                except Exception as exc:
                    QMessageBox.critical(self, self.t("msg_error"), str(exc))

        def open_links_dialog(self) -> None:
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("dlg_links_title"))
            dlg.resize(560, 300)
            lay = QVBoxLayout(dlg)

            txt = QPlainTextEdit(dlg)
            mono = QFont("Consolas" if sys.platform == "win32" else "Menlo", 9)
            txt.setFont(mono)
            lay.addWidget(txt)

            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dlg)
            btns.button(QDialogButtonBox.StandardButton.Ok).setText(self.t("dlg_links_btn"))
            btns.accepted.connect(dlg.accept)
            btns.rejected.connect(dlg.reject)
            lay.addWidget(btns)

            if dlg.exec() == QDialog.DialogCode.Accepted:
                raw = txt.toPlainText().strip()
                if not raw:
                    return
                if raw.lower().startswith(("http://", "https://")) and "\n" not in raw:
                    try:
                        sub = store.add_subscription("", raw)
                        self.refresh_ui()
                        self.run_bg(lambda: ctrl.sync_subscriptions(sub_id=sub["id"]))
                        return
                    except Exception as exc:
                        QMessageBox.critical(self, self.t("msg_error"), str(exc))
                        return
                parsed, errs = parse_subscription_content(raw)
                if not parsed:
                    QMessageBox.critical(self, self.t("msg_error"), errs[0] if errs else "No valid links found")
                    return
                store.add_manual_profiles(parsed, auto_assign=False, create_slots=False)
                self.refresh_ui()
                self.set_status(f"+{len(parsed)}")

        def open_settings_dialog(self) -> None:
            cur = store.get_settings()
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("dlg_settings_title"))
            dlg.setMinimumWidth(360)

            form = QFormLayout(dlg)
            core_cb = QComboBox(dlg)
            core_cb.addItems(["xray", "sing-box"])
            core_cb.setCurrentText(str(cur.get("core_engine") or "xray"))

            fp_cb = QComboBox(dlg)
            fp_cb.addItems(["ios", "chrome", "firefox", "safari", "edge", "random", "keep"])
            fp_cb.setCurrentText(str(cur.get("utls_fingerprint") or "ios"))

            glan_cb = QCheckBox(self.t("set_global_lan"), dlg)
            glan_cb.setChecked(bool(cur.get("allow_lan", False)))

            sync_cb = QCheckBox(self.t("set_sync"), dlg)
            sync_cb.setChecked(bool(cur.get("sync_enabled", True)))

            upd_cb = QCheckBox(self.t("set_auto_updates"), dlg)
            upd_cb.setChecked(bool(cur.get("auto_check_updates", True)))

            form.addRow(self.t("set_core"), core_cb)
            form.addRow(self.t("set_fp"), fp_cb)
            form.addRow(glan_cb)
            form.addRow(sync_cb)
            form.addRow(upd_cb)

            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, dlg)
            btns.accepted.connect(dlg.accept)
            btns.rejected.connect(dlg.reject)
            form.addRow(btns)

            if dlg.exec() == QDialog.DialogCode.Accepted:
                store.update_settings({
                    "core_engine": core_cb.currentText(),
                    "utls_fingerprint": fp_cb.currentText(),
                    "allow_lan": glan_cb.isChecked(),
                    "sync_enabled": sync_cb.isChecked(),
                    "auto_check_updates": upd_cb.isChecked(),
                })
                if engine.is_running():
                    self.run_bg(ctrl.restart_engine_if_running)
                self.refresh_ui()
                self.set_status(self.t("msg_done"))

        # ------------------------------------------------------------------
        # SYSTEM TRAY
        # ------------------------------------------------------------------
        def _build_tray(self) -> None:
            self.tray_icon: QSystemTrayIcon | None = None
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            icon = app.windowIcon()
            if icon.isNull():
                icon = self.icons["dot_blue"]
            self.tray_icon = QSystemTrayIcon(icon, self)
            self.tray_icon.setToolTip(f"NodeFlowPC Lite v{APP_VERSION}")
            self.tray_menu = QMenu(self)
            self.tray_menu.aboutToShow.connect(self._rebuild_tray_menu)
            self.tray_icon.setContextMenu(self.tray_menu)
            self.tray_icon.activated.connect(self._on_tray_activated)
            self.tray_icon.show()

        def _on_tray_activated(self, reason: Any) -> None:
            if reason in (
                QSystemTrayIcon.ActivationReason.Trigger,
                QSystemTrayIcon.ActivationReason.DoubleClick,
            ):
                if self.isVisible() and not self.isMinimized():
                    self.raise_()
                    self.activateWindow()
                else:
                    self.show_window()

        def show_window(self) -> None:
            self.showNormal()
            self.raise_()
            self.activateWindow()

        def _rebuild_tray_menu(self) -> None:
            if self.tray_icon is None:
                return
            self.tray_menu.clear()

            if self.isVisible():
                a_vis = self.tray_menu.addAction(self.t("tray_hide"))
                a_vis.triggered.connect(self.hide)
            else:
                a_vis = self.tray_menu.addAction(self.t("tray_show"))
                a_vis.triggered.connect(self.show_window)

            self.tray_menu.addSeparator()
            st = engine.status()
            if st.get("running"):
                a_stop = self.tray_menu.addAction(self.icons["stop"], self.t("menu_stop"))
                a_stop.triggered.connect(self.stop_engine_action)
            else:
                a_start = self.tray_menu.addAction(self.icons["play"], self.t("menu_start"))
                a_start.triggered.connect(self.start_engine_action)

            ports = self.snapshot.get("ports") or []
            if ports:
                self.tray_menu.addSeparator()
                m_ports = self.tray_menu.addMenu(self.t("menu_ports"))
                for s in ports:
                    srv = s.get("profile_name") or self.t("empty_slot")
                    lbl = f":{s['port']} ({s.get('label') or srv})"
                    pm = m_ports.addMenu(lbl)
                    self._populate_pick_server_menu(pm, s)

            self.tray_menu.addSeparator()
            a_upd = self.tray_menu.addAction(self.icons["sync"], self.t("menu_check_updates"))
            a_upd.triggered.connect(self.open_updates_dialog)
            self.tray_menu.addSeparator()
            a_quit = self.tray_menu.addAction(self.t("menu_exit"))
            a_quit.triggered.connect(self.quit_app)

        # ------------------------------------------------------------------
        # AUTO-UPDATE & UPDATES DIALOG
        # ------------------------------------------------------------------
        def _refresh_update_pill(self) -> None:
            info = self.update_info
            if isinstance(info, dict) and info.get("status") == "update_available":
                ver = str(info.get("tag_name") or info.get("latest_version") or "")
                self.btn_update_pill.setText(self.t("upd_pill", ver=ver))
                self.btn_update_pill_act.setVisible(True)
            else:
                self.btn_update_pill_act.setVisible(False)

        def check_updates_bg(self, *, silent: bool = True, on_done: Any = None) -> None:
            if silent and not bool(store.get_settings().get("auto_check_updates", True)):
                return

            def _work() -> dict[str, Any]:
                targets = ctrl.get_active_proxy_targets()
                proxy_target = targets[0] if targets else None
                return check_github_lite_release(
                    repo=DEFAULT_UPDATE_REPO,
                    current_tag=LITE_BUILD_TAG,
                    proxy_port=proxy_target,
                )

            def _finish(res: Any, err: Any) -> None:
                if err or not isinstance(res, dict):
                    info = {
                        "ok": False,
                        "status": "error",
                        "message": str(err or "Unknown error"),
                        "current_version": LITE_BUILD_TAG,
                    }
                else:
                    info = res

                if info.get("status") == "error" and silent:
                    # Preserve previously found update and retry in 3 minutes
                    QTimer.singleShot(180 * 1000, lambda: self.check_updates_bg(silent=True))
                    if isinstance(self.update_info, dict) and self.update_info.get("status") == "update_available":
                        info = dict(self.update_info)
                else:
                    if (
                        self.staged_update_tag
                        and info.get("status") == "update_available"
                        and str(info.get("tag_name") or "") == self.staged_update_tag
                    ):
                        info["staged"] = True
                    self.update_info = info

                self._refresh_update_pill()
                if on_done:
                    on_done(info)

            self.run_bg(_work, _finish)

        def open_updates_dialog(self) -> None:
            self.show_window()
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("upd_title"))
            dlg.resize(500, 340)
            lay = QVBoxLayout(dlg)
            lay.setSpacing(8)

            info_grid = QGridLayout()
            k_cur = QLabel(self.t("upd_current"), dlg)
            v_cur = QLabel(f"{APP_VERSION} ({LITE_BUILD_TAG})", dlg)
            k_lat = QLabel(self.t("upd_latest"), dlg)
            v_lat = QLabel("—", dlg)
            bf = QFont()
            bf.setBold(True)
            k_cur.setFont(bf)
            k_lat.setFont(bf)
            info_grid.addWidget(k_cur, 0, 0)
            info_grid.addWidget(v_cur, 0, 1)
            info_grid.addWidget(k_lat, 1, 0)
            info_grid.addWidget(v_lat, 1, 1)
            info_grid.setColumnStretch(1, 1)
            lay.addLayout(info_grid)

            status_lbl = QLabel(self.t("upd_checking"), dlg)
            status_lbl.setWordWrap(True)
            lay.addWidget(status_lbl)

            changelog_box = QPlainTextEdit(dlg)
            changelog_box.setReadOnly(True)
            lay.addWidget(changelog_box, 1)

            btn_row = QHBoxLayout()
            btn_check = QPushButton(self.t("upd_btn_check"), dlg)
            btn_dl = QPushButton(self.t("upd_btn_download"), dlg)
            btn_apply = QPushButton(self.t("upd_btn_apply"), dlg)
            btn_gh = QPushButton(self.t("upd_btn_github"), dlg)
            btn_close = QPushButton(self.t("upd_btn_later"), dlg)

            btn_dl.hide()
            btn_apply.hide()

            btn_row.addWidget(btn_check)
            btn_row.addWidget(btn_dl)
            btn_row.addWidget(btn_apply)
            btn_row.addStretch(1)
            btn_row.addWidget(btn_gh)
            btn_row.addWidget(btn_close)
            lay.addLayout(btn_row)

            state_ref: dict[str, Any] = {"info": self.update_info}

            def render_info(info: dict[str, Any] | None) -> None:
                state_ref["info"] = info
                if not info:
                    status_lbl.setText(self.t("upd_checking"))
                    return
                v_lat.setText(str(info.get("tag_name") or info.get("latest_version") or "—"))
                status_lbl.setText(str(info.get("message") or ""))
                changelog_box.setPlainText(str(info.get("changelog") or ""))

                is_avail = info.get("status") == "update_available"
                is_staged = bool(info.get("staged")) or (
                    bool(self.staged_update_tag) and str(info.get("tag_name") or "") == self.staged_update_tag
                )
                has_dl = bool(info.get("download_url"))
                btn_dl.setVisible(is_avail and has_dl and not is_staged)
                btn_dl.setEnabled(True)
                btn_dl.setText(self.t("upd_btn_download"))
                btn_apply.setVisible(is_avail and is_staged)
                if is_staged:
                    status_lbl.setText(self.t("upd_staged_warn"))

            def do_check() -> None:
                status_lbl.setText(self.t("upd_checking"))
                btn_check.setEnabled(False)

                def _cb(info: dict[str, Any]) -> None:
                    if not dlg.isVisible():
                        return
                    btn_check.setEnabled(True)
                    render_info(info)

                self.check_updates_bg(silent=False, on_done=_cb)

            def do_download() -> None:
                info = state_ref.get("info") or {}
                url = str(info.get("download_url") or "").strip()
                tag = str(info.get("tag_name") or "")
                if not url:
                    return
                btn_dl.setEnabled(False)
                btn_dl.setText(self.t("upd_btn_downloading"))

                def _work() -> dict[str, Any]:
                    targets = ctrl.get_active_proxy_targets()
                    proxy_target = targets[0] if targets else None
                    return stage_update_from_zip(
                        download_url=url,
                        app_dir=get_app_home_dir(),
                        runtime_dir=get_runtime_dir(),
                        proxy_port=proxy_target,
                        version=tag,
                        exe_name="NodeFlowPC-Lite.exe",
                        app_bundle_name="NodeFlowPC-Lite.app",
                    )

                def _done(res: Any, err: Any) -> None:
                    if not dlg.isVisible():
                        return
                    if err or not (isinstance(res, dict) and res.get("ok")):
                        msg = str(err or (res or {}).get("error") or "Download failed")
                        btn_dl.setEnabled(True)
                        btn_dl.setText(self.t("upd_btn_download"))
                        QMessageBox.warning(dlg, self.t("msg_error"), msg)
                        return
                    self.staged_update_tag = tag or "staged"
                    if isinstance(self.update_info, dict):
                        self.update_info["staged"] = True
                    render_info(self.update_info)

                self.run_bg(_work, _done)

            def do_apply() -> None:
                res = apply_staged_update(
                    app_dir=get_app_home_dir(),
                    runtime_dir=get_runtime_dir(),
                    on_before_restart=lambda: QTimer.singleShot(0, self.quit_app),
                    exe_name="NodeFlowPC-Lite.exe",
                    app_bundle_name="NodeFlowPC-Lite.app",
                )
                if not res.get("ok"):
                    QMessageBox.warning(dlg, self.t("msg_error"), str(res.get("error") or "Apply failed"))
                else:
                    dlg.accept()

            def do_github() -> None:
                info = state_ref.get("info") or {}
                url = str(info.get("html_url") or f"https://github.com/{DEFAULT_UPDATE_REPO}/releases")
                QDesktopServices.openUrl(QUrl(url))

            btn_check.clicked.connect(do_check)
            btn_dl.clicked.connect(do_download)
            btn_apply.clicked.connect(do_apply)
            btn_gh.clicked.connect(do_github)
            btn_close.clicked.connect(dlg.reject)

            if self.update_info:
                render_info(self.update_info)
            else:
                QTimer.singleShot(50, do_check)
            dlg.exec()

        def quit_app(self) -> None:
            self._force_quit = True
            self.poll_timer.stop()
            self.update_timer.stop()
            if self.tray_icon is not None:
                self.tray_icon.hide()
            ctrl.stop_background_tasks()
            engine.stop()
            self.close()
            app.quit()

        def closeEvent(self, event: Any) -> None:  # noqa: N802
            if not self._force_quit and self.tray_icon is not None and self.tray_icon.isVisible():
                event.ignore()
                self.hide()
                if not self._tray_hint_shown:
                    self._tray_hint_shown = True
                    self.tray_icon.showMessage(
                        "NodeFlowPC Lite",
                        self.t("tray_minimized_msg"),
                        self.tray_icon.icon(),
                        2500,
                    )
                return
            self.poll_timer.stop()
            self.update_timer.stop()
            if self.tray_icon is not None:
                self.tray_icon.hide()
            ctrl.stop_background_tasks()
            engine.stop()
            event.accept()

    win = NodeFlowLiteWindow()
    win.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description="NodeFlowPC Lite (Qt 6 / PySide6)")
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
