<p align="center"><img src="assets/logo.svg" alt="smiths" width="400"></p>

<p align="center">One terminal panel for all your Claude Code agents, across accounts.</p>

<p align="center"><img src="assets/screenshot.svg" alt="The smiths panel: agents grouped by account on the left, the open agent on the right" width="860"></p>

- **Every agent in one sidebar**, with its status, current step and git branch.
- **How full each conversation is**: tokens used, and a bar that fills until Claude compacts it. Also
  how much of each account's plan is used.
- **One account or several.** smiths scans for the Claude accounts on your machine, and you pick which
  to use. With only one, there is nothing to set up.
- **Claude sessions from your other terminal tabs too**, with their status. Bring one in with `enter`.
- **A notification when an agent needs you**: a permission, a question, a finished turn or an error.
- **Local, and only while it is open.** Close the window and every agent in it stops. Next time, you can
  pick the conversations up again.
- **Themes**, in the spirit of Oh My Zsh.

## Install

You need Python 3.9+, [Claude Code](https://code.claude.com/docs/en/quickstart) and tmux 3.2+
(`brew install tmux` on macOS). It runs on macOS and Linux. On Linux, notifications need `notify-send`
and make no sound of their own.

```sh
git clone https://github.com/adrielfabricio/smiths.git
cd smiths
./install.sh
smiths
```

Or, without a clone: `uv tool install git+https://github.com/adrielfabricio/smiths.git`

Run `smiths doctor` to check that every account is signed in.

## Accounts

The first run looks for Claude accounts:

- **Only one:** smiths uses it and opens. No questions.
- **More than one:** tick the ones you want and give each a name. The list shows who is signed in, and
  marks commands that share a login.

Run `smiths setup` to scan again, for example after you add an account.

The scan reads your aliases, functions, small scripts and `~/.claude-*` folders. It never runs a command
it finds: it only asks Claude Code who is signed in to each folder.

### Adding a second account

Claude Code keeps one login per configuration folder. Give the second account its own folder with
an alias in your `~/.zshrc` or `~/.bashrc`, open a new terminal, and sign in once:

```sh
alias claude-work='CLAUDE_CONFIG_DIR=~/.claude-work claude'
```

Then run `smiths setup` again. If your command is a function or a script, it must pass its arguments
on (`"$@"`), because smiths adds a few.

## Keys

Two shortcuts work anywhere, even while you type to an agent:

- **`ctrl-n`** goes to the next agent.
- **`ctrl-p`** moves the keyboard between the agent and the sidebar. `ctrl-p` `2` goes to agent 2, and
  `ctrl-p` `a` to the one that has been waiting longest.

These work in the sidebar:

| Key | What it does |
| --- | --- |
| `n` | New agent: account, folder, name, optional git worktree, extra flags, first task |
| `↑` `↓` | Look at each agent, without leaving the sidebar |
| `enter`, `1`-`9`, or a click | Go to an agent |
| `a` | Go to the agent that has been waiting longest |
| `r` / `x` | Rename / close an agent |
| `s` | Settings |
| `t` | Next theme |
| `?` | Help |
| `q` | Quit, and stop every agent |

## Flags such as `--chrome`

The new agent form has an optional "Flags" step, for anything you would type after `claude`, such as
`--chrome` or `--model sonnet`. The agent keeps its flags when you pick the conversation up again.

To use the same flags every time, add them to the account's `command` in the settings file, like
`"command": "claude --chrome"`.

## Sessions in other tabs

Claude sessions you opened outside smiths appear in the list as `other tab`, with their status and
notifications. smiths cannot show their screen or type in them, because they belong to the other tab.

To work on one here, select it and press `enter`. smiths closes it in the other tab and resumes the
conversation in the panel. If it was working or waiting for an answer, that step is interrupted.
Flags you typed by hand in the other tab, such as `--model`, are not carried over.

Quitting smiths never closes sessions in other tabs. To hide them, turn off "Other tabs" in the
settings.

## Metrics

Under each agent, a bar fills up as the conversation grows, with the numbers beside it. `124k/367k`
means 124k tokens so far, and that Claude compacts the conversation at about 367k. It turns amber at
80% and red at 95%.

- The point where Claude compacts is an estimate, worked out from what Claude Code reports. It
  follows `/autocompact` and the other settings that move it. If you turned auto-compact off with
  `DISABLE_AUTO_COMPACT`, the bar goes to the end of the context window instead.
- `5h` and `7d` beside an account show how much of its 5-hour and weekly limits is used. Claude Code
  shares this for accounts signed in with a Claude plan, not for API billing.
- Sessions in other tabs show their tokens, without the bar.
- When the list gets long, only the selected agent and the ones above 80% keep their bar.

Claude Code gives these numbers only to a
[status line](https://code.claude.com/docs/en/statusline), so smiths takes that place. If you have
your own status line, it still shows. If you do not, Claude leaves that line empty and hides its
`? for shortcuts` hint. To avoid that, turn off "Metrics" in the settings and open the agent again.

## Settings

Press `s` in the panel to change other tabs, metrics, notifications, sound, animations and theme.
Changes apply at once.

For the rest, edit the settings file. `smiths config` prints its path. Changes to accounts, keys and the
sidebar width apply the next time you open smiths.

```json
{
  "accounts": [
    { "name": "Work", "command": "claude-work", "folders": ["~/code/company"] },
    { "name": "Personal", "command": "claude", "folders": [] }
  ],
  "theme": "rain",
  "motion": "full",
  "notifications": true,
  "sound": true,
  "other_tabs": true,
  "metrics": true,
  "toggle_key": "C-p",
  "next_key": "C-n",
  "sidebar_width": 34
}
```

- `folders`: folders that belong to an account. smiths asks first if you open one with another account.
- `motion`: `full`, `reduced` (only the spinners move) or `off`.
- `toggle_key`, `next_key`: a [tmux key name](https://man.openbsd.org/tmux.1#KEY_BINDINGS).

## Themes

`smiths theme` previews them, `smiths theme nebula` switches, and `random` picks one at each start.
Built in: `rain`, `bridge`, `robby`, `mono`, `nebula` and `daylight` (for light terminals).

To make your own, see [docs/themes.md](docs/themes.md).

## How it works

smiths starts a private tmux server, so your own tmux sessions and settings are never touched. Each
agent is the real Claude Code in its own pane. Its status comes from
[hooks](https://code.claude.com/docs/en/hooks) that smiths passes with `--settings`, so your Claude
settings files are never changed. No telemetry, and no dependencies beyond Python and tmux.

## Good to know

- Agents running in parallel use up your plan's limits in parallel too.
- Two agents in the same folder can overwrite each other's work. Say yes to the worktree question.
- `Cmd+Q` in your terminal closes smiths, and every agent with it.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Released under the [MIT license](LICENSE).

smiths is an independent project. It is not made or endorsed by Anthropic.
