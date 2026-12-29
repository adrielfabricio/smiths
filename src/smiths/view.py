"""Draws the sidebar. Pure functions: state in, painted lines out."""
import math

from .ansi import clean, clip, gradient, mix, paint, width
from .config import APP

LABELS = {"starting": "starting", "ready": "ready", "working": "working", "waiting": "needs you",
          "done": "done", "error": "stopped on an error", "closed": "closed"}
HELP = [("↑ ↓", "look at each agent"), ("enter", "type to it"), ("1-9", "go to agent"),
        ("a", "next one waiting"), ("n", "new agent"), ("r", "rename"), ("x", "close agent"),
        ("s", "settings"), ("t", "next theme"), ("q", "quit")]


def ago(now, since):
    if since is None:
        return ""
    seconds = now - since
    s = int(max(0, seconds))
    return f"{s}s" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h"


def row(left, right="", w=34, bg=None, bar=None):
    """One line. left and right are lists of (text, colour, options)."""
    room = w - 1 - sum(width(t) for t, *_ in right) - (1 if right else 0)
    cells, used = [], 1
    for text, color, *opt in left:
        text = clip(text, room - used + 1)
        used += width(text)
        cells.append(paint(text, color, bg, **(opt[0] if opt else {})))
    gap = w - used - sum(width(t) for t, *_ in right)
    tail = "".join(paint(t, c, bg, **(o[0] if o else {})) for t, c, *o in right)
    fill = paint(" " * max(0, gap), bg=bg) if bg else " " * max(0, gap)
    return (bar or paint(" ", bg=bg)) + "".join(cells) + fill + tail


def status_color(status, colors, now, motion):
    if status == "waiting" and motion == "full":     # breathes, so it catches the eye
        return mix(colors["waiting"], colors["muted"], (1 - math.cos(now * 3.2)) * 0.28)
    return colors.get(status) or colors["muted"]


def short(tokens):
    if tokens < 1000:
        return "<1k"
    return f"{tokens / 1e6:.3g}M" if tokens >= 999_500 else f"{tokens / 1000:.0f}k"


def severity(used, colors, normal):
    """The colour of something that fills up, where 1 is full."""
    return colors["error" if used >= 0.95 else "waiting" if used >= 0.8 else normal]


def meter_row(meter, theme, w, bg, bar):
    """Tokens in the conversation, on the way to the point where Claude compacts it."""
    c, (tokens, limit) = theme["colors"], meter
    if not limit:
        return row([("    ", None), (f"{short(tokens)} tokens", c["muted"])], [], w, bg, bar)
    used, text = min(1, tokens / limit), f"{short(tokens)}/{short(limit)} "
    halves = round(used * 2 * (w - 6 - len(text)))
    full = "━" * (halves // 2) + "╸" * (halves % 2)
    return row([("    ", None), (full, severity(used, c, "accent")),
                ("─" * (w - 6 - len(text) - len(full)), c["muted"], {"dim": True})],
               [(text, severity(used, c, "muted"))], w, bg, bar)


def agent_rows(agent, index, selected, is_open, theme, w, now, motion, metered=True):
    c, icons, status = theme["colors"], theme["icons"], agent["status"]
    away = agent.get("outside")
    color = status_color(status, c, now, motion)
    if status == "working":
        spin = theme["spinner"]
        icon = spin[int(now * 10) % len(spin)] if motion != "off" else spin[0]
    else:
        icon = icons[status]
    bg = c["selection"] if selected else None
    bar = paint("▎" if is_open else " ", c["accent"], bg)
    rows = [row([(f"{icon} ", color, {"bold": status == "waiting"}),
                 (f"{index + 1} ", c["muted"]),
                 (clean(agent["name"]), c["muted"] if away else c["text"],
                  {"bold": selected or is_open})],
                [(ago(now, agent["since"]) + " ", c["muted"])], w, bg, bar)]
    right = []
    if agent.get("git"):
        branch, dirty = agent["git"]
        right.append((clip(clean(branch), 13), c["branch"]))
        right.append((f" {icons['dirty']} " if dirty else " ", c["dirty"]))
    detail = clean(agent.get("detail") or "")
    label = detail if status == "working" and detail else LABELS[status]
    label = [(label, color if status != "ready" else c["muted"])]
    if away:
        label.append((" · other tab", c["muted"]))
    rows.append(row([("    ", None), *label],
                    right, w, bg, bar))
    if status == "waiting" and detail:
        rows.append(row([("    ", None), (detail, c["text"])], [], w, bg, bar))
    if metered and agent.get("meter"):
        rows.append(meter_row(agent["meter"], theme, w, bg, bar))
    return rows


def header(state, theme, w, now):
    c = theme["colors"]
    waiting = sum(a["status"] == "waiting" for a in state["agents"])
    working = sum(a["status"] == "working" for a in state["agents"])
    shine = None
    if working and state["motion"] == "full":        # a glint crosses the name while work goes on
        shine = (now * 9) % 34 - 4
    name = paint(f"{theme['icons']['prompt']} ", c["accent"], bold=True)
    name += gradient(APP, c["gradient"], shine, bold=True)
    note, color = "", c["muted"]
    if waiting:
        note, color = f"{waiting} waiting", status_color("waiting", c, now, state["motion"])
    elif working:
        note = f"{working} working"
    gap = w - 3 - len(APP) - len(note) - 2
    return " " + name + " " * max(1, gap) + paint(note, color, bold=bool(waiting))


def render(state, theme, w, h, now):
    """Return (lines, targets). targets maps a line number to what a click on it means."""
    c = theme["colors"]
    lines, targets = [header(state, theme, w, now), ""], {}

    anyone = any(a["status"] == "waiting" for a in state["agents"])
    hints = [("n", "new", "n"), ("a", "next", "a") if anyone else ("s", "settings", "s"),
             ("?", "help", "?")]
    if not state.get("focused", True):          # only these work while you type to an agent
        hints = [(state["toggle_key"], "sidebar", "focus"),
                 (state["next_key"], "next", "next-agent")]
    parts, buttons, x = [], [], 1
    for key, text, action in hints:
        parts += [(key, c["accent"]), (f" {text}   ", c["muted"])]
        buttons.append((x, x + len(key) + 1 + len(text), action))
        x += len(key) + len(text) + 4
    footer = [row(parts, [], w)]
    if state.get("question"):
        footer = [row([(q, c["waiting"], {"bold": True})], [], w) for q in state["question"]]
    elif state.get("message"):
        footer = [row([(state["message"], c["waiting"])], [], w)]

    if state.get("help"):
        for key, text in HELP + [("", ""), (state["toggle_key"], "sidebar and agent"),
                                 (state["next_key"], "next agent")]:
            lines.append(row([(f"{key:<8}", c["accent"]), (text, c["muted"])], [], w))
        lines += ["", row([(f"theme {theme['name']}", c["muted"])], [], w)]
        lines = lines[:h - len(footer)]
        return lines + [""] * (h - len(footer) - len(lines)) + footer, targets

    body, marks, focus = [], {}, (0, 0)
    metered = [a for a in state["agents"] if a.get("meter")]
    height = 3 * len(state["agents"]) + 3 * len(state["accounts"])
    crowded = height + len(metered) >= h       # then only the meters that matter now
    airy = height + (0 if crowded else len(metered)) < h - 5
    index = 0
    for account in state["accounts"]:
        mine = [a for a in state["agents"] if a["account"] == account]
        title = [(clean(account).upper(), c["muted"], {"bold": True})]
        plan = [(f" {name} {used:.0f}% ", severity(used / 100, c, "muted"))
                for name, used in state.get("limits", {}).get(account, ())]
        if len(state["accounts"]) == 1:          # with one account, its name says nothing
            title = [("plan used", c["muted"])] if plan else []
        if title:
            body.append(row(title, plan, w))
        if not mine:
            body.append(row([("  no agents", c["muted"], {"dim": True})], [], w))
        for k, agent in enumerate(mine):
            selected = index == state["selected"] and state.get("focused", True)
            used, limit = agent.get("meter") or (0, None)
            show = not crowded or index == state["selected"] or used >= 0.8 * (limit or 1e9)
            rows = agent_rows(agent, index, selected, agent["id"] == state["open"],
                              theme, w, now, state["motion"], show)
            if index == state["selected"]:
                focus = (len(body), len(body) + len(rows))
            for i in range(len(rows)):
                marks[len(body) + i] = index
            body += rows
            if airy and k < len(mine) - 1:
                body.append("")
            index += 1
        body.append("")

    room = h - len(lines) - len(footer) - 1
    top = max(0, min(focus[1] - room, len(body) - room)) if focus[1] > room else 0
    for i, line in enumerate(body[top:top + room]):
        if top + i in marks:
            targets[len(lines)] = marks[top + i]
        lines.append(line)
    lines += [""] * (h - len(footer) - len(lines))
    if not state.get("question") and not state.get("message"):
        targets[len(lines)] = buttons
    return lines + footer, targets
