#!/usr/bin/env python3
"""Tests of the parts that need no window:  .venv/bin/python tests/unit_test.py"""
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import rtl  # noqa: E402


def seen(text):
    """What is on screen, read left to right, with joined forms turned back into plain letters."""
    order, glyphs = rtl.layout(list(text))
    # a lam-alef glyph covers two cells: show it where the pair is, spelled right to left like the rest
    return "".join(unicodedata.normalize("NFKC", glyphs[i])[::-1] if glyphs[i] in rtl.LIGATURE_GLYPHS
                   else unicodedata.normalize("NFKC", glyphs[i]) for i in order)


def check(condition, what):
    assert condition, what
    print("ok  ", what)


check(seen("سلام") == "مالس", "a Persian word reads right to left")
check([unicodedata.decomposition(g).split()[0] for g in rtl.shape(list("سنت"))]
      == ["<initial>", "<medial>", "<final>"], "letters are joined")
check(rtl.shape(["پ", "ی"])[0] != "پ", "Persian-only letters are joined too")
check(seen("$ echo سلام دنیا ok") == "$ echo ایند مالس ok", "a command line stays left to right")
check(seen("قیمت 25 تومان") == "ناموت 25 تمیق", "numbers keep their order inside Persian")
check(seen("متن (تست) abc") == "abc (تست) نتم", "brackets mirror in a Persian line")
check(seen("ls -la /usr   ") == "ls -la /usr   ", "plain text is untouched")
zwnj = rtl.shape(["م", "ی\u200c", "ر"])
check(unicodedata.decomposition(zwnj[1][0]).startswith("<final>"), "a half space breaks the join")
check(seen("> سلام") == "> مالس", "a symbol prompt stays on the left")
glyphs = rtl.shape(list("سلام"))
check(glyphs[1] in rtl.LIGATURE_GLYPHS and glyphs[2] == "", "lam and alef make one glyph")
print("ALL PASSED")
