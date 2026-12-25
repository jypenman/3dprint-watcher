#!/bin/bash
# Installs 3dprint-watcher into ~/.3dprint-watcher (its own Python environment; nothing system-wide).
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR="$HOME/.3dprint-watcher"

PY=""
for c in /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then PY="$(command -v "$c")"; break; fi
done
[ -z "$PY" ] && { echo "Need Python 3.9 or newer (brew install python)"; exit 1; }
echo "Using $PY ($("$PY" --version))"

mkdir -p "$HOME_DIR"
rm -rf "$HOME_DIR/app.new" && mkdir -p "$HOME_DIR/app.new"
cp -R "$SRC/print_watcher" "$SRC/tests" "$SRC/requirements.txt" "$HOME_DIR/app.new/"
rm -rf "$HOME_DIR/app" && mv "$HOME_DIR/app.new" "$HOME_DIR/app"

[ -d "$HOME_DIR/venv" ] || "$PY" -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/python" -m pip install -q --upgrade pip
"$HOME_DIR/venv/bin/python" -m pip install -q -r "$HOME_DIR/app/requirements.txt"

cat > "$HOME_DIR/3dprint-watcher" <<WRAP
#!/bin/bash
export PYTHONPATH="$HOME_DIR/app"
exec "$HOME_DIR/venv/bin/python" -m print_watcher "\$@"
WRAP
chmod +x "$HOME_DIR/3dprint-watcher"
[ -f "$HOME_DIR/config.toml" ] || cp "$SRC/config.example.toml" "$HOME_DIR/config.toml"

for BIN in /opt/homebrew/bin "$HOME/.local/bin"; do
  if [ -d "$BIN" ] && [ -w "$BIN" ]; then ln -sf "$HOME_DIR/3dprint-watcher" "$BIN/3dprint-watcher"; echo "Command: $BIN/3dprint-watcher"; break; fi
done

echo "Self-test:"
PYTHONPATH="$HOME_DIR/app" "$HOME_DIR/venv/bin/python" "$HOME_DIR/app/tests/run_tests.py"
echo
echo "Installed. Next:"
echo "  3dprint-watcher scan --dry-run     # see what it would do with files already there"
echo "  3dprint-watcher run                # watch in this Terminal window"
echo "  3dprint-watcher install-agent      # start it at every login"
