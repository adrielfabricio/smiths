"""Command line entry point."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import time

from . import __version__, ansi, config, forms, hook, logo, scenes, theme, tmux
from .ansi import paint
from .config import APP

USAGE = f"""{APP} {__version__} - {config.TAGLINE}

  {APP}                open the panel
  {APP} setup          find your Claude accounts and choose which to use
  {APP} doctor         check tmux and every account
  {APP} theme          preview the themes
  {APP} theme NAME     switch theme (or 'random')
  {APP} config         show where the settings live
"""
PRIVATE_ENV = ("TMUX", "TMUX_PANE", "CLAUDECODE", "CLAUDE_CONFIG_DIR")


def doctor(cfg, th):
    c, ok = th["colors"], True

    def line(good, title, note):
        mark = paint("✓", c["done"]) if good else paint("✗", c["error"])
        print(f"  {mark} {paint(f'{title:<12}', bold=True)} {paint(note, c['muted'])}")
        return good

    print()
    version = tmux.version()
    ok &= line(bool(version and version >= tmux.MINIMUM), "tmux",
               ".".join(map(str, version)) if version else "not installed")
    seen = {}
    for account in cfg["accounts"]:
        name, command = account["name"], account["command"]
        try:
            r = subprocess.run([config.user_shell(), "-ic", f"{command} auth status"], text=True,
                               capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                               start_new_session=True)
            info = json.loads(r.stdout[r.stdout.index("{"):r.stdout.rindex("}") + 1])
        except (OSError, ValueError, subprocess.SubprocessError):
            ok = line(False, name, f"could not run '{command} auth status'")
            continue
        folder, signed_in = info.get("configDirectory"), bool(info.get("loggedIn"))
        note = f"{command} · {'signed in' if signed_in else 'not signed in'}"
        if folder:
            note += f" · {config.short_path(folder)}"
        good = signed_in and folder not in seen
        if folder and folder in seen:
            note += f" · same login as {seen[folder]}"
        ok &= line(good, name, note)
        if folder:
            seen[folder] = name
    print(f"\n  {'All systems go.' if ok else 'Fix the lines marked ✗, then try again.'}\n")
    return 0 if ok else 1


def themes(cfg, name=None):
    names = theme.available()
    if name:
        if name not in names + ["random"]:
            sys.exit(f"No theme called '{name}'. Try: {', '.join(names)}")
        config.update(theme=name)
        print(f"Theme set to {name}.")
        return 0
    for n in names:
        th = theme.load(n)
        c = th["colors"]
        mark = paint(" ← current", c["accent"]) if n == cfg["theme"] else ""
        print(f"\n  {paint(n, bold=True)}{mark}\n  {paint(th['description'], c['muted'])}\n")
        for row in logo.render(th):
            print(f"  {row}")
        print("\n  " + "  ".join(paint(f"{th['icons'].get(s, th['spinner'][0])} {s}", c[s])
                                 for s in ("working", "waiting", "done", "error")))
    print(f"\n  Switch with: {APP} theme NAME\n")
    return 0


def restore_requests(th):
    old = [s for s in config.read_json(config.LAST_SESSION, []) or []
           if os.path.isdir(s["folder"]) and os.path.exists(s.get("transcript") or "")]
    if not old:
        return []
    ask = forms.Prompter(th)
    print()
    several = len({s["account"] for s in old}) > 1
    ask.info("Last time: " + ", ".join(
        f"{s['name']} ({s['account']})" if several else s["name"] for s in old))
    return old if ask.yes("Pick up where you left off?", True) else []


def launch(cfg, th):
    tmux.require()
    if tmux.tmux("list-clients"):
        sys.exit(f"{APP} is already open in another window.")
    tmux.tmux("kill-server")
    if cfg["motion"] == "full":
        scenes.launch(th)
    restore = restore_requests(th)

    run_dir = config.RUN_DIR
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    config.STATE_DIR.chmod(0o700)
    shutil.rmtree(run_dir, ignore_errors=True)
    for name in ("agents", "requests"):
        (run_dir / name).mkdir(parents=True)
    command = " ".join(map(shlex.quote, [sys.executable, "-I", "-S", hook.__file__]))
    config.write_json(run_dir / "hooks.json", {"hooks": {
        event: [{"hooks": [{"type": "command", "command": command, "timeout": 10}]}]
        for event in hook.EVENTS}})
    for i, session in enumerate(restore):
        config.write_json(run_dir / "requests" / f"{i:03}.json", {**session, "open": i == 0})

    env = {k: v for k, v in os.environ.items() if k not in PRIVATE_ENV}
    env.update(SMITHS_DIR=str(run_dir), SMITHS_CWD=os.getcwd(),
               SMITHS_TERMINAL=os.environ.get("TERM_PROGRAM", ""))
    conf = run_dir / "tmux.conf"
    conf.write_text(tmux.conf(cfg["toggle_key"], ansi.MODE == "truecolor", th))

    def start(*args):
        r = tmux.run(*args, env=env)
        if r.returncode:
            tmux.tmux("kill-server")
            sys.exit(f"tmux could not start: {r.stderr.strip()}")
        return r.stdout.strip()

    python = config.self_command()
    columns, rows = shutil.get_terminal_size()
    width = int(cfg["sidebar_width"])
    start("-f", conf, "new-session", "-d", "-s", "stash", "tail", "-f", "/dev/null")
    welcome = start("new-session", "-d", "-P", "-F", "#{pane_id}", "-s", APP,
                    "-x", columns, "-y", rows, *python, "_welcome")
    start("set-option", "-g", "@welcome", welcome)
    sidebar = start("split-window", "-h", "-b", "-P", "-F", "#{pane_id}", "-l", width,
                    "-t", welcome, *python, "_sidebar")
    start("set-option", "-g", "@sidebar", sidebar)
    tmux.tmux("set-hook", "-g", "window-resized", f"resize-pane -t {sidebar} -x {width}")
    # F12 is how the sidebar hears that the shortcut was pressed, wherever the keyboard is.
    tmux.tmux("bind-key", "-n", cfg["next_key"], "send-keys", "-t", sidebar, "F12")
    # Closing the terminal window ends everything.
    tmux.tmux("set-hook", "-g", "client-detached", "kill-server")
    try:
        subprocess.run(["tmux", "-L", APP, "attach-session", "-t", APP], env=env,
                       stderr=subprocess.DEVNULL)
    finally:
        tmux.tmux("kill-server")
    error = run_dir / "error.txt"
    if error.exists():
        print(error.read_text(), file=sys.stderr)
        return 1
    print(f"\x1b[A\x1b[K{paint(th['icons']['prompt'], th['colors']['accent'])} "
          "Panel closed. No agents left running.")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    mode = args[0] if args else ""
    os.environ.setdefault("SMITHS_SEED", str(time.time()))
    ansi.detect_mode(inside_tmux=mode.startswith("_"))
    if mode in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if mode in ("-v", "--version", "version"):
        print(f"{APP} {__version__}")
        return 0
    if mode == "_sidebar":
        from . import sidebar
        return sidebar.main()
    if mode == "_welcome":
        return scenes.welcome()
    if mode == "_form":
        return forms.main(args[1:])
    if mode not in ("", "setup", "doctor", "theme", "config"):
        print(USAGE)
        return 2

    cfg = config.load()
    th = theme.load(cfg["theme"] if cfg else theme.DEFAULT)
    if mode == "setup" or not cfg or not cfg["accounts"]:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            sys.exit(f"Run '{APP} setup' in a terminal first.")
        try:
            forms.setup(th)
        except (KeyboardInterrupt, EOFError):
            print()
            return 1
        if mode == "setup":
            return 0
        cfg = config.load()
    if mode == "doctor":
        return doctor(cfg, th)
    if mode == "theme":
        return themes(cfg, args[1] if len(args) > 1 else None)
    if mode == "config":
        print(config.CONFIG_FILE)
        return 0
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit(f"Open {APP} in a terminal.")
    try:
        return launch(cfg, th)
    except KeyboardInterrupt:
        print()
        return 1
