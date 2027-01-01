import json
import os
import threading

from .accents import ACCENTS, DEFAULT_ACCENT
from .constants import CONFIG_FILE
from .languages import LANGUAGES

THEMES = ("dark", "light", "system")
MIN_SECONDS, MAX_SECONDS = 10, 600
DEFAULTS = {
    "theme": "dark", "accent": DEFAULT_ACCENT, "language": "", "window": None, "close_to_tray": True,
    "update_check": True, "skipped_version": "", "menu_entry_asked": False, "gemini_key": "",
    "spoken": "de", "target": "en", "seconds": 60, "microphone": "HW1", "voice_input": "V1",
    # Whether to work with the channels of Equinox. "auto" does if Equinox is installed.
    "mixer": "auto",
    # Without Equinox: the microphone, or empty for the default one of the system.
    "solo_microphone": "",
    # The only output of the microphone that gets the translation, or empty for all of them.
    "output": "",
    # Listening to others: a channel of Equinox, or a program without it. Empty means the first one there is.
    "listen_source": "", "listen_app": "", "listen_target": "de", "listen_output": "both",
    # How many dB the original gets quieter while the translation is spoken.
    "listen_original": 12,
    # The channel and its fader from before it was turned down, so it can be put back after a crash.
    "fader": None,
    # The routes in Equinox from before a translation, so they can be put back after a crash.
    "routes": None,
    # Whether the user hears the own translation too.
    "monitor": False,
    # The Twitch reward: how long it lasts, whether it's visible right now so it can be hidden after a crash,
    # and whether it has got its text field.
    "reward_seconds": 300, "reward_visible": False, "reward_asks": False,
}
MIXERS = ("auto", "equinox", "solo")
LISTEN_OUTPUTS = ("both", "voice", "subtitles")
ORIGINAL_STEPS = (0, 12, 60)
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
    allowed = {"theme": THEMES, "mixer": MIXERS, "accent": ACCENTS, "spoken": LANGUAGES, "target": LANGUAGES,
               "listen_target": LANGUAGES, "listen_output": LISTEN_OUTPUTS, "listen_original": ORIGINAL_STEPS,
               "seconds": range(MIN_SECONDS, MAX_SECONDS + 1),
               "reward_seconds": range(MIN_SECONDS, MAX_SECONDS + 1)}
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


def write_private(path, text):
    """Writes a file that only the user can read. It's complete before it replaces the old one,
    so a crash can't leave half of it.
    """
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        tmp.replace(path)


def save_config(cfg):
    """Saves the config, only readable by the user because it holds the Gemini key."""
    write_private(CONFIG_FILE, json.dumps(cfg, indent=2, ensure_ascii=False))
