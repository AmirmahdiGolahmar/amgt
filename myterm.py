#!/usr/bin/env python3
"""amgt (myterm): a small terminal emulator. PTY + pyte (VT parser) + a hand-painted Qt UI."""
import argparse
import codecs
import ctypes
import fcntl
import json
import math
import os
import pty
import random
import re
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import termios
import time
from collections import deque
from functools import lru_cache
from pathlib import Path


def socket_path():
    """Where a running drop-down terminal listens for "show or hide yourself"."""
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/amgt-{os.getuid()}", "amgt-dropdown.sock")


def toggle_running():
    """True if a drop-down was running and has been told to show or hide."""
    with socket.socket(socket.AF_UNIX) as s:
        try:
            s.connect(socket_path())
            return True
        except OSError:
            return False


# This runs on every press of the hotkey, so answer before the slow imports below.
if __name__ == "__main__" and sys.argv[1:] == ["--toggle"] and toggle_running():
    sys.exit(0)

import pyte
from PySide6.QtCore import (QPoint, QPointF, QRect, QRectF, QSocketNotifier, Qt, QTimer, QUrl,
                            Signal)
from PySide6.QtDBus import QDBusInterface
from PySide6.QtGui import (QColor, QCursor, QDesktopServices, QFont, QFontMetricsF, QGuiApplication, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient, QRegion)
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QMenu, QStackedWidget, QVBoxLayout, QWidget

import blocks
import commands
import mac
import prompts
import rtl
import style
import themes
import welcome
from editor import ThemeEditor
from effects import EFFECTS, FRAME_MS, Particles, kind_for
from panels import Palette
from settings_window import CURSORS, SCROLLBACK, SettingsWindow
from splits import Tab, load_session
from style import alpha, label_font, ui_font
from themes import NAMES, THEMES

# Themes used to have other names; saved settings may still use them.
OLD_THEME_NAMES = {"shab": "midnight", "kashi": "tilework", "anar": "pomegranate", "daftar": "notebook",
                   "kahroba": "amber"}

APP = "amgt"  # the name people see; the config folder keeps its old name
ICON = Path(__file__).resolve().parent / "assets" / "amgt.svg"
RTL_FONTS = ["DejaVu Sans Mono", "Vazirmatn", "Noto Sans Arabic"]  # have the joined forms
PAD = 14
# Block characters are painted as shapes, so that they join without gaps: (left, top, right, bottom) of a cell.
BLOCKS = {"█": (0, 0, 1, 1), "▀": (0, 0, 1, .5), "▐": (.5, 0, 1, 1),
          **{chr(0x2580 + n): (0, 1 - n / 8, 1, 1) for n in range(1, 8)},  # ▁ to ▇, from the bottom
          **{chr(0x2590 - n): (0, 0, n / 8, 1) for n in range(1, 8)}}  # ▉ to ▏, from the left
GUTTER = 12  # strip left of the text for command marks
# Characters that take no column and that pyte would otherwise stop at, losing the rest of the output.
ZERO_WIDTH_RE = re.compile("[\u200b-\u200f\u2060-\u2064\ufeff]")
MIN_OPACITY = 0.2  # any lower and the window is hard to find
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "myterm" / "config.json"

# ---------- Automatic highlighting: (pattern, color name, underline). First match wins. ----------
RULES = [
    (r"https?://[^\s'\"<>)\]]+", "blue", True),
    (r"\"[^\"]*\"|(?<!\w)'[^']*'", "green", False),
    (r"\b(?i:errors?|fatal|failed|failure|denied|critical|exception|traceback|panic|refused)\b|not found|No such file[^:]*",
     "red", False),
    (r"\b(?i:warn|warning|deprecated|timeout|retry|retrying)\b", "yellow", False),
    (r"\b(?i:ok|success|succeeded|passed|done|running|ready|healthy|active)\b", "green", False),
    (r"\b(?i:info|debug|notice)\b", "cyan", False),
    (r"\b\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?\S*)?|\b\d\d:\d\d(?::\d\d)?\b", "dim", False),
    (r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+|/\d+)?\b", "cyan", False),
    (r"(?<![\w.])(?:~|\.{1,2})?/[\w.@+\-/]+", "blue", False),
    (r"(?<!\S)(?!-[r-][w-][xsS-][r-])--?[A-Za-z][\w-]*", "magenta", False),
    (r"\b\d+(?:\.\d+)?(?:%|ms|s|[KMGT]i?B?)?(?![\w.])", "yellow", False),
]
RULE_RE = re.compile("|".join(f"(?P<r{i}>{r[0]})" for i, r in enumerate(RULES)))
URL_RE = re.compile(RULES[0][0])


@lru_cache(4096)
def highlight(text):
    """-> {column: (color name, underline)} for one line of plain text"""
    out = {}
    for m in RULE_RE.finditer(text):
        _, name, under = RULES[int(m.lastgroup[1:])]
        out.update((x, (name, under)) for x in range(*m.span()))
    return out


# A git command: the word after `git` is one of its subcommands. A shell's highlighter paints those words
# plain white or not at all, so these colors also go over white.
GIT_RE = re.compile(
    r"(?<![\w.:/=-])(git)(?:\s+(?:-[Cc]\s+\S+|--?[\w-]+(?:=\S+)?))*\s+"
    r"(add|am|apply|bisect|blame|branch|checkout|cherry-pick|clean|clone|commit|config|describe|diff|fetch"
    r"|grep|init|log|merge|mv|pull|push|rebase|reflog|remote|reset|restore|revert|rm|show|stash|status"
    r"|submodule|switch|tag|worktree)(?![\w.-])"
    r"(?:(?<=stash|emote|odule|ktree)\s+(add|apply|drop|init|list|pop|prune|push|remove|rename|set-url|show|update)"
    r"(?![\w.-]))?")


@lru_cache(4096)
def git_highlight(text):
    """-> {column: (color name, underline)} for the git command on a line, if there is one"""
    out = {}
    for m in GIT_RE.finditer(text):
        for group, color in ((1, "green"), (2, "yellow"), (3, "yellow")):
            if m[group]:
                out.update((x, (color, False)) for x in range(*m.span(group)))
        for url in URL_RE.finditer(text, m.end()):
            out.update((x, ("blue", True)) for x in range(*url.span()))
    return out


def tint(cell, x, plain, git):
    """-> (color name, underline) that highlighting gives this cell, or None to keep the program's own"""
    if cell.bg != "default" or cell.reverse:
        return None
    if x in git and cell.fg in ("default", "white"):
        return git[x]
    return plain.get(x) if cell.fg == "default" else None


# Let the first 16 entries of the 256-color table follow the theme as well.
pyte.graphics.FG_BG_256[:16] = [*NAMES, *("bright" + n for n in NAMES)]
ALIASES = {"brown": "yellow", "brightbrown": "brightyellow", "bfightmagenta": "brightmagenta"}

KEYS = {
    Qt.Key_Return: b"\r", Qt.Key_Enter: b"\r", Qt.Key_Backspace: b"\x7f", Qt.Key_Tab: b"\t",
    Qt.Key_Backtab: b"\x1b[Z", Qt.Key_Escape: b"\x1b", Qt.Key_Insert: b"\x1b[2~", Qt.Key_Delete: b"\x1b[3~",
    Qt.Key_PageUp: b"\x1b[5~", Qt.Key_PageDown: b"\x1b[6~",
    Qt.Key_F1: b"\x1bOP", Qt.Key_F2: b"\x1bOQ", Qt.Key_F3: b"\x1bOR", Qt.Key_F4: b"\x1bOS",
    Qt.Key_F5: b"\x1b[15~", Qt.Key_F6: b"\x1b[17~", Qt.Key_F7: b"\x1b[18~", Qt.Key_F8: b"\x1b[19~",
    Qt.Key_F9: b"\x1b[20~", Qt.Key_F10: b"\x1b[21~", Qt.Key_F11: b"\x1b[23~", Qt.Key_F12: b"\x1b[24~",
}
CURSOR_KEYS = {Qt.Key_Up: "A", Qt.Key_Down: "B", Qt.Key_Right: "C", Qt.Key_Left: "D",
               Qt.Key_Home: "H", Qt.Key_End: "F"}
# Physical key -> Latin letter, so Ctrl+C etc. still work on a Persian (or any non-Latin) layout.
SCAN_LETTERS = {code: ord(ch) for first, row in ((24, "QWERTYUIOP"), (38, "ASDFGHJKL"), (52, "ZXCVBNM"))
                for code, ch in enumerate(row, first)}
SCAN_LETTERS.update({code: ord(ch) for code, ch in enumerate("1234567890", 10)})  # digits, - = , .
SCAN_LETTERS.update({20: ord("-"), 21: ord("="), 59: ord(","), 60: ord(".")})


# Backgrounds that stand for a rounded tag (a prompt in "tags" style): the theme color and its strength.
CHIPS = {prompts.FOLDER_CHIP: ("fg", 20), prompts.BRANCH_CHIP: ("accent2", 34)}


def folder_icon(p, x, color):
    """13 by 11 pixels, its left edge at x, centred on a line 28 high."""
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(x, 8.5, 6, 5), 1.5, 1.5)  # the tab, then the body over it
    p.drawRoundedRect(QRectF(x, 10.5, 13, 9), 2, 2)


def branch_icon(p, x, color):
    """About 8 by 13 pixels, the middle of its trunk at x, centred on a line 28 high."""
    p.setPen(QPen(color, 1.3))
    p.drawLine(QPointF(x, 10), QPointF(x, 18))
    p.drawLine(QPointF(x, 16), QPointF(x + 6, 12))
    p.setBrush(color)
    for dx, y in ((0, 9), (0, 19), (6, 11)):
        p.drawEllipse(QPointF(x + dx, y), 1.6, 1.6)


ICONS = {prompts.FOLDER_ICON: (folder_icon, -6.5), prompts.BRANCH_ICON: (branch_icon, -3)}


def use_fonts(cfg):
    """Set the families for the chosen theme. True if the terminal's own font changed."""
    theme = THEMES[cfg.theme_id]
    before, style.family = style.family, cfg.font or theme.get("font", "")
    style.interface = mac.UI_FONT if theme.get("chrome") == "mac" else ""
    return before != style.family


class Settings:
    """Current theme, font size and highlighting; remembered between runs."""

    def __init__(self):
        self.theme_id, self.size, self.highlight = "midnight", 12, True
        self.opacity = None  # None = whatever the theme says
        self.rtl = True  # join and reorder Persian and Arabic
        self.restore = True  # reopen last tabs and splits
        self.marks = True  # command blocks in zsh and bash
        self.font = ""  # "" = the built-in choice
        self.cursor = ""  # "" = the theme's shape
        self.scrollback = 5000
        self.keys = {}  # action id -> shortcuts, only the changed ones
        self.image, self.image_strength = "", 0.3  # own background picture
        self.animation = "off"
        self.notify = True  # tell the desktop when a long command ends unwatched
        self.paste_warning = True  # ask before pasting lines that would run at once
        self.dim = True  # fade the split panes that do not have the keyboard
        self.prompt = ""  # a zsh prompt from prompts.py; "" = the user's own
        self.prompt_line = {}  # changes to the line of a Powerlevel10k prompt, see prompts.py
        self.keep_theme = None  # set while the theme editor is open
        self.themes_stamp = themes.load_user(CONFIG.with_name("themes.json"))
        try:
            saved = json.loads(CONFIG.read_text())
            theme = OLD_THEME_NAMES.get(saved.get("theme"), saved.get("theme"))
            self.theme_id = theme if theme in THEMES else self.theme_id
            self.size = max(6, min(40, int(saved.get("size", self.size))))
            self.highlight = bool(saved.get("highlight", True))
            self.rtl = bool(saved.get("rtl", True))
            self.restore = bool(saved.get("restore", True))
            self.marks = bool(saved.get("marks", True))
            self.font = str(saved.get("font", ""))
            if saved.get("cursor") in dict(CURSORS):
                self.cursor = saved["cursor"]
            if saved.get("scrollback") in SCROLLBACK:
                self.scrollback = saved["scrollback"]
            self.keys = {name: [str(k) for k in keys] for name, keys in saved.get("keys", {}).items()
                         if name in commands.LABELS and isinstance(keys, list)}
            self.image = str(saved.get("image", ""))
            self.image_strength = max(.1, min(1.0, float(saved.get("image_strength", .3))))
            if saved.get("animation") in dict(EFFECTS):
                self.animation = saved["animation"]
            self.notify = bool(saved.get("notify", True))
            self.paste_warning = bool(saved.get("paste_warning", True))
            self.dim = bool(saved.get("dim", True))
            if prompts.valid(saved.get("prompt", "")):
                self.prompt = saved.get("prompt", "")
            self.prompt_line = prompts.checked_line(saved.get("prompt_line"))
            if saved.get("opacity") is not None:
                self.opacity = max(MIN_OPACITY, min(1.0, float(saved["opacity"])))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        use_fonts(self)

    @property
    def theme(self):
        return THEMES[self.theme_id]

    def save(self):
        try:
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps(
                {"theme": self.keep_theme or self.theme_id, "size": self.size, "highlight": self.highlight,
                 "opacity": self.opacity, "rtl": self.rtl,
                 "restore": self.restore, "marks": self.marks, "font": self.font, "cursor": self.cursor,
                 "scrollback": self.scrollback, "keys": self.keys, "image": self.image,
                 "image_strength": self.image_strength, "animation": self.animation,
                 "notify": self.notify, "paste_warning": self.paste_warning, "dim": self.dim,
                 "prompt": self.prompt, "prompt_line": self.prompt_line}, indent=2))
        except OSError as err:
            print("myterm: could not save settings:", err, file=sys.stderr)


@lru_cache(2048)
def bidi_layout(cells):
    """For one row (a tuple of cell texts) -> (order, glyphs, visual column of each cell, levels)."""
    order, glyphs = rtl.layout(list(cells))
    where = [0] * len(order)
    for v, i in enumerate(order):
        where[i] = v
    return order, glyphs, where, rtl.visual_order(list(cells))[1]


# ---------- Backdrops ----------
def star(cx, cy, r):
    """Eight-pointed star; its tips touch the next star, leaving crosses in between."""
    pts = []
    for i in range(16):
        rad, a = (r if i % 2 == 0 else r * 0.7654), math.pi * i / 8
        pts.append(QPointF(cx + rad * math.cos(a), cy + rad * math.sin(a)))
    return QPolygonF(pts)


def paint_backdrop(p, t, w, h):
    kind = t["backdrop"]
    p.setPen(Qt.NoPen)
    if kind == "aurora":
        for x, y, r, col, a in ((.85, .0, .75, t["accent2"], 62), (.45, -.1, .6, t["accent"], 40),
                                (1.0, 1.0, .5, t["cursor"], 26)):
            g = QRadialGradient(w * x, h * y, w * r)
            g.setColorAt(0, alpha(col, a))
            g.setColorAt(1, alpha(col, 0))
            p.fillRect(QRectF(0, 0, w, h), g)
    elif kind == "tiles":
        r = 30
        for j in range(int(h / (2 * r)) + 2):
            for i in range(int(w / (2 * r)) + 2):
                cx, cy = w - i * 2 * r, h - j * 2 * r
                fade = max(0, 1 - math.hypot((w - cx) / (w * .62), (h - cy) / (h * .95)))
                if not fade:
                    continue
                p.setPen(QPen(alpha(t["accent2"], 95 * fade), 1))
                p.setBrush(alpha(t["accent"], 60 * fade))
                p.drawPolygon(star(cx, cy, r))
                p.setPen(QPen(alpha(t["accent"], 120 * fade), 1))
                p.setBrush(alpha(t["bg2"], 130 * fade))
                p.drawPolygon(star(cx, cy, r * .5))
    elif kind == "seeds":
        s = 25
        for j in range(int(h / (s * .86)) + 2):
            for i in range(int(w / s) + 2):
                cx, cy = w - i * s + (s / 2 if j % 2 else 0), h - j * s * .86
                d = math.hypot((w - cx) / (w * .42), (h - cy) / (h * .72))
                if d >= 1:
                    continue
                g = QRadialGradient(cx - 3, cy - 4, s * .62)
                g.setColorAt(0, alpha(t["accent2"], 120 * (1 - d)))
                g.setColorAt(.35, alpha(t["accent"], 120 * (1 - d)))
                g.setColorAt(1, alpha("#7a0c2a", 130 * (1 - d)))
                p.setBrush(g)
                p.save()
                p.translate(cx, cy)
                p.rotate((i * 47 + j * 31) % 60 - 30)
                p.drawRoundedRect(QRectF(-s * .42, -s * .46, s * .84, s * .92), s * .36, s * .42)
                p.restore()
    elif kind == "crt":
        g = QRadialGradient(w / 2, h / 2, max(w, h) * .62)
        g.setColorAt(0, alpha(t["accent2"], 40))
        g.setColorAt(.6, alpha(t["accent2"], 14))
        g.setColorAt(1, QColor(0, 0, 0, 150))
        p.fillRect(QRectF(0, 0, w, h), g)
    elif kind == "grid":
        hz = h * .7
        sun = QLinearGradient(0, hz - 130, 0, hz)
        sun.setColorAt(0, alpha("#ffb35c", 105))
        sun.setColorAt(1, alpha(t["accent"], 105))
        p.save()
        p.setClipRect(QRectF(0, 0, w, hz))
        p.setBrush(sun)
        path = QPainterPath()
        path.addEllipse(QPointF(w * .78, hz - 8), 125, 125)
        for k in range(6):  # dark slits get thicker toward the horizon
            slit = QPainterPath()
            slit.addRect(QRectF(0, hz - 12 - k * 17, w, 8 - k))
            path = path.subtracted(slit)
        p.drawPath(path)
        p.restore()
        floor = QLinearGradient(0, hz, 0, h)
        floor.setColorAt(0, alpha(t["accent"], 42))
        floor.setColorAt(1, alpha(t["accent"], 8))
        p.fillRect(QRectF(0, hz, w, h - hz), floor)
        p.setPen(QPen(alpha(t["accent"], 48), 1))
        for k in range(9):
            y = hz + (h - hz) * (k / 8) ** 2
            p.drawLine(QPointF(0, y), QPointF(w, y))
        for k in range(-24, 25):
            p.drawLine(QPointF(w * .78 + k * 22, hz), QPointF(w * .78 + k * 130, h))
    elif kind == "waves":
        for k, (col, a) in enumerate(((t["accent"], 26), (t["accent2"], 24), (t["accent"], 36))):
            base = h * (.68 + k * .09)
            path = QPainterPath(QPointF(0, h))
            for x in range(0, w + 12, 12):
                path.lineTo(x, base + math.sin(x / (95 - k * 18) + k * 2.1) * (20 - k * 4))
            path.lineTo(w, h)
            p.setPen(QPen(alpha(col, a * 3), 1.2))
            p.setBrush(alpha(col, a))
            p.drawPath(path)
    elif kind == "stars":
        for x, y, r, col in ((.82, .22, .45, t["accent"]), (.62, .85, .4, t["accent2"])):
            g = QRadialGradient(w * x, h * y, w * r)
            g.setColorAt(0, alpha(col, 46))
            g.setColorAt(1, alpha(col, 0))
            p.fillRect(QRectF(0, 0, w, h), g)
        rnd = random.Random(7)  # same sky every time
        for i in range(int(w * h / 3000)):
            x, y = rnd.random() * w, rnd.random() * h
            fade = .25 + .75 * (x / w) * (1 - y / h * .5)
            p.setBrush(alpha("#ffffff", rnd.randint(50, 190) * fade))
            r = rnd.choice((.6, .8, 1, 1.5))
            p.drawEllipse(QPointF(x, y), r, r)
            if i % 41 == 0:  # a few stars sparkle
                p.setPen(QPen(alpha(t["cursor"], 120 * fade), 1))
                p.drawLine(QPointF(x - 6, y), QPointF(x + 6, y))
                p.drawLine(QPointF(x, y - 6), QPointF(x, y + 6))
                p.setPen(Qt.NoPen)
    elif kind == "petals":
        rnd = random.Random(3)
        for _ in range(int(w * h / 6500)):
            x, y = w - rnd.random() ** 1.7 * w, rnd.random() * h
            fade = max(0, x / w - .3) / .7
            size = rnd.uniform(5, 13)
            p.save()
            p.translate(x, y)
            p.rotate(rnd.uniform(0, 360))
            p.setBrush(alpha(t["accent2"], rnd.randint(60, 120) * fade))
            petal = QPainterPath(QPointF(0, -size))
            petal.cubicTo(size, -size * .5, size * .7, size * .8, 0, size)
            petal.cubicTo(-size * .7, size * .8, -size, -size * .5, 0, -size)
            p.drawPath(petal)
            p.restore()
    elif kind == "rain":
        rnd = random.Random(11)
        p.setFont(ui_font(9))
        for x in range(w - 14, 0, -16):
            fade = (x / w) ** 2
            head, length = rnd.uniform(0, h * 1.2), rnd.randint(5, 18)
            for i in range(length):
                p.setPen(alpha(t["cursor"] if not i else t["accent2"], 115 * fade * (1 - i / length)))
                p.drawText(QPointF(x, head - i * 15), rnd.choice("01<>[]{}=+*/$#"))


# ---------- Shell and screen ----------
def shorten_filler(row, length, columns):
    """Take cells out of a prompt's dotted or blank middle so that it fits in `columns`.

    -> (where, how many) were removed, or None if there is not enough filler.
    """
    need, best, start = length - columns, (0, 0), 0
    for x in range(1, length + 1):
        if x == length or row[x].data != row[start].data:
            if row[start].data in " .·-─=━┄┈" and x - start > best[1]:
                best = start, x - start
            start = x
    at, run = best
    if run <= need:
        return None
    cells = [row[x] for x in range(length)]
    del cells[at:at + need]
    row.clear()
    row.update(enumerate(cells))
    return at, need


@lru_cache(4)
def load_picture(path, width, height, stamp):
    """The picture scaled and cropped to fill the window; a null image if it cannot be read."""
    picture = QImage(path)
    if picture.isNull():
        return picture
    picture = picture.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    return picture.copy((picture.width() - width) // 2, (picture.height() - height) // 2, width, height)


class Screen(pyte.HistoryScreen):
    """pyte's screen, plus the alternate buffer that vim, less and htop use."""

    ALT = {47, 1047, 1049}
    saved = None
    rang = False  # set by BEL, cleared by the view
    drawing = False

    def bell(self, *args):
        self.rang = True

    def draw(self, data):
        self.drawing = True
        try:
            start = 0
            for m in ZERO_WIDTH_RE.finditer(data):
                super().draw(data[start:m.start()])
                start = m.end()
                if m.group() == rtl.ZWNJ:  # the Persian half space
                    self.attach(rtl.ZWNJ)
            super().draw(data[start:])
        finally:
            self.drawing = False

    def attach(self, mark):
        """Keep a character that takes no column inside the cell before the cursor."""
        row, x = self.buffer[self.cursor.y], self.cursor.x - 1
        if x > 0 and row[x].data == "":
            x -= 1
        if x >= 0:
            row[x] = row[x]._replace(data=row[x].data + mark)

    def linefeed(self):
        if self.drawing:  # only an automatic wrap calls this from draw()
            self.buffer[self.cursor.y].wrapped = True
        super().linefeed()

    def index(self):
        top, bottom = self.margins or (0, self.lines - 1)
        if self.saved is None and top == 0 and self.cursor.y == bottom:
            self.history.top.append(self.buffer[top])
        pyte.Screen.index(self)

    def reverse_index(self):  # pyte's version would push lines into the "scrolled back" queue
        pyte.Screen.reverse_index(self)

    def erase_in_line(self, how=0, private=False):
        if how in (0, 2):
            self.buffer[self.cursor.y].wrapped = False
        super().erase_in_line(how, private)

    def erase_in_display(self, how=0, *args, **kwargs):
        first, last = {0: (self.cursor.y + 1, self.lines), 1: (0, self.cursor.y)}.get(how, (0, self.lines))
        for y in range(first, last):
            if y in self.buffer:
                self.buffer[y].wrapped = False
                self.buffer[y].block = self.buffer[y].output = self.buffer[y].end = None
        super().erase_in_display(how, *args, **kwargs)

    def continues(self, row, columns):
        """Did the text on this row run on into the next one by itself?"""
        return getattr(row, "wrapped", False) and columns - 1 in row

    def resize(self, lines=None, columns=None):
        """Change the size, rewrapping long lines and keeping the cursor's line visible."""
        lines, columns = lines or self.lines, columns or self.columns
        if (lines, columns) == (self.lines, self.columns):
            return
        if self.saved is None:
            rows, x, y = self.rewrap(dict(self.buffer), self.cursor.x, self.cursor.y, lines, columns)
            self.cursor.x, self.cursor.y = x, y
        else:  # a full-screen program redraws itself; the screen waiting behind it is rewrapped
            old, x, y = self.saved
            self.saved = self.rewrap(old, x, y, lines, columns)
            rows = {i: row for i, row in self.buffer.items() if i < lines}
            for row in rows.values():
                for k in [k for k in row if k >= columns]:
                    del row[k]
            self.cursor.x, self.cursor.y = min(self.cursor.x, columns - 1), min(self.cursor.y, lines - 1)
        self.buffer.clear()
        self.buffer.update(rows)
        self.lines, self.columns = lines, columns
        self.set_margins()
        self.dirty.update(range(lines))

    def rewrap(self, screen, cursor_x, cursor_y, lines, columns):
        """Lay out history plus `screen` again for a new size.

        Fills self.history.top and returns (the rows of the new screen, cursor x, cursor y).
        """
        old_columns, history = self.columns, self.history.top
        rows = [*history, *(screen.get(i) or self.buffer.default_factory() for i in range(self.lines))]
        top, cursor = len(history), len(history) + cursor_y
        blank = self.default_char
        new, new_top, new_cursor, i = [], 0, (0, 0), 0
        while i < len(rows):
            j = i
            while j + 1 < len(rows) and self.continues(rows[j], old_columns):
                j += 1
            group = rows[i:j + 1]
            last = group[-1]
            length = max((k + 1 for k in last if k < old_columns and last[k] != blank), default=0)
            total = (len(group) - 1) * old_columns + length
            offset = (cursor - i) * old_columns + cursor_x if i <= cursor <= j else None
            # A prompt's first line, or the line after it when the prompt starts with an empty one.
            prompt = getattr(last, "block", None) or (i and getattr(rows[i - 1], "block", None)
                                                      and all(c.data == " " for c in rows[i - 1].values()))
            if len(group) == 1 and length > columns and prompt:
                cut = shorten_filler(last, length, columns)  # a full-width prompt: keep it on one line
                if cut:
                    start, count = cut
                    length -= count
                    if offset is not None and offset > start:
                        offset = max(start, offset - count)
            if len(group) == 1 and length <= columns and (offset is None or offset <= columns):
                # nearly every line: keep the row itself, which is much faster
                for k in [k for k in last if k >= columns]:
                    del last[k]
                last.wrapped = False
                out, starts = [last], [0]
            else:
                cells = [row[k] for row in group for k in range(old_columns)][:max(total, offset or 0)]
                out, starts, at = [], [], 0
                while True:
                    end = min(at + columns, len(cells))
                    if end < len(cells) and cells[end].data == "" and end - at > 1:
                        end -= 1  # do not split a wide character
                    row = self.buffer.default_factory()
                    row.update(enumerate(cells[at:end]))
                    starts.append(at)
                    out.append(row)
                    at = end
                    if at >= len(cells):
                        break
                    row.setdefault(columns - 1, blank)
                    row.wrapped = True
            for name in ("block", "output", "end"):  # command marks stay with the start of the line
                mark = next((m for row in group if (m := getattr(row, name, None))), None)
                if mark:
                    setattr(out[0], name, mark)
            if i <= top <= j:
                behind = (top - i) * old_columns
                new_top = len(new) + max(n for n, start in enumerate(starts) if start <= behind)
            if offset is not None:
                n = max(n for n, start in enumerate(starts) if start <= offset)
                new_cursor = len(new) + n, min(offset - starts[n], columns)
            new.extend(out)
            i = j + 1
        y, x = new_cursor
        while len(new) > y + 1 and not any(c != blank for c in new[-1].values()):
            new.pop()  # empty rows under the cursor
        # Keep the same text at the top, unless that would push the end off the screen.
        start = min(max(new_top, len(new) - lines), y)
        history.clear()
        history.extend(new[:start])
        return dict(enumerate(new[start:start + lines])), x, y - start

    def scroll_to(self, top_line):
        """Scroll so that line `top_line` (see line()) is the first visible row, as far as possible."""
        top_line = max(0, top_line)
        while len(self.history.top) != top_line:
            diff = len(self.history.top) - top_line
            before = len(self.history.top)
            self.history = self.history._replace(ratio=(min(abs(diff), self.lines) - .5) / self.lines)
            self.prev_page() if diff > 0 else self.next_page()
            if len(self.history.top) == before:
                break
        self.history = self.history._replace(ratio=3 / self.lines)  # wheel = 3 lines

    def select_graphic_rendition(self, *attrs, **kwargs):
        if not kwargs.get("private"):  # e.g. vim's "CSI > 4 m" is not a color
            super().select_graphic_rendition(*attrs)

    def set_mode(self, *modes, **kwargs):
        super().set_mode(*modes, **kwargs)
        if kwargs.get("private") and self.ALT & set(modes) and self.saved is None:
            self.saved = dict(self.buffer), self.cursor.x, self.cursor.y
            self.buffer.clear()  # the rows themselves are kept, with their wrap marks
            self.erase_in_display(2)

    def reset_mode(self, *modes, **kwargs):
        super().reset_mode(*modes, **kwargs)
        if kwargs.get("private") and self.ALT & set(modes) and self.saved:
            rows, x, y = self.saved
            self.saved = None
            self.buffer.clear()
            self.buffer.update((i, row) for i, row in rows.items() if i < self.lines)
            self.dirty.update(range(self.lines))
            self.cursor.x, self.cursor.y = min(x, self.columns - 1), min(y, self.lines - 1)

    def private(self, *numbers):  # pyte stores private modes shifted by 5
        return any(n << 5 in self.mode for n in numbers)

    def line(self, n):
        """Line n counted from the oldest line in the history."""
        top, bottom = self.history.top, self.history.bottom
        if n < len(top):
            return top[n]
        n -= len(top)
        if n < self.lines:
            return self.buffer[n]
        return bottom[n - self.lines] if n - self.lines < len(bottom) else None


class Shell:
    """Runs a program (by default the user's shell) inside a pseudo-terminal."""

    closed = []  # pids still to be reaped

    def __init__(self, command=None, cwd=None, marks=False, prompt="", line=None):
        self.pending = b""
        self.on_pending = lambda waiting: None
        argv, extra = command, {}
        if not command:
            user = os.environ.get("SHELL", "/bin/bash")
            argv, extra = blocks.launch(user, CONFIG.parent / "shell", marks, prompt, line) or ([user], {})
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                if cwd:
                    try:
                        os.chdir(cwd)
                    except OSError:
                        pass
                # Python ignores these; a shell must not inherit that (`yes | head` would complain).
                signal.signal(signal.SIGPIPE, signal.SIG_DFL)
                signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
                os.environ.update(TERM="xterm-256color", COLORTERM="truecolor", **extra)
                os.execvp(argv[0], argv)
            except OSError as err:
                print("amgt:", err, file=sys.stderr)
            finally:
                os._exit(127)
        os.set_inheritable(self.fd, False)  # or the next tab's shell would hold this one open
        os.set_blocking(self.fd, False)

    def resize(self, cols, rows):
        if self.fd >= 0:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def write(self, data):
        """Never blocks: what the program does not take now is sent later."""
        self.pending += data
        self.flush()

    def flush(self):
        while self.pending and self.fd >= 0:
            try:
                self.pending = self.pending[os.write(self.fd, self.pending[:4096]):]
            except BlockingIOError:
                break
            except OSError:
                self.pending = b""
        self.on_pending(bool(self.pending))

    def busy(self):
        """Is something other than the shell itself in the foreground?"""
        try:
            return self.fd >= 0 and os.tcgetpgrp(self.fd) not in (0, self.pid)
        except OSError:
            return False

    def cwd(self):
        try:
            return os.readlink(f"/proc/{self.pid}/cwd")
        except OSError:
            return None

    def close(self):
        if self.fd < 0:
            return
        try:
            os.kill(self.pid, signal.SIGHUP)
        except ProcessLookupError:
            pass
        os.close(self.fd)
        self.fd = -1
        Shell.closed.append(self.pid)

    @classmethod
    def reap(cls):
        for pid in cls.closed[:]:
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    cls.closed.remove(pid)
            except ChildProcessError:
                cls.closed.remove(pid)

    def info(self):
        """(current folder, git branch, running program), all read from the system"""
        try:
            cwd = Path(os.readlink(f"/proc/{self.pid}/cwd"))
            program = Path(f"/proc/{os.tcgetpgrp(self.fd)}/comm").read_text().strip()
        except OSError:
            return "", "", ""
        branch = ""
        for d in (cwd, *cwd.parents):
            try:
                head = (d / ".git" / "HEAD").read_text().strip()
            except OSError:
                continue
            branch = head.removeprefix("ref: refs/heads/") if head.startswith("ref:") else head[:7]
            break
        home, path = str(Path.home()), str(cwd)
        if path == home or path.startswith(home + "/"):
            path = "~" + path[len(home):]
        return path, branch, program


# ---------- Terminal view ----------
class TerminalView(QWidget):
    exited = Signal(object)
    attention = Signal(object, bool)  # (view, rang the bell)
    finished = Signal(object, object, str)  # (view, block, the command line)
    focused = Signal(object)

    def __init__(self, cfg, command=None, cwd=None):
        super().__init__()
        self.cfg = cfg
        self.flash = False  # visual bell
        self.dimmed = False  # a split pane without the keyboard
        self.link = None  # (line, start, end) of the link under the mouse with Ctrl held
        self.command_line = ""
        self.ended = None  # the last command that finished; the next prompt replaces self.block
        self.cache, self.dirty = None, QRegion()  # picture of the text, used during animation
        self.block, self.held = None, ""  # current command; escape code cut off between reads
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_InputMethodEnabled)
        self.setMouseTracking(True)
        self.setCursor(Qt.IBeamCursor)
        self.shell = Shell(command, cwd, marks=cfg.marks, prompt=cfg.prompt, line=cfg.prompt_line)
        self.screen = Screen(80, 24, history=cfg.scrollback)
        self.screen.write_process_input = lambda s: self.shell.write(s.encode())
        self.stream = pyte.Stream(self.screen)
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.sel = None  # ((line, col), (line, col)) in reading order, end exclusive
        self.sel_text, self.anchor, self.clicks, self.click_at = "", None, 0, 0.0
        self.colors = {}
        self.load_font()
        self.notifier = QSocketNotifier(self.shell.fd, QSocketNotifier.Read, self)
        self.notifier.activated.connect(self.read_output)
        self.blink = True
        self.timer = QTimer(self, interval=550)
        self.timer.timeout.connect(self.toggle_cursor)
        self.timer.start()
        self.writer = QSocketNotifier(self.shell.fd, QSocketNotifier.Write, self)
        self.writer.setEnabled(False)
        self.writer.activated.connect(self.shell.flush)
        self.shell.on_pending = self.writer.setEnabled
        self.drag_step, self.drag_x = 0, 0
        self.fit_timer = QTimer(self, interval=80, singleShot=True)
        self.fit_timer.timeout.connect(self.fit)
        self.drag_timer = QTimer(self, interval=40)
        self.drag_timer.timeout.connect(self.drag_scroll)

    def greet(self):
        """Print the welcome screen. Call before the shell's first output is read, so it comes first."""
        self.stream.feed(welcome.render(self.screen.columns).replace("\n", "\r\n") + "\r\n\r\n")
        self.update()

    def shutdown(self):
        self.notifier.setEnabled(False)
        self.writer.setEnabled(False)
        self.timer.stop()
        self.shell.close()

    def label(self):
        """Text for the tab and the window title."""
        if self.screen.title:
            return self.screen.title
        path, _, program = self.shell.info()
        return f"{program} · {path.rsplit('/', 1)[-1] or '/'}" if program else APP

    # --- setup
    def load_font(self):
        self.fonts = {}
        for key in range(16):
            f = ui_font(self.cfg.size, bool(key & 1))
            f.setItalic(bool(key & 2))
            f.setUnderline(bool(key & 4))
            f.setStrikeOut(bool(key & 8))
            self.fonts[key] = f
        self.rtl_fonts = {}
        for key, f in self.fonts.items():
            arabic = QFont(f)
            arabic.setFamilies(RTL_FONTS)
            self.rtl_fonts[key] = arabic
        fm = QFontMetricsF(self.fonts[0])
        self.cw, self.ch = fm.horizontalAdvance("M"), math.ceil(fm.height() * 1.12)
        self.ascent = fm.ascent() + (self.ch - fm.height()) / 2

    def fit(self):
        self.to_bottom()
        cols, rows = max(2, int((self.width() - GUTTER) / self.cw)), max(2, int(self.height() / self.ch))
        if (rows, cols) != (self.screen.lines, self.screen.columns):
            self.sel = None
        self.screen.resize(rows, cols)
        self.screen.history = self.screen.history._replace(ratio=3 / rows)  # wheel = 3 lines
        self.shell.resize(cols, rows)

    def zoom(self, size):
        self.cfg.size = max(6, min(40, size))
        self.cfg.save()
        self.load_font()
        self.fit()
        self.update()

    def color(self, name, default):
        if name == "default":
            name = default
        if name not in self.colors and name in CHIPS:
            key, strength = CHIPS[name]
            self.colors[name] = alpha(self.cfg.theme[key], strength)
        if name not in self.colors:
            t = self.cfg.theme
            key = ALIASES.get(name, name)
            value = t["ansi"].get(key) or t.get(key) or (name if name[0] == "#" else "#" + name)
            self.colors[name] = QColor(value)
        return self.colors[name]

    # --- output
    def toggle_cursor(self):
        if not self.cfg.theme.get("blink", True):
            self.blink = True
            return
        self.blink = not self.blink
        self.update(0, self.screen.cursor.y * self.ch - 1, self.width(), self.ch + 2)

    def read_output(self):
        try:
            data = os.read(self.shell.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:  # the shell exited
            self.notifier.setEnabled(False)
            self.exited.emit(self)
            return
        s = self.screen
        # pyte jumps to the bottom on any output; remember the top row to come back to it.
        anchor = s.buffer[0] if s.history.position < s.history.size else None
        parts, self.held = blocks.split(self.held + self.decoder.decode(data))
        for text, mark, status in parts:
            self.stream.feed(text)
            if mark and s.saved is None:
                self.mark(mark, status)
        if anchor is not None:
            n = next((i for i, row in enumerate(s.history.top) if row is anchor), None)
            if n is not None:
                s.scroll_to(n)
        if self.sel and self.text_of(self.sel) != self.sel_text:
            self.sel = None
        if s.rang:
            s.rang, self.flash = False, True
            QTimer.singleShot(120, self.end_flash)
            self.attention.emit(self, True)
        elif not self.isVisible():
            self.attention.emit(self, False)
        self.update()

    # --- command blocks
    def mark(self, kind, status):
        s = self.screen
        row = s.buffer[s.cursor.y]
        if kind == "A":
            self.block, row.block = blocks.Block(), None
            row.block = self.block
        elif self.block and kind == "C":
            self.block.started = time.monotonic()
            row.output = self.block
            self.command_line = self.screen_text(max(0, s.cursor.y - 1)).strip() if s.cursor.y else ""
            # A prompt may begin with empty lines: move its mark down to the first line with text.
            prompt = next((y for y in range(s.lines) if getattr(s.buffer[y], "block", None) is self.block), None)
            if prompt is None:
                # A redraw wiped the mark (Powerlevel10k does at startup). The prompt is the run of
                # text ending on the line above.
                y = max(0, s.cursor.y - 1)
                while y and self.screen_text(y - 1).strip() and not getattr(s.buffer[y - 1], "output", None):
                    y -= 1
                s.buffer[y].block = self.block
            else:
                y = next((y for y in range(prompt, s.cursor.y) if self.screen_text(y).strip()), prompt)
                if y != prompt:
                    s.buffer[prompt].block, s.buffer[y].block = None, self.block
        elif self.block and kind == "D" and self.block.started:
            self.block.duration = time.monotonic() - self.block.started
            self.block.status = int(status or 0)
            row.end = self.block, s.cursor.x > 0  # output stops before this line, unless it has text
            self.ended = self.block
            self.finished.emit(self, self.block, self.command_line)

    def screen_text(self, y):
        return "".join(self.screen.buffer[y][x].data for x in range(self.screen.columns))

    def lines_with(self, name):
        """[(line number, block)] for every line carrying that mark, oldest first."""
        total = len(self.screen.history.top) + self.screen.lines + len(self.screen.history.bottom)
        return [(n, b) for n in range(total) if (b := getattr(self.screen.line(n), name, None))]

    def jump(self, step):
        """Scroll to the previous (-1) or next (1) prompt."""
        top = len(self.screen.history.top)
        marked = [n for n, _ in self.lines_with("block") if (n < top if step < 0 else n > top)]
        if marked:
            self.screen.scroll_to(marked[-1] if step < 0 else marked[0])
        elif step > 0:
            self.to_bottom()
        self.update()

    def block_text(self, block, prompt=False):
        """The output of a command, with `prompt` also the prompt and command line."""
        self.to_bottom()
        start = next((n for n, b in self.lines_with("block" if prompt else "output") if b is block), None)
        if start is None:
            return ""
        end = next((n + partial for n, (b, partial) in self.lines_with("end") if b is block and n >= start), None)
        if end is None:  # still running, or the line was cleared away
            cursor = len(self.screen.history.top) + self.screen.cursor.y
            end = next((n for n, b in self.lines_with("block") if n > start and b is not block), cursor + 1)
        if end <= start:
            return ""
        text = self.text_of(((start, 0), (end - 1, self.screen.columns))).rstrip()
        # zsh ends output that lacks a newline with a bold, reversed "%" of its own.
        row = self.screen.line(end - 1)
        x = max((x for x in range(self.screen.columns) if row[x].data.strip()), default=None)
        if x is not None and row[x].data in "%#" and row[x].reverse and row[x].bold:
            text = text[:-1].rstrip()
        return text

    def copy_block(self, block, prompt=False):
        text = self.block_text(block, prompt)
        if text:
            self.put_clipboard(text)

    def last_block(self):
        """The newest command that printed, running or finished."""
        return next((b for _, b in reversed(self.lines_with("output"))), None)

    def copy_last_output(self):
        block = self.last_block()
        if block:
            self.copy_block(block)

    def running(self):
        """A command has been working for a moment (not a full-screen program, which waits for you)."""
        b = self.block
        return bool(b and b.started and not b.done and self.screen.saved is None and time.monotonic() - b.started > 1)

    def status_text(self):
        """-> (text, failed) about the current or last command, for the status bar."""
        b = self.block if self.block and self.block.started else self.ended
        if not b:
            return "", False
        if not b.done:
            seconds = int(time.monotonic() - b.started)
            took = f"{seconds}s" if seconds < 60 else f"{seconds // 60}m {seconds % 60:02}s"
            return (f"● {took}", False) if self.running() else ("", False)
        return (f"✗ {b.summary()}", True) if b.status else (f"✓ {b.summary()}", False)

    def paint_mark(self, p, t, y, row):
        block = getattr(row, "block", None)
        if not block or not (block.started or block.done):
            return
        color = t["accent"] if not block.done else t["ansi"]["red" if block.status else "green"]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(1, y * self.ch + 2, 6, self.ch - 4), 2, 2)
        # Say how it went at the end of the line, when that is worth knowing and there is room.
        note = block.summary() if block.done and (block.status or block.duration >= 1) else ""
        cols = self.screen.columns
        if note and all(row[x].data == " " for x in range(max(0, cols - len(note) - 2), cols)):
            p.setFont(self.fonts[0])
            p.setPen(QColor(color) if block.status else QColor(t["dim"]))
            p.drawText(QPointF(GUTTER + (cols - len(note)) * self.cw, y * self.ch + self.ascent), note)

    def end_flash(self):
        self.flash = False
        self.update()

    # --- keyboard
    def event(self, e):  # keep Tab for the shell instead of focus switching
        if e.type() == e.Type.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.keyPressEvent(e)
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        key, mods = e.key(), e.modifiers()
        ctrl, shift, alt = (bool(mods & m) for m in (Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier))
        if ctrl and 0x80 < key < 0x01000000:
            key = SCAN_LETTERS.get(e.nativeScanCode(), key)
        if self.window().handle_key(e):
            return
        if key in CURSOR_KEYS:
            mod = 1 + shift + 2 * alt + 4 * ctrl
            if mod > 1:
                data = f"\x1b[1;{mod}{CURSOR_KEYS[key]}".encode()
            else:
                data = (("\x1bO" if self.screen.private(1) else "\x1b[") + CURSOR_KEYS[key]).encode()
        elif key in KEYS:
            data = KEYS[key]
        elif ctrl and key == Qt.Key_Space:
            data = b"\0"
        elif ctrl and Qt.Key_At <= key <= Qt.Key_Underscore:
            data = bytes([key & 0x1F])
        else:
            data = e.text().encode()
        if data:
            if alt and key not in CURSOR_KEYS:
                data = b"\x1b" + data
            self.send(data)

    def send(self, data):
        self.to_bottom()
        self.sel, self.blink = None, True
        self.shell.write(data)
        self.update()

    def inputMethodEvent(self, e):
        if e.commitString():
            self.send(e.commitString().encode())
        e.accept()

    def copy(self):
        if self.sel and self.sel_text:
            self.put_clipboard(self.sel_text)

    def put_clipboard(self, text):
        QGuiApplication.clipboard().setText(text)
        lines = text.rstrip("\n").count("\n") + 1
        what = f"{lines} lines" if lines > 1 else f"{len(text)} character" + ("s" if len(text) != 1 else "")
        self.window().toast.say(f"Copied {what}")

    def paste(self, text=None, ask=None):
        """`ask` is for text the user did not just type or see: by default, the clipboard."""
        ask = text is None if ask is None else ask
        text = QGuiApplication.clipboard().text() if text is None else text
        text = text.replace("\r\n", "\r").replace("\n", "\r")
        lines = text.rstrip("\r").count("\r") + 1
        # With bracketed paste the program waits for Enter; without it, each line runs as it arrives.
        if ask and lines > 1 and self.cfg.paste_warning and not self.screen.private(2004):
            self.window().confirm.ask(f"Paste {lines} lines? Each one may run at once.",
                                      lambda: self.paste(text, ask=False), "Paste")
            return
        if self.screen.private(2004):  # bracketed paste
            text = "\x1b[200~" + text.replace("\x1b", "") + "\x1b[201~"
        if text:
            self.send(text.encode())

    # --- mouse
    def cell(self, e):
        x, y = (e.position().x() - GUTTER) / self.cw, int(e.position().y() // self.ch)
        return x, max(0, min(self.screen.lines - 1, y))

    def bidi(self, row):
        """Layout of a row that needs reordering, else None."""
        if not self.cfg.rtl or row is None:
            return None
        cells = tuple(row[x].data for x in range(self.screen.columns))
        return bidi_layout(cells) if rtl.has_rtl("".join(cells)) else None

    def column(self, line, x, boundary=False):
        """Screen position x (in cells) -> column in the text. With `boundary`, the nearest gap between
        characters, as used for selecting."""
        cols = self.screen.columns
        layout = self.bidi(self.screen.line(line))
        if not layout or not 0 <= x < cols:
            return max(0, min(cols, round(x))) if boundary else max(0, min(cols - 1, int(x)))
        i = layout[0][int(x)]
        if not boundary:
            return i
        after = x - int(x) > .5
        return i + (after != (layout[3][i] % 2 == 1))

    def report_mouse(self, e, button, press=True):
        """Forward the mouse to programs that ask for it (htop, vim). Hold Shift to select instead."""
        if e.modifiers() & Qt.ShiftModifier or not (self.screen.private(1000, 1002, 1003) and self.screen.private(1006)):
            return False
        x, y = self.cell(e)
        x = self.column(len(self.screen.history.top) + y, x)
        self.shell.write(f"\x1b[<{button};{x + 1};{y + 1}{'M' if press else 'm'}".encode())
        return True

    BUTTONS = {Qt.LeftButton: 0, Qt.MiddleButton: 1, Qt.RightButton: 2}

    def row_text(self, line):
        row = self.screen.line(line)
        # one character for each column, so that positions in this text are columns
        return "".join(row[x].data[:1] or " " for x in range(self.screen.columns)) if row is not None else ""

    def url_at(self, e):
        x, y = self.cell(e)
        line = len(self.screen.history.top) + y
        x = self.column(line, x)
        for m in URL_RE.finditer(self.row_text(line)):
            if m.start() <= x < m.end():
                return m.group()

    def text_of(self, sel):
        (l0, c0), (l1, c1) = sel
        out = []
        for n in range(l0, l1 + 1):
            row = self.screen.line(n)
            if row is None:
                break
            a, b = (c0 if n == l0 else 0), (c1 if n == l1 else self.screen.columns)
            text = "".join(row[x].data for x in range(a, b))
            joined = n < l1 and self.screen.continues(row, self.screen.columns)
            out.append(text if joined else text.rstrip() + "\n")
        return "".join(out).removesuffix("\n")

    def select(self, a, b):
        self.sel = (min(a, b), max(a, b)) if a != b else None
        self.sel_text = self.text_of(self.sel) if self.sel else ""
        self.update()

    def select_all(self):
        self.to_bottom()
        self.select((0, 0), (len(self.screen.history.top) + self.screen.cursor.y, self.screen.columns))

    def clear_history(self):
        self.to_bottom()
        self.screen.history.top.clear()
        self.sel = None
        self.update()

    def reset_terminal(self):
        self.screen.reset()
        self.screen.saved = None
        self.sel = None
        self.shell.write(b"\x0c")  # ask the shell to redraw its prompt
        self.update()

    def set_scrollback(self, lines):
        self.to_bottom()
        history = self.screen.history
        self.screen.history = history._replace(top=deque(history.top, maxlen=lines),
                                               bottom=deque(history.bottom, maxlen=lines), size=lines)
        self.sel = None
        self.update()

    def scroll_lines(self, delta):
        """Negative is up, into the history."""
        self.screen.scroll_to(len(self.screen.history.top) + delta)
        self.update()

    def reveal(self, line):
        top = len(self.screen.history.top)
        if not top <= line < top + self.screen.lines:
            self.screen.scroll_to(line - self.screen.lines // 2)
        self.update()

    def find(self, needle):
        """All matches, oldest first, as selections."""
        self.to_bottom()
        if not needle:
            return []
        pattern = re.compile(re.escape(needle.replace(rtl.ZWNJ, "")), re.IGNORECASE)
        return [((n, m.start()), (n, m.end()))
                for n in range(len(self.screen.history.top) + self.screen.lines)
                for m in pattern.finditer(self.row_text(n))]

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        data = e.mimeData()
        if data.hasUrls():
            self.paste("".join(shlex.quote(u.toLocalFile() or u.toString()) + " " for u in data.urls()))
        else:
            self.paste(data.text())
        self.setFocus()

    def mousePressEvent(self, e):
        self.focused.emit(self)
        if e.position().x() < GUTTER:  # a command mark
            block = getattr(self.screen.buffer[self.cell(e)[1]], "block", None)
            if block and (block.started or block.done):
                self.window().block_menu(e.globalPosition().toPoint(), self, block)
                return
        if e.button() in self.BUTTONS and self.report_mouse(e, self.BUTTONS[e.button()]):
            return
        if e.button() == Qt.RightButton:
            self.window().context_menu(e.globalPosition().toPoint(), self.url_at(e))
            return
        if e.button() == Qt.MiddleButton:
            self.paste(QGuiApplication.clipboard().text(QGuiApplication.clipboard().Mode.Selection), ask=True)
        if e.button() != Qt.LeftButton:
            return
        if self.screen.history.bottom and self.latest_button().contains(e.position()):
            self.to_bottom()
            self.update()
            return
        url = self.url_at(e)
        if url and e.modifiers() & Qt.ControlModifier:
            QDesktopServices.openUrl(QUrl(url))
            return
        now = time.monotonic()
        self.clicks = self.clicks % 3 + 1 if now - self.click_at < .4 else 1
        self.click_at = now
        x, y = self.cell(e)
        line = y + len(self.screen.history.top)
        if self.clicks == 1:
            self.anchor = line, self.column(line, x, boundary=True)
            self.select(self.anchor, self.anchor)
        elif self.clicks == 2:  # word
            at = self.column(line, x)
            for m in re.finditer(r"[\w.@~+\-/:%\u0600-\u06ff]+", self.row_text(line)):
                if m.start() <= at < m.end():
                    self.select((line, m.start()), (line, m.end()))
        else:  # whole line
            self.select((line, 0), (line, self.screen.columns))

    mouseDoubleClickEvent = mousePressEvent

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            if self.screen.private(1002, 1003) and self.report_mouse(e, 32):
                return
            if self.clicks == 1 and self.anchor:
                x, y = self.cell(e)
                line = y + len(self.screen.history.top)
                self.drag_x = self.column(line, x, boundary=True)
                self.select(self.anchor, (line, self.drag_x))
                pos = e.position().y()
                self.drag_step = -1 if pos < 0 else 1 if pos > self.height() else 0
                if self.drag_step and not self.screen.saved:
                    self.drag_timer.start()
                else:
                    self.drag_timer.stop()
        else:
            self.hover_link(e)
            on_button = self.screen.history.bottom and self.latest_button().contains(e.position())
            self.setCursor(Qt.PointingHandCursor if self.link or on_button else Qt.IBeamCursor)

    def hover_link(self, e):
        link = None
        if e.modifiers() & Qt.ControlModifier:
            x, y = self.cell(e)
            line = len(self.screen.history.top) + y
            at = self.column(line, x)
            link = next(((line, m.start(), m.end()) for m in URL_RE.finditer(self.row_text(line))
                         if m.start() <= at < m.end()), None)
        self.set_link(link)

    def set_link(self, link):
        if link != self.link:
            self.link = link
            self.update()

    def leaveEvent(self, _):
        self.set_link(None)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Control:
            self.set_link(None)

    def latest_button(self):
        """Shown while scrolled back: returns to the newest output."""
        return QRectF(self.width() - 112, self.height() - 34, 100, 28)

    def drag_scroll(self):
        """Keep selecting while the mouse is held above or below the text."""
        self.scroll_lines(self.drag_step)
        row = 0 if self.drag_step < 0 else self.screen.lines - 1
        self.select(self.anchor, (len(self.screen.history.top) + row, self.drag_x))

    def mouseReleaseEvent(self, e):
        self.drag_timer.stop()
        if e.button() in self.BUTTONS and self.report_mouse(e, self.BUTTONS[e.button()], False):
            return
        clip = QGuiApplication.clipboard()
        if self.sel and clip.supportsSelection():
            clip.setText(self.sel_text, clip.Mode.Selection)

    def to_bottom(self):
        while self.screen.history.position < self.screen.history.size and self.screen.history.bottom:
            self.screen.next_page()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier and e.modifiers() & Qt.ShiftModifier:
            delta = e.angleDelta().y() or e.angleDelta().x()
            if delta:
                self.window().step_opacity(.05 if delta > 0 else -.05)
            return
        up = e.angleDelta().y() > 0
        if not e.angleDelta().y() or self.report_mouse(e, 64 if up else 65):
            return
        if self.screen.saved:  # in less, man, vim: scroll the program
            self.shell.write(((b"\x1bO" if self.screen.private(1) else b"\x1b[") + (b"A" if up else b"B")) * 3)
        else:
            (self.screen.prev_page if up else self.screen.next_page)()
        self.update()

    def resizeEvent(self, _):
        # Rewrapping a long scrollback takes a moment: while a window edge is being dragged, wait for a pause.
        if len(self.screen.history.top) > 1000:
            self.fit_timer.start()
        else:
            self.fit()

    # --- painting
    def draw_text(self, p, x, y, text, fg, font):
        p.setFont(self.fonts[font])
        glow = self.cfg.theme["glow"]
        if glow:
            p.setPen(alpha(fg, glow))
            for dx, dy in ((-1.2, 0), (1.2, 0), (0, -1.2), (0, 1.2)):
                p.drawText(QPointF(x * self.cw + dx, y * self.ch + self.ascent + dy), text)
        p.setPen(fg)
        p.drawText(QPointF(x * self.cw, y * self.ch + self.ascent), text)

    def paint_row(self, p, y, row, base):
        cols, hl, git = self.screen.columns, {}, {}
        if self.cfg.highlight and not self.screen.saved:
            # One character per column: a cell may also hold a half space.
            line = "".join((row[x].data or " ")[0] for x in range(cols))
            hl, git = highlight(line), git_highlight(line)
        layout = self.bidi(row)
        where = layout[2] if layout else range(cols)  # column on screen of each column of text
        runs, x = [], 0  # [column, text, fg, font]; neighbours in the same style are drawn together
        chips = []  # [first column, end, background]
        while x < cols:
            c = row[x]
            wide = x + 1 < cols and row[x + 1].data == ""
            fg_name, font = c.fg, c.bold | c.italics << 1 | c.underscore << 2 | c.strikethrough << 3
            if found := tint(c, x, hl, git):
                fg_name, under = found
                font |= under << 2
            fg, bg = self.color(fg_name, "fg"), self.color(c.bg, "bg")
            if c.reverse:
                fg, bg = bg, fg
            at = min(where[x], where[x + 1]) if wide else where[x]
            if c.bg in CHIPS and not c.reverse:
                if chips and chips[-1][1:] == [at, c.bg]:
                    chips[-1][1] += 1 + wide
                else:
                    chips.append([at, at + 1 + wide, c.bg])
            elif c.reverse or c.bg != "default":
                p.fillRect(QRectF(at * self.cw, y * self.ch, self.cw * (1 + wide) + .4, self.ch), bg)
            text = layout[1][x] if layout else c.data.rstrip(rtl.ZWNJ)
            simple = len(text) == 1 and " " <= text <= "~"
            if simple and runs and runs[-1][4] and runs[-1][2:4] == [fg, font] and runs[-1][0] + len(runs[-1][1]) == at:
                runs[-1][1] += text
            elif text.strip() or font & 12 and text:
                runs.append([at, text, fg, font, simple])
            x += 1 + wide
        if chips:
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            for start, end, name in chips:
                p.setBrush(self.color(name, "bg"))
                p.drawRoundedRect(QRectF(start * self.cw, y * self.ch + 1, (end - start) * self.cw, self.ch - 2), 7, 7)
            p.restore()
        if self.sel:
            (l0, c0), (l1, c1) = self.sel
            n = base + y
            if l0 <= n <= l1:
                a, b = (c0 if n == l0 else 0), (c1 if n == l1 else cols)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(self.cfg.theme["sel"]))
                spans = []  # reordered text can be selected in several pieces
                for v in sorted(where[i] for i in range(a, b)):
                    if spans and spans[-1][1] == v:
                        spans[-1][1] += 1
                    else:
                        spans.append([v, v + 1])
                for left, right in spans:
                    p.drawRoundedRect(QRectF(left * self.cw, y * self.ch, (right - left) * self.cw, self.ch), 3, 3)
        for x, text, fg, font, _ in runs:
            if text in BLOCKS:
                left, top, right, bottom = BLOCKS[text]
                p.fillRect(QRectF((x + left) * self.cw, (y + top) * self.ch,
                                  (right - left) * self.cw + .4, (bottom - top) * self.ch), fg)
            elif text in ICONS:
                icon, left = ICONS[text]
                p.save()
                p.setRenderHint(QPainter.Antialiasing)
                p.translate((x + .5) * self.cw, y * self.ch + self.ch / 2)
                p.scale(self.ch / 22, self.ch / 22)  # the icons are sized for the 28 high status bar
                p.translate(left, -14)
                icon(p, 0, fg)
                p.restore()
            elif rtl.has_rtl(text):
                self.draw_joined(p, x, y, text, fg, font)
            else:
                self.draw_text(p, x, y, text, fg, font)

    def draw_joined(self, p, x, y, text, fg, font):
        """An Arabic-script glyph, stretched to fill its cell exactly so that neighbours connect."""
        cells = 1
        if text in rtl.LIGATURE_GLYPHS:  # lam-alef covers this cell and the one to its left
            x, cells = x - 1, 2
        p.save()
        p.setFont(self.rtl_fonts[font])
        advance = QFontMetricsF(p.font()).horizontalAdvance(text[0]) or self.cw
        p.translate(x * self.cw, y * self.ch + self.ascent)
        p.scale((cells * self.cw + .6) / advance, 1)  # a hair of overlap hides seams
        p.setPen(fg)
        p.drawText(QPointF(0, 0), text)
        p.restore()

    def update(self, *area):
        """Remember what changed. The window's own repaints (for animation) do not come through here."""
        self.dirty += QRect(*area) if len(area) == 4 else area[0] if area else self.rect()
        super().update(*area)

    def paintEvent(self, e):
        if not self.window().animating():
            self.cache = None
            self.paint_content(QPainter(self), e.rect())
            return
        ratio = self.devicePixelRatioF()
        if self.cache is None or self.cache.size() != self.size() * ratio:
            self.cache = QPixmap(self.size() * ratio)
            self.cache.setDevicePixelRatio(ratio)
            self.cache.fill(Qt.transparent)
            self.dirty = QRegion(self.rect())
        if not self.dirty.isEmpty():
            area = self.dirty.boundingRect()
            p = QPainter(self.cache)
            p.setClipRect(area)
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(area, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            self.paint_content(p, area)
            p.end()
            self.dirty = QRegion()
        QPainter(self).drawPixmap(0, 0, self.cache)

    def paint_content(self, p, area):
        t, s = self.cfg.theme, self.screen
        p.setRenderHint(QPainter.Antialiasing)
        first = max(0, area.top() // self.ch)
        last = min(s.lines - 1, area.bottom() // self.ch)
        if t["backdrop"] == "rules":
            p.setPen(QPen(alpha(t["accent"], 38), 1))
            for y in range(first, last + 1):
                p.drawLine(QPointF(0, (y + 1) * self.ch - .5), QPointF(self.width(), (y + 1) * self.ch - .5))
        base = len(s.history.top)
        if not s.saved:
            for y in range(first, last + 1):
                self.paint_mark(p, t, y, s.buffer[y])
        p.translate(GUTTER, 0)
        for y in range(first, last + 1):
            self.paint_row(p, y, s.buffer[y], base)
        if not s.history.bottom and not s.cursor.hidden:
            self.paint_cursor(p, t)
        if self.link and first <= self.link[0] - base <= last:
            y, row = self.link[0] - base, s.buffer[self.link[0] - base]
            layout = self.bidi(row)
            for x in range(*self.link[1:]):
                v = layout[2][x] if layout else x
                p.fillRect(QRectF(v * self.cw, (y + 1) * self.ch - 2, self.cw, 1.5), QColor(t["accent"]))
        p.resetTransform()
        if t["backdrop"] == "crt":
            for y in range(area.top() // 3 * 3, area.bottom() + 1, 3):
                p.fillRect(0, y, self.width(), 1, QColor(0, 0, 0, 70))
        if self.dimmed and self.cfg.dim:
            p.fillRect(self.rect(), alpha(t["bg"], 105))
        if self.flash:
            p.fillRect(self.rect(), alpha(t["accent"], 38))
        if s.history.bottom:  # scroll indicator
            total = base + s.lines + len(s.history.bottom)
            size = max(24, self.height() * s.lines / total)
            p.setPen(Qt.NoPen)
            wide = 7 if t.get("chrome") == "mac" else 4
            p.setBrush(alpha(t["dim"], 160) if wide == 7 else alpha(t["accent"], 170))
            p.drawRoundedRect(QRectF(self.width() - wide, (self.height() - size) * base / (total - s.lines), wide, size),
                              wide / 2, wide / 2)
            button = self.latest_button()
            p.setPen(QPen(alpha(t["accent"], 180), 1))
            p.setBrush(QColor(t["bar"]))
            p.drawRoundedRect(button, 14, 14)
            p.setFont(label_font(9))
            p.setPen(QColor(t["fg"]))
            p.drawText(button, Qt.AlignCenter, "↓ Latest")

    def paint_cursor(self, p, t):
        s, cur = self.screen, self.screen.cursor
        x = min(cur.x, s.columns - 1)
        layout = self.bidi(s.buffer[cur.y])
        text = s.buffer[cur.y][x].data
        if layout:
            x, text = layout[2][x], layout[1][x]
        r, col = QRectF(x * self.cw, cur.y * self.ch, self.cw, self.ch), QColor(t["cursor"])
        if not self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(col, 1))
            p.drawRect(r.adjusted(.5, .5, -.5, -.5))
        elif self.blink:
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            shape = self.cfg.cursor or t["cursor_shape"]
            if shape == "beam":
                p.drawRoundedRect(QRectF(r.x(), r.y() + 1, 2.4, r.height() - 2), 1.2, 1.2)
            elif shape == "underline":
                p.drawRect(QRectF(r.x(), r.bottom() - 3, r.width(), 3))
            else:
                p.drawRoundedRect(r, 2, 2)
                if text.strip():
                    bold = int(s.buffer[cur.y][min(cur.x, s.columns - 1)].bold)
                    if rtl.has_rtl(text):
                        self.draw_joined(p, x, cur.y, text, QColor(t["bg"]), bold)
                    else:
                        p.setFont(self.fonts[bold])
                        p.setPen(QColor(t["bg"]))
                        p.drawText(QPointF(r.x(), r.y() + self.ascent), text)

    def focusInEvent(self, _):
        self.focused.emit(self)
        self.update()

    def focusOutEvent(self, _):
        self.update()


# ---------- Window chrome ----------
class TitleBar(QWidget):
    """Tabs and window buttons, all painted here. Add your own button to BUTTONS."""

    BUTTONS = ("menu", "themes", "min", "max", "close")
    TIPS = {"menu": ("Menu", None), "themes": ("Themes and transparency", "themes"), "new": ("New tab", "new_tab"),
            "min": ("Minimize", None), "max": ("Maximize", None), "close": ("Close window", "close_window")}

    def __init__(self, win):
        super().__init__(win)
        self.win, self.hover, self.press = win, None, None
        self.setFixedHeight(40)
        self.setMouseTracking(True)
        self.editor = QLineEdit(self)  # for renaming a tab
        self.editor.hide()
        self.editor.returnPressed.connect(lambda: self.end_rename(True))
        self.editor.editingFinished.connect(lambda: self.end_rename(False))
        self.editor.installEventFilter(self)

    LIGHTS = ("close", "min", "max")  # the window buttons of a mac theme, left to right

    @property
    def mac(self):
        return self.win.cfg.theme.get("chrome") == "mac"

    def names(self):
        """The buttons on show."""
        if not self.mac:
            return self.BUTTONS
        return self.LIGHTS + tuple(n for n in self.BUTTONS if n not in self.LIGHTS)

    def button_rect(self, name):
        if self.mac:
            if name in self.LIGHTS:
                return QRectF(10 + self.LIGHTS.index(name) * 20, 10, 20, 20)
            return QRectF(self.width() - (40 if name == "themes" else 72), 6, 28, 28)
        i = len(self.BUTTONS) - self.BUTTONS.index(name)
        return QRectF(self.width() - 8 - i * 32, 6, 28, 28)

    def lone(self):
        """A mac window with one tab shows a plain title instead of a tab."""
        return self.mac and len(self.win.tabs) == 1

    def tab_rects(self):
        if self.lone():
            return [QRectF(110, 6, max(60, self.width() - 220), 28)]
        if self.mac:  # equal shares of everything between the buttons
            width = (self.width() - 80 - 110) / len(self.win.tabs)
            return [QRectF(78 + i * width, 7, width, 26) for i in range(len(self.win.tabs))]
        room = self.button_rect(self.BUTTONS[0]).left() - 40 - 32 - 36  # keep some space to drag by
        width = min(210, room / len(self.win.tabs))
        return [QRectF(40 + i * width, 6, width - 3, 28) for i in range(len(self.win.tabs))]

    def plus_rect(self):
        if self.mac:
            return QRectF(self.width() - 104, 6, 28, 28)
        return QRectF(self.tab_rects()[-1].right() + 4, 6, 28, 28)

    def close_rect(self, tab):
        if self.mac:
            return QRectF(tab.left() + 4, tab.center().y() - 9, 18, 18)
        return QRectF(tab.right() - 23, tab.top() + 5, 18, 18)

    def hit(self, pos):
        """-> button name, "new", ("tab", i), ("x", i) or None"""
        for name in self.names():
            if self.button_rect(name).contains(pos):
                return name
        if self.plus_rect().contains(pos):
            return "new"
        if self.lone():
            return None  # the title drags the window
        for i, r in enumerate(self.tab_rects()):
            if r.contains(pos):
                return ("x" if r.width() > 60 and self.close_rect(r).contains(pos) else "tab", i)

    def mousePressEvent(self, e):
        hit = self.hit(e.position())
        if isinstance(hit, tuple):
            kind, i = hit
            if e.button() == Qt.RightButton:
                self.win.tab_menu(e.globalPosition().toPoint(), i)
            elif e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and kind == "x"):
                self.win.close_tab(self.win.tabs[i])
            elif e.button() == Qt.LeftButton:
                self.win.select_tab(i)
                self.press = self.win.tabs[i]
        elif e.button() == Qt.RightButton and self.lone() and self.tab_rects()[0].contains(e.position()):
            self.win.tab_menu(e.globalPosition().toPoint(), 0)
        elif e.button() != Qt.LeftButton:
            return
        elif hit == "menu":
            self.win.context_menu(self.mapToGlobal(self.button_rect("menu").bottomLeft().toPoint()))
        elif hit:
            {"new": self.win.new_tab, "themes": self.win.open_picker, "min": self.win.showMinimized,
             "max": self.win.toggle_max, "close": self.win.close}[hit]()
        else:
            self.win.drag()

    def mouseReleaseEvent(self, _):
        self.press = None

    def mouseDoubleClickEvent(self, e):
        hit = self.hit(e.position())
        if hit is None:
            self.win.toggle_max()
        elif isinstance(hit, tuple) and hit[0] == "tab":
            self.start_rename(hit[1])
        else:
            self.mousePressEvent(e)

    def start_rename(self, i):
        t = self.win.cfg.theme
        self.renaming = self.win.tabs[i]
        self.editor.setStyleSheet(f"background:{t['bg']}; color:{t['fg']}; border:1px solid {t['accent']};"
                                  "border-radius:7px; padding:0 8px;")
        self.editor.setGeometry(self.tab_rects()[i].toRect())
        self.editor.setText(self.renaming.label())
        self.editor.selectAll()
        self.editor.show()
        self.editor.setFocus()

    def end_rename(self, keep):
        if self.editor.isVisible():
            if keep:
                self.renaming.name = self.editor.text().strip()  # empty = automatic again
            self.editor.hide()
            self.win.term.setFocus()
            self.win.refresh_titles()

    def eventFilter(self, obj, e):
        if obj is self.editor and e.type() == e.Type.KeyPress and e.key() == Qt.Key_Escape:
            self.end_rename(False)
            return True
        return False

    def mouseMoveEvent(self, e):
        self.hover = self.hit(e.position())
        if self.press in self.win.tabs and e.buttons() & Qt.LeftButton and isinstance(self.hover, tuple):
            self.win.move_tab(self.hover[1] - self.win.tabs.index(self.press))  # drag to reorder
        tip = self.tip(self.hover)
        if tip != self.toolTip():
            t = self.win.cfg.theme
            self.setStyleSheet(f"QToolTip {{ background:{t['bar']}; color:{t['fg']};"
                               f" border:1px solid {t['accent']}; padding:4px 8px; }}")
            self.setToolTip(tip)
        self.update()

    def tip(self, hit):
        if isinstance(hit, tuple):
            tab = self.win.tabs[hit[1]]
            folder = tab.current.shell.info()[0]
            return f"{tab.label()}\n{folder}"
        if hit not in self.TIPS:
            return ""
        text, action = self.TIPS[hit]
        keys = action and self.win.key_label(action)
        return f"{text} ({keys})" if keys else text

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def paint_mac(self, p, t):
        hovering, active = self.hover in self.LIGHTS, self.win.in_use()
        for name in self.LIGHTS:
            mac.light(p, t, self.button_rect(name).center(), name, hovering, active)
        rects = self.tab_rects()
        if not self.lone():  # one rounded track holding the tabs
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 60) if mac.is_dark(t) else QColor(0, 0, 0, 20))
            p.drawRoundedRect(rects[0].united(rects[-1]), 8, 8)
        for i, r in enumerate(rects):
            self.paint_mac_tab(p, t, i, r)
        for name in ("new", *(n for n in self.BUTTONS if n not in self.LIGHTS)):
            r = self.plus_rect() if name == "new" else self.button_rect(name)
            if self.hover == name:
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(t["fg"], 28))
                p.drawRoundedRect(r, 6, 6)
            p.setPen(QPen(QColor(t["dim"]), 1.5, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            c = r.center()
            if name == "new":
                p.drawLine(c + QPointF(-5, 0), c + QPointF(5, 0))
                p.drawLine(c + QPointF(0, -5), c + QPointF(0, 5))
            elif name == "menu":
                for dy in (-4, 0, 4):
                    p.drawLine(c + QPointF(-5.5, dy), c + QPointF(5.5, dy))
            else:  # two sliders
                for dy, knob in ((-3.5, 2), (3.5, -2)):
                    p.drawLine(c + QPointF(-6, dy), c + QPointF(6, dy))
                    p.setBrush(QColor(t["bar"]))
                    p.drawEllipse(c + QPointF(knob, dy), 2.2, 2.2)

    def paint_mac_tab(self, p, t, i, r):
        tab, hover = self.win.tabs[i], self.hover in (("tab", i), ("x", i))
        current, lone = i == self.win.index, self.lone()
        if not lone:
            if current:  # the chosen tab is raised
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 45))
                p.drawRoundedRect(r.adjusted(2, 3, -2, -1), 6, 6)
                p.setBrush(QColor("#5a5a5e" if mac.is_dark(t) else "#ffffff"))
                p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 6, 6)
            elif i and i - 1 != self.win.index:
                p.setPen(QPen(alpha(t["dim"], 80), 1))
                p.drawLine(QPointF(r.left(), r.top() + 7), QPointF(r.left(), r.bottom() - 7))
        right = r.right() - 10
        dot, spot = None, QPointF(right - 4, r.center().y())
        if tab.alert == "bell":
            dot = t["cursor"]
        elif any(v.running() for v in tab.views()):
            p.setPen(QPen(QColor(t["dim"]), 1.8, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            turn = int(time.monotonic() * 360) % 360
            p.drawArc(QRectF(spot.x() - 4, spot.y() - 4, 8, 8), -turn * 16, 270 * 16)
        elif tab.result is not None:
            dot = "#ff5f57" if tab.result else "#28c840"
        elif tab.alert:
            dot = t["accent"]
        if dot:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(dot))
            p.drawEllipse(spot, 3.2, 3.2)
        room = r.adjusted(26, 0, -26, 0)
        p.setFont(label_font(9, current or lone))
        p.setPen(QColor(t["fg"] if current and self.win.in_use() else t["dim"]))
        text = QFontMetricsF(p.font()).elidedText(tab.label(), Qt.ElideRight, max(0, room.width()))
        p.drawText(room, Qt.AlignCenter, text)
        if hover and not lone:
            c = self.close_rect(r)
            if self.hover == ("x", i):
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(t["fg"], 40))
                p.drawRoundedRect(c, 4, 4)
            p.setPen(QPen(QColor(t["fg"]), 1.3, Qt.SolidLine, Qt.RoundCap))
            mid = c.center()
            p.drawLine(mid + QPointF(-3, -3), mid + QPointF(3, 3))
            p.drawLine(mid + QPointF(-3, 3), mid + QPointF(3, -3))

    def paint_tab(self, p, t, i, r):
        tab, hover = self.win.tabs[i], self.hover in (("tab", i), ("x", i))
        current = i == self.win.index
        p.setPen(QPen(alpha(t["accent"], 110), 1) if current else Qt.NoPen)
        p.setBrush(alpha(t["accent"], 40) if current else alpha(t["dim"], 45 if hover else 20))
        p.drawRoundedRect(r, 7, 7)
        left = r.left() + 10
        dot, spot = None, QPointF(left + 2, r.center().y())
        if tab.alert == "bell":
            dot = t["cursor"]
        elif any(v.running() for v in tab.views()):
            p.setPen(QPen(QColor(t["accent"]), 1.8, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            turn = int(time.monotonic() * 360) % 360
            p.drawArc(QRectF(spot.x() - 4, spot.y() - 4, 8, 8), -turn * 16, 270 * 16)
            left += 13
        elif tab.result is not None:
            dot = t["ansi"]["red" if tab.result else "green"]
        elif tab.alert:
            dot = t["accent2"]
        if dot:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(dot))
            p.drawEllipse(spot, 3, 3)
            left += 11
        closable = r.width() > 60
        room = max(0, r.right() - (26 if closable else 4) - left)
        p.setFont(label_font(9, current))
        p.setPen(QColor(t["fg"] if current else t["dim"]))
        text = QFontMetricsF(p.font()).elidedText(tab.label(), Qt.ElideRight, room)
        p.drawText(QRectF(left, r.top(), room, r.height()), Qt.AlignVCenter, text)
        if closable and (current or hover):
            c = self.close_rect(r)
            if self.hover == ("x", i):
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(t["ansi"]["red"], 70))
                p.drawRoundedRect(c, 5, 5)
            p.setPen(QPen(QColor(t["fg"]), 1.3, Qt.SolidLine, Qt.RoundCap))
            m = c.center()
            p.drawLine(m + QPointF(-3, -3), m + QPointF(3, 3))
            p.drawLine(m + QPointF(-3, 3), m + QPointF(3, -3))

    def paintEvent(self, _):
        p, t = QPainter(self), self.win.cfg.theme
        p.setRenderHint(QPainter.Antialiasing)
        if self.mac:
            self.paint_mac(p, t)
            return
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["accent"]))
        p.drawPolygon(star(22, 20, 7))
        for i, r in enumerate(self.tab_rects()):
            self.paint_tab(p, t, i, r)
        for name in (*self.BUTTONS, "new"):
            r = self.plus_rect() if name == "new" else self.button_rect(name)
            on = self.hover == name
            if on:
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(t["ansi"]["red"] if name == "close" else t["accent"], 60))
                p.drawRoundedRect(r, 7, 7)
            p.setPen(QPen(QColor(t["fg"] if on else t["dim"]), 1.5, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            c = r.center()
            if name == "min":
                p.drawLine(c + QPointF(-5, 0), c + QPointF(5, 0))
            elif name == "max":
                p.drawRoundedRect(QRectF(c.x() - 5, c.y() - 5, 10, 10), 2, 2)
            elif name == "close":
                p.drawLine(c + QPointF(-4.5, -4.5), c + QPointF(4.5, 4.5))
                p.drawLine(c + QPointF(-4.5, 4.5), c + QPointF(4.5, -4.5))
            elif name == "new":
                p.drawLine(c + QPointF(-5, 0), c + QPointF(5, 0))
                p.drawLine(c + QPointF(0, -5), c + QPointF(0, 5))
            elif name == "menu":
                for dy in (-4, 0, 4):
                    p.drawLine(c + QPointF(-5.5, dy), c + QPointF(5.5, dy))
            else:
                p.setPen(Qt.NoPen)
                for dx, col in ((-6, t["accent"]), (0, t["accent2"]), (6, t["cursor"])):
                    p.setBrush(QColor(col))
                    p.drawEllipse(c + QPointF(dx, 0), 2.6, 2.6)


class StatusBar(QWidget):
    """Folder and git branch on the left; program, size and clock on the right."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.state = win, None
        self.path_right = 0  # where the folder name ends; it can be clicked
        self.setMouseTracking(True)
        self.setFixedHeight(28)
        self.timer = QTimer(self, interval=700)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def refresh(self):
        Shell.reap()
        self.win.save_session()  # also now and then, in case the session ends without closing
        s = self.win.term.screen
        titles = tuple(t.label() for t in self.win.tabs)
        state = (*self.win.term.shell.info(), f"{s.columns}×{s.lines}", time.strftime("%H:%M"), titles,
                 self.win.term.status_text())
        if any(v.running() for v in self.win.views()) and self.win.isVisible():
            if not self.win.spin_timer.isActive():
                self.win.spin_timer.start()
        elif self.win.spin_timer.isActive():
            self.win.spin_timer.stop()
            self.win.bar.update()
        if state != self.state:
            self.state = state
            self.update()
            self.win.bar.update()
            self.win.setWindowTitle(self.win.title())

    def paintEvent(self, _):
        if not self.state:
            return
        p, t = QPainter(self), self.win.cfg.theme
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(label_font(9))
        fm = QFontMetricsF(p.font())
        path, branch, program, size, clock, _, (result, failed) = self.state
        right = self.width() - 18.0
        outcome = t["ansi"]["red"] if failed else t["accent"] if result.startswith("●") else t["ansi"]["green"]
        for text, col in ((clock, t["fg"]), (size, t["dim"]), (program, t["accent"]), (result, outcome)):
            if not text:
                continue
            right -= fm.horizontalAdvance(text)
            p.setPen(QColor(col))
            p.drawText(QRectF(right, 0, 400, 28), Qt.AlignVCenter, text)
            right -= 18
        branch = fm.elidedText(branch, Qt.ElideRight, 180)
        branch_w = fm.horizontalAdvance(branch) + 38 if branch else 0
        self.path_right = self.paint_path(p, t, path, right - 18 - branch_w) if path else 0
        if branch:
            x = self.path_right + 8 if path else 10
            col = QColor(t["accent2"])
            self.paint_chip(p, QRectF(x, 4, branch_w - 4, 20), alpha(col, 34))
            x += 10
            branch_icon(p, x, col)
            p.setPen(col)
            p.drawText(QRectF(x + 13, 0, 200, 28), Qt.AlignVCenter, branch)

    def paint_chip(self, p, r, fill):
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(r, 7, 7)

    def paint_path(self, p, t, path, room):
        """The folder as a chip: an icon, the folders above in grey and this one in bold. -> where it ends"""
        plain, bold = p.font(), QFont(p.font())
        bold.setBold(True)
        fm, bfm = QFontMetricsF(plain), QFontMetricsF(bold)
        parts = [part for part in path.split("/") if part] or ["/"]
        if path.startswith("/") and parts != ["/"]:
            parts.insert(0, "/")
        *above, here = parts
        gap = fm.horizontalAdvance("›") + 12
        room = max(30, room - 10 - 38)  # the chip's place and its padding with the icon

        def width():
            return sum(fm.horizontalAdvance(a) + gap for a in above) + bfm.horizontalAdvance(here)

        while width() > room and above and above != ["…"]:  # the middle goes first: keep where it starts
            above[:2 if above[0] == "…" else 1] = ["…"]
        if width() > room:
            above = []
            here = bfm.elidedText(here, Qt.ElideMiddle, room)
        end = 10 + 38 + width()
        self.paint_chip(p, QRectF(10, 4, end - 10, 20), alpha(t["fg"], 20))
        folder_icon(p, 19, QColor(t["accent"]))
        x = 39.0
        for part in above:
            p.setPen(QColor(t["dim"]))
            p.drawText(QRectF(x, 0, 500, 28), Qt.AlignVCenter, part)
            x += fm.horizontalAdvance(part)
            p.setPen(alpha(t["dim"], 150))
            p.drawText(QRectF(x, 0, gap, 27), Qt.AlignCenter, "›")
            x += gap
        p.setFont(bold)
        p.setPen(QColor(t["fg"]))
        p.drawText(QRectF(x, 0, 900, 28), Qt.AlignVCenter, here)
        p.setFont(plain)
        return end

    def on_path(self, pos):
        return 14 <= pos.x() <= self.path_right + 4

    def mouseMoveEvent(self, e):
        edges = self.win.edges(e.position() + QPointF(self.pos()))  # its lower edge is the window's
        over = not edges and self.on_path(e.position())
        self.setCursor(Qt.PointingHandCursor if over else self.win.edge_cursor(edges))
        self.setToolTip("Click to copy or open this folder" if over else "")

    def mousePressEvent(self, e):
        folder = self.win.term.shell.cwd()
        if self.win.edges(e.position() + QPointF(self.pos())) or not (self.on_path(e.position()) and folder):
            e.ignore()  # resizing the window
            return
        items = [("Copy path", "", lambda: self.win.term.put_clipboard(folder), True),
                 ("Open in file manager", "",
                  lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)), True)]
        menu = self.win.build_menu(items=items)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(e.globalPosition().toPoint())


class ThemePicker(QWidget):
    """Themes and transparency. Hover or Up/Down preview a theme; click or Enter keeps it, Esc goes back.
    Transparency (slider or Left/Right) applies at once; double-click the slider for the theme's own value."""

    ROW = 46
    TOP = 58  # height of the transparency slider above the themes

    def __init__(self, win):
        super().__init__(win)
        self.win, self.ids, self.dragging = win, list(THEMES), False
        self.first, self.visible = 0, len(self.ids)  # the list scrolls in small windows
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.hide()

    def open(self):
        self.before, self.ids = self.win.cfg.theme_id, list(THEMES)
        width = min(370, self.win.width() - 24)
        self.visible = max(1, min(len(self.ids), (self.win.panel_room() - self.TOP - 16) // self.ROW))
        height = self.TOP + self.visible * self.ROW + 16
        self.setGeometry(self.win.width() - width - 12, self.win.panel_y(height), width, height)
        self.first = 0
        self.scroll(self.ids.index(self.before) - self.visible // 2)
        self.show()
        self.raise_()
        self.setFocus()

    def scroll(self, first):
        self.first = max(0, min(len(self.ids) - self.visible, first))
        self.update()

    def wheelEvent(self, e):
        if e.angleDelta().y():
            self.scroll(self.first + (-1 if e.angleDelta().y() > 0 else 1))

    def finish(self, keep):
        if self.isVisible():
            self.dragging = False
            self.win.set_theme(self.win.cfg.theme_id if keep else self.before, save=True)
            self.hide()
            self.win.term.setFocus()

    def keyPressEvent(self, e):
        step = {Qt.Key_Down: 1, Qt.Key_Up: -1}.get(e.key())
        if step:
            i = self.ids.index(self.win.cfg.theme_id) + step
            i %= len(self.ids)
            self.win.set_theme(self.ids[i])
            self.scroll(min(i, max(self.first, i - self.visible + 1)))  # keep the choice in view
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finish(True)
        elif e.key() == Qt.Key_Escape:
            self.finish(False)
        elif e.key() in (Qt.Key_Left, Qt.Key_Right):  # right = more transparent
            self.win.step_opacity(.05 if e.key() == Qt.Key_Left else -.05)

    def track(self):
        return QRectF(18, 36, self.width() - 36, 6)

    def slide(self, x):
        track = self.track()
        part = max(0, min(1, (x - track.left()) / track.width()))  # 0 = solid
        self.win.set_opacity(1 - round(part * (1 - MIN_OPACITY) * 100) / 100)

    def row_at(self, e):
        if e.position().y() < self.TOP:
            return None
        row = int((e.position().y() - self.TOP) // self.ROW)
        return self.ids[self.first + row] if 0 <= row < self.visible else None

    def mouseReleaseEvent(self, _):
        self.dragging = False

    def mouseDoubleClickEvent(self, e):
        if e.position().y() < self.TOP:
            self.win.set_opacity(None)
        else:
            self.mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.dragging:
            self.slide(e.position().x())
            return
        theme = self.row_at(e)
        if theme and theme != self.win.cfg.theme_id:
            self.win.set_theme(theme)

    def mousePressEvent(self, e):
        if e.position().y() < self.TOP:
            self.dragging = True
            self.slide(e.position().x())
        elif self.row_at(e):
            self.win.set_theme(self.row_at(e))
            self.finish(True)

    def focusOutEvent(self, _):
        self.finish(False)

    def paintEvent(self, _):
        p, t = QPainter(self), self.win.cfg.theme
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(mac.edge(t, alpha(t["accent"], 120)), 1))
        p.setBrush(QColor(t["bar"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)
        opacity, track = self.win.opacity(), self.track()
        p.setFont(label_font(9))
        p.setPen(QColor(t["fg"]))
        p.drawText(QRectF(18, 10, track.width(), 18), Qt.AlignVCenter, "Transparency")
        p.setPen(QColor(t["dim"]))
        p.drawText(QRectF(18, 10, track.width(), 18), Qt.AlignVCenter | Qt.AlignRight, f"{round((1 - opacity) * 100)}%")
        x = track.left() + track.width() * (1 - opacity) / (1 - MIN_OPACITY)
        p.setPen(Qt.NoPen)
        p.setBrush(alpha(t["dim"], 70))
        p.drawRoundedRect(track, 3, 3)
        p.setBrush(QColor(t["accent"]))
        p.drawRoundedRect(QRectF(track.left(), track.top(), x - track.left(), track.height()), 3, 3)
        p.drawEllipse(QPointF(x, track.center().y()), 7, 7)
        if self.visible < len(self.ids):  # scroll bar
            height = self.visible * self.ROW
            p.setPen(Qt.NoPen)
            p.setBrush(alpha(t["accent"], 150))
            p.drawRoundedRect(QRectF(self.width() - 6, self.TOP + height * self.first / len(self.ids), 3,
                                     height * self.visible / len(self.ids)), 1.5, 1.5)
        for i, key in enumerate(self.ids[self.first:self.first + self.visible]):
            o, y = THEMES[key], self.TOP + i * self.ROW
            if key == self.win.cfg.theme_id:
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(t["accent"], 45))
                p.drawRoundedRect(QRectF(8, y, self.width() - 16, self.ROW), 8, 8)
            p.setPen(QPen(alpha(t["dim"], 120), 1))
            p.setBrush(QColor(o["bg"]))
            p.drawRoundedRect(QRectF(18, y + 10, 62, 26), 6, 6)
            p.setPen(Qt.NoPen)
            for k, col in enumerate((o["accent"], o["accent2"], o["ansi"]["green"], o["ansi"]["magenta"])):
                p.setBrush(QColor(col))
                p.drawEllipse(QPointF(30 + k * 12.6, y + 23), 3.6, 3.6)
            p.setFont(label_font(10, True))
            p.setPen(QColor(t["fg"]))
            p.drawText(QRectF(94, y + 5, 260, 20), Qt.AlignVCenter, o["label"])
            p.setFont(label_font(8.5))
            p.setPen(QColor(t["dim"]))
            p.drawText(QRectF(94, y + 23, self.width() - 110, 18), Qt.AlignVCenter, o["note"])


class SearchBar(QWidget):
    """Searches the screen and scrollback. Enter: older match, Shift+Enter: newer. Esc, × or Find again: close."""

    CROSS = 32  # width of the close button at the right end

    def __init__(self, win):
        super().__init__(win)
        self.win, self.matches, self.at = win, [], 0
        self.field = QLineEdit(self)
        self.field.setPlaceholderText("Find…")
        self.field.textChanged.connect(self.search)
        self.field.installEventFilter(self)
        self.setMouseTracking(True)
        self.hover = False  # the pointer is on ×
        self.hide()

    def on_cross(self, pos):
        return pos.x() >= self.width() - self.CROSS

    def mouseMoveEvent(self, e):
        self.hover = self.on_cross(e.position())
        self.setCursor(Qt.PointingHandCursor if self.hover else Qt.ArrowCursor)
        self.update()

    def leaveEvent(self, _):
        self.hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.on_cross(e.position()):
            self.close_bar()

    def open(self):
        t = self.win.cfg.theme
        self.field.setStyleSheet(f"background:transparent; border:none; color:{t['fg']};"
                                 f"selection-background-color:{t['sel']}; selection-color:{t['fg']};")
        self.place()
        self.show()
        self.raise_()
        self.field.setFocus()
        self.field.selectAll()
        self.search()

    def place(self):
        width = min(340, self.win.width() - 24)
        self.setGeometry(self.win.width() - width - 12, 46, width, 36)
        self.field.setGeometry(10, 4, width - 116, 28)

    def close_bar(self):
        if self.isVisible():
            self.hide()
            self.win.term.setFocus()

    def search(self):
        self.matches = self.win.term.find(self.field.text())
        self.at = len(self.matches) - 1  # start at the newest
        self.show_match()

    def step(self, delta):
        needle = self.field.text()
        fresh = self.win.term.find(needle)  # output may have arrived since
        if fresh:
            self.at = (self.at + delta) % len(fresh)
        self.matches = fresh
        self.show_match()

    def show_match(self):
        term = self.win.term
        if self.matches:
            a, b = self.matches[self.at]
            term.select(a, b)
            term.reveal(a[0])
        else:
            term.sel = None
            term.update()
        self.update()

    def eventFilter(self, obj, e):
        if e.type() != e.Type.KeyPress:
            return False
        if e.key() == Qt.Key_Escape:
            self.close_bar()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.step(1 if e.modifiers() & Qt.ShiftModifier else -1)
        elif e.key() in (Qt.Key_Up, Qt.Key_Down):
            self.step(-1 if e.key() == Qt.Key_Up else 1)
        else:
            return False
        return True

    def paintEvent(self, _):
        p, t = QPainter(self), self.win.cfg.theme
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(mac.edge(t, alpha(t["accent"], 120)), 1))
        p.setBrush(QColor(t["bar"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        p.setFont(label_font(9))
        p.setPen(QColor(t["dim"]))
        count = f"{self.at + 1}/{len(self.matches)}" if self.matches else "0" if self.field.text() else ""
        p.drawText(QRectF(0, 0, self.width() - self.CROSS - 6, 36), Qt.AlignVCenter | Qt.AlignRight, count)
        x, y = self.width() - self.CROSS / 2 - 2, 18
        if self.hover:
            p.setPen(Qt.NoPen)
            p.setBrush(alpha(t["fg"], 35))
            p.drawEllipse(QPointF(x, y), 10, 10)
        p.setPen(QPen(QColor(t["fg"] if self.hover else t["dim"]), 1.5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(x - 4, y - 4), QPointF(x + 4, y + 4))
        p.drawLine(QPointF(x - 4, y + 4), QPointF(x + 4, y - 4))


class Confirm(QWidget):
    """A small question before closing something that is still running."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.action, self.text = win, None, ""
        self.setFocusPolicy(Qt.StrongFocus)
        self.hide()

    def ask(self, text, action, yes="Close"):
        self.text, self.action, self.yes = text, action, yes
        width = min(360, self.win.width() - 24)
        self.setGeometry((self.win.width() - width) // 2, (self.win.height() - 110) // 2, width, 110)
        self.show()
        self.raise_()
        self.setFocus()

    def done(self, yes):
        if self.isVisible():
            self.hide()
            self.win.term.setFocus()
            if yes:
                self.action()

    def buttons(self):
        return QRectF(self.width() - 196, 64, 86, 30), QRectF(self.width() - 102, 64, 86, 30)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.done(True)
        elif e.key() == Qt.Key_Escape:
            self.done(False)

    def mousePressEvent(self, e):
        cancel, close = self.buttons()
        if close.contains(e.position()):
            self.done(True)
        elif cancel.contains(e.position()):
            self.done(False)

    def focusOutEvent(self, _):
        self.done(False)

    def paintEvent(self, _):
        p, t = QPainter(self), self.win.cfg.theme
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(mac.edge(t, alpha(t["accent"], 150)), 1))
        p.setBrush(QColor(t["bar"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)
        p.setFont(label_font(10))
        p.setPen(QColor(t["fg"]))
        p.drawText(QRectF(16, 10, self.width() - 32, 46), Qt.AlignVCenter | Qt.TextWordWrap, self.text)
        cancel, close = self.buttons()
        if t.get("chrome") == "mac":
            plain = "#5a5a5e" if mac.is_dark(t) else "#ffffff"
            for r, label, col, ink in ((cancel, "Cancel", plain, t["fg"]), (close, self.yes, t["accent"], "#ffffff")):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 40))
                p.drawRoundedRect(r.translated(0, 1), 6, 6)
                p.setBrush(QColor(col))
                p.drawRoundedRect(r, 6, 6)
                p.setPen(QColor(ink))
                p.drawText(r, Qt.AlignCenter, label)
            return
        for r, label, col in ((cancel, "Cancel", t["dim"]), (close, self.yes, t["ansi"]["red"])):
            p.setPen(QPen(QColor(col), 1))
            p.setBrush(alpha(col, 40))
            p.drawRoundedRect(r, 8, 8)
            p.setPen(QColor(t["fg"]))
            p.drawText(r, Qt.AlignCenter, label)


class Toast(QWidget):
    """A short note at the bottom that goes away by itself."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.text = win, ""
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.timer = QTimer(self, interval=1500, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def say(self, text):
        self.text = text
        width = int(QFontMetricsF(label_font(10)).horizontalAdvance(text)) + 36
        area = self.win.stack.geometry()
        self.setGeometry((self.win.width() - width) // 2, area.bottom() - 40, width, 32)
        self.show()
        self.raise_()
        self.update()
        self.timer.start()

    def paintEvent(self, _):
        p, t = QPainter(self), self.win.cfg.theme
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(mac.edge(t, alpha(t["accent"], 150)), 1))
        p.setBrush(QColor(t["bar"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 15, 15)
        p.setFont(label_font(10))
        p.setPen(QColor(t["fg"]))
        p.drawText(self.rect(), Qt.AlignCenter, self.text)


class Window(QWidget):
    def __init__(self, command=None, cwd=None, session=None):
        super().__init__()
        self.cfg = Settings()
        self.session, self.saved_session, self.forget_session = session, None, False
        self.backdrop = None
        self.confirmed = False
        self.tabs, self.index = [], 0
        self.setWindowTitle(APP)
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(420, 260)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent }")
        self.bar, self.status = TitleBar(self), StatusBar(self)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        body = QVBoxLayout()
        body.setContentsMargins(PAD + 4 - GUTTER, PAD, PAD, PAD)
        body.addWidget(self.stack)
        col.addWidget(self.bar)
        col.addLayout(body, 1)
        col.addWidget(self.status)
        self.picker, self.search, self.confirm = ThemePicker(self), SearchBar(self), Confirm(self)
        self.palette_box, self.settings = Palette(self), SettingsWindow(self)
        self.editor = ThemeEditor(self, CONFIG.with_name("themes.json"))
        self.toast = Toast(self)
        self.shown_at = None
        # Each part has its own pointer, or it would keep the resize arrow the window's edge last set.
        for part in (self.bar, self.status, self.stack, self.picker, self.search, self.confirm, self.palette_box,
                     self.editor, self.toast):
            part.setCursor(Qt.ArrowCursor)
        self.spin_timer = QTimer(self, interval=120)
        self.spin_timer.timeout.connect(lambda: self.bar.update())
        self.particles = Particles()
        self.anim_timer = QTimer(self, interval=FRAME_MS)
        self.anim_timer.timeout.connect(self.animate)
        self.resize(980, 620)
        if command or not self.restore_session():
            self.new_tab(command, cwd or os.getcwd())
        self.set_animation(self.cfg.animation, save=False)

    # --- tabs and panes
    @property
    def tab(self):
        return self.tabs[self.index]

    @property
    def term(self):
        """The terminal that has the keyboard."""
        return self.tab.current

    def views(self):
        return [v for tab in self.tabs for v in tab.views()]

    def tab_of(self, view):
        return next((t for t in self.tabs if view in t.views()), None)

    def make_view(self, command=None, cwd=None):
        view = TerminalView(self.cfg, command, cwd)
        view.exited.connect(lambda v: self.close_view(v, force=True, exited=True))
        view.attention.connect(self.attention)
        view.finished.connect(self.command_finished)
        view.focused.connect(self.focus_pane)
        return view

    def add_tab(self, tab):
        tab.style(self.cfg.theme["dim"])
        self.tabs.append(tab)
        self.stack.addWidget(tab)

    def new_tab(self, command=None, cwd=None):
        cwd = cwd or (self.term.shell.cwd() if self.tabs else None)
        self.add_tab(Tab(self.make_view(command, cwd)))
        self.select_tab(len(self.tabs) - 1)

    def split(self, orientation):
        self.search.close_bar()
        self.tab.split(self.make_view(cwd=self.term.shell.cwd()), orientation)
        self.term.setFocus()
        self.refresh_titles()

    def focus_pane(self, view):
        tab = self.tab_of(view)
        if tab and tab.current is not view:
            self.search.close_bar()
            tab.current = view
            self.refresh_titles()

    def focus_neighbour(self, key):
        view = self.tab.neighbour(key)
        if view:
            self.focus_pane(view)
            view.setFocus()

    def select_tab(self, i):
        self.close_panels()
        self.picker.finish(False)
        self.search.close_bar()
        self.confirm.done(False)
        self.bar.end_rename(False)
        self.index = i
        self.tab.alert = self.tab.result = None
        self.stack.setCurrentWidget(self.tab)
        self.term.setFocus()
        self.refresh_titles()

    def step_tab(self, delta):
        self.select_tab((self.index + delta) % len(self.tabs))

    def move_tab(self, delta):
        i = max(0, min(len(self.tabs) - 1, self.index + delta))
        if i != self.index:
            self.bar.end_rename(False)
            self.tabs.insert(i, self.tabs.pop(self.index))
            self.index = i
            self.bar.update()

    def close_current(self):
        self.close_view(self.term)

    def close_view(self, view, force=False, exited=False):
        """Close one pane; the last pane of a tab closes the tab."""
        tab = self.tab_of(view)
        if not tab:
            return
        if len(tab.views()) == 1:
            self.close_tab(tab, force, exited)
            return
        if not force and view.shell.busy():
            self.select_tab(self.tabs.index(tab))
            self.focus_pane(view)
            program = view.shell.info()[2] or "A program"
            self.confirm.ask(f"{program} is still running in this pane. Close it?",
                             lambda: self.close_view(view, force=True))
            return
        self.search.close_bar()
        tab.remove(view)
        view.shutdown()
        view.deleteLater()
        if tab is self.tab:
            self.term.setFocus()
        self.refresh_titles()

    def close_tab(self, tab, force=False, exited=False):
        if tab not in self.tabs:
            return
        busy = [v for v in tab.views() if v.shell.busy()]
        if not force and busy:
            self.select_tab(self.tabs.index(tab))
            program = busy[0].shell.info()[2] or "A program"
            self.confirm.ask(f"{program} is still running in this tab. Close it?",
                             lambda: self.close_tab(tab, force=True))
            return
        if len(self.tabs) == 1:
            self.forget_session = exited  # "exit" in the last shell: start afresh next time
            self.force_close()
            return
        current, i = self.tab, self.tabs.index(tab)
        self.tabs.remove(tab)
        self.index = self.tabs.index(current) if current is not tab else min(i, len(self.tabs) - 1)
        for view in tab.views():
            view.shutdown()
        self.stack.removeWidget(tab)
        tab.deleteLater()
        if current is tab:
            self.select_tab(self.index)
        else:
            self.refresh_titles()

    def refresh_titles(self):
        views = self.tab.views()
        for view in views:
            dimmed = len(views) > 1 and view is not self.tab.current
            if dimmed != view.dimmed:
                view.dimmed = dimmed
                view.update()
        self.status.state = None
        self.status.refresh()

    def attention(self, view, bell):
        tab = self.tab_of(view)
        if tab and tab is not self.tab and tab.alert != "bell":
            tab.alert = "bell" if bell else "output"
            self.bar.update()
        if bell and not self.isActiveWindow():
            QApplication.alert(self)

    NOTIFY_AFTER = 10  # seconds a command must run before its end is worth a notification

    def command_finished(self, view, block, command):
        tab = self.tab_of(view)
        watched = self.isVisible() and self.in_use() and tab is self.tab
        if tab and tab is not self.tab:
            tab.result = block.status
            self.bar.update()
        self.status.refresh()
        if self.cfg.notify and not watched and block.duration >= self.NOTIFY_AFTER:
            title = "Command failed" if block.status else "Command finished"
            body = f"{block.summary()}\n{command[:120]}" if command else block.summary()
            self.desktop_notify(title, body)

    def desktop_notify(self, title, body):
        if shutil.which("notify-send"):
            # "--" so that command text is never read as an option
            subprocess.Popen(["notify-send", "-a", APP, "-i", str(ICON.with_suffix(".png")), "--", title,
                              body.replace("&", "&amp;").replace("<", "&lt;")],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        QApplication.alert(self)

    # --- tab menu
    def duplicate_tab(self, tab):
        self.new_tab(cwd=tab.current.shell.cwd())

    def close_other_tabs(self, keep, force=False):
        others = [t for t in self.tabs if t is not keep]
        if not force and any(v.shell.busy() for t in others for v in t.views()):
            self.confirm.ask("Programs are still running in other tabs. Close them?",
                             lambda: self.close_other_tabs(keep, force=True))
            return
        self.select_tab(self.tabs.index(keep))
        for tab in others:
            self.close_tab(tab, force=True)

    def tab_menu_items(self, i):
        tab = self.tabs[i]

        def on_tab(run):
            def go():
                if tab in self.tabs:
                    self.select_tab(self.tabs.index(tab))
                    run()
            return go

        return [("Rename", "", on_tab(lambda: self.bar.start_rename(self.index)), True),
                ("Duplicate", "", on_tab(lambda: self.duplicate_tab(tab)), True),
                ("Split right", self.key_label("split_right"), on_tab(lambda: self.split(Qt.Horizontal)), True),
                ("Split down", self.key_label("split_down"), on_tab(lambda: self.split(Qt.Vertical)), True),
                None,
                ("Move left", self.key_label("move_tab_left"), on_tab(lambda: self.move_tab(-1)), i > 0),
                ("Move right", self.key_label("move_tab_right"), on_tab(lambda: self.move_tab(1)),
                 i < len(self.tabs) - 1),
                None,
                ("Close", "", lambda: self.close_tab(tab), True),
                ("Close other tabs", "", lambda: self.close_other_tabs(tab), len(self.tabs) > 1)]

    def tab_menu(self, pos, i):
        menu = self.build_menu(items=self.tab_menu_items(i))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos)

    # --- restoring
    def restore_session(self):
        """Open the tabs saved last time. False if there were none."""
        saved, index = load_session(self.session) if self.session and self.cfg.restore else ([], 0)
        for data in saved:
            self.add_tab(Tab.restore(data, lambda cwd: self.make_view(cwd=cwd)))
        if saved:
            self.select_tab(index)
        return bool(saved)

    def save_session(self):
        if not self.session or not self.tabs:
            return
        try:
            if self.forget_session or not self.cfg.restore:
                self.session.unlink(missing_ok=True)
                self.saved_session = None
                return
            text = json.dumps({"index": self.index, "tabs": [t.save() for t in self.tabs]})
            if text != self.saved_session:
                self.session.parent.mkdir(parents=True, exist_ok=True)
                draft = self.session.with_suffix(".tmp")
                draft.write_text(text)
                draft.replace(self.session)  # never leaves half a file
                self.saved_session = text
        except OSError as err:
            print("amgt: could not save the tabs:", err, file=sys.stderr)

    # --- actions
    def title(self):
        return self.tab.label()

    def new_window(self):
        folder = self.term.shell.cwd() or str(Path.home())
        # -d: a new window starts fresh here; it does not reopen the saved tabs.
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "-d", folder], cwd=folder,
                         start_new_session=True)

    def zoom(self, size):
        self.cfg.size = max(6, min(40, size))
        self.cfg.save()
        for term in self.views():
            term.load_font()
            term.fit()
            term.update()

    def open_search(self):
        self.picker.finish(False)
        if self.search.isVisible() and self.search.field.hasFocus():
            self.search.close_bar()
        else:
            self.search.open()

    def open_picker(self):
        self.editor.cancel()
        self.close_panels()
        self.picker.finish(False) if self.picker.isVisible() else self.picker.open()

    def close_panels(self):
        self.palette_box.close_palette()

    def open_palette(self):
        self.editor.cancel()
        self.picker.finish(False)
        self.search.close_bar()
        self.palette_box.open()

    def open_settings(self):
        self.editor.cancel()
        self.picker.finish(False)
        self.search.close_bar()
        self.palette_box.close_palette()
        self.settings.open()

    def update_views(self):
        for view in self.views():
            view.update()

    def toggle_highlight(self):
        self.cfg.highlight = not self.cfg.highlight
        self.cfg.save()
        self.update_views()

    def toggle_rtl(self):
        self.cfg.rtl = not self.cfg.rtl
        self.cfg.save()
        self.update_views()

    def toggle_restore(self):
        self.cfg.restore = not self.cfg.restore
        self.cfg.save()
        self.save_session()

    def toggle_marks(self):
        self.cfg.marks = not self.cfg.marks
        self.cfg.save()

    def set_font(self, family):
        self.cfg.font = family
        use_fonts(self.cfg)
        self.cfg.save()
        self.apply_look()

    def set_cursor(self, shape):
        self.cfg.cursor = shape
        self.cfg.save()
        self.update_views()

    def set_scrollback(self, lines):
        self.cfg.scrollback = lines
        self.cfg.save()
        for view in self.views():
            view.set_scrollback(lines)

    def edit_theme(self):
        self.picker.finish(False)
        self.search.close_bar()
        self.close_panels()
        self.editor.open()

    def set_image(self, path):
        self.cfg.image = path
        self.cfg.save()
        self.backdrop = None
        self.update()

    def choose_image(self, parent=None):
        start = str(Path(self.cfg.image).parent) if self.cfg.image else str(Path.home() / "Pictures")
        path, _ = QFileDialog.getOpenFileName(parent or self, "Background image", start,
                                              "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if path:
            self.set_image(path)
        if not parent:
            self.term.setFocus()

    def step_image_strength(self, delta):
        self.cfg.image_strength = round(max(.1, min(1.0, self.cfg.image_strength + delta)), 2)
        self.cfg.save()
        self.backdrop = None
        self.update()

    # --- animation
    def animating(self):
        return kind_for(self.cfg.animation, self.cfg.theme) is not None

    def in_use(self):
        """This window or its settings window has the focus."""
        return self.isActiveWindow() or self.settings.isActiveWindow()

    def set_animation(self, choice, save=True):
        self.cfg.animation = choice
        if save:
            self.cfg.save()
        if choice == "off":
            self.anim_timer.stop()
        else:
            self.anim_timer.start()
        self.update_views()
        self.update()

    def animate(self):
        kind = kind_for(self.cfg.animation, self.cfg.theme)
        # Only while someone can be looking: it costs processor time.
        if kind and self.isVisible() and not self.isMinimized() and self.in_use():
            self.particles.setup(kind, self.stack.geometry().adjusted(-4, -PAD, 4, PAD))
            self.update(self.particles.step(FRAME_MS / 1000))

    def apply_look(self):
        """Fonts changed: measure the cells again everywhere."""
        for view in self.views():
            view.load_font()
            view.fit()
        self.update_views()
        self.update()
        for widget in (self.bar, self.status):
            widget.update()

    # --- shortcuts and actions
    def combo_of(self, e):
        key, mods = e.key(), e.modifiers()
        ctrl, shift, alt = (bool(mods & m) for m in (Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier))
        if ctrl and 0x80 < key < 0x01000000:  # a Persian or other layout: go by the physical key
            key = SCAN_LETTERS.get(e.nativeScanCode(), key)
        return commands.combo(key, ctrl, shift, alt)

    def handle_key(self, e):
        """True if the key was a shortcut. Anything else goes to the program."""
        if e.key() == Qt.Key_Escape and not e.modifiers() and self.search.isVisible():
            self.search.close_bar()  # also after clicking back into the terminal
            return True
        text = self.combo_of(e)
        name = commands.keymap(self.cfg.keys).get(text)
        if name and self.can_run(name):
            self.run_action(name)
            return True
        if text and text.startswith("Alt+") and text[4:] in "123456789" and len(text) == 5 and len(self.tabs) > 1:
            self.select_tab(min(int(text[4]) - 1, len(self.tabs) - 1))
            return True
        return False

    def can_run(self, name):
        """False where the keys are better left to the program inside."""
        if name in ("next_tab", "previous_tab"):
            return len(self.tabs) > 1
        if name == "no_background":
            return bool(self.cfg.image)
        if name.startswith("pane_"):
            return len(self.tab.views()) > 1
        if name in ("page_up", "page_down", "scroll_top", "scroll_bottom"):
            return not self.term.screen.saved
        return True

    def run_action(self, name):
        term = self.term
        {
            "palette": self.open_palette, "settings": self.open_settings,
            "copy": term.copy, "paste": term.paste, "select_all": term.select_all, "find": self.open_search,
            "new_tab": self.new_tab, "new_window": self.new_window, "close_pane": self.close_current,
            "close_window": self.close, "rename_tab": lambda: self.bar.start_rename(self.index),
            "next_tab": lambda: self.step_tab(1), "previous_tab": lambda: self.step_tab(-1),
            "move_tab_right": lambda: self.move_tab(1), "move_tab_left": lambda: self.move_tab(-1),
            "split_right": lambda: self.split(Qt.Horizontal), "split_down": lambda: self.split(Qt.Vertical),
            "pane_left": lambda: self.focus_neighbour(Qt.Key_Left),
            "pane_right": lambda: self.focus_neighbour(Qt.Key_Right),
            "pane_up": lambda: self.focus_neighbour(Qt.Key_Up),
            "pane_down": lambda: self.focus_neighbour(Qt.Key_Down),
            "previous_prompt": lambda: term.jump(-1), "next_prompt": lambda: term.jump(1),
            "copy_output": term.copy_last_output,
            "page_up": lambda: term.scroll_lines(1 - term.screen.lines),
            "page_down": lambda: term.scroll_lines(term.screen.lines - 1),
            "scroll_top": lambda: term.scroll_lines(-10**6), "scroll_bottom": lambda: term.scroll_lines(10**6),
            "zoom_in": lambda: self.zoom_and_say(self.cfg.size + 1),
            "zoom_out": lambda: self.zoom_and_say(self.cfg.size - 1),
            "zoom_reset": lambda: self.zoom_and_say(12), "fullscreen": self.toggle_fullscreen, "themes": self.open_picker,
            "highlight": lambda: self.toggle_and_say("Highlighting", "highlight", self.toggle_highlight),
            "persian": lambda: self.toggle_and_say("Persian joining", "rtl", self.toggle_rtl),
            "reopen": lambda: self.toggle_and_say("Reopen tabs", "restore", self.toggle_restore),
            "marks": lambda: self.toggle_and_say("Command marks", "marks", self.toggle_marks), "clear": term.clear_history, "reset": term.reset_terminal,
            "edit_theme": self.edit_theme, "background": self.choose_image,
            "no_background": lambda: self.set_image(""),
        }[name]()

    def zoom_and_say(self, size):
        self.zoom(size)
        self.toast.say(f"Text size {self.cfg.size}")

    def toggle_and_say(self, label, field, toggle):
        toggle()
        self.toast.say(f"{label} {'on' if getattr(self.cfg, field) else 'off'}")

    def toggle_notify(self):
        self.cfg.notify = not self.cfg.notify
        self.cfg.save()

    def toggle_dim(self):
        self.cfg.dim = not self.cfg.dim
        self.cfg.save()
        self.refresh_titles()
        self.update_views()

    def set_prompt(self, choice):
        """For terminals opened from now on; a running shell keeps its prompt."""
        self.cfg.prompt = choice
        self.cfg.save()

    def set_prompt_line(self, line):
        """Also for terminals opened from now on."""
        self.cfg.prompt_line = prompts.checked_line(line)
        self.cfg.save()

    def configure_powerlevel10k(self):
        """Its own wizard, in a new tab with the user's own prompt."""
        self.set_prompt("")
        self.new_tab()
        self.term.shell.write(b"p10k configure\n")  # the shell reads it once it has started

    def toggle_paste_warning(self):
        self.cfg.paste_warning = not self.cfg.paste_warning
        self.cfg.save()

    def key_label(self, name):
        keys = commands.shortcuts(self.cfg.keys, name)
        return keys[0].replace("Plus", "+").replace("Minus", "-").replace("Comma", ",") if keys else ""

    def palette_entries(self):
        """(label, hint, action) for the command palette."""
        states = {"highlight": self.cfg.highlight, "persian": self.cfg.rtl, "reopen": self.cfg.restore,
                  "marks": self.cfg.marks}
        entries = []
        for name, label, _ in commands.ACTIONS:
            if name == "palette" or not self.can_run(name):
                continue
            if name in states:
                label = label.replace("on/off", "off" if states[name] else "on")
            entries.append((label, self.key_label(name), lambda n=name: self.run_action(n)))
        entries += [(f"Theme: {t['label']}", "current" if i == self.cfg.theme_id else "",
                     lambda i=i: self.set_theme(i, save=True)) for i, t in THEMES.items()]
        entries += [(f"Animation: {label}", "current" if i == self.cfg.animation else "",
                     lambda i=i: self.set_animation(i)) for i, label in EFFECTS]
        if len(self.tabs) > 1:
            entries += [(f"Go to tab {n + 1}: {tab.label()}", "", lambda tab=tab: self.select_tab(self.tabs.index(tab)))
                        for n, tab in enumerate(self.tabs)]
        return entries

    def opacity(self):
        return self.cfg.theme["opacity"] if self.cfg.opacity is None else self.cfg.opacity

    def set_opacity(self, value):
        self.cfg.opacity = None if value is None else round(max(MIN_OPACITY, min(1.0, value)), 2)
        self.backdrop = None
        if not self.picker.isVisible():  # while it is open, closing it saves
            self.cfg.save()
        self.update()
        self.picker.update()

    def step_opacity(self, delta):
        self.set_opacity(self.opacity() + delta)
        if not self.picker.isVisible():
            self.toast.say(f"Transparency {round((1 - self.opacity()) * 100)}%")

    def menu_items(self, url=None):
        """(label, shortcut, action, enabled) for the right-click menu; None is a separator."""
        term = self.term
        items = []
        if url:
            items += [("Open link", "Ctrl+Click", lambda: QDesktopServices.openUrl(QUrl(url)), True),
                      ("Copy link", "", lambda: QGuiApplication.clipboard().setText(url), True), None]
        return items + [
            ("Copy", self.key_label("copy"), term.copy, bool(term.sel)),
            ("Paste", self.key_label("paste"), term.paste, bool(QGuiApplication.clipboard().text())),
            ("Select all", self.key_label("select_all"), term.select_all, True),
            ("Find…", self.key_label("find"), self.open_search, True),
            None,
            ("New tab", self.key_label("new_tab"), self.new_tab, True),
            ("New window", self.key_label("new_window"), self.new_window, True),
            ("Split right", self.key_label("split_right"), lambda: self.split(Qt.Horizontal), True),
            ("Split down", self.key_label("split_down"), lambda: self.split(Qt.Vertical), True),
            ("Rename tab", self.key_label("rename_tab"), lambda: self.bar.start_rename(self.index), True),
            ("Close pane" if len(self.tab.views()) > 1 else "Close tab", self.key_label("close_pane"), self.close_current, True),
            None,
            ("Copy last output", self.key_label("copy_output"), term.copy_last_output, bool(term.last_block())),
            ("Previous prompt", self.key_label("previous_prompt"), lambda: term.jump(-1), self.cfg.marks),
            ("Next prompt", self.key_label("next_prompt"), lambda: term.jump(1), self.cfg.marks),
            None,
            ("Zoom in", self.key_label("zoom_in"), lambda: self.zoom(self.cfg.size + 1), True),
            ("Zoom out", self.key_label("zoom_out"), lambda: self.zoom(self.cfg.size - 1), True),
            ("Normal size", self.key_label("zoom_reset"), lambda: self.zoom(12), True),
            ("Full screen", self.key_label("fullscreen"), self.toggle_fullscreen, True),
            None,
            ("Command palette…", self.key_label("palette"), self.open_palette, True),
            ("Settings…", self.key_label("settings"), self.open_settings, True),
            ("Edit theme…", self.key_label("edit_theme"), self.edit_theme, True),
            *([("Remove background image", "", lambda: self.set_image(""), True)] if self.cfg.image else []),
            ("Themes and transparency…", self.key_label("themes"), self.open_picker, True),
            ("Highlighting " + ("off" if self.cfg.highlight else "on"), self.key_label("highlight"), self.toggle_highlight, True),
            ("Join Persian text " + ("off" if self.cfg.rtl else "on"), "", self.toggle_rtl, True),
            ("Reopen tabs on start " + ("off" if self.cfg.restore else "on"), "", self.toggle_restore, True),
            ("Command marks " + ("off" if self.cfg.marks else "on") + " (new tabs)", "", self.toggle_marks, True),
            ("Clear scrollback", self.key_label("clear"), term.clear_history, True),
            ("Reset terminal", "", term.reset_terminal, True),
        ]

    def block_menu(self, pos, view, block):
        """The menu of a command mark."""
        items = [(block.summary(), "", lambda: None, False), None,
                 ("Copy output", "", lambda: view.copy_block(block), True),
                 ("Copy command and output", "", lambda: view.copy_block(block, prompt=True), True)]
        menu = self.build_menu(items=items)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos)

    def build_menu(self, url=None, items=None):
        t = self.cfg.theme
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background:{t['bar']}; color:{t['fg']}; border:1px solid {t['accent']}; padding:5px; }}"
            f"QMenu::item {{ padding:5px 18px; border-radius:5px; }}"
            f"QMenu::item:selected {{ background:{t['sel']}; }}"
            f"QMenu::item:disabled {{ color:{t['dim']}; }}"
            f"QMenu::separator {{ height:1px; background:{t['dim']}; margin:4px 8px; }}")
        if t.get("chrome") == "mac":
            menu.setAttribute(Qt.WA_TranslucentBackground)
            menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
            menu.setFont(label_font(9.5))
            menu.setStyleSheet(
                f"QMenu {{ background:{t['bar']}; color:{t['fg']}; border:1px solid {mac.hairline(t).name(QColor.HexArgb)};"
                f" border-radius:9px; padding:5px; }}"
                f"QMenu::item {{ padding:4px 12px; border-radius:5px; }}"
                f"QMenu::item:selected {{ background:{t['accent']}; color:#ffffff; }}"
                f"QMenu::item:disabled {{ color:{t['dim']}; }}"
                f"QMenu::separator {{ height:1px; background:{alpha(t['dim'], 80).name(QColor.HexArgb)}; margin:5px 10px; }}")
        for item in items or self.menu_items(url):
            if item is None:
                menu.addSeparator()
                continue
            label, keys, action, enabled = item
            entry = menu.addAction(f"{label}\t{keys}")
            entry.setEnabled(enabled)
            entry.triggered.connect(lambda _=False, run=action: run())
        return menu

    def context_menu(self, pos, url=None):
        menu = self.build_menu(url)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos)

    def set_theme(self, theme_id, save=False):
        self.cfg.theme_id = theme_id
        self.backdrop = None
        if use_fonts(self.cfg):
            for term in self.views():
                term.load_font()
                term.fit()
        for term in self.views():
            term.colors.clear()
            term.update()
        for tab in self.tabs:
            tab.style(self.cfg.theme["dim"])
        if save:
            self.cfg.save()
        self.update()

    def drag(self):
        self.windowHandle().startSystemMove()

    def toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def toggle_fullscreen(self):
        self.setWindowState(self.windowState() ^ Qt.WindowFullScreen)

    def edges(self, pos):  # the padding around the text is the resize handle
        edges = Qt.Edges()
        if self.isMaximized() or self.isFullScreen():
            return edges
        if pos.x() < 7: edges |= Qt.LeftEdge
        if pos.x() > self.width() - 7: edges |= Qt.RightEdge
        if pos.y() > self.height() - 7: edges |= Qt.BottomEdge
        return edges

    @staticmethod
    def edge_cursor(edges):
        return {Qt.LeftEdge: Qt.SizeHorCursor, Qt.RightEdge: Qt.SizeHorCursor, Qt.BottomEdge: Qt.SizeVerCursor,
                Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor,
                Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor}.get(edges, Qt.ArrowCursor)

    def mouseMoveEvent(self, e):
        self.setCursor(self.edge_cursor(self.edges(e.position())))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.edges(e.position()):
            self.windowHandle().startSystemResize(self.edges(e.position()))

    def resizeEvent(self, _):
        self.backdrop = None
        self.close_panels()
        self.picker.finish(False)
        self.confirm.done(False)
        self.search.place()
        if self.editor.isVisible():
            self.editor.place()
        if self.shown_at and time.monotonic() - self.shown_at > 1:
            QTimer.singleShot(0, self.say_size)

    def changeEvent(self, e):
        if e.type() == e.Type.ActivationChange:
            self.bar.update()  # the window buttons turn grey when another window is used
        super().changeEvent(e)

    def showEvent(self, _):
        self.shown_at = time.monotonic()  # the first layout is not the user resizing

    def say_size(self):
        """While resizing: the size in characters."""
        if self.tabs and self.isVisible():
            view = self.term
            self.toast.say(f"{max(2, int((view.width() - GUTTER) / view.cw))} × {max(2, int(view.height() / view.ch))}")

    def paint_window(self):
        """Everything behind the text, painted once per size and theme."""
        t, w, h = self.cfg.theme, self.width(), self.height()
        ratio = self.devicePixelRatioF()
        pix = QPixmap(int(w * ratio), int(h * ratio))
        pix.setDevicePixelRatio(ratio)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.opacity())
        shape = self.window_shape(t, w, h)
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor(t["bg"]))
        g.setColorAt(1, QColor(t["bg2"]))
        p.fillPath(shape, g)
        p.setClipPath(shape)
        picture = None
        if self.cfg.image:
            try:
                stamp = os.stat(self.cfg.image).st_mtime_ns
                picture = load_picture(self.cfg.image, pix.width(), pix.height(), stamp)
            except OSError:
                pass  # moved or deleted: the theme's own art is shown
        if picture is None or picture.isNull():
            paint_backdrop(p, t, w, h)
        else:
            p.setOpacity(self.opacity() * self.cfg.image_strength)
            p.drawImage(QRectF(0, 0, w, h), picture)
            p.setOpacity(self.opacity())
        flat = t.get("chrome") == "mac"
        for r in self.bar_areas(w, h):
            p.fillRect(r, QColor(t["bar"]) if flat else alpha(t["bar"], 225))
            if flat:  # a line where the bar meets the text
                edge = r.bottom() - 1 if r.top() == 0 else r.top()
                p.fillRect(QRectF(0, edge, w, 1), mac.hairline(t))
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        self.paint_frame(p, t, shape)
        p.end()
        return pix

    def window_shape(self, t, w, h):
        radius = 0 if self.isMaximized() or self.isFullScreen() else t["radius"]
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(.5, .5, w - 1, h - 1), radius, radius)
        return shape

    def bar_areas(self, w, h):
        """Where the title and status bars are, to shade behind them."""
        return QRectF(0, 0, w, 40), QRectF(0, h - 28, w, 28)

    def panel_room(self):
        return self.height() - 56

    def panel_y(self, height):
        """Top of the themes panel: next to the buttons that open it."""
        return 44

    def paint_frame(self, p, t, shape):
        if t.get("chrome") == "mac":  # a dark edge with a thin highlight inside it
            p.setOpacity(1)
            p.setPen(QPen(QColor(0, 0, 0, 120 if mac.is_dark(t) else 60), 1))
            p.drawPath(shape)
            inner = QPainterPath()
            radius = 0 if self.isMaximized() or self.isFullScreen() else t["radius"] - 1
            inner.addRoundedRect(QRectF(1.5, 1.5, self.width() - 3, self.height() - 3), radius, radius)
            p.setPen(QPen(QColor(255, 255, 255, 36 if mac.is_dark(t) else 0), 1))
            p.drawPath(inner)
            return
        p.setPen(QPen(alpha(t["accent"], 70), 1))
        p.drawPath(shape)

    def paintEvent(self, _):
        if self.backdrop is None:
            self.backdrop = self.paint_window()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.backdrop)
        if self.animating() and self.particles.items:
            p.setRenderHint(QPainter.Antialiasing)
            self.particles.paint(p, self.cfg.theme)

    def force_close(self):
        self.confirmed = True
        self.close()

    def closeEvent(self, e):
        busy = sum(v.shell.busy() for v in self.views())
        if busy and not self.confirmed:
            e.ignore()
            what = "A program is" if busy == 1 else f"{busy} programs are"
            self.confirm.ask(f"{what} still running. Close the window?", self.force_close)
            return
        self.save_session()  # while the shells are alive: their folders are read from them
        for view in self.views():
            view.shutdown()
        self.status.timer.stop()
        self.anim_timer.stop()
        self.spin_timer.stop()
        self.settings.close()
        e.accept()


def set_kwin_slide(window_id, in_ms, out_ms):
    """Ask KWin to slide an X11 window in and out from the top of the screen.

    The compositor moves the finished window on the graphics card, so nothing is repainted per frame.
    """
    try:
        x = ctypes.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XInternAtom.restype = ctypes.c_ulong
        x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
        x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        display = x.XOpenDisplay(None)
    except (OSError, AttributeError):
        return
    if not display:
        return
    atom = x.XInternAtom(display, b"_KDE_SLIDE", False)
    data = (ctypes.c_long * 4)(-1, 1, in_ms, out_ms)  # offset (automatic), top edge, durations
    x.XChangeProperty(display, window_id, atom, atom, 32, 0, data, len(data))
    x.XSync(display, False)
    x.XCloseDisplay(display)


class DropWindow(Window):
    """Yakuake-style terminal that slides down from the top of the screen. It stays running while hidden."""

    RADIUS = 16  # of the two bottom corners, at least; the top meets the screen edge
    OPEN_MS, CLOSE_MS = 120, 100
    BORDER = 2
    GRIP = 8  # strip under the tabs for resizing
    DEFAULT_SIZE = .9, .92  # width and height as shares of the screen, like the owner's Yakuake

    def __init__(self):
        self.tall, self.grip = False, Qt.Edges()
        self.share_w, self.share_h = self.DEFAULT_SIZE
        try:
            saved = json.loads(self.state_file().read_text())
            self.share_w = max(.3, min(1.0, float(saved.get("width", self.share_w))))
            self.share_h = max(.2, min(1.0, float(saved.get("height", self.share_h))))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        super().__init__(cwd=str(Path.home()), session=CONFIG.with_name("session-dropdown.json"))
        # Qt does not count a Tool window, so closing the settings or a file dialog would look like closing the
        # last window and end the app. closeEvent quits instead.
        QApplication.instance().setQuitOnLastWindowClosed(False)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.bar.BUTTONS = ("menu", "themes", "min", "close")  # "min" hides
        column = self.layout()  # tabs go to the bottom, under the status bar, as in Yakuake
        column.removeWidget(self.bar)
        column.addWidget(self.bar)
        column.setContentsMargins(0, 0, 0, self.GRIP)

    @staticmethod
    def state_file():
        return CONFIG.with_name("dropdown.json")

    def area(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def target(self):
        """Where the window belongs: at the top of the screen, centred."""
        area = self.area()
        width = max(self.minimumWidth(), round(area.width() * self.share_w))
        height = area.height() if self.tall else max(self.minimumHeight(), round(area.height() * self.share_h))
        return QRect(area.x() + (area.width() - width) // 2, area.y(), width, height)

    def place(self):
        self.setGeometry(self.target())

    def toggle(self):
        if self.isVisible() and self.in_use():
            self.slide_out()
        else:
            self.slide_in()

    def slide_in(self):
        self.reload_settings()
        self.place()
        if not self.isVisible():
            if QGuiApplication.platformName() == "xcb":  # before show(), when KWin reads it
                set_kwin_slide(int(self.winId()), self.OPEN_MS, self.CLOSE_MS)
            self.show()
        self.raise_()
        self.activateWindow()
        self.term.setFocus()
        QTimer.singleShot(80, self.ensure_focus)

    def ensure_focus(self):
        """KWin refuses focus to an XWayland window shown while a Wayland one is active, so ask KWin itself."""
        # Not skipped when isActiveWindow() is true: Qt can believe that before KWin has agreed.
        if not self.isVisible() or QGuiApplication.platformName() != "xcb":
            return
        name = f"amgt-focus-{os.getpid()}"
        script = Path(socket_path()).with_name(name + ".js")
        try:
            script.write_text("for (const w of workspace.windowList())\n"
                              f"    if (w.pid === {os.getpid()} && !w.popupWindow) workspace.activeWindow = w;\n")
        except OSError:
            return
        kwin = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting")
        reply = kwin.call("loadScript", str(script), name).arguments()
        if reply and isinstance(reply[0], int) and reply[0] >= 0:
            QDBusInterface("org.kde.KWin", f"/Scripting/Script{reply[0]}", "org.kde.kwin.Script").call("run")
            QTimer.singleShot(500, lambda: kwin.call("unloadScript", name))

    def slide_out(self):
        self.settings.close()
        self.close_panels()
        self.picker.finish(False)
        self.search.close_bar()
        self.hide()

    def reload_settings(self):
        """Another window may have changed the settings meanwhile."""
        if self.editor.isVisible():
            return
        new, old = Settings(), self.cfg
        if vars(new) != vars(old):
            refit = (new.size, new.font) != (old.size, old.font)
            resize_history = new.scrollback != old.scrollback
            vars(old).update(vars(new))
            if refit:
                self.apply_look()
            if resize_history:
                for view in self.views():
                    view.set_scrollback(old.scrollback)
            self.set_theme(old.theme_id)
            self.set_animation(old.animation, save=False)

    # --- resizing by hand: sides, bottom and bottom corners; it stays centred at the top
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.grip = self.edges(e.position())

    def mouseMoveEvent(self, e):
        if not self.grip:
            super().mouseMoveEvent(e)  # shows the resize cursor
            return
        area, pos = self.area(), e.globalPosition()
        if self.grip & (Qt.LeftEdge | Qt.RightEdge):  # both sides move, so it stays centred
            self.share_w = max(.3, min(1.0, 2 * abs(pos.x() - area.x() - area.width() / 2) / area.width()))
        if self.grip & Qt.BottomEdge:
            self.share_h = max(.2, min(1.0, (pos.y() - area.y()) / area.height()))
            self.tall = False
        self.place()

    def mouseReleaseEvent(self, _):
        if self.grip:
            self.grip = Qt.Edges()
            self.save_size()

    def save_size(self):
        try:
            self.state_file().parent.mkdir(parents=True, exist_ok=True)
            self.state_file().write_text(json.dumps(
                {"width": round(self.share_w, 3), "height": round(self.share_h, 3)}))
        except OSError as err:
            print("amgt: could not save the size:", err, file=sys.stderr)

    def default_size(self):
        self.share_w, self.share_h, self.tall = *self.DEFAULT_SIZE, False
        self.place()
        self.save_size()

    def menu_items(self, url=None):
        return super().menu_items(url) + [None, ("Default size", "", self.default_size, True)]

    def bar_areas(self, w, h):
        return (QRectF(0, h - self.GRIP - 68, w, self.GRIP + 68),)  # status bar, tab bar and grip

    def panel_room(self):
        return self.height() - 96

    def panel_y(self, height):
        return self.height() - self.GRIP - 72 - height

    def edges(self, pos):
        edges = Qt.Edges()
        if pos.x() < 10: edges |= Qt.LeftEdge
        if pos.x() > self.width() - 10: edges |= Qt.RightEdge
        if pos.y() > self.height() - self.GRIP - 2: edges |= Qt.BottomEdge
        return edges

    def bottom_radius(self, t):
        return max(self.RADIUS, t["radius"])

    def edge_path(self, t, inset):
        """Down the left side, round both bottom corners and up the right side."""
        w, h, r = self.width() - inset, self.height() - inset, self.bottom_radius(t) - inset
        path = QPainterPath(QPointF(inset, 0))
        path.lineTo(inset, h - r)
        path.quadTo(inset, h, inset + r, h)
        path.lineTo(w - r, h)
        path.quadTo(w, h, w, h - r)
        path.lineTo(w, 0)
        return path

    def window_shape(self, t, w, h):
        shape = self.edge_path(t, 0)
        shape.closeSubpath()
        return shape

    def paint_frame(self, p, t, shape):
        """A solid border on the sides and bottom; the top meets the screen edge."""
        p.setOpacity(1)
        if t.get("chrome") == "mac":
            color, width = mac.hairline(t), 1
        else:
            color, width = QColor(t["accent"]), self.BORDER
        p.setPen(QPen(color, width, Qt.SolidLine, Qt.FlatCap))
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.edge_path(t, width / 2))

    def drag(self):
        pass  # it stays at the top

    def toggle_max(self):
        self.tall = not self.tall
        self.place()

    def showMinimized(self):
        self.slide_out()

    def closeEvent(self, e):
        super().closeEvent(e)
        if e.isAccepted():
            QApplication.quit()


def serve_dropdown():
    """-> (lock, listening socket), or None if another drop-down got there first."""
    path = socket_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    lock = open(path + ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return None
    if os.path.exists(path):
        os.unlink(path)  # left over from a crash
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen()
    return lock, server


def listen(server, win):
    notifier = QSocketNotifier(server.fileno(), QSocketNotifier.Read, win)

    def hotkey():
        server.accept()[0].close()
        win.toggle()

    notifier.activated.connect(hotkey)


def parse_args(argv):
    """-> (command or None, folder or None, toggle). -e takes everything after it, like other terminals."""
    command = None
    if "-e" in argv:
        i = argv.index("-e")
        argv, command = argv[:i], argv[i + 1:] or None
        if command and len(command) == 1 and " " in command[0] and not os.path.exists(command[0]):
            command = ["/bin/sh", "-c", command[0]]
    parser = argparse.ArgumentParser(prog=APP, epilog="-e COMMAND [ARGS...] runs a command instead of the shell.")
    parser.add_argument("-d", "--working-directory", "--workdir", metavar="DIR", help="start in DIR")
    parser.add_argument("--toggle", action="store_true", help="show or hide the drop-down terminal")
    args = parser.parse_args(argv)
    return command, args.working_directory, args.toggle


if __name__ == "__main__":
    command, folder, drop = parse_args(sys.argv[1:])
    qt_args = sys.argv[:1]
    if drop:
        server = serve_dropdown()
        if server is None:  # one is starting right now
            sys.exit(0)
        # Native Wayland windows cannot place themselves or stay on top; XWayland ones can.
        # An argument, not QT_QPA_PLATFORM, so that programs started in the shell do not inherit it.
        if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
            qt_args += ["-platform", "xcb"]
    app = QApplication(qt_args)
    app.setApplicationName(APP)
    app.setDesktopFileName(APP)  # lets KDE match the window to amgt.desktop and its icon
    app.setWindowIcon(QIcon(str(ICON)))
    session = None
    if not drop and not command and not folder:
        # One window at a time owns the saved tabs; others start fresh and leave the file alone.
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        owner = open(CONFIG.with_name("session.lock"), "w")
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            session = CONFIG.with_name("session.json")
        except BlockingIOError:
            pass
    if drop:
        win = DropWindow()
        listen(server[1], win)
        win.slide_in()
    else:
        win = Window(command, folder, session)
        win.show()
    if not command and welcome.first_time():
        win.term.greet()
    sys.exit(app.exec())
