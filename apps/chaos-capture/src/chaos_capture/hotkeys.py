from __future__ import annotations

_HOTKEY_ALIASES = {
    "control": "ctrl",
    "ctl": "ctrl",
    "cmd": "command",
    "win": "windows",
}

_SPECIAL_KEYS = {
    "backspace",
    "caps_lock",
    "delete",
    "down",
    "end",
    "enter",
    "esc",
    "home",
    "insert",
    "left",
    "num_lock",
    "page_down",
    "page_up",
    "pagedown",
    "pageup",
    "pgdn",
    "pgup",
    "print_screen",
    "right",
    "scroll_lock",
    "space",
    "tab",
    "up",
}


def normalize_hotkey(value: str | None, default: str) -> str:
    raw = (value or "").strip().lower()
    if not raw:
        return default

    parts: list[str] = []
    for token in raw.split("+"):
        token = token.strip()
        if not token:
            continue

        if "_" in token and token not in _SPECIAL_KEYS:
            parts.extend(part for part in token.split("_") if part)
            continue

        parts.append(token)

    normalized = [_HOTKEY_ALIASES.get(part, part) for part in parts if part]
    return "+".join(normalized) or default
