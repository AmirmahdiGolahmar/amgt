# amgt

A terminal for Linux with a hand-painted interface, proper Persian and Arabic display, and a drop-down mode.
Written in Python with Qt.

![Typing amgt shows the welcome screen](docs/screenshots/cli.png)

![The Mac Dark theme with two panes](docs/screenshots/mac.png)

![The Mac Light theme with two panes](docs/screenshots/mac-light.png)

> **Early version.** amgt has been developed and used on Kubuntu with KDE Plasma 6. Other distributions and
> desktops are untested. Reports are welcome.

## The `amgt` command

Type `amgt` in any terminal to see what it can do (the first picture above). The same screen appears after
installing and in the first window.

| Command | Action |
|---|---|
| `amgt open [folder]` | New window, here or in a folder |
| `amgt run <command>` | Run a command in a new window |
| `amgt toggle` | Show or hide the drop-down terminal |
| `amgt update [--check]` | Get the newest version |
| `amgt version` | Which version this is |
| `amgt uninstall` | Remove the start menu entries and the command |

The command is installed in `~/.local/bin`, which needs to be on your `PATH`.

## Features

- **Persian and Arabic:** letters are joined and ordered right to left, and mouse selection follows what you see.
- **Drop-down terminal** on F2, like Yakuake (KDE Plasma).
- **Tabs and split panes**, reopened with their folders when you start again.
- **Highlighting** of links, errors, numbers and git commands.
- **Command marks** (zsh and bash): see at a glance what failed, jump between prompts, copy a command's output.
- **Themes:** thirteen built in, including macOS-styled light and dark, plus a theme editor, background pictures,
  transparency and optional animation.
- **zsh prompt styles** to choose from, including your oh-my-zsh themes, without editing your `.zshrc`.
- **Powerlevel10k prompt line:** hide its folder, git status, time or dotted line, recolor it, or and choose whether the folder, branch, time and prompt symbol are rounded tags (on by default).
- **An `amgt` command** to open windows, run programs in them and update.
- **Command palette**, a settings window and shortcuts you can change.
- Lines rewrap when you resize, search in scrollback, notifications when long commands finish.

| Midnight theme | Persian |
|---|---|
| ![Midnight theme with two panes](docs/screenshots/main.png) | ![Persian text](docs/screenshots/persian.png) |

![Settings window](docs/screenshots/settings.png)

## Install

You need Linux, Python 3 with `venv` (tested with 3.13) and, for the drop-down terminal, `libxcb-cursor0`.
On Ubuntu and Kubuntu:

```bash
sudo apt install -y git python3-venv libxcb-cursor0
git clone https://github.com/AmirmahdiGolahmar/amgt.git ~/.local/share/amgt
cd ~/.local/share/amgt
./install.sh
```

The script installs the Python packages into a `.venv` folder next to the code (a few hundred MB, mostly Qt) and
adds **amgt** to the start menu. Keep the folder: the menu entry runs amgt from there.

`./install.sh` also binds **F2** to the drop-down terminal, which takes that key from every other program. Use
`./install.sh --no-f2` to skip it.

To run without installing: `.venv/bin/python myterm.py` (options: `-d FOLDER`, `-e COMMAND`, `--toggle`).
The `amgt` command accepts the same options.

### Update

```bash
amgt update
```

### Uninstall

```bash
~/.local/share/amgt/install.sh --uninstall
rm -rf ~/.local/share/amgt ~/.config/myterm     # the program and your settings
```

## Shortcuts

All but F2 can be changed in **Settings → Shortcuts**.

| Keys | Action |
|---|---|
| F2 | Show or hide the drop-down terminal |
| Ctrl+Shift+Space | Command palette |
| Ctrl+Shift+, | Settings |
| Ctrl+Shift+T / W | New tab / close pane or tab |
| Shift+Left / Right | Previous / next tab (with two or more tabs) |
| Ctrl+Shift+E / O | Split right / down |
| Ctrl+Shift+arrows | Move between panes |
| Ctrl+Shift+C / V | Copy / paste |
| Ctrl+Shift+F | Search (Esc closes it) |
| Ctrl+Shift+Z / X | Previous / next prompt |
| Ctrl+Shift+G | Copy the last command's output |
| Ctrl+Shift+P | Themes and transparency |
| Ctrl+Shift+Plus / Minus / 0 | Text size |
| Ctrl+Click | Open a link |

## Settings

Everything is in the settings window and stored in `~/.config/myterm/` (`config.json`, `themes.json` and the saved
tabs). The folder and main file keep the project's first name, *myterm*.

## Known limits

- Persian support is partial: a right-to-left line is not aligned to the right, and programs that draw Persian
  themselves may look wrong. It can be turned off in Settings.
- The drop-down terminal depends on KDE's window manager.
- Command marks and notifications need zsh or bash started by amgt; they do not work inside ssh.
- Slower than Konsole or kitty on very heavy output.
- No OSC 8 links or OSC 52 clipboard.

## Development

```bash
.venv/bin/python tests/unit_test.py     # Persian shaping and order
.venv/bin/python tests/smoke_test.py    # drives a real shell in the real window, no display needed
```

The terminal emulation is done by [pyte](https://github.com/selectel/pyte); the interface is painted with
[PySide6](https://doc.qt.io/qtforpython/).

## License

[MIT](LICENSE)
