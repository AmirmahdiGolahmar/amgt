"""Every action that can have a shortcut, and how key presses are named. No window code here."""
from PySide6.QtCore import Qt

# (id, label, default shortcuts). The id is what the config file stores.
ACTIONS = [
    ("palette", "Command palette", ["Ctrl+Shift+Space"]),
    ("settings", "Settings", ["Ctrl+Shift+Comma"]),
    ("copy", "Copy", ["Ctrl+Shift+C", "Ctrl+Insert"]),
    ("paste", "Paste", ["Ctrl+Shift+V", "Shift+Insert"]),
    ("select_all", "Select all", ["Ctrl+Shift+A"]),
    ("find", "Find", ["Ctrl+Shift+F"]),
    ("new_tab", "New tab", ["Ctrl+Shift+T"]),
    ("new_window", "New window", ["Ctrl+Shift+N"]),
    ("close_pane", "Close pane or tab", ["Ctrl+Shift+W"]),
    ("close_window", "Close window", ["Ctrl+Shift+Q"]),
    ("rename_tab", "Rename tab", []),
    ("next_tab", "Next tab", ["Shift+Right", "Ctrl+Tab", "Ctrl+PageDown"]),
    ("previous_tab", "Previous tab", ["Shift+Left", "Ctrl+Shift+Tab", "Ctrl+PageUp"]),
    ("move_tab_right", "Move tab right", ["Ctrl+Shift+PageDown"]),
    ("move_tab_left", "Move tab left", ["Ctrl+Shift+PageUp"]),
    ("split_right", "Split right", ["Ctrl+Shift+E"]),
    ("split_down", "Split down", ["Ctrl+Shift+O"]),
    ("pane_left", "Go to pane on the left", ["Ctrl+Shift+Left"]),
    ("pane_right", "Go to pane on the right", ["Ctrl+Shift+Right"]),
    ("pane_up", "Go to pane above", ["Ctrl+Shift+Up"]),
    ("pane_down", "Go to pane below", ["Ctrl+Shift+Down"]),
    ("previous_prompt", "Previous prompt", ["Ctrl+Shift+Z"]),
    ("next_prompt", "Next prompt", ["Ctrl+Shift+X"]),
    ("copy_output", "Copy last output", ["Ctrl+Shift+G"]),
    ("page_up", "Scroll up a page", ["Shift+PageUp"]),
    ("page_down", "Scroll down a page", ["Shift+PageDown"]),
    ("scroll_top", "Scroll to the top", ["Shift+Home"]),
    ("scroll_bottom", "Scroll to the bottom", ["Shift+End"]),
    ("zoom_in", "Zoom in", ["Ctrl+Shift+Plus"]),
    ("zoom_out", "Zoom out", ["Ctrl+Shift+Minus"]),
    ("zoom_reset", "Normal size", ["Ctrl+Shift+0"]),
    ("fullscreen", "Full screen", ["Ctrl+Shift+F11"]),
    ("themes", "Themes and transparency", ["Ctrl+Shift+P"]),
    ("edit_theme", "Edit theme", []),
    ("background", "Choose background image", []),
    ("no_background", "Remove background image", []),
    ("highlight", "Highlighting on/off", ["Ctrl+Shift+H"]),
    ("persian", "Join Persian text on/off", []),
    ("reopen", "Reopen tabs on start on/off", []),
    ("marks", "Command marks on/off (new tabs)", []),
    ("clear", "Clear scrollback", ["Ctrl+Shift+K"]),
    ("reset", "Reset terminal", []),
]
LABELS = {name: label for name, label, _ in ACTIONS}

NAMED = {Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
         Qt.Key_PageUp: "PageUp", Qt.Key_PageDown: "PageDown", Qt.Key_Home: "Home", Qt.Key_End: "End",
         Qt.Key_Insert: "Insert", Qt.Key_Delete: "Delete", Qt.Key_Backspace: "Backspace",
         Qt.Key_Return: "Enter", Qt.Key_Enter: "Enter", Qt.Key_Tab: "Tab", Qt.Key_Backtab: "Tab",
         Qt.Key_Space: "Space", Qt.Key_Escape: "Escape", Qt.Key_Plus: "Plus", Qt.Key_Equal: "Plus",
         Qt.Key_Minus: "Minus", Qt.Key_Underscore: "Minus", Qt.Key_Comma: "Comma", Qt.Key_Less: "Comma",
         Qt.Key_Period: "Period", Qt.Key_Greater: "Period",
         **{getattr(Qt, f"Key_F{n}"): f"F{n}" for n in range(1, 13)}}
SHIFTED_DIGITS = dict(zip(map(ord, ")!@#$%^&*("), "0123456789"))  # US layout
NAVIGATION = {"Left", "Right", "Up", "Down", "PageUp", "PageDown", "Home", "End", "Insert", "Delete"}


def combo(key, ctrl, shift, alt):
    """'Ctrl+Shift+T' for a key press, or None if the key has no name."""
    if key in NAMED:
        name = NAMED[key]
    elif shift and key in SHIFTED_DIGITS:
        name = SHIFTED_DIGITS[key]
    elif 0x21 <= key <= 0x7E:
        name = chr(key).upper()
    else:
        return None
    return "+".join([m for m, on in (("Ctrl", ctrl), ("Alt", alt), ("Shift", shift)) if on and m != "Shift"]
                    + (["Shift"] if shift else []) + [name])


def bindable(text):
    """Would this shortcut leave ordinary typing alone?"""
    *mods, name = text.split("+")
    return ("Ctrl" in mods or "Alt" in mods or (name[0] == "F" and name[1:].isdigit())
            or ("Shift" in mods and name in NAVIGATION))


def shortcuts(overrides, name):
    """The shortcuts of one action, after the user's changes."""
    if name in overrides:
        return overrides[name]
    return next(keys for n, _, keys in ACTIONS if n == name)


def keymap(overrides):
    """{shortcut: action id}. The user's choices win over defaults."""
    found = {}
    for name, _, keys in sorted(ACTIONS, key=lambda a: a[0] in overrides):
        for k in shortcuts(overrides, name):
            found[k] = name
    return found


def assign(overrides, name, text):
    """Give `text` to one action, taking it from any other. -> the id that lost it, or None."""
    loser = None
    for other, _, _ in ACTIONS:
        keys = shortcuts(overrides, other)
        if other != name and text in keys:
            overrides[other] = [k for k in keys if k != text]
            loser = other
    overrides[name] = [text]
    return loser


def match(words, label):
    """How well `words` fit a label: lower is better, None is no match. Letters may be skipped."""
    label, score, at = label.lower(), 0, 0
    for word in words.lower().split():
        i = label.find(word)
        if i >= 0:
            score += i
            continue
        at = -1
        for ch in word:
            at = label.find(ch, at + 1)
            if at < 0:
                return None
        score += 100 + at
    return score
