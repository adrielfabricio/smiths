"""A very small terminal layer: raw input, mouse, and flicker-free frames."""
import codecs
import os
import re
import select
import shutil
import sys
import termios
import tty

KEYS = {"\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left",
        "\x1bOA": "up", "\x1bOB": "down", "\x1bOC": "right", "\x1bOD": "left",
        "\x1b[H": "home", "\x1b[F": "end", "\x1b[1~": "home", "\x1b[4~": "end",
        "\x01": "home", "\x05": "end", "\x1b[3~": "delete", "\x7f": "backspace",
        "\x08": "backspace", "\x15": "ctrl-u", "\x17": "ctrl-w", "\x1b\x7f": "ctrl-w",
        "\x1bb": "word-left", "\x1bf": "word-right", "\x1b[1;3D": "word-left",
        "\x1b[1;3C": "word-right", "\r": "enter", "\n": "enter", "\x1b": "esc",
        "\x03": "ctrl-c", "\t": "tab", "\x1b[I": "focus", "\x1b[O": "blur",
        "\x1b[24~": "next-agent"}
TOKEN = re.compile(r"\x1b\[200~(?P<paste>.*?)\x1b\[201~"
                   r"|\x1b\[<(?P<button>\d+);(?P<x>\d+);(?P<y>\d+)(?P<press>[Mm])"
                   r"|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1bO.|\x1b[^\x1b]|.", re.S)
UNFINISHED = re.compile(r"\x1b(\[[0-9;<?]*|O)?$")


def parse_input(data):
    """Turn raw input into key names, characters, ('click', x, y) and ('paste', text)."""
    out = []
    for m in TOKEN.finditer(data):
        if m["paste"] is not None:
            out.append(("paste", m["paste"]))
        elif m["button"] is not None:
            if m["button"] == "0" and m["press"] == "M":
                out.append(("click", int(m["x"]) - 1, int(m["y"]) - 1))
        elif m[0] in KEYS:
            out.append(KEYS[m[0]])
        elif len(m[0]) == 1 and m[0].isprintable():
            out.append(m[0])
    return out


class Line:
    """An editable line of text."""

    def __init__(self, text=""):
        self.text, self.at = text, len(text)

    def insert(self, text):
        text = "".join(c if c.isprintable() else " " for c in text)
        self.text = self.text[:self.at] + text + self.text[self.at:]
        self.at += len(text)

    def _word(self, step):
        at, limit = self.at, 0 if step < 0 else len(self.text)
        seen = False
        while at != limit:
            solid = self.text[at - 1 if step < 0 else at] not in " /"
            if seen and not solid:
                break
            seen, at = seen or solid, at + step
        return at

    def key(self, key):
        text, at = self.text, self.at
        if isinstance(key, tuple):
            if key[0] == "paste":
                self.insert(key[1].strip("\r\n"))
        elif len(key) == 1:
            self.insert(key)
        elif key == "backspace" and at:
            self.text, self.at = text[:at - 1] + text[at:], at - 1
        elif key == "delete":
            self.text = text[:at] + text[at + 1:]
        elif key == "ctrl-u":
            self.text, self.at = text[at:], 0
        elif key == "ctrl-w":
            self.at = self._word(-1)
            self.text = text[:self.at] + text[at:]
        elif key in ("left", "right"):
            self.at = min(len(text), max(0, at + (1 if key == "right" else -1)))
        elif key in ("word-left", "word-right"):
            self.at = self._word(1 if key == "word-right" else -1)
        elif key in ("home", "end"):
            self.at = 0 if key == "home" else len(text)


class Screen:
    def __init__(self, mouse=False, alternate=True):
        self.mouse, self.alternate = mouse, alternate
        self.fd, self.last, self.size = sys.stdin.fileno(), [], None
        self.decoder = codecs.getincrementaldecoder("utf-8")("ignore")

    def __enter__(self):
        self.saved = termios.tcgetattr(self.fd)
        tty.setraw(self.fd)
        self.write(("\x1b[?1049h" if self.alternate else "") + "\x1b[?25l"
                   + ("\x1b[?1000h\x1b[?1006h\x1b[?1004h" if self.mouse else ""))
        return self

    def __exit__(self, *_):
        self.write(("\x1b[?1004l\x1b[?1006l\x1b[?1000l" if self.mouse else "") + "\x1b[?25h"
                   + ("\x1b[?1049l" if self.alternate else ""))
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)

    def write(self, data):
        sys.stdout.write(data)
        sys.stdout.flush()

    def dimensions(self):
        size = shutil.get_terminal_size()
        try:
            size = os.get_terminal_size(sys.stdout.fileno())
        except OSError:
            pass
        return size.columns, size.lines

    def draw(self, lines):
        """Write only the lines that changed since the last frame."""
        size = self.dimensions()
        if size != self.size:
            self.size, self.last = size, []
            self.write("\x1b[2J")
        lines = lines[:size[1]] + [""] * (size[1] - len(lines))
        out = [f"\x1b[{i + 1};1H{line}\x1b[0m\x1b[K" for i, line in enumerate(lines)
               if i >= len(self.last) or self.last[i] != line]
        self.last = lines
        if out:
            self.write("\x1b[?2026h" + "".join(out) + "\x1b[?2026l")

    def read(self, timeout):
        if not select.select([self.fd], [], [], timeout)[0]:
            return []
        data = self._more()
        # Esc alone and the start of an arrow key look the same: wait a moment for the rest.
        while UNFINISHED.search(data) and select.select([self.fd], [], [], 0.03)[0]:
            data += self._more()
        while data.rfind("\x1b[200~") > data.rfind("\x1b[201~") and select.select(
                [self.fd], [], [], 1)[0]:
            data += self._more()
        return parse_input(data)

    def _more(self):
        data = os.read(self.fd, 4096)
        if not data:
            raise EOFError
        return self.decoder.decode(data)
