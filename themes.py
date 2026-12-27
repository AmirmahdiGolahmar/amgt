"""Themes for myterm. Copy a block, rename it, change it: it shows up in the picker."""
import json

NAMES = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")


def ansi(normal, bright):
    """Two space-separated lists of 8 colors -> {'red': ..., 'brightred': ...}"""
    out = dict(zip(NAMES, normal.split()))
    out.update(("bright" + n, c) for n, c in zip(NAMES, bright.split()))
    return out


# bg / bg2     gradient, top to bottom        backdrop  aurora | tiles | seeds | rules | crt | grid | none
#                                                       waves | stars | petals | rain
# cursor_shape beam | block | underline       glow      0 = off, about 40-70 = soft light around text
THEMES = {
    "midnight": dict(
        label="Midnight", note="deep night, aurora", bg="#0d1220", bg2="#0a0e19", fg="#d5def5", dim="#7c89ab",
        bar="#141b2e", accent="#7cc4ff", accent2="#9d8cff", cursor="#7cf5d0", sel="#2c4a7c",
        cursor_shape="beam", backdrop="aurora", glow=0, opacity=0.95, radius=14,
        ansi=ansi("#5b6786 #ff7d90 #7ee2a8 #ffd07a #7cb4ff #c3a0ff #6fe0e6 #c3cde6",
                  "#7c89ab #ff9cab #a2f0c2 #ffe0a3 #a3ccff #d8c0ff #9af0f3 #ffffff")),
    "tilework": dict(
        label="Tilework", note="lapis and turquoise tiles", bg="#0a2148", bg2="#071836", fg="#e6eefb", dim="#8ea6cf",
        bar="#0c2a5a", accent="#2fd3c9", accent2="#f0c05a", cursor="#f0c05a", sel="#1c6a86",
        cursor_shape="block", backdrop="tiles", glow=0, opacity=0.97, radius=6,
        ansi=ansi("#6681b0 #ff8a7a #6fe0a0 #f0c05a #74b2ff #d3a4f5 #2fd3c9 #cfdcf2",
                  "#8ea6cf #ffaa9d #98efbd #ffd987 #a0cbff #e5c4ff #7aeae2 #ffffff")),
    "pomegranate": dict(
        label="Pomegranate", note="pomegranate seeds", bg="#210a14", bg2="#17060e", fg="#f7dfe2", dim="#ad7f8a",
        bar="#320f1e", accent="#ff5470", accent2="#ffb199", cursor="#ff5470", sel="#7a1f3a",
        cursor_shape="beam", backdrop="seeds", glow=0, opacity=0.96, radius=18,
        ansi=ansi("#8a5a66 #ff5f78 #a9d18e #f5bd6e #9db4f0 #f08fc0 #8fd3c8 #e6c8cc",
                  "#ad7f8a #ff8d9e #c5e6ae #ffd596 #bccdfb #ffb3d6 #b2e8df #ffffff")),
    "notebook": dict(
        label="Notebook", note="light, ruled notebook", bg="#f5f8fb", bg2="#eef3f8", fg="#1d2b3f", dim="#5d6d84",
        bar="#e2eaf2", accent="#1f55c4", accent2="#d0314a", cursor="#1f55c4", sel="#ffe27a",
        cursor_shape="underline", backdrop="rules", glow=0, opacity=1.0, radius=10,
        ansi=ansi("#1d2b3f #c0253d #1b7340 #8a5800 #1f55c4 #8a35ad #0b6f82 #5d6d84",
                  "#4a5a72 #a81a31 #14613a #764a00 #17439f #742796 #085d6d #37465b")),
    "amber": dict(
        label="Amber", note="old amber CRT", bg="#170d02", bg2="#120a01", fg="#ffb52e", dim="#a8701a",
        bar="#241503", accent="#ffc658", accent2="#ff8c1a", cursor="#ffc658", sel="#6b4205",
        cursor_shape="block", backdrop="crt", glow=46, opacity=1.0, radius=22,
        ansi=ansi("#8a5a12 #ff7a3d #d9c04a #ffd44d #e8a04a #ff9d5c #f2cf86 #ffc658",
                  "#a8701a #ff9763 #ead873 #ffe37f #f5b96e #ffb685 #ffe2ab #fff0cf")),
    "neon": dict(
        label="Neon", note="retro horizon", bg="#170b2e", bg2="#220b3a", fg="#f0e4ff", dim="#9a80c4",
        bar="#210f40", accent="#ff5fc4", accent2="#38e8ff", cursor="#38e8ff", sel="#5c2a94",
        cursor_shape="block", backdrop="grid", glow=30, opacity=0.95, radius=4,
        ansi=ansi("#7a62a3 #ff6188 #6df7a4 #ffe066 #7fa8ff #ff5fc4 #38e8ff #d9c8f0",
                  "#9a80c4 #ff8aa6 #9bfbc1 #ffec9c #a9c5ff #ff93d8 #86f1ff #ffffff")),
    "ocean": dict(
        label="Ocean", note="rolling waves", bg="#06222e", bg2="#041820", fg="#dcf3f5", dim="#7fa9b3",
        bar="#0a2e3c", accent="#3fc7e8", accent2="#5fe0b7", cursor="#5fe0b7", sel="#145a73",
        cursor_shape="beam", backdrop="waves", glow=0, opacity=0.95, radius=16,
        ansi=ansi("#5c8793 #ff8b8b #6fe3a8 #f2d083 #6cbcff #c9a8f5 #4fd6e0 #c5dfe3",
                  "#7fa9b3 #ffaaaa #9af0c4 #ffe2a8 #9ed3ff #ddc6ff #8aecf2 #ffffff")),
    "cosmos": dict(
        label="Cosmos", note="stars and nebula", bg="#07060f", bg2="#0d0a1c", fg="#e4e0f5", dim="#8d87ad",
        bar="#14112a", accent="#b594ff", accent2="#ff8fd0", cursor="#ffe08a", sel="#3d2f75",
        cursor_shape="beam", backdrop="stars", glow=0, opacity=0.97, radius=14,
        ansi=ansi("#696388 #ff7a93 #83dfa9 #f5cf7d #88a9ff #c193ff #79d7ea #cbc6e3",
                  "#8d87ad #ff9fb1 #a8efc4 #ffe2a6 #adc4ff #d6b8ff #a5eaf7 #ffffff")),
    "blossom": dict(
        label="Blossom", note="light, falling petals", bg="#fff6f8", bg2="#fdeaf0", fg="#3d2430", dim="#856170",
        bar="#f8dde5", accent="#b8306a", accent2="#e8739c", cursor="#b8306a", sel="#ffd0dd",
        cursor_shape="beam", backdrop="petals", glow=0, opacity=1.0, radius=18,
        ansi=ansi("#3d2430 #b4232f #2d6e3e #855300 #2b55b0 #8d2f8f #0f6b75 #856170",
                  "#5c3d4b #971a25 #235a31 #6f4500 #21448f #762678 #0a5860 #573846")),
    "matrix": dict(
        label="Matrix", note="green digital rain", bg="#020a04", bg2="#010602", fg="#8dffa3", dim="#4a9a5c",
        bar="#06170a", accent="#3dff6e", accent2="#1fbf52", cursor="#3dff6e", sel="#14522a",
        cursor_shape="block", backdrop="rain", glow=36, opacity=0.97, radius=4,
        ansi=ansi("#3f7d4d #ff6b5e #3ddc62 #d6e65a #4fc3a1 #a6d66f #6dffc8 #b5f5c0",
                  "#4a9a5c #ff9187 #7dff98 #eefc8a #7fe0c3 #c8f09a #a8ffe0 #e8ffec")),
    "graphite": dict(
        label="Graphite", note="plain and calm", bg="#1c1e22", bg2="#181a1d", fg="#dfe1e5", dim="#8b9099",
        bar="#25282d", accent="#8ab4f8", accent2="#a8c7a0", cursor="#dfe1e5", sel="#3b4a63",
        cursor_shape="block", backdrop="none", glow=0, opacity=1.0, radius=10,
        ansi=ansi("#70757f #f28b82 #8fd19e #e8c872 #8ab4f8 #c9a0e8 #7fd0d8 #c4c7cc",
                  "#8b9099 #f6aea9 #b1e2bc #f4dc9e #aecbfa #dbbef2 #a8e2e8 #ffffff")),
    # chrome="mac" changes the shape of the window too, not only its colors (see mac.py).
    "mac-dark": dict(
        label="Mac Dark", note="macOS window, dark", bg="#1e1e1e", bg2="#1e1e1e", fg="#e6e6e6", dim="#98989d",
        bar="#2c2c2e", accent="#0a84ff", accent2="#bf5af2", cursor="#9e9e9e", sel="#3f638b",
        cursor_shape="block", backdrop="none", glow=0, opacity=0.96, radius=11,
        chrome="mac", font="DejaVu Sans Mono", blink=False,
        ansi=ansi("#7d7d82 #ff6961 #32d74b #ffd60a #5e9eff #da8fff #64d2ff #d1d1d6",
                  "#98989d #ff8a84 #66e07a #ffe566 #8ab8ff #e8b4ff #99e3ff #ffffff")),
    "mac-light": dict(
        label="Mac Light", note="macOS window, light", bg="#ffffff", bg2="#ffffff", fg="#1d1d1f", dim="#6e6e73",
        bar="#ececee", accent="#0066cc", accent2="#8944ab", cursor="#8e8e93", sel="#b4d5fe",
        cursor_shape="block", backdrop="none", glow=0, opacity=1.0, radius=11,
        chrome="mac", font="DejaVu Sans Mono", blink=False,
        ansi=ansi("#1d1d1f #c41a16 #1e7a2e #8a6100 #0451a5 #9b2393 #0b7285 #6e6e73",
                  "#48484a #a5140f #16641f #725000 #033d7d #7d1c77 #085c6b #3a3a3c")),
}


# ---------- Themes made in the editor, kept in themes.json in the config folder ----------
BUILTIN = tuple(THEMES)
BACKDROPS = ("none", "aurora", "tiles", "seeds", "rules", "crt", "grid", "waves", "stars", "petals", "rain")
CURSOR_SHAPES = ("beam", "block", "underline")
COLOR_KEYS = ("bg", "bg2", "fg", "dim", "bar", "accent", "accent2", "cursor", "sel")


def checked(saved):
    """A full, safe theme from whatever the file holds; missing or bad values come from Midnight."""
    def color(value, default):
        ok = isinstance(value, str) and len(value) == 7 and value[0] == "#"
        return value if ok and all(c in "0123456789abcdefABCDEF" for c in value[1:]) else default

    base = THEMES["midnight"]
    out = {k: color(saved.get(k), base[k]) for k in COLOR_KEYS}
    colors = saved.get("ansi") if isinstance(saved.get("ansi"), dict) else {}
    out["ansi"] = {k: color(colors.get(k), v) for k, v in base["ansi"].items()}
    out["label"] = str(saved.get("label") or "My theme")[:40]
    out["note"] = "your theme"
    out["custom"] = True
    out["chrome"] = "mac" if saved.get("chrome") == "mac" else ""
    out["font"] = saved["font"] if isinstance(saved.get("font"), str) else ""
    out["blink"] = saved.get("blink") is not False
    for key, allowed in (("backdrop", BACKDROPS), ("cursor_shape", CURSOR_SHAPES)):
        out[key] = saved[key] if saved.get(key) in allowed else base[key]
    for key, low, high in (("glow", 0, 100), ("radius", 0, 24), ("opacity", .2, 1.0)):
        value = saved.get(key)
        out[key] = max(low, min(high, value)) if isinstance(value, (int, float)) else base[key]
    return out


def load_user(path):
    """Replace the user's themes in THEMES with those in the file. -> the file's time stamp."""
    try:
        stamp = path.stat().st_mtime_ns
        saved = json.loads(path.read_text())
        found = {name: checked(data) for name, data in saved.items()
                 if name.startswith("custom-") and isinstance(data, dict)}
    except (OSError, ValueError, AttributeError):
        stamp, found = 0, {}
    for name in [n for n in THEMES if n not in BUILTIN]:
        del THEMES[name]
    THEMES.update(found)
    return stamp


def save_user(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps({n: t for n, t in THEMES.items() if n not in BUILTIN}, indent=2))
    draft.replace(path)
