"""zsh prompts the user can pick in Settings, without any change to their own files. No window code here."""
import os
import re
from pathlib import Path

GIT = "autoload -Uz vcs_info; zstyle ':vcs_info:git:*' formats ' %F{magenta}%b%f'; " \
      "add-zsh-hook precmd vcs_info; setopt prompt_subst"

# id: (label, zsh code, sample as [(text, theme color)]). Colors are named, so they follow the amgt theme.
PRESETS = {
    "minimal": ("Minimal", r"PROMPT='%F{blue}%1~%f %(?.%F{green}.%F{red})❯%f '",
                [("myterm ", "blue"), ("❯ ", "green")]),
    "mac": ("macOS", r"PROMPT='%B%F{green}%n@%m%f%b %B%F{blue}%1~%f%b %(?.%F{magenta}.%F{red})%#%f '",
            [("user@mac ", "green"), ("myterm ", "blue"), ("% ", "magenta")]),
    "classic": ("Classic", r"PROMPT='%B%F{green}%n@%m%f%b:%B%F{blue}%~%f%b%# '",
                [("user@pc", "green"), (":", "fg"), ("~/myterm", "blue"), ("% ", "fg")]),
    "arrow": ("Arrow", GIT + "\nPROMPT='%(?.%F{green}.%F{red})➜%f  %B%F{cyan}%1~%f%b${vcs_info_msg_0_} '",
              [("➜  ", "green"), ("myterm ", "cyan"), ("main ", "magenta")]),
    "two-lines": ("Two lines", GIT + "\nPROMPT=$'\\n%F{blue}%~%f${vcs_info_msg_0_}\\n%(?.%F{green}.%F{red})❯%f '",
                  [("~/myterm ", "blue"), ("main", "magenta"), ("\n❯ ", "green")]),
}
NAME_RE = re.compile(r"[\w.-]+")


def oh_my_zsh():
    return Path(os.environ.get("ZSH") or Path.home() / ".oh-my-zsh")


def has_powerlevel10k():
    return (oh_my_zsh() / "custom" / "themes" / "powerlevel10k").is_dir() or (Path.home() / "powerlevel10k").is_dir()


def omz_themes():
    found = set()
    for folder in (oh_my_zsh() / "themes", oh_my_zsh() / "custom" / "themes"):
        found.update(f.name[:-len(".zsh-theme")] for f in folder.glob("*.zsh-theme"))
    return sorted(found - {"example"})


def choices():
    """[(id, label)] for the list in Settings. "" keeps the user's own prompt."""
    return ([("", "My own (from .zshrc)")] + [(key, preset[0]) for key, preset in PRESETS.items()]
            + [(f"omz:{name}", f"{name}  ·  oh-my-zsh") for name in omz_themes()])


def valid(choice):
    return choice == "" or choice in PRESETS or (
        isinstance(choice, str) and choice.startswith("omz:") and bool(NAME_RE.fullmatch(choice[4:])))


def script(choice):
    """The zsh code that sets the chosen prompt, run after the user's .zshrc."""
    lines = ["# written by amgt", "autoload -Uz add-zsh-hook", "PROMPT= RPROMPT= RPS1="]
    if choice.startswith("omz:") and NAME_RE.fullmatch(choice[4:]):
        lines += ["setopt prompt_subst", f"for _amgt_f in $ZSH/custom/themes/{choice[4:]}.zsh-theme "
                  f"$ZSH/themes/{choice[4:]}.zsh-theme; do",
                  "  [[ -f $_amgt_f ]] && { source $_amgt_f; break }", "done", "unset _amgt_f",
                  "[[ -z $PROMPT ]] && PROMPT='%1~ %# '"]
    else:
        lines.append(PRESETS.get(choice, PRESETS["minimal"])[1])
    return "\n".join(lines) + "\n"
