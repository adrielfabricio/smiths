"""Called by Claude Code on every event. Records what an agent is doing.

Runs as a plain script and imports little on purpose: Claude waits for it.
It must never print, and never fail in a way Claude could notice.
"""
import json
import os
import sys
import time

EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure",
          "PermissionRequest", "PreCompact", "PostCompact", "Stop", "StopFailure", "Interrupt"]
QUESTIONS = {"AskUserQuestion": "Has a question for you", "ExitPlanMode": "Plan ready to review"}


def describe(event):
    """One short line for a tool call, such as 'Edit cart.ts'."""
    name = str(event.get("tool_name") or "tool")
    if name in QUESTIONS:
        return QUESTIONS[name]
    args = event.get("tool_input")
    args = args if isinstance(args, dict) else {}
    target = args.get("command") or args.get("url") or args.get("pattern") or ""
    if args.get("file_path"):
        target = os.path.basename(str(args["file_path"]))
    if name.startswith("mcp__"):
        name = name.split("__")[-1]
    return f"{name} {' '.join(str(target).split())}".strip()[:100]


def advance(state, event, now):
    """Return the next state after an event."""
    kind, before = event.get("hook_event_name"), state.get("status")
    state = dict(state)
    status, detail = before, state.get("detail", "")
    call = json.dumps([event.get("tool_name"), event.get("tool_input")], sort_keys=True)

    if kind == "SessionStart":
        status, detail = ("working" if event.get("source") == "compact" else "ready"), ""
        state["cwd"] = event.get("cwd")
    elif kind == "UserPromptSubmit":
        status, detail = "working", ""
        state["used"] = True
    elif kind == "PermissionRequest" or (
            kind == "PreToolUse" and event.get("tool_name") in QUESTIONS):
        status, detail = "waiting", describe(event)
        state["pending"] = call
    elif kind in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
        # Tools can run in parallel: only the one that asked ends the wait.
        if before != "waiting" or (kind != "PreToolUse" and state.get("pending") == call):
            status, detail = "working", describe(event)
    elif kind == "PreCompact":
        status, detail = "working", "Compacting"
    elif kind == "PostCompact":                 # after /compact it is your turn again
        status, detail = ("ready" if event.get("trigger") == "manual" else "working"), ""
    elif kind == "Stop":
        status, detail = "done", ""
    elif kind == "StopFailure":
        status, detail = "error", ""
    elif kind == "Interrupt":
        status, detail = "ready", ""

    if status != before or kind in ("Stop", "PermissionRequest"):
        state["since"] = now
    state.update(status=status, detail=detail, event=now,
                 session=event.get("session_id") or state.get("session"),
                 transcript=event.get("transcript_path") or state.get("transcript"))
    return state


def main():
    folder, ident = os.environ.get("SMITHS_DIR"), os.environ.get("SMITHS_ID")
    if not folder or not ident:
        return
    event = json.load(sys.stdin)
    path = os.path.join(folder, "agents", f"{ident}.json")
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    state = advance(state, event, time.time())
    state["config_dir"] = os.environ.get("CLAUDE_CONFIG_DIR", "")
    tmp = f"{path}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
