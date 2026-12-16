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
from app.paths import (
    get_app_home_dir,
    get_app_install_dir,
    get_data_dir,
    get_runtime_dir,
    get_singbox_bin,
    get_state_path,
    get_xray_bin,
)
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


LANG_DISPLAY_NAMES: dict[str, str] = {
    "ru": "Русский",
    "en": "English",
    "zh-CN": "简体中文",
    "zh-TW": "繁體中文",
    "fa": "فارسی",
}

LIGHT_QSS = """
QMainWindow, QDialog {
    background-color: #f4f5f7;
    color: #1f2328;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    font-size: 12px;
}
QLabel {
    color: #1f2328;
    background: transparent;
}
QLabel#appTitle {
    color: #1f2328;
    font-size: 18px;
    font-weight: 700;
}
QLabel#verBadge {
    background-color: #eaeef2;
    color: #57606a;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    padding: 2px 7px;
    font-family: Consolas, Menlo, monospace;
    font-size: 11px;
}
QLabel#statusBadgeOn {
    background-color: #dafbe1;
    color: #1a7f37;
    border: 1px solid #aceebb;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#statusBadgeOff {
    background-color: #eaeef2;
    color: #57606a;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#appSubtitle {
    color: #57606a;
    font-size: 12px;
}
QLabel#sectionTitle {
    color: #57606a;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QLabel#footerStatus {
    color: #57606a;
    font-size: 11px;
}
QFrame#card {
    background-color: #ffffff;
    border: 1px solid #d8dee4;
    border-radius: 6px;
}
QCheckBox {
    color: #1f2328;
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
    border-color: #0969da;
}
QCheckBox::indicator:checked {
    background-color: #0969da;
    border-color: #0860ca;
}
QMenu {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    padding: 4px 0;
}
QMenu::item {
    padding: 5px 18px;
}
QMenu::item:selected {
    background-color: #ddf4ff;
    color: #0969da;
}
QLineEdit {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 5px;
    padding: 4px 8px;
    selection-background-color: #0969da;
    selection-color: #ffffff;
}
QLineEdit:focus {
    border: 1px solid #0969da;
}
QTreeWidget {
    background-color: #ffffff;
    alternate-background-color: #f6f8fa;
    color: #1f2328;
    border: 1px solid #d8dee4;
    border-radius: 4px;
    outline: 0;
}
QTreeWidget::item {
    padding: 3px 5px;
    border: none;
}
QTreeWidget::item:selected {
    background-color: #ddf4ff;
    color: #1f2328;
}
QTreeWidget::item:hover:!selected {
    background-color: #f3f6fa;
}
QHeaderView::section {
    background-color: #f6f8fa;
    color: #57606a;
    border: none;
    border-right: 1px solid #e5e9ef;
    border-bottom: 1px solid #d8dee4;
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 600;
}
QHeaderView::section:hover {
    background-color: #eaeef2;
}
QSplitter::handle {
    background-color: transparent;
}
QSplitter::handle:hover {
    background-color: #d0d7de;
}
QPushButton {
    background-color: #f6f8fa;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 5px;
    padding: 5px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #eaeef2;
    border-color: #afb8c1;
}
QPushButton:pressed {
    background-color: #dfe5eb;
}
QPushButton:disabled {
    color: #8c959f;
    background-color: #f6f8fa;
    border-color: #e1e6eb;
}
QPushButton#btnStart {
    background-color: #e3f5ec;
    color: #186a42;
    border: 1px solid #9cd4b5;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnStart:hover {
    background-color: #d1eee0;
    border-color: #7cc49d;
}
QPushButton#btnStart:disabled {
    background-color: #f3f7f5;
    border-color: #dce6e0;
    color: #8fb39f;
}
QPushButton#btnPrimary {
    background-color: #e3f0fd;
    color: #14539a;
    border: 1px solid #9ec5f0;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnPrimary:hover {
    background-color: #d0e5fb;
    border-color: #7ab1ec;
}
QPushButton#btnDanger {
    background-color: #fdecef;
    color: #b4232c;
    border: 1px solid #f0b8be;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnDanger:hover {
    background-color: #fbdce1;
    border-color: #e2929b;
}
QPushButton#btnDanger:disabled {
    background-color: #f8f5f5;
    color: #c79ea2;
    border-color: #eadfe0;
}
QPushButton#btnUpdateAvail {
    background-color: #0969da;
    color: #ffffff;
    border: 1px solid #0860ca;
    font-weight: 600;
}
QPushButton#btnUpdateAvail:hover {
    background-color: #0860ca;
}
QPushButton#tabBtn {
    background-color: transparent;
    color: #57606a;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 5px 10px;
    font-weight: 600;
}
QPushButton#tabBtn:hover {
    color: #1f2328;
}
QPushButton#tabBtn:checked {
    color: #0969da;
    border-bottom: 2px solid #0969da;
}
QPushButton#filterChip {
    background-color: #f6f8fa;
    color: #57606a;
    border: 1px solid #d8dee4;
    border-radius: 4px;
    padding: 3px 8px;
    font-size: 11px;
}
QPushButton#filterChip:hover {
    background-color: #eaeef2;
    color: #1f2328;
}
QPushButton#filterChip:checked {
    background-color: #ddf4ff;
    color: #0969da;
    border-color: #54aeff;
    font-weight: 600;
}
QPushButton#btnGhost {
    background: transparent;
    color: #57606a;
    border: none;
    padding: 2px 6px;
    font-size: 11px;
}
QPushButton#btnGhost:hover {
    color: #1f2328;
}
QPushButton#footerLink {
    background: transparent;
    color: #57606a;
    border: none;
    padding: 0;
    font-size: 11px;
    text-align: left;
}
QPushButton#footerLink:hover {
    color: #0969da;
    text-decoration: underline;
}
QPlainTextEdit#logBox {
    background-color: #ffffff;
    color: #1f2328;
    border: 1.5px solid #24292f;
    border-radius: 3px;
    padding: 4px 6px;
}
QPlainTextEdit {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 4px;
}
QScrollBar:vertical, QScrollBar:horizontal {
    background: #f4f5f7;
    border: none;
    width: 10px;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: #c8d1da;
    border-radius: 4px;
    min-height: 24px;
    min-width: 24px;
    margin: 2px;
}
QScrollBar::handle:hover {
    background: #9aa5b1;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QComboBox {
    background-color: #f6f8fa;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 5px;
    padding: 4px 10px;
    font-weight: 500;
}
QComboBox:hover {
    background-color: #eaeef2;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    selection-background-color: #ddf4ff;
    selection-color: #0969da;
}
QComboBox#cellCombo {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d8dee4;
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 500;
    min-height: 20px;
}
QComboBox#cellCombo:hover {
    background-color: #f6f8fa;
    border-color: #afb8c1;
}
"""

DARK_QSS = """
QMainWindow, QDialog {
    background-color: #0e1117;
    color: #e6edf3;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    font-size: 12px;
}
QLabel {
    color: #e6edf3;
    background: transparent;
}
QLabel#appTitle {
    color: #f0f6fc;
    font-size: 18px;
    font-weight: 700;
}
QLabel#verBadge {
    background-color: #21262d;
    color: #8b949e;
    border: 1px solid #30363d;
    border-radius: 4px;
    padding: 2px 7px;
    font-family: Consolas, Menlo, monospace;
    font-size: 11px;
}
QLabel#statusBadgeOn {
    background-color: #122b1d;
    color: #3fb950;
    border: 1px solid #1f4d2e;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#statusBadgeOff {
    background-color: #21262d;
    color: #8b949e;
    border: 1px solid #30363d;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#appSubtitle {
    color: #8b949e;
    font-size: 12px;
}
QLabel#sectionTitle {
    color: #8b949e;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QLabel#footerStatus {
    color: #8b949e;
    font-size: 11px;
}
QFrame#card {
    background-color: #161b22;
    border: 1px solid #262c36;
    border-radius: 6px;
}
QCheckBox {
    color: #e6edf3;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid #484f58;
    border-radius: 3px;
    background-color: #0d1117;
}
QCheckBox::indicator:hover {
    border-color: #388bfd;
}
QCheckBox::indicator:checked {
    background-color: #1f6feb;
    border-color: #388bfd;
}
QMenu {
    background-color: #161b22;
    color: #e6edf3;
    border: 1px solid #30363d;
    padding: 4px 0;
}
QMenu::item {
    padding: 5px 18px;
}
QMenu::item:selected {
    background-color: #1f6feb;
    color: #ffffff;
}
QLineEdit {
    background-color: #0d1117;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 4px 8px;
    selection-background-color: #1f6feb;
    selection-color: #ffffff;
}
QLineEdit:focus {
    border: 1px solid #388bfd;
}
QTreeWidget {
    background-color: #0d1117;
    alternate-background-color: #131820;
    color: #e6edf3;
    border: 1px solid #262c36;
    border-radius: 4px;
    outline: 0;
}
QTreeWidget::item {
    padding: 3px 5px;
    border: none;
}
QTreeWidget::item:selected {
    background-color: #1b365d;
    color: #ffffff;
}
QTreeWidget::item:hover:!selected {
    background-color: #1c222b;
}
QHeaderView::section {
    background-color: #161b22;
    color: #8b949e;
    border: none;
    border-right: 1px solid #262c36;
    border-bottom: 1px solid #262c36;
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 600;
}
QHeaderView::section:hover {
    background-color: #21262d;
}
QSplitter::handle {
    background-color: transparent;
}
QSplitter::handle:hover {
    background-color: #30363d;
}
QPushButton {
    background-color: #21262d;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 5px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #30363d;
    border-color: #484f58;
}
QPushButton:pressed {
    background-color: #282e36;
}
QPushButton:disabled {
    color: #484f58;
    background-color: #161b22;
    border-color: #21262d;
}
QPushButton#btnStart {
    background-color: #163324;
    color: #6dd49e;
    border: 1px solid #25593e;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnStart:hover {
    background-color: #1c422e;
    border-color: #2f7350;
}
QPushButton#btnStart:disabled {
    background-color: #14221a;
    border-color: #1b3024;
    color: #466956;
}
QPushButton#btnPrimary {
    background-color: #162b47;
    color: #79b8ff;
    border: 1px solid #274c7d;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnPrimary:hover {
    background-color: #1c375c;
    border-color: #3666a6;
}
QPushButton#btnDanger {
    background-color: #361b1f;
    color: #f48787;
    border: 1px solid #5e2c32;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnDanger:hover {
    background-color: #472328;
    border-color: #7d3942;
}
QPushButton#btnDanger:disabled {
    background-color: #1d1617;
    color: #5c3e42;
    border-color: #2b2022;
}
QPushButton#btnUpdateAvail {
    background-color: #1f6feb;
    color: #ffffff;
    border: 1px solid #388bfd;
    font-weight: 600;
}
QPushButton#btnUpdateAvail:hover {
    background-color: #2f81f7;
}
QPushButton#tabBtn {
    background-color: transparent;
    color: #8b949e;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 5px 10px;
    font-weight: 600;
}
QPushButton#tabBtn:hover {
    color: #e6edf3;
}
QPushButton#tabBtn:checked {
    color: #58a6ff;
    border-bottom: 2px solid #1f6feb;
}
QPushButton#filterChip {
    background-color: #0d1117;
    color: #8b949e;
    border: 1px solid #262c36;
    border-radius: 4px;
    padding: 3px 8px;
    font-size: 11px;
}
QPushButton#filterChip:hover {
    background-color: #21262d;
    color: #e6edf3;
}
QPushButton#filterChip:checked {
    background-color: #13253d;
    color: #58a6ff;
    border-color: #1f6feb;
    font-weight: 600;
}
QPushButton#btnGhost {
    background: transparent;
    color: #8b949e;
    border: none;
    padding: 2px 6px;
    font-size: 11px;
}
QPushButton#btnGhost:hover {
    color: #e6edf3;
}
QPushButton#footerLink {
    background: transparent;
    color: #8b949e;
    border: none;
    padding: 0;
    font-size: 11px;
    text-align: left;
}
QPushButton#footerLink:hover {
    color: #58a6ff;
    text-decoration: underline;
}
QPlainTextEdit#logBox {
    background-color: #05070a;
    color: #e6edf3;
    border: 1px solid #262c36;
    border-radius: 4px;
    padding: 4px 6px;
}
QPlainTextEdit {
    background-color: #0d1117;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 4px;
}
QScrollBar:vertical, QScrollBar:horizontal {
    background: #0e1117;
    border: none;
    width: 10px;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: #30363d;
    border-radius: 4px;
    min-height: 24px;
    min-width: 24px;
    margin: 2px;
}
QScrollBar::handle:hover {
    background: #484f58;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QComboBox {
    background-color: #21262d;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 4px 10px;
    font-weight: 500;
}
QComboBox:hover {
    background-color: #30363d;
}
QComboBox QAbstractItemView {
    background-color: #161b22;
    color: #e6edf3;
    border: 1px solid #30363d;
    selection-background-color: #1f6feb;
    selection-color: #ffffff;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    selection-background-color: #ddf4ff;
    selection-color: #0969da;
}
QComboBox#cellCombo {
    background-color: #161b22;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 500;
    min-height: 20px;
}
QComboBox#cellCombo:hover {
    background-color: #21262d;
    border-color: #484f58;
}
"""


def run_gui() -> int:
    from PySide6.QtCore import QObject, QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal
    from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFont, QIcon, QPalette
    from PySide6.QtWidgets import (
        QApplication,
        QButtonGroup,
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
        QLayout,
        QLineEdit,
        QMainWindow,
        QMenu,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QSizePolicy,
        QSplitter,
        QStackedWidget,
        QSystemTrayIcon,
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

    class FlowLayout(QLayout):
        """Responsive horizontal layout that wraps buttons to the next line on narrow windows."""

        def __init__(self, parent: QWidget | None = None, spacing: int = 6) -> None:
            super().__init__(parent)
            self._items: list[Any] = []
            self.setSpacing(spacing)
            self.setContentsMargins(0, 0, 0, 0)

        def addItem(self, item: Any) -> None:
            self._items.append(item)

        def count(self) -> int:
            return len(self._items)

        def itemAt(self, index: int) -> Any:
            return self._items[index] if 0 <= index < len(self._items) else None

        def takeAt(self, index: int) -> Any:
            return self._items.pop(index) if 0 <= index < len(self._items) else None

        def expandingDirections(self) -> Qt.Orientation:
            return Qt.Orientation(0)

        def hasHeightForWidth(self) -> bool:
            return True

        def heightForWidth(self, width: int) -> int:
            return self._do_layout(QRect(0, 0, width, 0), test_only=True)

        def setGeometry(self, rect: QRect) -> None:
            super().setGeometry(rect)
            self._do_layout(rect, test_only=False)

        def sizeHint(self) -> QSize:
            return self.minimumSize()

        def minimumSize(self) -> QSize:
            sz = QSize()
            for item in self._items:
                sz = sz.expandedTo(item.minimumSize())
            m = self.contentsMargins()
            sz += QSize(m.left() + m.right(), m.top() + m.bottom())
            return sz

        def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
            m = self.contentsMargins()
            eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
            x, y, line_h = eff.x(), eff.y(), 0
            sp = max(0, self.spacing())
            for item in self._items:
                isz = item.sizeHint()
                next_x = x + isz.width() + sp
                if next_x - sp > eff.right() and line_h > 0:
                    x = eff.x()
                    y += line_h + sp
                    next_x = x + isz.width() + sp
                    line_h = 0
                if not test_only:
                    item.setGeometry(QRect(QPoint(x, y), isz))
                x = next_x
                line_h = max(line_h, isz.height())
            return y + line_h - rect.y() + m.bottom()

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
            self.resize(1020, 680)
            self.setMinimumSize(780, 520)

            self.icons = build_qt_icons()
            self.dispatcher = BgDispatcher()
            self.dispatcher.done.connect(self._on_bg_done)

            cur_settings = store.get_settings()
            self.lang_code = str(cur_settings.get("language") or "ru")
            if self.lang_code not in {c for c, _ in LANGUAGES}:
                self.lang_code = "ru"
            raw_theme = str(cur_settings.get("theme") or "dark")
            self.theme_mode = "light" if raw_theme == "light" else "dark"

            self.snapshot: dict[str, Any] = {}
            self.selected_port_id: str | None = None
            self.filter_status = "all"
            self.filter_group = "__all__"
            self.filter_proto = "__all__"
            self.log_paused = False
            self.last_log_seq = 0
            self._force_quit = False
            self._tray_hint_shown = False
            self.update_info: dict[str, Any] | None = None
            self.staged_update_tag: str | None = None

            self._build_layout()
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
        # 1. AGY UNLOCK-STYLE LAYOUT (Header / Main Card / Action Row / Log Card / Footer)
        # ------------------------------------------------------------------
        def _build_layout(self) -> None:
            central = QWidget(self)
            self.setCentralWidget(central)
            root = QVBoxLayout(central)
            root.setContentsMargins(16, 14, 16, 10)
            root.setSpacing(10)

            # --- HEADER ---
            hdr_row = QHBoxLayout()
            hdr_row.setSpacing(10)

            left_hdr = QVBoxLayout()
            left_hdr.setSpacing(3)

            title_row = QHBoxLayout()
            title_row.setSpacing(8)
            self.lbl_app_title = QLabel("NodeFlowPC Lite", self)
            self.lbl_app_title.setObjectName("appTitle")
            self.lbl_ver_badge = QLabel(f"v{APP_VERSION}", self)
            self.lbl_ver_badge.setObjectName("verBadge")
            self.lbl_engine_badge = QLabel("", self)
            self.lbl_engine_badge.setObjectName("statusBadgeOff")
            title_row.addWidget(self.lbl_app_title)
            title_row.addWidget(self.lbl_ver_badge)
            title_row.addWidget(self.lbl_engine_badge)
            title_row.addStretch(1)
            left_hdr.addLayout(title_row)

            self.lbl_app_subtitle = QLabel("", self)
            self.lbl_app_subtitle.setObjectName("appSubtitle")
            left_hdr.addWidget(self.lbl_app_subtitle)
            hdr_row.addLayout(left_hdr, 1)

            right_hdr = QHBoxLayout()
            right_hdr.setSpacing(8)
            right_hdr.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)

            self.lang_combo = QComboBox(self)
            self.lang_combo.setCursor(Qt.CursorShape.PointingHandCursor)
            for code, _short in LANGUAGES:
                self.lang_combo.addItem(LANG_DISPLAY_NAMES.get(code, code), code)
            idx = self.lang_combo.findData(self.lang_code)
            if idx >= 0:
                self.lang_combo.setCurrentIndex(idx)
            self.lang_combo.currentIndexChanged.connect(self._on_lang_combo_changed)
            right_hdr.addWidget(self.lang_combo)

            self.btn_update = QPushButton("", self)
            self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_update.clicked.connect(self.open_updates_dialog)
            right_hdr.addWidget(self.btn_update)

            self.btn_theme = QPushButton("", self)
            self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_theme.clicked.connect(self.toggle_theme)
            right_hdr.addWidget(self.btn_theme)

            hdr_row.addLayout(right_hdr)
            root.addLayout(hdr_row)

            # --- VERTICAL SPLITTER: TOP CARD (Ports/Servers/Subs/Details) + BOTTOM LOG CARD ---
            self.v_splitter = QSplitter(Qt.Orientation.Vertical, self)
            self.v_splitter.setHandleWidth(6)
            self.v_splitter.setChildrenCollapsible(False)

            # Top Container (Main Card + Action Row)
            top_wrap = QWidget(self)
            top_lay = QVBoxLayout(top_wrap)
            top_lay.setContentsMargins(0, 0, 0, 0)
            top_lay.setSpacing(10)

            # Card 1: Ports / Servers / Subs / General
            self.main_card = QFrame(top_wrap)
            self.main_card.setObjectName("card")
            mc_lay = QVBoxLayout(self.main_card)
            mc_lay.setContentsMargins(12, 8, 12, 10)
            mc_lay.setSpacing(8)

            # Card 1 Header: Tabs + Filter Chips + Search
            card_hdr = QHBoxLayout()
            card_hdr.setSpacing(4)

            self.tab_group = QButtonGroup(self)
            self.tab_group.setExclusive(True)
            self.tab_buttons: list[QPushButton] = []
            for tab_idx in range(4):
                tb = QPushButton("", self.main_card)
                tb.setObjectName("tabBtn")
                tb.setCheckable(True)
                tb.setCursor(Qt.CursorShape.PointingHandCursor)
                tb.clicked.connect(lambda _ch=False, i=tab_idx: self._switch_main_tab(i))
                self.tab_group.addButton(tb, tab_idx)
                card_hdr.addWidget(tb)
                self.tab_buttons.append(tb)
            self.tab_buttons[0].setChecked(True)

            card_hdr.addSpacing(10)

            # Quick Status Filter Chips (visible on Ports tab)
            self.filter_wrap = QWidget(self.main_card)
            fw_lay = QHBoxLayout(self.filter_wrap)
            fw_lay.setContentsMargins(0, 0, 0, 0)
            fw_lay.setSpacing(4)
            self.filter_group_btns = QButtonGroup(self)
            self.filter_group_btns.setExclusive(True)
            self.filter_chips: dict[str, QPushButton] = {}
            for st_key in ("all", "active", "lan", "error"):
                ch_btn = QPushButton("", self.filter_wrap)
                ch_btn.setObjectName("filterChip")
                ch_btn.setCheckable(True)
                ch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                ch_btn.clicked.connect(lambda _ch=False, k=st_key: self._set_status_filter(k))
                self.filter_group_btns.addButton(ch_btn)
                fw_lay.addWidget(ch_btn)
                self.filter_chips[st_key] = ch_btn
            self.filter_chips["all"].setChecked(True)
            card_hdr.addWidget(self.filter_wrap)

            card_hdr.addStretch(1)

            self.search_input = QLineEdit(self.main_card)
            self.search_input.setMinimumWidth(115)
            self.search_input.setMaximumWidth(205)
            self.search_input.setClearButtonEnabled(True)
            self.search_input.textChanged.connect(self._on_filter_text_changed)
            card_hdr.addWidget(self.search_input)

            mc_lay.addLayout(card_hdr)

            # Stacked Pages inside Main Card
            self.main_stack = QStackedWidget(self.main_card)

            # Page 0: Ports Table
            self.ports_tree = QTreeWidget(self.main_card)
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
            self.ports_tree.setColumnWidth(0, 86)
            self.ports_tree.setColumnWidth(1, 155)
            self.ports_tree.setColumnWidth(2, 115)
            self.ports_tree.setColumnWidth(3, 240)
            self.ports_tree.setColumnWidth(4, 125)
            self.ports_tree.setColumnWidth(5, 72)
            self.ports_tree.sortByColumn(1, Qt.SortOrder.AscendingOrder)

            self._build_tab_servers()
            self._build_tab_subs()
            self._build_tab_general()

            self.main_stack.addWidget(self.ports_tree)
            self.main_stack.addWidget(self.page_servers)
            self.main_stack.addWidget(self.page_subs)
            self.main_stack.addWidget(self.page_general)
            mc_lay.addWidget(self.main_stack, 1)

            top_lay.addWidget(self.main_card, 1)

            # --- ACTION BUTTONS ROW (Responsive FlowLayout so text never clips) ---
            act_wrap = QWidget(top_wrap)
            act_row = FlowLayout(act_wrap, spacing=6)

            self.btn_start = QPushButton("", act_wrap)
            self.btn_start.setObjectName("btnStart")
            self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_start.clicked.connect(self.start_engine_action)

            self.btn_stop = QPushButton("", act_wrap)
            self.btn_stop.setObjectName("btnDanger")
            self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_stop.clicked.connect(self.stop_engine_action)

            self.btn_add_port = QPushButton("", act_wrap)
            self.btn_add_port.setObjectName("btnPrimary")
            self.btn_add_port.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_add_port.clicked.connect(lambda: self.open_port_dialog(None))

            self.btn_add_link = QPushButton("", act_wrap)
            self.btn_add_link.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_add_link.clicked.connect(self.open_links_dialog)

            self.btn_sync = QPushButton("", act_wrap)
            self.btn_sync.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_sync.clicked.connect(lambda: self.run_bg(ctrl.sync_subscriptions))

            self.btn_ping = QPushButton("", act_wrap)
            self.btn_ping.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_ping.clicked.connect(self.smart_ping)

            self.btn_del = QPushButton("", act_wrap)
            self.btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_del.clicked.connect(self.delete_selected_port)

            self.btn_settings = QPushButton("", act_wrap)
            self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_settings.clicked.connect(self.open_settings_dialog)

            for b in (
                self.btn_start,
                self.btn_add_port,
                self.btn_stop,
                self.btn_add_link,
                self.btn_sync,
                self.btn_ping,
                self.btn_del,
                self.btn_settings,
            ):
                act_row.addWidget(b)

            top_lay.addWidget(act_wrap)
            self.v_splitter.addWidget(top_wrap)

            # --- BOTTOM CARD: LOG CONSOLE (ЖУРНАЛ) ---
            self._build_log_card()
            self.v_splitter.addWidget(self.log_card)
            self.v_splitter.setSizes([410, 175])
            root.addWidget(self.v_splitter, 1)

            # --- FOOTER BAR (Settings path + live status) ---
            footer = QHBoxLayout()
            footer.setContentsMargins(2, 0, 2, 0)
            footer.setSpacing(10)

            self.btn_footer_path = QPushButton("", self)
            self.btn_footer_path.setObjectName("footerLink")
            self.btn_footer_path.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_footer_path.clicked.connect(lambda: _open_folder_in_os(get_data_dir()))
            footer.addWidget(self.btn_footer_path, 1)

            self.status_msg_lbl = QLabel(self.t("ready"), self)
            self.status_msg_lbl.setObjectName("footerStatus")
            self.status_msg_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            footer.addWidget(self.status_msg_lbl)

            root.addLayout(footer)

        def _on_lang_combo_changed(self, idx: int) -> None:
            code = str(self.lang_combo.itemData(idx) or "ru")
            if code != self.lang_code:
                self.set_language(code)

        def _switch_main_tab(self, idx: int) -> None:
            self.main_stack.setCurrentIndex(idx)
            self.filter_wrap.setVisible(idx == 0)
            self.search_input.setVisible(idx in (0, 1))

        def _set_status_filter(self, st_key: str) -> None:
            self.filter_status = st_key
            self.filter_group = "__all__"
            self.filter_proto = "__all__"
            self.render_ports_table()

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

        def _build_log_card(self) -> None:
            self.log_card = QFrame(self)
            self.log_card.setObjectName("card")
            lay = QVBoxLayout(self.log_card)
            lay.setContentsMargins(12, 8, 12, 10)
            lay.setSpacing(6)

            bar = QHBoxLayout()
            bar.setSpacing(8)
            self.lbl_log_title = QLabel("", self.log_card)
            self.lbl_log_title.setObjectName("sectionTitle")
            bar.addWidget(self.lbl_log_title)
            bar.addStretch(1)

            self.btn_log_pause = QPushButton(self.log_card)
            self.btn_log_pause.setObjectName("btnGhost")
            self.btn_log_pause.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_log_copy = QPushButton(self.log_card)
            self.btn_log_copy.setObjectName("btnGhost")
            self.btn_log_copy.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_log_clear = QPushButton(self.log_card)
            self.btn_log_clear.setObjectName("btnGhost")
            self.btn_log_clear.setCursor(Qt.CursorShape.PointingHandCursor)

            self.btn_log_pause.clicked.connect(self.toggle_log_pause)
            self.btn_log_copy.clicked.connect(lambda: self.copy_to_clipboard(self.log_box.toPlainText().strip()))
            self.btn_log_clear.clicked.connect(self.clear_logs)
            bar.addWidget(self.btn_log_pause)
            bar.addWidget(self.btn_log_copy)
            bar.addWidget(self.btn_log_clear)
            lay.addLayout(bar)

            self.log_box = QPlainTextEdit(self.log_card)
            self.log_box.setObjectName("logBox")
            self.log_box.setReadOnly(True)
            self.log_box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            mono = QFont("Consolas" if sys.platform == "win32" else "Menlo", 9)
            mono.setStyleHint(QFont.StyleHint.Monospace)
            self.log_box.setFont(mono)
            lay.addWidget(self.log_box, 1)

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
                pal.setColor(QPalette.ColorRole.Window, QColor("#0e1117"))
                pal.setColor(QPalette.ColorRole.WindowText, QColor("#e6edf3"))
                pal.setColor(QPalette.ColorRole.Base, QColor("#0d1117"))
                pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#131820"))
                pal.setColor(QPalette.ColorRole.Text, QColor("#e6edf3"))
                pal.setColor(QPalette.ColorRole.Button, QColor("#21262d"))
                pal.setColor(QPalette.ColorRole.ButtonText, QColor("#e6edf3"))
                pal.setColor(QPalette.ColorRole.Highlight, QColor("#1f6feb"))
                pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
                pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6e7681"))
                pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#161b22"))
                pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#e6edf3"))
            else:
                pal.setColor(QPalette.ColorRole.Window, QColor("#f4f5f7"))
                pal.setColor(QPalette.ColorRole.WindowText, QColor("#1f2328"))
                pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
                pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f6f8fa"))
                pal.setColor(QPalette.ColorRole.Text, QColor("#1f2328"))
                pal.setColor(QPalette.ColorRole.Button, QColor("#f6f8fa"))
                pal.setColor(QPalette.ColorRole.ButtonText, QColor("#1f2328"))
                pal.setColor(QPalette.ColorRole.Highlight, QColor("#ddf4ff"))
                pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#0969da"))
                pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#8c959f"))
                pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#ffffff"))
                pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#1f2328"))
            app.setPalette(pal)
            app.setStyleSheet(DARK_QSS if self.theme_mode == "dark" else LIGHT_QSS)

        def _apply_texts(self) -> None:
            self.setWindowTitle(f"{self.t('app_title')} v{APP_VERSION}")
            self.lbl_app_title.setText(self.t("app_title"))

            # Theme button shows the target theme name (like Agy Unlock: "Светлая" in dark mode, "Тёмная" in light mode)
            theme_lbl = self.t("theme_light") if self.theme_mode == "dark" else self.t("theme_dark")
            self.btn_theme.setText(theme_lbl.split()[0] if " " in theme_lbl else theme_lbl)

            self._refresh_update_pill()

            self.tab_buttons[0].setText(self.t("menu_ports"))
            self.tab_buttons[1].setText(self.t("btab_servers"))
            self.tab_buttons[2].setText(self.t("btab_subs"))
            self.tab_buttons[3].setText(self.t("btab_general"))

            self.btn_start.setText(self.t("btn_start"))
            self.btn_stop.setText(self.t("btn_stop"))
            self.btn_add_port.setText(f"+ {self.t('btn_add_port')}")
            self.btn_add_link.setText(self.t("btn_add_link"))
            self.btn_sync.setText(self.t("btn_sync_subs"))
            self.btn_ping.setText(self.t("btn_ping"))
            self.btn_del.setText(self.t("btn_delete"))
            self.btn_settings.setText(self.t("btn_settings"))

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

            self.lbl_log_title.setText(self.t("btab_logs").upper())
            self.btn_log_pause.setText(self.t("log_resume") if self.log_paused else self.t("log_pause"))
            self.btn_log_copy.setText(self.t("log_copy"))
            self.btn_log_clear.setText(self.t("log_clear"))

            self.btn_footer_path.setText(f"{self.t('btn_settings')}: {get_state_path()}")
            self.btn_footer_path.setToolTip(self.t("menu_open_data"))

        def toggle_theme(self) -> None:
            self.theme_mode = "light" if self.theme_mode == "dark" else "dark"
            store.update_settings({"theme": self.theme_mode})
            self._apply_theme()
            self._apply_texts()
            self.refresh_ui()

        def set_language(self, code: str) -> None:
            self.lang_code = code
            store.update_settings({"language": self.lang_code})
            idx = self.lang_combo.findData(code)
            if idx >= 0 and self.lang_combo.currentIndex() != idx:
                self.lang_combo.blockSignals(True)
                self.lang_combo.setCurrentIndex(idx)
                self.lang_combo.blockSignals(False)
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

        def render_filter_chips(self) -> None:
            ports = self.snapshot.get("ports") or []
            global_lan = bool((self.snapshot.get("settings") or {}).get("allow_lan", False))
            cnt_all = len(ports)
            cnt_active = sum(1 for s in ports if self._slot_status_kind(s) == "active")
            cnt_lan = sum(1 for s in ports if global_lan or bool(s.get("allow_lan")))
            cnt_err = sum(1 for s in ports if self._slot_status_kind(s) == "error")

            self.filter_chips["all"].setText(self.t("sb_all", n=cnt_all))
            self.filter_chips["active"].setText(self.t("sb_active", n=cnt_active))
            self.filter_chips["lan"].setText(self.t("sb_lan", n=cnt_lan))
            self.filter_chips["error"].setText(self.t("sb_error", n=cnt_err))

        def _on_filter_text_changed(self, _txt: str) -> None:
            self.render_ports_table()
            self.render_profiles_table()

        def _is_ports_combo_open(self) -> bool:
            for i in range(self.ports_tree.topLevelItemCount()):
                it = self.ports_tree.topLevelItem(i)
                if it is None:
                    continue
                w = self.ports_tree.itemWidget(it, 3)
                if isinstance(w, QComboBox) and w.view().isVisible():
                    return True
            return False

        def render_ports_table(self) -> None:
            if self._is_ports_combo_open():
                return
            ports = list(self.snapshot.get("ports") or [])
            profiles = list(self.snapshot.get("profiles") or [])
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

                item = NumericTreeItem([st_txt, "", s.get("label") or "", "", grp_txt, ping_txt, info_txt])
                item.setIcon(0, self.icons[st_icon])
                item.setData(0, Qt.ItemDataRole.UserRole + 1, s["id"])
                item.setData(1, Qt.ItemDataRole.UserRole, int(s.get("port") or 0))
                item.setData(5, Qt.ItemDataRole.UserRole, int(ms_val) if ms_val is not None else 999999)
                item.setTextAlignment(5, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setSizeHint(0, QSize(0, 30))
                for col in range(7):
                    item.setForeground(col, fg)

                self.ports_tree.addTopLevelItem(item)

                # Column 1: separated host + bold port
                host_color = "#6e7681" if self.theme_mode == "light" else "#8b949e"
                port_color = "#1f2328" if self.theme_mode == "light" else "#f0f6fc"
                lan_badge = (
                    f" <span style='color:#0969da; font-size:10px; font-weight:600;'>[LAN]</span>"
                    if is_lan
                    else ""
                )
                port_lbl = QLabel(
                    f"<span style='color:{host_color};'>{host} :</span> "
                    f"<b style='color:{port_color};'>{s['port']}</b>{lan_badge}",
                    self.ports_tree,
                )
                port_lbl.setContentsMargins(4, 0, 4, 0)
                port_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                self.ports_tree.setItemWidget(item, 1, port_lbl)

                # Column 3: inline server dropdown (like language selector)
                srv_combo = QComboBox(self.ports_tree)
                srv_combo.setObjectName("cellCombo")
                srv_combo.setCursor(Qt.CursorShape.PointingHandCursor)
                srv_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                srv_combo.addItem(self.t("empty_slot"), None)
                for pr in profiles:
                    srv_combo.addItem(str(pr.get("name") or ""), pr["id"])
                cur_pid = s.get("profile_id")
                cur_idx = srv_combo.findData(cur_pid)
                srv_combo.setCurrentIndex(cur_idx if cur_idx >= 0 else 0)
                srv_combo.currentIndexChanged.connect(
                    lambda idx, sid=s["id"], sp=s["port"], cb=srv_combo: self._on_port_server_combo(sid, sp, cb, idx)
                )
                self.ports_tree.setItemWidget(item, 3, srv_combo)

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
            ports_list = self.snapshot.get("ports") or []
            profs_list = self.snapshot.get("profiles") or []
            is_running = bool(st.get("running"))
            active_cnt = sum(1 for s in ports_list if is_running and s.get("enabled") and s.get("profile_id"))

            self.btn_start.setEnabled(not is_running)
            self.btn_stop.setEnabled(is_running)

            if is_running:
                self.lbl_engine_badge.setText(self.t("status_running", engine=st.get("engine_kind") or "core").upper())
                if self.lbl_engine_badge.objectName() != "statusBadgeOn":
                    self.lbl_engine_badge.setObjectName("statusBadgeOn")
                    self.lbl_engine_badge.style().unpolish(self.lbl_engine_badge)
                    self.lbl_engine_badge.style().polish(self.lbl_engine_badge)
            else:
                self.lbl_engine_badge.setText(self.t("status_stopped").upper())
                if self.lbl_engine_badge.objectName() != "statusBadgeOff":
                    self.lbl_engine_badge.setObjectName("statusBadgeOff")
                    self.lbl_engine_badge.style().unpolish(self.lbl_engine_badge)
                    self.lbl_engine_badge.style().polish(self.lbl_engine_badge)

            global_lan = bool((self.snapshot.get("settings") or {}).get("allow_lan", False))
            any_lan = global_lan or any(bool(s.get("allow_lan")) for s in ports_list)
            lan_txt = f"{self.t('lan_badge_on')}: {get_local_lan_ip() or '0.0.0.0'}" if any_lan else self.t("lan_badge_local")
            self.lbl_app_subtitle.setText(
                f"{self.t('sb_bar_core', core=eng_name)}  ·  "
                f"{self.t('sb_bar_ports', active=active_cnt, total=len(ports_list))}  ·  "
                f"{self.t('sb_bar_profs', count=len(profs_list))}  ·  {lan_txt}"
            )

            self.render_filter_chips()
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

        def _on_port_server_combo(self, slot_id: str, port_num: Any, combo: QComboBox, idx: int) -> None:
            pid = combo.itemData(idx)
            if pid:
                store.update_port(slot_id, profile_id=pid, enabled=True)
                self.set_status(self.t("msg_assigned", srv=combo.itemText(idx), port=port_num))
            else:
                store.update_port(slot_id, profile_id=None)
            self.run_bg(ctrl.restart_engine_if_running)
            self.refresh_ui()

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
            if self.main_stack.currentIndex() == 1:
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
                self.btn_update.setText(f"↑ {self.t('upd_pill', ver=ver)}")
                if self.btn_update.objectName() != "btnUpdateAvail":
                    self.btn_update.setObjectName("btnUpdateAvail")
                    self.btn_update.style().unpolish(self.btn_update)
                    self.btn_update.style().polish(self.btn_update)
            else:
                self.btn_update.setText(f"↑ {self.t('menu_check_updates')}")
                if self.btn_update.objectName() != "":
                    self.btn_update.setObjectName("")
                    self.btn_update.style().unpolish(self.btn_update)
                    self.btn_update.style().polish(self.btn_update)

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
            dlg.resize(450, 165)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(16, 14, 16, 14)
            lay.setSpacing(10)

            info_grid = QGridLayout()
            info_grid.setHorizontalSpacing(12)
            info_grid.setVerticalSpacing(6)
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
            changelog_box.setVisible(False)
            lay.addWidget(changelog_box, 1)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(6)
            btn_check = QPushButton(self.t("upd_btn_check"), dlg)
            btn_dl = QPushButton(self.t("upd_btn_download"), dlg)
            btn_dl.setObjectName("btnPrimary")
            btn_apply = QPushButton(self.t("upd_btn_apply"), dlg)
            btn_apply.setObjectName("btnStart")
            btn_credits = QPushButton("Credits", dlg)
            btn_credits.setCheckable(True)
            btn_gh = QPushButton("GitHub", dlg)
            btn_close = QPushButton(self.t("upd_btn_later"), dlg)

            btn_dl.hide()
            btn_apply.hide()

            btn_row.addWidget(btn_check)
            btn_row.addWidget(btn_dl)
            btn_row.addWidget(btn_apply)
            btn_row.addStretch(1)
            btn_row.addWidget(btn_credits)
            btn_row.addWidget(btn_gh)
            btn_row.addWidget(btn_close)
            lay.addLayout(btn_row)

            def toggle_credits(checked: bool) -> None:
                changelog_box.setVisible(checked)
                if checked:
                    dlg.resize(500, 360)
                else:
                    dlg.resize(450, 165)

            btn_credits.toggled.connect(toggle_credits)

            state_ref: dict[str, Any] = {"info": self.update_info}

            def render_info(info: dict[str, Any] | None) -> None:
                state_ref["info"] = info
                if not info:
                    status_lbl.setText(self.t("upd_checking"))
                    return
                st_kind = info.get("status")
                v_lat.setText(str(info.get("tag_name") or info.get("latest_version") or "—"))
                if st_kind == "up_to_date":
                    status_lbl.setText(self.t("upd_up_to_date", ver=LITE_BUILD_TAG))
                elif st_kind == "update_available":
                    status_lbl.setText(self.t("upd_available", ver=str(info.get("tag_name") or info.get("latest_version") or "")))
                else:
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
                        app_dir=get_app_install_dir(),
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
                    app_dir=get_app_install_dir(),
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
