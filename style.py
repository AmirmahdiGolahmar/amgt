"""Small painting helpers shared by the window and its panels."""
from PySide6.QtGui import QColor, QFont

FONTS = ["JetBrainsMono Nerd Font Mono", "JetBrains Mono", "Hack", "DejaVu Sans Mono", "monospace"]
family = ""  # the terminal font; "" = the first of FONTS that is installed
interface = ""  # font of titles, menus and panels when a theme asks for one; "" = same as the terminal


def ui_font(size, bold=False):
    f = QFont()
    f.setFamilies([family, *FONTS] if family else FONTS)
    f.setPointSizeF(size)
    f.setStyleHint(QFont.Monospace)
    f.setBold(bold)
    return f


def label_font(size, bold=False):
    """For everything that is not the terminal's own text."""
    if not interface:
        return ui_font(size, bold)
    f = QFont(interface)
    f.setPointSizeF(size + .5)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def alpha(value, a):
    c = QColor(value)
    c.setAlpha(max(0, min(255, int(a))))
    return c
