"""The `amgt` command. install.sh puts a launcher for it in ~/.local/bin."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent
VERSION = "0.2.0"  # used when there is no git checkout to ask


def launch(args):
    """Start the terminal apart from this shell, so the prompt comes straight back."""
    subprocess.Popen([sys.executable, str(DIR / "myterm.py"), *args], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def git(*args):
    if not (DIR / ".git").exists() or not shutil.which("git"):
        return None
    done = subprocess.run(["git", "-C", str(DIR), *args], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def install(*args):
    return subprocess.run(["sh", str(DIR / "install.sh"), *args]).returncode


def update(check):
    if git("rev-parse", "--abbrev-ref", "@{u}") is None:
        print("This copy was not installed with git, so it cannot update itself.", file=sys.stderr)
        return 1
    if git("fetch", "--quiet", "--tags") is None:
        print("Could not reach the server. Check your connection.", file=sys.stderr)
        return 1
    new = int(git("rev-list", "--count", "HEAD..@{u}") or 0)
    if not new:
        print("amgt is up to date.")
        return 0
    if check:
        print(f"An update is available ({new} new commit{'s' if new > 1 else ''}). Run: amgt update")
        return 0
    if git("pull", "--ff-only", "--quiet") is None:
        print(f"Could not update: {DIR} has changes of its own.", file=sys.stderr)
        return 1
    import welcome
    code = install(*([] if welcome.has_dropdown() else ["--no-f2"]))
    if not code:
        print("Updated. New windows use the new version.")
    return code


def main(args):
    name, rest = (args[0], args[1:]) if args else ("help", [])
    if name in ("help", "-h", "--help"):
        import welcome
        width = shutil.get_terminal_size((100, 30)).columns
        print(welcome.render(width, sys.stdout.isatty() and "NO_COLOR" not in os.environ))
    elif name == "open" and len(rest) <= 1:
        folder = os.path.abspath(os.path.expanduser(rest[0] if rest else "."))
        if not os.path.isdir(folder):
            print(f"amgt: no such folder: {folder}", file=sys.stderr)
            return 1
        launch(["-d", folder])
    elif name == "run" and rest:
        if not shutil.which(rest[0]):
            print(f"amgt: command not found: {rest[0]}", file=sys.stderr)
            return 127
        launch(["-d", os.getcwd(), "-e", *rest])
    elif name == "toggle" and not rest:
        launch(["--toggle"])
    elif name.startswith("-") and name not in ("--version", "-V"):
        launch(args)  # the options of myterm.py: -d, -e, --toggle
    elif name in ("version", "--version", "-V") and not rest:
        print("amgt", (git("describe", "--tags") or VERSION).lstrip("v"))
    elif name == "update" and rest in ([], ["--check"]):
        return update(bool(rest))
    elif name == "uninstall" and not rest:
        return install("--uninstall")
    else:
        print(f"amgt: cannot do '{' '.join(args)}'. Type amgt to see what it can do.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
