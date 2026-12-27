"""A tab: one terminal, or several side by side and above one another. Also saving and restoring them.

A tab is a tree of QSplitters with terminal views as leaves. Saved, it looks like
{"name": "", "current": 0, "tree": {"split": "h", "sizes": [.5, .5], "children": [{"cwd": "/tmp"}, ...]}}
Only folders are restored: programs that were running are not started again.
"""
import json
import os
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSplitter, QSplitterHandle, QVBoxLayout, QWidget


class Handle(QSplitterHandle):
    """Easy to grab, but drawn as a thin line."""

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect()
        line = (QRect(r.width() // 2, 0, 1, r.height()) if self.orientation() == Qt.Horizontal
                else QRect(0, r.height() // 2, r.width(), 1))
        p.fillRect(line, QColor(self.splitter().color))


class Splitter(QSplitter):
    color = "#808080"

    def createHandle(self):
        return Handle(self.orientation(), self)


class Tab(QWidget):
    def __init__(self, view=None):
        super().__init__()
        self.name, self.alert = "", None  # a name the user gave, and the "bell"/"output" mark
        self.result = None  # exit status of a command that ended while the tab was behind
        self.current = view
        self.color = Splitter.color
        self.root = self.splitter(Qt.Horizontal)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.root)
        if view:
            self.root.addWidget(view)

    @staticmethod
    def splitter(orientation):
        s = Splitter(orientation)
        s.setChildrenCollapsible(False)
        s.setHandleWidth(7)
        return s

    def label(self):
        return self.name or self.current.label()

    def views(self, node=None):
        """All terminals, left to right and top to bottom."""
        node = node or self.root
        if not isinstance(node, QSplitter):
            return [node]
        return [v for i in range(node.count()) for v in self.views(node.widget(i))]

    def style(self, color):
        """The color of the lines between panes."""
        self.color = color
        for splitter in [self.root, *self.root.findChildren(Splitter)]:
            splitter.color = color
            for i in range(splitter.count()):
                splitter.handle(i).update()

    def split(self, new, orientation):
        """Put `new` after the current terminal: to its right (Qt.Horizontal) or below it (Qt.Vertical)."""
        view, parent = self.current, self.current.parentWidget()
        index = parent.indexOf(view)
        if parent.count() == 1:
            parent.setOrientation(orientation)
        if parent.orientation() == orientation:
            parent.insertWidget(index + 1, new)
            parent.setSizes([1000] * parent.count())
        else:
            sizes, inner = parent.sizes(), self.splitter(orientation)
            parent.replaceWidget(index, inner)
            inner.addWidget(view)
            inner.addWidget(new)
            inner.setSizes([1000, 1000])
            parent.setSizes(sizes)
            inner.show()
            view.show()
        new.show()
        self.current = new
        self.style(self.color)

    def remove(self, view):
        """Take a terminal out. The one that was before it (or after) becomes current."""
        views = self.views()
        i = views.index(view)
        if self.current is view:
            self.current = views[i - 1] if i else views[1]
        parent = view.parentWidget()
        view.hide()
        view.setParent(None)
        if parent is not self.root and parent.count() == 1:  # a splitter of one is not needed
            outer, only = parent.parentWidget(), parent.widget(0)
            sizes = outer.sizes()
            outer.replaceWidget(outer.indexOf(parent), only)
            outer.setSizes(sizes)
            only.show()
            parent.deleteLater()

    def neighbour(self, key):
        """The terminal next to the current one in the direction of an arrow key, or None."""
        def box(v):
            p = v.mapTo(self, QPoint(0, 0))
            return p.x(), p.y(), p.x() + v.width(), p.y() + v.height()

        x0, y0, x1, y1 = box(self.current)
        best = None
        for view in self.views():
            a0, b0, a1, b1 = box(view)
            gap, overlap = {Qt.Key_Left: (x0 - a1, min(y1, b1) - max(y0, b0)),
                            Qt.Key_Right: (a0 - x1, min(y1, b1) - max(y0, b0)),
                            Qt.Key_Up: (y0 - b1, min(x1, a1) - max(x0, a0)),
                            Qt.Key_Down: (b0 - y1, min(x1, a1) - max(x0, a0))}[key]
            if view is not self.current and gap >= 0 and overlap > 0 and (best is None or (gap, -overlap) < best[0]):
                best = (gap, -overlap), view
        return best and best[1]

    # --- saving
    def save(self, node=None):
        if node is None:
            return {"name": self.name, "current": self.views().index(self.current), "tree": self.save(self.root)}
        if not isinstance(node, QSplitter):
            return {"cwd": node.shell.cwd()}
        if node.count() == 1:
            return self.save(node.widget(0))
        total = sum(node.sizes()) or 1
        return {"split": "h" if node.orientation() == Qt.Horizontal else "v",
                "sizes": [round(s / total, 3) for s in node.sizes()],
                "children": [self.save(node.widget(i)) for i in range(node.count())]}

    @classmethod
    def restore(cls, data, make_view):
        """Build a tab from save()'s result; make_view(folder) makes one terminal."""
        tab = cls()

        def folder(node):
            cwd = node.get("cwd")
            return cwd if isinstance(cwd, str) and os.path.isdir(cwd) else str(Path.home())

        def build(node, parent, depth):
            children = node.get("children") if depth < 6 else None
            if not isinstance(children, list) or not 2 <= len(children) <= 8:
                parent.addWidget(make_view(folder(node)))
                return
            inner = tab.splitter(Qt.Vertical if node.get("split") == "v" else Qt.Horizontal)
            parent.addWidget(inner)
            for child in children:
                build(child if isinstance(child, dict) else {}, inner, depth + 1)
            sizes = node.get("sizes")
            if isinstance(sizes, list) and len(sizes) == len(children):
                inner.setSizes([max(1, int(1000 * s)) for s in sizes if isinstance(s, (int, float))])

        build(data.get("tree") or {}, tab.root, 0)
        views = tab.views()
        current = data.get("current")
        tab.current = views[current] if isinstance(current, int) and 0 <= current < len(views) else views[0]
        tab.name = str(data.get("name") or "")
        return tab


def load_session(path):
    """-> (list of saved tabs, index of the one in front); ([], 0) if there is nothing usable."""
    try:
        data = json.loads(Path(path).read_text())
        tabs = [t for t in data["tabs"][:30] if isinstance(t, dict) and isinstance(t.get("tree"), dict)]
        index = data.get("index")
        return tabs, index if isinstance(index, int) and 0 <= index < len(tabs) else 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], 0
