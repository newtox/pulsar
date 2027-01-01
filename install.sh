#!/usr/bin/env bash
set -e

SRC="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/.local/share/pulsar-translator"
BIN="$HOME/.local/bin/pulsar-translator"
DESKTOP="$HOME/.local/share/applications/io.github.newtox.pulsar.desktop"
ICON="$HOME/.local/share/icons/hicolor/256x256/apps/io.github.newtox.pulsar.png"

if [ "$1" = "--uninstall" ]; then
    pkill -f "python -m pulsar" 2>/dev/null || true
    rm -rf "$APP_DIR" "$BIN" "$DESKTOP" "$ICON" "$HOME/.config/autostart/io.github.newtox.pulsar.desktop"
    echo "Pulsar removed. Your settings are kept in ~/.config/pulsar"
    exit 0
fi

pkgs=()
command -v parec >/dev/null || pkgs+=(pulseaudio-utils)
python3 -c "import venv, ensurepip" 2>/dev/null || pkgs+=(python3-pip)

if [ ${#pkgs[@]} -gt 0 ]; then
    echo "Missing packages: ${pkgs[*]}"
    if command -v dnf >/dev/null; then
        sudo dnf install -y "${pkgs[@]}"
    else
        echo "Please install these packages with your package manager and run this script again."
        exit 1
    fi
fi

rm -rf "$APP_DIR"
mkdir -p "$APP_DIR" "$(dirname "$BIN")" "$(dirname "$DESKTOP")"
python3 -m venv "$APP_DIR"
"$APP_DIR/bin/python" -m pip install --quiet "$SRC"

cat > "$BIN" <<EOS
#!/bin/sh
exec "$APP_DIR/bin/python" -m pulsar "\$@"
EOS
chmod 755 "$BIN"

install -Dm644 "$SRC/data/pulsar.png" "$ICON"
sed "s|^Exec=.*|Exec=$BIN|" "$SRC/data/io.github.newtox.pulsar.desktop" > "$DESKTOP"

update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true

echo
echo "Done! Start Pulsar from your application menu or with: pulsar-translator"
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo "Note: ~/.local/bin is not in your PATH – use the full path $BIN." ;;
esac
