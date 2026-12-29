#!/usr/bin/env python3
"""Stands in for Claude Code: runs the hooks it is given, then waits for a line of input."""
import json
import subprocess
import sys

args = sys.argv[1:]
if args[:1] == ["agents"]:
    print("[]")
    sys.exit()
hooks = json.load(open(args[args.index("--settings") + 1]))["hooks"]


def fire(kind, **extra):
    event = {"hook_event_name": kind, "session_id": "fake", "cwd": ".", **extra}
    for group in hooks.get(kind, []):
        for hook in group["hooks"]:
            subprocess.run(hook["command"], shell=True, input=json.dumps(event), text=True)


def status_line(tokens, percent):
    line = json.load(open(args[args.index("--settings") + 1])).get("statusLine")
    if line:
        data = {"context_window": {"total_input_tokens": tokens, "used_percentage": percent,
                                   "context_window_size": 1000000},
                "rate_limits": {"five_hour": {"used_percentage": 23.5}}}
        subprocess.run(line["command"], shell=True, input=json.dumps(data), text=True)


fire("SessionStart", source="startup")
if "--" in args:
    tool = {"tool_name": "Bash", "tool_input": {"command": "make it so"}}
    fire("UserPromptSubmit")
    fire("PermissionRequest", **tool)
    input("allow? ")
    fire("PostToolUse", **tool)
    status_line(124000, 31)
    fire("Stop")
input("> ")
