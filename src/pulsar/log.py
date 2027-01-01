import contextlib
import logging
from logging.handlers import RotatingFileHandler

from .constants import LOG_FILE

log = logging.getLogger("pulsar")


def start_log():
    """Writes down when connections come and go, to find out what happened after a gap.
    What was said never ends up in it.
    """
    log.setLevel(logging.INFO)
    # Without a writable folder, everything else still works.
    with contextlib.suppress(OSError):
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(LOG_FILE, maxBytes=200_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(handler)
