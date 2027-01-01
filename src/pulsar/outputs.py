import asyncio
import contextlib
import time

from .audio import LoudnessMatcher
from .devices import Player, SoundError

# The original stays quiet in the short pauses between two sentences.
DUCK_SECONDS = 0.7
DUCK_INTERVAL = 0.1


class HeadphoneOutput:
    """Plays a test on the default device. Everybody else keeps hearing the own voice."""

    def __init__(self, voice_loudness):
        self.matcher = LoudnessMatcher(voice_loudness)
        self.player = Player()

    async def begin(self):
        self.player.start()

    async def end(self):
        self.player.stop()

    def add_translation(self, samples):
        self.player.play(self.matcher.match(samples))

    def is_finished(self):
        return self.player.is_finished()


class MonitoredOutput:
    """Lets the user hear the translation that the others get. This can be switched at any time."""

    def __init__(self, cfg, output):
        self.cfg, self.output = cfg, output
        self.matcher = LoudnessMatcher(output.matcher.voice)
        self.player = None
        self.active = False

    def update(self):
        """Applies the setting."""
        wanted = self.active and self.cfg["monitor"]
        if wanted and not self.player:
            self.player = Player(self.output.monitor_sink)
            self.player.start()
        elif self.player and not wanted:
            self.player.stop()
            self.player = None

    async def begin(self):
        await self.output.begin()
        self.active = True
        self.update()

    async def end(self):
        self.active = False
        self.update()
        await self.output.end()

    def add_translation(self, samples):
        self.output.add_translation(samples)
        if self.player:
            self.player.play(self.matcher.match(samples))

    def is_finished(self):
        return self.output.is_finished() and (self.player is None or self.player.is_finished())


class ListenOutput:
    """Plays what others say in the user's language, and turns the original down meanwhile."""

    def __init__(self, fader, lower_by, sink=None, volume=1.0):
        """
        Args:
            fader: Turns the original down with lower(db) and back up with restore().
            lower_by: How many dB quieter the original gets, or 0 to leave it alone.
            sink: The device to play on, or None for the default one.
            volume: How loud the user hears the original, compared to the recording.
        """
        self.fader, self.lower_by, self.volume = fader, lower_by, volume
        self.player = Player(sink)
        self.matcher = LoudnessMatcher()
        self.ducking = None

    def begin(self):
        self.player.start()
        if self.lower_by:
            self.ducking = asyncio.create_task(self._duck())

    async def end(self):
        """Raises:
            SoundError: If the original couldn't be turned up again.
        """
        self.player.stop()
        if self.ducking:
            self.ducking.cancel()
            await asyncio.wait([self.ducking])
            await self.fader.restore()

    def on_original(self, samples):
        self.matcher.voice.update(samples * self.volume)

    def add_translation(self, samples):
        self.player.play(self.matcher.match(samples))

    def is_finished(self):
        return self.player.is_finished()

    async def _duck(self):
        spoken_at = -DUCK_SECONDS
        lowered = False
        while True:
            if not self.player.is_finished():
                spoken_at = time.monotonic()
            speaks = time.monotonic() - spoken_at < DUCK_SECONDS
            # The mixer may be restarting. The translation goes on without it.
            with contextlib.suppress(SoundError):
                if speaks and not lowered:
                    await self.fader.lower(self.lower_by)
                    lowered = True
                elif lowered and not speaks:
                    await self.fader.restore()
                    lowered = False
            await asyncio.sleep(DUCK_INTERVAL)


class ListenSource:
    """What a mixer opens to listen to: the device to record, and where the translation is played."""

    def __init__(self, device, output):
        self.device, self.output = device, output

    async def close(self):
        """Raises:
            SoundError: If something couldn't be put back.
        """
        if self.output:
            await self.output.end()
