"""Finds the Claude accounts on this machine.

Commands are found by reading their definitions. They are never run: a command
that happens to be called 'claude-something' could do anything. The only program
we start is Claude Code itself, to ask who is signed in to each folder.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import HOME, short_path, user_shell

MARK = "smiths-scan"
SETS_FOLDER = re.compile(r"""CLAUDE_CONFIG_DIR(?:=|\s+)("[^"]*"|'[^']*'|[^\s;&|]+)""")
RUNS_CLAUDE = re.compile(r"(?:^|[\s/;&|(\"'])claude(?:$|[\s;&|)\"'])")
NAMED_CLAUDE = re.compile(r"^claude(?:$|[-_.])|[-_.]claude$")

# Each script prints: mark, then kind, name and definition, all ending in a NUL.
SCRIPTS = {
    "zsh": r"""
        printf '\0%s\0' smiths-scan
        for k in ${(k)aliases}; do printf 'alias\0%s\0%s\0' "$k" "${aliases[$k]}"; done
        for k in ${(k)functions}; do
          [[ $k == *claude* || ${functions[$k]} == *CLAUDE_CONFIG_DIR* ]] &&
            printf 'function\0%s\0%s\0' "$k" "${functions[$k]}"
        done
        for k in ${(k)commands}; do
          [[ $k == *claude* ]] && printf 'file\0%s\0%s\0' "$k" "${commands[$k]}"
        done""",
    "bash": r"""
        printf '\0%s\0' smiths-scan
        for k in $(compgen -a); do printf 'alias\0%s\0%s\0' "$k" "$(alias "$k")"; done
        for k in $(compgen -A function); do
          d=$(declare -f "$k")
          case "$k$d" in *claude*|*CLAUDE_CONFIG_DIR*) printf 'function\0%s\0%s\0' "$k" "$d";; esac
        done
        for k in $(compgen -c claude | sort -u) $(compgen -c | grep 'claude$' | sort -u); do
          f=$(type -P "$k") && printf 'file\0%s\0%s\0' "$k" "$f"
        done""",
    "fish": r"""
        printf '\0%s\0' smiths-scan
        for k in (functions -n | string split ', ' | string match '*claude*')
          printf 'function\0%s\0%s\0' $k (functions $k | string collect)
        end
        for d in $PATH; for f in $d/*claude*; test -x $f
          and printf 'file\0%s\0%s\0' (basename $f) $f; end; end""",
}


def scan_shell():
    """Every (kind, name, definition) in the user's shell that could be a Claude command."""
    shell = user_shell()
    script = SCRIPTS.get(os.path.basename(shell))
    out = ""
    if script:
        try:
            out = subprocess.run([shell, "-ic", script], capture_output=True, timeout=30,
                                 stdin=subprocess.DEVNULL, start_new_session=True,
                                 ).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError):
            pass
    return parse_scan(out)


def parse_scan(out):
    parts = out.split("\0")
    if MARK not in parts:
        return []
    parts = parts[parts.index(MARK) + 1:]
    return list(zip(parts[0::3], parts[1::3], parts[2::3]))


def small_script(path):
    """The text of a wrapper script, or nothing for a real program."""
    try:
        if os.path.getsize(path) < 20_000:
            text = Path(path).read_text(encoding="utf-8")
            return text if text.startswith("#!") else ""
    except (OSError, UnicodeDecodeError):
        pass
    return ""


def folder_in(definition):
    """The configuration folder a definition sets: a path, '' for none, None if unclear."""
    found = SETS_FOLDER.findall(definition)
    if not found:
        return ""
    value = found[-1]
    plain = value.startswith("'")
    value = value.strip("\"'")
    if not plain:
        value = os.path.expandvars(value)
    value = os.path.expanduser(value)
    return os.path.normpath(value) if value.startswith("/") and "$" not in value else None


def candidates(entries, home=HOME):
    """Turn a scan into {command: folder}. The folder is None when we cannot tell."""
    found = {}
    # The shell looks at aliases first, then functions, then files.
    for wanted in ("alias", "function", "file"):
        for kind, name, definition in entries:
            if kind != wanted or name in found or not re.match(r"^[A-Za-z0-9][\w.-]*$", name):
                continue
            text = small_script(definition) if kind == "file" else definition
            folder = folder_in(text)
            runs = bool(RUNS_CLAUDE.search(text))
            if name == "claude" or (folder != "" and runs):
                found[name] = folder
            elif NAMED_CLAUDE.search(name):
                # Named like Claude, with no folder in sight: a matching one may exist.
                rest = re.sub(r"^claude[-_.]|[-_.]claude$", "", name)
                guess = Path(home) / f".claude-{rest}"
                if guess.is_dir():
                    found[name] = str(guess)
                elif runs and kind != "file":
                    found[name] = ""
    return found


def unclaimed_folders(known, home=HOME):
    """Configuration folders in the home folder that no command points to."""
    return [str(p) for p in sorted(Path(home).glob(".claude?*"))
            if p.is_dir() and (p / ".claude.json").exists() and str(p) not in known]


def who_is(folder):
    """Ask Claude Code who is signed in to a folder ('' is the default one)."""
    if folder is None or (folder and not os.path.isdir(folder)):
        return {}
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "CLAUDECODE")}
    if folder:
        env["CLAUDE_CONFIG_DIR"] = folder
    claude = shutil.which("claude")
    cmd = [claude, "auth", "status"] if claude else [user_shell(), "-ic", "claude auth status"]
    try:
        out = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=30,
                             stdin=subprocess.DEVNULL, start_new_session=True).stdout
        info = json.loads(out[out.index("{"):out.rindex("}") + 1])
        return info if isinstance(info, dict) else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def suggest_name(command, info):
    rest = re.sub(r"^claude[-_.]?|[-_.]?claude$", "", command)
    if rest and re.match(r"^[\w.-]+$", rest):
        return re.sub(r"[-_.]+", " ", rest).title()
    plan = info.get("subscriptionType")
    return {"team": "Work", "enterprise": "Work", "pro": "Personal", "max": "Personal"}.get(
        plan, "Main")


def describe(info, folder):
    if not info.get("loggedIn"):
        return "account unknown" if folder is None else "not signed in"
    who = [info[k] for k in ("email", "orgName") if info.get(k)]
    # A personal organisation is just the email again.
    who = who[:1] if len(who) == 2 and who[0] in who[1] else who
    return " · ".join(who) or "signed in"


def find():
    """All accounts found, best first: one dict each."""
    commands = candidates(scan_shell())
    if not commands and shutil.which("claude"):
        commands = {"claude": ""}
    order = sorted(commands.items(), key=lambda c: (c[0] != "claude", c[0]))
    known = {f for _, f in order if f}
    extra = [(f"CLAUDE_CONFIG_DIR={shlex.quote(f)} claude", f) for f in unclaimed_folders(known)]
    folders = {f for _, f in order + extra}
    with ThreadPoolExecutor(max_workers=6) as pool:
        people = dict(zip(folders, pool.map(who_is, folders)))

    out, seen = [], {}
    for command, folder in order + extra:
        info = people[folder]
        signed_in = bool(info.get("loggedIn"))
        is_extra = (command, folder) in extra
        if is_extra and not signed_in:
            continue                            # an old or unused folder
        label = short_path(folder) if is_extra else command
        name = os.path.basename(folder).lstrip(".") if is_extra else command
        key = None
        if signed_in:
            key = (info["email"], info.get("orgId") or info.get("orgName")) if info.get(
                "email") else ("folder", folder)
        out.append({"command": command, "label": label, "folder": folder,
                    "signed_in": signed_in, "note": describe(info, folder),
                    "has_command": not is_extra,
                    "same_as": seen.get(key) if key else None, "name": suggest_name(name, info)})
        if key:
            seen.setdefault(key, label)
    return out
