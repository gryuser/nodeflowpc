from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import sys
import threading
import urllib.request
from pathlib import Path

from app.monitor import PortRouterController
from app.paths import get_app_home_dir, get_runtime_dir, get_singbox_bin, get_ui_dir
from app.server import LocalAPIServer
from app.singbox import SingBoxManager
from app.state import StateStore
from app.version import APP_NAME, APP_TITLE, APP_VERSION

MUTEX_PREFIX = "Local\\NodeFlowPCSingleInstanceMutex"
SHOW_EVENT_PREFIX = "Local\\NodeFlowPCShowWindowEvent"
ERROR_ALREADY_EXISTS = 183


def get_instance_ipc_names(app_home: Path | None = None) -> tuple[str, str]:
    """Derive per-folder Windows mutex & show-event names so portable copies in different folders can run side by side."""
    home = (app_home or get_app_home_dir()).resolve()
    norm = os.path.normcase(str(home))
    digest = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]
    return f"{MUTEX_PREFIX}_{digest}", f"{SHOW_EVENT_PREFIX}_{digest}"


class SingleInstanceGuard:
    def __init__(self, app_home: Path | None = None) -> None:
        self._app_home = app_home
        self._mutex = None
        self._event = None
        self._lock_fp = None

    def acquire_or_signal_existing(self) -> bool:
        if sys.platform != "win32":
            try:
                import fcntl
                lock_path = get_runtime_dir() / "nodeflowpc.lock"
                fp = open(lock_path, "a+", encoding="utf-8")
                try:
                    fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    self._lock_fp = fp
                    return True
                except OSError:
                    fp.close()
                    if sys.platform == "darwin":
                        try:
                            import AppKit  # type: ignore[import-not-found]
                            apps = AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.nodeflowpc.app")
                            for app in apps:
                                if app.processIdentifier() != os.getpid():
                                    app.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
                        except Exception:
                            pass
                    return False
            except Exception:
                return True
        mutex_name, show_event_name = get_instance_ipc_names(self._app_home)
        kernel32 = ctypes.windll.kernel32
        self._mutex = kernel32.CreateMutexW(None, False, mutex_name)
        last_err = kernel32.GetLastError()
        if last_err == ERROR_ALREADY_EXISTS:
            # Signal running instance from the same folder to show its window
            ev = kernel32.OpenEventW(0x0002, False, show_event_name)  # EVENT_MODIFY_STATE
            if ev:
                kernel32.SetEvent(ev)
                kernel32.CloseHandle(ev)
            return False
        self._event = kernel32.CreateEventW(None, False, False, show_event_name)
        return True

    def watch_show_event(self, on_show: callable, stop_event: threading.Event) -> None:  # type: ignore[valid-type]
        if sys.platform != "win32" or not self._event:
            return
        kernel32 = ctypes.windll.kernel32

        def _loop() -> None:
            while not stop_event.is_set():
                res = kernel32.WaitForSingleObject(self._event, 500)
                if res == 0:  # WAIT_OBJECT_0
                    try:
                        on_show()
                    except Exception:
                        pass

        threading.Thread(target=_loop, daemon=True).start()

    def release(self) -> None:
        if sys.platform != "win32":
            if self._lock_fp is not None:
                try:
                    import fcntl
                    fcntl.flock(self._lock_fp.fileno(), fcntl.LOCK_UN)
                except Exception:
                    pass
                try:
                    self._lock_fp.close()
                except Exception:
                    pass
                self._lock_fp = None
            return
        kernel32 = ctypes.windll.kernel32
        if self._event:
            kernel32.CloseHandle(self._event)
            self._event = None
        if self._mutex:
            kernel32.CloseHandle(self._mutex)
            self._mutex = None


def run_smoke_test(report_file: str | None = None) -> int:
    """Headless self-test for both dev Python and frozen PyInstaller PortRouter.exe."""
    store = StateStore()
    engine = SingBoxManager()
    controller = PortRouterController(store, engine)
    api = LocalAPIServer(controller)
    port = api.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/state",
            headers={"X-Api-Token": api.api_token},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            state_json = json.loads(resp.read().decode("utf-8"))

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/vendor/vue.global.prod.js", timeout=5) as resp:
            vue_bytes = resp.read()

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/nodeflow.png", timeout=5) as resp:
            icon_bytes = resp.read()

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/i18n.js", timeout=5) as resp:
            i18n_bytes = resp.read()

        app_info = state_json["data"].get("app_info") or {}
        result = {
            "ok": (
                bool(state_json.get("ok"))
                and APP_NAME in html
                and len(vue_bytes) > 80000
                and len(icon_bytes) > 1000
                and len(i18n_bytes) > 2000
            ),
            "app_name": app_info.get("name", APP_NAME),
            "version": app_info.get("version", APP_VERSION),
            "repo": app_info.get("repo"),
            "api_port": port,
            "ports_count": len(state_json["data"].get("ports", [])),
            "ports": [
                {"port": s["port"], "enabled": s["enabled"], "profile": s.get("profile_name")}
                for s in state_json["data"].get("ports", [])
            ],
            "profiles_count": len(state_json["data"]["profiles"]),
            "subscriptions_count": len(state_json["data"]["subscriptions"]),
            "singbox_exists": get_singbox_bin().exists(),
            "ui_dir_exists": get_ui_dir().exists(),
            "vue_size": len(vue_bytes),
            "icon_size": len(icon_bytes),
            "i18n_size": len(i18n_bytes),
            "frozen": bool(getattr(sys, "frozen", False)),
        }
        out_str = json.dumps(result, ensure_ascii=False, indent=2)
        if report_file:
            Path(report_file).write_text(out_str, encoding="utf-8")
        else:
            print(out_str)
        return 0 if result["ok"] else 1
    finally:
        api.stop()
        engine.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("--minimized", action="store_true", help="Запустить свёрнутым в системный трей")
    parser.add_argument("--allow-multiple", action="store_true", help="Разрешить запуск второго окна из той же папки")
    parser.add_argument("--smoke-test", action="store_true", help="Запустить быстрый smoke-test API и ресурсов")
    parser.add_argument("--smoke-report", type=str, default=None, help="Путь для сохранения JSON-отчёта smoke-test")
    args = parser.parse_args()

    if args.smoke_test:
        return run_smoke_test(args.smoke_report)

    try:
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except Exception:
        pass

    guard = SingleInstanceGuard()
    if not args.allow_multiple and not guard.acquire_or_signal_existing():
        return 0

    import webview
    from app.tray import TrayManager

    quitting = threading.Event()
    tray_ref: list[TrayManager] = []
    window_ref: list[webview.Window] = []

    def on_any_change() -> None:
        if tray_ref:
            tray_ref[0].refresh()

    store = StateStore()
    engine = SingBoxManager(on_status_change=on_any_change)
    controller = PortRouterController(store, engine, on_change=on_any_change)
    api = LocalAPIServer(controller)
    api.start()

    # Auto-start sing-box if enabled profiles exist
    controller.auto_start_if_enabled()
    controller.start_background_tasks()

    def show_window() -> None:
        if window_ref:
            try:
                window_ref[0].show()
                window_ref[0].restore()
                if sys.platform == "darwin":
                    try:
                        from PyObjCTools import AppHelper  # type: ignore[import-not-found]
                        import AppKit  # type: ignore[import-not-found]
                        AppHelper.callAfter(
                            lambda: AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
                        )
                    except Exception:
                        pass
            except Exception:
                pass

    def shutdown_app(force_exit: bool = False) -> None:
        if quitting.is_set():
            if force_exit:
                threading.Timer(0.6, lambda: os._exit(0)).start()
            return
        quitting.set()
        controller.stop_background_tasks()
        try:
            engine.stop()
        except Exception:
            pass
        if force_exit:
            # Guarantee PID terminates promptly even if WebView2/tray threads linger during self-update
            threading.Timer(0.6, lambda: os._exit(0)).start()
        if tray_ref:
            try:
                tray_ref[0].stop()
            except Exception:
                pass
        try:
            api.stop()
        except Exception:
            pass
        if window_ref:
            try:
                window_ref[0].destroy()
            except Exception:
                pass
        guard.release()

    api.on_shutdown = lambda: shutdown_app(force_exit=True)

    tray = TrayManager(controller, on_open_window=show_window, on_quit=shutdown_app)
    tray_ref.append(tray)
    if sys.platform != "darwin":
        tray.start()

    window = webview.create_window(
        title=APP_TITLE,
        url=api.base_url + "/",
        width=1180,
        height=820,
        min_size=(860, 620),
        background_color="#05050c",
        hidden=args.minimized,
    )
    window_ref.append(window)

    def on_closing() -> bool:
        if quitting.is_set():
            return True
        try:
            window.hide()
        except Exception:
            pass
        return False

    window.events.closing += on_closing
    guard.watch_show_event(show_window, quitting)

    mac_menu_refs: list[object] = []

    def _install_macos_app_menu() -> None:
        if sys.platform != "darwin":
            return
        try:
            import AppKit  # type: ignore[import-not-found]
            import Foundation  # type: ignore[import-not-found]
            from PyObjCTools import AppHelper  # type: ignore[import-not-found]

            def _do_install() -> None:
                try:
                    ns_app = AppKit.NSApplication.sharedApplication()
                    main_menu = ns_app.mainMenu()
                    if main_menu is None or main_menu.numberOfItems() == 0:
                        return
                    app_menu = main_menu.itemAtIndex_(0).submenu()
                    if app_menu is None:
                        return

                    lang = str(store.get_settings().get("language") or "ru")
                    title_map = {
                        "ru": "Проверить обновления…",
                        "zh-CN": "检查更新…",
                        "zh-TW": "檢查更新…",
                        "fa": "بررسی به‌روزرسانی…",
                    }
                    item_title = title_map.get(lang, "Check for Updates…")

                    # Avoid duplicate insertion if called again
                    for i in range(app_menu.numberOfItems()):
                        existing = app_menu.itemAtIndex_(i)
                        if existing is not None and str(existing.action() or "") == "checkForUpdates:":
                            existing.setTitle_(item_title)
                            return

                    class _NFMacMenuTarget(Foundation.NSObject):
                        def checkForUpdates_(self, _sender: object) -> None:
                            show_window()
                            if window_ref:
                                def _trigger_js() -> None:
                                    try:
                                        window_ref[0].evaluate_js(
                                            "window.__nfOpenUpdates && window.__nfOpenUpdates()"
                                        )
                                    except Exception:
                                        pass
                                threading.Thread(target=_trigger_js, daemon=True).start()

                    target = _NFMacMenuTarget.alloc().init()
                    mac_menu_refs.append(target)

                    upd_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                        item_title, "checkForUpdates:", ""
                    )
                    upd_item.setTarget_(target)
                    insert_idx = 1 if app_menu.numberOfItems() >= 1 else 0
                    app_menu.insertItem_atIndex_(upd_item, insert_idx)
                    mac_menu_refs.append(upd_item)
                except Exception:
                    pass

            AppHelper.callAfter(_do_install)
        except Exception:
            pass

    def _on_webview_ready() -> None:
        if sys.platform == "darwin":
            _install_macos_app_menu()
            tray.start()

    try:
        webview.start(_on_webview_ready if sys.platform == "darwin" else None, debug=False)
    finally:
        shutdown_app()
        guard.release()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
