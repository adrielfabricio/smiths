import json
import os
import re
import subprocess
import sys

import pytest

from smiths import hook, meter, theme, view

SGR = re.compile(r"\x1b\[[0-9;]*m")


def payload(tokens, percent, size=1_000_000, **extra):
    return {"context_window": {"total_input_tokens": tokens, "used_percentage": percent,
                               "context_window_size": size}, **extra}


# Token counts and percentages as Claude Code 2.1.358 sent them.
@pytest.mark.parametrize("tokens,percent,size,env,limit", [
    (5, 0, 1_000_000, {}, 367_000),
    (2_100, 1, 1_000_000, {}, 367_000),
    (200_000, 50, 1_000_000, {}, 367_000),
    (366_500, 92, 1_000_000, {}, 367_000),
    (367_500, 37, 1_000_000, {}, 967_000),
    (165_000, 83, 1_000_000, {}, 167_000),
    (138_000, 46, 1_000_000, {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50"}, 140_000),
    (138_000, 46, 1_000_000, {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "?"}, 267_000),
    (368_000, 37, 1_000_000, {"DISABLE_AUTO_COMPACT": "1"}, 1_000_000),
    (200_000, 50, 1_000_000, {"DISABLE_AUTO_COMPACT": "0"}, 367_000),
    (90_000, 45, 200_000, {}, 167_000),
])
def test_where_claude_compacts(tokens, percent, size, env, limit):
    assert meter.compacts_at(tokens, percent, size, env) == limit


def test_measure():
    data = payload(200_000, 50, rate_limits={
        "five_hour": {"used_percentage": 23.5, "resets_at": 99}, "spend_limit": {}})
    assert meter.measure(data, {}, 7, {"start": 0}) == {
        "at": 7, "start": 0, "tokens": 200_000, "limit": 367_000, "plan": {"5h": [23.5, 99]}}
    assert meter.measure(payload(0, None), {}, 7)["tokens"] == 0
    assert meter.measure({}, {}, 7)["plan"] == {}


def test_a_resumed_conversation():
    def limit(tokens, percent, before=None):
        return meter.measure(payload(tokens, percent), {}, 7, before)["limit"]

    # As Claude Code sends it: 12% of the whole window, then 33% of the auto-compact window.
    assert limit(124_000, 12) == 367_000
    assert limit(124_000, 12, {"start": 124_000}) == 367_000
    assert limit(130_000, 33, {"start": 124_000}) == 367_000
    assert limit(130_000, 13, {"start": 124_000}) == 967_000
    assert limit(450_000, 45) == 967_000         # Claude raises the window for these


def test_right_after_a_compaction(tmp_path):
    file = tmp_path / "s.jsonl"
    file.write_text(json.dumps({"type": "system", "subtype": "compact_boundary",
                                "compactMetadata": {"postTokens": 12_884}}) + "\n")
    found = meter.measure(payload(0, None, transcript_path=str(file)), {}, 7, {"start": 0})
    assert (found["tokens"], found["limit"]) == (12_884, 367_000)


def run(tmp_path, text, **env):
    (tmp_path / "agents").mkdir(exist_ok=True)
    return subprocess.run([sys.executable, "-I", "-S", meter.__file__], input=text, text=True,
                          capture_output=True, env={**os.environ, "HOME": str(tmp_path),
                                                    "SMITHS_DIR": str(tmp_path),
                                                    "SMITHS_ID": "x", **env})


@pytest.mark.parametrize("text", ["", "not json", "[]", "{}"])
def test_meter_never_fails_or_prints(tmp_path, text):
    r = run(tmp_path, text, CLAUDE_CONFIG_DIR="")
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_your_own_status_line_still_shows(tmp_path):
    account, project = tmp_path / "account", tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    account.mkdir()
    big = "x" * 200_000                          # more than a pipe can hold
    text = json.dumps(payload(200_000, 50, workspace={"project_dir": str(project)}, big=big))
    show = {"statusLine": {"type": "command", "command": "printf mine; wc -c"}}
    (account / "settings.json").write_text(json.dumps(show))
    r = run(tmp_path, text, CLAUDE_CONFIG_DIR=str(account))
    assert r.stdout.replace(" ", "").strip() == f"mine{len(text)}"
    assert json.loads((tmp_path / "agents" / "x.meter.json").read_text())["tokens"] == 200_000
    show["statusLine"]["command"] = "echo project"
    (project / ".claude" / "settings.json").write_text(json.dumps(show))
    assert run(tmp_path, text, CLAUDE_CONFIG_DIR=str(account)).stdout == "project\n"


def test_tokens_from_a_saved_conversation(tmp_path):
    def reply(tokens, **extra):
        return {"type": "assistant", "message": {"usage": {
            "input_tokens": 5, "cache_read_input_tokens": tokens - 5}}, **extra}

    def write(*entries):
        file.write_text("".join(json.dumps(e) + "\n" for e in entries))
        return meter.from_transcript(str(file))

    file = tmp_path / "s.jsonl"
    assert meter.from_transcript(str(file)) is None and meter.from_transcript(None) is None
    assert write(reply(100), reply(61_000), reply(9, isSidechain=True), {"type": "user"}) == 61_000
    assert write(reply(300_000), {"type": "system", "subtype": "compact_boundary"}) is None


def test_compacting():
    def play(*events):
        state = {"status": "ready"}
        for kind, extra in events:
            state = hook.advance(state, {"hook_event_name": kind, **extra}, 1)
        return state["status"], state["detail"]

    manual = ("PreCompact", {"trigger": "manual"})
    assert play(manual) == ("working", "Compacting")
    assert play(manual, ("SessionStart", {"source": "compact"}),
                ("PostCompact", {"trigger": "manual"})) == ("ready", "")
    assert play(("PreCompact", {"trigger": "auto"}),
                ("PostCompact", {"trigger": "auto"})) == ("working", "")


def state(count, meters, **extra):
    agents = [{"id": str(i), "account": "Work", "name": f"agent{i}", "status": "ready", "since": 0,
               "detail": "", "git": None, "meter": meters[i % len(meters)]} for i in range(count)]
    return {"agents": agents, "accounts": ["Work"], "selected": 0, "open": "0", "help": False,
            "question": None, "message": "", "motion": "off", "toggle_key": "ctrl-p",
            "next_key": "ctrl-n", **extra}


def text(state, height):
    return SGR.sub("", "\n".join(view.render(state, theme.load("rain"), 34, height, 5)[0]))


def test_meter_rows():
    shown = text(state(3, [(124_000, 367_000), (61_000, None), None],
                       limits={"Work": [("5h", 23.5), ("7d", 41)]}), 30)
    assert "plan used" in shown and "5h 24%  7d 41%" in shown
    assert re.search(r"━{6}─{12} 124k/367k", shown) and "61k tokens" in shown
    assert "967k" in text(state(1, [(300, 967_000)]), 30) and "<1k" in text(
        state(1, [(300, 967_000)]), 30)


def test_a_crowded_list_keeps_the_meters_that_matter():
    meters = [(100_000, 367_000), (110_000, 367_000), (350_000, 367_000)]
    assert "110k" in text(state(3, meters), 40)
    shown = text(state(3, meters), 13)
    assert "100k" in shown and "110k" not in shown and "350k" in shown
