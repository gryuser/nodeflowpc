from __future__ import annotations

"""Pure inline SVG vector icons for NodeFlowPC Lite (Qt 6 / PySide6, Retina-crisp)."""

from typing import Any

_SVG_DEFS: dict[str, str] = {
    "play": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M7 5.2v13.6c0 .9 1 1.5 1.8 1l10.6-6.8c.7-.4.7-1.5 0-2L8.8 4.2C8 3.7 7 4.3 7 5.2z"
            fill="#2da44e" stroke="#1a7f37" stroke-width="1.2" stroke-linejoin="round"/>
    </svg>""",
    "stop": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="5" y="5" width="14" height="14" rx="2.2"
            fill="#e67e22" stroke="#b95800" stroke-width="1.2"/>
    </svg>""",
    "add_port": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="9.5" fill="#0078d7" stroke="#005a9e" stroke-width="1.2"/>
      <path d="M12 7v10M7 12h10" stroke="#ffffff" stroke-width="2.4" stroke-linecap="round"/>
    </svg>""",
    "add_link": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M10 13a5 5 0 0 0 7.1.4l2.4-2.4a5 5 0 0 0-7.1-7.1l-1.3 1.3"
            fill="none" stroke="#0078d7" stroke-width="2.3" stroke-linecap="round"/>
      <path d="M14 11a5 5 0 0 0-7.1-.4L4.5 13a5 5 0 0 0 7.1 7.1l1.3-1.3"
            fill="none" stroke="#005a9e" stroke-width="2.3" stroke-linecap="round"/>
    </svg>""",
    "sync": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M20 11a8 8 0 0 0-13.7-5.6L4 7.7M4 4v4h4"
            fill="none" stroke="#0d9488" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M4 13a8 8 0 0 0 13.7 5.6L20 16.3M20 20v-4h-4"
            fill="none" stroke="#0f766e" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",
    "ping": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M13 2L4.5 13.5H11L10 22L19.5 10.5H13L13 2Z"
            fill="#f5b814" stroke="#b8860b" stroke-width="1.2" stroke-linejoin="round"/>
    </svg>""",
    "delete": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M5 7h14M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M7 7l1 13a1.5 1.5 0 0 0 1.5 1.4h5A1.5 1.5 0 0 0 16 20l1-13"
            fill="#ef4444" stroke="#b91c1c" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M10 11v6M14 11v6" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round"/>
    </svg>""",
    "settings": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M12 8.8A3.2 3.2 0 1 0 12 15.2A3.2 3.2 0 1 0 12 8.8Z" fill="none"/>
      <path d="M19.4 13.5a7.7 7.7 0 0 0 .1-1.5 7.7 7.7 0 0 0-.1-1.5l2-1.6-2-3.4-2.4.9a7.6 7.6 0 0 0-2.6-1.5L14 2.4h-4l-.4 2.5a7.6 7.6 0 0 0-2.6 1.5l-2.4-.9-2 3.4 2 1.6a7.7 7.7 0 0 0-.1 1.5c0 .5 0 1 .1 1.5l-2 1.6 2 3.4 2.4-.9a7.6 7.6 0 0 0 2.6 1.5l.4 2.5h4l.4-2.5a7.6 7.6 0 0 0 2.6-1.5l2.4.9 2-3.4-2-1.6zM12 15.3a3.3 3.3 0 1 1 0-6.6 3.3 3.3 0 0 1 0 6.6z"
            fill="#3b82f6" stroke="#1d4ed8" stroke-width="1"/>
    </svg>""",
    "search": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="#0078d7" stroke-width="2.2"/>
      <path d="M15.5 15.5L20.5 20.5" stroke="#005a9e" stroke-width="2.4" stroke-linecap="round"/>
    </svg>""",
    "lock_local": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M8 10V7.5a4 4 0 0 1 8 0V10" fill="none" stroke="#b45309" stroke-width="2.2" stroke-linecap="round"/>
      <rect x="5" y="10" width="14" height="10.5" rx="2" fill="#f59e0b" stroke="#b45309" stroke-width="1.2"/>
      <circle cx="12" cy="15" r="1.4" fill="#ffffff"/>
    </svg>""",
    "lock_lan": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="9" fill="#22c55e" stroke="#15803d" stroke-width="1.2"/>
      <ellipse cx="12" cy="12" rx="4.2" ry="9" fill="none" stroke="#ffffff" stroke-width="1.4"/>
      <path d="M3.5 9h17M3.5 15h17" stroke="#ffffff" stroke-width="1.4"/>
    </svg>""",
    "info": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="9.5" fill="#0078d7" stroke="#005a9e" stroke-width="1.1"/>
      <circle cx="12" cy="7.8" r="1.3" fill="#ffffff"/>
      <path d="M12 11v6" stroke="#ffffff" stroke-width="2.3" stroke-linecap="round"/>
    </svg>""",
    "servers": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="3" y="4" width="18" height="4.5" rx="1.2" fill="#3b82f6" stroke="#1d4ed8" stroke-width="1"/>
      <rect x="3" y="10" width="18" height="4.5" rx="1.2" fill="#3b82f6" stroke="#1d4ed8" stroke-width="1"/>
      <rect x="3" y="16" width="18" height="4.5" rx="1.2" fill="#3b82f6" stroke="#1d4ed8" stroke-width="1"/>
      <circle cx="6.2" cy="6.25" r="1" fill="#86efac"/>
      <circle cx="6.2" cy="12.25" r="1" fill="#86efac"/>
      <circle cx="6.2" cy="18.25" r="1" fill="#86efac"/>
    </svg>""",
    "subs": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5v-11z"
            fill="#14b8a6" stroke="#0f766e" stroke-width="1.2" stroke-linejoin="round"/>
    </svg>""",
    "logs": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <rect x="4" y="3" width="16" height="18" rx="2" fill="#ffffff" stroke="#64748b" stroke-width="1.4"/>
      <path d="M8 8h8M8 12h8M8 16h5" stroke="#2563eb" stroke-width="1.8" stroke-linecap="round"/>
    </svg>""",
    "dot_green": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="6.5" fill="#22c55e" stroke="#15803d" stroke-width="1.2"/>
    </svg>""",
    "dot_blue": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="6.5" fill="#0078d7" stroke="#005a9e" stroke-width="1.2"/>
    </svg>""",
    "dot_gray": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="6.5" fill="#9ca3af" stroke="#6b7280" stroke-width="1.2"/>
    </svg>""",
    "dot_red": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="6.5" fill="#ef4444" stroke="#b91c1c" stroke-width="1.2"/>
    </svg>""",
    "dot_orange": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="6.5" fill="#f59e0b" stroke="#b45309" stroke-width="1.2"/>
    </svg>""",
    "tag": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
      <path d="M3.5 11.5V4.5a1 1 0 0 1 1-1h7l8.5 8.5a1.4 1.4 0 0 1 0 2l-6 6a1.4 1.4 0 0 1-2 0L3.5 11.5z"
            fill="#0284c7" stroke="#0369a1" stroke-width="1.2" stroke-linejoin="round"/>
      <circle cx="8" cy="8" r="1.5" fill="#ffffff"/>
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
}


def build_qt_icons() -> dict[str, Any]:
    """Build Retina-crisp QIcon dictionary from inline SVG definitions."""
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer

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
        icons[name] = icon
    return icons
