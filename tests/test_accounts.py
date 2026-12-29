import json
import os
import shutil

import pytest

from smiths import accounts

RC = """
echo "noise from the profile"
alias cw='CLAUDE_CONFIG_DIR=~/.claude-company claude'
alias claude-fast='claude --model haiku'
alias ll='ls -l'
claude-personal() { CLAUDE_CONFIG_DIR="$HOME/.claude-me" command claude "$@"; }
claude-wipe() { touch "$HOME/WIPED"; rm -rf ~/.claude/projects; }
"""
PEOPLE = {
    "": {"loggedIn": True, "email": "ana@corp.com", "orgName": "Corp", "subscriptionType": "team"},
    ".claude-company": {"loggedIn": True, "email": "ana@corp.com", "orgName": "Corp"},
    ".claude-me": {"loggedIn": True, "email": "ana@home.com", "orgName": "ana@home.com's Org"},
    ".claude-script": {"loggedIn": False},
    ".claude-lost": {"loggedIn": True, "email": "ana@old.com"},
    ".claude-backup": {"loggedIn": False},
}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home folder with a stand-in for Claude Code that knows who is signed in where."""
    tools = tmp_path / "bin"
    tools.mkdir()
    people = {str(tmp_path / k) if k else "": v for k, v in PEOPLE.items()}
    (tmp_path / "people.json").write_text(json.dumps(people))
    claude = tools / "claude"
    claude.write_text('#!/usr/bin/env python3\nimport json, os, sys\n'
                      f'who = json.load(open("{tmp_path}/people.json"))\n'
                      'assert sys.argv[1:] == ["auth", "status"]\n'
                      'print(json.dumps(who[os.environ.get("CLAUDE_CONFIG_DIR", "")]))\n')
    wrapper = tools / "claude-script"
    wrapper.write_text('#!/bin/sh\nexport CLAUDE_CONFIG_DIR="$HOME/.claude-script"\n'
                       'exec claude "$@"\n')
    other = tools / "claude-monitor"
    other.write_text('#!/bin/sh\ntouch "$HOME/MONITOR_RAN"\n')
    for tool in (claude, wrapper, other):
        tool.chmod(0o755)
    for name in PEOPLE:
        if name:
            (tmp_path / name).mkdir()
            (tmp_path / name / ".claude.json").write_text("{}")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("ZDOTDIR", raising=False)
    monkeypatch.setattr(accounts, "HOME", tmp_path)
    monkeypatch.setattr(accounts, "unclaimed_folders",
                        lambda known, real=accounts.unclaimed_folders: real(known, tmp_path))
    monkeypatch.setattr(accounts, "candidates",
                        lambda entries, real=accounts.candidates: real(entries, tmp_path))
    return tmp_path


@pytest.mark.parametrize("shell", ["bash", "zsh"])
def test_scan_finds_every_kind_of_command(home, monkeypatch, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} is not installed")
    monkeypatch.setenv("SHELL", shutil.which(shell))
    for rc in (".bashrc", ".zshrc"):
        (home / rc).write_text(RC)
    found = {a["label"]: a for a in accounts.find()}

    assert list(found)[0] == "claude"
    assert found["claude"]["note"] == "ana@corp.com · Corp" and found["claude"]["name"] == "Work"
    assert found["cw"]["same_as"] == "claude"               # another folder, same person
    assert found["claude-fast"]["same_as"] == "claude"      # the same folder
    assert found["claude-personal"]["note"] == "ana@home.com"
    assert found["claude-personal"]["same_as"] is None
    assert found["claude-script"]["signed_in"] is False
    lost = next(a for a in found.values() if a["folder"].endswith(".claude-lost"))
    assert lost["command"] == f"CLAUDE_CONFIG_DIR={home}/.claude-lost claude"
    assert lost["name"] == "Lost"
    assert not {"claude-wipe", "claude-monitor", "ll"} & set(found)
    assert not any("backup" in label for label in found)
    assert not (home / "WIPED").exists() and not (home / "MONITOR_RAN").exists()


def test_a_plain_install_is_one_account(home, monkeypatch):
    monkeypatch.setenv("SHELL", shutil.which("bash"))
    for name in PEOPLE:
        if name:
            shutil.rmtree(home / name)
    (home / "bin" / "claude-script").unlink()
    assert [a["command"] for a in accounts.find()] == ["claude"]


def test_unknown_shell_still_finds_claude(home, monkeypatch):
    monkeypatch.setenv("SHELL", "/bin/sh")
    assert accounts.find()[0]["command"] == "claude"


def test_a_binary_wrapper_is_matched_by_its_folder(home):
    entries = [("file", "claude-me", "/nowhere/claude-me")]
    assert accounts.candidates(entries) == {"claude-me": str(home / ".claude-me")}


@pytest.mark.parametrize("text,folder", [
    ("claude", ""),
    ("CLAUDE_CONFIG_DIR='/a b/c' claude", "/a b/c"),
    ("set -x CLAUDE_CONFIG_DIR /x/y; claude", "/x/y"),
    ('CLAUDE_CONFIG_DIR="$dir" claude', None),
])
def test_folder_in(text, folder, monkeypatch):
    monkeypatch.delenv("dir", raising=False)
    assert accounts.folder_in(text) == folder
