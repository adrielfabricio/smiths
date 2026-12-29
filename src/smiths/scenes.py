"""The full-size scenes: the launch animation and the welcome pane."""
import os
import random
import time

from . import config, logo, theme
from .ansi import mix, paint, ramp
from .term import Screen
from .tmux import tmux

GLYPHS = sorted({ch for glyph in logo.FONT.values() for row in glyph for ch in row} - {" "})


class Rain:
    """Falling pieces of the logo's own letters."""

    def __init__(self, density, speed, length, seed=None):
        self.density, self.speed, self.length = density, speed, length
        self.rng, self.size, self.drops = random.Random(seed), None, []

    def fit(self, w, h):
        if self.size != (w, h):
            self.size = (w, h)
            count = max(3, int(w * self.density))
            self.drops = [self._drop(self.rng.uniform(-h, h)) for _ in range(count)]

    def _drop(self, y):
        w = self.size[0]
        return [self.rng.randrange(w), y, self.rng.uniform(*self.speed),
                self.rng.randint(*self.length)]

    def step(self, dt):
        for i, (x, y, speed, length) in enumerate(self.drops):
            y += dt * speed
            fresh = y - length > self.size[1]
            self.drops[i] = self._drop(-self.rng.uniform(0, 6)) if fresh else [x, y, speed, length]

    def cells(self):
        """Yield (x, y, character, brightness), brightest at the head."""
        for x, y, _, length in self.drops:
            for k in range(length):
                row = int(y) - k
                yield x, row, GLYPHS[(x * 7 + row * 13) % len(GLYPHS)], 1 - k / length


def shade(colors, light):
    """Colour of a glyph in the rain, from the dark tail to the bright head."""
    return ramp([colors["border"], colors["accent"], colors["gradient"][0]], light)


def logo_left(w):
    return (w - logo.logo_width()) // 2


def paint_rows(rows):
    return ["".join(paint(*cell) if cell else " " for cell in row) for row in rows]


def launch(th, seconds=1.7):
    """Glyphs rain down and lock into the logo. Any key skips it."""
    c, rain = th["colors"], Rain(0.7, (26, 60), (5, 14))
    word = logo.cells(th)
    tagline = config.TAGLINE
    with Screen() as screen:
        start = last = time.time()
        while True:
            now = time.time()
            t = (now - start) / seconds
            w, h = screen.dimensions()
            if (w, h) != rain.size:
                rain.fit(w, h)
                for drop in rain.drops:         # start above the screen
                    drop[1] = -rain.rng.uniform(0, h)
            rain.step(now - last)
            last = now
            screen.draw(paint_rows(launch_frame(t, w, h, rain, word, tagline, c)))
            if t >= 1.15 or screen.read(1 / 30):
                return


def launch_frame(t, w, h, rain, word, tagline, c):
    rows = [[None] * w for _ in range(h)]
    fade = min(1.0, max(0.0, (0.95 - t) / 0.3))
    if fade > 0:
        for x, y, ch, light in rain.cells():
            if 0 <= x < w and 0 <= y < h and light * fade > 0.08:
                rows[y][x] = (ch, shade(c, light * fade))
    left, top = logo_left(w), (h - 5) // 2
    if left < 1 or top < 1:
        return rows
    for r, line in enumerate(word):
        for x, cell in enumerate(line):
            lock = 0.35 + (x * 37 + r * 11) % 23 / 23 * 0.4
            if cell and t >= lock:
                glow = max(0.0, 1 - (t - lock) / 0.15)
                rows[top + r][left + x] = (cell[0], mix(cell[1], c["gradient"][0], glow))
            elif t > 0.75:
                rows[top + r][left + x] = None
    if t > 0.8:
        at = (w - len(tagline)) // 2
        shown = int((t - 0.8) / 0.25 * len(tagline))
        for i, ch in enumerate(tagline):
            rows[top + 4][at + i] = (ch, c["muted"]) if i < shown and ch != " " else None
    return rows


def scene(th, w, h, rain, hints=()):
    """The still logo, tagline and key hints, with light rain around them."""
    c = th["colors"]
    rows = [[None] * w for _ in range(h)]
    if rain:
        for x, y, ch, light in rain.cells():
            if 0 <= x < w and 0 <= y < h:
                rows[y][x] = (ch, mix(c["border"], c["accent"], (light ** 2) * 0.35))
    hint = []
    for key, text in hints:
        hint += [None] * 3 * bool(hint) + [(ch, c["accent"]) for ch in key] + [None]
        hint += [(ch, c["muted"]) if ch != " " else None for ch in text]
    tagline = [(ch, c["muted"]) if ch != " " else None for ch in config.TAGLINE]
    block = [*logo.cells(th), [], tagline]
    if hint:
        block += [[], [], hint]
    widest = max(map(len, block))
    if w < widest + 2 or logo_left(w) < 1 or h < len(block) + 2:
        block, widest = ([hint], len(hint)) if hint and w >= len(hint) + 2 else ([], 0)
    top, edge = (h - len(block)) // 2, (w - widest) // 2 - 2
    for y in range(max(0, top - 1), min(h, top + len(block) + 1) if block else 0):
        for x in range(max(0, edge), min(w, edge + widest + 4)):
            rows[y][x] = None                   # keep the rain off the text
    for r, line in enumerate(block):
        is_logo = len(block) > 1 and r < logo.HEIGHT
        at = logo_left(w) if is_logo else (w - len(line)) // 2
        for i, cell in enumerate(line):
            rows[top + r][at + i] = cell
    return paint_rows(rows)


def welcome():
    """Fills the right side while no agent is open. Keys typed here go to the sidebar."""
    me, rain = os.environ["TMUX_PANE"], Rain(0.12, (2.5, 6), (3, 9), seed=7)
    hints = (("n", "new agent"), ("s", "settings"), ("?", "help"))
    cfg = config.load()
    th, visible, checked, last, drawn = theme.load(cfg["theme"]), True, 0, time.time(), None
    with Screen() as screen:
        while True:
            now = time.time()
            if now - checked > 1:
                checked = now
                cfg = config.load() or cfg
                th = theme.load(cfg["theme"])
                visible = tmux("display-message", "-p", "-t", me, "#{session_name}") == config.APP
            w, h = screen.dimensions()
            rain.fit(w, h)
            moving = cfg["motion"] == "full" and visible
            if moving:
                rain.step(min(0.5, now - last))
            last = now
            if moving or drawn != (w, h, th["name"]):
                drawn = (w, h, th["name"])
                screen.draw(scene(th, w, h, rain, hints))
            for key in screen.read(0.12 if moving else 0.5):
                if isinstance(key, str):
                    sidebar = tmux("show-options", "-gqv", "@sidebar")
                    tmux("select-pane", "-t", sidebar)
                    if len(key) == 1:
                        tmux("send-keys", "-t", sidebar, "-l", key)
