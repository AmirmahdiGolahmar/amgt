"""Moving things behind the text: a few dozen small particles, so a frame stays cheap."""
import math
import random

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QRegion

from style import alpha

EFFECTS = [("off", "Off"), ("auto", "Matches theme"), ("snow", "Snow"), ("rain", "Rain"),
           ("stars", "Twinkling stars"), ("petals", "Petals"), ("fireflies", "Fireflies")]
FRAME_MS = 50
COUNT = {"snow": 55, "rain": 36, "stars": 45, "petals": 24, "fireflies": 22}


def kind_for(choice, theme):
    """The effect to show, or None."""
    if choice == "auto":
        return {"stars": "stars", "petals": "petals", "seeds": "petals", "rain": "rain",
                "waves": "snow", "none": "snow"}.get(theme["backdrop"], "fireflies")
    return choice if choice in COUNT else None


class Particles:
    def __init__(self):
        self.kind, self.area, self.items, self.time = None, QRect(), [], 0.0
        self.random = random.Random(7)

    def setup(self, kind, area):
        if (kind, area) != (self.kind, self.area):
            self.kind, self.area = kind, QRect(area)
            self.items = [self.spawn(anywhere=True) for _ in range(COUNT.get(kind, 0))]

    def spawn(self, anywhere=False):
        r, area = self.random, self.area
        x = r.uniform(area.left(), area.right())
        y = r.uniform(area.top(), area.bottom()) if anywhere else area.top()
        # x, y, size, speed, phase
        return [x, y, r.uniform(.5, 1.0), r.uniform(.6, 1.4), r.uniform(0, math.tau)]

    def box(self, item):
        x, y, size = item[0], item[1], item[2]
        if self.kind == "rain":
            return QRect(int(x) - 2, int(y) - 2, 5, int(34 * size) + 4)
        reach = {"fireflies": 12, "petals": 9}.get(self.kind, 6)
        return QRect(int(x) - reach, int(y) - reach, 2 * reach, 2 * reach)

    def step(self, seconds):
        """Move everything. -> the region that needs repainting."""
        self.time += seconds
        dirty = QRegion()
        for i, item in enumerate(self.items):
            dirty += self.box(item)
            _, _, size, speed, phase = item
            wave = math.sin(self.time * speed + phase)
            if self.kind == "snow":
                item[0] += wave * 14 * seconds
                item[1] += 34 * speed * size * seconds
            elif self.kind == "rain":
                item[1] += 330 * speed * seconds
            elif self.kind == "petals":
                item[0] += (18 + wave * 30) * seconds
                item[1] += 30 * speed * seconds
            elif self.kind == "fireflies":
                item[0] += math.sin(self.time * .5 * speed + phase) * 22 * seconds
                item[1] += math.cos(self.time * .4 * speed + phase * 2) * 16 * seconds
            if not self.area.adjusted(-20, -40, 20, 0).contains(int(item[0]), int(item[1])):
                self.items[i] = self.spawn(anywhere=self.kind == "fireflies")
            dirty += self.box(self.items[i])
        return dirty.intersected(self.area)

    def paint(self, p, theme):
        p.save()
        p.setClipRect(self.area)
        p.setPen(Qt.NoPen)
        main, other = theme["accent"], theme["accent2"]
        light = QColor(theme["bg"]).lightness() > 128
        for x, y, size, speed, phase in self.items:
            glow = .5 + .5 * math.sin(self.time * speed * 1.8 + phase)
            if self.kind == "snow":
                p.setBrush(alpha(main if light else "#ffffff", 50 + 70 * size))
                p.drawEllipse(QPointF(x, y), 2.6 * size, 2.6 * size)
            elif self.kind == "rain":
                p.fillRect(QRectF(x, y, 1.4, 34 * size), alpha(main, 40 + 60 * size))
            elif self.kind == "stars":
                p.setBrush(alpha(main if light else "#ffffff", 20 + 190 * glow * glow))
                p.drawEllipse(QPointF(x, y), 2.2 * size, 2.2 * size)
            elif self.kind == "petals":
                p.save()
                p.translate(x, y)
                p.rotate(math.degrees(phase + self.time * speed))
                p.setBrush(alpha(other, 90 + 60 * size))
                p.drawEllipse(QPointF(0, 0), 7 * size, 3.5 * size)
                p.restore()
            elif self.kind == "fireflies":
                for radius, strength in ((10, 22), (5, 55), (2, 190)):
                    p.setBrush(alpha(theme["cursor"], strength * (.25 + .75 * glow)))
                    p.drawEllipse(QPointF(x, y), radius * size, radius * size)
        p.restore()
