from __future__ import annotations

import threading
from typing import Callable

from PIL import Image, ImageDraw
import pystray

from .monitor import PortRouterController
from .paths import get_ui_dir
from .state import strip_flag_prefix
from .version import APP_NAME, APP_TITLE


def make_tray_icon(state: str = "stopped") -> Image.Image:
    """Generate crisp 64x64 dynamic tray icon using NodeFlow artwork + status indicator dot."""
    size = 64
    if state == "ok":
        dot_col = (57, 255, 20, 255)      # acid neon green
    elif state == "degraded":
        dot_col = (255, 230, 0, 255)      # neon yellow/amber
    else:
        dot_col = (100, 116, 139, 255)    # slate gray

    logo_path = get_ui_dir() / "nodeflow.png"
    if logo_path.exists():
        try:
            img = Image.open(logo_path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
            draw = ImageDraw.Draw(img)
            # Small high-contrast status dot at bottom-right corner
            draw.ellipse((42, 42, 62, 62), fill=(8, 10, 22, 255))
            draw.ellipse((45, 45, 59, 59), fill=dot_col)
            return img
        except Exception:
            pass

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((2, 2, size - 3, size - 3), fill=(10, 12, 26, 255), outline=(0, 245, 255, 210), width=3)
    cx, cy = 32, 32
    nodes = [(18, 22), (46, 22), (32, 47)]
    for nx, ny in nodes:
        draw.line((cx, cy, nx, ny), fill=dot_col, width=4)
    draw.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=dot_col)
    for nx, ny in nodes:
        draw.ellipse((nx - 5, ny - 5, nx + 5, ny + 5), fill=dot_col, outline=(10, 12, 26, 255), width=1)
    return img


class TrayManager:
    def __init__(
        self,
        controller: PortRouterController,
        on_open_window: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self.controller = controller
        self.on_open_window = on_open_window
        self.on_quit = on_quit
        self._icons = {
            "ok": make_tray_icon("ok"),
            "degraded": make_tray_icon("degraded"),
            "stopped": make_tray_icon("stopped"),
        }
        self._tray: pystray.Icon | None = None
        self._thread: threading.Thread | None = None

    def _make_switch_handler(self, slot_id: str, profile_id: str) -> Callable[..., None]:
        def _handler(icon: pystray.Icon, item: pystray.MenuItem) -> None:  # noqa: ARG002
            def _work() -> None:
                try:
                    self.controller.store.update_port(slot_id, profile_id=profile_id, enabled=True)
                    if self.controller.engine.is_running():
                        self.controller.restart_engine_if_running()
                except Exception:
                    pass
                self.refresh()

            threading.Thread(target=_work, daemon=True).start()

        return _handler

    def _make_clear_slot_handler(self, slot_id: str) -> Callable[..., None]:
        def _handler(icon: pystray.Icon, item: pystray.MenuItem) -> None:  # noqa: ARG002
            def _work() -> None:
                try:
                    self.controller.store.update_port(slot_id, profile_id=None, enabled=False)
                    if self.controller.engine.is_running():
                        self.controller.restart_engine_if_running()
                except Exception:
                    pass
                self.refresh()

            threading.Thread(target=_work, daemon=True).start()

        return _handler

    def _make_toggle_slot_handler(self, slot_id: str, want_enabled: bool) -> Callable[..., None]:
        def _handler(icon: pystray.Icon, item: pystray.MenuItem) -> None:  # noqa: ARG002
            def _work() -> None:
                try:
                    self.controller.store.update_port(slot_id, enabled=want_enabled)
                    if self.controller.engine.is_running():
                        self.controller.restart_engine_if_running()
                except Exception:
                    pass
                self.refresh()

            threading.Thread(target=_work, daemon=True).start()

        return _handler

    def _build_menu(self) -> pystray.Menu:
        st = self.controller.engine.status()
        running = bool(st.get("running"))
        ports = self.controller.store.get_ports()
        profiles = self.controller.store.get_profiles()
        profs_by_id = {p["id"]: p for p in profiles}

        items: list[pystray.MenuItem] = [
            pystray.MenuItem(f"Открыть {APP_NAME}", self._handle_open, default=True),
            pystray.Menu.SEPARATOR,
        ]

        if ports:
            for slot in ports[:12]:
                chk = slot.get("last_check")
                if not running or not slot.get("enabled"):
                    dot = "⚪"
                elif isinstance(chk, dict) and chk.get("ok") is True:
                    dot = "🟢"
                elif isinstance(chk, dict) and chk.get("ok") is False:
                    dot = "🔴"
                else:
                    dot = "🔵"

                cur_pid = slot.get("profile_id")
                cur_prof = profs_by_id.get(cur_pid) if cur_pid else None
                srv_title = strip_flag_prefix(cur_prof["name"]) if cur_prof else "пусто"
                slot_title = f"{dot} {slot['port']} · {srv_title}"

                sub_items: list[pystray.MenuItem] = [
                    pystray.MenuItem(
                        ("✓ " if not cur_pid else "   ") + "⭕ Пусто (отключить)",
                        self._make_clear_slot_handler(slot["id"]),
                    ),
                    pystray.Menu.SEPARATOR,
                ]
                for prof in profiles[:20]:
                    p_label = strip_flag_prefix(prof["name"])
                    prefix = "✓ " if prof["id"] == cur_pid else "   "
                    sub_items.append(
                        pystray.MenuItem(
                            f"{prefix}{p_label}",
                            self._make_switch_handler(slot["id"], prof["id"]),
                        )
                    )
                if len(sub_items) > 2:
                    sub_items.append(pystray.Menu.SEPARATOR)
                sub_items.append(
                    pystray.MenuItem(
                        "⏸ Выключить порт" if slot.get("enabled") else "▶ Включить порт",
                        self._make_toggle_slot_handler(slot["id"], not slot.get("enabled")),
                        enabled=bool(cur_pid),
                    )
                )
                items.append(pystray.MenuItem(slot_title, pystray.Menu(*sub_items)))
        else:
            items.append(pystray.MenuItem("Нет настроенных портов", self._handle_open, enabled=False))

        items.extend(
            [
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "⏹ Остановить все" if running else "▶ Запустить все",
                    self._handle_toggle_engine,
                ),
                pystray.MenuItem("🔄 Синхронизировать подписки", self._handle_sync),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Выход", self._handle_quit),
            ]
        )
        return pystray.Menu(*items)

    def _handle_open(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:  # noqa: ARG002
        self.on_open_window()

    def _handle_toggle_engine(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:  # noqa: ARG002
        def _work() -> None:
            try:
                if self.controller.engine.is_running():
                    self.controller.stop_engine()
                else:
                    self.controller.start_engine()
            except Exception:
                pass
            self.refresh()

        threading.Thread(target=_work, daemon=True).start()

    def _handle_sync(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:  # noqa: ARG002
        def _work() -> None:
            try:
                self.controller.sync_subscriptions()
            except Exception:
                pass
            self.refresh()

        threading.Thread(target=_work, daemon=True).start()

    def _handle_quit(self, icon: pystray.Icon, item: pystray.MenuItem) -> None:  # noqa: ARG002
        self.on_quit()

    def start(self) -> None:
        health = self.controller.get_tray_health_state()
        self._tray = pystray.Icon(
            APP_NAME,
            icon=self._icons.get(health, self._icons["stopped"]),
            title=self._build_tooltip(),
            menu=self._build_menu(),
        )
        self._thread = threading.Thread(target=self._tray.run, daemon=True)
        self._thread.start()

    def _build_tooltip(self) -> str:
        st = self.controller.engine.status()
        if st.get("running"):
            ports = st.get("active_ports") or []
            return f"{APP_TITLE} · активно портов: {len(ports)} ({', '.join(str(p) for p in ports[:4])})"
        return f"{APP_TITLE} · остановлен"

    def refresh(self) -> None:
        if not self._tray:
            return
        try:
            health = self.controller.get_tray_health_state()
            self._tray.icon = self._icons.get(health, self._icons["stopped"])
            self._tray.title = self._build_tooltip()
            self._tray.menu = self._build_menu()
            self._tray.update_menu()
        except Exception:
            pass

    def stop(self) -> None:
        if self._tray:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
