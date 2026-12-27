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


# ---------- Adjusting a Powerlevel10k prompt's own line, applied after the user's files ----------
# `line` holds only what was changed: a part set to False is hidden, a "..._color" names one of COLORS,
# and "tags" set to False turns off the rounded tags, which are on otherwise.
LINE_PARTS = [("folder", "Folder"), ("git", "Git branch and status"), ("time", "Time"), ("dots", "Dotted line"),
              ("background", "Dark background"), ("blank", "Blank line above")]
LINE_COLORS = [("folder_color", "Folder color"), ("git_color", "Branch color"), ("time_color", "Time color"),
               ("dots_color", "Dotted line color")]
# "tags": the folder and branch drawn like the status bar's. The shell only marks them, with these
# background colors and icon characters, and amgt paints the rounded tags and icons itself.
FOLDER_CHIP, BRANCH_CHIP = "010203", "010204"
FOLDER_ICON, BRANCH_ICON = "\uf07b", "\ue0a0"
TAGS = r"""function prompt_amgt_path() {
  local dir=${(%):-%~} text parts above part
  parts=(${(s:/:)dir})
  [[ $dir == /* ]] && parts=(/ $parts)
  (( $#parts > 5 )) && parts=($parts[1] … "${(@)parts[-3,-1]}")
  text="%K{#FOLDER} %COLORFICON%f "
  for part in "${(@)parts[1,-2]}"; do text+="%8F${part//\%/%%} › "; done
  text+="%f%B${parts[-1]//\%/%%}%b %k"
  p10k segment -t "$text"
}"""
# Terminal color numbers, so they follow the amgt theme.
COLORS = {"red": 1, "green": 2, "yellow": 3, "blue": 4, "magenta": 5, "cyan": 6, "white": 7, "grey": 8}
LOOKS = {  # id: (label, the colors it sets, whether the dark background stays)
    "own": ("As in my own file", {}, True),
    "theme": ("Match the amgt theme", {"folder_color": "blue", "git_color": "green", "time_color": "cyan",
                                       "dots_color": "grey"}, False),
    "calm": ("Calm grey", dict.fromkeys([key for key, _ in LINE_COLORS], "grey"), False),
    "warm": ("Warm", {"folder_color": "yellow", "git_color": "magenta", "time_color": "red",
                      "dots_color": "grey"}, False),
}


def checked_line(line):
    """What is safe to use out of a saved line: these names end up in a shell script."""
    if not isinstance(line, dict):
        return {}
    out = {key: False for key, _ in LINE_PARTS if line.get(key) is False}
    if line.get("tags") is False:
        out["tags"] = False
    out.update((key, line[key]) for key, _ in LINE_COLORS if isinstance(line.get(key), str) and line[key] in COLORS)
    return out


def with_look(line, look):
    """`line` recolored as one of LOOKS; which parts are shown does not change."""
    _, colors, background = LOOKS[look]
    out = {key: value for key, value in line.items() if isinstance(value, bool) and key != "background"}
    if not background:
        out["background"] = False
    return {**out, **colors}


def look_of(line):
    """The id in LOOKS that `line` matches, or "" for the user's own mix."""
    colors = {key: line[key] for key, _ in LINE_COLORS if key in line}
    return next((key for key, (_, wanted, background) in LOOKS.items()
                 if colors == wanted and line.get("background", True) == background), "")


def adjusted(line):
    """Whether the prompt needs any change at all: the tags are on unless turned off."""
    return has_powerlevel10k() and checked_line(line) != {"tags": False}


def line_script(line):
    """The zsh code that adjusts a Powerlevel10k prompt as `line` says."""
    line, out = checked_line(line), ["# written by amgt"]

    def put(name, value):
        out.append(f"typeset -g POWERLEVEL9K_{name}={value}")

    for part, segment in (("folder", "dir"), ("git", "vcs"), ("time", "time")):
        if line.get(part) is False:
            for side in ("LEFT", "RIGHT"):
                name = f"POWERLEVEL9K_{side}_PROMPT_ELEMENTS"
                out.append(f"typeset -g {name}=(${{{name}:#{segment}}})")
    if line.get("tags", True):
        icon_color = COLORS[line.get("folder_color", "blue")]
        out.append(TAGS.replace("FOLDER}", FOLDER_CHIP + "}").replace("COLOR", str(icon_color))
                   .replace("ICON", FOLDER_ICON))
        for side in ("LEFT", "RIGHT"):
            name = f"POWERLEVEL9K_{side}_PROMPT_ELEMENTS"
            out.append(f'typeset -g {name}=("${{(@){name}/#%dir/amgt_path}}")')
        for name in ("AMGT_PATH_BACKGROUND", "VCS_BACKGROUND", "VCS_PREFIX", "VCS_VISUAL_IDENTIFIER_EXPANSION",
                     "LEFT_SUBSEGMENT_SEPARATOR"):
            put(name, "")
        for name in ("VCS_CONTENT_EXPANSION", "VCS_LOADING_CONTENT_EXPANSION"):
            full = f"POWERLEVEL9K_{name}"
            out.append(f"(( $+{full} )) || typeset -g {full}='${{P9K_CONTENT}}'")
            out.append(f'typeset -g {full}="%K{{#{BRANCH_CHIP}}} %{COLORS["magenta"]}F{BRANCH_ICON} ${{{full}}} %k"')
        line.setdefault("git_color", "magenta")
    if line.get("dots") is False:
        put("MULTILINE_FIRST_PROMPT_GAP_CHAR", "' '")
    if line.get("blank") is False:
        put("PROMPT_ADD_NEWLINE", "false")
    if line.get("background") is False:
        put("BACKGROUND", "")
    if color := COLORS.get(line.get("folder_color")):
        for name in ("DIR_FOREGROUND", "DIR_SHORTENED_FOREGROUND", "DIR_ANCHOR_FOREGROUND"):
            put(name, color)
    if color := COLORS.get(line.get("git_color")):
        for name in ("VCS_CLEAN_FOREGROUND", "VCS_UNTRACKED_FOREGROUND", "VCS_VISUAL_IDENTIFIER_COLOR"):
            put(name, color)
        # The usual config writes the branch color inside its own formatter.
        out.append("(( $+functions[my_git_formatter] )) && functions[my_git_formatter]="
                   f"${{functions[my_git_formatter]/clean=\\'%<->F\\'/clean=\\'%{color}F\\'}}")
    if color := COLORS.get(line.get("time_color")):
        put("TIME_FOREGROUND", color)
        put("TIME_PREFIX", "'%8Fat '")
    if color := COLORS.get(line.get("dots_color")):
        put("MULTILINE_FIRST_PROMPT_GAP_FOREGROUND", color)
    if line.get("tags", True):  # last, so that it sees the colors chosen above
        chip = f"%K{{#{FOLDER_CHIP}}}"
        full = "POWERLEVEL9K_TIME_CONTENT_EXPANSION"
        out.append(f"(( $+{full} )) || typeset -g {full}='${{P9K_CONTENT}}'")
        out.append(f'typeset -g {full}="{chip} %8Fat %${{POWERLEVEL9K_TIME_FOREGROUND:-6}}F${{{full}}} %k"')
        put("TIME_PREFIX", "")
        put("TIME_BACKGROUND", "")
        # The symbol before the cursor: a config usually sets one for each state (OK, error, vi modes).
        out.append("() {\n"
                   "  local name names=(${(k)parameters[(I)POWERLEVEL9K_PROMPT_CHAR_*CONTENT_EXPANSION]})\n"
                   "  if (( ! $#names )); then\n"
                   "    typeset -g POWERLEVEL9K_PROMPT_CHAR_CONTENT_EXPANSION='❯'\n"
                   "    names=(POWERLEVEL9K_PROMPT_CHAR_CONTENT_EXPANSION)\n"
                   "  fi\n"
                   f'  for name in $names; do typeset -g $name="{chip} ${{(P)name}} %k"; done\n'
                   "}")
    out.append("p10k reload")
    return "\n".join(out) + "\n"
