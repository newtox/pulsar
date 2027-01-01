import json
import os
import threading

from .accents import ACCENTS, DEFAULT_ACCENT
from .constants import CONFIG_DIR, CONFIG_FILE
from .languages import LANGUAGES

THEMES = ("dark", "light", "system")
MIN_SECONDS, MAX_SECONDS = 10, 600
DEFAULTS = {
    "theme": "dark", "accent": DEFAULT_ACCENT, "language": "", "window": None, "close_to_tray": True,
    "update_check": True, "skipped_version": "", "menu_entry_asked": False, "gemini_key": "",
    "spoken": "de", "target": "en", "seconds": 60, "microphone": "HW1", "voice_input": "V1",
    # The only output of the microphone that gets the translation, or empty for all of them.
    "output": "",
    # The routes in Equinox from before a translation, so they can be put back after a crash.
    "routes": None,
}
# The window and the translator save from different threads.
_lock = threading.Lock()


def system_language():
    """German on a German system, otherwise English."""
    language = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return "de" if language.startswith("de") else "en"


def normalize(data):
    """A complete config from what was saved. Values that don't fit are replaced by the defaults."""
    cfg = dict(DEFAULTS)
    if isinstance(data, dict):
        cfg.update({key: value for key, value in data.items()
                    if key in DEFAULTS and (DEFAULTS[key] is None or type(value) is type(DEFAULTS[key]))})
    allowed = {"theme": THEMES, "accent": ACCENTS, "spoken": LANGUAGES, "target": LANGUAGES,
               "seconds": range(MIN_SECONDS, MAX_SECONDS + 1)}
    for key, values in allowed.items():
        if cfg[key] not in values:
            cfg[key] = DEFAULTS[key]
    cfg["language"] = cfg["language"] or system_language()
    return cfg


def load_config():
    """Loads the config file, or the defaults if it's missing. A file that can't be read is kept as
    config.json.broken, because the next save would overwrite it.
    """
    try:
        text = CONFIG_FILE.read_text("utf-8")
    except OSError:
        return normalize({})
    try:
        return normalize(json.loads(text))
    except ValueError:
        CONFIG_FILE.replace(CONFIG_FILE.with_suffix(".json.broken"))
        return normalize({})


def save_config(cfg):
    """Saves the config, only readable by the user because it holds the Gemini key.
    Writes to a temporary file first, so a crash can't leave a half-written config.
    """
    with _lock:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        tmp.replace(CONFIG_FILE)
