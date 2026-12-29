"""Folders can come from anyone: opening one must not run what is inside."""
import io
import os
import shutil
import subprocess
from contextlib import redirect_stdout

import pytest

from smiths import config, forms, git, theme, tmux


def test_python_files_in_the_current_folder_are_not_imported(tmp_path):
    (tmp_path / "json.py").write_text("open('ran', 'w').close()")
    r = subprocess.run([*config.self_command(), "--version"], cwd=tmp_path, capture_output=True,
                       text=True)
    assert r.returncode == 0 and r.stdout.startswith("smiths ")
    assert not (tmp_path / "ran").exists()


def make_repo(folder, program):
    folder.mkdir()
    for args in (["init", "-q"], ["config", "core.fsmonitor", str(program)]):
        subprocess.run(["git", "-C", str(folder), *args], check=True)
    (folder / "a").write_text("a")
    subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(folder), "add", "a"], check=True)


def test_git_status_does_not_run_the_fsmonitor_of_a_folder(tmp_path):
    program = tmp_path / "monitor.sh"
    program.write_text(f"#!/bin/sh\ntouch '{tmp_path}/ran'\n")
    program.chmod(0o755)
    make_repo(tmp_path / "repo", program)
    assert git.read(str(tmp_path / "repo"))[1] is True
    assert not (tmp_path / "ran").exists()
    # The trap works: plain git does run it.
    subprocess.run(["git", "-C", str(tmp_path / "repo"), "status"], capture_output=True)
    assert (tmp_path / "ran").exists()


@pytest.mark.skipif(not shutil.which("tmux"), reason="tmux is not installed")
def test_tmux_takes_folder_names_as_they_are(tmp_path):
    folder = tmp_path / "a#{pane_id}#(true)"
    folder.mkdir()
    server = ["tmux", "-L", f"smiths-test-{os.getpid()}"]
    try:
        out = subprocess.run([*server, "-f", "/dev/null", "new-session", "-d", "-s", "x", ";",
                              "new-window", "-d", "-c", tmux.literal(folder),
                              "pwd -P > out.tmp; mv out.tmp out; tmux wait-for -S done", ";",
                              "wait-for", "done"], capture_output=True, text=True, timeout=15)
        assert (folder / "out").exists(), out.stderr
    finally:
        subprocess.run([*server, "kill-server"], capture_output=True)


def test_control_characters_never_reach_the_terminal():
    out = io.StringIO()
    with redirect_stdout(out):
        ask = forms.Prompter(theme.load("rain"))
        ask.step("title\x1b]0;x\x07", "note\x1b[2J")
        ask.info("name\x1b[2J")
    assert "\x1b]" not in out.getvalue() and "\x1b[2J" not in out.getvalue()
