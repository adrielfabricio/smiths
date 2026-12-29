"""Desktop notifications for macOS and Linux."""
import os
import shutil
import subprocess
import sys


def command(title, text, sound=True):
    # terminal-notifier reads some leading characters as syntax.
    text = text.lstrip("-[({<\"' ") or "Needs you"
    if sys.platform == "darwin":
        notifier = shutil.which("terminal-notifier") or next(
            (p for p in ("/opt/homebrew/bin/terminal-notifier",
                         "/usr/local/bin/terminal-notifier") if os.path.exists(p)), None)
        if notifier:
            cmd = [notifier, "-title", title, "-message", text, "-group", f"smiths-{title}"]
            if sound:
                cmd += ["-sound", "default"]
            if os.environ.get("__CFBundleIdentifier"):
                cmd += ["-activate", os.environ["__CFBundleIdentifier"]]
            return cmd
        script = "display notification (item 2 of argv) with title (item 1 of argv)"
        if sound:
            script += ' sound name "Ping"'
        return ["osascript", "-e", "on run argv", "-e", script, "-e", "end run", title, text]
    if shutil.which("notify-send"):
        return ["notify-send", "--", title, text]
    return None


def send(title, text, sound=True):
    cmd = command(title, text, sound)
    if cmd:
        try:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
