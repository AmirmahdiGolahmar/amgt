"""The theme editor: a panel at the side, with a color picker. The window shows every change at once."""
import copy

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

import themes
from panels import paint_panel, paint_row
from style import alpha, label_font
from themes import BACKDROPS, CURSOR_SHAPES, NAMES, THEMES

COLORS = [("bg", "Background, top"), ("bg2", "Background, bottom"), ("fg", "Text"), ("dim", "Faint text"),
          ("bar", "Bars and panels"), ("accent", "Accent"), ("accent2", "Second accent"), ("cursor", "Cursor"),
          ("sel", "Selection")]


def contrast(a, b):
    """WCAG contrast ratio of two colors, 1 to 21."""
    def light(value):
        c = QColor(value)
        parts = (c.redF(), c.greenF(), c.blueF())
        linear = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in parts]
        return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
    low, high = sorted((light(a), light(b)))
    return (high + .05) / (low + .05)


class ThemeEditor(QWidget):
    ROW, TOP, FOOT = 30, 44, 76

    def __init__(self, win, path):
        super().__init__(win)
        self.win, self.path = win, path
        self.id, self.original, self.backup = None, None, None
        self.at, self.first, self.swatch = 0, 0, 0
        self.picking, self.before, self.hsv, self.dragging = None, "", [0.0, 0.0, 0.0], None
        self.square_image = (None, None)
        self.setFocusPolicy(Qt.StrongFocus)
        self.field = QLineEdit(self)  # the theme's name, or a color as #rrggbb
        self.field.installEventFilter(self)
        self.field.textEdited.connect(self.typed)
        self.field.hide()
        self.naming = False
        self.hide()

    @property
    def theme(self):
        return THEMES[self.id]

    # --- opening and closing
    def open(self):
        if self.isVisible():
            return
        current = self.win.cfg.theme_id
        self.original, self.backup = current, None
        if current in themes.BUILTIN:  # built-in themes stay as they are: work on a copy
            n = 1
            while f"custom-{n}" in THEMES:
                n += 1
            self.id = f"custom-{n}"
            THEMES[self.id] = themes.checked(THEMES[current])
            self.theme["label"] = f"My {THEMES[current]['label']}"
        else:
            self.id, self.backup = current, copy.deepcopy(THEMES[current])
        self.win.cfg.keep_theme = current  # anything saved meanwhile keeps the old theme
        self.at, self.first, self.picking, self.naming = 0, 0, None, False
        self.place()
        self.show()
        self.raise_()
        self.setFocus()
        self.apply()

    def place(self):
        width = min(330, self.win.width() - 24)
        height = max(300, self.win.panel_room())
        height = min(height, self.TOP + len(self.rows()) * self.ROW + self.FOOT)
        self.setGeometry(self.win.width() - width - 12, self.win.panel_y(height), width, height)
        self.field.hide()
        self.picking, self.naming = None, False

    def apply(self):
        self.win.set_theme(self.id)
        self.update()

    def finish(self):
        self.win.cfg.keep_theme = None
        self.field.hide()
        self.picking, self.naming = None, False
        self.hide()
        self.win.term.setFocus()

    def save(self):
        try:
            themes.save_user(self.path)
        except OSError as err:
            print("amgt: could not save the theme:", err)
        self.win.cfg.keep_theme = None
        self.win.set_theme(self.id, save=True)
        self.finish()
        self.win.toast.say("Theme saved")

    def cancel(self):
        if not self.isVisible():
            return
        if self.backup is None:
            THEMES.pop(self.id, None)
        else:
            THEMES[self.id] = self.backup
        self.win.cfg.keep_theme = None
        self.win.set_theme(self.original)
        self.finish()

    def delete(self):
        THEMES.pop(self.id, None)
        try:
            themes.save_user(self.path)
        except OSError as err:
            print("amgt: could not delete the theme:", err)
        self.win.cfg.keep_theme = None
        self.win.set_theme("midnight", save=True)
        self.finish()

    # --- rows: ("name",), ("color", key, label), ("ansi", first index, label), ("value", label, text, change)
    def rows(self):
        t = self.theme

        def cycle(key, options):
            return lambda d: t.__setitem__(key, options[(options.index(t[key]) + d) % len(options)])

        def number(key, step, low, high):
            return lambda d: t.__setitem__(key, round(max(low, min(high, t[key] + d * step)), 2))

        def opacity(d):
            number("opacity", -.05, .2, 1.0)(d)
            self.win.cfg.opacity = None  # or the change could not be seen

        return [
            ("name",),
            *(("color", key, label) for key, label in COLORS),
            ("ansi", 0, "Colors"),
            ("ansi", 8, "Bright colors"),
            ("value", "Background art", t["backdrop"].title(), cycle("backdrop", BACKDROPS)),
            ("value", "Cursor", t["cursor_shape"].title(), cycle("cursor_shape", CURSOR_SHAPES)),
            ("value", "Text glow", str(t["glow"]), number("glow", 10, 0, 100)),
            ("value", "Corner radius", str(t["radius"]), number("radius", 2, 0, 24)),
            ("value", "Transparency", f"{round((1 - t['opacity']) * 100)}%", opacity),
        ]

    def buttons(self):
        """[(label, rect, action)] along the bottom."""
        items = [("Save", self.save), ("Cancel", self.cancel)]
        if self.backup is not None:
            items.append(("Delete", self.delete))
        width = (self.width() - 24 - 8 * (len(items) - 1)) / len(items)
        return [(label, QRectF(12 + i * (width + 8), self.height() - 42, width, 30), action)
                for i, (label, action) in enumerate(items)]

    @property
    def visible_rows(self):
        return max(1, (self.height() - self.TOP - self.FOOT) // self.ROW)

    def show_row(self, i):
        self.at = i % len(self.rows())
        self.first = max(self.at - self.visible_rows + 1, min(self.first, self.at))
        self.update()

    def activate(self, direction=1):
        row = self.rows()[self.at]
        if row[0] == "name":
            self.naming = True
            y = self.TOP + (self.at - self.first) * self.ROW
            self.edit(QRectF(90, y + 1, self.width() - 106, self.ROW - 4), self.theme["label"], 40)
        elif row[0] == "color":
            self.pick(row[1])
        elif row[0] == "ansi":
            index = row[1] + self.swatch
            self.pick(("bright" if index >= 8 else "") + NAMES[index % 8])
        else:
            row[3](direction)
            self.apply()

    def edit(self, rect, text, length):
        t = self.win.cfg.theme
        self.field.setStyleSheet(f"background:{t['bg']}; border:1px solid {t['accent']}; color:{t['fg']};"
                                 f"selection-background-color:{t['sel']}; selection-color:{t['fg']};")
        self.field.setFont(label_font(10))
        self.field.setMaxLength(length)
        self.field.setGeometry(rect.toRect())
        self.field.setText(text)
        self.field.show()
        self.field.setFocus()
        self.field.selectAll()

    def typed(self, text):
        if self.naming:
            self.theme["label"] = text.strip() or "My theme"
            self.update()
        elif self.picking and len(text) == 7 and QColor.isValidColorName(text) and text.startswith("#"):
            self.set_color(text.lower(), from_field=True)

    def end_naming(self):
        if self.naming:
            self.naming = False
            self.field.hide()
            self.setFocus()
            self.update()

    # --- color picker
    def color_of(self, key):
        return self.theme[key] if key in self.theme else self.theme["ansi"][key]

    def pick(self, key):
        self.picking, self.before = key, self.color_of(key)
        c = QColor(self.before)
        self.hsv = [max(0.0, c.hsvHueF()), c.hsvSaturationF(), c.valueF()]
        self.edit(QRectF(12, self.hue_bar().bottom() + 12, 110, 28), self.before, 7)
        self.setFocus()
        self.update()

    def set_color(self, value, from_field=False):
        key = self.picking
        (self.theme if key in self.theme else self.theme["ansi"])[key] = value
        if from_field:
            c = QColor(value)
            self.hsv = [max(0.0, c.hsvHueF()), c.hsvSaturationF(), c.valueF()]
        else:
            self.field.setText(value)
        self.apply()

    def end_pick(self, keep):
        if not keep:
            self.set_color(self.before)
        self.picking = None
        self.field.hide()
        self.setFocus()
        self.update()

    def square(self):
        return QRectF(12, self.TOP, self.width() - 24, max(100, min(200, self.height() - 210)))

    def hue_bar(self):
        return QRectF(12, self.square().bottom() + 10, self.width() - 24, 16)

    def drag_color(self, pos):
        r = self.square() if self.dragging == "square" else self.hue_bar()
        x = max(0.0, min(1.0, (pos.x() - r.left()) / r.width()))
        if self.dragging == "square":
            self.hsv[1:] = x, 1 - max(0.0, min(1.0, (pos.y() - r.top()) / r.height()))
        else:
            self.hsv[0] = min(x, .999)
        self.set_color(QColor.fromHsvF(*self.hsv).name())

    # --- events
    def eventFilter(self, obj, e):
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            if self.naming:
                self.end_naming()
            else:
                self.end_pick(e.key() != Qt.Key_Escape)
            return True
        if e.type() == QEvent.FocusOut:
            self.end_naming()
        return False

    def keyPressEvent(self, e):
        key = e.key()
        if self.picking:
            if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
                self.end_pick(key != Qt.Key_Escape)
        elif key == Qt.Key_Escape:
            self.cancel()
        elif key in (Qt.Key_Up, Qt.Key_Down):
            self.show_row(self.at + (1 if key == Qt.Key_Down else -1))
        elif key in (Qt.Key_Left, Qt.Key_Right):
            step = 1 if key == Qt.Key_Right else -1
            row = self.rows()[self.at]
            if row[0] == "ansi":
                self.swatch = (self.swatch + step) % 8
                self.update()
            elif row[0] == "value":
                self.activate(step)
        elif key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.activate()

    def swatch_rect(self, y, i):
        return QRectF(self.width() - 12 - (8 - i) * 23, y + 5, 19, 19)

    def mousePressEvent(self, e):
        pos = e.position()
        if self.picking:
            for name, r in (("square", self.square()), ("hue", self.hue_bar())):
                if r.adjusted(-4, -4, 4, 4).contains(pos):
                    self.dragging = name
                    self.drag_color(pos)
            done, revert = self.pick_buttons()
            if done.contains(pos):
                self.end_pick(True)
            elif revert.contains(pos):
                self.end_pick(False)
            return
        self.end_naming()
        for _, r, action in self.buttons():
            if r.contains(pos):
                action()
                return
        i = self.first + int((pos.y() - self.TOP) // self.ROW)
        if pos.y() < self.TOP or i >= min(len(self.rows()), self.first + self.visible_rows):
            return
        self.at = i
        if self.rows()[i][0] == "ansi":
            y = self.TOP + (i - self.first) * self.ROW
            hit = [n for n in range(8) if self.swatch_rect(y, n).adjusted(-2, -4, 2, 4).contains(pos)]
            if not hit:
                return self.update()
            self.swatch = hit[0]
        row, back = self.rows()[i], e.button() == Qt.RightButton
        if row[0] == "value":  # the left half of "‹ value ›" goes back
            width = QFontMetricsF(label_font(10)).horizontalAdvance(f"‹   {row[2]}   ›")
            back = back or pos.x() < self.width() - 18 - width / 2
        self.activate(-1 if back else 1)

    def mouseMoveEvent(self, e):
        if self.dragging:
            self.drag_color(e.position())

    def mouseReleaseEvent(self, _):
        self.dragging = None

    def wheelEvent(self, e):
        if e.angleDelta().y() and not self.picking:
            self.end_naming()
            last = max(0, len(self.rows()) - self.visible_rows)
            self.first = max(0, min(last, self.first + (-3 if e.angleDelta().y() > 0 else 3)))
            self.update()

    # --- painting
    def pick_buttons(self):
        width = (self.width() - 32) / 2
        return QRectF(12, self.height() - 42, width, 30), QRectF(20 + width, self.height() - 42, width, 30)

    def paint_button(self, p, t, r, label):
        p.setPen(QPen(alpha(t["accent"], 150), 1))
        p.setBrush(alpha(t["accent"], 40))
        p.drawRoundedRect(r, 8, 8)
        p.setFont(label_font(10))
        p.setPen(QColor(t["fg"]))
        p.drawText(r, Qt.AlignCenter, label)

    def paintEvent(self, _):
        p = QPainter(self)
        t = paint_panel(self, p)
        p.setFont(label_font(11, True))
        p.setPen(QColor(t["fg"]))
        title = "Theme editor"
        if self.picking:
            title = dict(COLORS).get(self.picking, self.picking.replace("bright", "bright ").title())
        p.drawText(QRectF(14, 8, self.width() - 28, 30), Qt.AlignVCenter, title)
        if self.picking:
            self.paint_picker(p, t)
            return
        for n, row in enumerate(self.rows()[self.first:self.first + self.visible_rows]):
            i, y = self.first + n, self.TOP + n * self.ROW
            r = QRectF(6, y, self.width() - 12, self.ROW - 2)
            if row[0] == "name":
                paint_row(p, t, r, "Name", t["label"], i == self.at, t["fg"])
            elif row[0] == "value":
                paint_row(p, t, r, row[1], f"‹   {row[2]}   ›", i == self.at, t["fg"])
            elif row[0] == "color":
                paint_row(p, t, r, row[2], "", i == self.at)
                p.setPen(QPen(alpha(t["fg"], 110), 1))
                p.setBrush(QColor(t[row[1]]))
                p.drawRoundedRect(QRectF(self.width() - 52, y + 5, 36, 19), 5, 5)
            else:
                paint_row(p, t, r, "Bright" if row[1] else "Colors", "", i == self.at)
                for c in range(8):
                    chosen = i == self.at and c == self.swatch
                    p.setPen(QPen(QColor(t["fg"]) if chosen else alpha(t["fg"], 60), 2 if chosen else 1))
                    p.setBrush(QColor(t["ansi"][("bright" if row[1] else "") + NAMES[c]]))
                    p.drawRoundedRect(self.swatch_rect(y, c), 5, 5)
        ratio = contrast(t["fg"], t["bg"])
        p.setFont(label_font(8))
        p.setPen(QColor(t["dim"] if ratio >= 4.5 else t["ansi"]["red"]))
        note = f"Text contrast {ratio:.1f}:1" + ("" if ratio >= 4.5 else " · hard to read, aim for 4.5")
        p.drawText(QRectF(14, self.height() - 70, self.width() - 28, 22), Qt.AlignVCenter, note)
        if self.first + self.visible_rows < len(self.rows()):
            p.setPen(QColor(t["dim"]))
            p.drawText(QRectF(14, self.height() - 70, self.width() - 28, 22),
                       Qt.AlignVCenter | Qt.AlignRight, "more below ↓")
        for label, r, _ in self.buttons():
            self.paint_button(p, t, r, label)

    def paint_picker(self, p, t):
        r, bar = self.square(), self.hue_bar()
        hue = self.hsv[0]
        key = (round(hue, 3), int(r.width()), int(r.height()))
        if self.square_image[0] != key:  # left to right more color, bottom to top brighter
            image = QImage(int(r.width()), int(r.height()), QImage.Format_RGB32)
            q = QPainter(image)
            across = QLinearGradient(0, 0, r.width(), 0)
            across.setColorAt(0, QColor("#ffffff"))
            across.setColorAt(1, QColor.fromHsvF(hue, 1, 1))
            q.fillRect(image.rect(), across)
            down = QLinearGradient(0, 0, 0, r.height())
            down.setColorAt(0, QColor(0, 0, 0, 0))
            down.setColorAt(1, QColor(0, 0, 0, 255))
            q.fillRect(image.rect(), down)
            q.end()
            self.square_image = (key, image)
        p.drawImage(r.topLeft(), self.square_image[1])
        rainbow = QLinearGradient(bar.left(), 0, bar.right(), 0)
        for i in range(7):
            rainbow.setColorAt(i / 6, QColor.fromHsvF(min(i / 6, .999), 1, 1))
        p.fillRect(bar, rainbow)
        p.setBrush(Qt.NoBrush)
        mark = QPointF(r.left() + self.hsv[1] * r.width(), r.top() + (1 - self.hsv[2]) * r.height())
        for color, radius in (("#000000", 7), ("#ffffff", 6)):
            p.setPen(QPen(QColor(color), 1.5))
            p.drawEllipse(mark, radius, radius)
            x = bar.left() + hue * bar.width()
            p.drawRoundedRect(QRectF(x - radius / 2, bar.top() - 3, radius, bar.height() + 6), 2, 2)
        swatch = QRectF(132, bar.bottom() + 12, self.width() - 144, 28)
        p.setPen(QPen(alpha(t["fg"], 110), 1))
        p.setBrush(QColor(t["bg"]))
        p.drawRoundedRect(swatch, 6, 6)
        p.setFont(label_font(10))
        p.setPen(QColor(self.color_of(self.picking)))
        p.drawText(swatch, Qt.AlignCenter, "Sample text ■")
        for r2, label in zip(self.pick_buttons(), ("Done", "Revert")):
            self.paint_button(p, t, r2, label)
