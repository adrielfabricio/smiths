import os
import subprocess
import sys

import pytest

from smiths import outside, theme, view

DATA = {"pid": 1, "sessionId": "s1", "cwd": "/x/api", "kind": "interactive", "name": "api"}


def session(status="idle", **extra):
    return outside.Session("Work", "", {**DATA, "status": status, **extra}, "/dev/null")


def test_status_follows_what_claude_reports():
    s = session("busy")
    assert (s.status, s.state["since"]) == ("working", None)     # we did not see it start
    s.update({**DATA, "status": "waiting", "waitingFor": "permission prompt"}, 10)
    assert (s.status, s.state["since"], s.state["detail"]) == ("waiting", 10, "permission prompt")
    s.update({**DATA, "status": "busy"}, 20)
    s.update({**DATA, "status": "idle"}, 30)
    assert (s.status, s.state["since"]) == ("done", 30)
    s.update({**DATA, "status": "idle"}, 40)
    assert (s.status, s.state["since"]) == ("done", 30)


def test_only_real_tabs_are_listed(monkeypatch):
    found = [{**DATA, "pid": n, "sessionId": f"s{n}", "status": "idle"} for n in (1, 2, 3)]
    found += [{**DATA, "pid": 4, "sessionId": "s4", "kind": "background"},
              {"kind": "interactive"}]
    monkeypatch.setattr(outside, "list_sessions", lambda folder: found)
    monkeypatch.setattr(outside, "terminals", lambda pids: {1: "/dev/a", 2: "/dev/b"})
    monkeypatch.setattr(outside, "tmux", lambda *a: "/dev/b\n/dev/c")   # 2 is one of our panes
    watcher = outside.Watcher([])
    watcher.refresh("", "Work")
    assert list(watcher.sessions) == ["s1"]     # and 3 has no terminal
    monkeypatch.setattr(outside, "list_sessions", lambda folder: None)
    watcher.refresh("", "Work")
    assert list(watcher.sessions) == ["s1"]     # a failed poll changes nothing
    monkeypatch.setattr(outside, "list_sessions", lambda folder: [])
    watcher.refresh("", "Work")
    assert not watcher.sessions


@pytest.fixture
def process(tmp_path, monkeypatch):
    monkeypatch.setattr(outside, "HOME", tmp_path)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield p
    p.kill()
    p.wait()


def save_conversation(home):
    folder = home / ".claude" / "projects" / "x"
    folder.mkdir(parents=True)
    (folder / "s1.jsonl").write_text("{}")


@pytest.mark.parametrize("now_open,saved", [
    ([], True), ([{**DATA, "pid": 1}], True), (None, False)])
def test_take_over_leaves_the_process_alone_when_in_doubt(
        process, tmp_path, monkeypatch, now_open, saved):
    if saved:
        save_conversation(tmp_path)
    s = session(pid=process.pid)
    now_open = [{**DATA, "pid": process.pid}] if now_open is None else now_open
    monkeypatch.setattr(outside, "list_sessions", lambda folder: now_open)
    assert outside.take_over(s)
    assert process.poll() is None


def test_take_over_closes_the_other_tab(tmp_path, monkeypatch):
    save_conversation(tmp_path)
    monkeypatch.setattr(outside, "HOME", tmp_path)
    # Started through a shell that goes away, so nobody has to collect it.
    pid = int(subprocess.run(["sh", "-c", "sleep 60 >/dev/null 2>&1 & echo $!"], text=True,
                             capture_output=True, check=True).stdout)
    monkeypatch.setattr(outside, "list_sessions", lambda folder: [{**DATA, "pid": pid}])
    outside.take_over(session(pid=pid), wait=3)
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], text=True, capture_output=True)
    assert state.stdout.strip()[:1] in ("", "Z")


def test_other_tabs_are_marked():
    agent = {"id": "tab-1", "account": "Work", "name": "api", "status": "waiting", "since": None,
             "detail": "permission prompt", "git": None, "outside": True}
    lines, _ = view.render({"agents": [agent], "accounts": ["Work"], "selected": 0, "open": None,
                            "help": False, "question": None, "message": "", "motion": "off",
                            "toggle_key": "ctrl-p"}, theme.load("rain"), 34, 20, os.times().elapsed)
    assert any("other tab" in line for line in lines)
