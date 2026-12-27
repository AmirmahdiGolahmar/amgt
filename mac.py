"""Painting for themes with chrome="mac": window buttons, switches and hairlines, after macOS."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen

UI_FONT = "Inter"  # the closest free match for Apple's interface font
LIGHTS = {"close": ("#ff5f57", "#e0443e", "#4d0000"), "min": ("#febc2e", "#dea123", "#5f3d00"),
          "max": ("#28c840", "#1aab29", "#0a5200")}  # fill, rim, the sign shown on hover


def is_dark(theme):
    return QColor(theme["bg"]).lightness() < 128


def hairline(theme):
    return QColor(0, 0, 0, 150) if is_dark(theme) else QColor(0, 0, 0, 34)


def light(p, theme, center, name, hovering, active):
    """One of the three round window buttons."""
    fill, rim, sign = LIGHTS[name]
    if not active and not hovering:
        fill = rim = "#4d4d4f" if is_dark(theme) else "#d4d4d6"
    p.setPen(QPen(QColor(rim), .8))
    p.setBrush(QColor(fill))
    p.drawEllipse(center, 6, 6)
    if not hovering:
        return
    x, y = center.x(), center.y()
    p.setPen(QPen(QColor(sign), 1.3, Qt.SolidLine, Qt.RoundCap))
    if name == "close":
        p.drawLine(QPointF(x - 2.4, y - 2.4), QPointF(x + 2.4, y + 2.4))
        p.drawLine(QPointF(x - 2.4, y + 2.4), QPointF(x + 2.4, y - 2.4))
    elif name == "min":
        p.drawLine(QPointF(x - 3.2, y), QPointF(x + 3.2, y))
    else:  # two small triangles, the zoom sign
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(sign))
        p.drawPolygon([QPointF(x - 3, y - 3), QPointF(x + 1.6, y - 3), QPointF(x - 3, y + 1.6)])
        p.drawPolygon([QPointF(x + 3, y + 3), QPointF(x - 1.6, y + 3), QPointF(x + 3, y - 1.6)])


def switch(p, theme, rect, on):
    """An on/off switch, 34 by 20."""
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme["accent"] if on else "#57575a" if is_dark(theme) else "#d8d8da"))
    p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    knob = rect.height() - 4
    x = rect.right() - knob - 2 if on else rect.left() + 2
    p.setBrush(QColor(0, 0, 0, 50))
    p.drawEllipse(QRectF(x, rect.top() + 3, knob, knob))
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(QRectF(x, rect.top() + 2, knob, knob))


def edge(theme, fallback):
    """The outline of dialogs and panels: a soft grey under a mac theme, else `fallback`."""
    if theme.get("chrome") != "mac":
        return fallback
    return QColor(255, 255, 255, 45) if is_dark(theme) else QColor(0, 0, 0, 55)
