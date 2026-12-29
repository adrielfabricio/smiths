"""Drives the real panel inside tmux, with a stand-in for Claude Code."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
pytestmark = pytest.mark.skipif(not shutil.which("tmux"), reason="tmux is not installed")


def outer(*args):
    return subprocess.run(["tmux", "-L", "smiths-test", *args], capture_output=True, text=True)


def wait_for(text, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        shown = outer("capture-pane", "-p", "-t", "t").stdout
        if text in shown:
            return shown
        time.sleep(0.2)
    raise AssertionError(f"never saw {text!r} in:\n{shown}")


def press(*keys):
    outer("send-keys", "-t", "t", *keys)


@pytest.fixture
def panel(tmp_path):
    is_open = subprocess.run(["tmux", "-L", "smiths", "has-session"], capture_output=True)
    if is_open.returncode == 0:
        pytest.skip("smiths is open on this machine")
    work = tmp_path / "project"
    work.mkdir()
    settings = tmp_path / "config" / "smiths" / "config.json"
    settings.parent.mkdir(parents=True)
    fake = f"{sys.executable} {ROOT / 'tests' / 'fake_claude.py'}"
    settings.write_text(json.dumps({"motion": "off", "accounts": [
        {"name": "Work", "command": fake}, {"name": "Personal", "command": fake}]}))
    env = ["env", "-u", "DISABLE_COMPACT", "-u", "DISABLE_AUTO_COMPACT",
           "-u", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", f"HOME={tmp_path}",
           f"XDG_CONFIG_HOME={tmp_path / 'config'}", "SHELL=/bin/bash",
           f"XDG_STATE_HOME={tmp_path / 'state'}", "TERM=xterm-256color", "LANG=C.UTF-8",
           f"PATH={os.environ['PATH']}"]
    outer("-f", "/dev/null", "new-session", "-d", "-s", "t", "-x", "110", "-y", "30",
          "-c", str(work), *env, sys.executable, str(ROOT / "bin" / "smiths"))
    yield tmp_path
    outer("kill-server")
    subprocess.run(["tmux", "-L", "smiths", "kill-server"], capture_output=True)


def test_from_new_agent_to_quit(panel):
    wait_for("n new   s settings")     # the sidebar is up, and reads keys
    for steps in ([], ["1"]):           # esc leaves the form from a list and from a text field
        press("n")
        wait_for("Account")
        for key in steps:
            press(key)
            wait_for("Folder")
        press("Escape")
        end = time.time() + 5
        while "Account" in outer("capture-pane", "-p", "-t", "t").stdout and time.time() < end:
            time.sleep(0.1)
        assert "Account" not in outer("capture-pane", "-p", "-t", "t").stdout
    press("n")
    wait_for("Account")
    press("1")
    wait_for("Folder")
    press("Enter")
    wait_for("Name")
    press("api", "Enter")
    wait_for("Flags")
    press("chrome", "Enter")
    wait_for("Flags start with -")
    press("C-u")
    press("-l", "--", "--chrome --model 'big one'")
    press("Enter")
    wait_for("First task")
    press("go", "Enter")
    wait_for("needs you")
    assert "Bash make it so" in wait_for("1 waiting")
    assert agents_running(panel)
    assert "--chrome --model big one --settings" in processes()
    press("y", "Enter")                 # answer the agent, which has the focus
    wait_for("ready")
    assert "5h 24%" in wait_for("124k/367k")
    press("C-p")
    time.sleep(0.5)
    press("q")
    wait_for("Quit?")
    press("y")
    end = time.time() + 10
    while time.time() < end and agents_running(panel):
        time.sleep(0.2)
    assert not agents_running(panel)


def processes():
    return subprocess.run(["ps", "-axww", "-o", "args"], capture_output=True, text=True).stdout


def agents_running(folder):
    return f"--settings {folder}" in processes()


def test_settings_apply_at_once(panel):
    settings = panel / "config" / "smiths" / "config.json"
    wait_for("n new   s settings")     # the sidebar is up, and reads keys
    press("s")
    assert "■ on" in wait_for("Other tabs")
    press("Space")
    wait_for("□ off")
    assert json.loads(settings.read_text())["other_tabs"] is False
    for _ in range(5):
        press("Down")
    press("Right")
    wait_for("‹ bridge ›")
    press("Escape")
    time.sleep(1)
    press("?")
    wait_for("theme bridge")            # the panel picked it up without a restart
    assert json.loads(settings.read_text())["accounts"][0]["name"] == "Work"


def test_moving_between_agents_with_the_keyboard(panel):
    wait_for("n new   s settings")     # the sidebar is up, and reads keys
    for name in ("alpha", "bravo"):
        press("n")
        wait_for("Account")
        press("1")
        wait_for("Folder")
        press("Enter")
        wait_for("Name")
        press(name, "Enter")
        wait_for("Flags")
        press("Enter")
        wait_for("First task")
        press("Enter")
        wait_for(f"▎○ {1 if name == 'alpha' else 2} {name}")
        wait_for("ctrl-p sidebar")      # the keyboard is in the agent now
        if name == "alpha":
            press("C-p")
            wait_for("n new")
    press("C-n")
    wait_for("▎○ 1 alpha")
    press("C-p")
    wait_for("n new")
    press("Down")                       # shows it, and the keyboard stays in the sidebar
    wait_for("▎○ 2 bravo")
    assert "n new" in outer("capture-pane", "-p", "-t", "t").stdout
    press("1")
    wait_for("▎○ 1 alpha")
    wait_for("ctrl-p sidebar")
