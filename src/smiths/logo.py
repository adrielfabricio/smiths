"""The wordmark, drawn from the app name with a small rounded line font."""
from .ansi import mix, paint, ramp
from .config import APP

FONT = {
    "a": ("╭─╮", "├─┤", "╵ ╵"), "b": ("┌─╮", "├─┤", "└─╯"), "c": ("╭─╴", "│  ", "╰─╴"),
    "d": ("┌─╮", "│ │", "└─╯"), "e": ("╭─╴", "├─╴", "╰─╴"), "f": ("╭─╴", "├─╴", "╵  "),
    "g": ("╭─╴", "│╶╮", "╰─╯"), "h": ("╷ ╷", "├─┤", "╵ ╵"), "i": ("╷", "│", "╵"),
    "j": ("  ╷", "  │", "╰─╯"), "k": ("╷ ╷", "├┬╯", "╵╰╴"), "l": ("╷  ", "│  ", "╰─╴"),
    "m": ("╭─┬─╮", "│ │ │", "╵ ╵ ╵"), "n": ("╭─╮", "│ │", "╵ ╵"), "o": ("╭─╮", "│ │", "╰─╯"),
    "p": ("╭─╮", "├─╯", "╵  "), "q": ("╭─╮", "│ │", "╰─┴"), "r": ("╭─╮", "├┬╯", "╵╰╴"),
    "s": ("╭─╴", "╰─╮", "╶─╯"), "t": ("╶┬╴", " │ ", " ╵ "), "u": ("╷ ╷", "│ │", "╰─╯"),
    "v": ("╷ ╷", "│╭╯", "╰╯ "), "w": ("╷ ╷ ╷", "│ │ │", "╰─┴─╯"), "x": ("╮ ╭", "├─┤", "╯ ╰"),
    "y": ("╷ ╷", "╰┬╯", " ╵ "), "z": ("╶─╮", "╭─╯", "╰─╴"), "-": ("   ", "╶─╴", "   "),
}
HEIGHT = 3
# Three drops of rain, one per agent: they are brighter towards the ground.
MARK = ("  ╷ ╷", "╷ │ ╵", "╵ ╵  ")
MARK_LIGHT = (0.35, 0.65, 1.0)
GAP = 3


def wordmark(name=APP):
    letters = [FONT[c] for c in name.lower() if c in FONT]
    return [" ".join(glyph[row] for glyph in letters) for row in range(HEIGHT)]


def cells(theme, name=APP):
    """The logo as rows of (character, colour), or None where it is empty."""
    colors, word = theme["colors"]["gradient"], wordmark(name)
    last = max(1, len(word[0]) - 1)
    rows = []
    for row in range(HEIGHT):
        light = mix(theme["colors"]["border"], theme["colors"]["accent"], MARK_LIGHT[row])
        line = [(ch, light) for ch in MARK[row] + " " * GAP]
        line += [(ch, ramp(colors, x / last)) for x, ch in enumerate(word[row])]
        rows.append([None if ch == " " else (ch, color) for ch, color in line])
    return rows


def logo_width(name=APP):
    return len(MARK[0]) + GAP + len(wordmark(name)[0])


def render(theme, name=APP):
    return ["".join(paint(*cell, bold=True) if cell else " " for cell in row)
            for row in cells(theme, name)]
