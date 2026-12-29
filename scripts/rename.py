#!/usr/bin/env python3
"""Rename the whole project: package, command, settings folder, docs and logo.

    python3 scripts/rename.py NEW_NAME
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".git", "__pycache__", ".venv", "dist", "assets"}


def current_name():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^name = "([^"]+)"', text, re.M)[1]


def main():
    if len(sys.argv) != 2 or not re.match(r"^[a-z]+$", sys.argv[1]):
        sys.exit("Usage: python3 scripts/rename.py NEW_NAME   (lowercase letters only)")
    old, new = current_name(), sys.argv[1]
    if old == new:
        sys.exit(f"The project is already called {new}.")
    if (ROOT / "src" / new).exists():
        sys.exit(f"src/{new} already exists.")
    word = re.compile(rf"(?<![A-Za-z]){old}(?![a-z])|(?<![A-Za-z]){old.upper()}(?![A-Z])")
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or SKIP & set(path.relative_to(ROOT).parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        changed = word.sub(lambda m: new.upper() if m[0].isupper() else new, text)
        if changed != text:
            path.write_text(changed, encoding="utf-8")
    (ROOT / "src" / old).rename(ROOT / "src" / new)
    if (ROOT / "bin" / old).exists():
        (ROOT / "bin" / old).rename(ROOT / "bin" / new)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_assets.py")], check=True)
    print(f"Renamed {old} to {new}. Now rename this folder too, and run ./install.sh again.")


if __name__ == "__main__":
    main()
