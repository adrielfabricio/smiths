"""The sidebar process: owns the agents and reacts to keys, clicks and events."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from . import config, git, meter, notify, outside, theme, view
from .term import Screen
from .tmux import literal, popup, styles, tmux

# Claude Code uses fewer colours inside tmux unless told otherwise. tmux adapts them to the
# terminal by itself, and does it better.
FULL_COLOR = () if os.environ.get("NO_COLOR") else (
    "-e", "COLORTERM=truecolor", "-e", "CLAUDE_CODE_TMUX_TRUECOLOR=1")
ALERTS = {"waiting": "Needs you", "done": "Finished", "error": "Stopped on an error",
          "closed": "Claude closed"}


class Agent:
    outside = False

    def __init__(self, account, name, folder, pane, ident):
        self.account, self.name, self.folder = account, name, folder
        self.pane, self.ident = pane, ident
        self.state = {"status": "starting", "since": time.time()}
        self.override = None     # (status, event time it applies to)
        self.dead = False
        self.alerted = None
        self.seen = 0.0
        self.meter = {}
        self.flags = []

    @property
    def status(self):
        if self.dead:
            return "closed"
        if self.override and self.override[1] == self.state.get("event"):
            return self.override[0]
        status = self.state.get("status") or "starting"
        if status == "done" and self.seen >= self.state.get("since", 0):
            return "ready"
        return status

    @property
    def cwd(self):
        return self.state.get("cwd") or self.folder


class Sidebar:
    def __init__(self):
        self.cfg = config.load()
        self.theme = theme.load(self.cfg["theme"])
        self.dir = Path(os.environ["SMITHS_DIR"])
        self.agents, self.selected = [], 0
        self.me = os.environ["TMUX_PANE"]
        self.welcome = tmux("show-options", "-gqv", "@welcome")
        self.open_pane = self.welcome
        self.question = None     # (lines, action)
        self.message, self.message_until = "", 0
        self.help = False
        self.focused = True      # is the keyboard here, or in the agent?
        self.git = git.Watcher()
        self.tabs = None
        self.settings_time = self.settings_changed()
        self.watch_tabs()
        self.marked = None       # the selected agent, so it stays selected when the list moves
        self.saved = None
        self.checking, self.last_check, self.last_panes = False, 0, 0
        self.targets = {}

    # agents ---------------------------------------------------------------

    def elsewhere(self):
        """Sessions in other tabs, without the ones that are already here."""
        here = {a.state.get("session") for a in self.agents}
        found = self.tabs.sessions.values() if self.tabs else ()
        return [s for s in found if s.session not in here]

    def ordered(self):
        everyone = [*self.agents, *self.elsewhere()]
        return [a for acc in self.cfg["accounts"] for a in everyone if a.account == acc["name"]]

    def current(self):
        agents = self.ordered()
        self.selected = max(0, min(self.selected, len(agents) - 1))
        self.marked = agents[self.selected] if agents else None
        return self.marked

    def spawn(self, req):
        account = next((a for a in self.cfg["accounts"] if a["name"] == req["account"]), None)
        if not account or not os.path.isdir(req["folder"]):
            return self.say("That folder no longer exists")
        ident = uuid.uuid4().hex[:8]
        flags = req.get("flags") or []
        args = [*flags, "--settings", self.agent_settings(ident, account, req["folder"])]
        if req.get("session"):
            args += ["--resume", req["session"]]
        else:
            args += ["--name", req["name"]]
            if req.get("worktree"):
                args += ["--worktree", req["worktree"]]
            if req.get("task"):
                args += ["--", req["task"]]
        # An interactive shell, so aliases and functions from your profile work.
        line = account["command"] + " " + " ".join(map(shlex.quote, args))
        if os.environ.get("SMITHS_TERMINAL") == "Apple_Terminal":
            # Claude Code draws its symbol without gaps for this terminal, but tmux hides it.
            # Set only for the command, because macOS changes the shell's startup for it too.
            line = "TERM_PROGRAM=Apple_Terminal " + line
        pane = tmux("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "stash:",
                    "-c", literal(req["folder"]), "-e", f"SMITHS_ID={ident}", *FULL_COLOR,
                    config.user_shell(), "-ic", line)
        if not pane:
            return self.say("tmux could not open the agent")
        agent = Agent(account["name"], req["name"], req["folder"], pane, ident)
        agent.flags = flags
        if req.get("session"):
            agent.state.update(session=req["session"], cwd=req["folder"], used=True,
                               transcript=req.get("transcript"))
        self.agents.append(agent)
        self.selected = self.ordered().index(agent)
        if req.get("open", True):
            self.show(agent)
        return None

    def agent_settings(self, ident, account, folder):
        """Settings for one agent, on top of the user's own: our hooks, and the meter."""
        path = self.dir / "hooks.json"
        if not self.cfg["metrics"]:
            return str(path)
        data = config.read_json(path, {})
        own = meter.own_status_line(account.get("config_dir"), folder) or {}
        command = [sys.executable, "-I", "-S", meter.__file__]
        data["statusLine"] = {**own, "type": "command",
                              "command": " ".join(map(shlex.quote, command))}
        path = self.dir / "agents" / f"{ident}.settings.json"
        config.write_json(path, data)
        return str(path)

    def swap_in(self, pane):
        if pane == self.open_pane:
            return
        size = tmux("display-message", "-p", "-t", self.open_pane, "#{pane_width} #{pane_height}")
        if size:
            x, y = size.split()
            tmux("resize-window", "-t", pane, "-x", x, "-y", y)
        tmux("swap-pane", "-d", "-s", pane, "-t", self.open_pane)
        self.open_pane = pane

    def show(self, agent):
        if agent.outside:
            return self.offer(agent)
        self.swap_in(agent.pane)
        agent.seen = time.time()
        tmux("select-pane", "-t", agent.pane)
        return None

    def preview(self):
        """Show the selected agent on the right, with the keyboard still here."""
        agent = self.current()
        if agent and not agent.outside:
            self.swap_in(agent.pane)
            agent.seen = time.time()

    def follow_open(self):
        """Select the agent that is on screen."""
        for i, agent in enumerate(self.ordered()):
            if agent.pane == self.open_pane:
                self.selected = i
        self.current()

    def next_agent(self):
        """Go to the next agent in the panel, straight from the one that is open."""
        mine = [a for a in self.ordered() if not a.outside]
        if mine:
            at = next((i for i, a in enumerate(mine) if a.pane == self.open_pane), -1)
            agent = mine[(at + 1) % len(mine)]
            self.selected = self.ordered().index(agent)
            self.show(agent)

    def offer(self, session):
        """A session in another tab cannot be shown, but it can move here."""
        session.finished = False
        busy = session.status in ("working", "waiting")
        self.question = (["It is open in another tab.",
                          "Move it here? " + ("This interrupts it." if busy else ""),
                          "y yes   any other key no"], lambda: self.move_here(session))

    def move_here(self, session):
        def work():
            problem = outside.take_over(session)
            if problem:
                return self.say(problem)
            return config.write_json(self.dir / "requests" / f"{time.time()}.json", {
                "account": session.account, "folder": session.cwd, "name": session.name,
                "session": session.session,
                "transcript": outside.transcript(session.config_dir, session.session)})

        self.say("Moving it here…")
        threading.Thread(target=work, daemon=True).start()

    def close(self, agent):
        if self.open_pane == agent.pane:
            self.swap_in(self.welcome)
            tmux("select-pane", "-t", self.me)
        tmux("kill-pane", "-t", agent.pane)
        self.agents.remove(agent)
        for path in (self.dir / "agents").glob(f"{agent.ident}.*"):
            path.unlink()

    def say(self, text):
        self.message, self.message_until = text, time.time() + 5

    # settings ---------------------------------------------------------------

    @staticmethod
    def settings_changed():
        try:
            return config.CONFIG_FILE.stat().st_mtime_ns
        except OSError:
            return None

    def watch_tabs(self):
        wanted = self.cfg["other_tabs"]
        if wanted and not self.tabs:
            self.tabs = outside.Watcher(self.cfg["accounts"])
        elif not wanted and self.tabs:
            self.tabs.stopped, self.tabs = True, None
        if self.tabs:
            self.tabs.measure = self.cfg["metrics"]

    def reload(self):
        """Apply settings as soon as they are saved. Accounts wait for the next start."""
        stamp = self.settings_changed()
        if stamp == self.settings_time:
            return
        self.settings_time = stamp
        try:
            fresh = config.load()
        except SystemExit:           # edited by hand and not valid yet
            return
        if fresh:
            old_theme, fresh["accounts"] = self.cfg["theme"], self.cfg["accounts"]
            self.cfg = fresh
            self.watch_tabs()
            if fresh["theme"] != old_theme:
                self.use_theme()

    def use_theme(self):
        self.theme = theme.load(self.cfg["theme"])
        for option, value in styles(self.theme["colors"]).items():
            tmux("set-option", "-g", option, value)

    # background work --------------------------------------------------------

    def poll(self, now):
        self.reload()
        for agent in self.agents:
            state = config.read_json(self.dir / "agents" / f"{agent.ident}.json")
            if state:
                agent.state.update(state)
            agent.meter = config.read_json(self.dir / "agents" / f"{agent.ident}.meter.json",
                                           agent.meter)
        for path in sorted((self.dir / "requests").glob("*.json")):
            req = config.read_json(path)
            path.unlink()
            if not req:
                continue
            if "rename" in req:
                for agent in self.agents:
                    if agent.ident == req["rename"]:
                        agent.name = req["name"]
            else:
                self.spawn(req)
        if now - self.last_panes > 1:
            self.last_panes = now
            self.check_panes()
        agents = self.ordered()
        if self.marked in agents:
            self.selected = agents.index(self.marked)
        self.alert(now)
        self.confirm(now)
        self.save()

    def check_panes(self):
        out = tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_dead} #{pane_dead_status}")
        if out is None:
            return
        panes = {p[0]: p[1:] for p in map(str.split, out.splitlines())}
        for agent in list(self.agents):
            info = panes.get(agent.pane)
            if info is None:
                self.agents.remove(agent)
                if self.open_pane == agent.pane:
                    self.open_pane = self.welcome
            elif info[0] == "1" and not agent.dead:
                if info[1:] == ["0"]:
                    self.close(agent)            # left with /exit
                else:
                    agent.dead = True            # keep the pane, so the error can be read
                    agent.state["since"] = time.time()

    def watching(self, agent, now):
        """Is this agent on screen, in a focused terminal that is in use?"""
        if self.open_pane != agent.pane:
            return False
        activity, flags = ((tmux("list-clients", "-F", "#{client_activity} #{client_flags}")
                            or "0 ").split("\n")[0].split(" ", 1) + [""])[:2]
        return "focused" in flags and now - int(activity or 0) < 60

    def alert(self, now):
        for agent in self.ordered():
            status, since = agent.status, agent.state.get("since", 0)
            if since is None:        # in another tab, and not changed since we first saw it
                continue
            if status not in ALERTS or agent.alerted == (status, since) or now - since < 1:
                continue
            if agent.outside:
                # Someone who just typed there is probably still looking at that tab.
                quiet = now - outside.last_typed(agent.tty)
                if status == "waiting" and quiet < 20:
                    continue         # look again soon, in case they left
            agent.alerted = (status, since)
            if agent.outside:
                if quiet < 60 and status != "waiting":
                    continue
            elif self.watching(agent, now):
                agent.seen = now
                continue
            text = ALERTS[status] + (" (other tab)" if agent.outside else "")
            if status == "waiting" and agent.state.get("detail"):
                text += f": {agent.state['detail']}"
            several = len(self.cfg["accounts"]) > 1
            title = f"{agent.account} · {agent.name}" if several else agent.name
            if self.cfg["notifications"]:
                notify.send(title, text, self.cfg["sound"])

    def confirm(self, now):
        """Ask Claude itself about agents that have been silent for a while.

        Some changes come with no event, such as answering no to a permission.
        """
        quiet = [a for a in self.agents if a.state.get("session") and
                 now - a.state.get("event", now) > {"waiting": 4, "working": 10}.get(a.status, 1e9)]
        if not quiet or self.checking or now - self.last_check < 5:
            return
        self.checking, self.last_check = True, now
        snapshot = [(a, a.state.get("event"), a.state.get("config_dir", "")) for a in quiet]
        threading.Thread(target=self._confirm, args=(snapshot,), daemon=True).start()

    def _confirm(self, snapshot):
        names = {"idle": "ready", "busy": "working", "waiting": "waiting"}
        try:
            claude = shutil.which("claude")
            for folder in {f for _, _, f in snapshot} if claude else ():
                env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
                if folder:
                    env["CLAUDE_CONFIG_DIR"] = folder
                r = subprocess.run([claude, "agents", "--json"], env=env, text=True, timeout=15,
                                   capture_output=True, stdin=subprocess.DEVNULL)
                known = {s.get("sessionId"): s.get("status") for s in json.loads(r.stdout)}
                for agent, event, agent_folder in snapshot:
                    if agent_folder == folder and agent.state.get("event") == event:
                        real = names.get(known.get(agent.state["session"]))
                        if real and real != agent.status:
                            agent.override = (real, event)
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            pass
        finally:
            self.checking = False

    def save(self):
        """Remember conversations, to offer them again next time."""
        data = [{"account": a.account, "name": a.name, "folder": a.cwd,
                 "session": a.state["session"], "transcript": a.state.get("transcript"),
                 "flags": a.flags}
                for a in self.ordered() if not a.outside and a.state.get("session")
                and a.state.get("used")]
        if data != self.saved:
            config.write_json(config.LAST_SESSION, data)
            self.saved = data

    # input ------------------------------------------------------------------

    def key(self, key):
        agents = self.ordered()
        if isinstance(key, tuple):
            if key[0] != "click":
                return
            target = self.targets.get(key[2])
            if isinstance(target, list):         # the hints at the bottom work as buttons
                for start, end, action in target:
                    if start <= key[1] < end:
                        self.key(action)
            elif target is not None:
                self.selected = target
                self.show(self.current())
            return
        if key in ("focus", "blur"):
            self.focused = key == "focus"
            if not self.focused:
                self.follow_open()
            return
        if key == "next-agent":
            self.question = None
            self.next_agent()
            return
        if self.question:
            action, self.question = self.question[1], None
            if key in ("y", "Y"):
                action()
            return
        if self.help:
            self.help = False
            if key in ("?", "esc"):
                return
        agent = self.current()
        if key in ("up", "k"):
            self.selected = max(0, self.selected - 1)
            self.preview()
        elif key in ("down", "j"):
            self.selected += 1
            self.preview()
        elif key in ("enter", "right", "l") and agent:
            self.show(agent)
        elif key in tuple("123456789") and int(key) <= len(agents):
            self.selected = int(key) - 1
            self.show(self.current())
        elif key == "a":
            waiting = sorted((a for a in agents if a.status == "waiting"),
                             key=lambda a: (a.outside, a.state.get("since") or 0))
            if waiting:
                self.selected = agents.index(waiting[0])
                self.show(waiting[0])
            else:
                self.say("Nobody is waiting for you")
        elif key == "n":
            self.new_agent()
        elif key in ("r", "x") and agent and agent.outside:
            self.say("Do that in its own tab")
        elif key == "r" and agent:
            self.form("rename", agent.ident, agent.name, title="rename · esc to cancel",
                      height=7)
        elif key == "x" and agent:
            self.question = ([f"Close {agent.name}?", "y yes   any other key no"],
                             lambda: self.close(agent))
        elif key == "s":
            self.form("settings", title="settings", height=16)
        elif key == "t":
            self.next_theme()
        elif key == "?":
            self.help = True
        elif key == "q":
            busy = sum(a.status in ("working", "waiting") for a in self.agents)
            self.question = ([f"Quit? {busy} still running." if busy else "Quit?",
                              "y yes   any other key no"], self.quit)

    def next_theme(self):
        names = theme.available()
        at = names.index(self.theme["name"]) if self.theme["name"] in names else -1
        self.cfg["theme"] = names[(at + 1) % len(names)]
        config.update(theme=self.cfg["theme"])
        self.use_theme()
        self.say(f"Theme: {self.theme['name']}")

    def new_agent(self):
        config.write_json(self.dir / "open.json",
                          [{"folder": a.folder, "name": a.name} for a in self.ordered()])
        self.form("new", title="new agent · esc to cancel",
                  height=21 + len(self.cfg["accounts"]))

    def form(self, *args, title, height):
        command = " ".join(map(shlex.quote, [*config.self_command(), "_form", *args]))
        popup(command, title, self.theme, height)

    def quit(self):
        self.save()
        tmux("kill-server")

    # main loop ----------------------------------------------------------------

    def meter_of(self, agent):
        """(tokens, limit), or None. In another tab, only Claude there knows the limit."""
        if not self.cfg["metrics"] or agent.dead:
            return None
        if agent.outside:
            return (agent.tokens, None) if agent.tokens else None
        return (agent.meter["tokens"], agent.meter["limit"]) if agent.meter.get("tokens") else None

    def git_of(self, agent):
        """Branch and changes, once Claude has started: git can run programs a folder sets."""
        started = agent.outside or agent.state.get("session")
        return self.git.get(agent.cwd) if started else None

    def plan_limits(self, now):
        """How much of each account's plan is used, from the agent that heard last."""
        latest = {}
        for agent in self.agents if self.cfg["metrics"] else ():
            known = latest.get(agent.account)
            if agent.meter.get("plan") and (not known or agent.meter["at"] > known["at"]):
                latest[agent.account] = agent.meter
        return {name: [(window, used) for window, (used, resets) in found["plan"].items()
                       if not resets or resets > now] for name, found in latest.items()}

    def view_state(self):
        self.current()
        is_open = next((a.ident for a in self.agents if a.pane == self.open_pane), None)
        return {
            "agents": [{"id": a.ident, "account": a.account, "name": a.name, "status": a.status,
                        "since": a.state.get("since", 0), "detail": a.state.get("detail"),
                        "outside": a.outside, "meter": self.meter_of(a),
                        "git": self.git_of(a)} for a in self.ordered()],
            "accounts": [a["name"] for a in self.cfg["accounts"]],
            "limits": self.plan_limits(time.time()),
            "selected": self.selected, "open": is_open, "help": self.help,
            "question": self.question and self.question[0],
            "message": self.message if time.time() < self.message_until else "",
            "motion": self.cfg["motion"],
            "focused": self.focused,
            "toggle_key": self.cfg["toggle_key"].replace("C-", "ctrl-"),
            "next_key": self.cfg["next_key"].replace("C-", "ctrl-"),
        }

    def run(self):
        last_poll = 0
        with Screen(mouse=True) as screen:
            while True:
                now = time.time()
                if now - last_poll > 0.25:
                    last_poll = now
                    self.poll(now)
                w, h = screen.dimensions()
                state = self.view_state()
                lines, self.targets = view.render(state, self.theme, w, h, now)
                screen.draw(lines)
                busy = any(a["status"] in ("working", "waiting") for a in state["agents"])
                animate = busy and self.cfg["motion"] != "off"
                for key in screen.read(0.08 if animate else 0.25):
                    self.key(key)


def main():
    try:
        Sidebar().run()
    except BaseException:
        import traceback
        (Path(os.environ["SMITHS_DIR"]) / "error.txt").write_text(traceback.format_exc())
    finally:
        tmux("kill-server")
