#!/bin/sh
# Links the smiths command into ~/.local/bin, straight from this clone.
set -eu

name=smiths
here=$(cd "$(dirname "$0")" && pwd)
target="$HOME/.local/bin/$name"

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  echo "$name needs Python 3.9 or newer." >&2
  exit 1
fi
if [ -e "$target" ] && [ ! -L "$target" ]; then
  echo "$target already exists and is not a link. Move it away first." >&2
  exit 1
fi

mkdir -p "$HOME/.local/bin"
chmod +x "$here/bin/$name"
ln -sfn "$here/bin/$name" "$target"
echo "Installed: $target"

command -v tmux >/dev/null 2>&1 || echo "Next: install tmux (macOS: brew install tmux)."
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "Next: add ~/.local/bin to your PATH." ;;
esac
echo "Then run: $name"
