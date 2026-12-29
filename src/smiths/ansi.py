"""Colour and text helpers. Colours are '#rrggbb', or None for the terminal default."""
import os
import unicodedata

RESET = "\x1b[0m"
MODE = "truecolor"           # truecolor | 256 | none


def detect_mode(inside_tmux=False):
    """tmux converts truecolor for the outer terminal, so panes can always use it."""
    global MODE
    if os.environ.get("NO_COLOR"):
        MODE = "none"
    elif inside_tmux or os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        MODE = "truecolor"
    else:
        MODE = "256"
    return MODE


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    """Blend colour a into b; t goes from 0 to 1."""
    if a is None or b is None:
        return a if t < 0.5 else b
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(rgb(a), rgb(b)))


def _code(color, base):
    r, g, b = rgb(color)
    if MODE == "truecolor":
        return f"{base};2;{r};{g};{b}"
    if max(r, g, b) - min(r, g, b) < 12:
        n = 232 + min(23, max(0, round((r - 8) / 10)))
    else:
        n = 16 + 36 * round(r / 255 * 5) + 6 * round(g / 255 * 5) + round(b / 255 * 5)
    return f"{base};5;{n}"


def paint(text, fg=None, bg=None, bold=False, dim=False):
    codes = []
    if bold:
        codes.append("1")
    if dim:
        codes.append("2")
    if MODE != "none":
        if fg:
            codes.append(_code(fg, 38))
        if bg:
            codes.append(_code(bg, 48))
    return f"\x1b[{';'.join(codes)}m{text}{RESET}" if codes else text


def ramp(colors, t):
    """Pick the colour at position t (0 to 1) along a list of colours."""
    if len(colors) == 1:
        return colors[0]
    t = min(1.0, max(0.0, t)) * (len(colors) - 1)
    i = min(int(t), len(colors) - 2)
    return mix(colors[i], colors[i + 1], t - i)


def gradient(text, colors, shine=None, bg=None, bold=False):
    """Paint text along a ramp. 'shine' is the position of a moving highlight."""
    out, n = [], max(1, len(text) - 1)
    for i, ch in enumerate(text):
        color = ramp(colors, i / n)
        if shine is not None:
            color = mix(color, "#ffffff", max(0.0, 1 - abs(i - shine) / 2.5) * 0.75)
        out.append(ch if ch == " " and not bg else paint(ch, color, bg, bold))
    return "".join(out)


def char_width(ch):
    if unicodedata.combining(ch) or ch in "\u200d\ufe0f":
        return 0
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1


def width(text):
    return sum(map(char_width, text))


def clean(text):
    """Make text from files or agents safe to print on one line."""
    return "".join(c if c.isprintable() else " " for c in str(text))


def clip(text, limit):
    if width(text) <= limit:
        return text
    if limit <= 0:
        return ""
    out, used = [], 0
    for ch in text:
        w = char_width(ch)
        if used + w > limit - 1:
            break
        out.append(ch)
        used += w
    return "".join(out) + "…"
