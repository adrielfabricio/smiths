import json
import os
import re
import subprocess
import sys
import time

import pytest

from smiths import ansi, config, forms, git, hook, logo, scenes, term, theme, view

SGR = re.compile(r"\x1b\[[0-9;]*m")


def ev(kind, **extra):
    return {"hook_event_name": kind, "session_id": "s1", **extra}


def play(*events):
    state = {}
    for i, event in enumerate(events):
        state = hook.advance(state, event, 100 + i)
    return state


BASH = {"tool_name": "Bash", "tool_input": {"command": "npm  test"}}
READ = {"tool_name": "Read", "tool_input": {"file_path": "/a/b/cart.ts"}}


def test_a_normal_turn():
    start = ev("SessionStart", cwd="/x")
    assert play(start)["status"] == "ready"
    assert play(start, ev("UserPromptSubmit"))["status"] == "working"
    state = play(start, ev("UserPromptSubmit"), ev("PreToolUse", **READ))
    assert (state["status"], state["detail"]) == ("working", "Read cart.ts")
    assert play(start, ev("UserPromptSubmit"), ev("Stop"))["status"] == "done"
    assert play(start, ev("UserPromptSubmit"), ev("Interrupt"))["status"] == "ready"


def test_permission_ends_only_with_the_tool_that_asked():
    asked = (ev("UserPromptSubmit"), ev("PermissionRequest", **BASH))
    assert play(*asked)["detail"] == "Bash npm test"
    assert play(*asked, ev("PostToolUse", **READ))["status"] == "waiting"
    assert play(*asked, ev("PostToolUse", **BASH))["status"] == "working"


def test_questions_count_as_waiting():
    state = play(ev("PreToolUse", tool_name="AskUserQuestion", tool_input={}))
    assert state["status"] == "waiting"


@pytest.mark.parametrize("payload", ["", "not json", "[]", '{"hook_event_name": "Stop"}'])
def test_hook_never_fails_or_prints(tmp_path, payload):
    (tmp_path / "agents").mkdir()
    r = subprocess.run([sys.executable, "-I", "-S", hook.__file__], input=payload, text=True,
                       capture_output=True,
                       env={**os.environ, "SMITHS_DIR": str(tmp_path), "SMITHS_ID": "x"})
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


@pytest.mark.parametrize("text,fine", [
    ("", True), ("--chrome", True), ("--model sonnet --chrome", True), ("--add-dir '../a b'", True),
    ("chrome", False), ("--model 'x", False), ("--resume abc", False), ("--settings=x", False)])
def test_flags(text, fine):
    assert (forms.flags_problem(text) == "") is fine


def test_git_status_parsing():
    assert git.parse("## main...origin/main [ahead 1]\n M a.py\n") == ("main", True)
    assert git.parse("## No commits yet on main\n") == ("main", False)
    assert git.parse("## HEAD (no branch)\n") == ("detached", False)
    assert git.parse("## worktree-fix-1a2b\n") == ("fix-1a2b", False)
    assert git.parse("") is None


def test_every_letter_has_a_clean_shape():
    for letter, rows in logo.FONT.items():
        assert len(rows) == 3 and len({len(r) for r in rows}) == 1, letter


@pytest.mark.parametrize("name", theme.available())
def test_themes_are_complete(name):
    base, th = theme.load(theme.DEFAULT), theme.load(name)
    assert th["name"] == name and th["description"]
    assert set(th["colors"]) == set(base["colors"]) and set(th["icons"]) == set(base["icons"])
    assert all(ansi.width(c) == 1 for c in [*th["icons"].values(), *th["spinner"]])


def test_random_theme_is_the_same_everywhere(monkeypatch):
    for seed in ("1", "2", "3"):
        monkeypatch.setenv("SMITHS_SEED", seed)
        assert len({theme.load("random")["name"] for _ in range(5)}) == 1


def test_hints_are_buttons():
    lines, targets = view.render(sidebar_state(0), theme.load("rain"), 34, 20, 0)
    text = SGR.sub("", lines[-1])
    assert [text[start:].split()[0] for start, _, _ in targets[19]] == ["n", "s", "?"]
    assert [text[start:end].split()[1] for start, end, _ in targets[19]] == [
        "new", "settings", "help"]


def test_hints_change_while_typing_to_an_agent():
    state = sidebar_state(3, focused=False, next_key="ctrl-n")
    lines, targets = view.render(state, theme.load("rain"), 34, 30, 0)
    assert SGR.sub("", lines[-1]).split() == ["ctrl-p", "sidebar", "ctrl-n", "next"]
    assert [action for _, _, action in targets[29]] == ["focus", "next-agent"]


def test_bad_theme_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(theme, "USER_THEMES", tmp_path)
    colors = {"accent": "red; rm", "done": "#00ff00"}
    (tmp_path / "odd.json").write_text(json.dumps({"colors": colors}))
    th = theme.load("odd")
    assert th["colors"]["accent"] == theme.load(theme.DEFAULT)["colors"]["accent"]
    assert th["colors"]["done"] == "#00ff00"
    assert theme.load("../../etc/passwd")["name"] == theme.DEFAULT


def sidebar_state(n=3, **extra):
    statuses = ["working", "waiting", "done", "ready", "error", "closed", "starting"]
    agents = [{"id": str(i), "account": "Work" if i % 2 else "Personal",
               "name": f"agente-日本-{i}-with-a-long-name", "status": statuses[i % 7],
               "since": 0, "detail": "Bash \x1b[31mnpm test --with --many --flags",
               "git": ("feature/very-long-branch", True),
               "meter": (i * 99_000, 967_000)} for i in range(n)]
    agents.sort(key=lambda a: a["account"])
    return {"agents": agents, "accounts": ["Personal", "Work"], "selected": n - 1, "open": "0",
            "help": False, "question": None, "message": "", "motion": "full",
            "toggle_key": "ctrl-p", "next_key": "ctrl-n", **extra}


@pytest.mark.parametrize("w,h", [(34, 40), (34, 12), (24, 8), (50, 24)])
@pytest.mark.parametrize("extra", [{}, {"help": True}, {"question": ["Quit?", "y yes"]}])
def test_sidebar_fits_any_size(w, h, extra):
    for n in (0, 3, 14):
        lines, targets = view.render(sidebar_state(n, **extra), theme.load("rain"), w, h, 5000)
        assert len(lines) == h
        for line in lines:
            plain = SGR.sub("", line)
            assert "\x1b" not in plain and ansi.width(plain) <= w, plain
        if n and not extra.get("help"):
            assert n - 1 in targets.values()      # the selected agent is always visible


@pytest.mark.parametrize("w,h", [(120, 40), (79, 24), (40, 10), (12, 3), (1, 1)])
def test_scenes_fit_any_size(w, h):
    th, rain = theme.load("rain"), scenes.Rain(0.7, (26, 60), (5, 14), seed=1)
    rain.fit(w, h)
    word, hints = logo.cells(th), (("n", "new agent"), ("?", "help"))
    frames = [scenes.scene(th, w, h, rain, hints)]
    for step in range(12):
        rain.step(0.1)
        frames.append(scenes.paint_rows(scenes.launch_frame(
            step / 10, w, h, rain, word, config.TAGLINE, th["colors"])))
    for frame in frames:
        assert len(frame) == h
        assert all(ansi.width(SGR.sub("", line)) == w for line in frame)


def test_input_parsing():
    assert term.parse_input("\x1b[Aj\r") == ["up", "j", "enter"]
    assert term.parse_input("\x1b[<0;5;9M\x1b[<0;5;9m") == [("click", 4, 8)]


def test_esc_is_not_confused_with_other_keys():
    assert term.parse_input("\x1b") == ["esc"]
    assert term.parse_input("\x1bb\x1b[C\x1bx") == ["word-left", "right"]
    assert term.parse_input("\x1b[200~a\nb\x1b[201~c") == [("paste", "a\nb"), "c"]


def test_line_editing():
    line = term.Line()
    for key in [*"~/code/api", "ctrl-w", *"wéb", "home", "delete", "end", "backspace", "left",
                ("paste", "x\ny\n")]:
        line.key(key)
    assert (line.text, line.at) == ("/code/wx yé", 10)
    line.key("ctrl-u")
    assert line.text == "é"


def test_folder_completion(tmp_path, monkeypatch):
    for name in ("Documents/projects", "Documents/photos", "Downloads", ".hidden"):
        (tmp_path / name).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(config, "HOME", tmp_path)
    assert forms.complete_folder("~") == "~/"
    assert forms.complete_folder("~/doc") == "~/Documents/"
    assert forms.complete_folder("~/Do") == "~/Do"
    assert forms.complete_folder("~/Documents/p") == "~/Documents/p"
    assert forms.complete_folder("~/Documents/pr") == "~/Documents/projects/"
    assert forms.folder_hint("~/Do") == ("Documents  Downloads", "muted")
    assert forms.folder_hint("~/Docments/projects/") == ("~ has no folder 'Docments'", "error")
    assert forms.folder_hint("~/x")[1] == "error"
    assert forms.folder_hint("~/Documents/projects/") == ("", "muted")


def test_folder_guard(tmp_path):
    (tmp_path / "work" / "api").mkdir(parents=True)
    accounts = [{"name": "Work", "folders": [str(tmp_path / "work")]}, {"name": "Personal"}]
    assert forms.owner_of(str(tmp_path / "work" / "api"), accounts)["name"] == "Work"
    assert forms.owner_of(str(tmp_path / "workshop"), accounts) is None


def test_hook_is_fast_enough(tmp_path):
    (tmp_path / "agents").mkdir()
    start = time.time()
    subprocess.run([sys.executable, "-I", "-S", hook.__file__], input='{"hook_event_name":"Stop"}',
                   text=True, env={**os.environ, "SMITHS_DIR": str(tmp_path), "SMITHS_ID": "x"},
                   check=True)
    assert time.time() - start < 2
    assert json.loads((tmp_path / "agents" / "x.json").read_text())["status"] == "done"
