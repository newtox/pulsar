import os
from pathlib import Path

APP_NAME = "Pulsar"
# The code editor Pulsar already uses the plain name for its command, its icon and its menu entry.
APP_ID = "io.github.newtox.pulsar"
COMMAND = "pulsar-translator"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "pulsar"
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "pulsar" / "pulsar.log"
RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
RESOURCES = Path(__file__).resolve().parent / "resources"
WEB_DIR = Path(__file__).resolve().parent / "web"
PORT = 8765
