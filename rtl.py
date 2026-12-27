"""Persian and Arabic on a character grid: joined letter forms and right-to-left order.

Each letter stays in its own cell. A letter is replaced by its joined "presentation form", and cells are
reordered for display only; the screen, the selection and the copied text keep the typed order.
This is a reduced Unicode bidi algorithm: no explicit embedding or isolate controls.
"""
import re
import unicodedata

RTL_RE = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
MIRROR = dict(zip("()[]{}<>«»", ")(][}{><»«"))


def _presentation_forms():
    """{letter: {"isolated": form, "final": form, "initial": form, "medial": form}}, from Unicode's own data."""
    forms = {}
    for code in [*range(0xFB50, 0xFDFF), *range(0xFE70, 0xFEFF)]:
        parts = unicodedata.decomposition(chr(code)).split()
        if len(parts) == 2 and parts[0][1:-1] in ("isolated", "final", "initial", "medial"):
            forms.setdefault(chr(int(parts[1], 16)), {})[parts[0][1:-1]] = chr(code)
    return forms


FORMS = _presentation_forms()
# Lam followed by alef is written as one glyph, two cells wide.
LIGATURES = {}
for _code in range(0xFEF5, 0xFEFD):
    _form, _, _alef = unicodedata.decomposition(chr(_code)).split()
    LIGATURES[chr(int(_alef, 16)), _form == "<final>"] = chr(_code)
LIGATURE_GLYPHS = frozenset(LIGATURES.values())
LAM = "\u0644"
ALEFS = "\u0622\u0623\u0625\u0627"
ZWNJ = "\u200c"


def has_rtl(text):
    return bool(RTL_RE.search(text))


def _joins(ch):
    """-> (connects to the letter before, connects to the letter after)"""
    if ch == "\u0640":  # tatweel
        return True, True
    f = FORMS.get(ch[:1], {})
    return "final" in f or "medial" in f, "initial" in f or "medial" in f


def shape(cells):
    """`cells` is a list of strings, one per cell, in typed order. Returns the glyph text for each cell."""
    out = list(cells)

    def neighbour(i, step):
        i += step
        while 0 <= i < len(cells) and cells[i] == "":  # second half of a wide character
            i += step
        return cells[i][:1] if 0 <= i < len(cells) else " "

    for i, cell in enumerate(cells):
        forms = FORMS.get(cell[:1])
        if not forms:
            continue
        # A zero width non-joiner is stored inside the cell before it (it has no width).
        before = neighbour(i, -1)
        previous = next((cells[j] for j in range(i - 1, -1, -1) if cells[j]), " ")
        joined_before = _joins(cell)[0] and _joins(before)[1] and ZWNJ not in previous
        joined_after = _joins(cell)[1] and _joins(neighbour(i, 1))[0] and ZWNJ not in cell
        name = {(True, True): "medial", (True, False): "final",
                (False, True): "initial", (False, False): "isolated"}[joined_before, joined_after]
        out[i] = forms.get(name, cell[:1]) + cell[1:].replace(ZWNJ, "")
    for i in range(len(cells) - 1):
        if cells[i] == LAM and cells[i + 1][:1] in ALEFS and cells[i + 1]:
            joined = unicodedata.decomposition(out[i][:1]).startswith("<medial>")
            out[i], out[i + 1] = LIGATURES[cells[i + 1][0], joined], ""  # the glyph covers both cells
    return [g.replace(ZWNJ, "") for g in out]


def _kind(ch):
    k = unicodedata.bidirectional(ch[:1]) if ch else "BN"
    return {"R": "R", "AL": "R", "L": "L", "EN": "EN", "AN": "AN", "NSM": "NSM",
            "ET": "ET", "ES": "SEP", "CS": "SEP"}.get(k, "N")


def levels(cells):
    """-> (paragraph level, embedding level of each cell).

    A line is right-to-left only if it *starts* with an RTL letter, so that a "> " or "$ " prompt
    followed by Persian does not throw the prompt to the far end.
    """
    kinds = [_kind(c) for c in cells]
    first = next((k for c, k in zip(cells, kinds) if c.strip()), "L")
    base = 1 if first == "R" else 0
    n = len(kinds)
    for i in range(n):  # marks and wide-character tails follow the cell before them
        if kinds[i] == "NSM" or cells[i] == "":
            kinds[i] = kinds[i - 1] if i else "N"
    for i in range(1, n - 1):  # 1.5  1,000  12:30
        if kinds[i] == "SEP" and kinds[i - 1] == kinds[i + 1] and kinds[i - 1] in ("EN", "AN"):
            kinds[i] = kinds[i - 1]
    for i in range(n):  # % and $ next to a number belong to it
        if kinds[i] == "ET" and ((i and kinds[i - 1] == "EN") or (i + 1 < n and kinds[i + 1] == "EN")):
            kinds[i] = "EN"
    strong = "R" if base else "L"
    for i in range(n):  # a European number after a left-to-right word is part of it
        if kinds[i] in ("L", "R"):
            strong = kinds[i]
        elif kinds[i] == "EN" and strong == "L":
            kinds[i] = "L"
    kinds = ["N" if k in ("SEP", "ET") else k for k in kinds]
    i = 0
    while i < n:  # neutrals take the direction both neighbours agree on, else the paragraph's
        if kinds[i] != "N":
            i += 1
            continue
        j = i
        while j < n and kinds[j] == "N":
            j += 1
        side = [("L" if k == "L" else "R") for k in
                (kinds[i - 1] if i else ("R" if base else "L"), kinds[j] if j < n else ("R" if base else "L"))]
        kinds[i:j] = [side[0] if side[0] == side[1] else ("R" if base else "L")] * (j - i)
        i = j
    table = {"L": 0, "R": 1, "EN": 2, "AN": 2} if not base else {"L": 2, "R": 1, "EN": 2, "AN": 2}
    return base, [table[k] for k in kinds]


def visual_order(cells):
    """-> (order, level): order[v] is the typed index shown at column v. Trailing blanks stay put."""
    end = len(cells)
    while end and cells[end - 1] == " ":
        end -= 1
    _, level = levels(cells[:end])
    order = list(range(end))
    for depth in (2, 1):  # reverse every run at this level or deeper
        i = 0
        while i < end:
            if level[order[i]] < depth:
                i += 1
                continue
            j = i
            while j < end and level[order[j]] >= depth:
                j += 1
            order[i:j] = order[i:j][::-1]
            i = j
    # A wide character must keep its first cell on the left.
    for v in range(end - 1):
        if cells[order[v]] == "" and order[v + 1] == order[v] - 1:
            order[v], order[v + 1] = order[v + 1], order[v]
    return order + list(range(end, len(cells))), level + [0] * (len(cells) - end)


def layout(cells):
    """-> (order, glyph text for each typed cell) ready to paint."""
    glyphs = shape(cells)
    order, level = visual_order(cells)
    for i, g in enumerate(glyphs):
        if level[i] % 2 and g in MIRROR:
            glyphs[i] = MIRROR[g]
    return order, glyphs
