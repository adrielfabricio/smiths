"""Paths, settings and small file helpers."""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

APP = "smiths"
TAGLINE = "one operator, many agents"

HOME = Path.home()
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / APP
CONFIG_FILE = CONFIG_DIR / "config.json"
USER_THEMES = CONFIG_DIR / "themes"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local" / "state") / APP
LAST_SESSION = STATE_DIR / "last-session.json"
RECENT_FOLDERS = STATE_DIR / "recent-folders.json"
RUN_DIR = STATE_DIR / "run"

DEFAULTS = {
    "accounts": [],
    "theme": "rain",
    "motion": "full",        # full | reduced | off
    "notifications": True,
    "sound": True,
    "other_tabs": True,      # also list Claude sessions open in other terminal tabs
    "metrics": True,         # tokens until compaction, and plan limits
    "toggle_key": "C-p",
    "next_key": "C-n",
    "sidebar_width": 34,
}


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """Write atomically, so a reader never sees half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load():
    """Return the settings, or None when the file does not exist yet."""
    if not CONFIG_FILE.exists():
        return None
    data = read_json(CONFIG_FILE)
    if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
        sys.exit(f"{CONFIG_FILE} is not valid. Fix it, or delete it and run '{APP} setup'.")
    cfg = {**DEFAULTS, **data}
    names = [a.get("name") for a in cfg["accounts"]]
    if not all(a.get("name") and a.get("command") for a in cfg["accounts"]):
        sys.exit(f"Every account in {CONFIG_FILE} needs a 'name' and a 'command'.")
    if len(set(names)) != len(names):
        sys.exit(f"Two accounts in {CONFIG_FILE} have the same name.")
    return cfg


def update(**changes):
    data = read_json(CONFIG_FILE, {}) or {}
    data.update(changes)
    write_json(CONFIG_FILE, data)


def user_shell():
    return os.environ.get("SHELL") or "/bin/sh"


def short_path(path):
    s = str(path)
    if s == str(HOME):
        return "~"
    return "~" + s[len(str(HOME)):] if s.startswith(f"{HOME}/") else s


def is_inside(folder, root):
    root = os.path.realpath(os.path.expanduser(root))
    folder = os.path.realpath(folder)
    return folder == root or folder.startswith(root.rstrip("/") + "/")


def slug(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:40] or "agent"


def self_command():
    """Start this package again with the same Python, installed or straight from a clone.

    Isolated (-I), or Python would also import from the folder smiths was opened in.
    """
    root = str(Path(__file__).resolve().parent.parent)
    boot = f"import sys; sys.path.insert(0, {root!r}); from {APP}.cli import main; sys.exit(main())"
    return [sys.executable, "-I", "-c", boot]
