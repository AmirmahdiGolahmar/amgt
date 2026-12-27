"""The controls of the settings window: drop-down, segmented choice and switch, all painted here.

Each takes `theme`, a function returning the current theme, so a change of theme shows at once.
"""
from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QWidget

import mac
import style
from style import alpha


def text_font(size, bold=False):
    """The settings window uses one interface font: the theme's, else the desktop's own."""
    font = QFont(style.interface or QGuiApplication.font().family())
    font.setPointSizeF(size + .5)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return font


def highlight_colors(t):
    """(fill, text) of the row under the pointer."""
    if t.get("chrome") == "mac":
        return QColor(t["accent"]), QColor("#ffffff")
    return alpha(t["accent"], 55), QColor(t["fg"])


def outline(t, strong=False):
    return QColor(t["accent"]) if strong else alpha(t["dim"], 80)


def tick(p, center, color):
    p.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    x, y = center.x(), center.y()
    p.drawPolyline([QPointF(x - 4.5, y), QPointF(x - 1.5, y + 3.5), QPointF(x + 5, y - 4)])


class Choice(QWidget):
    """One value out of a list of (value, label). `activated` means the user picked one."""

    activated = Signal(int)

    def __init__(self, theme, items=(), choose=None):
        super().__init__()
        self.theme, self.items, self.index = theme, [], 0
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.fill(items)
        if choose:
            self.activated.connect(lambda i: choose(self.itemData(i)))

    def fill(self, items):
        self.items = list(items)
        self.index = min(self.index, max(0, len(self.items) - 1))
        self.update()

    def itemData(self, i):
        return self.items[i][0]

    def findData(self, value):
        return next((i for i, (v, _) in enumerate(self.items) if v == value), -1)

    def currentData(self):
        return self.items[self.index][0] if self.items else None

    def setCurrentIndex(self, i):
        self.index = max(0, min(len(self.items) - 1, i))
        self.update()

    def show_value(self, value):
        self.setCurrentIndex(self.findData(value))

    def pick(self, i):
        """The user's choice."""
        self.setCurrentIndex(i)
        self.activated.emit(self.index)


class Segmented(Choice):
    """A few choices side by side."""

    def sizeHint(self):
        return QSize(sum(self.widths()) + 6, 34)

    def widths(self):
        fm = QFontMetricsF(text_font(10, True))
        return [int(fm.horizontalAdvance(label)) + 28 for _, label in self.items]

    def rects(self):
        x, out = 3, []
        for width in self.widths():
            out.append(QRectF(x, 3, width, self.height() - 6))
            x += width
        return out

    def mousePressEvent(self, e):
        for i, r in enumerate(self.rects()):
            if r.contains(e.position()):
                self.pick(i)

    def keyPressEvent(self, e):
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(e.key())
        if step:
            self.pick(self.index + step)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p, t = QPainter(self), self.theme()
        p.setRenderHint(QPainter.Antialiasing)
        width = sum(self.widths()) + 6
        p.setPen(QPen(outline(t, self.hasFocus()), 1))
        p.setBrush(QColor(t["bg"]))
        p.drawRoundedRect(QRectF(.5, .5, width - 1, self.height() - 1), 9, 9)
        for i, (r, (_, label)) in enumerate(zip(self.rects(), self.items)):
            chosen = i == self.index
            if chosen:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t["accent"]))
                p.drawRoundedRect(r, 7, 7)
            p.setFont(text_font(10, chosen))
            ink = "#ffffff" if t.get("chrome") == "mac" else t["bg"]
            p.setPen(QColor(ink if chosen else t["fg"]))
            p.drawText(r, Qt.AlignCenter, label)


class Dropdown(Choice):
    """A button that opens a list. `preview(p, rect, value)` may paint a sample beside each entry,
    `font_of(value)` may name the family an entry is written in."""

    def __init__(self, theme, items=(), choose=None, preview=None, font_of=None, width=260):
        super().__init__(theme, items, choose)
        self.preview, self.font_of, self.popup = preview, font_of, None
        self.setFixedSize(width, 36)

    def font_for(self, value, size=10):
        family = self.font_of(value) if self.font_of else ""
        if not family:
            return text_font(size)
        font = QFont(family)
        font.setPointSizeF(size + .5)
        return font

    def showPopup(self):
        self.popup = Popup(self)
        self.popup.open()
        self.update()

    def hidePopup(self):
        if self.popup:
            self.popup.close()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.showPopup()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space, Qt.Key_Down):
            self.showPopup()
        else:
            super().keyPressEvent(e)

    def enterEvent(self, _):
        self.update()

    def leaveEvent(self, _):
        self.update()

    def paintEvent(self, _):
        p, t = QPainter(self), self.theme()
        p.setRenderHint(QPainter.Antialiasing)
        lit = self.hasFocus() or self.underMouse() or bool(self.popup and self.popup.isVisible())
        p.setPen(QPen(outline(t, lit), 1))
        p.setBrush(QColor(t["bg"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 9, 9)
        if not self.items:
            return
        value, label = self.items[self.index]
        left = 12
        if self.preview:
            self.preview(p, QRectF(left, 8, 34, self.height() - 16), value)
            left += 44
        p.setFont(self.font_for(value))
        p.setPen(QColor(t["fg"]))
        room = self.width() - left - 34
        p.drawText(QRectF(left, 0, room, self.height()), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(label, Qt.ElideRight, room))
        x, y = self.width() - 18, self.height() / 2  # chevrons up and down
        p.setPen(QPen(QColor(t["dim"]), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(x - 4, y - 3), QPointF(x, y - 7), QPointF(x + 4, y - 3)])
        p.drawPolyline([QPointF(x - 4, y + 3), QPointF(x, y + 7), QPointF(x + 4, y + 3)])


class Popup(QWidget):
    """The open list: hover or arrows to choose, type to search when it is long."""

    ROW, SHOWN, PAD = 34, 9, 6

    def __init__(self, owner):
        super().__init__(owner, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.owner = owner
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoMouseReplay)  # a click on the button closes, it does not reopen
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.query, self.at, self.first = "", owner.index, 0
        self.shown = list(range(len(owner.items)))

    @property
    def search_height(self):
        return 36 if len(self.owner.items) > self.SHOWN else 0

    @property
    def visible(self):
        return min(self.SHOWN, max(1, len(self.owner.items)))

    def open(self):
        width = max(self.owner.width(), 260)
        height = self.search_height + self.visible * self.ROW + 2 * self.PAD
        spot = self.owner.mapToGlobal(QPoint(0, self.owner.height() + 4))
        screen = QGuiApplication.screenAt(spot) or QGuiApplication.primaryScreen()
        if spot.y() + height > screen.availableGeometry().bottom():  # no room below: open upwards
            spot.setY(spot.y() - height - self.owner.height() - 8)
        self.setGeometry(spot.x(), spot.y(), width, height)
        self.reveal(self.shown.index(self.at) if self.at in self.shown else 0, center=True)
        self.show()
        self.setFocus()

    def reveal(self, position, center=False):
        if center:
            self.first = position - self.visible // 2
        self.first = max(min(self.first, position), position - self.visible + 1)
        self.first = max(0, min(len(self.shown) - self.visible, self.first))
        self.update()

    def step(self, delta):
        if not self.shown:
            return
        position = self.shown.index(self.at) if self.at in self.shown else 0
        position = max(0, min(len(self.shown) - 1, position + delta))
        self.at = self.shown[position]
        self.reveal(position)

    def search(self, query):
        self.query = query
        self.shown = [i for i, (_, label) in enumerate(self.owner.items) if query.lower() in label.lower()]
        self.at = self.shown[0] if self.shown else -1
        self.first = 0
        self.update()

    def choose(self):
        if self.at in self.shown:
            self.close()
            self.owner.pick(self.at)

    def keyPressEvent(self, e):
        key = e.key()
        steps = {Qt.Key_Up: -1, Qt.Key_Down: 1, Qt.Key_PageUp: -self.visible, Qt.Key_PageDown: self.visible}
        if key in steps:
            self.step(steps[key])
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            self.choose()
        elif key == Qt.Key_Escape:
            self.close()
        elif self.search_height and key == Qt.Key_Backspace:
            self.search(self.query[:-1])
        elif self.search_height and e.text().isprintable() and e.text():
            self.search(self.query + e.text())

    def row_at(self, pos):
        y = pos.y() - self.PAD - self.search_height
        position = self.first + int(y // self.ROW)
        inside = 0 <= y < self.visible * self.ROW and position < len(self.shown)
        return self.shown[position] if inside else None

    def mouseMoveEvent(self, e):
        i = self.row_at(e.position())
        if i is not None and i != self.at:
            self.at = i
            self.update()

    def mouseReleaseEvent(self, e):
        i = self.row_at(e.position())
        if i is not None:
            self.at = i
            self.choose()

    def wheelEvent(self, e):
        if e.angleDelta().y():
            self.first = max(0, min(len(self.shown) - self.visible,
                                    self.first + (-2 if e.angleDelta().y() > 0 else 2)))
            self.update()

    def hideEvent(self, _):
        self.owner.update()

    def paintEvent(self, _):
        p, t = QPainter(self), self.owner.theme()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(mac.edge(t, alpha(t["accent"], 140)), 1))
        p.setBrush(QColor(t["bar"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)
        width = self.width() - 2 * self.PAD
        if self.search_height:
            field = QRectF(self.PAD, self.PAD, width, 30)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["bg"]))
            p.drawRoundedRect(field, 7, 7)
            p.setFont(text_font(10))
            p.setPen(QColor(t["fg"] if self.query else t["dim"]))
            p.drawText(field.adjusted(10, 0, -10, 0), Qt.AlignVCenter, self.query or "Type to search…")
        top = self.PAD + self.search_height
        for n, i in enumerate(self.shown[self.first:self.first + self.visible]):
            value, label = self.owner.items[i]
            r = QRectF(self.PAD, top + n * self.ROW + 1, width, self.ROW - 2)
            fill, ink = highlight_colors(t)
            if i == self.at:
                p.setPen(Qt.NoPen)
                p.setBrush(fill)
                p.drawRoundedRect(r, 7, 7)
            else:
                ink = QColor(t["fg"])
            if i == self.owner.index:
                tick(p, QPointF(r.left() + 14, r.center().y()), ink)
            left = r.left() + 28
            if self.owner.preview:
                self.owner.preview(p, QRectF(left, r.top() + 7, 34, r.height() - 14), value)
                left += 44
            p.setFont(self.owner.font_for(value))
            p.setPen(ink)
            p.drawText(QRectF(left, r.top(), r.right() - left - 10, r.height()), Qt.AlignVCenter,
                       p.fontMetrics().elidedText(label, Qt.ElideRight, r.right() - left - 10))
        if not self.shown:
            p.setFont(text_font(10))
            p.setPen(QColor(t["dim"]))
            p.drawText(QRectF(self.PAD + 10, top, width, self.ROW), Qt.AlignVCenter, "Nothing matches")
        if len(self.shown) > self.visible:  # where you are in the list
            area = self.visible * self.ROW
            size = max(24, area * self.visible / len(self.shown))
            y = top + (area - size) * self.first / (len(self.shown) - self.visible)
            p.setPen(Qt.NoPen)
            p.setBrush(alpha(t["dim"], 140))
            p.drawRoundedRect(QRectF(self.width() - 5, y, 3, size), 1.5, 1.5)


class Switch(QCheckBox):
    """An on/off switch."""

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.setFixedSize(42, 26)
        self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p, t = QPainter(self), self.theme()
        p.setRenderHint(QPainter.Antialiasing)
        track = QRectF(2, 2, 38, 22)
        if t.get("chrome") == "mac":
            mac.switch(p, t, track, self.isChecked())
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["accent"]) if self.isChecked() else alpha(t["dim"], 90))
            p.drawRoundedRect(track, 11, 11)
            p.setBrush(QColor(t["bg"] if self.isChecked() else t["fg"]))
            p.drawEllipse(QRectF(track.right() - 20 if self.isChecked() else track.left() + 2, 4, 18, 18))
        if self.hasFocus():
            p.setPen(QPen(alpha(t["accent"], 150), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.75, .75, -.75, -.75), 12, 12)
