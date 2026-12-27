"""The command palette, hand-painted like the rest of the window."""
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtWidgets import QLineEdit, QWidget

import commands
import mac
from style import alpha, label_font


def paint_panel(panel, p):
    t = panel.win.cfg.theme
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(mac.edge(t, alpha(t["accent"], 150)), 1))
    p.setBrush(QColor(t["bar"]))
    p.drawRoundedRect(QRectF(panel.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)
    return t


def paint_row(p, t, r, label, value, selected, value_color=None):
    if selected:
        p.setPen(Qt.NoPen)
        p.setBrush(alpha(t["accent"], 55))
        p.drawRoundedRect(r, 7, 7)
    p.setFont(label_font(10))
    fm = p.fontMetrics()
    room = r.width() - 24
    value = fm.elidedText(value, Qt.ElideRight, int(room * .6))
    p.setPen(QColor(value_color or t["dim"]))
    p.drawText(r.adjusted(12, 0, -12, 0), Qt.AlignVCenter | Qt.AlignRight, value)
    p.setPen(QColor(t["fg"]))
    label = fm.elidedText(label, Qt.ElideRight, int(room - fm.horizontalAdvance(value) - 12))
    p.drawText(r.adjusted(12, 0, -12, 0), Qt.AlignVCenter | Qt.AlignLeft, label)


class Palette(QWidget):
    """Type to find any action, theme or tab. Enter runs it, Esc closes."""

    ROW, TOP = 30, 48

    def __init__(self, win):
        super().__init__(win)
        self.win, self.entries, self.shown, self.at, self.first, self.visible = win, [], [], 0, 0, 1
        self.field = QLineEdit(self)
        self.field.setPlaceholderText("Type a command…")
        self.field.textChanged.connect(self.filter)
        self.field.installEventFilter(self)
        self.setMouseTracking(True)
        self.hide()

    def open(self):
        t = self.win.cfg.theme
        self.field.setStyleSheet(f"background:transparent; border:none; color:{t['fg']};"
                                 f"selection-background-color:{t['sel']}; selection-color:{t['fg']};")
        self.field.setFont(label_font(11))
        self.entries = self.win.palette_entries()  # (label, hint, action)
        width = min(520, self.win.width() - 24)
        self.visible = max(1, min(11, (self.win.panel_room() - self.TOP - 10) // self.ROW))
        height = self.TOP + self.visible * self.ROW + 10
        self.setGeometry((self.win.width() - width) // 2, min(52, max(4, self.win.height() - height - 4)),
                         width, height)
        self.field.setGeometry(16, 8, width - 32, 30)
        self.field.blockSignals(True)
        self.field.clear()
        self.field.blockSignals(False)
        self.filter("")
        self.show()
        self.raise_()
        self.field.setFocus()

    def filter(self, words):
        scored = [(commands.match(words, e[0]), n) for n, e in enumerate(self.entries)]
        self.shown = [self.entries[n] for score, n in sorted(s for s in scored if s[0] is not None)]
        self.at = self.first = 0
        self.update()

    def select(self, i):
        if self.shown:
            self.at = i % len(self.shown)
            self.first = max(self.at - self.visible + 1, min(self.first, self.at))
            self.update()

    def close_palette(self):
        if self.isVisible():
            self.hide()
            self.win.term.setFocus()

    def run(self):
        if self.shown:
            action = self.shown[self.at][2]
            self.close_palette()
            action()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.KeyPress:
            step = {Qt.Key_Down: 1, Qt.Key_Up: -1, Qt.Key_PageDown: self.visible, Qt.Key_PageUp: -self.visible}
            if e.key() in step:
                self.select(self.at + step[e.key()])
            elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.run()
            elif e.key() == Qt.Key_Escape:
                self.close_palette()
            else:
                return False
            return True
        if e.type() == QEvent.FocusOut and e.reason() != Qt.ActiveWindowFocusReason:
            self.close_palette()
        return False

    def row_at(self, pos):
        i = self.first + int((pos.y() - self.TOP) // self.ROW)
        return i if pos.y() >= self.TOP and i < min(len(self.shown), self.first + self.visible) else None

    def mouseMoveEvent(self, e):
        i = self.row_at(e.position())
        if i is not None and i != self.at:
            self.select(i)

    def mousePressEvent(self, e):
        i = self.row_at(e.position())
        if i is not None:
            self.at = i
            self.run()

    def wheelEvent(self, e):
        if e.angleDelta().y():
            self.first = max(0, min(len(self.shown) - self.visible,
                                    self.first + (-2 if e.angleDelta().y() > 0 else 2)))
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        t = paint_panel(self, p)
        p.setPen(QPen(alpha(t["dim"], 90), 1))
        p.drawLine(12, self.TOP - 5, self.width() - 12, self.TOP - 5)
        for n, (label, hint, _) in enumerate(self.shown[self.first:self.first + self.visible]):
            r = QRectF(6, self.TOP + n * self.ROW, self.width() - 12, self.ROW - 2)
            paint_row(p, t, r, label, hint, self.first + n == self.at)
        if not self.shown:
            p.setFont(label_font(10))
            p.setPen(QColor(t["dim"]))
            p.drawText(QRectF(18, self.TOP, self.width() - 36, self.ROW), Qt.AlignVCenter, "Nothing matches")
