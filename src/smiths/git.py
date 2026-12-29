"""Branch and dirty state of a folder, read in the background."""
import os
import subprocess
import threading
import time


def parse(porcelain):
    lines = porcelain.splitlines()
    if not lines or not lines[0].startswith("## "):
        return None
    head = lines[0][3:]
    if head.startswith("No commits yet on "):
        branch = head[len("No commits yet on "):]
    elif head.startswith("HEAD (no branch)"):
        branch = "detached"
    else:
        branch = head.split("...")[0].split(" ")[0]
    if branch.startswith("worktree-"):       # the prefix Claude Code gives its own worktrees
        branch = branch[len("worktree-"):]
    return branch, len(lines) > 1


def read(folder):
    # The folder may not be trusted: do not run the fsmonitor it sets, here or in a submodule.
    try:
        r = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", folder, "status",
                            "--porcelain", "-b", "--ignore-submodules=dirty"],
                           text=True, capture_output=True, timeout=5, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    return parse(r.stdout) if r.returncode == 0 else None


class Watcher:
    """Keeps git state fresh without ever blocking the interface."""

    def __init__(self, every=4):
        self.every, self.info, self.folders = every, {}, set()
        threading.Thread(target=self._loop, daemon=True).start()

    def get(self, folder):
        self.folders.add(folder)
        return self.info.get(folder)

    def _loop(self):
        while True:
            for folder in list(self.folders):
                self.info[folder] = read(folder)
            time.sleep(self.every if self.info else 0.5)
