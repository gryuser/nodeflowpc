from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

from app.cloud_sync import (
    CloudSyncError,
    DEFAULT_GITHUB_CLIENT_ID,
    GitHubGistProvider,
    SyncAuthError,
    SyncConflictError,
    SyncEncryptionError,
    poll_github_device_flow,
    start_github_device_flow,
)
from app.firewall import open_lan_port_in_firewall
from app.lite_i18n import LANGUAGES, tr
from app.lite_icons import build_qt_icons
from app.lite_qr import encode_qr_matrix
from app.monitor import PortRouterController
from app.parsers import parse_subscription_content
from app.paths import (
    get_app_home_dir,
    get_app_install_dir,
    get_data_dir,
    get_plugins_dir,
    get_runtime_dir,
    get_singbox_bin,
    get_state_path,
    get_xray_bin,
)
from app.plugins import (
    PluginManager,
    format_module_log,
    localize_text,
    read_json_file,
    resolve_config_path,
    update_json_file,
)
from app.singbox import SingBoxManager
from app.state import StateStore, get_local_lan_ip
from app.updater import apply_staged_update, check_github_release, stage_update_from_zip
from app.version import APP_VERSION, DEFAULT_UPDATE_REPO

LITE_MUTEX_PREFIX = "Local\\NodeFlowPCLiteMutex"
ERROR_ALREADY_EXISTS = 183


def run_lite_smoke_test(report_path: str | None = None) -> int:
    store = StateStore(autostart_lite=True)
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


def _lite_trigger_path() -> Path:
    return get_runtime_dir() / "nodeflowpc_lite_show.trigger"


def _signal_existing_lite() -> None:
    """Ask the already-running Lite instance to show its window."""
    try:
        trigger = _lite_trigger_path()
        trigger.parent.mkdir(parents=True, exist_ok=True)
        trigger.write_text(secrets.token_hex(8), encoding="utf-8")
    except Exception:
        pass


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
QPushButton#verBadge {
    background-color: #eaeef2;
    color: #57606a;
    border: 1px solid #d0d7de;
    border-radius: 5px;
    padding: 2px 8px;
    font-family: monospace;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#verBadge:hover {
    background-color: #dfe5eb;
    color: #1f2328;
    border-color: #afb8c1;
}
QLabel#statusBadgeOn {
    background-color: #e3f5ec;
    color: #186a42;
    border: 1px solid #9cd4b5;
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
QPushButton#logTitleBtn {
    background: transparent;
    color: #57606a;
    border: 1px solid #d0d7de;
    border-radius: 5px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QPushButton#logTitleBtn:hover {
    color: #0969da;
    border-color: #9ec5f0;
    background-color: #f3f8fe;
}
QPushButton#logIconBtn {
    background-color: #f6f8fa;
    border: 1px solid #d8dee4;
    border-radius: 6px;
    padding: 0;
}
QPushButton#logIconBtn:hover {
    background-color: #eaeef2;
    border-color: #afb8c1;
}
QPushButton#logOverlayTitle {
    background-color: rgba(255, 255, 255, 232);
    color: #1f2328;
    border: 1px solid #c5cdd6;
    border-radius: 5px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QPushButton#logOverlayTitle:hover {
    color: #0969da;
    border-color: #8bb9ee;
    background-color: rgba(243, 248, 254, 245);
}
QPushButton#logOverlayIcon {
    background-color: rgba(255, 255, 255, 232);
    border: 1px solid #c5cdd6;
    border-radius: 5px;
    padding: 0;
}
QPushButton#logOverlayIcon:hover {
    background-color: rgba(234, 238, 242, 245);
    border-color: #9aa5b1;
}
QFrame#logCard {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 5px;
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
QPushButton#btnUpdateIdle, QPushButton#btnUpdateIdle:disabled {
    background-color: transparent;
    border: none;
    border-radius: 15px;
    padding: 0;
}
QPushButton#btnUpdateAvail {
    background-color: transparent;
    border: none;
    border-radius: 15px;
    padding: 0;
}
QPushButton#btnUpdateAvail:hover {
    background-color: #edf4fc;
}
QPushButton#tabBtn, QPushButton#tabBtnPlus {
    background-color: #f6f8fa;
    color: #57606a;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 15px;
    font-weight: 700;
}
QPushButton#tabBtnPlus {
    padding: 8px 44px 8px 18px;
}
QPushButton#tabBtn:hover, QPushButton#tabBtnPlus:hover {
    color: #1f2328;
    background-color: #eaeef2;
    border-color: #afb8c1;
}
QPushButton#tabBtn:checked, QPushButton#tabBtnPlus:checked {
    background-color: #e6f0fc;
    color: #14539a;
    border: 1.5px solid #7aaee6;
}
QPushButton#tabPlusBtn {
    background-color: rgba(87, 96, 106, 0.08);
    border: 1px solid rgba(87, 96, 106, 0.16);
    border-radius: 6px;
    color: #424a53;
    font-size: 16px;
    font-weight: 600;
    padding: 0 0 1px 0;
}
QPushButton#tabPlusBtn:hover {
    background-color: rgba(9, 105, 218, 0.14);
    border-color: rgba(9, 105, 218, 0.35);
    color: #0969da;
}
QPushButton#hdrActBtn, QPushButton#hdrActPlay, QPushButton#hdrActStop {
    background-color: #f6f8fa;
    border: 1px solid #d8dee4;
    border-radius: 7px;
    padding: 0;
}
QPushButton#hdrActBtn:hover {
    background-color: #eaeef2;
    border-color: #afb8c1;
}
QPushButton#hdrActPlay {
    background-color: #eef8f2;
    border-color: #b7dfc8;
}
QPushButton#hdrActPlay:hover {
    background-color: #dff2e7;
    border-color: #8fd4b0;
}
QPushButton#hdrActStop {
    background-color: #fbf2f3;
    border-color: #e6c6ca;
}
QPushButton#hdrActStop:hover {
    background-color: #f6e4e6;
    border-color: #d9a4aa;
}
QPushButton#hdrActPlay:disabled, QPushButton#hdrActStop:disabled {
    background-color: #f6f8fa;
    border-color: #e6ebf0;
    opacity: 0.45;
}
QFrame#settingsGroup {
    background-color: #f8fafc;
    border: 1px solid #d8dee4;
    border-radius: 10px;
}
QFrame#settingsSep {
    background-color: #e6ebf0;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QFrame#settingsSidebar {
    background-color: #f4f6f9;
    border: none;
    border-right: 1px solid #e2e8f0;
    border-top-left-radius: 11px;
    border-bottom-left-radius: 11px;
}
QLabel#settingsNavSection {
    color: #6e7781;
    font-size: 10px;
    font-weight: 700;
    padding: 4px 8px 2px 8px;
}
QPushButton#settingsNavBtn {
    background-color: transparent;
    color: #334155;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 10px;
    text-align: left;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#settingsNavBtn:hover {
    background-color: #e8eef5;
    color: #0f172a;
}
QPushButton#settingsNavBtn:checked {
    background-color: #e3f0fd;
    border-color: #79b8ff;
    color: #0969da;
    font-weight: 600;
}
QPushButton#settingsAccountBtn {
    background-color: transparent;
    color: #334155;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 8px;
    text-align: left;
    font-size: 11.5px;
    font-weight: 600;
}
QPushButton#settingsAccountBtn:hover {
    background-color: #e8eef5;
    color: #0f172a;
}
QPushButton#settingsAccountBtn:checked {
    background-color: #e3f0fd;
    border-color: #79b8ff;
    color: #0969da;
}
QLabel#settingsPageTitle {
    color: #0f172a;
    font-size: 15px;
    font-weight: 700;
}
QLabel#settingsPageDesc {
    color: #57606a;
    font-size: 11.5px;
}
QFrame#appSidebar {
    background-color: #f4f6f9;
    border-right: 1px solid #d8dee4;
}
QPushButton#appNavBtn, QPushButton#appNavBtnPlus {
    background-color: transparent;
    color: #334155;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 7px 10px;
    text-align: left;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton#appNavBtnPlus {
    padding: 7px 34px 7px 10px;
}
QPushButton#appNavBtn:hover, QPushButton#appNavBtnPlus:hover {
    background-color: #e8eef5;
    color: #0f172a;
}
QPushButton#appNavBtn:checked, QPushButton#appNavBtnPlus:checked {
    background-color: #e3f0fd;
    border-color: #79b8ff;
    color: #0969da;
    font-weight: 600;
}
QPushButton#appNavPlusBtn {
    background-color: transparent;
    border: 1px solid #2da44e;
    border-radius: 5px;
    padding: 0;
}
QPushButton#appNavPlusBtn:hover {
    background-color: rgba(45, 164, 78, 0.14);
    border-color: #1a7f37;
}
QLabel#activeSectionLbl {
    color: #0f172a;
    font-size: 15px;
    font-weight: 700;
}
QFrame#settingsModal {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 12px;
}
QPushButton#settingsCloseBtn {
    background-color: transparent;
    color: #64748b;
    border: 1px solid transparent;
    border-radius: 6px;
    font-size: 14px;
    font-weight: 600;
    padding: 0;
}
QPushButton#settingsCloseBtn:hover {
    background-color: #f1f5f9;
    color: #0f172a;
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
    background-color: #e3f0fd;
    color: #14539a;
    border-color: #9ec5f0;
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
    border: none;
    border-radius: 4px;
    padding: 3px 5px;
}
QPlainTextEdit {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 4px;
}
QScrollBar:vertical, QScrollBar:horizontal {
    background: transparent;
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
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
QPushButton#cellQrBtn {
    background-color: #e3f0fd;
    color: #14539a;
    border: 1px solid #9ec5f0;
    border-radius: 5px;
    padding: 0 5px;
    font-size: 10px;
    font-weight: 700;
}
QPushButton#cellQrBtn:hover {
    background-color: #d0e5fb;
    border-color: #7ab1ec;
}
QPushButton#cellServerBtn {
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 0 6px;
}
QPushButton#cellServerBtn:hover {
    background: transparent;
}
QLabel#cellArrowLbl {
    color: #57606a;
    font-size: 11px;
}
QLabel#saveOkLbl {
    color: #186a42;
    font-weight: 600;
}
QLabel#hintLbl {
    color: #57606a;
    font-size: 11px;
}
QLabel#qrCard {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 12px;
    padding: 8px;
}
QLabel#qrLinkBox {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 8px 10px;
    font-family: monospace;
    font-size: 11px;
}
QMenu {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    padding: 4px;
    menu-scrollable: 1;
}
QMenu::item {
    padding: 5px 24px 5px 10px;
    border-radius: 5px;
    background: transparent;
}
QMenu::item:selected {
    background-color: #ddf4ff;
    color: #0969da;
}
QMenu::item:disabled {
    color: #8c959f;
}
QMenu::separator {
    height: 1px;
    background: #e1e6eb;
    margin: 4px 8px;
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
QPushButton#verBadge {
    background-color: #21262d;
    color: #8b949e;
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 2px 8px;
    font-family: monospace;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#verBadge:hover {
    background-color: #30363d;
    color: #e6edf3;
    border-color: #484f58;
}
QLabel#statusBadgeOn {
    background-color: #1a2b22;
    color: #8ab79f;
    border: 1px solid #2c473a;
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
QPushButton#logTitleBtn {
    background: transparent;
    color: #8b949e;
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QPushButton#logTitleBtn:hover {
    color: #58a6ff;
    border-color: #2f5c94;
    background-color: #161f2c;
}
QPushButton#logIconBtn {
    background-color: #1c2128;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 0;
}
QPushButton#logIconBtn:hover {
    background-color: #262c36;
    border-color: #484f58;
}
QPushButton#logOverlayTitle {
    background-color: rgba(22, 27, 34, 232);
    color: #c9d1d9;
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QPushButton#logOverlayTitle:hover {
    color: #58a6ff;
    border-color: #2f5c94;
    background-color: rgba(22, 31, 44, 245);
}
QPushButton#logOverlayIcon {
    background-color: rgba(22, 27, 34, 232);
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 0;
}
QPushButton#logOverlayIcon:hover {
    background-color: rgba(38, 44, 54, 245);
    border-color: #484f58;
}
QFrame#logCard {
    background-color: #05070a;
    border: 1px solid #262c36;
    border-radius: 5px;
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
    background-color: #1a2b22;
    color: #8ab79f;
    border: 1px solid #2c473a;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnStart:hover {
    background-color: #20362b;
    border-color: #385a49;
}
QPushButton#btnStart:disabled {
    background-color: #18231d;
    border-color: #213128;
    color: #4d6a5b;
}
QPushButton#btnPrimary {
    background-color: #1a2838;
    color: #93b1d1;
    border: 1px solid #2d445e;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnPrimary:hover {
    background-color: #213247;
    border-color: #3a5878;
}
QPushButton#btnDanger {
    background-color: #2c1e21;
    color: #c59a9e;
    border: 1px solid #4a3237;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnDanger:hover {
    background-color: #37262a;
    border-color: #5c4147;
}
QPushButton#btnDanger:disabled {
    background-color: #1f1819;
    color: #6a5558;
    border-color: #2e2325;
}
QPushButton#btnUpdateIdle, QPushButton#btnUpdateIdle:disabled {
    background-color: transparent;
    border: none;
    border-radius: 15px;
    padding: 0;
}
QPushButton#btnUpdateAvail {
    background-color: transparent;
    border: none;
    border-radius: 15px;
    padding: 0;
}
QPushButton#btnUpdateAvail:hover {
    background-color: #1a2838;
}
QPushButton#tabBtn, QPushButton#tabBtnPlus {
    background-color: #1c2128;
    color: #9aa4b0;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 15px;
    font-weight: 700;
}
QPushButton#tabBtnPlus {
    padding: 8px 44px 8px 18px;
}
QPushButton#tabBtn:hover, QPushButton#tabBtnPlus:hover {
    color: #e6edf3;
    background-color: #242b35;
    border-color: #444c56;
}
QPushButton#tabBtn:checked, QPushButton#tabBtnPlus:checked {
    background-color: #172840;
    color: #79b8ff;
    border: 1.5px solid #2f5c94;
}
QPushButton#tabPlusBtn {
    background-color: rgba(139, 148, 158, 0.12);
    border: 1px solid rgba(139, 148, 158, 0.22);
    border-radius: 6px;
    color: #b1bac4;
    font-size: 16px;
    font-weight: 600;
    padding: 0 0 1px 0;
}
QPushButton#tabPlusBtn:hover {
    background-color: rgba(121, 184, 255, 0.20);
    border-color: rgba(121, 184, 255, 0.45);
    color: #79b8ff;
}
QPushButton#hdrActBtn, QPushButton#hdrActPlay, QPushButton#hdrActStop {
    background-color: #1c2128;
    border: 1px solid #30363d;
    border-radius: 7px;
    padding: 0;
}
QPushButton#hdrActBtn:hover {
    background-color: #262c36;
    border-color: #484f58;
}
QPushButton#hdrActPlay {
    background-color: #18271f;
    border-color: #2a4536;
}
QPushButton#hdrActPlay:hover {
    background-color: #1f3328;
    border-color: #385c48;
}
QPushButton#hdrActStop {
    background-color: #281b1e;
    border-color: #472e33;
}
QPushButton#hdrActStop:hover {
    background-color: #332226;
    border-color: #5c3c43;
}
QPushButton#hdrActPlay:disabled, QPushButton#hdrActStop:disabled {
    background-color: #161b22;
    border-color: #22272f;
}
QFrame#settingsGroup {
    background-color: #131820;
    border: 1px solid #262c36;
    border-radius: 10px;
}
QFrame#settingsSep {
    background-color: #21262d;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QFrame#settingsSidebar {
    background-color: #10151c;
    border: none;
    border-right: 1px solid #222832;
    border-top-left-radius: 11px;
    border-bottom-left-radius: 11px;
}
QLabel#settingsNavSection {
    color: #7d8590;
    font-size: 10px;
    font-weight: 700;
    padding: 4px 8px 2px 8px;
}
QPushButton#settingsNavBtn {
    background-color: transparent;
    color: #9aa4b2;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 10px;
    text-align: left;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#settingsNavBtn:hover {
    background-color: #1a212c;
    color: #e6edf3;
}
QPushButton#settingsNavBtn:checked {
    background-color: #1c2838;
    border-color: #385980;
    color: #e6edf3;
    font-weight: 600;
}
QPushButton#settingsAccountBtn {
    background-color: transparent;
    color: #c9d1d9;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 8px;
    text-align: left;
    font-size: 11.5px;
    font-weight: 600;
}
QPushButton#settingsAccountBtn:hover {
    background-color: #1a212c;
    color: #ffffff;
}
QPushButton#settingsAccountBtn:checked {
    background-color: #1c2838;
    border-color: #385980;
    color: #e6edf3;
}
QLabel#settingsPageTitle {
    color: #e6edf3;
    font-size: 15px;
    font-weight: 700;
}
QLabel#settingsPageDesc {
    color: #8b949e;
    font-size: 11.5px;
}
QFrame#appSidebar {
    background-color: #0f131a;
    border-right: 1px solid #222832;
}
QPushButton#appNavBtn, QPushButton#appNavBtnPlus {
    background-color: transparent;
    color: #9aa4b2;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 7px 10px;
    text-align: left;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton#appNavBtnPlus {
    padding: 7px 34px 7px 10px;
}
QPushButton#appNavBtn:hover, QPushButton#appNavBtnPlus:hover {
    background-color: #181f2a;
    color: #e6edf3;
}
QPushButton#appNavBtn:checked, QPushButton#appNavBtnPlus:checked {
    background-color: #1c2838;
    border-color: #385980;
    color: #e6edf3;
    font-weight: 600;
}
QPushButton#appNavPlusBtn {
    background-color: transparent;
    border: 1px solid #2ea043;
    border-radius: 5px;
    padding: 0;
}
QPushButton#appNavPlusBtn:hover {
    background-color: rgba(46, 160, 67, 0.18);
    border-color: #3fb950;
}
QLabel#activeSectionLbl {
    color: #e6edf3;
    font-size: 15px;
    font-weight: 700;
}
QFrame#settingsModal {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 12px;
}
QPushButton#settingsCloseBtn {
    background-color: transparent;
    color: #8b949e;
    border: 1px solid transparent;
    border-radius: 6px;
    font-size: 14px;
    font-weight: 600;
    padding: 0;
}
QPushButton#settingsCloseBtn:hover {
    background-color: #21262d;
    color: #e6edf3;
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
    background-color: #162b47;
    color: #79b8ff;
    border-color: #274c7d;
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
    border: none;
    border-radius: 4px;
    padding: 3px 5px;
}
QPlainTextEdit {
    background-color: #0d1117;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 4px;
}
QScrollBar:vertical, QScrollBar:horizontal {
    background: transparent;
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
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
QPushButton#cellQrBtn {
    background-color: #1a2838;
    color: #93b1d1;
    border: 1px solid #2d445e;
    border-radius: 5px;
    padding: 0 5px;
    font-size: 10px;
    font-weight: 700;
}
QPushButton#cellQrBtn:hover {
    background-color: #213247;
    border-color: #3a5878;
}
QPushButton#cellServerBtn {
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 0 6px;
}
QPushButton#cellServerBtn:hover {
    background: transparent;
}
QLabel#cellArrowLbl {
    color: #8b949e;
    font-size: 11px;
}
QLabel#saveOkLbl {
    color: #8ab79f;
    font-weight: 600;
}
QLabel#hintLbl {
    color: #8b949e;
    font-size: 11px;
}
QLabel#qrCard {
    background-color: #ffffff;
    border: 1px solid #30363d;
    border-radius: 12px;
    padding: 8px;
}
QLabel#qrLinkBox {
    background-color: #161b22;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 8px 10px;
    font-family: monospace;
    font-size: 11px;
}
QMenu {
    background-color: #161b22;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 4px;
    menu-scrollable: 1;
}
QMenu::item {
    padding: 5px 24px 5px 10px;
    border-radius: 5px;
    background: transparent;
}
QMenu::item:selected {
    background-color: #1b365d;
    color: #f0f6fc;
}
QMenu::item:disabled {
    color: #484f58;
}
QMenu::separator {
    height: 1px;
    background: #262c36;
    margin: 4px 8px;
}
"""


def run_gui(start_minimized: bool = False) -> int:
    from PySide6.QtCore import (
        QEasingCurve,
        QEvent,
        QObject,
        QPoint,
        QPointF,
        QPropertyAnimation,
        QRect,
        QSize,
        Qt,
        QTimer,
        QUrl,
        Signal,
    )
    from PySide6.QtGui import (
        QAction,
        QActionGroup,
        QColor,
        QDesktopServices,
        QFont,
        QFontMetrics,
        QIcon,
        QImage,
        QKeySequence,
        QPainter,
        QPalette,
        QPen,
        QPixmap,
        QShortcut,
        QTextCharFormat,
        QTextCursor,
    )
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractItemView,
        QApplication,
        QButtonGroup,
        QCheckBox,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QFrame,
        QGraphicsOpacityEffect,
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
        QProxyStyle,
        QPushButton,
        QRadioButton,
        QScrollArea,
        QScrollBar,
        QSizePolicy,
        QStyle,
        QStyledItemDelegate,
        QStyleOptionSlider,
        QStyleOptionViewItem,
        QSplitter,
        QSplitterHandle,
        QStackedWidget,
        QStyleFactory,
        QSystemTrayIcon,
        QToolButton,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    app = QApplication(sys.argv)
    app.setApplicationName("NodeFlowPC")
    app.setApplicationVersion(APP_VERSION)
    available_styles = QStyleFactory.keys()
    if sys.platform == "darwin":
        class NativeMacStyle(QProxyStyle):
            """Force QComboBox to use the real Cocoa NSMenu popup on macOS."""

            def styleHint(self, hint, option=None, widget=None, returnData=None):  # noqa: N802
                if hint == QStyle.StyleHint.SH_ComboBox_UseNativePopup:
                    return 1
                return super().styleHint(hint, option, widget, returnData)

        mac_base = None
        for style_name in ("macOS", "macos"):
            if style_name in available_styles:
                mac_base = QStyleFactory.create(style_name)
                if mac_base is not None:
                    break
        if mac_base is not None:
            mac_style = NativeMacStyle(mac_base)
            app._nf_mac_base_style = mac_base  # keep base style alive
            app._nf_mac_style = mac_style
            app.setStyle(mac_style)
        else:
            app.setStyle("Fusion")
    else:
        # Use Fusion on Windows/Linux so full custom QSS & theme toggles switch cleanly without native style flicker
        app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)

    class FadeOverlayButton(QPushButton):
        """Translucent floating button (~90% transparent at rest, ~10% transparent on hover)."""

        def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
            super().__init__(text, parent)
            self._rest_opacity = 0.14
            self._hover_opacity = 0.92
            self._fx = QGraphicsOpacityEffect(self)
            self._fx.setOpacity(self._rest_opacity)
            self.setGraphicsEffect(self._fx)
            self._anim = QPropertyAnimation(self._fx, b"opacity", self)
            self._anim.setDuration(130)
            self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        def _fade_to(self, target: float) -> None:
            self._anim.stop()
            self._anim.setStartValue(self._fx.opacity())
            self._anim.setEndValue(target)
            self._anim.start()

        def enterEvent(self, event) -> None:  # noqa: N802
            self._fade_to(self._hover_opacity)
            super().enterEvent(event)

        def leaveEvent(self, event) -> None:  # noqa: N802
            self._fade_to(self._rest_opacity)
            super().leaveEvent(event)

    class ThinRailScrollBar(QScrollBar):
        """Clean Windows-style scrollbar: thin centered rail ('жёрдочка') with a wider smooth thumb on top."""

        def __init__(self, orientation: Qt.Orientation = Qt.Orientation.Vertical, parent: QWidget | None = None) -> None:
            super().__init__(orientation, parent)
            self.dark_mode = True
            self._hovered = False
            self._pressed = False
            self.setMouseTracking(True)
            if orientation == Qt.Orientation.Vertical:
                self.setFixedWidth(12)
            else:
                self.setFixedHeight(12)

        def enterEvent(self, event) -> None:  # noqa: N802
            self._hovered = True
            self.update()
            super().enterEvent(event)

        def leaveEvent(self, event) -> None:  # noqa: N802
            self._hovered = False
            self.update()
            super().leaveEvent(event)

        def mousePressEvent(self, event) -> None:  # noqa: N802
            self._pressed = True
            self.update()
            super().mousePressEvent(event)

        def mouseReleaseEvent(self, event) -> None:  # noqa: N802
            self._pressed = False
            self.update()
            super().mouseReleaseEvent(event)

        def paintEvent(self, event) -> None:  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)

            r = self.rect()
            if self.orientation() == Qt.Orientation.Vertical:
                rail_w = 2
                rail_x = (r.width() - rail_w) / 2.0
                rail_color = QColor(148, 163, 184, 58) if self.dark_mode else QColor(100, 116, 139, 55)
                p.setBrush(rail_color)
                p.drawRoundedRect(int(round(rail_x)), 4, rail_w, max(4, r.height() - 8), 1.0, 1.0)

                if self.maximum() > self.minimum():
                    opt = QStyleOptionSlider()
                    self.initStyleOption(opt)
                    slider = self.style().subControlRect(
                        QStyle.ComplexControl.CC_ScrollBar,
                        opt,
                        QStyle.SubControl.SC_ScrollBarSlider,
                        self,
                    )
                    thumb_w = 8 if (self._hovered or self._pressed) else 6
                    thumb_x = (r.width() - thumb_w) / 2.0
                    thumb_h = max(26, slider.height())
                    max_y = max(4, r.height() - 4 - thumb_h)
                    thumb_y = max(4, min(slider.y(), max_y))
                    if self.dark_mode:
                        thumb_color = QColor("#8b949e") if self._pressed else (QColor("#6e7681") if self._hovered else QColor("#484f58"))
                    else:
                        thumb_color = QColor("#57606a") if self._pressed else (QColor("#6e7781") if self._hovered else QColor("#9aa5b1"))
                    p.setBrush(thumb_color)
                    p.drawRoundedRect(int(round(thumb_x)), thumb_y, thumb_w, thumb_h, thumb_w / 2.0, thumb_w / 2.0)
            p.end()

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

    store = StateStore(autostart_lite=True)
    # Lite manages LAN access per port only. Clear legacy global Allow LAN so
    # earlier versions' checkbox does not force ports to listen on 0.0.0.0.
    if bool(store.get_settings().get("allow_lan", False)):
        try:
            store.update_settings({"allow_lan": False})
        except Exception:
            pass
    engine = SingBoxManager()
    ctrl = PortRouterController(store, engine)
    plugin_mgr = PluginManager()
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

    def _paint_toggle_switch(
        p: QPainter,
        x0: int,
        y0: int,
        w: int,
        h: int,
        *,
        checked: bool,
        enabled: bool,
        frozen: bool,
        hovered: bool,
        dark_mode: bool,
    ) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not enabled and not frozen:
            p.setOpacity(0.42)
        elif frozen:
            p.setOpacity(0.85)
        p.translate(x0, y0)
        is_mac = sys.platform == "darwin"
        if is_mac:
            rect = QRect(1, 1, w - 2, h - 2)
            r = rect.height() / 2.0
            if checked and frozen:
                track = QColor("#3d444e" if hovered else "#363c45") if dark_mode else QColor("#bfc7d0" if hovered else "#c9d0d8")
                border = QColor("#4d5562") if dark_mode else QColor("#b3bcc6")
            elif checked:
                track = QColor("#296846" if hovered else "#23593d") if dark_mode else QColor("#7bc79e" if hovered else "#8fd4b0")
                border = QColor("#36855a") if dark_mode else QColor("#6eb992")
            else:
                track = QColor("#434b57" if hovered else "#363d47") if dark_mode else QColor("#c5cdd6" if hovered else "#d0d7de")
                border = QColor("#4d5562") if dark_mode else QColor("#bcc5cf")
            p.setPen(border)
            p.setBrush(track)
            p.drawRoundedRect(rect, r, r)

            tw, th = 18, 14
            tx = (w - tw - 3) if checked else 3
            ty = (h - th) // 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#f0f6fc") if dark_mode else QColor("#ffffff"))
            p.drawRoundedRect(QRect(tx, ty, tw, th), th / 2.0, th / 2.0)
        else:
            rect = QRect(1, 2, w - 2, h - 4)
            r = rect.height() / 2.0
            if checked and frozen:
                track = QColor("#3d444e" if hovered else "#363c45") if dark_mode else QColor("#bfc7d0" if hovered else "#c9d0d8")
                border = QColor("#4d5562") if dark_mode else QColor("#b3bcc6")
                thumb = QColor("#9aa4b0") if dark_mode else QColor("#f6f8fa")
            elif checked:
                track = QColor("#296846" if hovered else "#23593d") if dark_mode else QColor("#7bc79e" if hovered else "#8fd4b0")
                border = QColor("#36855a") if dark_mode else QColor("#6eb992")
                thumb = QColor("#f0f6fc") if dark_mode else QColor("#ffffff")
            else:
                track = QColor("#1c222b" if hovered else "#0d1117") if dark_mode else QColor("#eaeef2" if hovered else "#f6f8fa")
                border = QColor("#8b949e" if hovered else "#6e7681") if dark_mode else QColor("#6e7681" if hovered else "#8c959f")
                thumb = QColor("#c9d1d9" if hovered else "#8b949e") if dark_mode else QColor("#424a53" if hovered else "#57606a")
            p.setPen(border)
            p.setBrush(track)
            p.drawRoundedRect(rect, r, r)

            d = 10
            tx = (w - d - 4) if checked else 4
            ty = (h - d) // 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(thumb)
            p.drawEllipse(tx, ty, d, d)
        p.restore()

    class PortToggleSwitch(QAbstractButton):
        """OS-native toggle switch (macOS pill / Windows 11 track) in muted Start-Core green."""

        def __init__(
            self,
            checked: bool = False,
            *,
            dark_mode: bool = False,
            parent: QWidget | None = None,
        ) -> None:
            super().__init__(parent)
            self.dark_mode = dark_mode
            self.frozen = False
            self.setCheckable(True)
            self.setChecked(checked)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setFixedSize(36, 20)

        def sizeHint(self) -> QSize:
            return QSize(36, 20)

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            _paint_toggle_switch(
                p,
                0,
                0,
                self.width(),
                self.height(),
                checked=self.isChecked(),
                enabled=self.isEnabled(),
                frozen=self.frozen,
                hovered=self.underMouse() and self.isEnabled(),
                dark_mode=self.dark_mode,
            )
            p.end()

    class SettingsOverlay(QWidget):
        """Translucent modal backdrop hosting the Antigravity-style Settings panel on top of the main window."""

        def __init__(self, parent: QWidget | None = None, *, dark_mode: bool = True) -> None:
            super().__init__(parent)
            self.dark_mode = dark_mode
            self.modal_card: QWidget | None = None
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
            self.hide()

        def paintEvent(self, event: Any) -> None:  # noqa: N802
            p = QPainter(self)
            color = QColor(4, 7, 12, 168) if self.dark_mode else QColor(15, 23, 42, 95)
            p.fillRect(self.rect(), color)
            p.end()

        def mousePressEvent(self, event: Any) -> None:  # noqa: N802
            if self.modal_card is not None:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                if not self.modal_card.geometry().contains(pos):
                    self.hide()
                    event.accept()
                    return
            super().mousePressEvent(event)

    class StatusDot(QWidget):
        """Dual privacy-indicator dots that always show two colors side by side."""

        GREEN = "#34c759"
        YELLOW = "#ffcc00"
        RED = "#ff453a"
        COLORS = {
            "ok": (GREEN, GREEN),
            "ok_warn": (GREEN, YELLOW),
            "idle": (YELLOW, YELLOW),
            "warn_err": (YELLOW, RED),
            "err": (RED, RED),
        }

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self._state = "err"
            self._phase = 0.0
            self.setFixedSize(27, 12)
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(85)

        def set_state(self, state: str) -> None:
            if state != self._state:
                self._state = state
                self.update()

        def _tick(self) -> None:
            if not self.isVisible():
                return
            self._phase = (self._phase + 0.085 / 2.8) % 1.0
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            c1_hex, c2_hex = self.COLORS.get(self._state, ("#8b949e", "#8b949e"))
            for idx, (x0, col_hex) in enumerate(((0, c1_hex), (15, c2_hex))):
                phase = (self._phase - idx * 0.12) % 1.0
                breath = 0.5 + 0.5 * math.cos(2.0 * math.pi * phase)
                alpha = 0.62 + 0.38 * breath
                base = QColor(col_hex)
                glow = QColor(base)
                glow.setAlphaF(0.20 * alpha)
                p.setBrush(glow)
                p.drawEllipse(x0, 0, 12, 12)
                core = QColor(base)
                core.setAlphaF(alpha)
                p.setBrush(core)
                p.drawEllipse(x0 + 3, 3, 6, 6)
            p.end()

    class ThemedSplitterHandle(QSplitterHandle):
        def __init__(self, orientation: Any, parent: Any) -> None:
            super().__init__(orientation, parent)
            self.setCursor(Qt.CursorShape.SplitVCursor)

        def enterEvent(self, event: Any) -> None:
            self.update()
            super().enterEvent(event)

        def leaveEvent(self, event: Any) -> None:
            self.update()
            super().leaveEvent(event)

        def paintEvent(self, _event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            dark = bool(getattr(self.parent(), "dark_mode", False))
            hovered = self.underMouse()
            w, h = self.width(), self.height()
            line_col = QColor("#262c36" if dark else "#e1e6eb")
            pill_col = QColor(
                ("#58a6ff" if hovered else "#484f58") if dark
                else ("#0969da" if hovered else "#afb8c1")
            )
            painter.fillRect(0, max(0, h // 2), w, 1, line_col)
            pill_w, pill_h = 46, 4
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pill_col)
            painter.drawRoundedRect((w - pill_w) // 2, (h - pill_h) // 2, pill_w, pill_h, 2, 2)
            painter.end()

    class ThemedSplitter(QSplitter):
        def __init__(self, orientation: Any, parent: Any = None) -> None:
            super().__init__(orientation, parent)
            self.dark_mode = False

        def createHandle(self) -> QSplitterHandle:
            return ThemedSplitterHandle(self.orientation(), self)

    class MacStyleComboBox(QComboBox):
        """macOS-looking popup button: gray rounded, muted chevrons, no blue highlight."""

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self._hover = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        def enterEvent(self, event: Any) -> None:
            self._hover = True
            self.update()
            super().enterEvent(event)

        def leaveEvent(self, event: Any) -> None:
            self._hover = False
            self.update()
            super().leaveEvent(event)

        def sizeHint(self) -> QSize:
            sz = super().sizeHint()
            sz.setHeight(max(sz.height(), 28))
            sz.setWidth(max(sz.width(), 112) + 16)
            return sz

        def paintEvent(self, _event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
            if dark:
                bg = QColor("#48484a" if self._hover else "#3a3a3c")
                border = QColor("#636366" if self._hover else "#48484a")
                fg = QColor("#f5f5f7")
                arrow = QColor("#aeaeb2")
            else:
                bg = QColor("#e5e5ea" if self._hover else "#f2f2f7")
                border = QColor("#aeaeb2" if self._hover else "#c7c7cc")
                fg = QColor("#1c1c1e")
                arrow = QColor("#6e6e73")
            rect = self.rect().adjusted(0.5, 0.5, -0.5, -0.5)
            painter.setPen(QPen(border, 1))
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 7, 7)

            painter.setPen(fg)
            painter.setFont(self.font())
            text_rect = self.rect().adjusted(10, 0, -28, 0)
            txt = painter.fontMetrics().elidedText(
                self.currentText(), Qt.TextElideMode.ElideRight, max(0, text_rect.width())
            )
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                txt,
            )

            cx = self.width() - 15.0
            cy = self.height() / 2.0
            pen = QPen(arrow, 1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for sign in (-1, 1):
                base_y = cy + sign * 1.4
                tip_y = cy + sign * 5.0
                painter.drawLine(QPointF(cx - 4.0, base_y), QPointF(cx, tip_y))
                painter.drawLine(QPointF(cx, tip_y), QPointF(cx + 4.0, base_y))
            painter.end()

    LiteComboBox = MacStyleComboBox if sys.platform == "darwin" else QComboBox

    class NumericTreeItem(QTreeWidgetItem):
        """Tree item supporting numeric sorting via Qt.UserRole."""

        def __lt__(self, other: QTreeWidgetItem) -> bool:
            col = self.treeWidget().sortColumn() if self.treeWidget() else 0
            a = self.data(col, Qt.ItemDataRole.UserRole)
            b = other.data(col, Qt.ItemDataRole.UserRole)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                return a < b
            return self.text(col).lower() < other.text(col).lower()

    PORT_META_ROLE = Qt.ItemDataRole.UserRole + 2

    def _compute_port_qr_rect(cell_rect: QRect, meta: dict[str, Any], base_font: QFont) -> QRect | None:
        if not meta or not meta.get("is_lan"):
            return None
        host_txt = f"{meta['host']} : "
        port_txt = str(meta["port"])
        lan_txt = " [LAN 🔒]" if meta.get("lan_locked") else " [LAN]"

        fm_norm = QFontMetrics(base_font)
        bold_font = QFont(base_font)
        bold_font.setBold(True)
        fm_bold = QFontMetrics(bold_font)
        badge_font = QFont(base_font)
        badge_font.setPixelSize(10)
        badge_font.setWeight(QFont.Weight.DemiBold)
        fm_badge = QFontMetrics(badge_font)

        x = cell_rect.left() + 6
        x += fm_norm.horizontalAdvance(host_txt)
        x += fm_bold.horizontalAdvance(port_txt)
        x += fm_badge.horizontalAdvance(lan_txt) + 6
        btn_w = max(26, fm_badge.horizontalAdvance("QR") + 12)
        btn_h = 19
        by = cell_rect.top() + (cell_rect.height() - btn_h) // 2
        if x + btn_w > cell_rect.right() - 2:
            x = max(cell_rect.left() + 4, cell_rect.right() - btn_w - 4)
        return QRect(x, by, btn_w, btn_h)

    class PortsItemDelegate(QStyledItemDelegate):
        """Zero-widget high-speed delegate for Ports table (switch, host:port+QR, server picker)."""

        def __init__(self, tree: Any) -> None:
            super().__init__(tree)
            self._tree = tree

        def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Any) -> None:
            col = index.column()
            if col not in (0, 1, 3):
                super().paint(painter, option, index)
                return

            idx0 = index.siblingAtColumn(0)
            meta = idx0.data(PORT_META_ROLE)
            if not isinstance(meta, dict):
                super().paint(painter, option, index)
                return

            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            opt.text = ""
            widget = opt.widget
            style = widget.style() if widget is not None else QApplication.style()
            style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, opt, painter, widget)

            dark = bool(getattr(self._tree, "dark_mode", True))
            sid = meta.get("id")
            is_hover_cell = (
                getattr(self._tree, "_hover_sid", None) == sid
                and getattr(self._tree, "_hover_col", -1) == col
            )
            rect = opt.rect

            if col == 0:
                sw_w, sw_h = 36, 20
                sx = rect.left() + (rect.width() - sw_w) // 2
                sy = rect.top() + (rect.height() - sw_h) // 2
                enabled = bool(meta.get("has_prof")) and bool(meta.get("engine_running"))
                _paint_toggle_switch(
                    painter,
                    sx,
                    sy,
                    sw_w,
                    sw_h,
                    checked=bool(meta.get("is_on")),
                    enabled=enabled,
                    frozen=not bool(meta.get("engine_running")),
                    hovered=is_hover_cell and enabled,
                    dark_mode=dark,
                )
                return

            if col == 1:
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setClipRect(rect.adjusted(2, 0, -2, 0))
                host_color = QColor("#8b949e" if dark else "#6e7681")
                port_color = QColor("#f0f6fc" if dark else "#1f2328")

                base_font = opt.font
                fm_norm = QFontMetrics(base_font)
                bold_font = QFont(base_font)
                bold_font.setBold(True)
                fm_bold = QFontMetrics(bold_font)

                x = rect.left() + 6
                host_txt = f"{meta['host']} : "
                painter.setFont(base_font)
                painter.setPen(host_color)
                w_host = fm_norm.horizontalAdvance(host_txt)
                painter.drawText(
                    QRect(x, rect.top(), w_host + 4, rect.height()),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    host_txt,
                )
                x += w_host

                port_txt = str(meta["port"])
                painter.setFont(bold_font)
                painter.setPen(port_color)
                w_port = fm_bold.horizontalAdvance(port_txt)
                painter.drawText(
                    QRect(x, rect.top(), w_port + 4, rect.height()),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    port_txt,
                )
                x += w_port

                if meta.get("is_lan"):
                    badge_font = QFont(base_font)
                    badge_font.setPixelSize(10)
                    badge_font.setWeight(QFont.Weight.DemiBold)
                    fm_badge = QFontMetrics(badge_font)
                    lan_txt = " [LAN 🔒]" if meta.get("lan_locked") else " [LAN]"
                    painter.setFont(badge_font)
                    painter.setPen(QColor("#58a6ff" if dark else "#0969da"))
                    w_lan = fm_badge.horizontalAdvance(lan_txt)
                    painter.drawText(
                        QRect(x, rect.top(), w_lan + 4, rect.height()),
                        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                        lan_txt,
                    )

                    qr_rect = _compute_port_qr_rect(rect, meta, base_font)
                    if qr_rect is not None:
                        qr_hover = is_hover_cell and bool(getattr(self._tree, "_hover_qr", False))
                        if dark:
                            bg = QColor("#2a323d" if qr_hover else "#21262d")
                            bd = QColor("#58a6ff" if qr_hover else "#30363d")
                            fg = QColor("#f0f6fc" if qr_hover else "#c9d1d9")
                        else:
                            bg = QColor("#eaeef2" if qr_hover else "#f6f8fa")
                            bd = QColor("#0969da" if qr_hover else "#d0d7de")
                            fg = QColor("#0969da" if qr_hover else "#24292f")
                        painter.setPen(QPen(bd, 1))
                        painter.setBrush(bg)
                        painter.drawRoundedRect(qr_rect.adjusted(0, 0, -1, -1), 4, 4)
                        painter.setPen(fg)
                        painter.drawText(qr_rect, Qt.AlignmentFlag.AlignCenter, "QR")
                painter.restore()
                return

            if col == 3:
                painter.save()
                if is_hover_cell:
                    painter.fillRect(
                        rect,
                        QColor(255, 255, 255, 16) if dark else QColor(0, 0, 0, 12),
                    )
                fg_brush = index.data(Qt.ItemDataRole.ForegroundRole)
                fg_col = fg_brush.color() if isinstance(fg_brush, QColor) else (
                    fg_brush.color() if hasattr(fg_brush, "color") else QColor("#c9d1d9" if dark else "#1f2328")
                )
                arrow_col = QColor("#8b949e" if dark else "#6e7681")
                text_rect = rect.adjusted(6, 0, -20, 0)
                fm = QFontMetrics(opt.font)
                elided = fm.elidedText(
                    str(meta.get("srv_txt") or ""),
                    Qt.TextElideMode.ElideRight,
                    max(0, text_rect.width()),
                )
                painter.setFont(opt.font)
                painter.setPen(fg_col)
                painter.drawText(
                    text_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    elided,
                )
                painter.setPen(arrow_col)
                painter.drawText(
                    rect.adjusted(0, 0, -6, 0),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                    "▾",
                )
                painter.restore()

    class PortsTreeWidget(QTreeWidget):
        """QTreeWidget with delegate-backed toggle, QR pill, and server picker (no item widgets)."""

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.dark_mode = True
            self._hover_sid: str | None = None
            self._hover_col: int = -1
            self._hover_qr: bool = False
            self._on_toggle_cb: Any = None
            self._on_qr_cb: Any = None
            self._on_pick_srv_cb: Any = None
            self.setMouseTracking(True)
            self.viewport().setMouseTracking(True)
            self.setItemDelegate(PortsItemDelegate(self))

        def _update_hover(self, pos: QPoint | None) -> None:
            new_sid: str | None = None
            new_col = -1
            new_qr = False
            hand = False
            if pos is not None:
                idx = self.indexAt(pos)
                if idx.isValid():
                    idx0 = idx.siblingAtColumn(0)
                    meta = idx0.data(PORT_META_ROLE)
                    if isinstance(meta, dict):
                        new_sid = meta.get("id")
                        new_col = idx.column()
                        if new_col == 0 and meta.get("has_prof") and meta.get("engine_running"):
                            hand = True
                        elif new_col == 1 and meta.get("is_lan"):
                            qr_rect = _compute_port_qr_rect(self.visualRect(idx), meta, self.font())
                            if qr_rect is not None and qr_rect.contains(pos):
                                new_qr = True
                                hand = True
                        elif new_col == 3:
                            hand = True

            cur_shape = self.viewport().cursor().shape()
            want_shape = Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor
            if cur_shape != want_shape:
                self.viewport().setCursor(want_shape)

            if (new_sid, new_col, new_qr) != (self._hover_sid, self._hover_col, self._hover_qr):
                self._hover_sid = new_sid
                self._hover_col = new_col
                self._hover_qr = new_qr
                self.viewport().update()

        def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
            self._update_hover(event.position().toPoint() if hasattr(event, "position") else event.pos())
            super().mouseMoveEvent(event)

        def leaveEvent(self, event: Any) -> None:  # noqa: N802
            self._update_hover(None)
            super().leaveEvent(event)

        def mousePressEvent(self, event: Any) -> None:  # noqa: N802
            if event.button() == Qt.MouseButton.LeftButton:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                idx = self.indexAt(pos)
                if idx.isValid():
                    idx0 = idx.siblingAtColumn(0)
                    meta = idx0.data(PORT_META_ROLE)
                    if isinstance(meta, dict):
                        col = idx.column()
                        if col == 0:
                            if meta.get("has_prof") and meta.get("engine_running") and self._on_toggle_cb:
                                self._on_toggle_cb(meta["id"], not bool(meta.get("is_on")))
                            event.accept()
                            return
                        if col == 1 and meta.get("is_lan"):
                            qr_rect = _compute_port_qr_rect(self.visualRect(idx), meta, self.font())
                            if qr_rect is not None and qr_rect.contains(pos) and self._on_qr_cb:
                                self._on_qr_cb(meta["id"])
                                event.accept()
                                return
                        if col == 3 and self._on_pick_srv_cb:
                            cell_rect = self.visualRect(idx)
                            global_pt = self.viewport().mapToGlobal(cell_rect.bottomLeft())
                            self._on_pick_srv_cb(meta["id"], global_pt)
                            event.accept()
                            return
            super().mousePressEvent(event)

        def mouseDoubleClickEvent(self, event: Any) -> None:  # noqa: N802
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            idx = self.indexAt(pos)
            if idx.isValid() and idx.column() in (0, 3):
                event.accept()
                return
            if idx.isValid() and idx.column() == 1:
                meta = idx.siblingAtColumn(0).data(PORT_META_ROLE)
                if isinstance(meta, dict) and meta.get("is_lan"):
                    qr_rect = _compute_port_qr_rect(self.visualRect(idx), meta, self.font())
                    if qr_rect is not None and qr_rect.contains(pos):
                        event.accept()
                        return
            super().mouseDoubleClickEvent(event)

    class ExtensionTabWidget(QScrollArea):
        """Declarative native Qt 6 page rendered for an installed extension module."""

        def __init__(self, win: Any, mod_record: dict[str, Any]) -> None:
            super().__init__(win)
            self.win = win
            self.mod = dict(mod_record)
            self.mod_id = str(mod_record.get("id") or "")
            self.mod_dir = plugin_mgr.get_module_dir(self.mod_id)
            self.ui = dict(mod_record.get("ui") or {})
            self.dark_mode = win.theme_mode == "dark"
            self._initial_refreshed = False
            self._busy = False
            self._ports_sig = ""
            self._service_states: dict[str, dict[str, Any]] = {}
            self._service_widgets: dict[str, dict[str, Any]] = {}
            self._action_buttons: list[tuple[dict[str, Any], QPushButton]] = []
            self._status_rows_data: list[dict[str, Any]] = []
            self._raw_log_entries: list[str] = []
            self._syncing_proxy_ui = False

            self.setWidgetResizable(True)
            self.setFrameShape(QFrame.Shape.NoFrame)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setStyleSheet("QScrollArea { background: transparent; }")

            self.container = QWidget(self)
            self.container.setObjectName("extPage")
            self.container.setStyleSheet("QWidget#extPage { background: transparent; }")
            self.setWidget(self.container)
            self.viewport().setAutoFillBackground(False)

            self.root_lay = QVBoxLayout(self.container)
            self.root_lay.setContentsMargins(6, 4, 6, 8)
            self.root_lay.setSpacing(8)

            self._build_header_card()
            self._build_status_list_card()
            self._build_proxy_card()
            self._build_services_card()
            self._build_actions_bar()
            self._build_log_card()
            self.root_lay.addStretch(1)

            self.apply_theme(self.dark_mode)
            self.apply_texts(win.lang_code)
            self.update_ports(win.snapshot.get("ports") or [])

        def _t(self, key: str, **kw: Any) -> str:
            return self.win.t(key, **kw)

        def _lt(self, val: Any, fallback: str = "") -> str:
            txt = localize_text(val, self.win.lang_code)
            return txt if txt else fallback

        def _make_card(self) -> tuple[QFrame, QVBoxLayout]:
            card = QFrame(self.container)
            card.setObjectName("settingsGroup")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(12, 10, 12, 10)
            lay.setSpacing(6)
            return card, lay

        def _make_section_title(self, parent: QWidget, text: str = "") -> QLabel:
            lbl = QLabel(text, parent)
            lbl.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 0.4px;")
            return lbl

        def _build_header_card(self) -> None:
            card, lay = self._make_card()
            row = QHBoxLayout()
            row.setSpacing(8)

            info_col = QVBoxLayout()
            info_col.setSpacing(2)
            title_row = QHBoxLayout()
            title_row.setSpacing(8)
            self.lbl_title = QLabel("", card)
            self.lbl_title.setStyleSheet("font-size: 14px; font-weight: 700;")
            title_row.addWidget(self.lbl_title)
            self.lbl_ver = QLabel(str(self.mod.get("version") or ""), card)
            self.lbl_ver.setObjectName("hintLbl")
            self.lbl_ver.setStyleSheet("font-size: 11px; padding: 1px 6px; border-radius: 6px;")
            title_row.addWidget(self.lbl_ver)
            title_row.addStretch(1)
            info_col.addLayout(title_row)

            self.lbl_sub = QLabel("", card)
            self.lbl_sub.setObjectName("hintLbl")
            self.lbl_sub.setWordWrap(True)
            info_col.addWidget(self.lbl_sub)
            row.addLayout(info_col, 1)

            self.btn_proxy_save: QPushButton | None = None
            if isinstance(self.ui.get("proxy_settings"), dict):
                self.btn_proxy_save = QPushButton("", card)
                self.btn_proxy_save.setObjectName("btnPrimary")
                self.btn_proxy_save.setCursor(Qt.CursorShape.PointingHandCursor)
                self.btn_proxy_save.clicked.connect(lambda: self.save_proxy_config(notify=True))
                row.addWidget(self.btn_proxy_save)

            self.btn_refresh = QPushButton("", card)
            self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_refresh.clicked.connect(self._on_refresh_and_update_clicked)
            row.addWidget(self.btn_refresh)

            lay.addLayout(row)
            self.root_lay.addWidget(card)

        def _on_refresh_and_update_clicked(self) -> None:
            self.refresh_status()
            self.win._on_ext_update_clicked(self.mod_id)

        def _build_status_list_card(self) -> None:
            sl_cfg = self.ui.get("status_list")
            self.status_list_cfg = sl_cfg if isinstance(sl_cfg, dict) else None
            self.status_list_card: QFrame | None = None
            if not self.status_list_cfg:
                return
            card, lay = self._make_card()
            self.status_list_card = card
            self.lbl_status_hdr = self._make_section_title(card)
            lay.addWidget(self.lbl_status_hdr)
            self.status_items_lay = QVBoxLayout()
            self.status_items_lay.setSpacing(4)
            lay.addLayout(self.status_items_lay)
            self.root_lay.addWidget(card)
            self._render_status_rows([])

        def _build_proxy_card(self) -> None:
            pb_cfg = self.ui.get("proxy_binding")
            self.proxy_cfg = pb_cfg if isinstance(pb_cfg, dict) else None
            self.proxy_card: QFrame | None = None
            if not self.proxy_cfg:
                return

            card, lay = self._make_card()
            self.proxy_card = card
            self.lbl_proxy_hdr = self._make_section_title(card)
            lay.addWidget(self.lbl_proxy_hdr)

            fields = self.proxy_cfg.get("fields") if isinstance(self.proxy_cfg.get("fields"), dict) else {}
            self._pf_host = str(fields.get("host") or "proxy_host")
            self._pf_port = str(fields.get("port") or "proxy_port")
            self._pf_mode = str(fields.get("mode") or "proxy_mode")
            self._proxy_cfg_path = resolve_config_path(self.proxy_cfg.get("config_file"), self.mod_dir)
            existing = read_json_file(self._proxy_cfg_path)

            init_host = str(existing.get(self._pf_host) or "127.0.0.1").strip()
            try:
                init_port = int(existing.get(self._pf_port) or 0)
            except Exception:
                init_port = 0
            init_mode = str(existing.get(self._pf_mode) or "auto").strip().lower()
            if init_mode not in ("auto", "on", "off"):
                init_mode = "auto"

            r1 = QHBoxLayout()
            r1.setSpacing(8)
            self.lbl_proxy_socket = QLabel("", card)
            r1.addWidget(self.lbl_proxy_socket)
            self.cb_socket = LiteComboBox(card)
            self.cb_socket.setFixedSize(210, 24)
            self.win._style_combo(self.cb_socket)
            self.cb_socket.currentIndexChanged.connect(self._on_socket_selected)
            r1.addWidget(self.cb_socket)
            r1.addStretch(1)
            lay.addLayout(r1)

            r2 = QHBoxLayout()
            r2.setSpacing(8)
            self.lbl_proxy_host = QLabel("", card)
            r2.addWidget(self.lbl_proxy_host)
            self.in_host = QLineEdit(init_host, card)
            self.in_host.setFixedWidth(135)
            self.in_host.textEdited.connect(self._on_manual_proxy_edited)
            r2.addWidget(self.in_host)

            self.lbl_proxy_port = QLabel("", card)
            r2.addWidget(self.lbl_proxy_port)
            self.in_port = QLineEdit(str(init_port) if init_port > 0 else "", card)
            self.in_port.setFixedWidth(74)
            self.in_port.textEdited.connect(self._on_manual_proxy_edited)
            r2.addWidget(self.in_port)

            r2.addStretch(1)
            lay.addLayout(r2)

            r3 = QHBoxLayout()
            r3.setSpacing(6)
            self.lbl_proxy_mode = QLabel("", card)
            r3.addWidget(self.lbl_proxy_mode)
            r3.addSpacing(4)
            self.rb_mode_auto = QPushButton("", card)
            self.rb_mode_on = QPushButton("", card)
            self.rb_mode_off = QPushButton("", card)
            self.mode_group = QButtonGroup(card)
            self.mode_group.setExclusive(True)
            for rb in (self.rb_mode_auto, self.rb_mode_on, self.rb_mode_off):
                rb.setObjectName("filterChip")
                rb.setCheckable(True)
                rb.setFixedHeight(26)
                rb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                rb.setCursor(Qt.CursorShape.PointingHandCursor)
                self.mode_group.addButton(rb)
                r3.addWidget(rb)
            if init_mode == "on":
                self.rb_mode_on.setChecked(True)
            elif init_mode == "off":
                self.rb_mode_off.setChecked(True)
            else:
                self.rb_mode_auto.setChecked(True)
            r3.addStretch(1)
            lay.addLayout(r3)

            self.root_lay.addWidget(card)

        def _build_services_card(self) -> None:
            svcs = self.ui.get("services")
            self.services_cfg = [s for s in svcs if isinstance(s, dict)] if isinstance(svcs, list) else []
            self.services_card: QFrame | None = None
            if not self.services_cfg:
                return

            card, lay = self._make_card()
            self.services_card = card
            for idx, svc in enumerate(self.services_cfg):
                if idx > 0:
                    sep = QFrame(card)
                    sep.setObjectName("settingsSep")
                    sep.setFrameShape(QFrame.Shape.HLine)
                    lay.addWidget(sep)
                svc_id = str(svc.get("id") or f"svc_{idx}")
                row = QHBoxLayout()
                row.setSpacing(8)

                left = QVBoxLayout()
                left.setSpacing(1)
                top = QHBoxLayout()
                top.setSpacing(8)
                lbl_name = QLabel("", card)
                lbl_name.setStyleSheet("font-size: 12px; font-weight: 600;")
                top.addWidget(lbl_name)
                lbl_pill = QLabel("—", card)
                lbl_pill.setStyleSheet("font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 5px;")
                top.addWidget(lbl_pill)
                top.addStretch(1)
                left.addLayout(top)
                lbl_detail = QLabel("", card)
                lbl_detail.setObjectName("hintLbl")
                lbl_detail.setWordWrap(True)
                left.addWidget(lbl_detail)
                row.addLayout(left, 1)

                btn_cfg: QPushButton | None = None
                if isinstance(svc.get("config_dialog"), dict):
                    btn_cfg = QPushButton("", card)
                    btn_cfg.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_cfg.clicked.connect(lambda _ch=False, s=svc: self._open_service_config_dialog(s))
                    row.addWidget(btn_cfg)

                btn_toggle = QPushButton("", card)
                btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_toggle.clicked.connect(lambda _ch=False, s=svc, sid=svc_id: self._on_service_toggle(sid, s))
                row.addWidget(btn_toggle)

                lay.addLayout(row)
                self._service_widgets[svc_id] = {
                    "cfg": svc,
                    "lbl_name": lbl_name,
                    "lbl_pill": lbl_pill,
                    "lbl_detail": lbl_detail,
                    "btn_cfg": btn_cfg,
                    "btn_toggle": btn_toggle,
                }
            self.root_lay.addWidget(card)

        def _build_actions_bar(self) -> None:
            acts = self.ui.get("actions")
            self.actions_cfg = [a for a in acts if isinstance(a, dict)] if isinstance(acts, list) else []
            if not self.actions_cfg:
                return
            bar = QWidget(self.container)
            bar.setStyleSheet("background: transparent;")
            fl = FlowLayout(bar, spacing=6)
            for act in self.actions_cfg:
                btn = QPushButton("", bar)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                style = str(act.get("style") or "").lower()
                if style == "start":
                    btn.setObjectName("btnStart")
                elif style == "primary":
                    btn.setObjectName("btnPrimary")
                elif style == "danger":
                    btn.setObjectName("btnDanger")
                btn.clicked.connect(lambda _ch=False, a=act: self._on_action_clicked(a))
                fl.addWidget(btn)
                self._action_buttons.append((act, btn))
            self.root_lay.addWidget(bar)

        def _build_log_card(self) -> None:
            card, lay = self._make_card()
            hdr = QHBoxLayout()
            hdr.setSpacing(6)
            self.lbl_log_hdr = self._make_section_title(card)
            hdr.addWidget(self.lbl_log_hdr)
            hdr.addStretch(1)
            self.btn_log_copy = QPushButton("", card)
            self.btn_log_copy.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_log_copy.clicked.connect(
                lambda: QApplication.clipboard().setText(self.log_box.toPlainText())
            )
            hdr.addWidget(self.btn_log_copy)
            self.btn_log_clear = QPushButton("", card)
            self.btn_log_clear.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_log_clear.clicked.connect(self._clear_module_logs)
            hdr.addWidget(self.btn_log_clear)
            lay.addLayout(hdr)

            self.log_box = QPlainTextEdit(card)
            self.log_box.setReadOnly(True)
            self.log_box.setMaximumHeight(130)
            self.log_box.setMinimumHeight(80)
            mono = QFont("Menlo" if sys.platform == "darwin" else "Consolas")
            mono.setStyleHint(QFont.StyleHint.Monospace)
            mono.setPointSize(10 if sys.platform == "darwin" else 9)
            self.log_box.setFont(mono)
            lay.addWidget(self.log_box)
            self.root_lay.addWidget(card)

        def _clear_module_logs(self) -> None:
            self._raw_log_entries.clear()
            self.log_box.clear()

        def append_log(self, text: str) -> None:
            if not (text or "").strip():
                return
            self._raw_log_entries.append(text)
            if len(self._raw_log_entries) > 400:
                self._raw_log_entries = self._raw_log_entries[-400:]
            clean = format_module_log(text, self.ui.get("log_i18n"), self.win.lang_code)
            if not clean:
                return
            self.log_box.appendPlainText(clean)
            sb = self.log_box.verticalScrollBar()
            if sb is not None:
                sb.setValue(sb.maximum())

        def _current_proxy_mode(self) -> str:
            if not self.proxy_cfg:
                return "auto"
            if self.rb_mode_on.isChecked():
                return "on"
            if self.rb_mode_off.isChecked():
                return "off"
            return "auto"

        def _current_proxy_vars(self) -> dict[str, Any]:
            if not self.proxy_cfg:
                return {}
            host = self.in_host.text().strip() or "127.0.0.1"
            port_txt = self.in_port.text().strip()
            try:
                port_num = int(port_txt) if port_txt else 0
            except ValueError:
                port_num = 0
            mode = self._current_proxy_mode()
            url = f"http://{host}:{port_num}" if (mode != "off" and port_num > 0) else ""
            return {
                "proxy_host": host,
                "proxy_port": port_num,
                "proxy_mode": mode,
                "proxy_url": url,
            }

        def save_proxy_config(self, *, notify: bool = False) -> None:
            if not self.proxy_cfg or self._proxy_cfg_path is None:
                return
            v = self._current_proxy_vars()
            patch: dict[str, Any] = {
                self._pf_host: v["proxy_host"],
                self._pf_mode: v["proxy_mode"],
            }
            if int(v["proxy_port"]) > 0:
                patch[self._pf_port] = int(v["proxy_port"])
            try:
                update_json_file(self._proxy_cfg_path, patch)
                if notify:
                    msg = self._t("msg_settings_saved")
                    self.append_log(f"✓ {msg}")
                    self.win.set_status(msg)
            except Exception as exc:
                self.append_log(f"ERROR: {exc}")

        def update_ports(self, ports: list[dict[str, Any]]) -> None:
            if not self.proxy_cfg:
                return
            sig = json.dumps(
                [(p.get("local_port"), p.get("label"), p.get("enabled"), self.win.lang_code) for p in ports],
                sort_keys=True,
                default=str,
            )
            if sig == self._ports_sig:
                return
            self._ports_sig = sig
            cur_host = self.in_host.text().strip()
            cur_port = self.in_port.text().strip()

            self._syncing_proxy_ui = True
            try:
                self.cb_socket.blockSignals(True)
                self.cb_socket.clear()
                matched_idx = -1
                for idx, p in enumerate(ports):
                    p_num = int(p.get("local_port") or 0)
                    lbl = str(p.get("label") or "").strip()
                    caption = f"127.0.0.1:{p_num}" + (f" — {lbl}" if lbl else "")
                    self.cb_socket.addItem(caption, p_num)
                    if cur_host == "127.0.0.1" and cur_port == str(p_num):
                        matched_idx = idx
                self.cb_socket.addItem(self._t("ext_proxy_custom"), -1)
                custom_idx = self.cb_socket.count() - 1
                self.cb_socket.setCurrentIndex(matched_idx if matched_idx >= 0 else custom_idx)
                self.cb_socket.blockSignals(False)
            finally:
                self._syncing_proxy_ui = False

        def _on_socket_selected(self, idx: int) -> None:
            if self._syncing_proxy_ui or not self.proxy_cfg or idx < 0:
                return
            p_num = self.cb_socket.itemData(idx)
            if isinstance(p_num, int) and p_num > 0:
                self._syncing_proxy_ui = True
                try:
                    self.in_host.setText("127.0.0.1")
                    self.in_port.setText(str(p_num))
                finally:
                    self._syncing_proxy_ui = False

        def _on_manual_proxy_edited(self) -> None:
            if self._syncing_proxy_ui or not self.proxy_cfg:
                return
            h = self.in_host.text().strip()
            p_txt = self.in_port.text().strip()
            matched = -1
            if h == "127.0.0.1" and p_txt.isdigit():
                p_num = int(p_txt)
                for i in range(self.cb_socket.count()):
                    if self.cb_socket.itemData(i) == p_num:
                        matched = i
                        break
            target = matched if matched >= 0 else self.cb_socket.count() - 1
            if self.cb_socket.currentIndex() != target:
                self.cb_socket.blockSignals(True)
                self.cb_socket.setCurrentIndex(target)
                self.cb_socket.blockSignals(False)

        def apply_theme(self, dark_mode: bool) -> None:
            self.dark_mode = dark_mode
            ver_bg = "#21262d" if dark_mode else "#eaeef2"
            ver_fg = "#8b949e" if dark_mode else "#57606a"
            self.lbl_ver.setStyleSheet(
                f"font-size: 11px; padding: 1px 6px; border-radius: 5px; background: {ver_bg}; color: {ver_fg};"
            )
            if self.status_list_cfg:
                self._render_status_rows(self._status_rows_data)
            for sid in list(self._service_widgets.keys()):
                self._render_service_state(sid, self._service_states.get(sid) or {})

        def apply_texts(self, lang: str) -> None:
            self.lbl_title.setText(self._lt(self.mod.get("name"), self.mod_id))
            sub = self._lt(self.mod.get("subtitle"))
            self.lbl_sub.setText(sub)
            self.lbl_sub.setVisible(bool(sub))
            self.lbl_ver.setText(str(self.mod.get("version") or ""))
            self.btn_refresh.setText(self._t("ext_btn_update"))

            if self.status_list_cfg:
                self.lbl_status_hdr.setText(self._lt(self.status_list_cfg.get("title"), "STATUS").upper())
                self._render_status_rows(self._status_rows_data)

            if self.proxy_cfg:
                self.lbl_proxy_hdr.setText(self._t("ext_proxy_title").upper())
                self.lbl_proxy_socket.setText(self._t("ext_proxy_socket"))
                self.lbl_proxy_host.setText(self._t("ext_proxy_host"))
                self.lbl_proxy_port.setText(self._t("ext_proxy_port"))
                self.lbl_proxy_mode.setText(self._t("ext_proxy_mode"))
                self.rb_mode_auto.setText(self._t("ext_mode_auto"))
                self.rb_mode_on.setText(self._t("ext_mode_on"))
                self.rb_mode_off.setText(self._t("ext_mode_off"))
                if self.btn_proxy_save is not None:
                    self.btn_proxy_save.setText(self._t("ext_btn_save"))
                self._ports_sig = ""
                self.update_ports(self.win.snapshot.get("ports") or [])

            for sid, w in self._service_widgets.items():
                svc = w["cfg"]
                w["lbl_name"].setText(self._lt(svc.get("label"), sid))
                if w["btn_cfg"] is not None:
                    w["btn_cfg"].setText(self._t("ext_btn_configure"))
                self._render_service_state(sid, self._service_states.get(sid) or {})

            for act, btn in self._action_buttons:
                btn.setText(self._lt(act.get("label"), str(act.get("id") or "Run")))

            self.lbl_log_hdr.setText(self._t("ext_log_title").upper())
            self.btn_log_copy.setText(self._t("ext_btn_copy"))
            self.btn_log_clear.setText(self._t("ext_btn_clear"))
            if self._raw_log_entries:
                self.log_box.setUpdatesEnabled(False)
                try:
                    self.log_box.clear()
                    rendered = [
                        c for raw in self._raw_log_entries
                        if (c := format_module_log(raw, self.ui.get("log_i18n"), lang))
                    ]
                    if rendered:
                        self.log_box.setPlainText("\n".join(rendered))
                        sb = self.log_box.verticalScrollBar()
                        if sb is not None:
                            sb.setValue(sb.maximum())
                finally:
                    self.log_box.setUpdatesEnabled(True)

        def _badge_palette(self, kind: str) -> tuple[str, str]:
            if self.dark_mode:
                return {
                    "ok": ("#122d1b", "#3fb950"),
                    "warn": ("#2f2410", "#d29922"),
                    "err": ("#3a1619", "#f85149"),
                }.get(kind, ("#21262d", "#8b949e"))
            return {
                "ok": ("#dafbe1", "#1a7f37"),
                "warn": ("#fff8c5", "#9a6700"),
                "err": ("#ffebe9", "#cf222e"),
            }.get(kind, ("#eaeef2", "#57606a"))

        def _render_status_rows(self, rows: list[dict[str, Any]]) -> None:
            if not self.status_list_cfg:
                return
            self._status_rows_data = list(rows)
            while self.status_items_lay.count():
                item = self.status_items_lay.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()
                sub = item.layout()
                if sub is not None:
                    while sub.count():
                        ch = sub.takeAt(0)
                        cw = ch.widget()
                        if cw is not None:
                            cw.deleteLater()

            if not rows:
                empty_lbl = QLabel(self._t("ext_items_empty"), self.status_list_card)
                empty_lbl.setObjectName("hintLbl")
                self.status_items_lay.addWidget(empty_lbl)
                return

            lbl_field = str(self.status_list_cfg.get("label_field") or "label")
            path_field = str(self.status_list_cfg.get("path_field") or "path")
            state_field = str(self.status_list_cfg.get("state_field") or "state")
            counter_fields = self.status_list_cfg.get("counter_fields") or []
            badge_map = self.status_list_cfg.get("badge_map") if isinstance(self.status_list_cfg.get("badge_map"), dict) else {}
            state_labels = self.status_list_cfg.get("state_labels") if isinstance(self.status_list_cfg.get("state_labels"), dict) else {}
            label_labels = self.status_list_cfg.get("label_labels") if isinstance(self.status_list_cfg.get("label_labels"), dict) else {}

            for r in rows:
                row_w = QWidget(self.status_list_card)
                row_w.setStyleSheet("background: transparent;")
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(0, 2, 0, 2)
                rl.setSpacing(8)

                state_val = str(r.get(state_field) or "unknown")
                kind = str(badge_map.get(state_val) or "muted")
                bg, fg = self._badge_palette(kind)
                badge_text = self._lt(state_labels.get(state_val), state_val)
                badge = QLabel(badge_text, row_w)
                badge.setStyleSheet(
                    f"background: {bg}; color: {fg}; font-size: 10px; font-weight: 700;"
                    " padding: 2px 6px; border-radius: 5px;"
                )
                rl.addWidget(badge)

                raw_lbl = str(r.get(lbl_field) or "—")
                disp_lbl = self._lt(label_labels.get(raw_lbl), raw_lbl)
                name_lbl = QLabel(disp_lbl, row_w)
                name_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
                rl.addWidget(name_lbl)

                path_val = str(r.get(path_field) or "")
                if path_val:
                    short_p = path_val if len(path_val) <= 56 else ("…" + path_val[-55:])
                    p_lbl = QLabel(short_p, row_w)
                    p_lbl.setObjectName("hintLbl")
                    p_lbl.setToolTip(path_val)
                    rl.addWidget(p_lbl, 1)
                else:
                    rl.addStretch(1)

                if isinstance(counter_fields, list) and len(counter_fields) >= 2:
                    c_a = r.get(counter_fields[0], "")
                    c_b = r.get(counter_fields[1], "")
                    if str(c_a) != "" or str(c_b) != "":
                        c_lbl = QLabel(f"{c_a}/{c_b}", row_w)
                        c_lbl.setObjectName("hintLbl")
                        rl.addWidget(c_lbl)

                self.status_items_lay.addWidget(row_w)

        def _render_service_state(self, svc_id: str, data: dict[str, Any]) -> None:
            w = self._service_widgets.get(svc_id)
            if not w:
                return
            svc = w["cfg"]
            field = str(svc.get("enabled_field") or "enabled")
            enabled = bool(data.get(field, False))
            bg, fg = self._badge_palette("ok" if enabled else "muted")
            w["lbl_pill"].setText(self._t("ext_status_on") if enabled else self._t("ext_status_off"))
            w["lbl_pill"].setStyleSheet(
                f"background: {bg}; color: {fg}; font-size: 10px; font-weight: 700;"
                " padding: 1px 6px; border-radius: 5px;"
            )
            detail_parts: list[str] = []
            if data.get("pacUrl"):
                detail_parts.append(str(data["pacUrl"]))
            if isinstance(data.get("domains"), list):
                detail_parts.append(self._t("ext_domains_count", n=len(data["domains"])))
            if data.get("backend"):
                detail_parts.append(str(data["backend"]))
            if not detail_parts and data.get("summary"):
                detail_parts.append(str(data["summary"]))
            detail_txt = " · ".join(detail_parts)
            if detail_txt:
                detail_txt = format_module_log(detail_txt, self.ui.get("log_i18n"), self.win.lang_code)
            w["lbl_detail"].setText(detail_txt)
            w["lbl_detail"].setVisible(bool(detail_txt))

            btn_lbl = self._lt(svc.get("off_label") if enabled else svc.get("on_label"))
            if not btn_lbl:
                btn_lbl = self._t("ext_status_off") if enabled else self._t("ext_status_on")
            w["btn_toggle"].setText(btn_lbl)

        def ensure_initial_refresh(self) -> None:
            if not self._initial_refreshed:
                self._initial_refreshed = True
                self.refresh_status()

        def refresh_status(self) -> None:
            if self._busy:
                return
            vars_map = self._current_proxy_vars()
            if self.status_list_cfg and isinstance(self.status_list_cfg.get("items_cmd"), list):
                cmd = list(self.status_list_cfg["items_cmd"])

                def _work_items() -> dict[str, Any]:
                    return plugin_mgr.run_module_command(self.mod_id, cmd, vars_map=vars_map, timeout=20.0)

                def _done_items(res: Any, err: Any) -> None:
                    if err or not isinstance(res, dict):
                        self.append_log(f"ERROR: {err or 'status failed'}")
                        return
                    out = str(res.get("stdout") or "").strip()
                    if not out:
                        self._render_status_rows([])
                        return
                    try:
                        parsed = json.loads(out)
                        if isinstance(parsed, list):
                            self._render_status_rows([r for r in parsed if isinstance(r, dict)])
                        elif isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
                            self._render_status_rows([r for r in parsed["items"] if isinstance(r, dict)])
                    except Exception:
                        pats = (self.status_list_cfg or {}).get("items_patterns")
                        if isinstance(pats, list) and pats:
                            parsed_rows: list[dict[str, Any]] = []
                            for line in out.splitlines():
                                for pat in pats:
                                    try:
                                        m = re.match(str(pat), line)
                                    except re.error:
                                        continue
                                    if m:
                                        gd = m.groupdict()
                                        row_item: dict[str, Any] = {
                                            str((self.status_list_cfg or {}).get("state_field") or "state"): gd.get("state") or "info",
                                            str((self.status_list_cfg or {}).get("label_field") or "label"): gd.get("label") or "",
                                            str((self.status_list_cfg or {}).get("path_field") or "path"): gd.get("path") or "",
                                        }
                                        cfields = (self.status_list_cfg or {}).get("counter_fields") or []
                                        if isinstance(cfields, list) and len(cfields) >= 2:
                                            if gd.get("c1") is not None:
                                                row_item[cfields[0]] = gd.get("c1")
                                            if gd.get("c2") is not None:
                                                row_item[cfields[1]] = gd.get("c2")
                                        parsed_rows.append(row_item)
                                        break
                            self._render_status_rows(parsed_rows)
                        else:
                            self.append_log(out)

                self.win.run_bg(_work_items, _done_items)

            for svc_id, w in self._service_widgets.items():
                svc = w["cfg"]
                s_cmd = svc.get("status_cmd")
                if not isinstance(s_cmd, list) or not s_cmd:
                    continue

                def _work_svc(c: list[str] = list(s_cmd)) -> dict[str, Any]:
                    return plugin_mgr.run_module_command(self.mod_id, c, vars_map=vars_map, timeout=15.0)

                def _done_svc(res: Any, err: Any, sid: str = svc_id, cfg: dict[str, Any] = svc) -> None:
                    if err or not isinstance(res, dict):
                        return
                    out = str(res.get("stdout") or "").strip()
                    if not out:
                        return
                    try:
                        parsed = json.loads(out)
                        if isinstance(parsed, dict):
                            self._service_states[sid] = parsed
                            self._render_service_state(sid, parsed)
                    except Exception:
                        match_tok = str(cfg.get("status_on_match") or "").strip()
                        if match_tok:
                            enabled_val = match_tok.lower() in out.lower()
                            parsed = {
                                str(cfg.get("enabled_field") or "enabled"): enabled_val,
                                "summary": out.splitlines()[0].strip(),
                            }
                            self._service_states[sid] = parsed
                            self._render_service_state(sid, parsed)

                self.win.run_bg(_work_svc, _done_svc)

        def _set_busy(self, busy: bool) -> None:
            self._busy = busy
            self.btn_refresh.setEnabled(not busy)
            for _a, b in self._action_buttons:
                b.setEnabled(not busy)
            for w in self._service_widgets.values():
                w["btn_toggle"].setEnabled(not busy)

        def _on_action_clicked(self, act: dict[str, Any]) -> None:
            cmd = act.get("cmd")
            if not isinstance(cmd, list) or not cmd or self._busy:
                return
            if act.get("sync_config_before"):
                self.save_proxy_config(notify=False)
            vars_map = self._current_proxy_vars()
            self._set_busy(True)
            label = self._lt(act.get("label"), "action")
            self.append_log(f"→ {label}…")

            def _work() -> dict[str, Any]:
                return plugin_mgr.run_module_command(self.mod_id, list(cmd), vars_map=vars_map, timeout=60.0)

            def _done(res: Any, err: Any) -> None:
                self._set_busy(False)
                if err or not isinstance(res, dict):
                    self.append_log(f"ERROR: {err or 'Command failed'}")
                else:
                    out = (str(res.get("stdout") or "") + "\n" + str(res.get("stderr") or "")).strip()
                    if out:
                        self.append_log(out)
                    elif res.get("ok"):
                        self.append_log("✓ OK")
                if act.get("refresh_after", True):
                    self.refresh_status()

            self.win.run_bg(_work, _done)

        def _on_service_toggle(self, svc_id: str, svc: dict[str, Any]) -> None:
            if self._busy:
                return
            cur = self._service_states.get(svc_id) or {}
            field = str(svc.get("enabled_field") or "enabled")
            enabled = bool(cur.get(field, False))
            cmd = svc.get("off_cmd") if enabled else svc.get("on_cmd")
            if not isinstance(cmd, list) or not cmd:
                return
            if svc.get("sync_config_before", True):
                self.save_proxy_config(notify=False)
            vars_map = self._current_proxy_vars()
            self._set_busy(True)

            def _work() -> dict[str, Any]:
                return plugin_mgr.run_module_command(self.mod_id, list(cmd), vars_map=vars_map, timeout=45.0)

            def _done(res: Any, err: Any) -> None:
                self._set_busy(False)
                if err or not isinstance(res, dict):
                    self.append_log(f"ERROR: {err or 'Toggle failed'}")
                else:
                    out = (str(res.get("stdout") or "") + "\n" + str(res.get("stderr") or "")).strip()
                    if out:
                        self.append_log(out)
                self.refresh_status()

            self.win.run_bg(_work, _done)

        def _open_service_config_dialog(self, svc: dict[str, Any]) -> None:
            cfg_spec = svc.get("config_dialog")
            if not isinstance(cfg_spec, dict):
                return
            cfg_path = resolve_config_path(cfg_spec.get("config_file"), self.mod_dir)
            if cfg_path is None:
                return
            cur_data = read_json_file(cfg_path)
            fields = [f for f in (cfg_spec.get("fields") or []) if isinstance(f, dict)]

            dlg = QDialog(self)
            dlg.setWindowTitle(self._lt(cfg_spec.get("title"), self._lt(svc.get("label"), self.mod_id)))
            dlg.resize(420, 320)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(16, 14, 16, 14)
            lay.setSpacing(10)

            editors: list[tuple[dict[str, Any], Any]] = []
            for f in fields:
                key = str(f.get("key") or "").strip()
                if not key:
                    continue
                ftype = str(f.get("type") or "bool").lower()
                flabel = self._lt(f.get("label"), key)
                if ftype == "bool":
                    cb = QCheckBox(flabel, dlg)
                    cb.setChecked(bool(cur_data.get(key, f.get("default", False))))
                    cb.setCursor(Qt.CursorShape.PointingHandCursor)
                    lay.addWidget(cb)
                    editors.append((f, cb))
                elif ftype == "string_list":
                    lbl = QLabel(flabel, dlg)
                    lay.addWidget(lbl)
                    box = QPlainTextEdit(dlg)
                    box.setMaximumHeight(110)
                    raw_val = cur_data.get(key, f.get("default", []))
                    if isinstance(raw_val, list):
                        box.setPlainText("\n".join(str(x) for x in raw_val))
                    elif isinstance(raw_val, str):
                        box.setPlainText(raw_val)
                    lay.addWidget(box)
                    editors.append((f, box))
                elif ftype == "int":
                    row = QHBoxLayout()
                    lbl = QLabel(flabel, dlg)
                    row.addWidget(lbl)
                    inp = QLineEdit(str(cur_data.get(key, f.get("default", ""))), dlg)
                    inp.setFixedWidth(100)
                    row.addWidget(inp)
                    row.addStretch(1)
                    lay.addLayout(row)
                    editors.append((f, inp))

            lay.addStretch(1)
            btn_row = QHBoxLayout()
            btn_row.addStretch(1)
            btn_save = QPushButton(self._t("ext_btn_save"), dlg)
            btn_save.setObjectName("btnPrimary")
            btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_cancel = QPushButton(self._t("btn_close"), dlg)
            btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_cancel.clicked.connect(dlg.reject)

            def _save_dlg() -> None:
                patch: dict[str, Any] = {}
                for f, ed in editors:
                    k = str(f.get("key") or "")
                    ft = str(f.get("type") or "bool").lower()
                    if ft == "bool":
                        patch[k] = bool(ed.isChecked())
                    elif ft == "string_list":
                        seen: set[str] = set()
                        items: list[str] = []
                        for tok in re.split(r"[\s,;]+", ed.toPlainText()):
                            t_clean = tok.strip()
                            if t_clean and t_clean not in seen:
                                seen.add(t_clean)
                                items.append(t_clean)
                        patch[k] = items
                    elif ft == "int":
                        txt = ed.text().strip()
                        if txt.isdigit():
                            patch[k] = int(txt)
                try:
                    update_json_file(cfg_path, patch)
                    self.append_log(f"✓ {self._t('msg_settings_saved')}")
                    dlg.accept()
                    self.refresh_status()
                except Exception as exc:
                    QMessageBox.critical(dlg, self._t("msg_error"), str(exc))

            btn_save.clicked.connect(_save_dlg)
            btn_row.addWidget(btn_save)
            btn_row.addWidget(btn_cancel)
            lay.addLayout(btn_row)
            dlg.exec()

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
            self._log_lines: list[str] = []
            self.log_font_size = 11
            self._about_win: QDialog | None = None
            self._about_meta: dict[str, str] = {}
            self._logs_fullscreen = False
            self._splitter_saved_sizes = [410, 175]
            self._force_quit = False
            self._tray_hint_shown = False
            self._menu_open = False
            self._cloud_passphrase: str = ""
            self._cloud_busy: bool = False
            self._cached_lan_ip = ""
            self._last_lan_ip_ts = 0.0
            self._lan_ip_fetching = False
            self._last_ports_sig: str | None = None
            self._last_profs_sig: str | None = None
            self._last_subs_sig: str | None = None
            self._ports_dirty = False
            self._profs_dirty = False
            self._subs_dirty = False
            self._active_sub_filter: str | None = None
            self._active_sub_title: str = ""
            self.update_info: dict[str, Any] | None = None
            self.staged_update_tag: str | None = None
            self.ext_tabs: dict[str, dict[str, Any]] = {}

            self._build_layout()
            self._rebuild_extension_tabs()
            self._build_tray()

            self._apply_theme()
            self._apply_texts()
            self.refresh_ui()

            self.show_trigger_path = _lite_trigger_path()
            try:
                if self.show_trigger_path.exists():
                    self.show_trigger_path.unlink()
            except Exception:
                pass
            self.show_trigger_timer = QTimer(self)
            self.show_trigger_timer.timeout.connect(self._poll_show_trigger)
            self.show_trigger_timer.start(500)

            self.poll_timer = QTimer(self)
            self.poll_timer.timeout.connect(self.refresh_ui)
            self.poll_timer.start(2200)

            self.update_timer = QTimer(self)
            self.update_timer.timeout.connect(lambda: self.check_updates_bg(silent=True))
            self.update_timer.start(1800 * 1000)  # 30 minutes
            QTimer.singleShot(
                200,
                lambda: self.run_bg(
                    lambda: engine.get_engine_version(str(store.get_settings().get("core_engine") or "xray"))
                ),
            )
            QTimer.singleShot(3000, lambda: self.check_updates_bg(silent=True))
            QTimer.singleShot(1500, lambda: self.run_bg(ctrl.check_ports) if engine.is_running() else None)

        def _question_pixmap(self) -> QPixmap:
            size = 40
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pm)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.theme_mode == "dark":
                fill = QColor("#161b22")
                border = QColor("#484f58")
                mark = QColor("#8b949e")
            else:
                fill = QColor("#f6f8fa")
                border = QColor("#c8d1da")
                mark = QColor("#6e7781")
            painter.setPen(QPen(border, 1.4))
            painter.setBrush(fill)
            painter.drawEllipse(3, 3, size - 6, size - 6)
            font = QFont("Segoe UI", 18)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(mark)
            painter.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "?")
            painter.end()
            return pm

        def ask_confirm(self, title: str, text: str) -> bool:
            box = QMessageBox(self)
            box.setWindowTitle(title)
            box.setText(text)
            box.setIcon(QMessageBox.Icon.NoIcon)
            box.setIconPixmap(self._question_pixmap())
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.setDefaultButton(QMessageBox.StandardButton.No)
            return box.exec() == QMessageBox.StandardButton.Yes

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
            lbl = getattr(self, "status_msg_lbl", None)
            if lbl is not None:
                lbl.setText(msg)

        def copy_to_clipboard(self, text: str) -> None:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(text)
            self.set_status(self.t("msg_copied", val=text))

        # ------------------------------------------------------------------
        # 1. ANTIGRAVITY-STYLE LAYOUT (Left App Sidebar + Right Content Area + Modal Settings Overlay)
        # ------------------------------------------------------------------
        def _build_layout(self) -> None:
            central = QWidget(self)
            self.setCentralWidget(central)
            shell = QHBoxLayout(central)
            shell.setContentsMargins(0, 0, 0, 0)
            shell.setSpacing(0)

            # --- LEFT APP SIDEBAR (Brand + Navigation Column + Settings at bottom) ---
            self.app_sidebar = QFrame(central)
            self.app_sidebar.setObjectName("appSidebar")
            self.app_sidebar.setFixedWidth(196)
            sb_lay = QVBoxLayout(self.app_sidebar)
            sb_lay.setContentsMargins(10, 10, 10, 10)
            sb_lay.setSpacing(6)

            # Brand header inside sidebar
            brand_row = QHBoxLayout()
            brand_row.setSpacing(6)
            self.lbl_app_title = QLabel("NodeFlowPC", self.app_sidebar)
            self.lbl_app_title.setObjectName("appTitle")
            self.lbl_app_title.setStyleSheet("font-size: 15px; font-weight: 800;")
            self.status_dot = StatusDot(self.app_sidebar)
            brand_row.addWidget(self.lbl_app_title)
            brand_row.addStretch(1)
            brand_row.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)
            sb_lay.addLayout(brand_row)

            ver_row = QHBoxLayout()
            ver_row.setContentsMargins(0, 0, 0, 4)
            ver_row.setSpacing(6)
            self.btn_ver_badge = QPushButton(f"v{APP_VERSION}", self.app_sidebar)
            self.btn_ver_badge.setObjectName("verBadge")
            self.btn_ver_badge.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_ver_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_ver_badge.clicked.connect(self.open_about_dialog)
            ver_row.addWidget(self.btn_ver_badge)
            ver_row.addStretch(1)
            sb_lay.addLayout(ver_row)

            sb_sep_top = QFrame(self.app_sidebar)
            sb_sep_top.setObjectName("settingsSep")
            sb_sep_top.setFrameShape(QFrame.Shape.HLine)
            sb_lay.addWidget(sb_sep_top)

            # Vertical navigation items: Ports (+) and dynamic Modules (e.g. Unlocker)
            self.tab_group = QButtonGroup(self)
            self.tab_group.setExclusive(True)
            self.tabs_bar_layout = QVBoxLayout()
            self.tabs_bar_layout.setContentsMargins(0, 4, 0, 0)
            self.tabs_bar_layout.setSpacing(4)
            self.tab_buttons: list[QPushButton] = []

            tb_ports = QPushButton("", self.app_sidebar)
            tb_ports.setObjectName("appNavBtnPlus")
            tb_ports.setCheckable(True)
            tb_ports.setIcon(self.icons["servers"])
            tb_ports.setIconSize(QSize(15, 15))
            tb_ports.setFixedHeight(34)
            tb_ports.setCursor(Qt.CursorShape.PointingHandCursor)
            tb_ports.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            tb_ports.clicked.connect(lambda _ch=False: self._switch_main_tab(0))

            tb_lay = QHBoxLayout(tb_ports)
            tb_lay.setContentsMargins(0, 0, 6, 0)
            tb_lay.setSpacing(0)
            tb_lay.addStretch(1)
            plus_btn = QPushButton("", tb_ports)
            plus_btn.setObjectName("appNavPlusBtn")
            plus_btn.setFixedSize(22, 22)
            plus_btn.setIcon(self.icons["nav_plus_green"])
            plus_btn.setIconSize(QSize(12, 12))
            plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            plus_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            plus_btn.clicked.connect(lambda _ch=False: self.open_add_dialog("port"))
            tb_lay.addWidget(plus_btn, 0, Qt.AlignmentFlag.AlignVCenter)

            self.tab_group.addButton(tb_ports, 0)
            self.tabs_bar_layout.addWidget(tb_ports)
            self.tab_buttons.append(tb_ports)
            self.tab_buttons[0].setChecked(True)
            sb_lay.addLayout(self.tabs_bar_layout)

            sb_lay.addStretch(1)

            # Bottom of sidebar: Settings button (opens modal overlay on top of window)
            sb_sep_bot = QFrame(self.app_sidebar)
            sb_sep_bot.setObjectName("settingsSep")
            sb_sep_bot.setFrameShape(QFrame.Shape.HLine)
            sb_lay.addWidget(sb_sep_bot)

            self.btn_open_settings = QPushButton("", self.app_sidebar)
            self.btn_open_settings.setObjectName("appNavBtn")
            self.btn_open_settings.setIcon(self.icons["settings"])
            self.btn_open_settings.setIconSize(QSize(15, 15))
            self.btn_open_settings.setFixedHeight(34)
            self.btn_open_settings.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_open_settings.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_open_settings.clicked.connect(lambda: self.open_settings_overlay(0))
            sb_lay.addWidget(self.btn_open_settings)

            shell.addWidget(self.app_sidebar)

            # --- RIGHT MAIN AREA (Top Bar + Vertical Splitter [Main Card + Log Card]) ---
            right_wrap = QWidget(central)
            root = QVBoxLayout(right_wrap)
            root.setContentsMargins(10, 8, 10, 6)
            root.setSpacing(8)
            shell.addWidget(right_wrap, 1)

            # --- COMPACT TOP BAR ---
            hdr_row = QHBoxLayout()
            hdr_row.setSpacing(8)

            self.lbl_active_section = QLabel("", right_wrap)
            self.lbl_active_section.setObjectName("activeSectionLbl")
            hdr_row.addWidget(self.lbl_active_section, 1)

            right_hdr = QHBoxLayout()
            right_hdr.setSpacing(6)
            right_hdr.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

            self.btn_hdr_cloud_pull = QPushButton("", right_wrap)
            self.btn_hdr_cloud_pull.setObjectName("hdrActBtn")
            self.btn_hdr_cloud_pull.setFixedSize(30, 30)
            self.btn_hdr_cloud_pull.setIconSize(QSize(19, 19))
            self.btn_hdr_cloud_pull.setIcon(self.icons["act_cloud_pull"])
            self.btn_hdr_cloud_pull.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_hdr_cloud_pull.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_hdr_cloud_pull.clicked.connect(self._on_header_cloud_pull_clicked)

            self.btn_hdr_cloud_push = QPushButton("", right_wrap)
            self.btn_hdr_cloud_push.setObjectName("hdrActBtn")
            self.btn_hdr_cloud_push.setFixedSize(30, 30)
            self.btn_hdr_cloud_push.setIconSize(QSize(19, 19))
            self.btn_hdr_cloud_push.setIcon(self.icons["act_cloud_push"])
            self.btn_hdr_cloud_push.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_hdr_cloud_push.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_hdr_cloud_push.clicked.connect(self._on_header_cloud_push_clicked)

            self.btn_start = QPushButton("", right_wrap)
            self.btn_start.setObjectName("hdrActPlay")
            self.btn_start.setFixedSize(30, 30)
            self.btn_start.setIconSize(QSize(17, 17))
            self.btn_start.setIcon(self.icons["act_play"])
            self.btn_start.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_start.clicked.connect(self.start_engine_action)

            self.btn_stop = QPushButton("", right_wrap)
            self.btn_stop.setObjectName("hdrActStop")
            self.btn_stop.setFixedSize(30, 30)
            self.btn_stop.setIconSize(QSize(16, 16))
            self.btn_stop.setIcon(self.icons["act_stop"])
            self.btn_stop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_stop.clicked.connect(self.stop_engine_action)

            self.btn_sync = QPushButton("", right_wrap)
            self.btn_sync.setObjectName("hdrActBtn")
            self.btn_sync.setFixedSize(30, 30)
            self.btn_sync.setIconSize(QSize(17, 17))
            self.btn_sync.setIcon(self.icons["act_sync"])
            self.btn_sync.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_sync.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_sync.clicked.connect(lambda: self.run_bg(ctrl.sync_subscriptions))

            self.btn_ping = QPushButton("", right_wrap)
            self.btn_ping.setObjectName("hdrActBtn")
            self.btn_ping.setFixedSize(30, 30)
            self.btn_ping.setIconSize(QSize(18, 18))
            self.btn_ping.setIcon(self.icons["act_ping_t"])
            self.btn_ping.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_ping.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_ping.clicked.connect(self.smart_ping)

            for b in (
                self.btn_hdr_cloud_pull,
                self.btn_hdr_cloud_push,
                self.btn_start,
                self.btn_stop,
                self.btn_sync,
                self.btn_ping,
            ):
                right_hdr.addWidget(b)

            right_hdr.addSpacing(4)

            self.btn_update = QPushButton("", right_wrap)
            self.btn_update.setObjectName("btnUpdateIdle")
            self.btn_update.setFixedSize(30, 30)
            self.btn_update.setIconSize(QSize(22, 22))
            self.btn_update.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_update.setEnabled(False)
            self.btn_update.clicked.connect(self.open_updates_dialog)
            right_hdr.addWidget(self.btn_update)

            self.btn_lang = QPushButton("En / 中文  ▾", right_wrap)
            self.btn_lang.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_lang.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_lang.setFixedHeight(30)
            self.btn_lang.clicked.connect(self._open_lang_menu)
            right_hdr.addWidget(self.btn_lang)

            self.btn_theme = QPushButton("", right_wrap)
            self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_theme.setFixedSize(34, 30)
            self.btn_theme.setIconSize(QSize(16, 16))
            self.btn_theme.clicked.connect(self.toggle_theme)
            right_hdr.addWidget(self.btn_theme)

            self.btn_github = QPushButton("", right_wrap)
            self.btn_github.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_github.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_github.setFixedSize(34, 30)
            self.btn_github.setIconSize(QSize(17, 17))
            self.btn_github.clicked.connect(self._on_header_github_clicked)
            right_hdr.addWidget(self.btn_github)

            hdr_row.addLayout(right_hdr)
            root.addLayout(hdr_row)

            # --- VERTICAL SPLITTER: TOP (MAIN CARD) + BOTTOM LOG CARD ---
            self.v_splitter = ThemedSplitter(Qt.Orientation.Vertical, right_wrap)
            self.v_splitter.setHandleWidth(10)
            self.v_splitter.setChildrenCollapsible(False)
            self.v_splitter.setOpaqueResize(True)

            # Main page container (Main Card)
            top_wrap = QWidget(right_wrap)
            self.top_wrap = top_wrap
            top_wrap.setMinimumHeight(64)
            top_lay = QVBoxLayout(top_wrap)
            top_lay.setContentsMargins(0, 0, 0, 0)
            top_lay.setSpacing(0)

            # Card 1: Ports / Subs / Modules content
            self.main_card = QFrame(top_wrap)
            self.main_card.setObjectName("card")
            self.main_card.setMinimumHeight(62)
            mc_lay = QVBoxLayout(self.main_card)
            mc_lay.setContentsMargins(10, 10, 10, 10)
            mc_lay.setSpacing(6)

            # Stacked Pages inside Main Card
            self.main_stack = QStackedWidget(self.main_card)
            self.main_stack.setMinimumHeight(0)

            # Page 0: Ports Table (delegate-backed, zero child item widgets)
            self.ports_tree = PortsTreeWidget(self.main_card)
            self.ports_tree.dark_mode = self.theme_mode == "dark"
            self.ports_tree._on_toggle_cb = self._toggle_port_switch
            self.ports_tree._on_qr_cb = self._open_port_qr_by_id
            self.ports_tree._on_pick_srv_cb = self._open_port_server_menu_by_id
            self.ports_tree.setMinimumHeight(0)
            self.ports_tree.setColumnCount(7)
            self.ports_tree.setRootIsDecorated(False)
            self.ports_tree.setAlternatingRowColors(True)
            self.ports_tree.setUniformRowHeights(True)
            self.ports_tree.setSortingEnabled(True)
            self.ports_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            self.ports_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.ports_tree.customContextMenuRequested.connect(self._on_ports_context_menu)
            self.ports_tree.itemSelectionChanged.connect(self._on_ports_selected)
            self.ports_tree.itemDoubleClicked.connect(self._on_ports_double_click)
            self._bind_delete_shortcuts(self.ports_tree, self.delete_selected_ports)

            hdr = self.ports_tree.header()
            hdr.setSectionsMovable(False)
            hdr.setStretchLastSection(True)
            hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
            self.ports_tree.setColumnWidth(0, 62)
            self.ports_tree.setColumnWidth(1, 205)
            self.ports_tree.setColumnWidth(2, 115)
            self.ports_tree.setColumnWidth(3, 240)
            self.ports_tree.setColumnWidth(4, 125)
            self.ports_tree.setColumnWidth(5, 72)
            self.ports_tree.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
            hdr.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)

            self._build_tab_subs()
            self._build_tab_settings()
            self._build_module_overlay()

            self.main_stack.addWidget(self.ports_tree)
            mc_lay.addWidget(self.main_stack, 1)

            top_lay.addWidget(self.main_card, 1)
            self.v_splitter.addWidget(top_wrap)

            # --- BOTTOM CARD: LOG CONSOLE (visible in every tab; click title for full-screen) ---
            self._build_log_card()
            self.v_splitter.addWidget(self.log_card)
            self.v_splitter.setSizes([430, 175])
            root.addWidget(self.v_splitter, 1)

            self.btn_footer_path = None
            self.status_msg_lbl = None
            self._apply_hand_cursors(self)

        def _style_menu_tree(self, menu: QMenu) -> None:
            # Keep native OS menus (macOS NSMenu / Windows 11 menu) untouched.
            menu.setCursor(Qt.CursorShape.PointingHandCursor)
            for act in menu.actions():
                sub = act.menu()
                if sub is not None:
                    self._style_menu_tree(sub)

        def _make_menu(self, parent: QWidget | None = None) -> QMenu:
            return QMenu(parent or self)

        def _invalidate_table_caches(self) -> None:
            self._last_ports_sig = None
            self._last_profs_sig = None
            self._last_subs_sig = None

        def _exec_menu(self, menu: QMenu, global_pos: Any) -> None:
            if self._menu_open:
                menu.deleteLater()
                return

            def _run() -> None:
                if self._menu_open:
                    menu.deleteLater()
                    return
                self._menu_open = True
                was_active = hasattr(self, "poll_timer") and self.poll_timer.isActive()
                if was_active:
                    self.poll_timer.stop()
                try:
                    self._style_menu_tree(menu)
                    menu.exec(global_pos)
                finally:
                    self._menu_open = False
                    if was_active and not self._force_quit:
                        self.poll_timer.start(2200)
                    menu.deleteLater()

            # Defer to next event-loop tick so QPushButton finishes mouseUp before modal menu tracking
            QTimer.singleShot(0, _run)

        def _style_combo(self, combo: QComboBox) -> None:
            combo.setCursor(Qt.CursorShape.PointingHandCursor)
            view = combo.view()
            if view is not None:
                view.setCursor(Qt.CursorShape.PointingHandCursor)
                if view.viewport() is not None:
                    view.viewport().setCursor(Qt.CursorShape.PointingHandCursor)

        def _open_lang_menu(self) -> None:
            menu = QMenu(self)
            for code, _short in LANGUAGES:
                act = menu.addAction(LANG_DISPLAY_NAMES.get(code, code))
                act.setCheckable(True)
                act.setChecked(code == self.lang_code)
                act.triggered.connect(lambda _ch=False, c=code: self.set_language(c))
            self._exec_menu(menu, self.btn_lang.mapToGlobal(self.btn_lang.rect().bottomLeft()))

        def _apply_hand_cursors(self, root: QWidget) -> None:
            """Same hand cursor behaviour as Agy Unlock (cursor='hand2')."""
            for widget in root.findChildren(QAbstractButton):
                widget.setCursor(Qt.CursorShape.PointingHandCursor)
            for widget in root.findChildren(QComboBox):
                widget.setCursor(Qt.CursorShape.PointingHandCursor)

        def _set_btn_enabled(self, btn: QAbstractButton, enabled: bool) -> None:
            btn.setEnabled(enabled)
            btn.setCursor(
                Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor
            )

        def _update_active_section_title(self) -> None:
            if not hasattr(self, "lbl_active_section"):
                return
            idx = self.main_stack.currentIndex()
            if idx == 0:
                self.lbl_active_section.setText(self.t("menu_ports"))
            else:
                w = self.main_stack.widget(idx)
                if isinstance(w, ExtensionTabWidget):
                    mod = plugin_mgr.get_module(w.mod_id)
                    title = localize_text(mod.get("name"), self.lang_code) if mod else w.mod_id
                    self.lbl_active_section.setText(title or w.mod_id)

        def _switch_main_tab(self, idx: int) -> None:
            if idx == 0 and self._ports_dirty:
                self._ports_dirty = False
                self.render_ports_table()
            self.main_stack.setCurrentIndex(idx)
            self._update_active_section_title()
            w = self.main_stack.widget(idx)
            if isinstance(w, ExtensionTabWidget):
                w.ensure_initial_refresh()

        def _set_status_filter(self, st_key: str) -> None:
            self.filter_status = st_key
            self.filter_group = "__all__"
            self.filter_proto = "__all__"
            self.refresh_ui()

        def _bind_delete_shortcuts(self, widget: QWidget, callback: Any) -> None:
            for key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                sc = QShortcut(QKeySequence(key), widget)
                sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                sc.activated.connect(callback)

        def _build_tab_settings(self) -> None:
            # Antigravity-style modal Settings overlay on top of the main window
            self.settings_overlay = SettingsOverlay(self, dark_mode=(self.theme_mode == "dark"))
            ov_lay = QVBoxLayout(self.settings_overlay)
            ov_lay.setContentsMargins(36, 28, 36, 28)
            ov_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

            self.settings_modal = QFrame(self.settings_overlay)
            self.settings_modal.setObjectName("settingsModal")
            self.settings_modal.setMinimumSize(640, 440)
            self.settings_modal.setMaximumSize(860, 580)
            self.settings_modal.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self.settings_overlay.modal_card = self.settings_modal
            ov_lay.addWidget(self.settings_modal)

            self.page_settings_scroll = self.settings_modal
            root_lay = QHBoxLayout(self.settings_modal)
            root_lay.setContentsMargins(0, 0, 0, 0)
            root_lay.setSpacing(0)

            # --- Left Navigation Sidebar inside Settings Modal ---
            self.settings_sidebar = QFrame(self.settings_modal)
            self.settings_sidebar.setObjectName("settingsSidebar")
            self.settings_sidebar.setFixedWidth(190)
            nav_lay = QVBoxLayout(self.settings_sidebar)
            nav_lay.setContentsMargins(10, 12, 10, 10)
            nav_lay.setSpacing(4)

            self.lbl_set_nav_sec = QLabel(self.settings_sidebar)
            self.lbl_set_nav_sec.setObjectName("settingsNavSection")
            nav_lay.addWidget(self.lbl_set_nav_sec)

            self.settings_nav_group = QButtonGroup(self)
            self.settings_nav_group.setExclusive(True)
            self.settings_nav_btns: list[QPushButton] = []

            nb_gen = QPushButton("", self.settings_sidebar)
            nb_gen.setObjectName("settingsNavBtn")
            nb_gen.setCheckable(True)
            nb_gen.setIcon(self.icons["settings"])
            nb_gen.setIconSize(QSize(15, 15))
            nb_gen.setFixedHeight(32)
            nb_gen.setCursor(Qt.CursorShape.PointingHandCursor)
            nb_gen.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            nb_gen.clicked.connect(lambda: self._switch_settings_section(0))
            self.settings_nav_group.addButton(nb_gen, 0)
            nav_lay.addWidget(nb_gen)

            nb_subs = QPushButton("", self.settings_sidebar)
            nb_subs.setObjectName("settingsNavBtn")
            nb_subs.setCheckable(True)
            nb_subs.setIcon(self.icons["subs"])
            nb_subs.setIconSize(QSize(15, 15))
            nb_subs.setFixedHeight(32)
            nb_subs.setCursor(Qt.CursorShape.PointingHandCursor)
            nb_subs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            nb_subs.clicked.connect(lambda: self._switch_settings_section(3))
            self.settings_nav_group.addButton(nb_subs, 3)
            nav_lay.addWidget(nb_subs)

            nb_ext = QPushButton("", self.settings_sidebar)
            nb_ext.setObjectName("settingsNavBtn")
            nb_ext.setCheckable(True)
            nb_ext.setIcon(self.icons["servers"])
            nb_ext.setIconSize(QSize(15, 15))
            nb_ext.setFixedHeight(32)
            nb_ext.setCursor(Qt.CursorShape.PointingHandCursor)
            nb_ext.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            nb_ext.clicked.connect(lambda: self._switch_settings_section(2))
            self.settings_nav_group.addButton(nb_ext, 2)
            nav_lay.addWidget(nb_ext)

            nav_lay.addStretch(1)

            acc_sep = QFrame(self.settings_sidebar)
            acc_sep.setObjectName("settingsSep")
            acc_sep.setFrameShape(QFrame.Shape.HLine)
            nav_lay.addWidget(acc_sep)

            self.btn_set_account = QPushButton("", self.settings_sidebar)
            self.btn_set_account.setObjectName("settingsAccountBtn")
            self.btn_set_account.setCheckable(True)
            self.btn_set_account.setIconSize(QSize(18, 18))
            self.btn_set_account.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_set_account.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_set_account.clicked.connect(lambda: self._switch_settings_section(1))
            self.settings_nav_group.addButton(self.btn_set_account, 1)
            nav_lay.addWidget(self.btn_set_account)

            # Indexed by settings_stack page: 0=General, 1=Cloud(bottom account), 2=Modules, 3=Subscriptions
            self.settings_nav_btns = [nb_gen, self.btn_set_account, nb_ext, nb_subs]
            self.settings_nav_btns[0].setChecked(True)

            root_lay.addWidget(self.settings_sidebar)

            # --- Right Content Column (Close X button + Content Stack) ---
            right_col = QWidget(self.settings_modal)
            right_col.setStyleSheet("background: transparent;")
            rc_lay = QVBoxLayout(right_col)
            rc_lay.setContentsMargins(18, 10, 14, 12)
            rc_lay.setSpacing(4)

            close_bar = QHBoxLayout()
            close_bar.setContentsMargins(0, 0, 0, 0)
            close_bar.addStretch(1)
            self.btn_settings_close = QPushButton("✕", right_col)
            self.btn_settings_close.setObjectName("settingsCloseBtn")
            self.btn_settings_close.setFixedSize(28, 28)
            self.btn_settings_close.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_settings_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_settings_close.clicked.connect(self.close_settings_overlay)
            close_bar.addWidget(self.btn_settings_close)
            rc_lay.addLayout(close_bar)

            self.settings_stack = QStackedWidget(right_col)
            self.settings_stack.setMinimumHeight(0)
            rc_lay.addWidget(self.settings_stack, 1)
            root_lay.addWidget(right_col, 1)

            def _make_section_scroll() -> tuple[QScrollArea, QWidget, QVBoxLayout]:
                sa = QScrollArea(self.settings_stack)
                sa.setWidgetResizable(True)
                sa.setFrameShape(QFrame.Shape.NoFrame)
                sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                sa.setStyleSheet("QScrollArea { background: transparent; }")
                pg = QWidget()
                pg.setObjectName("settingsPage")
                pg.setStyleSheet("QWidget#settingsPage { background: transparent; }")
                sa.setWidget(pg)
                sa.viewport().setAutoFillBackground(False)
                v = QVBoxLayout(pg)
                v.setContentsMargins(4, 2, 8, 8)
                v.setSpacing(10)
                return sa, pg, v

            cur = store.get_settings()
            is_dark = self.theme_mode == "dark"

            # ===== Section 0: General =====
            sa_gen, pg_gen, gen_lay = _make_section_scroll()
            self.page_settings = pg_gen

            self.lbl_set_gen_title = QLabel(pg_gen)
            self.lbl_set_gen_title.setObjectName("settingsPageTitle")
            gen_lay.addWidget(self.lbl_set_gen_title)

            self.lbl_set_gen_desc = QLabel(pg_gen)
            self.lbl_set_gen_desc.setObjectName("settingsPageDesc")
            self.lbl_set_gen_desc.setWordWrap(True)
            gen_lay.addWidget(self.lbl_set_gen_desc)

            grp = QFrame(pg_gen)
            grp.setObjectName("settingsGroup")
            grp.setMaximumWidth(560)
            grp.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            glay = QVBoxLayout(grp)
            glay.setContentsMargins(14, 4, 14, 4)
            glay.setSpacing(0)

            def _add_sep() -> None:
                sep = QFrame(grp)
                sep.setObjectName("settingsSep")
                sep.setFrameShape(QFrame.Shape.HLine)
                glay.addWidget(sep)

            def _add_row(lbl_widget: QLabel, ctrl_widget: QWidget) -> None:
                row_w = QWidget(grp)
                row_w.setStyleSheet("background: transparent;")
                row_w.setFixedHeight(34)
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(12)
                lbl_widget.setStyleSheet("font-size: 12px;")
                rl.addWidget(lbl_widget, 1)
                rl.addWidget(ctrl_widget, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                glay.addWidget(row_w)

            self.lbl_set_core = QLabel(grp)
            self.set_core_cb = LiteComboBox(grp)
            self.set_core_cb.setFixedSize(150, 24)
            self.set_core_cb.addItems(["xray", "sing-box"])
            self.set_core_cb.setCurrentText(str(cur.get("core_engine") or "xray"))
            self._style_combo(self.set_core_cb)
            _add_row(self.lbl_set_core, self.set_core_cb)
            _add_sep()

            self.lbl_set_fp = QLabel(grp)
            self.set_fp_cb = LiteComboBox(grp)
            self.set_fp_cb.setFixedSize(150, 24)
            self.set_fp_cb.addItems(["ios", "chrome", "firefox", "link"])
            self.set_fp_cb.setCurrentText(str(cur.get("utls_fingerprint") or "ios"))
            self._style_combo(self.set_fp_cb)
            _add_row(self.lbl_set_fp, self.set_fp_cb)
            _add_sep()

            self.lbl_set_sync = QLabel(grp)
            self.set_sync_cb = PortToggleSwitch(bool(cur.get("sync_enabled", True)), dark_mode=is_dark, parent=grp)
            _add_row(self.lbl_set_sync, self.set_sync_cb)
            _add_sep()

            self.lbl_set_autostart = QLabel(grp)
            self.set_autostart_cb = PortToggleSwitch(bool(cur.get("autostart", False)), dark_mode=is_dark, parent=grp)
            _add_row(self.lbl_set_autostart, self.set_autostart_cb)
            _add_sep()

            self.lbl_set_upd = QLabel(grp)
            self.set_upd_cb = PortToggleSwitch(bool(cur.get("auto_check_updates", True)), dark_mode=is_dark, parent=grp)
            _add_row(self.lbl_set_upd, self.set_upd_cb)

            gen_lay.addWidget(grp)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(10)
            self.btn_set_save = QPushButton(pg_gen)
            self.btn_set_save.setObjectName("btnPrimary")
            self.btn_set_save.setFixedHeight(30)
            self.btn_set_save.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_set_save.clicked.connect(self._save_inline_settings)
            btn_row.addWidget(self.btn_set_save)
            self.lbl_set_saved = QLabel(pg_gen)
            self.lbl_set_saved.setObjectName("saveOkLbl")
            self.lbl_set_saved.hide()
            btn_row.addWidget(self.lbl_set_saved)
            btn_row.addStretch(1)
            gen_lay.addLayout(btn_row)
            gen_lay.addStretch(1)
            self.settings_stack.addWidget(sa_gen)

            # ===== Section 1: Cloud Sync (GitHub Secret Gist) =====
            sa_cloud, pg_cloud, cloud_page_lay = _make_section_scroll()

            self.lbl_cloud_title = QLabel(pg_cloud)
            self.lbl_cloud_title.setObjectName("settingsPageTitle")
            cloud_page_lay.addWidget(self.lbl_cloud_title)

            self.lbl_cloud_hint = QLabel(pg_cloud)
            self.lbl_cloud_hint.setObjectName("settingsPageDesc")
            self.lbl_cloud_hint.setWordWrap(True)
            cloud_page_lay.addWidget(self.lbl_cloud_hint)

            cloud_grp = QFrame(pg_cloud)
            self.cloud_grp = cloud_grp
            cloud_grp.setObjectName("settingsGroup")
            cloud_grp.setMaximumWidth(560)
            cloud_grp.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            cloud_lay = QVBoxLayout(cloud_grp)
            cloud_lay.setContentsMargins(14, 12, 14, 12)
            cloud_lay.setSpacing(10)

            cloud_hdr_row = QHBoxLayout()
            cloud_hdr_row.setSpacing(8)
            self.lbl_cloud_badge = QLabel(cloud_grp)
            self.lbl_cloud_badge.setStyleSheet("font-size: 12px; font-weight: 700;")
            cloud_hdr_row.addWidget(self.lbl_cloud_badge, 1)
            self.lbl_cloud_meta = QLabel("", cloud_grp)
            self.lbl_cloud_meta.setObjectName("hintLbl")
            self.lbl_cloud_meta.hide()
            cloud_hdr_row.addWidget(self.lbl_cloud_meta, 0, Qt.AlignmentFlag.AlignRight)
            cloud_lay.addLayout(cloud_hdr_row)

            cloud_auth_row = QHBoxLayout()
            cloud_auth_row.setSpacing(8)
            self.btn_cloud_login = QPushButton(cloud_grp)
            self.btn_cloud_login.setObjectName("btnPrimary")
            self.btn_cloud_login.setFixedHeight(30)
            self.btn_cloud_login.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_cloud_login.clicked.connect(self._on_cloud_login_clicked)
            cloud_auth_row.addWidget(self.btn_cloud_login)

            self.btn_cloud_pat = QPushButton(cloud_grp)
            self.btn_cloud_pat.setFixedHeight(30)
            self.btn_cloud_pat.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_cloud_pat.clicked.connect(self._on_cloud_pat_clicked)
            cloud_auth_row.addWidget(self.btn_cloud_pat)

            self.btn_cloud_logout = QPushButton(cloud_grp)
            self.btn_cloud_logout.setFixedHeight(30)
            self.btn_cloud_logout.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_cloud_logout.clicked.connect(self._on_cloud_logout_clicked)
            cloud_auth_row.addWidget(self.btn_cloud_logout)
            cloud_auth_row.addStretch(1)
            cloud_lay.addLayout(cloud_auth_row)

            self.cloud_actions_box = QWidget(cloud_grp)
            self.cloud_actions_box.setStyleSheet("background: transparent;")
            self.cloud_actions_box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            ca_lay = QVBoxLayout(self.cloud_actions_box)
            ca_lay.setContentsMargins(0, 2, 0, 0)
            ca_lay.setSpacing(10)

            cloud_sep = QFrame(self.cloud_actions_box)
            cloud_sep.setObjectName("settingsSep")
            cloud_sep.setFrameShape(QFrame.Shape.HLine)
            ca_lay.addWidget(cloud_sep)

            enc_row_w = QWidget(self.cloud_actions_box)
            enc_row_w.setStyleSheet("background: transparent;")
            enc_row_w.setFixedHeight(28)
            enc_row = QHBoxLayout(enc_row_w)
            enc_row.setContentsMargins(0, 0, 0, 0)
            enc_row.setSpacing(12)
            self.lbl_cloud_enc = QLabel(enc_row_w)
            self.lbl_cloud_enc.setStyleSheet("font-size: 12px;")
            self.cloud_enc_cb = PortToggleSwitch(
                bool(cur.get("cloud_use_encryption", False)),
                dark_mode=is_dark,
                parent=enc_row_w,
            )
            self.cloud_enc_cb.toggled.connect(self._on_cloud_enc_toggled)
            enc_row.addWidget(self.lbl_cloud_enc, 1)
            enc_row.addWidget(self.cloud_enc_cb, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            ca_lay.addWidget(enc_row_w)

            ports_sync_row_w = QWidget(self.cloud_actions_box)
            ports_sync_row_w.setStyleSheet("background: transparent;")
            ports_sync_row_w.setFixedHeight(28)
            ps_row = QHBoxLayout(ports_sync_row_w)
            ps_row.setContentsMargins(0, 0, 0, 0)
            ps_row.setSpacing(12)
            self.lbl_cloud_sync_ports = QLabel(ports_sync_row_w)
            self.lbl_cloud_sync_ports.setStyleSheet("font-size: 12px;")
            self.cloud_sync_ports_cb = PortToggleSwitch(
                bool(cur.get("cloud_sync_ports", False)),
                dark_mode=is_dark,
                parent=ports_sync_row_w,
            )
            self.cloud_sync_ports_cb.toggled.connect(
                lambda checked: store.update_settings({"cloud_sync_ports": bool(checked)})
            )
            ps_row.addWidget(self.lbl_cloud_sync_ports, 1)
            ps_row.addWidget(self.cloud_sync_ports_cb, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            ca_lay.addWidget(ports_sync_row_w)

            sync_btn_row = QHBoxLayout()
            sync_btn_row.setSpacing(8)
            self.btn_cloud_push = QPushButton(self.cloud_actions_box)
            self.btn_cloud_push.setObjectName("btnPrimary")
            self.btn_cloud_push.setFixedHeight(30)
            self.btn_cloud_push.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_cloud_push.clicked.connect(lambda: self._on_cloud_push_clicked(force=False))
            sync_btn_row.addWidget(self.btn_cloud_push)

            self.btn_cloud_pull = QPushButton(self.cloud_actions_box)
            self.btn_cloud_pull.setFixedHeight(30)
            self.btn_cloud_pull.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_cloud_pull.clicked.connect(self._on_cloud_pull_clicked)
            sync_btn_row.addWidget(self.btn_cloud_pull)
            sync_btn_row.addStretch(1)
            ca_lay.addLayout(sync_btn_row)

            cloud_lay.addWidget(self.cloud_actions_box)

            self.lbl_cloud_status = QLabel("", cloud_grp)
            self.lbl_cloud_status.setObjectName("hintLbl")
            self.lbl_cloud_status.setWordWrap(True)
            self.lbl_cloud_status.hide()
            cloud_lay.addWidget(self.lbl_cloud_status)

            cloud_page_lay.addWidget(cloud_grp)
            cloud_page_lay.addStretch(1)
            self.settings_stack.addWidget(sa_cloud)

            # ===== Section 2: Extensions / Modules =====
            sa_ext, pg_ext, ext_page_lay = _make_section_scroll()

            self.lbl_ext_title = QLabel(pg_ext)
            self.lbl_ext_title.setObjectName("settingsPageTitle")
            ext_page_lay.addWidget(self.lbl_ext_title)

            self.lbl_ext_hint = QLabel(pg_ext)
            self.lbl_ext_hint.setObjectName("settingsPageDesc")
            self.lbl_ext_hint.setWordWrap(True)
            ext_page_lay.addWidget(self.lbl_ext_hint)

            ext_grp = QFrame(pg_ext)
            ext_grp.setObjectName("settingsGroup")
            ext_grp.setMaximumWidth(560)
            ext_grp.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            ext_lay = QVBoxLayout(ext_grp)
            ext_lay.setContentsMargins(14, 12, 14, 12)
            ext_lay.setSpacing(8)

            ext_input_row = QHBoxLayout()
            ext_input_row.setSpacing(6)
            self.ext_key_input = QLineEdit(ext_grp)
            self.ext_key_input.returnPressed.connect(self._on_ext_add_clicked)
            ext_input_row.addWidget(self.ext_key_input, 1)
            self.btn_ext_add = QPushButton(ext_grp)
            self.btn_ext_add.setObjectName("btnPrimary")
            self.btn_ext_add.setFixedHeight(28)
            self.btn_ext_add.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_ext_add.clicked.connect(self._on_ext_add_clicked)
            ext_input_row.addWidget(self.btn_ext_add)
            ext_lay.addLayout(ext_input_row)

            self.lbl_ext_status = QLabel("", ext_grp)
            self.lbl_ext_status.setObjectName("hintLbl")
            self.lbl_ext_status.setWordWrap(True)
            self.lbl_ext_status.hide()
            ext_lay.addWidget(self.lbl_ext_status)

            self.ext_list_container = QWidget(ext_grp)
            self.ext_list_container.setStyleSheet("background: transparent;")
            self.ext_list_layout = QVBoxLayout(self.ext_list_container)
            self.ext_list_layout.setContentsMargins(0, 2, 0, 0)
            self.ext_list_layout.setSpacing(6)
            ext_lay.addWidget(self.ext_list_container)

            ext_page_lay.addWidget(ext_grp)
            ext_page_lay.addStretch(1)
            self.settings_stack.addWidget(sa_ext)

            # ===== Section 3: Subscriptions =====
            pg_subs_wrap = QWidget(self.settings_stack)
            pg_subs_wrap.setStyleSheet("background: transparent;")
            subs_wrap_lay = QVBoxLayout(pg_subs_wrap)
            subs_wrap_lay.setContentsMargins(4, 0, 4, 4)
            subs_wrap_lay.setSpacing(6)
            self.lbl_set_subs_title = QLabel(pg_subs_wrap)
            self.lbl_set_subs_title.setObjectName("settingsPageTitle")
            subs_wrap_lay.addWidget(self.lbl_set_subs_title)
            self.page_subs.setParent(pg_subs_wrap)
            self.page_subs.setMinimumHeight(0)
            subs_wrap_lay.addWidget(self.page_subs, 1)
            self.settings_stack.addWidget(pg_subs_wrap)

        def _switch_settings_section(self, idx: int) -> None:
            if not hasattr(self, "settings_stack"):
                return
            if 0 <= idx < self.settings_stack.count():
                if idx == 3 and self.settings_stack.currentIndex() == 3 and hasattr(self, "subs_stack"):
                    if self.subs_stack.currentIndex() != 0:
                        self._close_sub_servers()
                self.settings_stack.setCurrentIndex(idx)
                if idx < len(self.settings_nav_btns):
                    self.settings_nav_btns[idx].setChecked(True)
                if idx == 3 and hasattr(self, "subs_stack"):
                    if self.subs_stack.currentIndex() == 0 and self._subs_dirty:
                        self._subs_dirty = False
                        self.render_subs_table()
                    elif self.subs_stack.currentIndex() == 1 and self._profs_dirty:
                        self._profs_dirty = False
                        self.render_profiles_table()

        def _build_module_overlay(self) -> None:
            """Modal overlay for installed extension modules (e.g. Unlocker), styled like Settings overlay."""
            self.module_overlay = SettingsOverlay(self, dark_mode=(self.theme_mode == "dark"))
            ov_lay = QVBoxLayout(self.module_overlay)
            ov_lay.setContentsMargins(32, 24, 32, 24)
            ov_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

            self.module_modal = QFrame(self.module_overlay)
            self.module_modal.setObjectName("settingsModal")
            self.module_modal.setMinimumSize(660, 460)
            self.module_modal.setMaximumSize(920, 620)
            self.module_modal.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self.module_overlay.modal_card = self.module_modal
            ov_lay.addWidget(self.module_modal)

            mlay = QVBoxLayout(self.module_modal)
            mlay.setContentsMargins(16, 10, 14, 14)
            mlay.setSpacing(6)

            hdr = QHBoxLayout()
            hdr.setContentsMargins(2, 0, 0, 0)
            hdr.setSpacing(8)
            self.lbl_module_modal_title = QLabel("", self.module_modal)
            self.lbl_module_modal_title.setObjectName("settingsPageTitle")
            hdr.addWidget(self.lbl_module_modal_title, 1)

            self.btn_module_close = QPushButton("✕", self.module_modal)
            self.btn_module_close.setObjectName("settingsCloseBtn")
            self.btn_module_close.setFixedSize(28, 28)
            self.btn_module_close.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_module_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_module_close.clicked.connect(self.close_module_overlay)
            hdr.addWidget(self.btn_module_close)
            mlay.addLayout(hdr)

            sep = QFrame(self.module_modal)
            sep.setObjectName("settingsSep")
            sep.setFrameShape(QFrame.Shape.HLine)
            mlay.addWidget(sep)

            self.module_stack = QStackedWidget(self.module_modal)
            self.module_stack.setMinimumHeight(0)
            mlay.addWidget(self.module_stack, 1)

        def open_settings_overlay(self, section: int | None = None) -> None:
            if not hasattr(self, "settings_overlay"):
                return
            self.close_module_overlay()
            if section is not None:
                self._switch_settings_section(section)
            self._refresh_cloud_ui()
            self.settings_overlay.dark_mode = self.theme_mode == "dark"
            self.settings_overlay.setGeometry(self.rect())
            self.settings_overlay.show()
            self.settings_overlay.raise_()

        def close_settings_overlay(self) -> None:
            if hasattr(self, "settings_overlay"):
                self.settings_overlay.hide()

        def close_module_overlay(self) -> None:
            if hasattr(self, "module_overlay"):
                self.module_overlay.hide()

        def _rebuild_extension_tabs(self, select_mod_id: str | None = None) -> None:
            prev_mod_id: str | None = None
            if hasattr(self, "module_overlay") and self.module_overlay.isVisible():
                cur_w = self.module_stack.currentWidget()
                if isinstance(cur_w, ExtensionTabWidget):
                    prev_mod_id = cur_w.mod_id

            for entry in list(self.ext_tabs.values()):
                btn = entry.get("btn")
                page = entry.get("page")
                if btn is not None:
                    self.tabs_bar_layout.removeWidget(btn)
                    btn.deleteLater()
                if page is not None:
                    self.module_stack.removeWidget(page)
                    page.deleteLater()
            self.ext_tabs.clear()

            modules = plugin_mgr.list_modules()
            for mod in modules:
                mod_id = str(mod.get("id") or "")
                if not mod_id:
                    continue
                page = ExtensionTabWidget(self, mod)
                page.setMinimumHeight(0)
                self.module_stack.addWidget(page)

                tab_label = localize_text(mod.get("name"), self.lang_code) or mod_id
                btn = QPushButton(tab_label, self.app_sidebar)
                btn.setObjectName("appNavBtn")
                btn.setIcon(self.icons["lock_lan"])
                btn.setIconSize(QSize(15, 15))
                btn.setFixedHeight(34)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                btn.clicked.connect(lambda _ch=False, mid=mod_id: self._open_ext_tab(mid))
                self.tabs_bar_layout.addWidget(btn)

                self.ext_tabs[mod_id] = {"btn": btn, "page": page}

            self._render_ext_settings_list()
            self._apply_hand_cursors(self.app_sidebar)

            target_id = select_mod_id or prev_mod_id
            if target_id and target_id in self.ext_tabs:
                self._open_ext_tab(target_id)
            elif prev_mod_id is not None:
                self.close_module_overlay()

        def _open_ext_tab(self, mod_id: str) -> None:
            entry = self.ext_tabs.get(mod_id)
            if not entry:
                return
            self.close_settings_overlay()
            page = entry["page"]
            idx = self.module_stack.indexOf(page)
            if idx >= 0:
                mod = plugin_mgr.get_module(mod_id)
                title = localize_text(mod.get("name"), self.lang_code) if mod else mod_id
                self.lbl_module_modal_title.setText(title or mod_id)
                self.module_stack.setCurrentIndex(idx)
                page.ensure_initial_refresh()
                self.module_overlay.dark_mode = self.theme_mode == "dark"
                self.module_overlay.setGeometry(self.rect())
                self.module_overlay.show()
                self.module_overlay.raise_()

        def _render_ext_settings_list(self) -> None:
            if not hasattr(self, "ext_list_layout"):
                return
            while self.ext_list_layout.count():
                item = self.ext_list_layout.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()

            modules = plugin_mgr.list_modules()
            if not modules:
                lbl = QLabel(self.t("ext_empty"), self.ext_list_container)
                lbl.setObjectName("hintLbl")
                self.ext_list_layout.addWidget(lbl)
                return

            for mod in modules:
                mod_id = str(mod.get("id") or "")
                mod_name = localize_text(mod.get("name"), self.lang_code) or mod_id
                ver = str(mod.get("version") or "")
                row_w = QWidget(self.ext_list_container)
                row_w.setStyleSheet("background: transparent;")
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(0, 2, 0, 2)
                rl.setSpacing(6)

                name_lbl = QLabel(f"{mod_name}  ({ver})" if ver else mod_name, row_w)
                name_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
                rl.addWidget(name_lbl, 1)

                btn_open = QPushButton(self.t("ext_btn_open"), row_w)
                btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_open.clicked.connect(lambda _ch=False, mid=mod_id: self._open_ext_tab(mid))
                rl.addWidget(btn_open)

                btn_upd = QPushButton(self.t("ext_btn_update"), row_w)
                btn_upd.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_upd.clicked.connect(lambda _ch=False, mid=mod_id: self._on_ext_update_clicked(mid))
                rl.addWidget(btn_upd)

                btn_rem = QPushButton(self.t("ext_btn_remove"), row_w)
                btn_rem.setObjectName("btnDanger")
                btn_rem.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_rem.clicked.connect(lambda _ch=False, mid=mod_id: self._on_ext_remove_clicked(mid))
                rl.addWidget(btn_rem)

                self.ext_list_layout.addWidget(row_w)

        def _set_ext_status(self, text: str) -> None:
            if not hasattr(self, "lbl_ext_status"):
                return
            if text:
                self.lbl_ext_status.setText(text)
                self.lbl_ext_status.show()
            else:
                self.lbl_ext_status.hide()

        def _on_ext_add_clicked(self) -> None:
            key = self.ext_key_input.text().strip()
            if not key:
                return
            self.btn_ext_add.setEnabled(False)
            self._set_ext_status(self.t("ext_installing"))

            def _work() -> dict[str, Any]:
                targets = ctrl.get_active_proxy_targets()
                proxy_target = targets[0] if targets else None
                return plugin_mgr.install_or_update_module(key, proxy_port=proxy_target)

            def _done(res: Any, err: Any) -> None:
                self.btn_ext_add.setEnabled(True)
                if err or not isinstance(res, dict):
                    msg = self.t("ext_invalid_key", err=str(err or "error"))
                    self._set_ext_status(msg)
                    self.set_status(msg)
                    return
                self.ext_key_input.clear()
                m_id = str(res.get("id") or "")
                m_name = localize_text(res.get("name"), self.lang_code) or m_id
                m_ver = str(res.get("version") or "")
                ok_msg = self.t("ext_installed", name=m_name, ver=m_ver)
                self._set_ext_status(f"✓ {ok_msg}")
                self.set_status(ok_msg)
                self._rebuild_extension_tabs(select_mod_id=m_id)

            self.run_bg(_work, _done)

        def _on_ext_update_clicked(self, mod_id: str) -> None:
            self._set_ext_status(self.t("ext_checking"))
            entry = self.ext_tabs.get(mod_id)
            if entry and isinstance(entry.get("page"), ExtensionTabWidget):
                entry["page"].append_log(self.t("ext_checking"))

            def _work() -> dict[str, Any]:
                targets = ctrl.get_active_proxy_targets()
                proxy_target = targets[0] if targets else None
                chk = plugin_mgr.check_module_update(mod_id, proxy_port=proxy_target)
                if not chk.get("has_update"):
                    return {"status": "up_to_date", "version": chk.get("current_version") or ""}
                rec = plugin_mgr.install_or_update_module(mod_id, proxy_port=proxy_target)
                return {"status": "updated", "record": rec}

            def _done(res: Any, err: Any) -> None:
                if err or not isinstance(res, dict):
                    msg = f"{self.t('msg_error')}: {err or 'error'}"
                    self._set_ext_status(msg)
                    self.set_status(msg)
                    return
                if res.get("status") == "up_to_date":
                    msg = self.t("ext_up_to_date", ver=str(res.get("version") or ""))
                    self._set_ext_status(f"✓ {msg}")
                    self.set_status(msg)
                    cur_entry = self.ext_tabs.get(mod_id)
                    if cur_entry and isinstance(cur_entry.get("page"), ExtensionTabWidget):
                        cur_entry["page"].append_log(f"✓ {msg}")
                    return
                rec = res.get("record") or {}
                m_name = localize_text(rec.get("name"), self.lang_code) or mod_id
                m_ver = str(rec.get("version") or "")
                msg = self.t("ext_updated", name=m_name, ver=m_ver)
                self._set_ext_status(f"✓ {msg}")
                self.set_status(msg)
                self._rebuild_extension_tabs(select_mod_id=mod_id)

            self.run_bg(_work, _done)

        def _on_ext_remove_clicked(self, mod_id: str) -> None:
            mod = plugin_mgr.get_module(mod_id)
            if not mod:
                return
            m_name = localize_text(mod.get("name"), self.lang_code) or mod_id
            ans = QMessageBox.question(
                self,
                self.t("ext_title"),
                self.t("ext_confirm_remove", name=m_name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            plugin_mgr.uninstall_module(mod_id)
            msg = self.t("ext_removed", name=m_name)
            self._set_ext_status(msg)
            self.set_status(msg)
            self._rebuild_extension_tabs()

        def _get_cloud_proxy(self) -> Any:
            try:
                targets = ctrl.get_active_proxy_targets()
                return targets[0] if targets else None
            except Exception:
                return None

        def _set_cloud_status(self, text: str, *, is_error: bool = False) -> None:
            if not hasattr(self, "lbl_cloud_status"):
                return
            if not text:
                self.lbl_cloud_status.hide()
                return
            self.lbl_cloud_status.setText(text)
            if is_error:
                color = "#f87171" if self.theme_mode == "dark" else "#b91c1c"
                self.lbl_cloud_status.setStyleSheet(f"color: {color}; font-size: 11px;")
            else:
                self.lbl_cloud_status.setStyleSheet("")
            self.lbl_cloud_status.show()

        def _set_cloud_busy(self, busy: bool) -> None:
            self._cloud_busy = bool(busy)
            for name in (
                "btn_cloud_login",
                "btn_cloud_pat",
                "btn_cloud_logout",
                "btn_cloud_push",
                "btn_cloud_pull",
                "btn_hdr_cloud_push",
                "btn_hdr_cloud_pull",
            ):
                btn = getattr(self, name, None)
                if btn is not None:
                    btn.setEnabled(not self._cloud_busy)

        def _on_header_github_clicked(self) -> None:
            pub = store.get_public_settings()
            if not pub.get("has_cloud_token"):
                self._on_cloud_login_clicked()
                return
            self.open_settings_overlay(1)

        def _on_header_cloud_push_clicked(self) -> None:
            if not store.get_public_settings().get("has_cloud_token"):
                self._on_cloud_login_clicked()
                return
            self._on_cloud_push_clicked(force=False)

        def _on_header_cloud_pull_clicked(self) -> None:
            if not store.get_public_settings().get("has_cloud_token"):
                self._on_cloud_login_clicked()
                return
            self._on_cloud_pull_clicked()

        def _refresh_cloud_ui(self) -> None:
            if not hasattr(self, "lbl_cloud_badge"):
                return
            pub = store.get_public_settings()
            connected = bool(pub.get("has_cloud_token"))
            user = str(pub.get("cloud_github_user") or "").strip()
            last_sync = str(pub.get("cloud_last_sync") or "").strip()
            last_rev = int(pub.get("cloud_last_revision") or 0)

            if hasattr(self, "btn_github"):
                is_dark = self.theme_mode == "dark"
                if connected:
                    icon_key = "github_connected_dark" if is_dark else "github_connected_light"
                    self.btn_github.setToolTip(self.t("cloud_status_connected", user=user or "GitHub"))
                else:
                    icon_key = "github_dark" if is_dark else "github_light"
                    self.btn_github.setToolTip(self.t("cloud_btn_login"))
                self.btn_github.setIcon(self.icons[icon_key])
                if hasattr(self, "btn_set_account"):
                    self.btn_set_account.setIcon(self.icons[icon_key])
                    self.btn_set_account.setText(f"@{user}" if connected and user else self.t("set_nav_cloud"))

            if hasattr(self, "btn_hdr_cloud_pull"):
                self.btn_hdr_cloud_pull.setToolTip(
                    self.t("cloud_btn_pull") if connected else f"{self.t('cloud_btn_pull')} ({self.t('cloud_btn_login')})"
                )
            if hasattr(self, "btn_hdr_cloud_push"):
                self.btn_hdr_cloud_push.setToolTip(
                    self.t("cloud_btn_push") if connected else f"{self.t('cloud_btn_push')} ({self.t('cloud_btn_login')})"
                )

            if connected:
                badge_txt = self.t("cloud_status_connected", user=user or "GitHub")
                badge_color = "#4ade80" if self.theme_mode == "dark" else "#15803d"
                self.lbl_cloud_badge.setText(badge_txt)
                self.lbl_cloud_badge.setStyleSheet(f"color: {badge_color}; font-size: 11px; font-weight: 600;")
                if last_sync:
                    ts_disp = last_sync.replace("T", " ").replace("Z", " UTC")
                    meta_txt = self.t("cloud_last_sync", ts=f"{ts_disp} (#{last_rev})" if last_rev else ts_disp)
                else:
                    meta_txt = self.t("cloud_never_synced")
                self.lbl_cloud_meta.setText(meta_txt)
                self.lbl_cloud_meta.show()
            else:
                muted_color = "#94a3b8" if self.theme_mode == "dark" else "#64748b"
                self.lbl_cloud_badge.setText(self.t("cloud_status_disconnected"))
                self.lbl_cloud_badge.setStyleSheet(f"color: {muted_color}; font-size: 11px; font-weight: 600;")
                self.lbl_cloud_meta.hide()

            self.btn_cloud_login.setVisible(not connected)
            self.btn_cloud_pat.setVisible(not connected)
            self.btn_cloud_logout.setVisible(connected)
            self.cloud_actions_box.setVisible(connected)
            self.cloud_actions_box.updateGeometry()
            if hasattr(self, "cloud_grp"):
                self.cloud_grp.updateGeometry()
            if hasattr(self, "page_settings"):
                self.page_settings.updateGeometry()

            want_enc = bool(pub.get("cloud_use_encryption", False))
            if self.cloud_enc_cb.isChecked() != want_enc:
                self.cloud_enc_cb.blockSignals(True)
                self.cloud_enc_cb.setChecked(want_enc)
                self.cloud_enc_cb.blockSignals(False)
            want_ports_sync = bool(pub.get("cloud_sync_ports", False))
            if hasattr(self, "cloud_sync_ports_cb") and self.cloud_sync_ports_cb.isChecked() != want_ports_sync:
                self.cloud_sync_ports_cb.blockSignals(True)
                self.cloud_sync_ports_cb.setChecked(want_ports_sync)
                self.cloud_sync_ports_cb.blockSignals(False)

        def _on_cloud_enc_toggled(self, checked: bool) -> None:
            store.update_settings({"cloud_use_encryption": bool(checked)})
            if not checked:
                self._cloud_passphrase = ""

        def _on_cloud_login_clicked(self) -> None:
            if self._cloud_busy:
                return
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("cloud_dlg_title"))
            dlg.setModal(True)
            dlg.setFixedWidth(430)
            dlay = QVBoxLayout(dlg)
            dlay.setContentsMargins(16, 14, 16, 14)
            dlay.setSpacing(10)

            lbl_step1 = QLabel(self.t("cloud_dlg_step1"), dlg)
            lbl_step1.setWordWrap(True)
            dlay.addWidget(lbl_step1)

            code_lbl = QLabel("····-····", dlg)
            code_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            code_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            code_bg = "#131924" if self.theme_mode == "dark" else "#f1f5f9"
            code_border = "#334155" if self.theme_mode == "dark" else "#cbd5e1"
            code_lbl.setStyleSheet(
                f"font-family: Consolas, Menlo, monospace; font-size: 24px; font-weight: 700; "
                f"letter-spacing: 3px; padding: 10px 14px; border-radius: 6px; "
                f"background: {code_bg}; border: 1px solid {code_border};"
            )
            dlay.addWidget(code_lbl)

            btn_open = QPushButton(self.t("cloud_dlg_copy_open"), dlg)
            btn_open.setObjectName("btnPrimary")
            btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_open.setEnabled(False)
            dlay.addWidget(btn_open)

            lbl_step2 = QLabel(self.t("cloud_dlg_step2"), dlg)
            lbl_step2.setObjectName("hintLbl")
            lbl_step2.setWordWrap(True)
            dlay.addWidget(lbl_step2)

            lbl_wait = QLabel(self.t("cloud_dlg_starting"), dlg)
            lbl_wait.setObjectName("hintLbl")
            lbl_wait.setWordWrap(True)
            dlay.addWidget(lbl_wait)

            btn_bar = QHBoxLayout()
            btn_bar.addStretch(1)
            btn_cancel = QPushButton(self.t("cloud_dlg_cancel"), dlg)
            btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_bar.addWidget(btn_cancel)
            dlay.addLayout(btn_bar)

            stop_ev = threading.Event()
            flow_state: dict[str, str] = {"user_code": "", "verification_uri": "https://github.com/login/device"}

            def _copy_and_open() -> None:
                uc = flow_state.get("user_code") or ""
                if uc:
                    self.copy_to_clipboard(uc)
                QDesktopServices.openUrl(QUrl(flow_state.get("verification_uri") or "https://github.com/login/device"))

            btn_open.clicked.connect(_copy_and_open)
            btn_cancel.clicked.connect(dlg.reject)
            dlg.finished.connect(lambda _r: stop_ev.set())

            def _start_work() -> Any:
                proxy = self._get_cloud_proxy()
                try:
                    return start_github_device_flow(DEFAULT_GITHUB_CLIENT_ID, proxy_port=proxy), proxy
                except CloudSyncError as exc:
                    if exc.code == "network_error" and proxy is not None:
                        return start_github_device_flow(DEFAULT_GITHUB_CLIENT_ID, proxy_port=None), None
                    raise

            def _on_started(res: Any, err: Any) -> None:
                if stop_ev.is_set():
                    return
                if err or not res:
                    lbl_wait.setText(f"{self.t('msg_error')}: {err}")
                    return
                flow, active_proxy = res
                flow_state["user_code"] = flow.user_code
                flow_state["verification_uri"] = flow.verification_uri
                code_lbl.setText(flow.user_code)
                btn_open.setEnabled(True)
                lbl_wait.setText(self.t("cloud_dlg_waiting"))

                def _poll_work() -> Any:
                    token = poll_github_device_flow(
                        flow.device_code,
                        client_id=DEFAULT_GITHUB_CLIENT_ID,
                        interval=flow.interval,
                        expires_in=flow.expires_in,
                        stop_event=stop_ev,
                        proxy_port=active_proxy,
                    )
                    prov = GitHubGistProvider(token, proxy_port=active_proxy)
                    acc = prov.verify_auth()
                    return token, acc

                def _on_polled(poll_res: Any, poll_err: Any) -> None:
                    if stop_ev.is_set():
                        return
                    if poll_err or not poll_res:
                        lbl_wait.setText(f"{self.t('msg_error')}: {poll_err}")
                        return
                    token, acc = poll_res
                    store.update_settings(
                        {
                            "cloud_provider": "github",
                            "cloud_github_token": token,
                            "cloud_github_user": acc.login,
                        }
                    )
                    dlg.accept()
                    self._refresh_cloud_ui()
                    ok_msg = self.t("cloud_msg_logged_in", user=acc.login)
                    self._set_cloud_status(ok_msg)
                    self.set_status(ok_msg)

                self.run_bg(_poll_work, _on_polled)

            self.run_bg(_start_work, _on_started)
            dlg.exec()

        def _on_cloud_pat_clicked(self) -> None:
            if self._cloud_busy:
                return
            token, ok = QInputDialog.getText(
                self,
                self.t("cloud_pat_title"),
                self.t("cloud_pat_prompt"),
                QLineEdit.EchoMode.Password,
            )
            token = (token or "").strip()
            if not ok or not token:
                return
            self._set_cloud_busy(True)
            self._set_cloud_status(self.t("cloud_dlg_waiting"))

            def _work() -> Any:
                proxy = self._get_cloud_proxy()
                try:
                    return GitHubGistProvider(token, proxy_port=proxy).verify_auth()
                except CloudSyncError as exc:
                    if exc.code == "network_error" and proxy is not None:
                        return GitHubGistProvider(token, proxy_port=None).verify_auth()
                    raise

            def _done(acc: Any, err: Any) -> None:
                self._set_cloud_busy(False)
                if err or not acc:
                    self._set_cloud_status(f"{self.t('msg_error')}: {err}", is_error=True)
                    return
                store.update_settings(
                    {
                        "cloud_provider": "github",
                        "cloud_github_token": token,
                        "cloud_github_user": acc.login,
                    }
                )
                self._refresh_cloud_ui()
                ok_msg = self.t("cloud_msg_logged_in", user=acc.login)
                self._set_cloud_status(ok_msg)
                self.set_status(ok_msg)

            self.run_bg(_work, _done)

        def _on_cloud_logout_clicked(self) -> None:
            if self._cloud_busy:
                return
            user = str(store.get_public_settings().get("cloud_github_user") or "GitHub")
            ans = QMessageBox.question(
                self,
                self.t("cloud_btn_logout"),
                self.t("cloud_confirm_logout", user=user),
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            store.update_settings({"clear_cloud_auth": True})
            self._cloud_passphrase = ""
            self._refresh_cloud_ui()
            msg = self.t("cloud_msg_logged_out")
            self._set_cloud_status(msg)
            self.set_status(msg)

        def _ask_cloud_passphrase(self, prompt_key: str) -> str | None:
            pwd, ok = QInputDialog.getText(
                self,
                self.t("cloud_pass_title"),
                self.t(prompt_key),
                QLineEdit.EchoMode.Password,
            )
            if not ok:
                return None
            pwd = (pwd or "").strip()
            return pwd if pwd else None

        def _on_cloud_push_clicked(self, force: bool = False) -> None:
            if self._cloud_busy:
                return
            cur = store.get_settings()
            token = str(cur.get("cloud_github_token") or "").strip()
            if not token:
                return
            use_enc = bool(cur.get("cloud_use_encryption", False))
            passphrase = ""
            if use_enc:
                if not self._cloud_passphrase:
                    entered = self._ask_cloud_passphrase("cloud_pass_prompt_push")
                    if not entered:
                        return
                    self._cloud_passphrase = entered
                passphrase = self._cloud_passphrase

            payload = store.export_sync_payload()
            gist_id = str(cur.get("cloud_github_gist_id") or "")
            last_remote_ts = str(cur.get("cloud_last_remote_updated_at") or "")
            last_rev = int(cur.get("cloud_last_revision") or 0)

            self._set_cloud_busy(True)
            self._set_cloud_status(self.t("cloud_msg_pushing"))

            def _work() -> Any:
                proxy = self._get_cloud_proxy()
                try:
                    prov = GitHubGistProvider(token, gist_id=gist_id, proxy_port=proxy)
                    return prov.push(
                        payload,
                        encryption_passphrase=passphrase,
                        last_known_remote_updated_at=last_remote_ts,
                        last_known_revision=last_rev,
                        force=force,
                    )
                except SyncConflictError as cexc:
                    return {"conflict": cexc}
                except CloudSyncError as exc:
                    if exc.code == "network_error" and proxy is not None:
                        prov = GitHubGistProvider(token, gist_id=gist_id, proxy_port=None)
                        try:
                            return prov.push(
                                payload,
                                encryption_passphrase=passphrase,
                                last_known_remote_updated_at=last_remote_ts,
                                last_known_revision=last_rev,
                                force=force,
                            )
                        except SyncConflictError as cexc2:
                            return {"conflict": cexc2}
                    raise

            def _done(res: Any, err: Any) -> None:
                self._set_cloud_busy(False)
                if err:
                    self._set_cloud_status(f"{self.t('msg_error')}: {err}", is_error=True)
                    return
                if isinstance(res, dict) and "conflict" in res:
                    cexc: SyncConflictError = res["conflict"]
                    ans = QMessageBox.question(
                        self,
                        self.t("cloud_conflict_title"),
                        self.t(
                            "cloud_conflict_body",
                            rev=cexc.remote_revision,
                            ts=cexc.remote_updated_at or "—",
                            dev=cexc.remote_device or "—",
                        ),
                    )
                    if ans == QMessageBox.StandardButton.Yes:
                        self._on_cloud_push_clicked(force=True)
                    else:
                        self._set_cloud_status("")
                    return
                store.update_settings(
                    {
                        "cloud_github_gist_id": res.gist_id,
                        "cloud_last_sync": res.updated_at,
                        "cloud_last_revision": res.revision,
                        "cloud_last_remote_updated_at": res.updated_at,
                    }
                )
                self._refresh_cloud_ui()
                ok_msg = self.t("cloud_msg_pushed", rev=res.revision)
                self._set_cloud_status(ok_msg)
                self.set_status(ok_msg)

            self.run_bg(_work, _done)

        def _on_cloud_pull_clicked(self, *, confirmed: bool = False) -> None:
            if self._cloud_busy:
                return
            cur = store.get_settings()
            token = str(cur.get("cloud_github_token") or "").strip()
            if not token:
                return
            include_ports = bool(cur.get("cloud_sync_ports", False))
            if not confirmed:
                confirm_key = "cloud_confirm_pull" if include_ports else "cloud_confirm_pull_subs_only"
                ans = QMessageBox.question(
                    self,
                    self.t("cloud_btn_pull"),
                    self.t(confirm_key),
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return

            gist_id = str(cur.get("cloud_github_gist_id") or "")
            passphrase = self._cloud_passphrase

            self._set_cloud_busy(True)
            self._set_cloud_status(self.t("cloud_msg_pulling"))

            def _work() -> Any:
                proxy = self._get_cloud_proxy()
                try:
                    prov = GitHubGistProvider(token, gist_id=gist_id, proxy_port=proxy)
                    return prov.pull(encryption_passphrase=passphrase)
                except SyncEncryptionError as eexc:
                    return {"need_pass": eexc}
                except CloudSyncError as exc:
                    if exc.code == "network_error" and proxy is not None:
                        prov = GitHubGistProvider(token, gist_id=gist_id, proxy_port=None)
                        try:
                            return prov.pull(encryption_passphrase=passphrase)
                        except SyncEncryptionError as eexc2:
                            return {"need_pass": eexc2}
                    raise

            def _done(res: Any, err: Any) -> None:
                self._set_cloud_busy(False)
                if err:
                    self._set_cloud_status(f"{self.t('msg_error')}: {err}", is_error=True)
                    return
                if isinstance(res, dict) and "need_pass" in res:
                    self._cloud_passphrase = ""
                    entered = self._ask_cloud_passphrase("cloud_pass_prompt_pull")
                    if not entered:
                        self._set_cloud_status(str(res["need_pass"]), is_error=True)
                        return
                    self._cloud_passphrase = entered
                    self._on_cloud_pull_clicked(confirmed=True)
                    return

                stats = store.import_sync_payload(res.payload, include_ports=include_ports)
                store.update_settings(
                    {
                        "cloud_github_gist_id": res.gist_id,
                        "cloud_last_sync": res.updated_at,
                        "cloud_last_revision": res.revision,
                        "cloud_last_remote_updated_at": res.updated_at,
                        "cloud_use_encryption": bool(res.encrypted),
                    }
                )
                if engine.is_running():
                    self.run_bg(ctrl.restart_engine_if_running)
                self._refresh_cloud_ui()
                self.refresh_ui()
                ok_msg = self.t(
                    "cloud_msg_pulled",
                    subs=stats["subscriptions"],
                    profs=stats["profiles"],
                    ports=stats["ports"],
                )
                self._set_cloud_status(ok_msg)
                self.set_status(ok_msg)

            self.run_bg(_work, _done)

        def _save_inline_settings(self) -> None:
            wanted = {
                "core_engine": self.set_core_cb.currentText(),
                "utls_fingerprint": self.set_fp_cb.currentText(),
                "sync_enabled": self.set_sync_cb.isChecked(),
                "autostart": self.set_autostart_cb.isChecked(),
                "auto_check_updates": self.set_upd_cb.isChecked(),
            }
            self.lbl_set_saved.hide()
            try:
                store.update_settings(wanted)
                saved = store.get_public_settings()
            except Exception as exc:
                err_msg = str(exc) or self.t("msg_error")
                self.set_status(f"{self.t('msg_error')}: {err_msg}")
                QMessageBox.critical(self, self.t("msg_error"), err_msg)
                return

            if bool(saved.get("autostart", False)) != bool(wanted["autostart"]):
                self.set_autostart_cb.setChecked(bool(saved.get("autostart", False)))
                err_msg = self.t("msg_autostart_failed")
                self.set_status(f"{self.t('msg_error')}: {err_msg}")
                QMessageBox.warning(self, self.t("msg_error"), err_msg)
                self.refresh_ui()
                return

            check_keys = (
                "core_engine",
                "utls_fingerprint",
                "sync_enabled",
                "auto_check_updates",
            )
            mismatched = [k for k in check_keys if saved.get(k) != wanted[k]]
            if mismatched:
                err_msg = f"{self.t('msg_error')}: {', '.join(mismatched)}"
                self.set_status(err_msg)
                QMessageBox.critical(self, self.t("msg_error"), err_msg)
                return

            if engine.is_running():
                self.run_bg(ctrl.restart_engine_if_running)
            else:
                self.run_bg(lambda: engine.get_engine_version(str(wanted["core_engine"])))
            self.refresh_ui()
            ok_msg = self.t("msg_settings_saved")
            self.set_status(ok_msg)
            self.lbl_set_saved.setText(f"✓ {ok_msg}")
            self.lbl_set_saved.show()
            QTimer.singleShot(5000, self.lbl_set_saved.hide)

        def _build_tab_subs(self) -> None:
            self.page_subs = QWidget(self)
            root_lay = QVBoxLayout(self.page_subs)
            root_lay.setContentsMargins(0, 0, 0, 0)
            root_lay.setSpacing(0)

            self.subs_stack = QStackedWidget(self.page_subs)
            self.subs_stack.setMinimumHeight(0)

            # Sub-page 0: Subscriptions list
            list_page = QWidget(self.subs_stack)
            lay = QVBoxLayout(list_page)
            lay.setContentsMargins(6, 6, 6, 6)
            lay.setSpacing(6)

            def _make_sub_act_btn(parent_w: QWidget, icon_key: str, slot: Any) -> QPushButton:
                b = QPushButton("", parent_w)
                b.setObjectName("hdrActBtn")
                b.setFixedSize(28, 28)
                b.setIcon(self.icons[icon_key])
                b.setIconSize(QSize(16, 16))
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.clicked.connect(slot)
                return b

            bar = QHBoxLayout()
            bar.setSpacing(6)
            self.btn_subs_all_servers = QPushButton(list_page)
            self.btn_subs_all_servers.setIcon(self.icons["servers"])
            self.btn_subs_all_servers.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_subs_all_servers.clicked.connect(
                lambda: self._open_sub_servers("__all__", self.t("btab_servers"))
            )
            bar.addWidget(self.btn_subs_all_servers)
            bar.addStretch(1)

            self.btn_sub_list_ping = _make_sub_act_btn(
                list_page, "act_ping_t", lambda: self.run_bg(ctrl.ping_profiles)
            )
            self.btn_sub_list_sync = _make_sub_act_btn(
                list_page, "act_sync", lambda: self.run_bg(ctrl.sync_subscriptions)
            )
            self.btn_sub_list_add = _make_sub_act_btn(
                list_page, "nav_plus_green", lambda: self.open_add_dialog("sub")
            )
            self.btn_sub_list_edit = _make_sub_act_btn(
                list_page, "edit_pen", self._edit_selected_sub
            )
            self.btn_sub_list_del = _make_sub_act_btn(
                list_page, "delete", self.delete_selected_subs
            )
            for b in (
                self.btn_sub_list_ping,
                self.btn_sub_list_sync,
                self.btn_sub_list_add,
                self.btn_sub_list_edit,
                self.btn_sub_list_del,
            ):
                bar.addWidget(b)
            lay.addLayout(bar)

            self.subs_tree = QTreeWidget(list_page)
            self.subs_tree.setMinimumHeight(0)
            self.subs_tree.setColumnCount(4)
            self.subs_tree.setRootIsDecorated(False)
            self.subs_tree.setAlternatingRowColors(True)
            self.subs_tree.setUniformRowHeights(True)
            self.subs_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            self.subs_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.subs_tree.customContextMenuRequested.connect(self._on_subs_context_menu)
            self.subs_tree.itemDoubleClicked.connect(self._on_sub_item_clicked)
            self._bind_delete_shortcuts(self.subs_tree, self.delete_selected_subs)
            self.subs_tree.header().setStretchLastSection(True)
            self.subs_tree.setColumnWidth(0, 190)
            self.subs_tree.setColumnWidth(1, 390)
            self.subs_tree.setColumnWidth(2, 85)
            lay.addWidget(self.subs_tree)
            self.subs_stack.addWidget(list_page)

            # Sub-page 1: Servers inside selected subscription
            srv_page = QWidget(self.subs_stack)
            srv_page.setMinimumHeight(0)
            slay = QVBoxLayout(srv_page)
            slay.setContentsMargins(6, 6, 6, 6)
            slay.setSpacing(6)

            sbar = QHBoxLayout()
            sbar.setSpacing(6)
            self.btn_subs_back = QPushButton(srv_page)
            self.btn_subs_back.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_subs_back.clicked.connect(self._close_sub_servers)
            sbar.addWidget(self.btn_subs_back)

            self.lbl_sub_open_title = QLabel("", srv_page)
            self.lbl_sub_open_title.setStyleSheet("font-size: 13px; font-weight: 700;")
            sbar.addWidget(self.lbl_sub_open_title)
            sbar.addStretch(1)

            self.btn_srv_ping = _make_sub_act_btn(
                srv_page, "act_ping_t", lambda: self.run_bg(ctrl.ping_profiles)
            )
            self.btn_srv_sync = _make_sub_act_btn(
                srv_page, "act_sync", lambda: self.run_bg(ctrl.sync_subscriptions)
            )
            self.btn_srv_add = _make_sub_act_btn(
                srv_page, "nav_plus_green", lambda: self.open_add_dialog("sub")
            )
            self.btn_srv_edit = _make_sub_act_btn(
                srv_page, "edit_pen", self._edit_selected_profile
            )
            self.btn_srv_del = _make_sub_act_btn(
                srv_page, "delete", self.delete_selected_profiles
            )
            for b in (
                self.btn_srv_ping,
                self.btn_srv_sync,
                self.btn_srv_add,
                self.btn_srv_edit,
                self.btn_srv_del,
            ):
                sbar.addWidget(b)
            slay.addLayout(sbar)

            self.profs_tree = QTreeWidget(srv_page)
            self.profs_tree.setMinimumHeight(0)
            self.profs_tree.setColumnCount(4)
            self.profs_tree.setRootIsDecorated(False)
            self.profs_tree.setAlternatingRowColors(True)
            self.profs_tree.setUniformRowHeights(True)
            self.profs_tree.setSortingEnabled(True)
            self.profs_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            self.profs_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.profs_tree.customContextMenuRequested.connect(self._on_profs_context_menu)
            self.profs_tree.itemDoubleClicked.connect(lambda *_: self.assign_selected_profile_to_selected_port())
            self._bind_delete_shortcuts(self.profs_tree, self.delete_selected_profiles)
            self.profs_tree.header().setStretchLastSection(True)
            self.profs_tree.setColumnWidth(0, 320)
            self.profs_tree.setColumnWidth(1, 90)
            self.profs_tree.setColumnWidth(2, 90)
            self.profs_tree.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
            self.profs_tree.header().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
            slay.addWidget(self.profs_tree)
            self.subs_stack.addWidget(srv_page)

            root_lay.addWidget(self.subs_stack)

        def _on_sub_item_clicked(self, item: QTreeWidgetItem, col: int) -> None:
            mods = QApplication.keyboardModifiers()
            if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
                return
            sid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            if not sid:
                return
            if col == 1:
                raw_url = str(item.data(1, Qt.ItemDataRole.UserRole) or item.text(1) or "").strip()
                if raw_url and raw_url != "—":
                    self.copy_to_clipboard(raw_url)
                    item.setText(1, f"✓ {self.t('msg_copied_short')}")
                    item.setForeground(1, QColor("#186a42" if self.theme_mode == "light" else "#8ab79f"))

                    def _restore() -> None:
                        try:
                            if item.treeWidget() is not None:
                                item.setText(1, raw_url)
                                item.setForeground(
                                    1,
                                    QColor("#57606a" if self.theme_mode == "light" else "#8b949e"),
                                )
                        except RuntimeError:
                            pass

                    QTimer.singleShot(1400, _restore)
                return
            self._open_sub_servers(str(sid), item.text(0))

        def _open_sub_servers(self, sub_id: str, title: str) -> None:
            self._active_sub_filter = sub_id
            self._active_sub_title = title
            self.lbl_sub_open_title.setText(title)
            self._last_profs_sig = None
            self.render_profiles_table()
            self.subs_stack.setCurrentIndex(1)

        def _close_sub_servers(self) -> None:
            self._active_sub_filter = None
            self._active_sub_title = ""
            if self._subs_dirty:
                self._subs_dirty = False
                self.render_subs_table()
            self.subs_stack.setCurrentIndex(0)

        def _build_log_card(self) -> None:
            self.log_card = QFrame(self)
            self.log_card.setObjectName("logCard")
            self._log_card_lay = QVBoxLayout(self.log_card)
            lay = self._log_card_lay
            lay.setContentsMargins(2, 2, 2, 2)
            lay.setSpacing(0)

            self.log_bar_wrap = QWidget(self.log_card)
            bar = QHBoxLayout(self.log_bar_wrap)
            bar.setContentsMargins(0, 0, 0, 0)
            bar.setSpacing(8)

            self.btn_logs_back = QPushButton("", self.log_bar_wrap)
            self.btn_logs_back.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_logs_back.clicked.connect(self.show_main_view)
            bar.addWidget(self.btn_logs_back)

            self.btn_log_title = QPushButton("", self.log_bar_wrap)
            self.btn_log_title.setObjectName("logTitleBtn")
            self.btn_log_title.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_log_title.clicked.connect(self.show_logs_view)
            bar.addWidget(self.btn_log_title)

            self.lbl_log_title = QLabel("", self.log_bar_wrap)
            self.lbl_log_title.setObjectName("sectionTitle")
            bar.addWidget(self.lbl_log_title)

            self.lbl_log_count = QLabel("", self.log_bar_wrap)
            self.lbl_log_count.setObjectName("footerStatus")
            bar.addWidget(self.lbl_log_count)
            bar.addStretch(1)

            self.log_search = QLineEdit(self.log_bar_wrap)
            self.log_search.setMinimumWidth(150)
            self.log_search.setMaximumWidth(300)
            self.log_search.setClearButtonEnabled(True)
            self.log_search.addAction(self.icons["search"], QLineEdit.ActionPosition.LeadingPosition)
            self.log_search.textChanged.connect(lambda _txt: self._render_logs())
            bar.addWidget(self.log_search)

            self.btn_log_pause = QPushButton(self.log_bar_wrap)
            self.btn_log_copy = QPushButton(self.log_bar_wrap)
            self.btn_log_clear = QPushButton(self.log_bar_wrap)
            for lb, ic in (
                (self.btn_log_pause, "log_pause"),
                (self.btn_log_copy, "log_copy"),
                (self.btn_log_clear, "delete"),
            ):
                lb.setObjectName("logIconBtn")
                lb.setFixedSize(26, 26)
                lb.setIconSize(QSize(15, 15))
                lb.setIcon(self.icons[ic])
                lb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                lb.setCursor(Qt.CursorShape.PointingHandCursor)

            self.btn_log_pause.clicked.connect(self.toggle_log_pause)
            self.btn_log_copy.clicked.connect(self.copy_logs)
            self.btn_log_clear.clicked.connect(self.clear_logs)
            bar.addWidget(self.btn_log_pause)
            bar.addWidget(self.btn_log_copy)
            bar.addWidget(self.btn_log_clear)
            lay.addWidget(self.log_bar_wrap)

            self.log_full_tools = QWidget(self.log_card)
            bar2 = QHBoxLayout(self.log_full_tools)
            bar2.setContentsMargins(0, 0, 0, 0)
            bar2.setSpacing(6)
            self.btn_log_font_dec = QPushButton("A-", self.log_full_tools)
            self.btn_log_font_dec.setFixedWidth(38)
            self.btn_log_font_dec.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_log_font_inc = QPushButton("A+", self.log_full_tools)
            self.btn_log_font_inc.setFixedWidth(38)
            self.btn_log_font_inc.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_log_font_dec.clicked.connect(lambda: self._set_log_font_size(-1))
            self.btn_log_font_inc.clicked.connect(lambda: self._set_log_font_size(1))
            self.chk_log_wrap = QCheckBox(self.log_full_tools)
            self.chk_log_wrap.setChecked(True)
            self.chk_log_wrap.toggled.connect(self._toggle_log_wrap)
            bar2.addWidget(self.btn_log_font_dec)
            bar2.addWidget(self.btn_log_font_inc)
            bar2.addSpacing(8)
            bar2.addWidget(self.chk_log_wrap)
            bar2.addStretch(1)
            lay.addWidget(self.log_full_tools)

            self.log_box = QPlainTextEdit(self.log_card)
            self.log_box.setObjectName("logBox")
            self.log_box.setReadOnly(True)
            self.log_box.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
            self._log_vscroll = ThinRailScrollBar(Qt.Orientation.Vertical, self.log_box)
            self.log_box.setVerticalScrollBar(self._log_vscroll)
            self._apply_log_font()
            lay.addWidget(self.log_box, 1)

            # Floating translucent overlay controls parented to log_box (NOT viewport, so scrolling never moves them!)
            self.btn_log_title_ov = FadeOverlayButton("", self.log_box)
            self.btn_log_title_ov.setObjectName("logOverlayTitle")
            self.btn_log_title_ov.clicked.connect(self.show_logs_view)

            self.btn_log_pause_ov = FadeOverlayButton("", self.log_box)
            self.btn_log_copy_ov = FadeOverlayButton("", self.log_box)
            self.btn_log_clear_ov = FadeOverlayButton("", self.log_box)
            for lb, ic in (
                (self.btn_log_pause_ov, "log_pause"),
                (self.btn_log_copy_ov, "log_copy"),
                (self.btn_log_clear_ov, "delete"),
            ):
                lb.setObjectName("logOverlayIcon")
                lb.setFixedSize(24, 24)
                lb.setIconSize(QSize(14, 14))
                lb.setIcon(self.icons[ic])
            self.btn_log_pause_ov.clicked.connect(self.toggle_log_pause)
            self.btn_log_copy_ov.clicked.connect(self.copy_logs)
            self.btn_log_clear_ov.clicked.connect(self.clear_logs)

            class _LogOverlayPositioner(QObject):
                def __init__(self, owner: "MainWindow") -> None:
                    super().__init__(owner)
                    self._owner = owner

                def eventFilter(self, obj, ev) -> bool:  # noqa: N802
                    if ev.type() in (QEvent.Type.Resize, QEvent.Type.Show):
                        self._owner._position_log_overlays()
                    return False

            self._log_ov_filter = _LogOverlayPositioner(self)
            self.log_box.installEventFilter(self._log_ov_filter)
            self.log_box.viewport().installEventFilter(self._log_ov_filter)

            sc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.log_card)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(self.show_main_view)

        def _position_log_overlays(self) -> None:
            if not hasattr(self, "btn_log_title_ov") or not hasattr(self, "log_box"):
                return
            vp = self.log_box.viewport()
            if vp is None:
                return
            vp_geo = vp.geometry()
            top_y = vp_geo.top() + 4
            self.btn_log_title_ov.adjustSize()
            self.btn_log_title_ov.setFixedHeight(24)
            self.btn_log_title_ov.move(vp_geo.left() + 6, top_y)

            btns = (self.btn_log_pause_ov, self.btn_log_copy_ov, self.btn_log_clear_ov)
            gap = 4
            right_x = max(vp_geo.left() + 8, vp_geo.right() - 5)
            for b in reversed(btns):
                right_x -= b.width()
                b.move(right_x, top_y)
                right_x -= gap

        def _apply_logs_mode(self) -> None:
            if not hasattr(self, "btn_log_title"):
                return
            full = bool(getattr(self, "_logs_fullscreen", False))
            self.log_bar_wrap.setVisible(full)
            self.btn_logs_back.setVisible(full)
            self.lbl_log_title.setVisible(full)
            self.btn_log_title.setVisible(False)
            self.lbl_log_count.setVisible(full)
            self.log_search.setVisible(full)
            self.log_full_tools.setVisible(full)
            if hasattr(self, "_log_card_lay"):
                if full:
                    self._log_card_lay.setContentsMargins(8, 6, 8, 6)
                    self._log_card_lay.setSpacing(5)
                else:
                    self._log_card_lay.setContentsMargins(2, 2, 2, 2)
                    self._log_card_lay.setSpacing(0)
            for ov_btn in (
                getattr(self, "btn_log_title_ov", None),
                getattr(self, "btn_log_pause_ov", None),
                getattr(self, "btn_log_copy_ov", None),
                getattr(self, "btn_log_clear_ov", None),
            ):
                if ov_btn is not None:
                    ov_btn.setVisible(not full)
                    if not full:
                        ov_btn.raise_()
            if not full:
                self._position_log_overlays()
            if hasattr(self, "top_wrap"):
                self.top_wrap.setVisible(not full)
            if not full and hasattr(self, "v_splitter"):
                try:
                    self.v_splitter.setSizes(self._splitter_saved_sizes or [410, 175])
                except Exception:
                    pass

        def show_logs_view(self) -> None:
            if not self._logs_fullscreen:
                try:
                    sizes = self.v_splitter.sizes()
                    if len(sizes) == 2 and sizes[0] > 40:
                        self._splitter_saved_sizes = sizes
                except Exception:
                    pass
            self._logs_fullscreen = True
            self._apply_logs_mode()
            sb = self.log_box.verticalScrollBar()
            if sb is not None:
                sb.setValue(sb.maximum())
            self.log_box.setFocus()

        def show_main_view(self) -> None:
            self._logs_fullscreen = False
            self._apply_logs_mode()

        def _apply_log_font(self) -> None:
            mono = QFont("Consolas" if sys.platform == "win32" else "Menlo", self.log_font_size)
            mono.setStyleHint(QFont.StyleHint.Monospace)
            self.log_box.setFont(mono)

        def _set_log_font_size(self, delta: int) -> None:
            new_size = max(9, min(26, self.log_font_size + delta))
            if new_size != self.log_font_size:
                self.log_font_size = new_size
                self._apply_log_font()

        def _toggle_log_wrap(self, checked: bool) -> None:
            self.log_box.setLineWrapMode(
                QPlainTextEdit.LineWrapMode.WidgetWidth
                if checked
                else QPlainTextEdit.LineWrapMode.NoWrap
            )

        # ------------------------------------------------------------------
        # THEME & LOCALIZATION
        # ------------------------------------------------------------------
        def _apply_theme(self, *, defer_logs: bool = False) -> None:
            is_dark = self.theme_mode == "dark"
            if sys.platform == "darwin":
                try:
                    hints = app.styleHints()
                    if hasattr(hints, "setColorScheme") and hasattr(Qt, "ColorScheme"):
                        hints.setColorScheme(
                            Qt.ColorScheme.Dark if is_dark else Qt.ColorScheme.Light
                        )
                except Exception:
                    pass
            elif sys.platform == "win32":
                try:
                    import ctypes
                    hwnd = int(self.winId())
                    val = ctypes.c_int(1 if is_dark else 0)
                    dwmapi = ctypes.windll.dwmapi
                    # DWMWA_USE_IMMERSIVE_DARK_MODE (20 on Win10 20H1+/Win11, 19 on older Win10)
                    if dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)) != 0:
                        dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
                except Exception:
                    pass

            pal = QPalette()
            if is_dark:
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
            if hasattr(self, "ports_tree"):
                self.ports_tree.dark_mode = self.theme_mode == "dark"
                self.ports_tree.viewport().update()
            if hasattr(self, "v_splitter"):
                self.v_splitter.dark_mode = self.theme_mode == "dark"
                self.v_splitter.update()
                handle = self.v_splitter.handle(0)
                if handle is not None:
                    handle.update()
            for sw_name in ("set_sync_cb", "set_autostart_cb", "set_upd_cb", "cloud_enc_cb", "cloud_sync_ports_cb"):
                sw = getattr(self, sw_name, None)
                if sw is not None:
                    sw.dark_mode = self.theme_mode == "dark"
                    sw.update()
            if hasattr(self, "settings_overlay"):
                self.settings_overlay.dark_mode = self.theme_mode == "dark"
                self.settings_overlay.update()
            if hasattr(self, "module_overlay"):
                self.module_overlay.dark_mode = self.theme_mode == "dark"
                self.module_overlay.update()
            if hasattr(self, "_log_vscroll"):
                self._log_vscroll.dark_mode = is_dark
                self._log_vscroll.update()
            if hasattr(self, "log_box"):
                if defer_logs:
                    QTimer.singleShot(0, self._render_logs)
                else:
                    self._render_logs()
            for entry in getattr(self, "ext_tabs", {}).values():
                page = entry.get("page")
                if page is not None:
                    if defer_logs and not page.isVisible():
                        QTimer.singleShot(0, lambda p=page, d=is_dark: p.apply_theme(d))
                    else:
                        page.apply_theme(is_dark)

        def _apply_texts(self) -> None:
            self.setWindowTitle(f"{self.t('app_title')} v{APP_VERSION}")
            self.lbl_app_title.setText(self.t("app_title"))

            # Theme button shows sun/moon icon only (no text)
            self.btn_theme.setText("")
            self.btn_theme.setIcon(self.icons["theme_sun"] if self.theme_mode == "dark" else self.icons["theme_moon"])
            self.btn_theme.setToolTip(self.t("theme_light") if self.theme_mode == "dark" else self.t("theme_dark"))

            self._refresh_update_pill()

            self.tab_buttons[0].setText(self.t("menu_ports"))
            if hasattr(self, "btn_open_settings"):
                self.btn_open_settings.setText(self.t("btn_settings"))
            self._update_active_section_title()
            self.btn_subs_back.setText(f"← {self.t('btab_subs')}")

            self.btn_start.setText("")
            self.btn_stop.setText("")
            self.btn_sync.setText("")
            self.btn_ping.setText("")
            self.btn_start.setToolTip(self.t("btn_start"))
            self.btn_stop.setToolTip(self.t("btn_stop"))
            self.btn_sync.setToolTip(self.t("btn_sync_subs"))
            self.btn_ping.setToolTip(self.t("btn_ping"))

            if hasattr(self, "btn_sub_list_ping"):
                self.btn_sub_list_ping.setToolTip(self.t("menu_ping_profs"))
                self.btn_sub_list_sync.setToolTip(self.t("btn_sync_subs"))
                self.btn_sub_list_add.setToolTip(self.t("btn_add_link"))
                self.btn_sub_list_edit.setToolTip(self.t("dlg_sub_edit"))
                self.btn_sub_list_del.setToolTip(self.t("btn_delete"))
            if hasattr(self, "btn_srv_ping"):
                self.btn_srv_ping.setToolTip(self.t("menu_ping_profs"))
                self.btn_srv_sync.setToolTip(self.t("btn_sync_subs"))
                self.btn_srv_add.setToolTip(self.t("btn_add_link"))
                self.btn_srv_edit.setToolTip(self.t("ctx_rename"))
                self.btn_srv_del.setToolTip(self.t("btn_delete"))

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
                self.t("col_ping"),
                self.t("col_bound"),
            ])
            self.subs_tree.setHeaderLabels([
                self.t("col_sub_name"),
                self.t("col_sub_url"),
                self.t("col_sub_count"),
                self.t("col_sub_sync"),
            ])

            profs_cnt = len(self.snapshot.get("profiles") or [])
            self.btn_subs_all_servers.setText(f"{self.t('btab_servers')} ({profs_cnt})")

            self.lbl_set_core.setText(self.t("set_core"))
            self.lbl_set_fp.setText(self.t("set_fp"))
            self.lbl_set_sync.setText(self.t("set_sync"))
            self.lbl_set_autostart.setText(self.t("set_autostart"))
            self.lbl_set_upd.setText(self.t("set_auto_updates"))
            self.btn_set_save.setText(self.t("btn_save"))
            self.lbl_set_saved.hide()
            if hasattr(self, "lbl_set_nav_sec"):
                self.lbl_set_nav_sec.setText(self.t("set_nav_section"))
                self.settings_nav_btns[0].setText(self.t("set_nav_general"))
                self.settings_nav_btns[2].setText(self.t("set_nav_extensions"))
                if len(self.settings_nav_btns) > 3:
                    self.settings_nav_btns[3].setText(self.t("btab_subs"))
                self.lbl_set_gen_title.setText(self.t("set_nav_general"))
                self.lbl_set_gen_desc.setText(self.t("set_nav_general_desc"))
                if hasattr(self, "lbl_set_subs_title"):
                    self.lbl_set_subs_title.setText(self.t("btab_subs"))
            if hasattr(self, "lbl_cloud_title"):
                self.lbl_cloud_title.setText(self.t("cloud_title"))
                self.lbl_cloud_hint.setText(self.t("cloud_hint"))
                self.btn_cloud_login.setText(self.t("cloud_btn_login"))
                self.btn_cloud_pat.setText(self.t("cloud_btn_pat"))
                self.btn_cloud_logout.setText(self.t("cloud_btn_logout"))
                self.lbl_cloud_enc.setText(self.t("cloud_encrypt_label"))
                if hasattr(self, "lbl_cloud_sync_ports"):
                    self.lbl_cloud_sync_ports.setText(self.t("cloud_sync_ports_label"))
                self.btn_cloud_push.setText(self.t("cloud_btn_push"))
                self.btn_cloud_pull.setText(self.t("cloud_btn_pull"))
                self._refresh_cloud_ui()
            if hasattr(self, "lbl_ext_title"):
                self.lbl_ext_title.setText(self.t("ext_title"))
                self.lbl_ext_hint.setText(self.t("ext_hint"))
                self.ext_key_input.setPlaceholderText(self.t("ext_key_ph"))
                self.btn_ext_add.setText(self.t("ext_btn_add"))
                self._render_ext_settings_list()
            for mid, entry in getattr(self, "ext_tabs", {}).items():
                mod = plugin_mgr.get_module(mid)
                btn = entry.get("btn")
                page = entry.get("page")
                if btn is not None and mod is not None:
                    btn.setText(localize_text(mod.get("name"), self.lang_code) or mid)
                if page is not None:
                    page.apply_texts(self.lang_code)

            self.btn_logs_back.setText(f"← {self.t('btn_back')}")
            self.btn_log_title.setText(self.t("btab_logs").upper())
            self.btn_log_title.setToolTip(self.t("log_open_full"))
            self.lbl_log_title.setText(self.t("btab_logs").upper())
            self.log_search.setPlaceholderText(self.t("log_search_ph"))
            self.chk_log_wrap.setText(self.t("log_wrap"))
            self.btn_log_font_dec.setToolTip(self.t("log_font_dec"))
            self.btn_log_font_inc.setToolTip(self.t("log_font_inc"))
            self.btn_log_pause.setText("")
            self.btn_log_pause.setIcon(self.icons["log_resume"] if self.log_paused else self.icons["log_pause"])
            self.btn_log_pause.setToolTip(self.t("log_resume") if self.log_paused else self.t("log_pause"))
            self.btn_log_copy.setText("")
            self.btn_log_copy.setToolTip(self.t("log_copy"))
            self.btn_log_clear.setText("")
            self.btn_log_clear.setToolTip(self.t("log_clear"))
            if hasattr(self, "btn_log_title_ov"):
                self.btn_log_title_ov.setText(self.t("btab_logs").upper())
                self.btn_log_title_ov.setToolTip(self.t("log_open_full"))
                self.btn_log_pause_ov.setIcon(self.icons["log_resume"] if self.log_paused else self.icons["log_pause"])
                self.btn_log_pause_ov.setToolTip(self.t("log_resume") if self.log_paused else self.t("log_pause"))
                self.btn_log_copy_ov.setToolTip(self.t("log_copy"))
                self.btn_log_clear_ov.setToolTip(self.t("log_clear"))
                self._position_log_overlays()
            self._update_log_count()
            self._apply_logs_mode()

            if getattr(self, "btn_footer_path", None) is not None:
                self.btn_footer_path.setText(f"{self.t('btn_settings')}: {get_state_path()}")
                self.btn_footer_path.setToolTip(self.t("menu_open_data"))

        def toggle_theme(self) -> None:
            self.theme_mode = "light" if self.theme_mode == "dark" else "dark"
            store.update_settings({"theme": self.theme_mode})
            self.setUpdatesEnabled(False)
            try:
                self._apply_theme(defer_logs=True)
                self.btn_theme.setIcon(self.icons["theme_sun"] if self.theme_mode == "dark" else self.icons["theme_moon"])
                self.btn_theme.setToolTip(self.t("theme_light") if self.theme_mode == "dark" else self.t("theme_dark"))
                self._refresh_cloud_ui()
                self._invalidate_table_caches()
                self.refresh_ui()
            finally:
                self.setUpdatesEnabled(True)
                self.update()

        def set_language(self, code: str) -> None:
            self.lang_code = code
            store.update_settings({"language": self.lang_code})
            self._invalidate_table_caches()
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
            host = self._cached_lan_ip or get_local_lan_ip() or "127.0.0.1"
            remark = urllib.parse.quote(str(slot.get("label") or f"Port {slot['port']}"), safe="")
            if slot.get("lan_auth_enabled") and slot.get("lan_user") and slot.get("lan_pass"):
                u = urllib.parse.quote(str(slot["lan_user"]).strip(), safe="")
                pw = urllib.parse.quote(str(slot["lan_pass"]).strip(), safe="")
                return f"socks5://{u}:{pw}@{host}:{slot['port']}#{remark}"
            return f"socks5://{host}:{slot['port']}#{remark}"

        def _generate_lan_password(self, length: int = 16) -> str:
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
            return "".join(secrets.choice(alphabet) for _ in range(length))

        def _render_qr_pixmap(self, text: str, target_px: int = 264) -> QPixmap:
            grid = encode_qr_matrix(text)
            n = len(grid)
            quiet = 4
            total = n + quiet * 2
            dpr = 2
            scale = max(2, (target_px * dpr) // total)
            img_size = total * scale
            img = QImage(img_size, img_size, QImage.Format.Format_RGB32)
            img.fill(QColor("#ffffff"))
            painter = QPainter(img)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#000000"))
            for r, row in enumerate(grid):
                for c, val in enumerate(row):
                    if val:
                        painter.drawRect(
                            (c + quiet) * scale,
                            (r + quiet) * scale,
                            scale,
                            scale,
                        )
            painter.end()
            pm = QPixmap.fromImage(img)
            pm.setDevicePixelRatio(float(dpr))
            return pm

        def show_lan_qr(self, slot: dict[str, Any]) -> None:
            link = self._build_lan_link(slot)
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("modal_qr_title"))
            dlg.setMinimumWidth(390)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(18, 16, 18, 14)
            lay.setSpacing(10)

            port_no = slot["port"]
            slot_title = slot.get("label") or f"Port {port_no}"
            title = QLabel(f"📱 {slot_title} (:{port_no})", dlg)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title.setStyleSheet("font-weight: 600; font-size: 13px;")
            lay.addWidget(title)

            qr_lbl = QLabel(dlg)
            qr_lbl.setObjectName("qrCard")
            qr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            try:
                qr_lbl.setPixmap(self._render_qr_pixmap(link))
            except Exception as exc:
                qr_lbl.setText(str(exc))
            lay.addWidget(qr_lbl, 0, Qt.AlignmentFlag.AlignHCenter)

            hint = QLabel(self.t("modal_qr_hint"), dlg)
            hint.setObjectName("hintLbl")
            hint.setWordWrap(True)
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(hint)

            link_lbl = QLabel(link, dlg)
            link_lbl.setObjectName("qrLinkBox")
            link_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            link_lbl.setWordWrap(True)
            lay.addWidget(link_lbl)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(8)
            copy_ok_lbl = QLabel("", dlg)
            copy_ok_lbl.setObjectName("saveOkLbl")
            copy_ok_lbl.hide()
            btn_copy = QPushButton(f"🔗 {self.t('btn_copy_link')}", dlg)
            btn_copy.setObjectName("btnPrimary")
            btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)

            def do_copy_link() -> None:
                self.copy_to_clipboard(link)
                copy_ok_lbl.setText(f"✓ {self.t('msg_copied_short')}")
                copy_ok_lbl.show()
                t = QTimer(copy_ok_lbl)
                t.setSingleShot(True)
                t.timeout.connect(copy_ok_lbl.hide)
                t.start(2500)

            btn_copy.clicked.connect(do_copy_link)
            btn_close = QPushButton(self.t("btn_close"), dlg)
            btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_close.clicked.connect(dlg.accept)
            btn_row.addStretch(1)
            btn_row.addWidget(copy_ok_lbl)
            btn_row.addWidget(btn_copy)
            btn_row.addWidget(btn_close)
            lay.addLayout(btn_row)
            self._apply_hand_cursors(dlg)
            dlg.exec()

        def _on_filter_text_changed(self, _txt: str) -> None:
            self.render_ports_table()
            self.render_profiles_table()

        def render_ports_table(self) -> None:
            ports = list(self.snapshot.get("ports") or [])

            prev_sel = self.ports_tree.selectedItems()
            keep_ids = {
                it.data(0, Qt.ItemDataRole.UserRole + 1)
                for it in prev_sel
                if it.data(0, Qt.ItemDataRole.UserRole + 1)
            }

            was_sorting = self.ports_tree.isSortingEnabled()
            self.ports_tree.setUpdatesEnabled(False)
            self.ports_tree.setSortingEnabled(False)
            self.ports_tree.blockSignals(True)
            try:
                self.ports_tree.clear()

                c_active = QColor("#1a5fb4" if self.theme_mode == "light" else "#6cb6ff")
                c_disabled = QColor("#7a7a7a")
                c_empty = QColor("#666666" if self.theme_mode == "light" else "#9a9a9a")
                c_error = QColor("#c62828" if self.theme_mode == "light" else "#f48771")

                engine_running = bool((self.snapshot.get("engine") or {}).get("running"))
                selected_items: list[QTreeWidgetItem] = []

                for s in ports:
                    sk = self._slot_status_kind(s)
                    is_lan = bool(s.get("allow_lan"))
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

                    host = "0.0.0.0" if is_lan else "127.0.0.1"
                    srv_txt = s.get("profile_name") or self.t("empty_slot")
                    grp_txt = "—"
                    if s.get("profile_id"):
                        grp_txt = (
                            self.t("source_manual")
                            if s.get("profile_source_type") == "manual"
                            else (s.get("profile_source_name") or "—")
                        )

                    chk = s.get("last_check") or {}
                    if not chk:
                        prof_chk = (self._profile_by_id(s.get("profile_id")) or {}).get("last_check") or {}
                        if isinstance(prof_chk, dict) and prof_chk.get("ping_ms") is not None:
                            chk = {"ping_ms": prof_chk.get("ping_ms")}
                    if sk == "active":
                        st_txt, fg = self.t("st_active"), c_active
                    elif sk == "disabled":
                        st_txt, fg = self.t("st_disabled"), c_disabled
                    elif sk == "error":
                        st_txt, fg = self.t("st_error"), c_error
                    else:
                        st_txt, fg = self.t("st_empty"), c_empty

                    ms_val = chk.get("ping_ms")
                    ping_txt = f"{ms_val} ms" if ms_val is not None else "—"
                    if chk.get("ok"):
                        cc = f" [{chk['country_code']}]" if chk.get("country_code") else ""
                        info_txt = f"{chk.get('ip', 'OK')}{cc}"
                    elif chk.get("error"):
                        info_txt = str(chk["error"])[:56]
                    else:
                        info_txt = "—"

                    has_prof = bool(s.get("profile_id"))
                    is_on = bool(s.get("enabled")) and has_prof
                    lan_locked = bool(
                        is_lan
                        and s.get("lan_auth_enabled")
                        and str(s.get("lan_user") or "").strip()
                        and str(s.get("lan_pass") or "").strip()
                    )

                    item = NumericTreeItem(["", "", s.get("label") or "", "", grp_txt, ping_txt, info_txt])
                    item.setData(0, Qt.ItemDataRole.UserRole, 1 if is_on else 0)
                    item.setData(0, Qt.ItemDataRole.UserRole + 1, s["id"])
                    item.setData(
                        0,
                        PORT_META_ROLE,
                        {
                            "id": s["id"],
                            "has_prof": has_prof,
                            "is_on": is_on,
                            "engine_running": engine_running,
                            "host": host,
                            "port": str(s["port"]),
                            "is_lan": is_lan,
                            "lan_locked": lan_locked,
                            "srv_txt": srv_txt,
                        },
                    )
                    item.setData(1, Qt.ItemDataRole.UserRole, int(s.get("port") or 0))
                    item.setData(3, Qt.ItemDataRole.UserRole, srv_txt.lower())
                    item.setData(5, Qt.ItemDataRole.UserRole, int(ms_val) if ms_val is not None else 999999)
                    item.setToolTip(0, st_txt)
                    if is_lan:
                        item.setToolTip(1, self.t("ctx_show_lan_qr"))
                    item.setTextAlignment(5, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    item.setSizeHint(0, QSize(0, 30))
                    for col in range(7):
                        item.setForeground(col, fg)

                    self.ports_tree.addTopLevelItem(item)
                    if s["id"] in keep_ids:
                        selected_items.append(item)

                self.ports_tree.setSortingEnabled(was_sorting)
                if selected_items:
                    for item in selected_items:
                        item.setSelected(True)
                    target = selected_items[0]
                else:
                    target = None
                self.selected_port_id = (
                    target.data(0, Qt.ItemDataRole.UserRole + 1) if target is not None else None
                )
            finally:
                self.ports_tree.blockSignals(False)
                self.ports_tree.setUpdatesEnabled(True)

        def render_profiles_table(self) -> None:
            profs = list(self.snapshot.get("profiles") or [])
            q = ""

            prev_sel = self.profs_tree.selectedItems()
            keep_ids = {
                it.data(0, Qt.ItemDataRole.UserRole + 1)
                for it in prev_sel
                if it.data(0, Qt.ItemDataRole.UserRole + 1)
            }

            was_sorting = self.profs_tree.isSortingEnabled()
            self.profs_tree.setUpdatesEnabled(False)
            self.profs_tree.setSortingEnabled(False)
            try:
                self.profs_tree.clear()

                active_sub = self._active_sub_filter
                for pr in profs:
                    if active_sub == "__manual__":
                        if pr.get("source_type") != "manual":
                            continue
                    elif active_sub and active_sub.startswith("__prof__:"):
                        if pr["id"] != active_sub[len("__prof__:"):]:
                            continue
                    elif active_sub and active_sub != "__all__":
                        pr_sid = str(pr.get("source_id") or "")
                        pr_sname = str(pr.get("source_name") or "")
                        if pr_sid != active_sub and pr_sname != self._active_sub_title:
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

                    it = NumericTreeItem([pr["name"], str(pr["protocol"]).upper(), ping_txt, bound])
                    it.setData(0, Qt.ItemDataRole.UserRole + 1, pr["id"])
                    it.setData(2, Qt.ItemDataRole.UserRole, int(ms) if ms is not None else 999999)
                    it.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.profs_tree.addTopLevelItem(it)
                    if pr["id"] in keep_ids:
                        it.setSelected(True)

                self.profs_tree.setSortingEnabled(was_sorting)
            finally:
                self.profs_tree.setUpdatesEnabled(True)

        def render_subs_table(self) -> None:
            prev_sel = self.subs_tree.selectedItems()
            keep_ids = {
                it.data(0, Qt.ItemDataRole.UserRole + 1)
                for it in prev_sel
                if it.data(0, Qt.ItemDataRole.UserRole + 1)
            }
            self.subs_tree.setUpdatesEnabled(False)
            try:
                self.subs_tree.clear()
                url_font = QFont("Consolas" if sys.platform == "win32" else "Menlo", 11)
                url_fg = QColor("#57606a" if self.theme_mode == "light" else "#8b949e")
                for sub in self.snapshot.get("subscriptions") or []:
                    it = QTreeWidgetItem([sub["name"], sub["url"], str(sub.get("last_count", 0)), sub.get("last_sync") or "—"])
                    it.setData(0, Qt.ItemDataRole.UserRole + 1, sub["id"])
                    it.setData(1, Qt.ItemDataRole.UserRole, sub["url"])
                    it.setFont(1, url_font)
                    it.setForeground(1, url_fg)
                    self.subs_tree.addTopLevelItem(it)
                    if sub["id"] in keep_ids:
                        it.setSelected(True)

                # Standalone links (vless:// / socks5:// / http://) on the same level as subscriptions
                for pr in self.snapshot.get("profiles") or []:
                    if pr.get("source_type") != "manual":
                        continue
                    link = str(pr.get("raw_link") or "").strip() or (
                        f"{str(pr.get('protocol') or '').lower()}://{pr.get('server')}:{pr.get('server_port')}"
                    )
                    key = f"__prof__:{pr['id']}"
                    it = QTreeWidgetItem([pr["name"], link, "1", "—"])
                    it.setData(0, Qt.ItemDataRole.UserRole + 1, key)
                    it.setData(1, Qt.ItemDataRole.UserRole, link)
                    it.setFont(1, url_font)
                    it.setForeground(1, url_fg)
                    self.subs_tree.addTopLevelItem(it)
                    if key in keep_ids:
                        it.setSelected(True)
            finally:
                self.subs_tree.setUpdatesEnabled(True)

        def _refresh_lan_ip_async(self) -> None:
            now = time.monotonic()
            if self._lan_ip_fetching or (self._cached_lan_ip and (now - self._last_lan_ip_ts) < 30.0):
                return
            self._lan_ip_fetching = True

            def _done(res: Any, _err: Any) -> None:
                self._lan_ip_fetching = False
                self._last_lan_ip_ts = time.monotonic()
                if isinstance(res, str) and res:
                    self._cached_lan_ip = res

            self.run_bg(get_local_lan_ip, _done)

        def refresh_ui(self) -> None:
            if self._menu_open:
                return
            st = engine.status()
            logs = engine.get_logs()
            self.snapshot = store.get_public_snapshot(st, logs)

            eng_name = st.get("engine_version") or st.get("engine_kind") or str((self.snapshot.get("settings") or {}).get("core_engine") or "xray")
            ports_list = self.snapshot.get("ports") or []
            profs_list = self.snapshot.get("profiles") or []
            subs_list = self.snapshot.get("subscriptions") or []
            is_running = bool(st.get("running"))
            active_cnt = sum(1 for s in ports_list if is_running and s.get("enabled") and s.get("profile_id"))

            self._set_btn_enabled(self.btn_start, not is_running)
            self._set_btn_enabled(self.btn_stop, is_running)

            active_ports = [s for s in ports_list if s.get("enabled") and s.get("profile_id")]
            active_err_cnt = sum(1 for s in active_ports if self._slot_status_kind(s) == "error")
            inactive_err_cnt = sum(
                1
                for s in ports_list
                if not (s.get("enabled") and s.get("profile_id")) and self._slot_status_kind(s) == "error"
            )
            sub_err_cnt = sum(1 for sb in subs_list if sb.get("last_error"))
            eng_label = st.get("engine_kind") or "core"
            if not is_running or bool(st.get("last_error")):
                dot_state = "err"
                dot_tip = self.t("status_stopped") if not is_running else self.t("st_error")
                if st.get("last_error"):
                    dot_tip += f"\n{str(st.get('last_error'))[:160]}"
            elif active_cnt == 0:
                dot_state = "idle"
                dot_tip = self.t("status_running", engine=eng_label) + " · " + self.t("st_empty")
                if sub_err_cnt or inactive_err_cnt:
                    dot_tip += f" ({self.t('st_error')}: {sub_err_cnt + inactive_err_cnt})"
            elif active_err_cnt >= active_cnt:
                dot_state = "warn_err"
                dot_tip = f"{self.t('status_running', engine=eng_label)} · {self.t('st_error')}: {active_err_cnt}/{active_cnt}"
            elif active_err_cnt > 0 or sub_err_cnt > 0 or inactive_err_cnt > 0:
                dot_state = "ok_warn"
                parts = []
                if active_err_cnt > 0:
                    parts.append(f"{self.t('st_error')}: {active_err_cnt}/{active_cnt}")
                if sub_err_cnt > 0:
                    parts.append(f"{self.t('btab_subs')}: {sub_err_cnt}")
                if inactive_err_cnt > 0:
                    parts.append(f"{self.t('st_disabled')}: {inactive_err_cnt}")
                dot_tip = f"{self.t('status_running', engine=eng_label)} · {', '.join(parts)}"
            else:
                dot_state = "ok"
                dot_tip = self.t("status_running", engine=eng_label)
            self.status_dot.set_state(dot_state)
            self.status_dot.setToolTip(dot_tip)

            any_lan = any(bool(s.get("allow_lan")) for s in ports_list)
            if any_lan:
                self._refresh_lan_ip_async()
                lan_txt = f"{self.t('lan_badge_on')}: {self._cached_lan_ip or '0.0.0.0'}"
            else:
                lan_txt = self.t("lan_badge_local")
            self._about_meta = {
                "core": str(eng_name),
                "ports": f"{active_cnt} / {len(ports_list)}",
                "servers": str(len(profs_list)),
                "lan": lan_txt,
            }
            if self._about_win is not None and self._about_win.isVisible():
                self._update_about_dialog_labels()

            self.btn_subs_all_servers.setText(f"{self.t('btab_servers')} ({len(profs_list)})")
            for entry in getattr(self, "ext_tabs", {}).values():
                page = entry.get("page")
                if page is not None:
                    page.update_ports(ports_list)

            # Differential & lazy table rendering: skip rebuilding hidden tabs until opened
            cur_tab = self.main_stack.currentIndex()
            subs_visible = (
                hasattr(self, "settings_overlay")
                and self.settings_overlay.isVisible()
                and hasattr(self, "settings_stack")
                and self.settings_stack.currentIndex() == 3
            )
            cur_sub_tab = self.subs_stack.currentIndex() if hasattr(self, "subs_stack") else 0

            ports_sig = json.dumps(
                [is_running, self.theme_mode, self.lang_code, self.filter_status, self.filter_group, self.filter_proto, ports_list],
                sort_keys=True,
                default=str,
            )
            if ports_sig != self._last_ports_sig:
                self._last_ports_sig = ports_sig
                if cur_tab == 0:
                    self._ports_dirty = False
                    self.render_ports_table()
                else:
                    self._ports_dirty = True

            profs_sig = json.dumps(
                [self.theme_mode, self.lang_code, self._active_sub_filter, self.filter_group, self.filter_proto, profs_list],
                sort_keys=True,
                default=str,
            )
            if profs_sig != self._last_profs_sig:
                self._last_profs_sig = profs_sig
                if subs_visible and cur_sub_tab == 1:
                    self._profs_dirty = False
                    self.render_profiles_table()
                else:
                    self._profs_dirty = True

            manual_sig = [
                (pr.get("id"), pr.get("name"), pr.get("raw_link"))
                for pr in profs_list
                if pr.get("source_type") == "manual"
            ]
            subs_sig = json.dumps(
                [self.theme_mode, self.lang_code, manual_sig, subs_list],
                sort_keys=True,
                default=str,
            )
            if subs_sig != self._last_subs_sig:
                self._last_subs_sig = subs_sig
                if subs_visible and cur_sub_tab == 0:
                    self._subs_dirty = False
                    self.render_subs_table()
                else:
                    self._subs_dirty = True

            if not self.log_paused:
                log_payload = engine.get_logs_since(self.last_log_seq)
                new_entries = log_payload.get("items") or []
                if new_entries:
                    lines = [str(e.get("text", "") if isinstance(e, dict) else e) for e in new_entries]
                    self._append_log_lines(lines)
                    self.last_log_seq = int(log_payload.get("seq", self.last_log_seq))

        # ------------------------------------------------------------------
        # INTERACTIONS & CONTEXT MENUS
        # ------------------------------------------------------------------
        def _on_ports_selected(self) -> None:
            items = self.ports_tree.selectedItems()
            self.selected_port_id = items[0].data(0, Qt.ItemDataRole.UserRole + 1) if items else None

        def _open_port_server_menu_by_id(self, slot_id: str, global_pt: QPoint) -> None:
            slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == slot_id), None)
            if not slot:
                return
            menu = self._make_menu(self)
            self._populate_pick_server_menu(menu, slot)
            self._exec_menu(menu, global_pt)

        def _open_port_qr_by_id(self, slot_id: str) -> None:
            slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == slot_id), None)
            if slot:
                self.show_lan_qr(slot)

        def _toggle_port_switch(self, slot_id: str, checked: bool) -> None:
            store.update_port(slot_id, enabled=bool(checked))
            self.run_bg(ctrl.restart_engine_if_running)
            self.refresh_ui()

        def _on_ports_double_click(self, item: QTreeWidgetItem, _col: int) -> None:
            sid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == sid), None)
            if slot:
                self.open_port_dialog(slot)

        def _set_port_profile(self, slot: dict[str, Any], prof: dict[str, Any] | None) -> None:
            self._maybe_restart_engine_after_port_change(
                slot["id"],
                lambda: store.update_port(slot["id"], profile_id=None),
            ) if prof is None else self._maybe_restart_engine_after_port_change(
                slot["id"],
                lambda: store.update_port(slot["id"], profile_id=prof["id"], enabled=True),
                status=self.t("msg_assigned", srv=prof["name"], port=slot["port"]),
            )

        def _maybe_restart_engine_after_port_change(
            self,
            slot_id: str,
            apply_change: Any,
            status: str | None = None,
        ) -> None:
            apply_change()
            self.refresh_ui()
            if status:
                self.set_status(status)

            def _after_restart(_res: Any, err: Any) -> None:
                self.refresh_ui()
                if err:
                    self.set_status(f"{self.t('msg_error')}: {err}")
                    return
                if engine.is_running():
                    self.run_bg(lambda: ctrl.check_ports(slot_id=slot_id))

            self.run_bg(ctrl.restart_engine_if_running, _after_restart)

        def _profiles_grouped_by_subscription(self) -> list[tuple[str, list[dict[str, Any]]]]:
            profs = self.snapshot.get("profiles") or []
            subs = self.snapshot.get("subscriptions") or []
            by_sub: dict[str, list[dict[str, Any]]] = {}
            manual: list[dict[str, Any]] = []
            for pr in profs:
                if pr.get("source_type") == "subscription" and pr.get("source_id"):
                    by_sub.setdefault(str(pr["source_id"]), []).append(pr)
                else:
                    manual.append(pr)

            groups: list[tuple[str, list[dict[str, Any]]]] = []
            seen_sub_ids: set[str] = set()
            for sub in subs:
                sid = str(sub.get("id") or "")
                items = by_sub.get(sid)
                if items:
                    groups.append((str(sub.get("name") or sid), items))
                    seen_sub_ids.add(sid)
            for sid, items in by_sub.items():
                if sid not in seen_sub_ids and items:
                    lbl = str(items[0].get("source_name") or sid)
                    groups.append((lbl, items))
            if manual:
                groups.append((self.t("source_manual"), manual))
            return groups

        def _populate_pick_server_menu(self, menu: QMenu, slot: dict[str, Any]) -> None:
            cur_pid = slot.get("profile_id")
            act_empty = menu.addAction(self.t("empty_slot"))
            act_empty.setCheckable(True)
            act_empty.setChecked(not cur_pid)
            act_empty.triggered.connect(lambda _ch=False, s=slot: self._set_port_profile(s, None))

            groups = self._profiles_grouped_by_subscription()
            for grp_name, items in groups:
                menu.addSection(grp_name)
                for pr in items:
                    act = menu.addAction(str(pr["name"]))
                    act.setCheckable(True)
                    act.setChecked(pr.get("id") == cur_pid)
                    act.triggered.connect(
                        lambda _ch=False, s=slot, p=pr: self._set_port_profile(s, p)
                    )

        def _on_ports_context_menu(self, pos: Any) -> None:
            item = self.ports_tree.itemAt(pos)
            if item is None:
                return
            sid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == sid), None)
            if not slot:
                return

            menu = self._make_menu(self)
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
            if slot.get("allow_lan"):
                a_lan = menu.addAction(self.t("ctx_copy_lan_link"))
                a_lan.triggered.connect(lambda: self.copy_to_clipboard(self._build_lan_link(slot)))
                a_qr = menu.addAction(self.t("ctx_show_lan_qr"))
                a_qr.triggered.connect(lambda: self.show_lan_qr(slot))
                lan_ip = get_local_lan_ip()
                if lan_ip:
                    for addr in (
                        f"{lan_ip}:{slot['port']}",
                        f"http://{lan_ip}:{slot['port']}",
                        f"socks5://{lan_ip}:{slot['port']}",
                    ):
                        a_addr = menu.addAction(self.t("ctx_copy_addr", addr=addr))
                        a_addr.triggered.connect(
                            lambda _ch=False, val=addr: self.copy_to_clipboard(val)
                        )

            menu.addSeparator()
            a_del = menu.addAction(self.icons["delete"], self.t("ctx_delete"))
            a_del.triggered.connect(self.delete_selected_ports)
            self._exec_menu(menu, self.ports_tree.viewport().mapToGlobal(pos))

        def _on_profs_context_menu(self, pos: Any) -> None:
            item = self.profs_tree.itemAt(pos)
            if item is None:
                return
            pid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            prof = self._profile_by_id(pid)
            if not prof:
                return

            menu = self._make_menu(self)
            assign_menu = menu.addMenu(self.t("ctx_assign_port"))
            for s in self.snapshot.get("ports") or []:
                act = assign_menu.addAction(f":{s['port']} ({s.get('label') or ''})")
                act.triggered.connect(
                    lambda _ch=False, s=s, p=prof: self._set_port_profile(s, p)
                )

            a_ping = menu.addAction(self.t("ctx_ping_prof"))
            a_ping.triggered.connect(lambda: self.run_bg(lambda: ctrl.ping_profiles(profile_id=prof["id"])))
            a_ren = menu.addAction(self.t("ctx_rename"))
            a_ren.triggered.connect(lambda: self._rename_profile(prof))
            menu.addSeparator()
            a_del = menu.addAction(self.icons["delete"], self.t("ctx_delete"))
            a_del.triggered.connect(self.delete_selected_profiles)
            self._exec_menu(menu, self.profs_tree.viewport().mapToGlobal(pos))

        def _on_subs_context_menu(self, pos: Any) -> None:
            item = self.subs_tree.itemAt(pos)
            if item is None:
                return
            sid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            if sid == "__manual__":
                return
            if isinstance(sid, str) and sid.startswith("__prof__:"):
                prof = self._profile_by_id(sid[len("__prof__:"):])
                if not prof:
                    return
                link = str(item.data(1, Qt.ItemDataRole.UserRole) or "")
                menu = self._make_menu(self)
                a_ren = menu.addAction(self.t("sub_btn_rename"))
                a_ren.triggered.connect(lambda: self._rename_profile(prof))
                a_copy = menu.addAction(self.t("sub_btn_copy"))
                a_copy.triggered.connect(lambda: self.copy_to_clipboard(link))
                menu.addSeparator()
                a_del = menu.addAction(self.icons["delete"], self.t("sub_btn_del"))
                a_del.triggered.connect(self.delete_selected_subs)
                self._exec_menu(menu, self.subs_tree.viewport().mapToGlobal(pos))
                return
            sub = next((s for s in (self.snapshot.get("subscriptions") or []) if s["id"] == sid), None)
            if not sub:
                return

            menu = self._make_menu(self)
            a_sync = menu.addAction(self.icons["sync"], self.t("sub_btn_sync"))
            a_sync.triggered.connect(lambda: self.run_bg(lambda: ctrl.sync_subscriptions(sub_id=sub["id"])))
            a_edit = menu.addAction(self.t("sub_btn_edit"))
            a_edit.triggered.connect(lambda: self._edit_sub(sub))
            a_ren = menu.addAction(self.t("sub_btn_rename"))
            a_ren.triggered.connect(lambda: self._rename_sub(sub))
            a_copy = menu.addAction(self.t("sub_btn_copy"))
            a_copy.triggered.connect(lambda: self.copy_to_clipboard(sub["url"]))
            menu.addSeparator()
            a_del = menu.addAction(self.icons["delete"], self.t("sub_btn_del"))
            a_del.triggered.connect(self.delete_selected_subs)
            self._exec_menu(menu, self.subs_tree.viewport().mapToGlobal(pos))

        def _edit_selected_profile(self) -> None:
            items = self.profs_tree.selectedItems()
            if not items:
                return
            pid = items[0].data(0, Qt.ItemDataRole.UserRole + 1)
            prof = self._profile_by_id(pid)
            if prof:
                self._rename_profile(prof)

        def _edit_selected_sub(self) -> None:
            items = self.subs_tree.selectedItems()
            if not items:
                return
            sid = items[0].data(0, Qt.ItemDataRole.UserRole + 1)
            if not sid or sid == "__manual__":
                return
            sub = next((s for s in (self.snapshot.get("subscriptions") or []) if s.get("id") == sid), None)
            if sub:
                self._edit_sub(sub)

        def _rename_profile(self, prof: dict[str, Any]) -> None:
            new_n, ok = QInputDialog.getText(self, self.t("ctx_rename"), self.t("dlg_port_label"), text=prof["name"])
            if ok and new_n.strip():
                store.rename_profile(prof["id"], new_n.strip())
                self.refresh_ui()

        def delete_selected_profiles(self) -> None:
            items = self.profs_tree.selectedItems()
            if not items:
                return
            pids = [it.data(0, Qt.ItemDataRole.UserRole + 1) for it in items]
            pids = [pid for pid in pids if pid]
            if not pids:
                return
            label = (
                (self._profile_by_id(pids[0]) or {}).get("name", pids[0])
                if len(pids) == 1
                else str(len(pids))
            )
            if self.ask_confirm(self.t("ctx_delete"), self.t("msg_confirm_del", name=label)):
                for pid in pids:
                    store.delete_profile(pid)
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
            if not self.ask_confirm(
                self.t("srv_assign_btn"),
                f"{prof['name']}  →  :{slot['port']} ({slot.get('label') or slot['port']})?",
            ):
                return
            self._set_port_profile(slot, prof)

        def delete_selected_ports(self) -> None:
            items = self.ports_tree.selectedItems()
            if not items:
                return
            sids = [it.data(0, Qt.ItemDataRole.UserRole + 1) for it in items]
            sids = [sid for sid in sids if sid and sid != "__manual__"]
            if not sids:
                return
            if len(sids) == 1:
                slot = next((s for s in (self.snapshot.get("ports") or []) if s["id"] == sids[0]), None)
                label = f":{slot['port']}" if slot else sids[0]
            else:
                label = str(len(sids))
            if self.ask_confirm(self.t("ctx_delete"), self.t("msg_confirm_del", name=label)):
                for sid in sids:
                    store.delete_port(sid)
                self.run_bg(ctrl.restart_engine_if_running)
                self.refresh_ui()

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
                    self.run_bg(ctrl.check_ports)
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
            subs_visible = (
                hasattr(self, "settings_overlay")
                and self.settings_overlay.isVisible()
                and hasattr(self, "settings_stack")
                and self.settings_stack.currentIndex() == 3
            )
            if subs_visible and self.subs_stack.currentIndex() == 1:
                self.run_bg(ctrl.ping_profiles)
            elif engine.is_running():
                self.run_bg(ctrl.check_ports)
            else:
                self.run_bg(ctrl.ping_profiles)

        # --- Subscription actions ---
        def _edit_sub(self, sub: dict[str, Any]) -> None:
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("dlg_sub_edit"))
            dlg.setMinimumWidth(460)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(16, 14, 16, 14)
            lay.setSpacing(10)

            form = QFormLayout()
            form.setSpacing(8)
            name_ed = QLineEdit(str(sub.get("name") or ""), dlg)
            name_ed.setPlaceholderText(self.t("sub_name_optional"))
            url_ed = QLineEdit(str(sub.get("url") or ""), dlg)
            url_ed.setFont(QFont("Consolas" if sys.platform == "win32" else "Menlo", 9))
            url_ed.setPlaceholderText("https://...")
            form.addRow(self.t("sub_add_name"), name_ed)
            form.addRow(self.t("sub_edit_url"), url_ed)
            lay.addLayout(form)

            btns = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
                dlg,
            )
            save_btn = btns.button(QDialogButtonBox.StandardButton.Save)
            save_btn.setText(self.t("dlg_save"))
            save_btn.setObjectName("btnPrimary")
            cancel_btn = btns.button(QDialogButtonBox.StandardButton.Cancel)
            cancel_btn.setText(self.t("dlg_cancel"))
            lay.addWidget(btns)

            old_url = str(sub.get("url") or "").strip()

            def do_save() -> None:
                new_url = url_ed.text().strip()
                new_name = name_ed.text().strip()
                try:
                    store.update_subscription(sub["id"], name=new_name, url=new_url)
                except Exception as exc:
                    QMessageBox.critical(dlg, self.t("msg_error"), str(exc))
                    return
                dlg.accept()
                self._last_subs_sig = None
                self.refresh_ui()
                if new_url != old_url:
                    self.run_bg(lambda sub_id=sub["id"]: ctrl.sync_subscriptions(sub_id=sub_id))

            btns.accepted.connect(do_save)
            btns.rejected.connect(dlg.reject)
            self._apply_hand_cursors(dlg)
            url_ed.setFocus()
            url_ed.selectAll()
            dlg.exec()

        def _rename_sub(self, sub: dict[str, Any]) -> None:
            new_n, ok = QInputDialog.getText(self, self.t("sub_btn_rename"), self.t("col_sub_name"), text=sub["name"])
            if ok and new_n.strip():
                store.rename_subscription(sub["id"], new_n.strip())
                self.refresh_ui()

        def delete_selected_subs(self) -> None:
            items = self.subs_tree.selectedItems()
            if not items:
                return
            sids = [it.data(0, Qt.ItemDataRole.UserRole + 1) for it in items]
            sids = [sid for sid in sids if sid and sid != "__manual__"]
            if not sids:
                return
            if len(sids) == 1:
                if str(sids[0]).startswith("__prof__:"):
                    label = (self._profile_by_id(str(sids[0])[len("__prof__:"):]) or {}).get("name", sids[0])
                else:
                    sub = next((s for s in (self.snapshot.get("subscriptions") or []) if s["id"] == sids[0]), None)
                    label = sub["name"] if sub else sids[0]
            else:
                label = str(len(sids))
            if self.ask_confirm(self.t("sub_btn_del"), self.t("msg_confirm_del", name=label)):
                for sid in sids:
                    if str(sid).startswith("__prof__:"):
                        store.delete_profile(str(sid)[len("__prof__:"):])
                    else:
                        store.delete_subscription(sid, remove_profiles=True)
                self.run_bg(ctrl.restart_engine_if_running)
                self.refresh_ui()

        # --- Logs ---
        def _log_line_color(self, line: str) -> str | None:
            low = line.lower()
            if self.theme_mode == "dark":
                c_error, c_warn, c_ok = "#c59a9e", "#c9b48a", "#8ab79f"
            else:
                c_error, c_warn, c_ok = "#b05a63", "#9a7b3a", "#3d8a68"
            if any(tok in low for tok in (
                "[error]", " error", "fatal", "panic", "failed", "failure",
                "exception", "traceback", "refused", "timed out", "timeout",
                "rejected", "ошибка", "unavailable",
            )):
                return c_error
            if any(tok in low for tok in ("[warning]", " warning", "warn:", "deprecated")):
                return c_warn
            if any(tok in low for tok in (
                "[info]", "accepted", "started", "запуск", "listening",
                "tunneling", "dialing", "success",
            )):
                return c_ok
            return None

        def _log_query(self) -> str:
            if not hasattr(self, "log_search"):
                return ""
            return self.log_search.text().strip().lower()

        def _insert_log_lines(self, lines: list[str]) -> None:
            if not lines:
                return
            self.log_box.setUpdatesEnabled(False)
            try:
                cursor = self.log_box.textCursor()
                cursor.beginEditBlock()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                if not self.log_box.document().isEmpty():
                    cursor.insertBlock()
                fmt_cache: dict[str, QTextCharFormat] = {}
                default_fmt = QTextCharFormat()
                for idx, line in enumerate(lines):
                    if idx > 0:
                        cursor.insertBlock()
                    color = self._log_line_color(line)
                    if color:
                        fmt = fmt_cache.get(color)
                        if fmt is None:
                            fmt = QTextCharFormat()
                            fmt.setForeground(QColor(color))
                            fmt_cache[color] = fmt
                    else:
                        fmt = default_fmt
                    cursor.insertText(line, fmt)
                cursor.endEditBlock()
                self.log_box.setTextCursor(cursor)
            finally:
                self.log_box.setUpdatesEnabled(True)

        def _render_logs(self) -> None:
            if not hasattr(self, "log_box"):
                return
            q = self._log_query()
            lines = self._log_lines if not q else [ln for ln in self._log_lines if q in ln.lower()]
            self.log_box.clear()
            self._insert_log_lines(lines)
            sb = self.log_box.verticalScrollBar()
            if sb is not None:
                sb.setValue(sb.maximum())
            self._update_log_count(len(lines))

        def _update_log_count(self, shown: int | None = None) -> None:
            if not hasattr(self, "lbl_log_count"):
                return
            total = len(self._log_lines)
            q = self._log_query()
            if shown is None:
                shown = total if not q else sum(1 for ln in self._log_lines if q in ln.lower())
            self.lbl_log_count.setText(f"{shown} / {total}" if q else str(total))

        def _append_log_lines(self, lines: list[str]) -> None:
            if not lines:
                return
            self._log_lines.extend(lines)
            if len(self._log_lines) > 5000:
                self._log_lines = self._log_lines[-5000:]
                self._render_logs()
                return
            q = self._log_query()
            shown = [ln for ln in lines if not q or q in ln.lower()]
            if shown:
                sb = self.log_box.verticalScrollBar()
                at_bottom = sb is None or sb.value() >= sb.maximum() - 4
                self._insert_log_lines(shown)
                if not self._logs_fullscreen or at_bottom:
                    if sb is not None:
                        sb.setValue(sb.maximum())
            self._update_log_count()

        def copy_logs(self) -> None:
            text = self.log_box.toPlainText().strip()
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(text)
            line_count = len(text.splitlines()) if text else 0
            self.set_status(self.t("msg_logs_copied", n=line_count))

        def toggle_log_pause(self) -> None:
            self.log_paused = not self.log_paused
            self._apply_texts()

        def clear_logs(self) -> None:
            self.last_log_seq = engine.clear_logs()
            self._log_lines.clear()
            self.log_box.clear()
            self._update_log_count(0)

        # ------------------------------------------------------------------
        # DIALOGS
        # ------------------------------------------------------------------
        def _build_port_form_page(self, dlg: QDialog, slot: dict[str, Any] | None) -> QWidget:
            page = QWidget(dlg)
            form = QFormLayout(page)
            form.setContentsMargins(0, 10, 0, 0)
            form.setHorizontalSpacing(12)
            form.setVerticalSpacing(8)

            port_ed = QLineEdit(str(slot["port"]) if slot else str(self.snapshot.get("next_free_port") or 10801), page)
            label_ed = QLineEdit(str(slot.get("label") or "") if slot else "", page)
            lan_cb = QCheckBox(self.t("dlg_allow_lan"), page)
            lan_cb.setChecked(bool(slot.get("allow_lan", False)) if slot else False)

            lan_box = QWidget(page)
            lan_box_lay = QVBoxLayout(lan_box)
            lan_box_lay.setContentsMargins(0, 0, 0, 0)
            lan_box_lay.setSpacing(6)
            lan_btn_row = QHBoxLayout()
            lan_btn_row.setSpacing(6)
            copy_lan_btn = QPushButton(f"🔗 {self.t('dlg_lan_link_btn')}", lan_box)
            copy_lan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            qr_lan_btn = QPushButton(f"📱 {self.t('dlg_lan_qr_btn')}", lan_box)
            qr_lan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            lan_btn_row.addWidget(copy_lan_btn)
            lan_btn_row.addWidget(qr_lan_btn)
            lan_btn_row.addStretch(1)
            lan_box_lay.addLayout(lan_btn_row)
            fw_btn = QPushButton(f"🛡️ {self.t('dlg_firewall_btn')}", lan_box)
            fw_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            lan_box_lay.addWidget(fw_btn)
            lan_box.setVisible(lan_cb.isChecked())

            auth_cb = QCheckBox(self.t("dlg_lan_auth"), page)
            auth_cb.setChecked(bool(slot.get("lan_auth_enabled", False)) if slot else False)
            auth_cb.setVisible(lan_cb.isChecked())

            auth_box = QWidget(page)
            auth_form = QFormLayout(auth_box)
            auth_form.setContentsMargins(0, 2, 0, 0)
            auth_form.setHorizontalSpacing(12)
            auth_form.setVerticalSpacing(8)
            user_ed = QLineEdit(str(slot.get("lan_user") or "nodeflow") if slot else "nodeflow", auth_box)
            pass_ed = QLineEdit(str(slot.get("lan_pass") or "") if slot else "", auth_box)
            pass_ed.setEchoMode(QLineEdit.EchoMode.Password)
            eye_btn = QPushButton("👁", auth_box)
            eye_btn.setFixedWidth(34)
            eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            eye_btn.setToolTip(self.t("dlg_lan_pass_show"))
            gen_btn = QPushButton("🎲", auth_box)
            gen_btn.setFixedWidth(34)
            gen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            gen_btn.setToolTip(self.t("dlg_lan_pass_gen"))
            pass_row = QWidget(auth_box)
            pass_row_lay = QHBoxLayout(pass_row)
            pass_row_lay.setContentsMargins(0, 0, 0, 0)
            pass_row_lay.setSpacing(4)
            pass_row_lay.addWidget(pass_ed, 1)
            pass_row_lay.addWidget(eye_btn)
            pass_row_lay.addWidget(gen_btn)
            auth_form.addRow(self.t("dlg_lan_user"), user_ed)
            auth_form.addRow(self.t("dlg_lan_pass"), pass_row)
            auth_box.setVisible(lan_cb.isChecked() and auth_cb.isChecked())

            def _set_pass_visible(show: bool) -> None:
                pass_ed.setEchoMode(
                    QLineEdit.EchoMode.Normal if show else QLineEdit.EchoMode.Password
                )
                eye_btn.setText("🙈" if show else "👁")
                eye_btn.setToolTip(
                    self.t("dlg_lan_pass_hide") if show else self.t("dlg_lan_pass_show")
                )

            def _on_eye() -> None:
                _set_pass_visible(pass_ed.echoMode() == QLineEdit.EchoMode.Password)

            def _gen_pass() -> None:
                if not user_ed.text().strip():
                    user_ed.setText("nodeflow")
                pass_ed.setText(self._generate_lan_password())
                _set_pass_visible(True)

            def _on_auth_toggled(checked: bool) -> None:
                auth_box.setVisible(lan_cb.isChecked() and checked)
                if checked:
                    if not user_ed.text().strip():
                        user_ed.setText("nodeflow")
                    if not pass_ed.text().strip():
                        _gen_pass()

            def _on_lan_toggled(checked: bool) -> None:
                lan_box.setVisible(checked)
                auth_cb.setVisible(checked)
                auth_box.setVisible(checked and auth_cb.isChecked())

            eye_btn.clicked.connect(_on_eye)
            gen_btn.clicked.connect(_gen_pass)
            auth_cb.toggled.connect(_on_auth_toggled)
            lan_cb.toggled.connect(_on_lan_toggled)

            def _read_slot_like() -> dict[str, Any] | None:
                try:
                    pnum = int(port_ed.text().strip())
                except Exception:
                    QMessageBox.warning(dlg, self.t("msg_error"), self.t("dlg_port_invalid"))
                    return None
                user_val = user_ed.text().strip()
                pass_val = pass_ed.text().strip()
                if lan_cb.isChecked() and auth_cb.isChecked() and (not user_val or not pass_val):
                    QMessageBox.warning(dlg, self.t("msg_error"), self.t("dlg_lan_auth_required"))
                    return None
                return {
                    "id": slot["id"] if slot else None,
                    "port": pnum,
                    "label": label_ed.text().strip() or f"Port {pnum}",
                    "allow_lan": lan_cb.isChecked(),
                    "lan_auth_enabled": auth_cb.isChecked(),
                    "lan_user": user_val,
                    "lan_pass": pass_val,
                }

            def do_copy_lan() -> None:
                cur = _read_slot_like()
                if cur is not None:
                    self.copy_to_clipboard(self._build_lan_link(cur))

            def do_show_qr() -> None:
                cur = _read_slot_like()
                if cur is not None:
                    self.show_lan_qr(cur)

            copy_lan_btn.clicked.connect(do_copy_lan)
            qr_lan_btn.clicked.connect(do_show_qr)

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
            form.addRow(lan_box)
            form.addRow(auth_cb)
            form.addRow(auth_box)

            def do_save() -> None:
                try:
                    pnum = int(port_ed.text().strip())
                except Exception:
                    QMessageBox.warning(dlg, self.t("msg_error"), self.t("dlg_port_invalid"))
                    return
                user_val = user_ed.text().strip()
                pass_val = pass_ed.text().strip()
                if lan_cb.isChecked() and auth_cb.isChecked():
                    if not user_val or not pass_val:
                        QMessageBox.warning(dlg, self.t("msg_error"), self.t("dlg_lan_auth_required"))
                        return
                try:
                    if slot:
                        store.update_port(
                            slot["id"],
                            port=pnum,
                            label=label_ed.text(),
                            allow_lan=lan_cb.isChecked(),
                            lan_auth_enabled=auth_cb.isChecked(),
                            lan_user=user_val,
                            lan_pass=pass_val,
                        )
                    else:
                        store.add_port(
                            pnum,
                            label=label_ed.text(),
                            allow_lan=lan_cb.isChecked(),
                            lan_auth_enabled=auth_cb.isChecked(),
                            lan_user=user_val,
                            lan_pass=pass_val,
                        )
                except Exception as exc:
                    QMessageBox.critical(dlg, self.t("msg_error"), str(exc))
                    return
                if engine.is_running():
                    self.run_bg(ctrl.restart_engine_if_running)
                self.refresh_ui()
                dlg.accept()

            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, page)
            save_btn = btns.button(QDialogButtonBox.StandardButton.Save)
            save_btn.setText(self.t("dlg_save"))
            save_btn.setObjectName("btnPrimary")
            cancel_btn = btns.button(QDialogButtonBox.StandardButton.Cancel)
            cancel_btn.setText(self.t("dlg_cancel"))
            btns.accepted.connect(do_save)
            btns.rejected.connect(dlg.reject)
            form.addRow(btns)
            return page

        def open_port_dialog(self, slot: dict[str, Any] | None = None) -> None:
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("dlg_port_edit") if slot else self.t("dlg_port_add"))
            dlg.setMinimumWidth(380)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(16, 14, 16, 14)
            lay.addWidget(self._build_port_form_page(dlg, slot))
            self._apply_hand_cursors(dlg)
            dlg.exec()

        def _build_sub_form_page(self, dlg: QDialog) -> QWidget:
            page = QWidget(dlg)
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 10, 0, 0)
            lay.setSpacing(10)

            hint = QLabel(self.t("sub_add_hint"), page)
            hint.setObjectName("appSubtitle")
            hint.setWordWrap(True)
            lay.addWidget(hint)

            name_row = QHBoxLayout()
            name_lbl = QLabel(self.t("sub_add_name"), page)
            name_ed = QLineEdit(page)
            name_ed.setPlaceholderText(self.t("sub_name_optional"))
            name_row.addWidget(name_lbl)
            name_row.addWidget(name_ed, 1)
            lay.addLayout(name_row)

            url_lbl = QLabel(self.t("sub_add_links_lbl"), page)
            lay.addWidget(url_lbl)

            txt = QPlainTextEdit(page)
            mono = QFont("Consolas" if sys.platform == "win32" else "Menlo", 9)
            txt.setFont(mono)
            txt.setPlaceholderText("https://...\nvless://...\nsocks5://...")
            lay.addWidget(txt, 1)

            def do_add() -> None:
                raw = txt.toPlainText().strip()
                if not raw:
                    dlg.reject()
                    return
                custom_name = name_ed.text().strip()

                sub_urls: list[str] = []
                proxy_lines: list[str] = []
                for line in raw.splitlines():
                    s = line.strip()
                    if not s or s.startswith("#"):
                        continue
                    low = s.lower()
                    if low.startswith(("vless://", "vmess://", "trojan://", "ss://", "socks://", "socks5://")):
                        proxy_lines.append(s)
                    elif low.startswith(("http://", "https://")):
                        # HTTP proxy link (e.g. http://user:pass@192.168.1.5:20856) vs subscription URL
                        parsed_u = urllib.parse.urlparse(s)
                        has_port = parsed_u.port is not None
                        is_plain_proxy = has_port and (parsed_u.path in ("", "/")) and not parsed_u.query
                        if is_plain_proxy:
                            proxy_lines.append(s)
                        else:
                            sub_urls.append(s)
                    else:
                        proxy_lines.append(s)

                added_subs: list[str] = []
                for u in sub_urls:
                    try:
                        sub = store.add_subscription(custom_name if len(sub_urls) == 1 else "", u)
                        added_subs.append(sub["id"])
                    except Exception as exc:
                        QMessageBox.critical(dlg, self.t("msg_error"), str(exc))

                added_profs = 0
                if proxy_lines:
                    parsed, errs = parse_subscription_content("\n".join(proxy_lines))
                    if parsed:
                        store.add_manual_profiles(parsed, auto_assign=False, create_slots=False)
                        added_profs = len(parsed)
                    elif not added_subs:
                        QMessageBox.critical(dlg, self.t("msg_error"), errs[0] if errs else "No valid links found")
                        return

                dlg.accept()
                self.refresh_ui()
                if added_subs:
                    for sid in added_subs:
                        self.run_bg(lambda sub_id=sid: ctrl.sync_subscriptions(sub_id=sub_id))
                if added_profs:
                    self.set_status(f"+{added_profs}")

            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, page)
            ok_btn = btns.button(QDialogButtonBox.StandardButton.Ok)
            ok_btn.setText(self.t("sub_btn_add"))
            ok_btn.setObjectName("btnPrimary")
            cancel_btn = btns.button(QDialogButtonBox.StandardButton.Cancel)
            cancel_btn.setText(self.t("dlg_cancel"))
            btns.accepted.connect(do_add)
            btns.rejected.connect(dlg.reject)
            lay.addWidget(btns)
            return page

        def open_add_dialog(self, initial_tab: str = "port") -> None:
            dlg = QDialog(self)
            dlg.setWindowTitle(self.t("dlg_add_title"))
            dlg.setMinimumWidth(400)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(16, 12, 16, 14)
            lay.setSpacing(8)

            tab_row = QHBoxLayout()
            tab_row.setSpacing(4)
            tab_group = QButtonGroup(dlg)
            tab_group.setExclusive(True)
            btn_port = QPushButton(self.t("dlg_add_tab_port"), dlg)
            btn_port.setObjectName("tabBtn")
            btn_port.setCheckable(True)
            btn_port.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_sub = QPushButton(self.t("dlg_add_tab_sub"), dlg)
            btn_sub.setObjectName("tabBtn")
            btn_sub.setCheckable(True)
            btn_sub.setCursor(Qt.CursorShape.PointingHandCursor)
            tab_group.addButton(btn_port, 0)
            tab_group.addButton(btn_sub, 1)
            tab_row.addWidget(btn_port)
            tab_row.addWidget(btn_sub)
            tab_row.addStretch(1)
            lay.addLayout(tab_row)

            port_page = self._build_port_form_page(dlg, None)
            sub_page = self._build_sub_form_page(dlg)
            lay.addWidget(port_page, 1)
            lay.addWidget(sub_page, 1)

            def switch_tab(idx: int) -> None:
                is_sub = idx == 1
                port_page.setVisible(not is_sub)
                sub_page.setVisible(is_sub)
                (btn_sub if is_sub else btn_port).setChecked(True)
                if is_sub:
                    dlg.resize(570, 410)
                else:
                    dlg.resize(420, 310)

            btn_port.clicked.connect(lambda _ch=False: switch_tab(0))
            btn_sub.clicked.connect(lambda _ch=False: switch_tab(1))
            switch_tab(1 if initial_tab == "sub" else 0)
            self._apply_hand_cursors(dlg)
            dlg.exec()

        def open_add_sub_dialog(self) -> None:
            self.open_add_dialog(initial_tab="sub")

        def open_settings_dialog(self) -> None:
            self.show_window()
            self.open_settings_overlay(0)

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
            self.tray_icon.setToolTip(f"NodeFlowPC v{APP_VERSION}")
            self.tray_menu = self._make_menu(self)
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

        def _poll_show_trigger(self) -> None:
            try:
                if self.show_trigger_path.exists():
                    self.show_trigger_path.unlink()
                    self.show_window()
            except Exception:
                pass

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
            self._style_menu_tree(self.tray_menu)

        # ------------------------------------------------------------------
        # ABOUT DIALOG (macOS "About This Mac" style)
        # ------------------------------------------------------------------
        def _update_about_dialog_labels(self) -> None:
            win = self._about_win
            if win is None:
                return
            meta = self._about_meta or {}
            lbls = getattr(win, "_val_labels", None)
            if not isinstance(lbls, dict):
                return
            lbls["core"].setText(meta.get("core") or "—")
            lbls["ports"].setText(meta.get("ports") or "0 / 0")
            lbls["servers"].setText(meta.get("servers") or "0")
            lbls["lan"].setText(meta.get("lan") or self.t("lan_badge_local"))

        def open_about_dialog(self) -> None:
            if self._about_win is not None and self._about_win.isVisible():
                self._about_win.raise_()
                self._about_win.activateWindow()
                self._update_about_dialog_labels()
                return

            dlg = QDialog(self, Qt.WindowType.Window)
            dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            dlg.setWindowTitle(f"NodeFlowPC v{APP_VERSION}")
            dlg.setFixedSize(292, 344)

            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(20, 18, 20, 16)
            lay.setSpacing(10)

            icon_lbl = QLabel(dlg)
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pm = app.windowIcon().pixmap(64, 64)
            if not pm.isNull():
                icon_lbl.setPixmap(pm)
            lay.addWidget(icon_lbl)

            title_lbl = QLabel("NodeFlowPC", dlg)
            title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title_lbl.setStyleSheet("font-size: 18px; font-weight: 700;")
            lay.addWidget(title_lbl)

            ver_lbl = QLabel(f"v{APP_VERSION}", dlg)
            ver_lbl.setObjectName("hintLbl")
            ver_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(ver_lbl)

            lay.addSpacing(4)

            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(6)
            key_color = "#57606a" if self.theme_mode == "light" else "#8b949e"

            rows = [
                ("core", self.t("set_core").rstrip(":")),
                ("ports", self.t("menu_ports")),
                ("servers", self.t("btab_servers")),
                ("lan", "LAN"),
                ("os", "OS"),
            ]
            val_labels: dict[str, QLabel] = {}
            for r_idx, (k_id, k_text) in enumerate(rows):
                kl = QLabel(k_text, dlg)
                kl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                kl.setStyleSheet(f"color: {key_color}; font-size: 12px;")
                vl = QLabel("—", dlg)
                vl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                vl.setStyleSheet("font-size: 12px;")
                grid.addWidget(kl, r_idx, 0)
                grid.addWidget(vl, r_idx, 1)
                val_labels[k_id] = vl

            os_name = "macOS" if sys.platform == "darwin" else ("Windows" if sys.platform == "win32" else sys.platform)
            os_rel = platform.mac_ver()[0] if sys.platform == "darwin" else platform.release()
            arch = platform.machine() or ""
            val_labels["os"].setText(f"{os_name} {os_rel} ({arch})".strip())

            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            lay.addLayout(grid)
            lay.addStretch(1)

            link_color = "#0969da" if self.theme_mode == "light" else "#58a6ff"
            ok_color = "#1a7f37" if self.theme_mode == "light" else "#3fb950"
            err_color = "#cf222e" if self.theme_mode == "light" else "#f85149"

            btn_upd = QPushButton(self.t("menu_check_updates").rstrip(".…"), dlg)
            btn_upd.setFlat(True)
            btn_upd.setCursor(Qt.CursorShape.PointingHandCursor)

            def _style_upd_btn(color: str, *, underline: bool = True, bold: bool = False) -> None:
                weight = "600" if bold else "400"
                deco = "underline" if underline else "none"
                btn_upd.setStyleSheet(
                    f"QPushButton {{ border: none; background: transparent; padding: 1px 4px;"
                    f" color: {color}; font-size: 11px; font-weight: {weight}; text-decoration: none; }}"
                    f"QPushButton:hover {{ text-decoration: {deco}; }}"
                    f"QPushButton:disabled {{ color: {key_color}; }}"
                )

            _style_upd_btn(link_color)
            if isinstance(self.update_info, dict) and self.update_info.get("status") == "update_available":
                avail_ver = str(self.update_info.get("tag_name") or self.update_info.get("latest_version") or "")
                btn_upd.setText(self.t("upd_available", ver=avail_ver))
                _style_upd_btn(link_color, bold=True)

            alive = {"ok": True}

            def _on_upd_click() -> None:
                cur_info = self.update_info
                if isinstance(cur_info, dict) and cur_info.get("status") == "update_available":
                    self.open_updates_dialog()
                    return
                btn_upd.setEnabled(False)
                btn_upd.setText(self.t("upd_checking"))
                _style_upd_btn(key_color, underline=False)

                def _cb(info: dict[str, Any]) -> None:
                    if not alive["ok"]:
                        return
                    try:
                        btn_upd.setEnabled(True)
                        st_kind = info.get("status")
                        if st_kind == "update_available":
                            ver = str(info.get("tag_name") or info.get("latest_version") or "")
                            btn_upd.setText(self.t("upd_available", ver=ver))
                            _style_upd_btn(link_color, bold=True)
                            self.open_updates_dialog()
                        elif st_kind == "up_to_date":
                            btn_upd.setText(self.t("upd_up_to_date", ver=f"v{APP_VERSION}"))
                            _style_upd_btn(ok_color)
                        else:
                            msg = str(info.get("message") or "Error").strip().splitlines()[0]
                            if len(msg) > 42:
                                msg = msg[:39] + "…"
                            btn_upd.setText(msg)
                            _style_upd_btn(err_color)
                    except RuntimeError:
                        pass

                self.check_updates_bg(silent=False, on_done=_cb)

            btn_upd.clicked.connect(_on_upd_click)
            lay.addWidget(btn_upd, 0, Qt.AlignmentFlag.AlignHCenter)

            btn_close = QPushButton(self.t("btn_close"), dlg)
            btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_close.setFixedWidth(100)
            btn_close.clicked.connect(dlg.close)
            lay.addWidget(btn_close, 0, Qt.AlignmentFlag.AlignHCenter)

            dlg._val_labels = val_labels  # type: ignore[attr-defined]
            self._about_win = dlg
            dlg.destroyed.connect(lambda _obj=None: (alive.__setitem__("ok", False), setattr(self, "_about_win", None)))
            self._update_about_dialog_labels()
            self._apply_hand_cursors(dlg)
            dlg.show()

        # ------------------------------------------------------------------
        # AUTO-UPDATE & UPDATES DIALOG
        # ------------------------------------------------------------------
        def _refresh_update_pill(self) -> None:
            info = self.update_info
            self.btn_update.setText("")
            if isinstance(info, dict) and info.get("status") == "update_available":
                ver = str(info.get("tag_name") or info.get("latest_version") or "")
                self.btn_update.setIcon(self.icons["update_avail"])
                self._set_btn_enabled(self.btn_update, True)
                self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
                self.btn_update.setToolTip(self.t("upd_pill", ver=ver))
                if self.btn_update.objectName() != "btnUpdateAvail":
                    self.btn_update.setObjectName("btnUpdateAvail")
                    self.btn_update.style().unpolish(self.btn_update)
                    self.btn_update.style().polish(self.btn_update)
            else:
                self.btn_update.setIcon(self.icons["update_idle"])
                self._set_btn_enabled(self.btn_update, False)
                self.btn_update.setCursor(Qt.CursorShape.ArrowCursor)
                self.btn_update.setToolTip(self.t("upd_up_to_date", ver=f"v{APP_VERSION}"))
                if self.btn_update.objectName() != "btnUpdateIdle":
                    self.btn_update.setObjectName("btnUpdateIdle")
                    self.btn_update.style().unpolish(self.btn_update)
                    self.btn_update.style().polish(self.btn_update)

        def check_updates_bg(self, *, silent: bool = True, on_done: Any = None) -> None:
            if silent and not bool(store.get_settings().get("auto_check_updates", True)):
                return

            def _work() -> dict[str, Any]:
                targets = ctrl.get_active_proxy_targets()
                proxy_target = targets[0] if targets else None
                return check_github_release(
                    repo=DEFAULT_UPDATE_REPO,
                    current_version=APP_VERSION,
                    proxy_port=proxy_target,
                )

            def _finish(res: Any, err: Any) -> None:
                if err or not isinstance(res, dict):
                    info = {
                        "ok": False,
                        "status": "error",
                        "message": str(err or "Unknown error"),
                        "current_version": f"v{APP_VERSION}",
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
            v_cur = QLabel(f"v{APP_VERSION}", dlg)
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
            btn_credits = QPushButton(self.t("about_credits"), dlg)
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
                    status_lbl.setText(self.t("upd_up_to_date", ver=f"v{APP_VERSION}"))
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
                        exe_name="NodeFlowPC.exe",
                        app_bundle_name="NodeFlowPC.app",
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
                # Stop core binaries synchronously before PyInstaller exits so _MEI temp dir cleans up cleanly
                try:
                    ctrl.stop_background_tasks()
                    engine.stop()
                except Exception:
                    pass
                res = apply_staged_update(
                    app_dir=get_app_install_dir(),
                    runtime_dir=get_runtime_dir(),
                    on_before_restart=lambda: QTimer.singleShot(0, self.quit_app),
                    exe_name="NodeFlowPC.exe",
                    app_bundle_name="NodeFlowPC.app",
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
            self._apply_hand_cursors(dlg)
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

        def resizeEvent(self, event: Any) -> None:  # noqa: N802
            super().resizeEvent(event)
            if hasattr(self, "settings_overlay"):
                self.settings_overlay.setGeometry(self.rect())
            if hasattr(self, "module_overlay"):
                self.module_overlay.setGeometry(self.rect())

        def keyPressEvent(self, event: Any) -> None:  # noqa: N802
            if event.key() == Qt.Key.Key_Escape:
                if hasattr(self, "settings_overlay") and self.settings_overlay.isVisible():
                    self.close_settings_overlay()
                    event.accept()
                    return
                if hasattr(self, "module_overlay") and self.module_overlay.isVisible():
                    self.close_module_overlay()
                    event.accept()
                    return
            super().keyPressEvent(event)

        def closeEvent(self, event: Any) -> None:  # noqa: N802
            if not self._force_quit and self.tray_icon is not None and self.tray_icon.isVisible():
                event.ignore()
                self.hide()
                if not self._tray_hint_shown:
                    self._tray_hint_shown = True
                    self.tray_icon.showMessage(
                        "NodeFlowPC",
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
    if not start_minimized or win.tray_icon is None:
        win.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description="NodeFlowPC (Qt 6 / PySide6)")
    parser.add_argument("--allow-multiple", action="store_true")
    parser.add_argument("--minimized", action="store_true")
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--smoke-report", type=str, default=None)
    args = parser.parse_args()

    if args.smoke_test:
        return run_lite_smoke_test(args.smoke_report)

    # Clean up leftover .old binary from a previous Windows onefile self-update
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        try:
            old_bak = Path(str(Path(sys.executable).resolve()) + ".old")
            if old_bak.exists():
                old_bak.unlink(missing_ok=True)
        except Exception:
            pass

    try:
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except Exception:
        pass

    guard = LiteSingleInstance()
    if not args.allow_multiple and not guard.acquire():
        _signal_existing_lite()
        print(
            "NodeFlowPC уже запущен — попытался показать существующее окно.\n"
            "Если окно не появилось, заверши старый процесс: pkill -f lite_main.py"
        )
        return 0
    try:
        return run_gui(start_minimized=args.minimized)
    finally:
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
