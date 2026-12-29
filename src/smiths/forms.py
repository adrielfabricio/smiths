"""Small forms: new agent, rename, first-run setup."""
import os
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import accounts, config, theme
from .ansi import clean, clip, paint, width
from .term import Line, Screen


class Prompter:
    def __init__(self, th):
        self.c, self.icons = th["colors"], th["icons"]

    def step(self, title, note=""):
        print(f"  {paint('◇', self.c['accent'])} {paint(clean(title), bold=True)}"
              + (f"  {paint(clean(note), self.c['muted'])}" if note else ""))

    def text(self, title, note="", default="", hint=None, complete=None, check=None):
        """Ask for a line of text. Esc cancels.

        hint(text) gives a (line, colour) to show below, complete(text) is used by tab, and
        check(text) returns what is wrong with an answer, or nothing.
        """
        self.step(title, note)
        line, problem = Line(), ""
        with Screen(alternate=False) as screen:
            screen.write("\x1b[?25h\x1b[?2004h")
            try:
                while True:
                    room = max(8, screen.dimensions()[0] - 7)
                    below, color = (problem, "error") if problem else (
                        hint(line.text) if hint else ("", "muted"))
                    start = 0
                    while width(line.text[start:line.at]) > room:
                        start += 1
                    shown = clip(clean(line.text[start:]), room + 1)
                    column = 4 + width(line.text[start:line.at])
                    below = paint(clip(clean(below), room), self.c[color])
                    screen.write(f"\r\x1b[J  │ {shown}\r\n    {below}"
                                 f"\x1b[A\r\x1b[{column}C")
                    for key in screen.read(None):
                        problem = ""
                        if key in ("ctrl-c", "esc"):
                            raise KeyboardInterrupt
                        if key == "tab":
                            if complete:
                                line = Line(complete(line.text))
                        elif key == "enter":
                            answer = line.text.strip() or default
                            problem = check(answer) if check else ""
                            if not problem:
                                screen.write(f"\r\x1b[J  │ {clip(clean(line.text), room)}\r\n")
                                return answer
                        else:
                            line.key(key)
            finally:
                screen.write("\x1b[?2004l\x1b[J")

    def info(self, text, color="muted"):
        print(f"  {paint('│', self.c['border'])} {paint(clean(text), self.c[color])}")

    def choose(self, title, options, start=0):
        """Pick one of (label, note) with the arrows, a number, or enter."""
        self.step(title)
        options = [(clean(label), clean(note)) for label, note in options]
        at = start
        with Screen(alternate=False) as screen:
            while True:
                for i, (label, note) in enumerate(options):
                    dot = paint("●", self.c["accent"]) if i == at else paint("○", self.c["muted"])
                    screen.write(f"\r\x1b[K  │ {dot} {paint(label, bold=i == at)}"
                                 f"  {paint(note, self.c['muted'])}\r\n")
                picked = False
                for key in screen.read(None):
                    if key in ("ctrl-c", "esc"):
                        raise KeyboardInterrupt
                    if key in ("up", "k"):
                        at = (at - 1) % len(options)
                    elif key in ("down", "j", "tab"):
                        at = (at + 1) % len(options)
                    elif key == "enter":
                        picked = True
                    elif isinstance(key, str) and key.isdigit() and 0 < int(key) <= len(options):
                        at, picked = int(key) - 1, True
                    if picked:
                        break
                screen.write(f"\x1b[{len(options)}A")
                if picked:       # fold the list into the answer
                    screen.write(f"\r\x1b[J  │ {options[at][0]}\r\n")
                    return at

    def pick(self, title, options, on):
        """Tick any number of (label, note). Returns the ticked positions, at least one."""
        self.step(title, "space to tick, enter to confirm")
        options = [(clean(label), clean(note)) for label, note in options]
        at, on = 0, list(on)
        with Screen(alternate=False) as screen:
            room = screen.dimensions()[0] - 6
            while True:
                for i, (label, note) in enumerate(options):
                    box = paint("■", self.c["accent"]) if on[i] else paint("□", self.c["muted"])
                    arrow = paint("❯", self.c["accent"]) if i == at else " "
                    note = clip(note, room - width(label) - 4)
                    screen.write(f"\r\x1b[K  │{arrow}{box} {paint(label, bold=i == at)}"
                                 f"  {paint(note, self.c['muted'])}\r\n")
                done = False
                for key in screen.read(None):
                    if key in ("ctrl-c", "esc"):
                        raise KeyboardInterrupt
                    if key in ("up", "k"):
                        at = (at - 1) % len(options)
                    elif key in ("down", "j", "tab"):
                        at = (at + 1) % len(options)
                    elif key == " ":
                        on[at] = not on[at]
                    elif isinstance(key, str) and key.isdigit() and 0 < int(key) <= len(options):
                        at = int(key) - 1
                        on[at] = not on[at]
                    elif key == "enter" and any(on):
                        done = True
                        break
                screen.write(f"\x1b[{len(options)}A")
                if done:
                    picked = [i for i, ticked in enumerate(on) if ticked]
                    names = ", ".join(options[i][0] for i in picked)
                    screen.write(f"\r\x1b[J  │ {names}\r\n")
                    return picked

    def yes(self, title, default):
        return self.choose(title, [("Yes", ""), ("No", "")], 0 if default else 1) == 0


def subfolders(parent, start):
    """Folders in parent whose name begins with start, whatever the case."""
    try:
        return sorted((d for d in os.listdir(parent or ".")
                       if d.lower().startswith(start.lower())
                       and os.path.isdir(os.path.join(parent, d))
                       and (start.startswith(".") or not d.startswith("."))), key=str.lower)
    except OSError:
        return []


def folder_hint(text):
    """What tab could complete, or which part of the path is wrong."""
    if not text or text == "~":
        return "", "muted"
    parent, start = os.path.split(os.path.expanduser(text))
    names = subfolders(parent, start)
    if names:
        return "  ".join(names), "muted"
    if os.path.isdir(parent or "."):
        return (f"No folder here starts with '{start}'", "error") if start else ("", "muted")
    while not os.path.isdir(os.path.dirname(parent)):
        parent = os.path.dirname(parent)
    return (f"{config.short_path(os.path.dirname(parent))} has no folder "
            f"'{os.path.basename(parent)}'", "error")


def complete_folder(text):
    parent, start = os.path.split(os.path.expanduser(text))
    names = subfolders(parent, start)
    if not names or text == "~":
        return "~/" if text == "~" else text
    common = os.path.commonprefix([n.lower() for n in names])
    done = names[0] + "/" if len(names) == 1 else names[0][:len(common)]
    return text[:len(text) - len(start)] + done if start else text + done


def real_folder(text):
    return os.path.realpath(os.path.expanduser(text))


def owner_of(folder, accounts):
    """The account that claims this folder in the settings, if any."""
    return next((a for a in accounts for f in a.get("folders") or []
                 if config.is_inside(folder, f)), None)


def unique(name, taken):
    n, out = 2, name
    while out in taken:
        out, n = f"{name}-{n}", n + 1
    return out


OURS = {"--settings", "--name", "-n", "--worktree", "-w", "--resume", "-r", "--continue", "-c",
        "--print", "-p", "--"}


def flags_problem(text):
    """What is wrong with extra flags for Claude Code, or nothing."""
    try:
        words = shlex.split(text)
    except ValueError:
        return "A quote is not closed"
    if words and not words[0].startswith("-"):
        return "Flags start with -, like --chrome"
    taken = next((w for w in words if w.split("=")[0] in OURS), None)
    return f"{taken} does not work here" if taken else ""


def new_agent():
    cfg, run_dir = config.load(), Path(os.environ["SMITHS_DIR"])
    ask, mine = Prompter(theme.load(cfg["theme"])), cfg["accounts"]
    recent = config.read_json(config.RECENT_FOLDERS, {}) or {}
    others = config.read_json(run_dir / "open.json", []) or []
    print()
    pick = 0
    if len(mine) > 1:
        start = next((i for i, a in enumerate(mine) if a["name"] == recent.get("_last")), 0)
        pick = ask.choose("Account", [(a["name"], a["command"]) for a in mine], start)
    account = mine[pick]

    default = recent.get(account["name"]) or os.environ.get("SMITHS_CWD") or str(config.HOME)
    folder = real_folder(ask.text(
        "Folder", f"{config.short_path(default)}  (tab completes)", default,
        hint=folder_hint, complete=complete_folder,
        check=lambda f: "" if os.path.isdir(real_folder(f)) else folder_hint(f)[0]
        or "That folder does not exist"))

    owner = owner_of(folder, mine)
    if owner and owner["name"] != account["name"]:
        ask.info(f"This folder belongs to {owner['name']}, and you picked {account['name']}.",
                 "waiting")
        if not ask.yes("Open it anyway?", False):
            return

    name = unique(os.path.basename(folder) or "agent", {o["name"] for o in others})
    name = ask.text("Name", name, name)
    worktree = None
    if subprocess.run(["git", "-C", folder, "rev-parse", "--git-dir"],
                      capture_output=True).returncode == 0:
        shared = any(o["folder"] == folder for o in others)
        if shared:
            ask.info("Another agent is already in this folder.", "waiting")
        if ask.yes("Work on a separate git worktree?", shared):
            worktree = f"{config.slug(name)}-{uuid.uuid4().hex[:4]}"
    flags = ask.text("Flags", "optional, like --chrome or --model sonnet", check=flags_problem)
    task = ask.text("First task", "enter to start empty")

    config.write_json(config.RECENT_FOLDERS,
                      {**recent, account["name"]: folder, "_last": account["name"]})
    config.write_json(run_dir / "requests" / f"{time.time()}.json",
                      {"account": account["name"], "folder": folder, "name": name,
                       "worktree": worktree, "flags": shlex.split(flags), "task": task})


def rename(ident, old):
    ask = Prompter(theme.load(config.load()["theme"]))
    print()
    name = ask.text("New name", old)
    if name:
        config.write_json(Path(os.environ["SMITHS_DIR"]) / "requests" / f"{time.time()}.json",
                          {"rename": ident, "name": name})


ON_OFF = [(True, "on"), (False, "off")]


def settings_rows():
    """(key, title, explanation, choices) for each setting."""
    return [
        ("other_tabs", "Other tabs", "List Claude sessions open in other terminal tabs", ON_OFF),
        ("metrics", "Metrics", "Tokens until Claude compacts, and plan limits", ON_OFF),
        ("notifications", "Notifications", "Tell me when an agent needs me or finishes", ON_OFF),
        ("sound", "Sound", "Play a sound with each notification", ON_OFF),
        ("motion", "Animations", "Reduced keeps only the spinners",
         [("full", "full"), ("reduced", "reduced"), ("off", "off")]),
        ("theme", "Theme", "Colours and icons",
         [(n, n) for n in [*theme.available(), "random"]]),
    ]


def settings():
    """Change settings from inside the panel. Each change is saved, and applies, at once."""
    rows, at = settings_rows(), 0
    with Screen() as screen:
        while True:
            cfg = config.load()
            th = theme.load(cfg["theme"])
            c, lines = th["colors"], [""]
            for i, (key, title, _, choices) in enumerate(rows):
                label = next((text for value, text in choices if value == cfg[key]), str(cfg[key]))
                if choices is ON_OFF:
                    shown = (paint("■", c["accent"]) if cfg[key] else paint("□", c["muted"])) + (
                        " " + paint(label, None if cfg[key] else c["muted"]))
                else:
                    shown = f"{paint('‹', c['muted'])} {label} {paint('›', c['muted'])}"
                arrow = paint(th["icons"]["prompt"], c["accent"]) if i == at else " "
                lines.append(f"  {arrow} {paint(f'{title:<16}', bold=i == at)}{shown}")
            lines += ["", f"    {paint(rows[at][2], c['muted'])}", "",
                      f"    {paint('↑↓ move   space change   esc close', c['muted'])}",
                      f"    {paint(f'Accounts: run {config.APP} setup', c['muted'])}"]
            screen.draw(lines)
            for key in screen.read(None):
                name, _, _, choices = rows[at]
                if key in ("esc", "ctrl-c", "q", "s"):
                    return
                if key in ("up", "k"):
                    at = (at - 1) % len(rows)
                elif key in ("down", "j", "tab"):
                    at = (at + 1) % len(rows)
                elif key in (" ", "enter", "right", "left"):
                    values = [value for value, _ in choices]
                    now = values.index(cfg[name]) if cfg[name] in values else -1
                    step = -1 if key == "left" else 1
                    config.update(**{name: values[(now + step) % len(values)]})
                    break


def setup(th):
    """Scan for accounts. One account needs no questions; with more, the user picks."""
    ask, c = Prompter(th), th["colors"]
    old = config.read_json(config.CONFIG_FILE, {}) or {}
    before = {a.get("command"): a for a in old.get("accounts") or []}
    print(f"\n  {paint('Looking for Claude accounts on this machine…', c['muted'])}\n")
    found = accounts.find()

    if not found:
        ask.info("Claude Code was not found.", "waiting")
        command = ask.text("Command that starts it", "claude", "claude")
        found = [{"command": command, "label": command, "note": "", "same_as": None,
                  "signed_in": False, "has_command": True, "folder": accounts.folder_in(command),
                  "name": accounts.suggest_name(command, {})}]
    chosen = found
    if len(found) > 1:
        options, on = [], []
        for a in found:
            same = f" · same account as {a['same_as']}" if a["same_as"] else ""
            options.append((a["label"], a["note"] + same))
            # Tick each signed-in account once. A folder with no command is often a leftover.
            useful = a["signed_in"] and a["has_command"] and not a["same_as"]
            on.append(a["command"] in before if before else useful)
        on = on if any(on) else [i == 0 for i in range(len(found))]
        picked = ask.pick(f"Found {len(found)} Claude setups. Which ones do you want here?",
                          options, on)
        chosen = [found[i] for i in picked]

    result = []
    for a in chosen:
        saved = before.get(a["command"], {})
        name = unique(saved.get("name") or a["name"], {r["name"] for r in result})
        if len(chosen) > 1:
            name = unique(ask.text(f"Name for {a['label']}", name, name),
                          {r["name"] for r in result})
        result.append({"name": name, "command": a["command"], "config_dir": a["folder"],
                       "folders": saved.get("folders", [])})
    config.write_json(config.CONFIG_FILE, {**config.DEFAULTS, **old, "accounts": result})
    if len(chosen) == 1:
        note = f"  {paint(chosen[0]['note'], c['muted'])}" if chosen[0]["note"] else ""
        print(f"  {paint('✓', c['done'])} Using {paint(chosen[0]['label'], bold=True)}{note}")
    print(f"  {paint('✓', c['done'])} Ready. Run '{config.APP} setup' any time to scan again.\n")


def main(args):
    try:
        {"new": new_agent, "rename": rename, "settings": settings}[args[0]](*args[1:])
    except (KeyboardInterrupt, EOFError):
        pass
    sys.stdout.flush()
