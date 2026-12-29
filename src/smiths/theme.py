"""Themes are plain JSON files, in the spirit of Oh My Zsh.

Built-in themes live in this package. Your own go in ~/.config/smiths/themes/
and win over a built-in theme of the same name. A theme only has to list what
it changes: everything else comes from the default theme.
"""
import os
import random
import re
from pathlib import Path

from .config import USER_THEMES, read_json

BUILTIN = Path(__file__).parent / "themes"
DEFAULT = "rain"
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def available():
    """Theme names, the default one first."""
    names = {p.stem for d in (BUILTIN, USER_THEMES) if d.is_dir() for p in d.glob("*.json")}
    return sorted(names, key=lambda n: (n != DEFAULT, n))


def _valid(key, value):
    if key == "gradient":
        return isinstance(value, list) and value and all(
            isinstance(v, str) and HEX.match(v) for v in value)
    return value is None or (isinstance(value, str) and bool(HEX.match(value)))


def load(name):
    base = read_json(BUILTIN / f"{DEFAULT}.json")
    if name == "random":
        # Every part of the panel is its own process, and they must agree on the pick.
        name = random.Random(os.environ.get("SMITHS_SEED")).choice(available())
    data = None
    if re.match(r"^[\w.-]+$", str(name)):
        data = read_json(USER_THEMES / f"{name}.json") or read_json(BUILTIN / f"{name}.json")
    if not isinstance(data, dict):
        name, data = DEFAULT, {}
    colors = {**base["colors"], **{k: v for k, v in (data.get("colors") or {}).items()
                                   if _valid(k, v)}}
    icons = {**base["icons"], **{k: str(v)[:1] for k, v in (data.get("icons") or {}).items() if v}}
    spinner = data.get("spinner") or base["spinner"]
    return {"name": name, "description": data.get("description", ""), "colors": colors,
            "icons": icons, "spinner": [str(s)[:1] for s in spinner]}
