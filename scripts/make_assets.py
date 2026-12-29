#!/usr/bin/env python3
"""Draw assets/logo.svg and assets/screenshot.svg from the real interface code."""
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smiths import ansi, config, logo, scenes, theme, view  # noqa: E402

BACKGROUND, FOREGROUND = "#0a0f0c", "#e6edf3"
CW, CH = 12, 24            # one character cell of the logo
# Which edges of its cell each box-drawing character touches.
EDGES = {"─": "lr", "│": "tb", "╭": "rb", "╮": "lb", "╯": "lt", "╰": "rt", "┌": "rb", "┐": "lb",
         "└": "rt", "┘": "lt", "├": "tbr", "┤": "tbl", "┬": "lrb", "┴": "lrt", "╴": "l", "╶": "r",
         "╵": "t", "╷": "b"}
ROUND = "╭╮╯╰"


def glyph_path(ch, col, row):
    x, y = col * CW, row * CH
    cx, cy = x + CW / 2, y + CH / 2
    ends = {"l": (x, cy), "r": (x + CW, cy), "t": (cx, y), "b": (cx, y + CH)}
    points = [ends[e] for e in EDGES[ch]]
    if ch in ROUND:
        (ax, ay), (bx, by) = points
        near = cy + (CW / 2 if by > cy else -CW / 2)
        return f"M{ax:g} {ay:g}Q{cx:g} {cy:g} {cx:g} {near:g}L{bx:g} {by:g}"
    return "".join(f"M{cx:g} {cy:g}L{px:g} {py:g}" for px, py in points)


def logo_svg(th):
    word, colors = logo.wordmark(), th["colors"]["gradient"]
    offset = (len(logo.MARK[0]) + logo.GAP) * CW
    w, h = offset + len(word[0]) * CW, 3 * CH

    def path(rows):
        return "".join(glyph_path(ch, c, r) for r, line in enumerate(rows)
                       for c, ch in enumerate(line) if ch in EDGES)

    # Darker than in the terminal, so the logo also reads on a white page.
    ink = [ansi.mix(color, colors[-1], 0.45) for color in colors]
    stops = "".join(f'<stop offset="{i / (len(ink) - 1):g}" stop-color="{c}"/>'
                    for i, c in enumerate(ink))
    units = 'gradientUnits="userSpaceOnUse"'
    return "".join((
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-12 -8 {w + 24} {h + 16}" ',
        f'width="{w + 24}" height="{h + 16}" role="img" aria-label="{config.APP}"><defs>',
        f'<linearGradient id="g" {units} x1="0" x2="{w - offset}">{stops}</linearGradient>',
        f'<linearGradient id="m" {units} x1="0" y1="0" x2="0" y2="{h}">',
        f'<stop offset=".1" stop-color="{colors[1]}" stop-opacity=".15"/>',
        f'<stop offset="1" stop-color="{colors[1]}"/></linearGradient></defs>',
        '<g fill="none" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">',
        f'<path d="{path(logo.MARK)}" stroke="url(#m)"/>',
        f'<path transform="translate({offset})" d="{path(word)}" stroke="url(#g)"/></g></svg>\n'))


def spans(line):
    """Split a painted line into (text, style) pieces."""
    style, out = {}, []
    for part in re.split(r"(\x1b\[[0-9;]*m)", line):
        m = re.match(r"\x1b\[([0-9;]*)m", part)
        if not m:
            if part:
                out.append((part, dict(style)))
            continue
        codes = [int(n or 0) for n in m[1].split(";")]
        while codes:
            code = codes.pop(0)
            if code == 0:
                style.clear()
            elif code in (1, 2):
                style["bold" if code == 1 else "dim"] = True
            elif code in (38, 48):
                style["fg" if code == 38 else "bg"] = "#{:02x}{:02x}{:02x}".format(*codes[1:4])
                codes = codes[4:]
    return out


def terminal_svg(lines, columns, cw=8.4, ch=19):
    width, height, body = columns * cw + 40, len(lines) * ch + 68, []
    for y, line in enumerate(lines):
        x = 0
        for text, st in spans(line):
            n = ansi.width(text)
            px, py = 20 + x * cw, 48 + y * ch
            if st.get("bg"):
                body.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{n * cw + .3:.1f}" '
                            f'height="{ch + .3}" fill="{st["bg"]}"/>')
            if text.strip():
                px += (len(text) - len(text.lstrip())) * cw
                shown = text.strip()
                extra = ' font-weight="700"' if st.get("bold") else ""
                extra += ' opacity=".55"' if st.get("dim") else ""
                body.append(f'<text x="{px:.1f}" y="{py + 14:.1f}" '
                            f'textLength="{ansi.width(shown) * cw:.1f}" '
                            f'fill="{st.get("fg", FOREGROUND)}"{extra}>{escape(shown)}</text>')
            x += n
    dots = "".join(f'<circle cx="{24 + i * 18}" cy="22" r="5.5" fill="#2a352e"/>' for i in range(3))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height}" '
            f'width="{width:.0f}" height="{height}" xml:space="preserve" '
            'font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace" font-size="14">'
            f'<rect width="100%" height="100%" rx="10" fill="{BACKGROUND}"/>{dots}{"".join(body)}'
            '</svg>\n')


def demo_lines(th, columns=112, rows=27, side=34):
    now = 1000.0

    def agent(ident, account, name, status, age, git, detail="", meter=None):
        return {"id": ident, "account": account, "name": name, "status": status,
                "since": now - age, "git": git, "detail": detail,
                "meter": meter}

    state = {"agents": [agent("a", "Work", "cart-totals", "working", 134, ("main", True),
                              "Edit cart.ts", (124_000, 367_000)),
                        agent("b", "Work", "coupon-bug", "waiting", 12, ("fix/coupons", False),
                              "Bash npm test", (318_000, 367_000)),
                        agent("c", "Work", "docs", "done", 380, ("docs", True),
                              meter=(41_000, 367_000)),
                        agent("d", "Personal", "blog", "working", 47, ("main", False),
                              "Write post.md", (76_000, 367_000))],
             "accounts": ["Work", "Personal"], "selected": 1,
             "limits": {"Work": [("5h", 62), ("7d", 38)], "Personal": [("5h", 17), ("7d", 9)]},
             "open": None, "help": False,
             "question": None, "message": "", "motion": "reduced", "toggle_key": "ctrl-p"}
    left, _ = view.render(state, th, side, rows, now)
    rain = scenes.Rain(0.12, (2.5, 6), (3, 9), seed=9)
    rain.fit(columns - side - 1, rows)
    right = scenes.scene(th, columns - side - 1, rows, rain)
    border = ansi.paint("│", th["colors"]["border"])
    out = []
    for a, b in zip(left, right):
        plain = ansi.width(re.sub(r"\x1b\[[0-9;]*m", "", a))
        out.append(a + " " * (side - plain) + border + b)
    return out, columns


def main():
    ansi.MODE = "truecolor"
    th = theme.load(theme.DEFAULT)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "logo.svg").write_text(logo_svg(th), encoding="utf-8")
    (assets / "screenshot.svg").write_text(terminal_svg(*demo_lines(th)), encoding="utf-8")


if __name__ == "__main__":
    main()
