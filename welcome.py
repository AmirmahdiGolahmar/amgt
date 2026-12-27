"""The screen printed by the `amgt` command and in the first window. Text and ANSI colors only."""
import json
import os
from pathlib import Path

import commands

# Colors are the terminal's own 16, so the screen follows the theme.
CYAN, BLUE, VIOLET, MAGENTA, GRAY, BOLD = "96", "94", "95", "35", "90", "1"
# Pixels, six high. Two rows of them make one line of text, drawn with half blocks.
LOGO = [(".###.", "#...#", "#...#", "#####", "#...#", "#...#"),  # A
        ("#...#", "##.##", "#.#.#", "#...#", "#...#", "#...#"),  # M
        (".####", "#....", "#....", "#..##", "#...#", ".###."),  # G
        ("#####", "..#..", "..#..", "..#..", "..#..", "..#..")]  # T


def letter_row(pixels, row):
    return "".join(" ▀▄█"[(top == "#") + 2 * (low == "#")] for top, low in zip(pixels[2 * row], pixels[2 * row + 1]))


def config_dir():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "myterm"


def has_dropdown():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return (data / "applications" / "amgt-dropdown.desktop").exists()


def key(name):
    """The first shortcut of an action, as the user has set it."""
    try:
        overrides = json.loads((config_dir() / "config.json").read_text()).get("keys") or {}
        found = commands.shortcuts(overrides, name)
    except (OSError, ValueError, AttributeError):
        found = commands.shortcuts({}, name)
    return found[0].replace("Comma", ",") if found else "(no key)"


def joined(*names):
    """'Ctrl+Shift+E / O / W': later shortcuts show only their last key when the rest is the same."""
    keys = [key(name) for name in names]
    head = keys[0].rsplit("+", 1)[0] + "+"
    return " / ".join(keys[:1] + [k[len(head):] if k.startswith(head) else k for k in keys[1:]])


def sections():
    """(icon, title, color, [(command, arguments, what it does)])"""
    return [
        ("✦", "GET STARTED", CYAN, [
            ("amgt open", "[folder]", "a new window, here or in a folder"),
            ("amgt run", "<command>", "run a command in a new window"),
            ("amgt toggle", "", "show or hide the drop-down" + (" (also F2)" if has_dropdown() else "")),
        ]),
        ("⚡", "INSIDE AMGT", BLUE, [
            (key("palette"), "", "every action, searchable by name"),
            (key("settings"), "", "themes, font, prompt, shortcuts"),
            (key("new_tab"), "", "new tab"),
            (joined("split_right", "split_down", "close_pane"), "", "split right / down / close pane"),
            (key("find"), "", "search what was printed"),
        ]),
        ("⟳", "MAINTAIN", VIOLET, [
            ("amgt update", "[--check]", "get the newest version"),
            ("amgt uninstall", "", "remove it from the start menu"),
        ]),
    ]


def render(width=100, color=True):
    def paint(text, *codes):
        return f"\x1b[{';'.join(codes)}m{text}\x1b[0m" if color and codes and text else text

    wide = width >= 72
    lines = []  # short enough for a window of 24 lines, with the prompt under it
    taglines = ["", paint("Your terminal, painted by hand", BOLD),
                paint("Tabs, splits, a drop-down and real Persian text", GRAY)]
    for row in range(3):
        logo = "  ".join(paint(letter_row(letter, row), shade) for letter, shade in zip(LOGO, (CYAN, BLUE, VIOLET, MAGENTA)))
        lines.append("  " + logo + ("    " + taglines[row] if wide else ""))
    if not wide:
        lines.append("  " + taglines[1])
    for icon, title, shade, rows in sections():
        lines += ["", f"  {paint(icon + ' ' + title, shade, BOLD)}"]
        pad = max(len(f"{c} {a}".strip()) for _, _, _, r in sections() for c, a, _ in r) + 3
        for command, args, about in rows:
            left = f"    {paint('▸', shade)} {paint(command, BOLD)}" + (f" {paint(args, GRAY)}" if args else "")
            if width >= pad + len(about) + 7:
                gap = " " * (pad - len(f"{command} {args}".strip()))
                lines.append(left + gap + paint(about, GRAY))
            else:
                lines += [left, "        " + paint(about, GRAY)]
    lines += ["", f"  {paint('›', GRAY)} {paint('this screen', GRAY)}   {paint('amgt', CYAN)}"]
    return "\n".join(lines)


def first_time():
    """True once per user: the first window shows the screen."""
    marker = config_dir() / "welcomed"
    if marker.exists():
        return False
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    except OSError:
        return False  # better never than in every window
    return True
