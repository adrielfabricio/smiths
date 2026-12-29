# Contributing

Found a bug? Open an issue with your system, your terminal, and the output of `smiths --version`,
`tmux -V` and `claude --version`. For a large change, open an issue first, so we can agree on it
before you write the code.

## Making a change

There is nothing to build. Run your changes straight from the clone:

```sh
bin/smiths
```

Before you open a pull request:

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install ruff pytest
ruff check .
pytest
```

The tests in `tests/test_panel.py` drive the real panel in tmux, with `tests/fake_claude.py` in place of
Claude Code. They are skipped while smiths is open on your machine, so close it first.

## Where things are

| File in `src/smiths/` | What it does |
| --- | --- |
| `cli.py` | Commands, and starting the tmux server |
| `sidebar.py` | The main process: owns the agents, handles keys and alerts |
| `view.py` | Draws the sidebar, as pure functions |
| `scenes.py` | Launch animation and welcome screen |
| `hook.py` | Called by Claude Code on each event, and records the agent's status |
| `meter.py` | Called by Claude Code as its status line, and records tokens and plan limits |
| `accounts.py` | Finds the Claude accounts on the machine |
| `outside.py` | Sessions in other terminal tabs |
| `forms.py` | New agent, rename, settings and setup |
| `theme.py`, `themes/`, `logo.py` | Themes and the wordmark |
| `config.py` | Paths, settings and file helpers |
| `tmux.py`, `git.py`, `notify.py` | Talking to tmux, git and desktop notifications |
| `term.py`, `ansi.py` | Raw input, drawing and colours |

## Ground rules

- Standard library only.
- `hook.py` and `meter.py` must stay fast and never show an error: Claude Code runs them all the time.
- Never change a user's Claude settings files.

To add a theme, see [docs/themes.md](docs/themes.md). After a change to the look, run `python3 scripts/make_assets.py` to redraw the images. To rename the
project, run `python3 scripts/rename.py NEW_NAME`: it updates the code, the docs and the logo.
