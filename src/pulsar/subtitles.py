import time

NEW_LINE_SECONDS = 2.5
SUBTITLE_SECONDS = 6
MAX_SUBTITLE = 160


class Subtitles:
    """The latest words that somebody said. They disappear when nobody has spoken for a while."""

    def __init__(self):
        self.text = ""
        self.changed_at = 0.0

    def add(self, text):
        now = time.monotonic()
        if now - self.changed_at > NEW_LINE_SECONDS:
            self.text = ""
        self.text, self.changed_at = self.text + text, now
        if len(self.text) > MAX_SUBTITLE:
            self.text = self.text[-MAX_SUBTITLE:].partition(" ")[2]

    def current(self):
        return self.text.strip() if time.monotonic() - self.changed_at < SUBTITLE_SECONDS else ""
