"""Everything that talks to tmux. We use a private server, so yours is never touched."""
import re
import shutil
import subprocess
import sys

from .config import APP

MINIMUM = (3, 2)


def run(*args, env=None):
    return subprocess.run(["tmux", "-L", APP, *map(str, args)], env=env,
                          capture_output=True, text=True)


def tmux(*args):
    """Output of a tmux command, or None when it failed."""
    r = run(*args)
    return r.stdout.rstrip("\n") if r.returncode == 0 else None


def literal(text):
    """Text for an option that tmux expands, such as a start folder, kept as it is."""
    return str(text).replace("#", "##")


def version():
    if not shutil.which("tmux"):
        return None
    out = subprocess.run(["tmux", "-V"], capture_output=True, text=True).stdout
    m = re.search(r"(\d+)\.(\d+)", out)
    return (int(m[1]), int(m[2])) if m else (99, 0)


def require():
    v = version()
    how = "brew install tmux" if sys.platform == "darwin" else "your package manager"
    if v is None:
        sys.exit(f"{APP} needs tmux. Install it with: {how}")
    if v < MINIMUM:
        sys.exit(f"{APP} needs tmux {MINIMUM[0]}.{MINIMUM[1]} or newer. Update it with: "
                 + how.replace("install", "upgrade"))


def conf(toggle_key, truecolor, theme):
    term = "tmux-256color"
    if subprocess.run(["infocmp", term], capture_output=True).returncode != 0:
        term = "screen-256color"
    colors = theme["colors"]
    lines = [
        f"set -g default-terminal {term}",
        "set -g prefix None",
        "unbind-key -a -T prefix",
        "set -g status off",
        "set -g mouse on",
        "set -g remain-on-exit on",
        "set -g focus-events on",
        "set -s escape-time 10",
        "set -g history-limit 50000",
        "set -s extended-keys on",
        "set -as terminal-features ',*:extkeys'",
        "set -g set-titles on",
        f"set -g set-titles-string {APP}",
        # The right-click menu could rearrange the layout.
        "unbind-key -n MouseDown3Pane",
        "unbind-key -n M-MouseDown3Pane",
        f"bind-key -n {toggle_key} if-shell -F '#{{pane_at_left}}' "
        "'select-pane -R' 'select-pane -L'",
        *(f"set -g {k} '{v}'" for k, v in styles(colors).items()),
    ]
    if truecolor:
        lines.append("set -as terminal-features ',*:RGB'")
    if sys.platform == "darwin":
        lines.append("set -s copy-command pbcopy")
    return "\n".join(lines) + "\n"


def styles(colors):
    # Both borders share one colour: the sidebar already shows where you are.
    return {"pane-border-style": f"fg={colors['border'] or 'default'}",
            "pane-active-border-style": f"fg={colors['border'] or 'default'}"}


def popup(command, title, theme, height, columns=72):
    client = (tmux("list-clients", "-F", "#{client_name}") or "").split("\n")[0]
    args = ["tmux", "-L", APP, "display-popup", "-c", client, "-E",
            "-w", str(columns), "-h", str(height)]
    if (version() or MINIMUM) >= (3, 3):
        args += ["-b", "rounded", "-S", f"fg={theme['colors']['accent'] or 'default'}",
                 "-T", f" {title} "]
    subprocess.Popen([*args, command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
