#!/bin/sh
# Sets up amgt for the current user and adds it to the start menu. Run again if you move this folder.
#   ./install.sh              install
#   ./install.sh --no-f2      install without taking the F2 key for the drop-down terminal
#   ./install.sh --uninstall  remove the start menu entries and icons (settings are kept)
set -eu
dir=$(cd "$(dirname "$0")" && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
run="\"$dir/.venv/bin/python\" \"$dir/myterm.py\""
bin=$HOME/.local/bin
f2=yes

# True if the amgt command there was written by this script (or there is none).
own_command() {
    [ ! -e "$bin/amgt" ] || grep -q '^# amgt launcher$' "$bin/amgt" 2>/dev/null
}

refresh_menu() {
    command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
}

case "${1:-}" in
    "") ;;
    --no-f2) f2=no ;;
    --uninstall)
        rm -f "$data/applications/amgt.desktop" "$data/applications/amgt-dropdown.desktop" \
              "$data/icons/hicolor/scalable/apps/amgt.svg" "$data/icons/hicolor/256x256/apps/amgt.png"
        own_command && rm -f "$bin/amgt"
        refresh_menu
        echo "amgt is removed from the start menu. Delete this folder and ~/.config/myterm to remove the rest."
        exit 0 ;;
    *) echo "usage: $0 [--no-f2 | --uninstall]" >&2; exit 2 ;;
esac

# The Python packages live in .venv inside this folder, so nothing is installed system-wide.
if [ ! -x "$dir/.venv/bin/pip" ]; then
    python3 -m venv "$dir/.venv" || {
        echo "Could not create the Python environment. On Ubuntu/Kubuntu: sudo apt install python3-venv" >&2
        exit 1
    }
fi
"$dir/.venv/bin/pip" install --quiet -r "$dir/requirements.txt"
if command -v ldconfig >/dev/null 2>&1 && ! ldconfig -p | grep -q 'libxcb-cursor\.so\.0'; then
    echo "Note: the drop-down terminal needs libxcb-cursor0 (sudo apt install libxcb-cursor0)."
fi

mkdir -p "$data/applications" "$data/icons/hicolor/scalable/apps" "$data/icons/hicolor/256x256/apps"
cp "$dir/assets/amgt.svg" "$data/icons/hicolor/scalable/apps/amgt.svg"
cp "$dir/assets/amgt.png" "$data/icons/hicolor/256x256/apps/amgt.png"
cat > "$data/applications/amgt.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=amgt
GenericName=Terminal
Comment=Terminal emulator
Exec=$run
Icon=$data/icons/hicolor/256x256/apps/amgt.png
Terminal=false
Categories=System;TerminalEmulator;
Keywords=terminal;shell;console;command;
StartupWMClass=amgt
Actions=new-window;drop-down;
X-TerminalArgExec=-e
X-TerminalArgDir=--working-directory

[Desktop Action new-window]
Name=New Window
Exec=$run

[Desktop Action drop-down]
Name=Drop-down Terminal
Exec=$run --toggle
DESKTOP
if [ "$f2" = yes ]; then
# Hidden entry that gives the drop-down its global key. Change the key in System Settings > Shortcuts.
cat > "$data/applications/amgt-dropdown.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=amgt drop-down
Exec=$run --toggle
Icon=$data/icons/hicolor/256x256/apps/amgt.png
NoDisplay=true
StartupNotify=false
X-KDE-Shortcuts=F2
DESKTOP
else
    rm -f "$data/applications/amgt-dropdown.desktop"
fi
rm -f "$data/applications/myterm.desktop"  # the old menu entry
# The amgt command.
first=no
[ -e "$bin/amgt" ] || first=yes
if own_command; then
    mkdir -p "$bin"
    cat > "$bin/amgt" <<LAUNCHER
#!/bin/sh
# amgt launcher
exec "$dir/.venv/bin/python" "$dir/cli.py" "\$@"
LAUNCHER
    chmod +x "$bin/amgt"
else
    echo "Note: $bin/amgt is another program, so the amgt command was not added."
    first=no
fi

refresh_menu
if [ "$f2" = yes ]; then
    echo "amgt is in the start menu. F2 opens the drop-down terminal (KDE Plasma)."
else
    echo "amgt is in the start menu."
fi
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "Note: add $bin to your PATH to use the amgt command." ;;
esac
if [ "$first" = yes ]; then
    "$dir/.venv/bin/python" "$dir/cli.py" help
fi
