"""Command blocks: the shell says where each prompt and each command's output begins.

It uses the OSC 133 escape codes (A: prompt, C: output starts, D;status: command finished), sent by
small hooks added to zsh and bash when amgt starts them. pyte does not know these codes, so the view
takes them out of the output itself with `split`.
"""
import os
import re
from pathlib import Path

import prompts

MARK_RE = re.compile(r"\x1b\]133;([ACD])(?:;(\d*)[^\x07\x1b]*)?(?:\x07|\x1b\\)")
# A code cut off at the end of one read, to be joined with the next.
PARTIAL_RE = re.compile(r"\x1b(?:\](?:1(?:3(?:3(?:;[^\x07\x1b]{0,32}\x1b?)?)?)?)?)?$")

# Read before .zshrc. It gives ZDOTDIR back first, so that the user's own files load as usual.
ZSHENV = r"""# written by amgt: marks where commands begin and end, and can change the prompt
if [[ -n ${AMGT_ZDOTDIR+x} ]]; then ZDOTDIR=$AMGT_ZDOTDIR; unset AMGT_ZDOTDIR; else unset ZDOTDIR; fi
[[ -f ${ZDOTDIR:-$HOME}/.zshenv ]] && source ${ZDOTDIR:-$HOME}/.zshenv
if [[ -o interactive && $AMGT_MARKS != 0 ]]; then
  autoload -Uz add-zsh-hook
  # Written to $TTY: Powerlevel10k's instant prompt treats anything on stdout during startup as a mistake.
  _amgt_precmd() {
    local code=$?
    [[ -n $_amgt_ran ]] && print -n "\e]133;D;$code\a" > $TTY
    _amgt_ran=
    print -n "\e]133;A\a" > $TTY
  }
  _amgt_preexec() { _amgt_ran=1; print -n "\e]133;C\a" > $TTY }
  add-zsh-hook precmd _amgt_precmd
  add-zsh-hook preexec _amgt_preexec
fi
if [[ -o interactive && -n $AMGT_PROMPT ]]; then
  # Another prompt was chosen: come back for amgt's .zshrc, and skip Powerlevel10k's early preview.
  _amgt_had=${+ZDOTDIR} _amgt_home=${ZDOTDIR-}
  ZDOTDIR=$AMGT_DIR
  typeset -g __p9k_instant_prompt_disabled=1
  if [[ $AMGT_PROMPT == line ]]; then
    # Its own Powerlevel10k cache, or other terminals would start with the prompt as adjusted here.
    _amgt_cache_had=${+XDG_CACHE_HOME} _amgt_cache=${XDG_CACHE_HOME-}
    typeset -g GITSTATUS_CACHE_DIR=${GITSTATUS_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/gitstatus}
    export XDG_CACHE_HOME=$AMGT_DIR/cache
    mkdir -p $XDG_CACHE_HOME
  fi
else
  unset AMGT_DIR AMGT_PROMPT
fi
unset AMGT_MARKS
"""

# Read only when a prompt was chosen or adjusted: the user's .zshrc first, then amgt's part.
ZSHRC = r"""# written by amgt
if (( _amgt_had )); then ZDOTDIR=$_amgt_home; else unset ZDOTDIR; fi
[[ -f ${ZDOTDIR:-$HOME}/.zshrc ]] && source ${ZDOTDIR:-$HOME}/.zshrc
if [[ $AMGT_PROMPT == line ]]; then
  if (( _amgt_cache_had )); then export XDG_CACHE_HOME=$_amgt_cache; else unset XDG_CACHE_HOME; fi
  (( $+functions[p10k] )) && source $AMGT_DIR/prompt-line.zsh
else
  (( $+functions[prompt_powerlevel9k_teardown] )) && prompt_powerlevel9k_teardown
  source $AMGT_DIR/prompt-$AMGT_PROMPT.zsh
fi
unset AMGT_PROMPT AMGT_DIR _amgt_had _amgt_home _amgt_cache_had _amgt_cache
"""

BASHRC = r"""# written by amgt: marks where commands begin and end
[ -f ~/.bashrc ] && . ~/.bashrc
_amgt_prompt() {
  local code=$?
  [ -n "$_amgt_ran" ] && printf '\e]133;D;%s\a' "$code"
  _amgt_ran=
  printf '\e]133;A\a'
  return $code
}
if [[ "$(declare -p PROMPT_COMMAND 2>/dev/null)" == "declare -a"* ]]; then
  PROMPT_COMMAND=(_amgt_prompt "${PROMPT_COMMAND[@]}")
else
  PROMPT_COMMAND="_amgt_prompt${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
fi
# PS0 is printed just before a command runs. The empty substring notes that one did.
_amgt_x=x
PS0='${_amgt_x:0:$((_amgt_ran=1,0))}\e]133;C\a'"$PS0"
"""


class Block:
    """One prompt, its command and its output."""

    def __init__(self):
        self.started = self.duration = self.status = None

    @property
    def done(self):
        return self.status is not None

    def summary(self):
        if not self.done:
            return "Running" if self.started else ""
        took = self.duration or 0
        text = f"{took:.1f}s" if took < 60 else f"{int(took // 60)}m {int(took % 60)}s"
        return text if not self.status else f"exit {self.status} · {text}"


def split(text):
    """-> ([(plain text, mark or None, status), ...], unfinished tail to prepend next time)"""
    parts, at = [], 0
    for m in MARK_RE.finditer(text):
        parts.append((text[at:m.start()], m.group(1), m.group(2)))
        at = m.end()
    rest = text[at:]
    cut = PARTIAL_RE.search(rest)
    tail = rest[cut.start():] if cut else ""
    parts.append((rest[:len(rest) - len(tail)], None, None))
    return parts, tail


def launch(shell, folder, marks=True, prompt="", line=None):
    """-> (argv, extra environment) that start `shell` with the hooks, or None if there is nothing to add.

    `prompt` is a choice from prompts.py and `line` its adjustments of the user's own, for zsh only. The hook files are written into `folder`.
    """
    name, folder = os.path.basename(shell), Path(folder)
    try:
        tune = not prompt and line is not None and prompts.adjusted(line)
        if name == "zsh" and (marks or prompt or tune):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / ".zshenv").write_text(ZSHENV)
            env = {"ZDOTDIR": str(folder), "AMGT_DIR": str(folder), "AMGT_MARKS": "1" if marks else "0",
                   "AMGT_PROMPT": ""}
            if prompt and prompts.valid(prompt):
                key = prompt.replace(":", "-")
                (folder / ".zshrc").write_text(ZSHRC)
                (folder / f"prompt-{key}.zsh").write_text(prompts.script(prompt))
                env["AMGT_PROMPT"] = key
            elif tune:
                (folder / ".zshrc").write_text(ZSHRC)
                (folder / "prompt-line.zsh").write_text(prompts.line_script(line))
                env["AMGT_PROMPT"] = "line"
            if "ZDOTDIR" in os.environ:
                env["AMGT_ZDOTDIR"] = os.environ["ZDOTDIR"]
            return [shell], env
        if name == "bash" and marks:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "bashrc").write_text(BASHRC)
            return [shell, "--rcfile", str(folder / "bashrc")], {}
    except OSError:
        pass
    return None
