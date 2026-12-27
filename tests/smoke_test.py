#!/usr/bin/env python3
"""End-to-end smoke test: drives a real bash inside the real window, without a display.

Run from the project root:  .venv/bin/python tests/smoke_test.py [folder for theme screenshots]
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SHELL"] = "/bin/bash"
os.environ["HISTFILE"] = "/dev/null"  # do not add test commands to the user's history
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()  # never touch the user's settings
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import pyte  # noqa: E402
import myterm  # noqa: E402

CTRL, SHIFT = Qt.ControlModifier, Qt.ShiftModifier
app = QApplication([])
win = myterm.Window()
win.show()
term = win.term


def text():
    return "\n".join(line.rstrip() for line in term.screen.display).strip()


def wait(condition, what, ms=5000):
    for _ in range(ms // 20):
        if condition():
            return print("ok  ", what)
        QTest.qWait(20)
    sys.exit(f"FAIL {what}\n--- screen ---\n{text()}")


def run(command):
    term.paste(command)  # QTest.keyClicks only accepts ASCII
    QTest.keyClick(term, Qt.Key_Return)


def point(col, row):
    return QPoint(int(myterm.GUTTER + col * term.cw + 1), int(row * term.ch + term.ch / 2))


QTest.qWait(500)
run("PS1='$ '; clear")
run("printf '\\e[31mred\\e[0m plain\\n'; stty size")
wait(lambda: f"{term.screen.lines} {term.screen.columns}" in text(), "shell runs and knows the window size")
row = next(y for y, s in enumerate(term.screen.display) if s.startswith("red plain"))
assert term.screen.buffer[row][0].fg == "red"

QTest.mousePress(term, Qt.LeftButton, Qt.NoModifier, point(4, row))
QTest.mouseMove(term, point(9, row))
QTest.mouseRelease(term, Qt.LeftButton, Qt.NoModifier, point(9, row))
QTest.keyClick(term, Qt.Key_C, CTRL | SHIFT)
wait(lambda: app.clipboard().text() == "plain", "select with the mouse and copy")

run("sleep 30")
QTest.qWait(300)
QTest.keyClick(term, Qt.Key_C, CTRL)
wait(lambda: "^C" in text(), "Ctrl+C interrupts")

run("clear; seq 300")
wait(lambda: "\n300\n" in text(), "long output")
term.screen.prev_page()
assert "\n300\n" not in text()
term.to_bottom()
wait(lambda: "\n300\n" in text(), "scroll back and return")

run("less /etc/passwd")
wait(lambda: term.screen.saved, "less opens the alternate screen")
QTest.keyClicks(term, "q")
wait(lambda: not term.screen.saved and "less /etc/passwd" in text(), "previous screen comes back")

spans = myterm.highlight("ERROR 10.0.0.1:80 https://a.io -v -rw-r--r--")
assert spans[0][0] == "red" and spans[6][0] == "cyan" and spans[18] == ("blue", True)
assert spans[31][0] == "magenta" and 34 not in spans
print("ok   highlight rules")

line = "> git clone https://a.io/x.git"
spans = myterm.git_highlight(line)
assert spans[2] == ("green", False) and spans[6] == ("yellow", False) and spans[12] == ("blue", True)
assert 0 not in spans and 11 not in spans
assert set(myterm.git_highlight("git -C dir commit -m x")) == {0, 1, 2, *range(11, 17)}
assert 10 in myterm.git_highlight("git stash pop")
for other in ("on git:(main) add", "digit add", "git is a tool", "ls .git add"):
    assert not myterm.git_highlight(other), other
cells = pyte.Screen(60, 1)
pyte.Stream(cells).feed("\x1b[32mgit \x1b[37mclone \x1b[31mhttps://a.io")
plain, git = myterm.highlight(cells.display[0]), myterm.git_highlight(cells.display[0])
painted = [myterm.tint(cells.buffer[0][x], x, plain, git) for x in (0, 4, 10)]
assert painted == [None, ("yellow", False), None]  # green and red are the shell's; white is plain text
print("ok   git commands")

assert myterm.prompts.checked_line({"time": False, "git": "x", "git_color": "$(id)", "dots_color": "red",
                                    "folder_color": ["blue"], "rm": False}) == {"time": False, "dots_color": "red"}
assert myterm.prompts.line_script({"tags": False}) == "# written by amgt\np10k reload\n"
assert "amgt_path" in myterm.prompts.line_script({})
script = myterm.prompts.line_script({"time": False, "background": False, "git_color": "blue", "tags": False})
assert ":#time}" in script and "BACKGROUND=\n" in script and "%4F" in script and ":#dir}" not in script
for look in myterm.prompts.LOOKS:
    assert myterm.prompts.look_of(myterm.prompts.with_look({"git": False}, look)) == look
assert myterm.prompts.with_look({"git": False, "background": False}, "own") == {"git": False}
tags = myterm.prompts.checked_line({"tags": False, "folder": False})
assert tags == {"tags": False, "folder": False}
assert myterm.prompts.with_look(tags, "theme")["tags"] is False
tags = {"folder": False}
assert "prompt_amgt_path" in myterm.prompts.line_script(tags) and "#010204" in myterm.prompts.line_script(tags)
assert "TIME_CONTENT_EXPANSION" in myterm.prompts.line_script(tags)
assert "PROMPT_CHAR" not in myterm.prompts.line_script({"tags": False})
print("ok   prompt line settings")

QTest.keyClick(term, Qt.Key_P, CTRL | SHIFT)
QTest.keyClick(win.picker, Qt.Key_Down)
QTest.keyClick(win.picker, Qt.Key_Escape)
assert win.cfg.theme_id == "midnight"
QTest.keyClick(term, Qt.Key_P, CTRL | SHIFT)
QTest.keyClick(win.picker, Qt.Key_Down)
QTest.keyClick(win.picker, Qt.Key_Return)
assert myterm.Settings().theme_id == "tilework"
print("ok   theme picker cancels and saves")

# --- tabs
def key(k, mods=Qt.NoModifier):
    QTest.keyClick(win.term, k, mods)


def check(condition, what):
    assert condition, what
    print("ok  ", what)


first = term
run("cd /usr/share")
QTest.qWait(300)
key(Qt.Key_T, CTRL | SHIFT)
term = win.term
QTest.qWait(500)
run("PS1='$ '; clear; pwd")
wait(lambda: "\n/usr/share\n" in f"\n{text()}\n", "new tab starts in the same folder")
run("ls -l /proc/$$/fd | grep -c ptmx")
wait(lambda: "\n0\n" in f"\n{text()}\n", "tabs do not leak terminals into each other")
key(Qt.Key_Tab, CTRL)
check(win.term is first, "Ctrl+Tab switches tabs")
QTest.keyClick(win.term, Qt.Key_Right, Qt.ShiftModifier)
check(win.term is not first, "Shift+Right goes to the next tab")
QTest.keyClick(win.term, Qt.Key_Left, Qt.ShiftModifier)
check(win.term is first, "Shift+Left goes back")
key(Qt.Key_2, Qt.AltModifier)
check(win.term is term, "Alt+number switches tabs")
key(Qt.Key_PageUp, CTRL | SHIFT)
check([t.current for t in win.tabs] == [term, first] and win.index == 0, "tabs can be reordered")
win.bar.start_rename(0)
win.bar.editor.setText("work")
QTest.keyClick(win.bar.editor, Qt.Key_Return)
check(win.tabs[0].label() == "work" and not win.bar.editor.isVisible(), "rename a tab")

run("sleep 30")
wait(term.shell.busy, "a running program is noticed")
key(Qt.Key_W, CTRL | SHIFT)
check(win.confirm.isVisible(), "closing a busy tab asks first")
QTest.keyClick(win.confirm, Qt.Key_Escape)
check(len(win.tabs) == 2, "Esc keeps the tab")
win.close()
check(win.isVisible() and win.confirm.isVisible(), "closing a busy window asks first")
QTest.keyClick(win.confirm, Qt.Key_Escape)
key(Qt.Key_C, CTRL)
wait(lambda: not term.shell.busy(), "program stopped")
run("exit")
wait(lambda: win.views() == [first], "exiting a shell closes only its tab")
term = first

# --- splits
def shown(view):
    return "\n".join(line.rstrip() for line in view.screen.display).strip()


key(Qt.Key_E, CTRL | SHIFT)
right = win.term
QTest.qWait(400)
key(Qt.Key_O, CTRL | SHIFT)
below = win.term
QTest.qWait(400)
check(win.tab.views() == [first, right, below] and len(win.tabs) == 1, "split right, then down")
check(first.width() < win.width() * .6 and right.height() < first.height() * .6
      and below.shell.cwd() == first.shell.cwd(), "panes share the space and the folder")
key(Qt.Key_Up, CTRL | SHIFT)
check(win.term is right, "Ctrl+Shift+Up moves to the pane above")
key(Qt.Key_Left, CTRL | SHIFT)
check(win.term is first, "Ctrl+Shift+Left moves to the pane on the left")
QTest.mouseClick(below, Qt.LeftButton, Qt.NoModifier, QPoint(50, 50))
check(win.term is below, "a click moves to that pane")
run_in = below
term = below
run("exit")
wait(lambda: win.tab.views() == [first, right], "exiting a pane's shell closes only that pane")
term = right
win.focus_pane(right)
run("sleep 30")
wait(right.shell.busy, "a program runs in a pane")
key(Qt.Key_W, CTRL | SHIFT)
check(win.confirm.isVisible(), "closing a busy pane asks first")
QTest.keyClick(win.confirm, Qt.Key_Return)
wait(lambda: win.views() == [first] and win.term is first, "then closes it")
term = first

# --- command blocks (the test shell is bash)
run("clear")
QTest.qWait(400)
run("printf 'one\\ntwo\\n'")
wait(lambda: term.last_block() and term.last_block().done, "bash reports when a command ends")
good = term.last_block()
check(good.status == 0 and term.block_text(good) == "one\ntwo", "and its status and output")
run("sleep 1.2; false")
wait(lambda: term.last_block() is not good and term.last_block().done, "a failing command")
bad = term.last_block()
check(bad.status == 1 and bad.duration >= 1.15 and bad.summary().startswith("exit 1"), f"is marked as failed, with its time ({bad.status} {bad.duration:.3f})")
check("printf" in term.block_text(good, prompt=True), "a block can be copied with its command")
app.clipboard().clear()
term.copy_block(good)
check(app.clipboard().text() == "one\ntwo", "copy output")
run("seq 200")
wait(lambda: term.last_block() is not bad and term.last_block().done, "a long output")
key(Qt.Key_Z, CTRL | SHIFT)
check(term.screen.history.bottom and "seq 200" in shown(term), "Ctrl+Shift+Z jumps to the prompt above")
key(Qt.Key_X, CTRL | SHIFT)
check(not term.screen.history.bottom, "Ctrl+Shift+X comes back down")
size = win.size()
win.resize(600, size.height())
QTest.qWait(400)
check(term.block_text(good) == "one\ntwo", "marks survive rewrapping")
row = term.screen.line(term.lines_with("block")[-1][0])
wide = term.screen.columns + 30
cells = [term.screen.default_char._replace(data=c) for c in "path " + "." * (wide - 13) + " at 9:00"]
row.clear()
row.update(enumerate(cells))
cut = myterm.shorten_filler(row, wide, term.screen.columns)
line = "".join(row[x].data for x in range(len(row)))
check(cut and len(line) == term.screen.columns and line.startswith("path .") and line.endswith(". at 9:00"),
      "a full-width prompt is shortened instead of wrapped")
win.resize(size)
QTest.qWait(400)

# --- search, scrollback, wrapped lines, resize
run("clear; seq 500; echo NEEDLE; seq 500")
wait(lambda: text().endswith("500\n$"), "output for search")
key(Qt.Key_F, CTRL | SHIFT)
win.search.field.setText("needle")
check(term.sel and term.sel_text == "NEEDLE" and "NEEDLE" in text(), "search finds text in the scrollback")
QTest.keyClick(win.search.field, Qt.Key_Escape)
top = len(term.screen.history.top)
before = term.screen.display[0]
term.shell.write(b"echo more\r")
QTest.qWait(400)
check(term.screen.display[0] == before and len(term.screen.history.top) == top,
      "new output does not move a scrolled-back view")
key(Qt.Key_End, SHIFT)
check(not term.screen.history.bottom and "more" in text(), "Shift+End returns to the bottom")

run("clear; printf 'x%.0s' $(seq 250); echo")
wait(lambda: "xxxx" in text() and text().endswith("$"), "long line")
key(Qt.Key_A, CTRL | SHIFT)
check("x" * 250 in term.sel_text, "a wrapped line copies as one line")

# --- rewrapping
def screen_lines():
    return [term.row_text(n).rstrip() for n in range(len(term.screen.history.top) + term.screen.lines)]


run("clear; echo start; printf 'abcdefghij%.0s' $(seq 12); echo; echo 'short line'")
wait(lambda: text().endswith("short line\n$"), "output for rewrapping")
long = "abcdefghij" * 12
size = win.size()
win.resize(600, size.height())
QTest.qWait(300)
cols = term.screen.columns
check(cols < 100 and long[:cols] in screen_lines() and long[cols:2 * cols].rstrip() in screen_lines(),
      "a narrower window wraps long lines again")
key(Qt.Key_A, CTRL | SHIFT)
check(long in term.sel_text, "and they still copy as one line")
win.resize(1300, size.height())
QTest.qWait(300)
check(long in screen_lines() and "short line" in screen_lines(), "a wider window joins them back")
win.resize(size)
QTest.qWait(300)
run("less /etc/passwd")
wait(lambda: term.screen.saved, "less opens before resizing")
win.resize(600, size.height())
QTest.qWait(300)
win.resize(size)
QTest.qWait(300)
QTest.keyClicks(term, "q")
wait(lambda: not term.screen.saved and "short line" in screen_lines(),
     "the screen behind a full-screen program is rewrapped, not lost")

# --- Persian
run("clear; printf 'x \\u0645\\u06cc\\u200c\\u0631\\u0648\\u0645 END\\n'")
wait(lambda: any(line.endswith("END") and line.startswith("x ") for line in screen_lines()),
     "text after a half space is not lost")
row = next(y for y, s in enumerate(term.screen.display) if s.startswith("x "))
layout = term.bidi(term.screen.buffer[row])
check(layout and layout[2][2] > layout[2][5], "Persian is shown right to left")
seen = []
myterm_highlight = myterm.highlight
myterm.highlight = lambda line: seen.append(line) or myterm_highlight(line)
term.repaint()
term.grab()
myterm.highlight = myterm_highlight
check(seen and all(len(line) == term.screen.columns for line in seen), "a half space does not shift the highlighting")
QTest.mouseClick(term, Qt.LeftButton, Qt.NoModifier, point(layout[2][2], row), 600)
QTest.mouseDClick(term, Qt.LeftButton, Qt.NoModifier, point(layout[2][3], row))
check(term.sel_text == "می\u200cروم", "double click copies the word in typed order, with its half space")
win.toggle_rtl()
check(term.bidi(term.screen.buffer[row]) is None, "it can be turned off")
win.toggle_rtl()
if len(sys.argv) > 1:
    run("clear; echo 'سلام دنیا، این یک آزمایش است. می‌روم لا'; echo '> گچ پژ abc 123 (تست)'")
    QTest.qWait(400)
    win.grab().save(f"{sys.argv[1]}/persian.png")

run("clear; seq 15")
wait(lambda: text().endswith("15\n$"), "output before shrinking")
size = win.size()
win.resize(size.width(), 260)
QTest.qWait(200)
everything = [term.row_text(n).strip() for n in range(len(term.screen.history.top) + term.screen.lines)]
check(all(str(n) in everything for n in range(1, 16)) and text().endswith("15\n$"),
      "a shorter window keeps lines in the scrollback")
win.resize(size)

# --- input, menu, arguments
run("clear; cat > /dev/null")
QTest.qWait(300)
term.paste("abc def ghi\n" * 20000)
check(term.shell.pending, "a large paste does not block the window")
wait(lambda: not term.shell.pending, "and it is delivered completely", 20000)
key(Qt.Key_D, CTRL)
wait(lambda: not term.shell.busy(), "cat ends")
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QKeyEvent, QMouseEvent  # noqa: E402
run("sleep 30")
wait(term.shell.busy, "sleep starts")
QApplication.sendEvent(term, QKeyEvent(QEvent.KeyPress, 0x0632, CTRL, 54, 0, 0, "ز"))  # C on a Persian layout
wait(lambda: not term.shell.busy(), "Ctrl+C works on a Persian keyboard layout")
labels = [item[0] for item in win.menu_items() if item]
check("New tab" in labels and len(win.build_menu().actions()) > 10, "right-click menu builds")
check(myterm.parse_args(["--workdir", "/tmp", "-e", "htop", "-d", "5"]) == (["htop", "-d", "5"], "/tmp", False),
      "command line arguments")
key(Qt.Key_F11, CTRL | SHIFT)
check(win.isFullScreen(), "full screen on")
key(Qt.Key_F11, CTRL | SHIFT)
check(not win.isFullScreen(), "full screen off")

# --- theme list
key(Qt.Key_P, CTRL | SHIFT)
for _ in myterm.THEMES:
    QTest.keyClick(win.picker, Qt.Key_Down)
    shown = win.picker.ids[win.picker.first:win.picker.first + win.picker.visible]
    assert win.cfg.theme_id in shown and win.picker.geometry().bottom() < win.height()
QTest.keyClick(win.picker, Qt.Key_Escape)
print("ok   theme list scrolls and stays inside the window")
myterm.CONFIG.write_text('{"theme": "kahroba"}')
check(myterm.Settings().theme_id == "amber", "a theme saved under its old name still loads")

# --- transparency
def backdrop_alpha():
    return win.paint_window().toImage().pixelColor(200, 200).alpha()


key(Qt.Key_P, CTRL | SHIFT)
track = win.picker.track()
QTest.mouseClick(win.picker, Qt.LeftButton, Qt.NoModifier, QPoint(int(track.right()) - 1, int(track.center().y())))
check(win.opacity() <= .22 and backdrop_alpha() < 70, "slider makes the window transparent")
QTest.keyClick(win.picker, Qt.Key_Left)
QTest.keyClick(win.picker, Qt.Key_Escape)
check(.2 < myterm.Settings().opacity < .3, "transparency is remembered")
if len(sys.argv) > 1:
    key(Qt.Key_P, CTRL | SHIFT)
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    win.grab().save(f"{sys.argv[1]}/picker.png")
    QTest.keyClick(win.picker, Qt.Key_Escape)
win.set_opacity(None)
check(myterm.Settings().opacity is None and backdrop_alpha() > 230, "back to the theme's own value")

# --- command palette
def pick(words):
    key(Qt.Key_Space, CTRL | SHIFT)
    check(win.palette_box.isVisible(), f"palette opens for {words!r}")
    win.palette_box.field.setText(words)
    QTest.keyClick(win.palette_box.field, Qt.Key_Return)
    check(not win.palette_box.isVisible(), "and closes after running")


count = len(win.tabs)
pick("new tab")
check(len(win.tabs) == count + 1, "palette runs an action")
pick("tm ocean")
check(win.cfg.theme_id == "ocean", "palette finds themes, letters may be skipped")
win.set_theme("midnight", save=True)
win.close_tab(win.tab, force=True)

# --- shortcuts and settings
window = win.settings


def settings():
    key(Qt.Key_Comma, CTRL | SHIFT)
    return window


def rebind(action, k, mods):
    settings()
    items = [window.keys.topLevelItem(i) for i in range(window.keys.topLevelItemCount())]
    window.keys.setCurrentItem(next(i for i in items if i.data(0, Qt.UserRole) == action))
    window.start_capture()
    QTest.keyClick(window, k, mods)


def choose(combo, data):
    i = combo.findData(data)
    combo.setCurrentIndex(i)
    combo.activated.emit(i)


QApplication.sendEvent(win.term, QKeyEvent(QEvent.KeyPress, 0x0648, CTRL | SHIFT, 59, 0, 0, "و"))
check(window.isVisible() and window.isWindow(), "Ctrl+Shift+, opens the settings window on a Persian layout")
QTest.keyClick(window, Qt.Key_Escape)
check(not window.isVisible(), "Esc closes it")
rebind("new_tab", Qt.Key_J, Qt.NoModifier)
check(window.capturing == "new_tab", "a plain letter is refused as a shortcut")
QTest.keyClick(window, Qt.Key_Y, CTRL | SHIFT)
window.close()
check(myterm.Settings().keys == {"new_tab": ["Ctrl+Shift+Y"]}, "a new shortcut is saved")
count = len(win.tabs)
key(Qt.Key_T, CTRL | SHIFT)
check(len(win.tabs) == count, "the old keys stop working")
key(Qt.Key_Y, CTRL | SHIFT)
check(len(win.tabs) == count + 1 and win.key_label("new_tab") == "Ctrl+Shift+Y", "and the new ones work")
rebind("find", Qt.Key_Y, CTRL | SHIFT)
check(win.cfg.keys["new_tab"] == [] and win.cfg.keys["find"] == ["Ctrl+Shift+Y"], "taken keys move over")
window.reset_keys()
check(myterm.Settings().keys == {}, "and can all be reset")
window.close()
win.close_tab(win.tab, force=True)

settings()
choose(window.scrollback, 1000)
check(win.term.screen.history.top.maxlen == 1000 and myterm.Settings().scrollback == 1000, "scrollback length")
choose(window.scrollback, 5000)
choose(window.cursor_box, "beam")
check(myterm.Settings().cursor == "beam", "cursor shape")
choose(window.cursor_box, "")
chosen = window.font_box.itemData(1)
choose(window.font_box, chosen)
check(chosen and win.term.fonts[0].families()[0] == chosen, "font can be chosen")
choose(window.font_box, "")
check(not myterm.Settings().font, "and put back")
window.size_box.setValue(15)
check(win.term.cfg.size == 15, "font size")
window.size_box.setValue(12)
choose(window.theme, "ocean")
check(myterm.Settings().theme_id == "ocean", "theme from the drop-down list")
choose(window.theme, "midnight")
field, box = window.checks[0]
box.click()
check(field == "highlight" and not myterm.Settings().highlight, "check boxes switch features")
box.click()
if window.line_card:  # only with Powerlevel10k installed
    window.tags_switch.click()
    check(myterm.Settings().prompt_line == {"tags": False}, "tags are on to begin with, and can be turned off")
    window.sync()
    check(not window.tags_switch.isChecked(), "and stay off")
    window.tags_switch.click()
    for part, control in window.line_switches.items():
        control.click()
        check(myterm.Settings().prompt_line == {part: False}, f"prompt line: {part} can be turned off")
        control.click()
    check(not myterm.Settings().prompt_line, "and all of them back on")
sample = Path(os.environ["XDG_CONFIG_HOME"]) / "sample.png"
pixels = QImage(64, 48, QImage.Format_RGB32)
pixels.fill(QColor("#336699"))
pixels.save(str(sample))
# --- the drop-down lists
window.open()
window.categories.setCurrentRow(0)
QTest.qWait(100)
drop_list = window.theme
QTest.mouseClick(drop_list, Qt.LeftButton)
popup = drop_list.popup
check(popup.isVisible() and popup.search_height and popup.at == drop_list.index, "a list opens at the current choice")
QTest.keyClicks(popup, "ocea")
check([drop_list.items[i][1] for i in popup.shown] == ["Ocean"], "typing searches it")
QTest.keyClick(popup, Qt.Key_Return)
check(not popup.isVisible() and win.cfg.theme_id == "ocean", "Enter chooses")
QTest.mouseClick(drop_list, Qt.LeftButton)
popup = drop_list.popup
QTest.keyClick(popup, Qt.Key_Up)
QTest.keyClick(popup, Qt.Key_Escape)
check(not popup.isVisible() and win.cfg.theme_id == "ocean", "Esc leaves it alone")
window.theme.pick(window.theme.findData("midnight"))
names = [label for _, label in window.font_box.items]
check(len(names) == len(set(names)) and not any("Emoji" in n or "[" in n for n in names), "the font list is clean")
window.cursor_box.pick(2)
check(myterm.Settings().cursor == "block", "segmented buttons choose")
window.cursor_box.pick(0)
window.close()
check(not window.remove.isEnabled(), "nothing to remove yet")
win.set_image(str(sample))
window.sync()
check(window.remove.isEnabled() and "Remove background image" in [i[0] for i in win.menu_items() if i],
      "a picture can be removed, from the window and the menu")
window.remove.click()
check(not myterm.Settings().image and not window.remove.isEnabled(), "Remove image unsets it")
if len(sys.argv) > 1:
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    win.set_image(str(sample))
    for name in ("midnight", "notebook"):
        win.set_theme(name)
        window.open()
        for i, title in enumerate(window.PAGES):
            window.categories.setCurrentRow(i)
            QTest.qWait(50)
            window.grab().save(f"{sys.argv[1]}/window-{title}-{name}.png")
    win.set_image("")
    win.set_theme("midnight")
window.close()

# --- theme editor
def row_of(*start):
    return next(i for i, row in enumerate(win.editor.rows()) if row[:len(start)] == start)


editor = win.editor
themes_file = myterm.CONFIG.with_name("themes.json")
win.edit_theme()
check(editor.isVisible() and win.cfg.theme_id == "custom-1", "editing a built-in theme works on a copy")
editor.show_row(row_of("color", "bg"))
QTest.keyClick(editor, Qt.Key_Return)
editor.field.clear()
QTest.keyClicks(editor.field, "#203040")
check(win.cfg.theme["bg"] == "#203040" and backdrop_alpha() > 0, "a typed color shows at once")
square = editor.square()
QTest.mouseClick(editor, Qt.LeftButton, Qt.NoModifier, QPoint(int(square.right()) - 1, int(square.top()) + 1))
check(win.cfg.theme["bg"] != "#203040" and editor.field.text() == win.cfg.theme["bg"], "picking with the mouse too")
QTest.keyClick(editor, Qt.Key_Escape)
check(win.cfg.theme["bg"] == myterm.THEMES["midnight"]["bg"], "Esc takes the color back")
win.cfg.save()
check(myterm.json.loads(myterm.CONFIG.read_text())["theme"] == "midnight", "the draft is not saved as the theme")
editor.cancel()
check(win.cfg.theme_id == "midnight" and "custom-1" not in myterm.THEMES and not themes_file.exists(),
      "cancel leaves no trace")
win.edit_theme()
editor.theme["bg"] = "#101820"
editor.theme["label"] = "Mine"
editor.save()
check(win.cfg.theme_id == "custom-1" and myterm.Settings().theme["bg"] == "#101820", "a saved theme comes back")
win.edit_theme()
check(editor.id == "custom-1" and editor.backup is not None, "your own theme is edited in place")
editor.show_row(row_of("ansi", 8))
QTest.keyClick(editor, Qt.Key_Right)
QTest.keyClick(editor, Qt.Key_Return)
editor.field.clear()
QTest.keyClicks(editor.field, "#123456")
QTest.keyClick(editor.field, Qt.Key_Return)
check(win.cfg.theme["ansi"]["brightred"] == "#123456", "terminal colors can be changed")
if len(sys.argv) > 1:
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    editor.show_row(0)
    win.grab().save(f"{sys.argv[1]}/editor.png")
    editor.show_row(row_of("color", "accent"))
    QTest.keyClick(editor, Qt.Key_Return)
    win.grab().save(f"{sys.argv[1]}/color.png")
    editor.end_pick(True)
editor.delete()
check(win.cfg.theme_id == "midnight" and myterm.json.loads(themes_file.read_text()) == {}, "and deleted")
themes_file.write_text('{"custom-1": {"bg": "red", "glow": "x", "ansi": 3}, "midnight": {}, "custom-2": 7}')
myterm.Settings()
check(myterm.THEMES["custom-1"]["bg"] == myterm.THEMES["midnight"]["bg"] and "custom-2" not in myterm.THEMES,
      "a damaged theme file is survived")
themes_file.unlink()
myterm.Settings()

# --- background picture
picture = Path(os.environ["XDG_CONFIG_HOME"]) / "picture.png"
red = QImage(64, 48, QImage.Format_RGB32)
red.fill(QColor("#ff0000"))
red.save(str(picture))
plain = win.paint_window().toImage().pixelColor(500, 300).red()
win.set_image(str(picture))
shown = win.paint_window().toImage().pixelColor(500, 300).red()
check(shown > plain + 40, "a background picture shows")
win.step_image_strength(.5)
check(win.paint_window().toImage().pixelColor(500, 300).red() > shown + 40
      and myterm.Settings().image == str(picture), "its strength can be changed, and it is remembered")
picture.unlink()
check(abs(win.paint_window().toImage().pixelColor(500, 300).red() - plain) < 8, "a missing picture is ignored")
win.set_image("")
win.step_image_strength(-.5)

# --- animation
def frame():
    return win.grab().toImage()


win.activateWindow()
QTest.qWait(100)
run("clear")
QTest.qWait(300)
for effect, _ in myterm.EFFECTS[2:]:
    win.set_animation(effect)
    QTest.qWait(150)
    before = frame()
    QTest.qWait(400)
    check(win.particles.kind == effect and frame() != before, f"{effect} moves")
win.set_animation("snow")
run("echo seen-while-animating")
wait(lambda: "\nseen-while-animating" in text(), "typing works while animating")
QTest.qWait(200)
moving = frame()
win.set_animation("off")
QTest.qWait(100)
win.set_animation("snow")
win.particles.items = []
win.anim_timer.stop()
win.term.timer.stop()  # a blinking cursor would differ between the two pictures
win.term.blink = True
win.term.update()
cached = frame()
win.set_animation("off")
plain = frame()
# Glyph edges are smoothed a little differently; anything more would be a real difference.
wrong = sum(abs(cached.pixelColor(x, y).lightness() - plain.pixelColor(x, y).lightness()) > 48
            for y in range(cached.height()) for x in range(cached.width()))
win.term.timer.start()
check(wrong < 20, f"the cached text looks like the real thing ({wrong} pixels differ)")
if len(sys.argv) > 1:
    for effect in ("snow", "petals", "fireflies"):
        win.set_animation(effect)
        QTest.qWait(900)
        win.grab().save(f"{sys.argv[1]}/anim-{effect}.png")
    win.set_animation("off")

# --- everyday details
run("clear; echo alpha beta")
wait(lambda: text().startswith("alpha beta"), "output to copy")
key(Qt.Key_A, CTRL | SHIFT)
key(Qt.Key_C, CTRL | SHIFT)
check(win.toast.isVisible() and win.toast.text.startswith("Copied"), "copying says so")
win.term.sel = None
key(Qt.Key_Plus, CTRL | SHIFT)
check(win.toast.text == "Text size 13", "zoom shows the size")
key(Qt.Key_0, CTRL | SHIFT)
run("printf '\\e[?2004l'; cat > /dev/null")
wait(lambda: win.term.shell.busy() and not win.term.screen.private(2004), "a program without bracketed paste")
app.clipboard().setText("one\ntwo\n")
key(Qt.Key_V, CTRL | SHIFT)
check(win.confirm.isVisible() and win.confirm.yes == "Paste" and "one" not in text(), "several lines are not pasted unasked")
QTest.keyClick(win.confirm, Qt.Key_Return)
wait(lambda: "one" in text() and "two" in text(), "and are after a yes")
key(Qt.Key_D, CTRL)
wait(lambda: not win.term.shell.busy(), "cat ends again")
sent = []
win.desktop_notify = lambda *a: sent.append(a)
win.NOTIFY_AFTER = 1
run("sleep 1.3")
wait(win.term.shell.busy, "a watched command starts")
wait(lambda: not win.term.shell.busy(), "and ends")
QTest.qWait(300)
check(not sent, "no notification while you are looking")
run("sleep 1.3; false")
win.new_tab()
wait(lambda: sent, "a long command in another tab notifies")
check(sent[0][0] == "Command failed" and "sleep 1.3" in sent[0][1], f"with the command and result {sent}")
del win.desktop_notify, win.NOTIFY_AFTER
entries = {i[0]: i for i in win.tab_menu_items(0) if i}
check(entries["Move right"][3] and not entries["Move left"][3], "tab menu knows the position")
count = len(win.tabs)
entries["Duplicate"][2]()
check(len(win.tabs) == count + 1, "duplicate a tab")
keep = win.tabs[0]
win.close_other_tabs(keep, force=True)
check(win.tabs == [keep], "close the other tabs")
run("clear; seq 200; echo https://example.org/page")
wait(lambda: "example.org/page" in text(), "a link")
win.term.scroll_lines(-50)
check(win.term.screen.history.bottom, "scrolled back")
QTest.mouseClick(win.term, Qt.LeftButton, Qt.NoModifier, win.term.latest_button().center().toPoint())
check(not win.term.screen.history.bottom, "the Latest button returns to the bottom")
row = next(y for y, s in enumerate(win.term.screen.display) if s.startswith("https://example.org"))
QTest.mouseMove(win.term, point(1, row))
QApplication.sendEvent(win.term, QMouseEvent(QEvent.MouseMove, point(3, row), win.term.mapToGlobal(point(3, row)),
                                             Qt.NoButton, Qt.NoButton, CTRL))
check(win.term.link and win.term.link[1:] == (0, 24), "Ctrl underlines the link under the mouse")
QApplication.sendEvent(win.term, QKeyEvent(QEvent.KeyRelease, Qt.Key_Control, Qt.NoModifier))
check(win.term.link is None, "until Ctrl is let go")

# --- at a glance
term = win.term
term.to_bottom()
run("clear")
win.split(Qt.Horizontal)
left_pane, right_pane = win.tab.views()
check(left_pane.dimmed and not right_pane.dimmed, "the other pane is dimmed")
win.focus_neighbour(Qt.Key_Left)
check(right_pane.dimmed and not left_pane.dimmed, "and follows the focus")
win.close_view(right_pane, force=True)
check(not left_pane.dimmed, "a single pane is never dimmed")
QTest.qWait(400)
term = win.term
run("sleep 2.5")
wait(win.term.running, "a running command is noticed")
win.status.refresh()
check(win.spin_timer.isActive() and win.status.state[-1][0].startswith("●"), "tab spins and the status bar counts")
first_tab = win.tab
win.new_tab()
wait(lambda: first_tab.result == 0, "a background tab shows how it went")
win.select_tab(0)
check(first_tab.result is None, "until you look at it")
win.close_tab(win.tabs[1], force=True)
run("false")
wait(lambda: (win.status.refresh(), win.status.state[-1][1])[1], "a failure shows in the status bar")
check(win.bar.tip("new") == "New tab (Ctrl+Shift+T)" and "/" in win.bar.tip(("tab", 0)), "tooltips")
win.status.grab()
def hover(widget, x, y):
    at = QPoint(x, y)
    QApplication.sendEvent(widget, QMouseEvent(QEvent.MouseMove, at, widget.mapToGlobal(at), Qt.NoButton,
                                               Qt.NoButton, Qt.NoModifier))
    return widget.cursor().shape()


check(hover(win, win.width() - 3, 300) == Qt.SizeHorCursor, "the edge shows the resize pointer")
check(win.bar.cursor().shape() == win.status.cursor().shape() == Qt.ArrowCursor, "which the bars do not inherit")
check(hover(win.status, 300, 10) == Qt.ArrowCursor and hover(win.status, 300, 26) == Qt.SizeVerCursor,
      "the status bar resizes only at its very bottom")
check(win.status.on_path(QPoint(20, 10)) and not win.status.on_path(QPoint(win.width() - 40, 10)),
      "the folder name can be clicked")
QTest.qWait(1100)
win.resize(900, 600)
wait(lambda: " × " in win.toast.text, "resizing shows the size")
win.resize(980, 620)
QTest.qWait(200)

# --- mac themes
win.set_theme("mac-dark")
QTest.qWait(100)
bar = win.bar
check(win.term.fonts[0].families()[0] == "DejaVu Sans Mono", "a mac theme brings its terminal font")
check([bar.hit(bar.button_rect(n).center()) for n in ("close", "min", "max")] == ["close", "min", "max"]
      and bar.button_rect("close").right() < 40, "window buttons are on the left")
check(bar.hit(bar.tab_rects()[0].center()) is None, "one tab is shown as a title")
win.new_tab()
check(bar.hit(bar.tab_rects()[1].center()) == ("tab", 1), "more tabs share the width")
check(bar.hit(bar.close_rect(bar.tab_rects()[0]).center()) == ("x", 0), "with the close cross on the left")
QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, bar.close_rect(bar.tab_rects()[1]).center().toPoint())
check(len(win.tabs) == 1, "which closes the tab")
win.term.blink = True
win.term.toggle_cursor()
check(win.term.blink, "the cursor does not blink")
check(myterm.themes.checked(myterm.THEMES["mac-dark"])["chrome"] == "mac", "your own copy keeps the mac shape")
if len(sys.argv) > 1:
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    term = win.term
    for name in ("mac-dark", "mac-light"):
        win.set_theme(name)
        run("clear; ls -l /usr | head -6; echo ERROR see https://example.org")
        QTest.qWait(500)
        win.grab().save(f"{sys.argv[1]}/{name}-one.png")
        win.new_tab()
        win.new_tab(cwd="/etc")
        win.select_tab(1)
        win.bar.hover = "close"
        win.tabs[2].result = 0
        menu = win.build_menu()
        menu.adjustSize()
        menu.grab().save(f"{sys.argv[1]}/{name}-menu.png")
        win.confirm.ask("A program is still running in this tab. Close it?", lambda: None)
        win.grab().save(f"{sys.argv[1]}/{name}-tabs.png")
        win.confirm.done(False)
        win.settings.open()
        win.settings.categories.setCurrentRow(2)
        QTest.qWait(80)
        win.settings.grab().save(f"{sys.argv[1]}/{name}-settings.png")
        win.settings.close()
        win.bar.hover = None
        for tab in win.tabs[1:]:
            win.close_tab(tab, force=True)
win.set_theme("midnight")
check(win.bar.button_rect("close").left() > win.width() / 2, "other themes keep their own window")

if len(sys.argv) > 1:
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    term = win.term
    run("clear; ls /usr; false")
    win.split(Qt.Horizontal)
    win.new_tab()
    QTest.qWait(800)  # let the new shell show its prompt
    win.term.paste("sleep 20")
    QTest.keyClick(win.term, Qt.Key_Return)
    wait(win.term.running, "something running for the picture")
    win.new_tab()
    win.select_tab(0)
    win.tabs[2].result = 1
    win.status.refresh()
    QTest.qWait(1700)
    win.grab().save(f"{sys.argv[1]}/glance.png")
    for tab in win.tabs[1:]:
        win.close_tab(tab, force=True)
    win.close_view(win.tab.views()[1], force=True)

if len(sys.argv) > 1:
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    win.term.scroll_lines(-50)
    win.toast.say("Copied 3 lines")
    QTest.qWait(100)
    win.grab().save(f"{sys.argv[1]}/details.png")
    win.term.to_bottom()
    run("clear; ls -l /usr | head -8; echo 'ERROR at 10.0.0.1 see https://kde.org'")
    win.new_tab()
    win.new_tab(cwd="/etc")
    win.select_tab(0)
    term.attention.emit(win.tabs[1].current, True)
    QTest.qWait(900)
    for name in ("midnight", "notebook"):
        win.set_theme(name)
        win.open_search()
        win.search.field.setText("ERROR")
        win.grab().save(f"{sys.argv[1]}/search-{name}.png")
        win.search.close_bar()
        menu = win.build_menu()
        menu.adjustSize()
        menu.grab().save(f"{sys.argv[1]}/menu-{name}.png")
    for _ in range(2):
        win.close_tab(win.tabs[-1], force=True)
    win.set_theme("midnight")

for name in myterm.THEMES:
    win.set_theme(name)
    image = win.grab()
    if len(sys.argv) > 1:
        Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
        image.save(f"{sys.argv[1]}/{name}.png")
print("ok   every theme paints")

# --- drop-down
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
check(not myterm.toggle_running(), "no drop-down is running yet")
lock, server = myterm.serve_dropdown()
check(myterm.serve_dropdown() is None, "only one drop-down can start")
drop = myterm.DropWindow()
myterm.listen(server, drop)
drop.slide_in()
drop.activateWindow()
QTest.qWait(400)
screen = app.primaryScreen().availableGeometry()
check(drop.isVisible(), "the drop-down opens")
check(drop.y() == screen.y() and abs(drop.width() - screen.width() * .9) <= 1
      and abs(drop.x() - screen.width() * .05) <= 1, "90% wide, centred at the top")
check(abs(drop.height() - screen.height() * .92) <= 1 or drop.height() == drop.minimumHeight(), "92% high")
edge = drop.paint_window().toImage()
check(edge.pixelColor(0, 100).name() == edge.pixelColor(drop.width() // 2, drop.height() - 1).name()
      == myterm.THEMES[drop.cfg.theme_id]["accent"], "it has a border")
edge_alpha = lambda x, y: edge.pixelColor(x, y).alpha()
check(edge_alpha(1, drop.height() - 2) == 0 and edge_alpha(drop.width() - 2, drop.height() - 2) == 0
      and edge_alpha(1, 1) > 0, "the bottom corners are round, the top ones meet the screen edge")
check(myterm.toggle_running(), "the hotkey reaches it")
wait(lambda: not drop.isVisible(), "and hides it")
myterm.toggle_running()
wait(drop.isVisible, "and shows it again")
QTest.qWait(100)
drop.slide_out()
check(not drop.isVisible(), "closing hides it at once (KWin animates it)")
drop.slide_in()
QTest.qWait(300)
def drag(widget, start, to):
    """Press on `widget` at `start`, move to the screen position `to`, release."""
    QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, start)
    end = widget.mapFromGlobal(to)
    QTest.mouseMove(widget, end)
    QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, end)
    QTest.qWait(100)


middle = screen.x() + screen.width() // 2
if len(sys.argv) > 1:
    drop.grab().save(f"{sys.argv[1]}/drop-bottom.png")
drag(drop, QPoint(drop.width() - 3, 100), QPoint(screen.x() + int(screen.width() * .8), 100))
check(abs(drop.width() - screen.width() * .6) <= 2 and abs(drop.x() + drop.width() / 2 - middle) <= 1,
      "drag a side to change the width; it stays centred")
check(drop.bar.y() > drop.status.y() > drop.height() // 2, "tabs are at the bottom")
drag(drop, QPoint(200, drop.height() - 3), QPoint(middle, screen.y() + int(screen.height() * .7)))
check(abs(drop.height() - screen.height() * .7) <= 2 and abs(drop.width() - screen.width() * .6) <= 2,
      "drag the bottom to change the height")
drag(drop, QPoint(3, drop.height() - 3),
     QPoint(screen.x() + int(screen.width() * .1), screen.y() + int(screen.height() * .8)))
QTest.keyClick(drop.term, Qt.Key_P, CTRL | SHIFT)
check(drop.picker.y() >= 0 and drop.picker.geometry().bottom() < drop.bar.parentWidget().height() - 68,
      "themes panel opens above the bottom bars")
QTest.keyClick(drop.picker, Qt.Key_Escape)
drop.open_settings()
check(drop.settings.isVisible() and drop.settings.windowFlags() & Qt.WindowStaysOnTopHint,
      "the settings window opens above the drop-down")
drop.settings.close()
check(not app.quitOnLastWindowClosed(), "closing it does not end the drop-down")
drop.open_settings()
drop.slide_out()
check(not drop.settings.isVisible(), "and closes with it")
drop.slide_in()
QTest.qWait(200)
again = myterm.DropWindow()
check(abs(again.share_w - .8) < .02 and abs(again.share_h - .8) < .02, "drag a corner; the size is remembered")
drop.default_size()
check((drop.share_w, drop.share_h) == drop.DEFAULT_SIZE, "menu brings back the default size")
drop.close()

run("exit")
wait(lambda: not win.isVisible(), "window closes with the shell")

# --- reopening tabs and splits
session = Path(os.environ["XDG_CONFIG_HOME"]) / "myterm" / "session.json"
one = myterm.Window(session=session)
one.show()
one.new_tab(cwd="/usr")
one.split(Qt.Horizontal)
one.new_tab(cwd="/tmp")
one.tabs[1].name = "files"
one.select_tab(1)
QTest.qWait(300)
one.force_close()
two = myterm.Window(session=session)
two.show()
QTest.qWait(400)
check(len(two.tabs) == 3 and two.index == 1 and two.tabs[1].label() == "files", "tabs come back")
check([v.shell.cwd() for v in two.tabs[1].views()] == ["/usr", "/usr"] and two.tabs[2].current.shell.cwd() == "/tmp",
      "with their splits and folders")
two.close_tab(two.tabs[2])
two.close_tab(two.tabs[0])
two.close_view(two.term, force=True)
two.close_view(two.term, force=True, exited=True)
check(not two.isVisible() and not session.exists(), "leaving the last shell with exit starts fresh next time")
session.write_text('{"tabs": [{"tree": {"cwd": "/no/such/place"}}, 5, {"tree": {"children": "x"}}], "index": 9}')
three = myterm.Window(session=session)
check(len(three.tabs) == 2 and three.index == 0, "a damaged session file is survived")
three.force_close()

# --- zsh
import shutil  # noqa: E402

if shutil.which("zsh"):
    os.environ.update(SHELL=shutil.which("zsh"), ZDOTDIR=tempfile.mkdtemp())
    Path(os.environ["ZDOTDIR"], ".zshrc").write_text("PROMPT='$ '\nprecmd() { true }\nMINE=loaded\n")
    z = myterm.Window()
    z.show()
    term = z.term
    QTest.qWait(700)
    run("echo $MINE; echo $ZDOTDIR; false")
    wait(lambda: term.last_block() and term.last_block().done, "zsh reports commands")
    out = term.block_text(term.last_block())
    check(term.last_block().status == 1 and out.split() == ["loaded", os.environ["ZDOTDIR"]],
          "with the user's own zsh files still in charge")
    seen = term.last_block()
    run("printf no-newline")
    wait(lambda: term.last_block() is not seen and term.last_block().done, "output without a newline")
    check(term.block_text(term.last_block()) == "no-newline", "copies without zsh's % marker")
    z.force_close()
find_window = myterm.Window()
find_window.show()
find_window.activateWindow()
QTest.qWait(300)
bar = find_window.search
find_window.open_search()
QTest.keyClick(bar.field, Qt.Key_Escape)
check(not bar.isVisible(), "Esc closes the find box")
find_window.open_search()
find_window.term.setFocus()
QTest.keyClick(find_window.term, Qt.Key_Escape)
check(not bar.isVisible(), "also after clicking into the terminal")
find_window.open_search()
QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(bar.width() - 16, 18))
check(not bar.isVisible(), "its cross closes it")
find_window.open_search()
find_window.open_search()
check(not bar.isVisible(), "and so does Find again")
find_window.force_close()

blocks_window = myterm.Window()
blocks_window.show()
view = blocks_window.term
view.stream.feed("\x1b[2J\x1b[H\x1b[38;2;255;0;0m█\r\n█\x1b[0m")
shot = view.grab().toImage()
column = [shot.pixelColor(int(myterm.GUTTER + view.cw / 2), y).red() for y in range(int(view.ch * 2))]
inside = [y for y, red in enumerate(column) if red > 240]
check(len(inside) >= view.ch * 2 - 2 and inside[-1] - inside[0] == len(inside) - 1, "block characters join up")
blocks_window.force_close()

# the welcome screen and the amgt command
import io, contextlib, cli, welcome
plain = welcome.render(100, color=False)
check(plain.count("\n") <= 21 and "Ctrl+Shift+E / O / W" in plain, "the welcome is short enough for a small window")
check("amgt update" in plain and "\x1b" not in plain and max(map(len, plain.split("\n"))) <= 100, "the welcome fits")
check(max(map(len, welcome.render(50, color=False).split("\n"))) <= 50, "also in a narrow terminal")
check(welcome.first_time() and not welcome.first_time(), "the first window shows it once")
out, err = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
    codes = [cli.main([]), cli.main(["version"]), cli.main(["nonsense"]), cli.main(["open", "/no/such/folder"])]
started, real_launch = [], cli.launch
cli.launch = started.append
cli.main(["open", "/tmp"]), cli.main(["run", "sh", "-c", "true"]), cli.main(["toggle"]), cli.main(["-d", "/tmp"])
cli.launch = real_launch
check(started == [["-d", "/tmp"], ["-d", os.getcwd(), "-e", "sh", "-c", "true"], ["--toggle"], ["-d", "/tmp"]],
      "it starts the terminal with the right options")
check(codes == [0, 0, 2, 1] and "GET STARTED" in out.getvalue() and "amgt " in out.getvalue(), "the amgt command")

print("ALL PASSED")

# --- choosing another zsh prompt
if shutil.which("zsh"):
    check(myterm.prompts.valid("minimal") and not myterm.prompts.valid("omz:x; rm -rf ~"), "prompt names are checked")
    for choice, expect in (("minimal", "❯"), ("mac", " %")):
        cfg_window = myterm.Window()
        cfg_window.set_prompt(choice)
        cfg_window.new_tab()
        term = cfg_window.term
        wait(lambda: expect in text(), f"a new tab has the {choice} prompt")
        run("echo mine=$MINE left=${AMGT_PROMPT-none}${AMGT_DIR-}; echo $ZDOTDIR")
        wait(lambda: "mine=loaded left=none" in text() and os.environ["ZDOTDIR"] in text().replace("\n", ""),
             "after the user's own files, leaving nothing behind")
        check(cfg_window.term.last_block(), "command marks still work with it")
        cfg_window.set_prompt("")
        cfg_window.force_close()
