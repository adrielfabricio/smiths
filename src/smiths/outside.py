"""Claude sessions that are open in other terminal tabs.

Claude Code lists its own live sessions, so we only have to ask. We can show
their status, but not their screen: that belongs to the other tab. To work on
one here, it is closed there and its conversation is resumed in the panel.
"""
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import accounts, meter
from .config import HOME
from .tmux import tmux

STATUS = {"idle": "ready", "busy": "working", "waiting": "waiting"}


def list_sessions(folder):
    """Live sessions of one configuration folder ('' is the default), or None on failure."""
    claude = shutil.which("claude")
    if not claude:
        return None
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
    if folder:
        env["CLAUDE_CONFIG_DIR"] = folder
    try:
        out = subprocess.run([claude, "agents", "--json"], env=env, text=True, timeout=15,
                             capture_output=True, stdin=subprocess.DEVNULL).stdout
        data = json.loads(out)
        return [s for s in data if isinstance(s, dict)] if isinstance(data, list) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def terminals(pids):
    """Map each process to its terminal device. Processes without one are left out."""
    if not pids:
        return {}
    try:
        out = subprocess.run(["ps", "-o", "pid=,tty=", "-p", ",".join(map(str, pids))],
                             text=True, capture_output=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    pairs = [line.split() for line in out.splitlines()]
    return {int(p[0]): f"/dev/{p[1]}" for p in pairs if len(p) == 2 and p[1].strip("?-")}


def last_typed(tty):
    """When someone last typed in a terminal, the way 'w' works it out."""
    try:
        return os.stat(tty).st_atime
    except OSError:
        return 0


def transcript(folder, session):
    """The saved conversation, which exists only after the first message."""
    root = Path(folder or HOME / ".claude") / "projects"
    return next((str(p) for p in root.glob(f"*/{session}.jsonl")), None)


class Session:
    """One session in another tab. Has what the sidebar needs from an agent."""

    outside, pane, dead = True, None, False
    tokens = None

    def __init__(self, account, folder, data, tty):
        self.account, self.config_dir, self.tty = account, folder, tty
        self.session, self.ident = data["sessionId"], f"tab-{data['sessionId']}"
        self.state, self.alerted, self.finished = {"since": None}, None, False
        self.update(data, None)

    def update(self, data, now):
        status = STATUS.get(data.get("status"), "ready")
        if now and status != self.state.get("status"):
            self.finished = status == "ready" and self.state.get("status") == "working"
            self.state["since"] = now
        self.pid, self.name = data["pid"], data.get("name") or os.path.basename(data["cwd"])
        self.folder = self.cwd = data["cwd"]
        self.state.update(status=status, detail=data.get("waitingFor") or "")

    @property
    def status(self):
        return "done" if self.finished else self.state["status"]


class Watcher:
    """Polls every account in the background."""

    def __init__(self, configured, every=3):
        self.every, self.sessions, self.failures = every, {}, 0
        self.configured, self.stopped, self.measure = configured, False, False
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        folders = self._folders()
        while folders and not self.stopped:
            for folder, account in folders.items():
                self.refresh(folder, account)
            time.sleep(self.every)

    def _folders(self):
        """Which folder belongs to which account. Settings from an older setup may not say."""
        scan, out = None, {}
        for account in self.configured:
            folder = account.get("config_dir", False)
            if folder is False:
                scan = accounts.candidates(accounts.scan_shell()) if scan is None else scan
                command = account["command"]
                folder = scan.get(command, accounts.folder_in(command))
            if folder is not None:
                out.setdefault(folder, account["name"])
        return out

    def refresh(self, folder, account):
        found = list_sessions(folder)
        if found is None:
            return
        found = [s for s in found if s.get("kind") == "interactive" and s.get("pid")
                 and s.get("sessionId") and s.get("cwd")]
        ttys = terminals([s["pid"] for s in found])
        ours = set((tmux("list-panes", "-a", "-F", "#{pane_tty}") or "").split())
        now, live = time.time(), dict(self.sessions)
        keep = set()
        for data in found:
            tty = ttys.get(data["pid"])
            if not tty or tty in ours:
                continue
            ident = data["sessionId"]
            keep.add(ident)
            if ident in live:
                live[ident].update(data, now)
            else:
                live[ident] = Session(account, folder, data, tty)
        if self.measure:
            for ident in keep:
                live[ident].tokens = meter.from_transcript(transcript(folder, ident))
        self.sessions = {k: s for k, s in live.items() if k in keep or s.config_dir != folder}


def take_over(session, wait=6):
    """Close a session in its own tab. Returns None when it worked, or what went wrong."""
    # Ask again first: the process may have ended, and its number may be someone else's now.
    current = next((s for s in list_sessions(session.config_dir) or []
                    if s.get("sessionId") == session.session), None)
    if not current or current.get("pid") != session.pid:
        return "It is no longer open there"
    if not transcript(session.config_dir, session.session):
        return "It has no messages yet"
    try:
        os.kill(session.pid, signal.SIGTERM)
        end = time.time() + wait
        while time.time() < end:
            os.kill(session.pid, 0)
            time.sleep(0.1)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    return "It did not close. Try in its tab"
