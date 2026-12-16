from __future__ import annotations

"""Pure inline SVG vector icons for NodeFlowPC (Qt 6 / PySide6, Retina-crisp monochrome UI icons)."""

import sys
from typing import Any

# Strict monochrome menu/tray icons (neutral slate on Windows; native template mask on macOS)
_MONOCHROME_KEYS: set[str] = {
    "play",
    "stop",
    "add_port",
    "add_link",
    "sync",
    "ping",
    "delete",
    "settings",
    "lock_local",
    "lock_lan",
    "info",
    "servers",
    "subs",
    "logs",
    "tag",
}

_SVG_DEFS: dict[str, str] = {
    "play": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M8 5.5v13l10.5-6.5L8 5.5z"
            fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linejoin="round"/>
    </svg>""",
    "stop": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="6" y="6" width="12" height="12" rx="2"
            fill="none" stroke="#8b949e" stroke-width="1.9"/>
    </svg>""",
    "add_port": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="8.5" fill="none" stroke="#8b949e" stroke-width="1.8"/>
      <path d="M12 8v8M8 12h8" stroke="#8b949e" stroke-width="1.8" stroke-linecap="round"/>
    </svg>""",
    "add_link": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M10 13a5 5 0 0 0 7.1.4l2.4-2.4a5 5 0 0 0-7.1-7.1l-1.3 1.3"
            fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linecap="round"/>
      <path d="M14 11a5 5 0 0 0-7.1-.4L4.5 13a5 5 0 0 0 7.1 7.1l1.3-1.3"
            fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linecap="round"/>
    </svg>""",
    "sync": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M20 11a8 8 0 0 0-13.7-5.6L4 7.7M4 4v4h4"
            fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M4 13a8 8 0 0 0 13.7 5.6L20 16.3M20 20v-4h-4"
            fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",
    "ping": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M13 3L5.5 13.5H11.5L10.5 21L18.5 10.5H12.5L13 3Z"
            fill="none" stroke="#8b949e" stroke-width="1.8" stroke-linejoin="round"/>
    </svg>""",
    "delete": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M5 7h14M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M7 7l1 12.5A1.5 1.5 0 0 0 9.5 21h5a1.5 1.5 0 0 0 1.5-1.5L17 7"
            fill="none" stroke="#8b949e" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M10 11v5.5M14 11v5.5" stroke="#8b949e" stroke-width="1.7" stroke-linecap="round"/>
    </svg>""",
    "settings": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="3" fill="none" stroke="#8b949e" stroke-width="1.8"/>
      <path d="M19.4 13.5a7.7 7.7 0 0 0 .1-1.5 7.7 7.7 0 0 0-.1-1.5l2-1.6-2-3.4-2.4.9a7.6 7.6 0 0 0-2.6-1.5L14 2.4h-4l-.4 2.5a7.6 7.6 0 0 0-2.6 1.5l-2.4-.9-2 3.4 2 1.6a7.7 7.7 0 0 0-.1 1.5c0 .5 0 1 .1 1.5l-2 1.6 2 3.4 2.4-.9a7.6 7.6 0 0 0 2.6 1.5l.4 2.5h4l.4-2.5a7.6 7.6 0 0 0 2.6-1.5l2.4.9 2-3.4-2-1.6z"
            fill="none" stroke="#8b949e" stroke-width="1.6" stroke-linejoin="round"/>
    </svg>""",
    "search": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="10.5" cy="10.5" r="6.2" fill="none" stroke="#8b949e" stroke-width="1.9"/>
      <path d="M15.3 15.3L20 20" stroke="#8b949e" stroke-width="2" stroke-linecap="round"/>
    </svg>""",
    "lock_local": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M8 10V7.5a4 4 0 0 1 8 0V10" fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linecap="round"/>
      <rect x="5" y="10" width="14" height="10" rx="2" fill="none" stroke="#8b949e" stroke-width="1.8"/>
    </svg>""",
    "lock_lan": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="8.5" fill="none" stroke="#8b949e" stroke-width="1.7"/>
      <ellipse cx="12" cy="12" rx="4" ry="8.5" fill="none" stroke="#8b949e" stroke-width="1.4"/>
      <path d="M4 9.5h16M4 14.5h16" stroke="#8b949e" stroke-width="1.4"/>
    </svg>""",
    "info": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="8.5" fill="none" stroke="#8b949e" stroke-width="1.8"/>
      <circle cx="12" cy="8.2" r="1.1" fill="#8b949e"/>
      <path d="M12 11.2v5.3" stroke="#8b949e" stroke-width="1.9" stroke-linecap="round"/>
    </svg>""",
    "servers": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="3.5" y="4.5" width="17" height="4.5" rx="1.2" fill="none" stroke="#8b949e" stroke-width="1.6"/>
      <rect x="3.5" y="10" width="17" height="4.5" rx="1.2" fill="none" stroke="#8b949e" stroke-width="1.6"/>
      <rect x="3.5" y="15.5" width="17" height="4.5" rx="1.2" fill="none" stroke="#8b949e" stroke-width="1.6"/>
    </svg>""",
    "subs": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M3.5 6.8A1.5 1.5 0 0 1 5 5.3h4.2l2 2H19a1.5 1.5 0 0 1 1.5 1.5v8.7A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5V6.8z"
            fill="none" stroke="#8b949e" stroke-width="1.7" stroke-linejoin="round"/>
    </svg>""",
    "logs": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="4.5" y="3.5" width="15" height="17" rx="2" fill="none" stroke="#8b949e" stroke-width="1.7"/>
      <path d="M8 8.5h8M8 12.2h8M8 15.8h5" stroke="#8b949e" stroke-width="1.7" stroke-linecap="round"/>
    </svg>""",
    "dot_green": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="5.5" fill="#3fb950"/>
    </svg>""",
    "dot_blue": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="5.5" fill="#58a6ff"/>
    </svg>""",
    "dot_gray": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="5.5" fill="#8b949e"/>
    </svg>""",
    "dot_red": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="5.5" fill="#f48787"/>
    </svg>""",
    "dot_orange": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="5.5" fill="#d29922"/>
    </svg>""",
    "tag": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M4 11.5V5a1 1 0 0 1 1-1h6.5l8.2 8.2a1.4 1.4 0 0 1 0 2l-5.5 5.5a1.4 1.4 0 0 1-2 0L4 11.5z"
            fill="none" stroke="#8b949e" stroke-width="1.7" stroke-linejoin="round"/>
      <circle cx="8.5" cy="8.5" r="1.2" fill="#8b949e"/>
    </svg>""",
    "theme_sun": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="4.2" fill="none" stroke="#e6edf3" stroke-width="1.8"/>
      <path d="M12 2.5v2.3M12 19.2v2.3M2.5 12h2.3M19.2 12h2.3M5.3 5.3l1.6 1.6M17.1 17.1l1.6 1.6M18.7 5.3l-1.6 1.6M6.9 17.1l-1.6 1.6"
            stroke="#e6edf3" stroke-width="1.8" stroke-linecap="round"/>
    </svg>""",
    "theme_moon": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"
            fill="#57606a" stroke="#57606a" stroke-width="1.2" stroke-linejoin="round"/>
    </svg>""",
    "update_idle": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="9.5" fill="none" stroke="#8b949e" stroke-width="1.6"/>
      <path d="M12 16V8.2M8.5 11.5L12 8l3.5 3.5"
            fill="none" stroke="#8b949e" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",
    "update_avail": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="9.5" fill="#1a2838" fill-opacity="0.35" stroke="#79b8ff" stroke-width="1.7"/>
      <path d="M12 16V8.2M8.5 11.5L12 8l3.5 3.5"
            fill="none" stroke="#79b8ff" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",
    "act_play": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M8 5.5v13l10.5-6.5L8 5.5z"
            fill="#5ea87e" fill-opacity="0.22" stroke="#5ea87e" stroke-width="1.9" stroke-linejoin="round"/>
    </svg>""",
    "act_stop": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="6.5" y="6.5" width="11" height="11" rx="2.2"
            fill="#c77a82" fill-opacity="0.22" stroke="#c77a82" stroke-width="1.9"/>
    </svg>""",
    "act_sync": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M19.5 11a7.5 7.5 0 0 0-12.8-5.3L4.5 7.9M4.5 4.2v3.8h3.8"
            fill="none" stroke="#8b949e" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M4.5 13a7.5 7.5 0 0 0 12.8 5.3l2.2-2.2M19.5 19.8V16h-3.8"
            fill="none" stroke="#8b949e" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",
    "act_ping_t": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="9.2" fill="none" stroke="#8b949e" stroke-width="1.7"/>
      <path d="M8.5 8.5h7M12 8.5v7.5"
            fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linecap="round"/>
    </svg>""",
    "log_pause": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M9 6.5v11M15 6.5v11" fill="none" stroke="#8b949e" stroke-width="2.2" stroke-linecap="round"/>
    </svg>""",
    "log_resume": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M8.5 6v12l9.5-6-9.5-6z" fill="none" stroke="#8b949e" stroke-width="1.9" stroke-linejoin="round"/>
    </svg>""",
    "log_copy": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="8.5" y="8.5" width="11" height="11" rx="2" fill="none" stroke="#8b949e" stroke-width="1.8"/>
      <path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"
            fill="none" stroke="#8b949e" stroke-width="1.8" stroke-linecap="round"/>
    </svg>""",
}


def build_qt_icons() -> dict[str, Any]:
    """Build Retina-crisp QIcon dictionary from inline SVG definitions."""
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer

    is_mac = sys.platform == "darwin"
    icons: dict[str, Any] = {}
    for name, svg_str in _SVG_DEFS.items():
        renderer = QSvgRenderer(QByteArray(svg_str.encode("utf-8")))
        icon = QIcon()
        for px in (16, 20, 24, 32, 48):
            pm = QPixmap(px, px)
            pm.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pm)
            renderer.render(painter)
            painter.end()
            icon.addPixmap(pm)
        if is_mac and name in _MONOCHROME_KEYS:
            icon.setIsMask(True)
        icons[name] = icon
    return icons
