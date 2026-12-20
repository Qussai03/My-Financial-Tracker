"""Colour themes for the browser app, and remembering which one was picked.

Each theme has a light and a dark version; the browser picks between them. The
choice is kept in ``settings.json`` next to the app, so it survives a restart.
"""

from __future__ import annotations

import json
from pathlib import Path

from streamlit import config

SETTINGS_FILE = "settings.json"
DEFAULT_THEME = "Clay"

# Streamlit's theme options, in the order the colours are listed below.
_OPTIONS = (
    "backgroundColor",  # the page
    "secondaryBackgroundColor",  # cards and input boxes
    "textColor",
    "borderColor",
    "primaryColor",  # the accent: bars, selected buttons, active tab
    "sidebar.backgroundColor",
    "sidebar.secondaryBackgroundColor",
    "sidebar.textColor",
    "sidebar.borderColor",
)

THEMES = {
    "Ocean": {
        "light": (
            "#f3f6fa", "#ffffff", "#13233a", "#dce4ee", "#1d63d8",
            "#10233f", "#1b3356", "#e6edf7", "#2a4570",
        ),
        "dark": (
            "#0b1422", "#13203a", "#e4ecf8", "#233556", "#5b9bf8",
            "#0f1a2e", "#0b1422", "#e4ecf8", "#233556",
        ),
    },
    "Violet": {
        "light": (
            "#f7f5fc", "#ffffff", "#231d35", "#e6e0f2", "#6d3fd6",
            "#ffffff", "#f7f5fc", "#231d35", "#e6e0f2",
        ),
        "dark": (
            "#13101c", "#1d1829", "#ece8f6", "#332b47", "#a78bfa",
            "#1d1829", "#13101c", "#ece8f6", "#332b47",
        ),
    },
    "Forest": {
        "light": (
            "#f3f5ee", "#fdfefb", "#1f2a20", "#dde3d4", "#33703f",
            "#e7ecdf", "#fdfefb", "#1f2a20", "#d0d9c5",
        ),
        "dark": (
            "#0f1510", "#18211a", "#e4ebe2", "#2b382d", "#6fbf7f",
            "#18211a", "#0f1510", "#e4ebe2", "#2b382d",
        ),
    },
    "Clay": {
        "light": (
            "#faf5ee", "#fffdf9", "#33251c", "#ebdfd0", "#b84a26",
            "#f3eadd", "#fffdf9", "#33251c", "#e2d3bf",
        ),
        "dark": (
            "#17120e", "#221b15", "#f3e9df", "#3a2f26", "#e8835a",
            "#221b15", "#17120e", "#f3e9df", "#3a2f26",
        ),
    },
    "Graphite": {
        "light": (
            "#f6f6f6", "#ffffff", "#18181b", "#e2e2e4", "#27272a",
            "#ffffff", "#f6f6f6", "#18181b", "#e2e2e4",
        ),
        "dark": (
            "#0a0a0b", "#161618", "#f2f2f3", "#2a2a2d", "#e4e4e7",
            "#161618", "#0a0a0b", "#f2f2f3", "#2a2a2d",
        ),
    },
    "Teal": {
        "light": (
            "#f5f7f8", "#ffffff", "#1c2529", "#e1e6e8", "#0f766e",
            "#ffffff", "#f5f7f8", "#1c2529", "#e1e6e8",
        ),
        "dark": (
            "#12181b", "#1b2327", "#e6ecee", "#2c373c", "#2a9d8f",
            "#1b2327", "#12181b", "#e6ecee", "#2c373c",
        ),
    },
}


def saved_theme() -> str:
    """The remembered theme, or the default if there isn't a usable one."""
    try:
        name = json.loads(Path(SETTINGS_FILE).read_text()).get("theme")
    except (OSError, ValueError, AttributeError):
        return DEFAULT_THEME
    return name if name in THEMES else DEFAULT_THEME


def save_theme(name: str) -> None:
    Path(SETTINGS_FILE).write_text(json.dumps({"theme": name}, indent=2) + "\n")


def apply_theme(name: str) -> bool:
    """Put a theme's colours into Streamlit's settings. True if anything changed.

    The page is sent its colours just before the script runs, so a change shows
    on the next run: call ``st.rerun()`` when this returns True. Streamlit's public
    ``st.set_option`` refuses theme options, hence its internal ``config`` module.
    """
    changed = False
    for mode, colors in THEMES[name].items():
        for option, color in zip(_OPTIONS, colors):
            key = f"theme.{mode}.{option}"
            if config.get_option(key) != color:
                config.set_option(key, color)
                changed = True
    return changed
