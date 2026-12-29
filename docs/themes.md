# Themes

A theme is one JSON file. Put yours in `~/.config/smiths/themes/`, named after the theme, and switch
with `smiths theme NAME`. It only has to list what it changes: everything else comes from `rain`.

```json
{
  "description": "Shown by 'smiths theme'.",
  "colors": {
    "gradient": ["#7dd3fc", "#fbbf77"],
    "accent": "#7dd3fc"
  },
  "icons": { "prompt": "➜" },
  "spinner": ["◜", "◠", "◝", "◞", "◡", "◟"]
}
```

## Colours

Write each one as `#rrggbb`. Use `null` for the terminal's own colour.

| Name | Used for |
| --- | --- |
| `gradient` | The logo and the name, as a list of one or more colours |
| `accent` | Keys, the open agent, popup borders, the rain |
| `text`, `muted` | Names, and everything secondary |
| `selection` | Background of the selected agent |
| `working`, `waiting`, `done`, `error` | Agent status |
| `branch`, `dirty` | Git branch, and the mark for uncommitted changes |
| `border` | The line between the sidebar and the agent |

## Icons

`prompt`, `starting`, `ready`, `waiting`, `done`, `error`, `closed` and `dirty`. Each icon and each
spinner frame is one character, one cell wide, so most emoji will not fit.

Made one you like? Add it to `src/smiths/themes/` and open a pull request.
