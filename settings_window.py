"""The settings window: categories on the left, boxes of options on the right. Changes apply at once."""
from html import escape
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QHeaderView, QLabel, QListWidget, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import commands
import mac
import prompts
from effects import EFFECTS
from style import alpha
from themes import THEMES
from widgets import Dropdown, Segmented, Switch, text_font

SCROLLBACK = [1000, 5000, 10000, 50000]
CURSORS = [("", "Theme's own"), ("beam", "Beam"), ("block", "Block"), ("underline", "Underline")]
WEIGHTS = (" Thin", " ExtLt", " ExtraLight", " Light", " Text", " Medm", " Medium", " SmBld", " SemiBold")
NOT_FOR_TEXT = ("Emoji", "SignWriting", "KaTeX")


def terminal_fonts():
    """Fixed-width families fit for a terminal: one entry per family, no emoji or symbol sets."""
    found = []
    for family in QFontDatabase.families():
        name = family.split(" [")[0]  # "Nimbus Mono PS [urw]" is the same family twice
        if (QFontDatabase.isFixedPitch(family) and name not in found
                and not any(word in name for word in NOT_FOR_TEXT)
                and QFontDatabase.WritingSystem.Latin in QFontDatabase.writingSystems(family)):
            found.append(name)
    return [f for f in found if not any(f.endswith(w) and f[:-len(w)] in found for w in WEIGHTS)]


def theme_sample(p, r, theme_id):
    """A tiny picture of a theme: its background with two of its colors."""
    t = THEMES.get(theme_id)
    if not t:
        return
    p.setPen(QPen(alpha("#808080", 130), 1))
    p.setBrush(QColor(t["bg"]))
    p.drawRoundedRect(r, 5, 5)
    p.setPen(Qt.NoPen)
    for i, color in enumerate((t["fg"], t["accent"], t["accent2"])):
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(r.left() + 8 + i * 9, r.center().y()), 3.2, 3.2)


class Light(QWidget):
    """The red window button of a mac theme."""

    def __init__(self, win, run):
        super().__init__()
        self.win, self.run = win, run
        self.setFixedSize(26, 20)

    def enterEvent(self, _):
        self.update()

    def leaveEvent(self, _):
        self.update()

    def mousePressEvent(self, _):
        self.run()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        mac.light(p, self.win.cfg.theme, QPointF(8, 10), "close", self.underMouse(), True)


def button(text, run):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoDefault(False)
    b.clicked.connect(lambda _=False: run())
    return b


def line(*widgets):
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    for w in widgets:
        row.addWidget(w)
    return holder


def option(title, description, *controls):
    """One setting: what it is on the left, its control on the right."""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(16, 10, 16, 10)
    row.setSpacing(16)
    words = QVBoxLayout()
    words.setSpacing(1)
    name = QLabel(title)
    name.setObjectName("option")
    words.addWidget(name)
    if description:
        note = QLabel(description)
        note.setObjectName("note")
        note.setWordWrap(True)
        words.addWidget(note)
    row.addLayout(words, 1)
    row.addWidget(line(*controls), 0, Qt.AlignRight | Qt.AlignVCenter)
    return holder


def card(title, *rows):
    """A heading over a rounded box of settings, separated by thin lines."""
    holder = QWidget()
    column = QVBoxLayout(holder)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(6)
    heading = QLabel(title)
    heading.setObjectName("heading")
    column.addWidget(heading)
    frame = QFrame()
    frame.setObjectName("card")
    inside = QVBoxLayout(frame)
    inside.setContentsMargins(0, 2, 0, 2)
    inside.setSpacing(0)
    for i, row in enumerate(rows):
        if i:
            rule = QFrame()
            rule.setObjectName("rule")
            rule.setFixedHeight(1)
            inside.addWidget(rule)
        inside.addWidget(row)
    column.addWidget(frame)
    return holder


def page(*cards, stretch=True):
    inner = QWidget()
    column = QVBoxLayout(inner)
    column.setContentsMargins(0, 0, 8, 0)
    column.setSpacing(14)
    for c in cards:
        column.addWidget(c)
    if not stretch:
        return inner
    column.addStretch(1)
    scroll = QScrollArea()
    scroll.setWidget(inner)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return scroll


def slider(low, high, moved):
    s = QSlider(Qt.Horizontal)
    s.setRange(low, high)
    s.setFixedWidth(200)
    s.valueChanged.connect(moved)
    return s


class SettingsWindow(QWidget):
    PAGES = ["Appearance", "Prompt", "Background", "Behavior", "Shortcuts"]

    def __init__(self, win):
        super().__init__(win, Qt.Dialog | Qt.FramelessWindowHint)
        self.win, self.capturing, self.picture_shown = win, None, None
        self.setWindowTitle("amgt settings")
        self.setAttribute(Qt.WA_TranslucentBackground)  # for the rounded corners
        self.resize(860, 640)
        self.setMinimumSize(760, 520)

        self.categories = QListWidget()
        self.categories.addItems(self.PAGES)
        self.categories.setFixedWidth(160)
        self.pages = QStackedWidget()
        self.categories.currentRowChanged.connect(self.pages.setCurrentIndex)
        for build in (self.appearance, self.prompt, self.background, self.behavior, self.shortcuts):
            self.pages.addWidget(build())
        self.categories.setCurrentRow(0)

        title = QLabel("Settings")
        title.setObjectName("title")
        self.close_button = button("×", self.close)
        self.close_button.setObjectName("close")
        self.light = Light(win, self.close)  # takes the place of × under a mac theme
        header = QHBoxLayout()
        header.addWidget(self.light)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.close_button)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self.categories)
        body.addWidget(self.pages, 1)
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 10, 16, 16)
        column.addLayout(header)
        column.addLayout(body, 1)
        self.ok = button("OK", self.close)  # changes apply as they are made; this is the way out
        self.ok.setObjectName("ok")
        self.ok.setMinimumWidth(110)
        column.addSpacing(8)
        column.addWidget(self.ok, 0, Qt.AlignRight)

    # --- the pages
    def theme_now(self):
        return self.win.cfg.theme

    def appearance(self):
        win, now = self.win, self.theme_now
        self.theme = Dropdown(now, choose=self.apply(lambda v: win.set_theme(v, save=True)), preview=theme_sample)
        fonts = [("", "Default")] + [(f, f) for f in terminal_fonts()]
        self.font_box = Dropdown(now, fonts, self.apply(win.set_font), font_of=lambda family: family)
        self.size_box = QSpinBox()
        self.size_box.setRange(6, 40)
        self.size_box.setFixedSize(56, 34)
        self.size_box.setButtonSymbols(QSpinBox.NoButtons)
        self.size_box.setAlignment(Qt.AlignCenter)
        self.size_box.valueChanged.connect(self.apply(win.zoom))
        down, up = button("−", self.size_box.stepDown), button("+", self.size_box.stepUp)
        for b in (down, up):
            b.setFixedSize(34, 34)
            b.setObjectName("step")
        self.cursor_box = Segmented(now, CURSORS, self.apply(win.set_cursor))
        self.see_through = slider(0, 80, self.apply(lambda v: win.set_opacity(1 - v / 100)))
        self.see_through_text = QLabel()
        self.see_through_text.setFixedWidth(40)
        return page(
            card("Theme",
                 option("Color theme", "Colors and window style", self.theme),
                 option("Make your own", "Change any color in the theme editor",
                        button("Edit theme…", self.edit_theme))),
            card("Text",
                 option("Font", "Fixed-width fonts on this computer", self.font_box),
                 option("Size", "Also Ctrl+Shift and + or −", down, self.size_box, up),
                 option("Cursor", "", self.cursor_box)),
            card("Window",
                 option("Transparency", "Also Ctrl+Shift with the mouse wheel", self.see_through,
                        self.see_through_text, button("Reset", self.apply(lambda: win.set_opacity(None))))))

    def prompt(self):
        self.prompt_box = Dropdown(self.theme_now, prompts.choices(), self.apply(self.win.set_prompt), width=280)
        self.sample = QLabel()
        self.sample.setObjectName("sample")
        self.sample.setTextFormat(Qt.RichText)
        self.sample.setMinimumHeight(76)
        holder = QWidget()
        inside = QVBoxLayout(holder)
        inside.setContentsMargins(16, 12, 16, 12)
        inside.addWidget(self.sample)
        cards = [card("zsh prompt",
                      option("Style", "For new tabs. Your .zshrc is not changed.", self.prompt_box),
                      holder,
                      option("Try it", "Tabs that are already open keep their prompt",
                             button("Open a new tab", self.try_prompt)))]
        self.line_card = None
        if prompts.has_powerlevel10k():
            cards.append(self.line_settings())
            cards.append(card("Powerlevel10k", option(
                "Setup wizard", "Changes your own prompt in ~/.p10k.zsh", button("Configure…", self.configure))))
        return page(*cards)

    def line_settings(self):
        """The line above where you type, of a Powerlevel10k prompt."""
        now, win = self.theme_now, self.win

        def change(key, value):
            win.set_prompt_line({**win.cfg.prompt_line, key: value})

        def swatch(p, r, color):
            t = now()
            p.setPen(QPen(alpha("#808080", 130), 1))
            p.setBrush(QColor(t["ansi"]["brightblack" if color == "grey" else color]) if color else Qt.NoBrush)
            p.drawEllipse(r.center(), 7, 7)

        self.look_box = Dropdown(now, [(key, look[0]) for key, look in prompts.LOOKS.items()] + [("", "My own mix")],
                                 self.apply(lambda v: v and win.set_prompt_line(
                                     prompts.with_look(win.cfg.prompt_line, v))), width=260)
        rows = [option("Colors", "New tabs. Your files are not changed.", self.look_box)]
        self.line_switches, self.line_boxes = {}, {}
        def switch_for(key):
            control = Switch(now)
            # Ask the switch itself: `clicked` does not hand its state to every kind of function.
            control.clicked.connect(lambda _=False: self.apply(change)(key, control.isChecked()))
            return control

        tags = self.tags_switch = switch_for("tags")
        rows.append(option("Path as tags", "Folder, branch, time and > as rounded tags", tags))
        for key, title in prompts.LINE_PARTS:
            control = self.line_switches[key] = switch_for(key)
            rows.append(option(title, "", control))
        colors = [("", "As it is")] + [(name, name.capitalize()) for name in prompts.COLORS]
        for key, title in prompts.LINE_COLORS:
            box = self.line_boxes[key] = Dropdown(now, colors, self.apply(lambda v, key=key: change(key, v)),
                                                  preview=swatch, width=180)
            rows.append(option(title, "", box))
        rows.append(option("Start over", "Back to the line as your own files make it",
                           button("Reset", self.apply(lambda: win.set_prompt_line({})))))
        self.line_card = card("Prompt line  ·  when Style is “My own”", *rows)
        return self.line_card

    def line_sample(self):
        """A sketch of the line with the changes made to it."""
        t, line = self.win.cfg.theme, self.win.cfg.prompt_line

        def span(text, key, usual):
            color = line.get(key)
            color = t["ansi"]["brightblack" if color == "grey" else color] if color else usual
            back = "background-color:#1c1c1c;" if line.get("background", True) else ""
            return f'<span style="color:{color};{back}">{escape(text)}</span>'

        tags = line.get("tags", True)
        folder, branch = (" ~ › projects › demo ", " ⎇ main ") if tags else (" ~/projects/demo ", " on main ")
        html = span(folder, "folder_color", t["fg"] if tags else "#0087af") if line.get("folder", True) else ""
        if line.get("git", True):
            html += (" " if tags else "") + span(branch, "git_color", t["accent2"] if tags else "#5fd700")
        html += span("·" * 22 if line.get("dots", True) else " " * 22, "dots_color", "#444444").replace(
            "background-color:#1c1c1c;", "")
        if line.get("time", True):
            html += span(" at 16:42:04 ", "time_color", "#5f8787")
        above = "\n" if line.get("blank", True) else ""
        back = f"background-color:{t['bar']};" if tags else ""
        return f'{above}{html}\n<span style="color:{t["ansi"]["green"]};{back}">{" &gt; " if tags else "&gt;"}</span> ▏'

    def sync_line(self):
        if not self.line_card:
            return
        cfg = self.win.cfg
        self.line_card.setEnabled(not cfg.prompt)
        self.look_box.show_value(prompts.look_of(cfg.prompt_line))
        self.tags_switch.setChecked(cfg.prompt_line.get("tags", True))
        for key, control in self.line_switches.items():
            control.setChecked(cfg.prompt_line.get(key, True))
        for key, box in self.line_boxes.items():
            box.show_value(cfg.prompt_line.get(key, ""))

    def sync_sample(self):
        t, choice = self.win.cfg.theme, self.win.cfg.prompt
        if choice in prompts.PRESETS:
            html = "".join(f'<span style="color:{t["ansi"].get(color, t["fg"])}">{escape(text)}</span>'
                           for text, color in prompts.PRESETS[choice][2]).replace("\n", "<br>")
            self.sample.setText(f'<pre style="font-family:DejaVu Sans Mono; margin:0">{html}▏</pre>')
        elif not choice and self.line_card:
            self.sample.setText(f'<pre style="font-family:DejaVu Sans Mono; margin:0">{self.line_sample()}</pre>')
        else:
            self.sample.setText("Your own prompt, as set up in .zshrc." if not choice
                                else "No preview for oh-my-zsh themes: open a new tab to see it.")

    def try_prompt(self):
        self.close()
        self.win.activateWindow()
        self.win.new_tab()

    def configure(self):
        self.close()
        self.win.activateWindow()
        self.win.configure_powerlevel10k()

    def background(self):
        win = self.win
        self.preview = QLabel()
        self.preview.setObjectName("preview")
        self.preview.setFixedSize(256, 144)
        self.preview.setAlignment(Qt.AlignCenter)
        self.image_name = QLabel()
        self.image_name.setObjectName("note")
        self.choose = button("Choose image…", self.choose_image)
        self.remove = button("Remove image", self.apply(lambda: win.set_image("")))
        self.strength = slider(10, 100, self.apply(
            lambda v: win.step_image_strength(v / 100 - win.cfg.image_strength)))
        self.strength_text = QLabel()
        self.strength_text.setFixedWidth(40)
        self.animation = Dropdown(self.theme_now, EFFECTS, self.apply(win.set_animation), width=220)
        pick = QWidget()
        inside = QHBoxLayout(pick)
        inside.setContentsMargins(16, 12, 16, 12)
        inside.setSpacing(16)
        inside.addWidget(self.preview)
        side = QVBoxLayout()
        side.addStretch(1)
        for widget in (self.image_name, self.choose, self.remove):
            side.addWidget(widget)
        side.addStretch(1)
        inside.addLayout(side, 1)
        return page(
            card("Picture", pick,
                 option("Strength", "How clearly the picture shows", self.strength, self.strength_text)),
            card("Animation",
                 option("Effect", "Uses some processor time while the window is focused", self.animation)))

    def behavior(self):
        win = self.win
        self.scrollback = Segmented(self.theme_now, [(n, f"{n:,}") for n in SCROLLBACK],
                                    self.apply(win.set_scrollback))
        self.checks = []

        def switch(title, description, field, toggle):
            control = Switch(self.theme_now)
            control.clicked.connect(lambda _=False, run=self.apply(toggle): run())
            self.checks.append((field, control))
            return option(title, description, control)

        return page(
            card("History", option("Scrollback", "Lines kept above the screen", self.scrollback)),
            card("Text",
                 switch("Highlighting", "Color errors, links and numbers in plain output", "highlight",
                        win.toggle_highlight),
                 switch("Persian and Arabic", "Join the letters and show them right to left", "rtl", win.toggle_rtl)),
            card("Tabs and panes",
                 switch("Reopen tabs", "Bring back tabs, splits and folders on start", "restore",
                        win.toggle_restore),
                 switch("Dim other panes", "Fade the splits you are not typing in", "dim", win.toggle_dim)),
            card("Commands",
                 switch("Command marks", "Green or red bar beside each prompt (new tabs)", "marks",
                        win.toggle_marks),
                 switch("Notifications", "When a long command ends and you are not looking", "notify",
                        win.toggle_notify),
                 switch("Paste warning", "Ask before pasting lines that would run at once", "paste_warning",
                        win.toggle_paste_warning)))

    def shortcuts(self):
        self.keys = QTreeWidget()
        self.keys.setHeaderLabels(["Action", "Shortcut"])
        self.keys.setRootIsDecorated(False)
        self.keys.setUniformRowHeights(True)
        self.keys.header().setStretchLastSection(True)
        self.keys.header().setSectionResizeMode(0, QHeaderView.Fixed)
        self.keys.header().resizeSection(0, 280)
        for name, label, _ in commands.ACTIONS:
            item = QTreeWidgetItem([label, ""])
            item.setData(0, Qt.UserRole, name)
            self.keys.addTopLevelItem(item)
        self.keys.setCurrentItem(self.keys.topLevelItem(0))
        self.keys.itemDoubleClicked.connect(lambda *_: self.start_capture())
        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        buttons = QHBoxLayout()
        for b in (button("Change…", self.start_capture), button("Remove", self.remove_keys),
                  button("Reset all", self.reset_keys)):
            buttons.addWidget(b)
        buttons.addStretch(1)
        inner = page(self.keys, self.note, stretch=False)
        inner.layout().insertLayout(1, buttons)
        return inner

    # --- keeping the widgets and the terminal in step
    def apply(self, change):
        def run(*args):
            change(*args)
            self.sync()
        return run

    def open(self):
        self.stop_capture("Double-click an action to change its shortcut. F2 (drop-down) is set in KDE's settings.")
        self.sync()
        if not self.isVisible():
            if self.win.windowFlags() & Qt.WindowStaysOnTopHint:  # or it opens under the drop-down
                self.setWindowFlag(Qt.WindowStaysOnTopHint)
            middle = self.win.frameGeometry().center()
            self.move(middle.x() - self.width() // 2, max(0, middle.y() - self.height() // 2))
        self.show()
        self.raise_()
        self.activateWindow()

    def sync(self):
        cfg, win = self.win.cfg, self.win
        quiet = (self.size_box, self.see_through, self.strength)
        for w in quiet:
            w.blockSignals(True)
        self.theme.fill([(i, t["label"]) for i, t in THEMES.items()])
        self.theme.show_value(cfg.theme_id)
        self.font_box.show_value(cfg.font)
        self.size_box.setValue(cfg.size)
        self.cursor_box.show_value(cfg.cursor)
        self.see_through.setValue(round((1 - win.opacity()) * 100))
        self.see_through_text.setText(f"{self.see_through.value()}%")
        self.strength.setValue(round(cfg.image_strength * 100))
        self.strength_text.setText(f"{self.strength.value()}%")
        for w in quiet:
            w.blockSignals(False)
        self.animation.show_value(cfg.animation)
        self.scrollback.show_value(cfg.scrollback)
        for field, check in self.checks:
            check.setChecked(getattr(cfg, field))
        self.sync_picture()
        self.prompt_box.show_value(cfg.prompt)
        self.sync_line()
        self.sync_sample()
        for i in range(self.keys.topLevelItemCount()):
            item = self.keys.topLevelItem(i)
            name = item.data(0, Qt.UserRole)
            item.setText(1, "press keys…" if name == self.capturing
                         else ",  ".join(commands.shortcuts(cfg.keys, name)) or "none")
        self.restyle()

    def sync_picture(self):
        path = self.win.cfg.image
        self.remove.setEnabled(bool(path))
        self.strength.setEnabled(bool(path))
        self.image_name.setText(Path(path).name if path else "No picture: the theme's own background is shown.")
        if path != self.picture_shown:
            self.picture_shown = path
            picture = QPixmap(path) if path else QPixmap()
            if picture.isNull():
                self.preview.setText("No image" if not path else "Cannot read this image")
            else:
                self.preview.setPixmap(picture.scaled(self.preview.size(), Qt.KeepAspectRatio,
                                                      Qt.SmoothTransformation))

    def restyle(self):
        t = self.win.cfg.theme
        is_mac = t.get("chrome") == "mac"
        self.light.setVisible(is_mac)
        self.close_button.setVisible(not is_mac)
        chosen = f"background: {t['accent']}; color: #ffffff;" if is_mac else f"background: {t['sel']}; color: {t['fg']};"
        line_color = alpha(t["dim"], 90).name(QColor.HexArgb)
        self.setFont(text_font(10))
        self.setStyleSheet(f"""
            QWidget {{ color: {t['fg']}; }}
            QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{ background: transparent; }}
            QLabel {{ background: transparent; }}
            QLabel#title {{ font-size: 15pt; font-weight: bold; }}
            QLabel#heading {{ color: {t['dim']}; font-weight: bold; padding-left: 4px; }}
            QLabel#note {{ color: {t['dim']}; font-size: 9pt; }}
            QLabel#preview {{ border: 1px solid {line_color}; border-radius: 10px; color: {t['dim']}; }}
            QLabel#sample {{ background: {t['bg']}; border: 1px solid {line_color}; border-radius: 9px;
                padding: 10px 12px; }}
            QFrame#card {{ background: {t['bar']}; border: 1px solid {line_color}; border-radius: 12px; }}
            QFrame#rule {{ background: {line_color}; border: 0; margin: 0 16px; }}
            QListWidget, QTreeWidget {{ background: {t['bar']}; border: 1px solid {line_color};
                border-radius: 12px; padding: 6px; outline: 0; }}
            QListWidget::item {{ padding: 9px 10px; border-radius: 8px; }}
            QTreeWidget::item {{ padding: 5px; }}
            QListWidget::item:selected, QTreeWidget::item:selected {{ {chosen} }}
            QHeaderView::section {{ background: {t['bar']}; color: {t['dim']}; border: 0; padding: 5px; }}
            QPushButton, QSpinBox {{ background: {t['bg']}; border: 1px solid {line_color};
                border-radius: 9px; padding: 7px 14px; }}
            QSpinBox {{ padding: 4px; }}
            QPushButton#step {{ padding: 0; font-size: 13pt; }}
            QPushButton:hover, QPushButton:focus, QSpinBox:focus {{ border-color: {t['accent']}; }}
            QPushButton:pressed {{ background: {t['sel']}; }}
            QPushButton:disabled {{ color: {t['dim']}; border-color: {line_color}; }}
            QPushButton#ok {{ background: {t['accent']}; border-color: {t['accent']}; font-weight: bold;
                color: {'#ffffff' if is_mac else t['bg']}; }}
            QPushButton#ok:hover, QPushButton#ok:focus {{ border-color: {t['fg']}; }}
            QPushButton#close {{ background: transparent; border: 0; font-size: 16pt; padding: 0 6px; }}
            QSlider {{ background: transparent; }}
            QSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: {line_color}; }}
            QSlider::sub-page:horizontal {{ border-radius: 3px; background: {t['accent']}; }}
            QSlider::handle:horizontal {{ width: 18px; margin: -6px 0; border-radius: 9px; background: #ffffff;
                border: 1px solid {line_color}; }}
            QScrollBar:vertical {{ background: transparent; width: 7px; }}
            QScrollBar::handle:vertical {{ background: {line_color}; border-radius: 3px; min-height: 30px; }}
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page
                {{ height: 0; background: transparent; }}
        """)
        self.update()

    # --- actions
    def edit_theme(self):
        self.close()
        self.win.activateWindow()
        self.win.edit_theme()

    def choose_image(self):
        self.win.choose_image(self)
        self.sync()

    def selected(self):
        item = self.keys.currentItem()
        return item.data(0, Qt.UserRole) if item else None

    def start_capture(self):
        if self.selected():
            self.capturing = self.selected()
            self.note.setText("Press the new shortcut. Esc cancels.")
            self.grabKeyboard()
            self.sync()

    def stop_capture(self, note=""):
        if self.capturing:
            self.capturing = None
            self.releaseKeyboard()
        self.note.setText(note)

    def remove_keys(self):
        if self.selected():
            self.win.cfg.keys[self.selected()] = []
            self.win.cfg.save()
            self.stop_capture("Shortcut removed.")
            self.sync()

    def reset_keys(self):
        self.win.cfg.keys.clear()
        self.win.cfg.save()
        self.stop_capture("Shortcuts are back to their defaults.")
        self.sync()

    def capture(self, e):
        key, mods = e.key(), e.modifiers()
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_AltGr, Qt.Key_Meta):
            return
        cfg, text = self.win.cfg, self.win.combo_of(e)
        if key == Qt.Key_Escape and not mods:
            self.stop_capture()
        elif not text or not commands.bindable(text):
            self.note.setText("That would get in the way of typing. Use Ctrl, Alt or an F key.")
            return
        else:
            loser = commands.assign(cfg.keys, self.capturing, text)
            cfg.save()
            self.stop_capture(f"{text} was taken from “{commands.LABELS[loser]}”." if loser else "Saved.")
        self.sync()

    # --- events
    def event(self, e):
        if self.capturing and e.type() in (QEvent.KeyPress, QEvent.ShortcutOverride):
            if e.type() == QEvent.KeyPress:
                self.capture(e)
            e.accept()
            return True
        if e.type() == QEvent.WindowActivate:
            self.sync()  # a shortcut in the terminal may have changed something
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()

    def closeEvent(self, e):
        self.stop_capture()
        e.accept()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.windowHandle().startSystemMove()  # no title bar of its own to drag by

    def paintEvent(self, _):
        p, t = QPainter(self), self.win.cfg.theme
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(mac.edge(t, alpha(t["accent"], 150)), 1))
        p.setBrush(QColor(t["bg"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 16, 16)
