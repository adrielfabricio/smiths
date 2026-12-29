"""Called by Claude Code as its status line. Records how full a conversation is.

Claude Code gives these numbers only to a status line, and smiths has to take that place
to read them. So your own status line, when you have one, runs right after and shows as usual.

Runs as a plain script, like hook.py: it imports little and never fails in a way you would see.
"""
import json
import os
import sys
import tempfile
import time

SUMMARY = 20_000        # Claude Code keeps this much of the window for the summary…
MARGIN = 13_000         # …and compacts this much before what is left
USUAL = 400_000         # the usual window of the models that could hold 1M


def window(tokens, percent, size):
    """The auto-compact window, worked out from a percentage that comes rounded."""
    if percent < 1:                              # too early to tell
        return min(USUAL, size)
    low, high = tokens * 100 / (percent + 0.5), tokens * 100 / (percent - 0.5)
    for known in (USUAL, size):
        if known <= size and low <= known <= high:
            return known
    middle = min(tokens * 100 / percent, size)
    for step in (100_000, 50_000, 10_000):
        near = round(middle / step) * step
        if low <= near <= high:
            return near
    return round(middle)


def compacts_at(tokens, percent, size, env):
    """How many tokens a conversation can hold before Claude compacts it."""
    if any(env.get(name, "").lower() in ("1", "true", "yes", "on")
           for name in ("DISABLE_COMPACT", "DISABLE_AUTO_COMPACT")):
        return size
    if percent is None:                          # Claude has not said yet, so assume the usual
        room = (size if tokens > USUAL else min(USUAL, size)) - SUMMARY
    else:
        room = window(tokens, percent, size) - SUMMARY
    limit = room - MARGIN
    try:
        limit = min(limit, room * float(env["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"]) / 100)
    except (KeyError, ValueError):
        pass
    return max(1, round(limit))


def measure(data, env, now, before=None):
    """What the sidebar needs, from what Claude Code sends to a status line.

    before is the last result for the same agent. Until the first reply, a resumed conversation
    comes with a percentage of the whole context window, which says nothing about compaction. And
    right after a compaction there are no numbers at all, but the saved conversation has them.
    """
    context = data.get("context_window") or {}
    out = {"at": now, "tokens": 0, "limit": None, "plan": {}}
    tokens, percent = context.get("total_input_tokens"), context.get("used_percentage")
    if not tokens or percent is None:
        tokens, percent = from_transcript(data.get("transcript_path")) or 0, None
    out["start"] = before["start"] if before and "start" in before else tokens
    if tokens == out["start"]:
        percent = None
    if tokens and context.get("context_window_size"):
        out["tokens"] = tokens
        out["limit"] = compacts_at(tokens, percent, context["context_window_size"], env)
    for key, name in (("five_hour", "5h"), ("seven_day", "7d")):
        used = (data.get("rate_limits") or {}).get(key) or {}
        if used.get("used_percentage") is not None:
            out["plan"][name] = [used["used_percentage"], used.get("resets_at")]
    return out


def own_status_line(config_dir, project):
    """The status line from the user's settings, which ours takes the place of."""
    user = config_dir or os.path.join(os.path.expanduser("~"), ".claude")
    for path in (os.path.join(project, ".claude", "settings.local.json"),
                 os.path.join(project, ".claude", "settings.json"),
                 os.path.join(user, "settings.json")):
        try:
            with open(path, encoding="utf-8") as f:
                line = json.load(f).get("statusLine")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(line, dict) and line.get("command"):
            return line
    return None


_seen = {}


def from_transcript(path):
    """Tokens in a conversation we only have the file of. None when it does not say."""
    try:
        info = os.stat(path)
        stamp = (info.st_mtime_ns, info.st_size)
        if _seen.get(path, (None,))[0] == stamp:
            return _seen[path][1]
        with open(path, "rb") as f:
            f.seek(max(0, info.st_size - 1_000_000))
            lines = f.read().splitlines()
    except (OSError, TypeError):
        return None
    tokens = None
    for line in reversed(lines):
        if b'"compact_boundary"' not in line and b'"usage"' not in line:
            continue
        try:
            entry = json.loads(line)
            if entry.get("subtype") == "compact_boundary":
                tokens = (entry.get("compactMetadata") or {}).get("postTokens")
                break
            usage = entry["message"]["usage"]
            total = sum(usage.get(k) or 0 for k in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if total and entry.get("type") == "assistant" and not entry.get("isSidechain"):
            tokens = total
            break
    _seen[path] = (stamp, tokens)
    return tokens


def main():
    raw = sys.stdin.buffer.read()
    data = json.loads(raw)
    try:
        path = os.path.join(os.environ["SMITHS_DIR"], "agents",
                            f"{os.environ['SMITHS_ID']}.meter.json")
        try:
            with open(path, encoding="utf-8") as f:
                before = json.load(f)
        except (OSError, ValueError):
            before = None
        tmp = f"{path}.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(measure(data, os.environ, time.time(), before), f)
        os.replace(tmp, path)
    except Exception:            # the user's own line must show whatever happens here
        pass
    project = (data.get("workspace") or {}).get("project_dir") or data.get("cwd") or "."
    line = own_status_line(os.environ.get("CLAUDE_CONFIG_DIR"), project)
    if line:
        # Become that command, so Claude Code can stop it like it would without us.
        again = tempfile.TemporaryFile()
        again.write(raw)
        again.seek(0)
        os.dup2(again.fileno(), 0)
        os.execv("/bin/sh", ["sh", "-c", line["command"]])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
