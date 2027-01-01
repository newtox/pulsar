import asyncio
import json
import os
import time
from pathlib import Path

import numpy as np

from .audio import SPEECH_LEVEL, LoudnessMatcher
from .config import save_config
from .devices import Player, Recorder, SoundError
from .i18n import tr
from .outputs import HeadphoneOutput, ListenOutput, ListenSource

CONFIG_FILE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "equinox" / "config.json"
# The devices still carry the name that Equinox had before.
NODE_PREFIX = "tuxmeeter_"
GAIN_MIN = -60.0
# The mixer plays the voice a moment later than it was recorded.
SPEECH_PAUSE = 0.3


class EquinoxError(SoundError):
    """Equinox is missing, or not set up the way a translation needs it."""


def socket_path():
    return Path(os.environ.get("TMPDIR") or "/tmp") / f"equinox-{os.getuid()}"


async def request(command, **arguments):
    """Sends a command to Equinox and returns its channels by key.

    Raises:
        EquinoxError: If Equinox isn't running, is too old or rejects the command.
    """
    try:
        reader, writer = await asyncio.open_unix_connection(socket_path(), limit=2**20)
    except OSError as e:
        raise EquinoxError(tr("Equinox isn't running.")) from e
    try:
        writer.write(json.dumps({"command": command, **arguments}).encode() + b"\n")
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), 3)
    except (OSError, TimeoutError) as e:
        raise EquinoxError(tr("Equinox doesn't answer.")) from e
    finally:
        writer.close()
    try:
        reply = json.loads(line)
    except ValueError as e:
        raise EquinoxError(tr("Equinox is too old. Version 0.10.0 or newer is needed.")) from e
    if not reply["ok"]:
        raise EquinoxError(reply["message"])
    return {channel["key"]: channel for channel in reply["channels"]}


def device_name(channels, bus):
    """An output as other programs list it, with the user's own name for it: Equinox-B1 · Main Mic."""
    name = channels.get(bus, {}).get("name", bus)
    return f"Equinox-{bus}" if name == bus else f"Equinox-{bus} · {name}"


def output_buses(channel):
    """The virtual outputs the channel is routed to, which other programs use as a microphone."""
    return [bus for bus in channel["routes"] if bus.startswith("B")]


def listen_sources(channels, voice_input):
    """The virtual inputs that Pulsar can listen to, with their names. The one that plays the own AI voice
    isn't among them, because it would be translated back.
    """
    return {key: channel["key"] if channel["name"] == key else f"{key} · {channel['name']}"
            for key, channel in channels.items() if key.startswith("V") and key != voice_input}


def read_config():
    try:
        return json.loads(CONFIG_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def headphones(channel):
    """The device on which the user hears the channel, or None for the default one. Playing there directly
    keeps the translation out of everything that others hear.
    """
    buses = [bus for bus in channel["routes"] if bus.startswith("A")] or ["A1"]
    outputs = read_config().get("buses", {})
    return next((outputs[bus]["device"] for bus in buses if outputs.get(bus, {}).get("device")), None)


async def restore_fader(cfg):
    """Puts the fader of the original back. Also works after a crash, because it's saved."""
    old = cfg["fader"]
    if not old:
        return
    channel = (await request("state")).get(old["channel"])
    # If the user moved it in the meantime, it stays there.
    if channel and abs(channel["gain"] - old["lowered"]) < 0.1:
        await request("gain", channel=old["channel"], db=old["gain"])
    cfg["fader"] = None
    save_config(cfg)


class EquinoxFader:
    """The fader of the channel that the original comes from."""

    def __init__(self, cfg, channel):
        self.cfg, self.channel = cfg, channel

    async def lower(self, db):
        gain = (await request("state"))[self.channel]["gain"]
        lowered = max(GAIN_MIN, gain - db)
        # Saved first, so a crash in between can't leave the channel quiet.
        self.cfg["fader"] = {"channel": self.channel, "gain": gain, "lowered": lowered}
        save_config(self.cfg)
        await request("gain", channel=self.channel, db=lowered)

    async def restore(self):
        await restore_fader(self.cfg)


class EquinoxOutput:
    """Takes the microphone off its outputs and plays the translation there instead. It uses a virtual input
    that no program needs. Without a running translation, Equinox works exactly as before.
    """

    def __init__(self, cfg):
        self.cfg = cfg
        self.microphone, self.voice_input = cfg["microphone"], cfg["voice_input"]
        self.matcher = LoudnessMatcher()
        self.headphones = HeadphoneOutput(self.matcher.voice)
        self.player = Player(NODE_PREFIX + self.voice_input.lower())
        self.monitor_sink = None
        self.translating = False
        self.last_speech = 0.0
        self.recorders = []

    async def open(self, on_voice):
        """Starts recording the microphone.

        Args:
            on_voice: Called with every block of samples, from another thread.

        Raises:
            EquinoxError: If Equinox isn't ready.
        """
        await self._restore_routes()
        channels = await request("state")
        for key in (self.microphone, self.voice_input):
            if key not in channels:
                raise EquinoxError(tr("The channel {key} is hidden in Equinox.", key=key))
        buses = output_buses(channels[self.microphone])
        if not buses:
            raise EquinoxError(tr("{key} isn't routed to B1, B2 or B3 in Equinox.", key=self.microphone))

        def on_block(samples):
            if np.sqrt(np.mean(samples**2)) > SPEECH_LEVEL:
                self.last_speech = time.monotonic()
            on_voice(samples)

        # The microphone is recorded directly, because its routes are off during a translation.
        self.recorders = [Recorder(self._find_source(), on_block),
                          Recorder(NODE_PREFIX + buses[0].lower(), self._measure)]
        for recorder in self.recorders:
            recorder.start()

    async def close(self):
        for recorder in self.recorders:
            recorder.stop()
        await self.headphones.end()
        await self.end()

    async def begin(self):
        """Switches the routes from the microphone to the translation.

        Raises:
            EquinoxError: If the microphone is muted, or Equinox can't be reached.
        """
        channels = await request("state")
        microphone = channels[self.microphone]
        if microphone["mute"]:
            raise EquinoxError(tr("{key} is muted in Equinox.", key=self.microphone))
        buses = output_buses(microphone)
        if self.cfg["output"] in buses:
            buses = [self.cfg["output"]]
        before = channels[self.voice_input]["routes"]
        # The default device may be the virtual input itself, and the others would hear everything twice.
        self.monitor_sink = headphones(channels[self.voice_input])
        self._remember({"microphone": self.microphone, "buses": buses,
                        "voice_input": self.voice_input, "voice_routes": before})
        self.translating = True
        self.player.start()
        for bus in before:
            await request("route", channel=self.voice_input, bus=bus, on=False)
        for bus in buses:
            await request("route", channel=self.microphone, bus=bus, on=False)
            await request("route", channel=self.voice_input, bus=bus, on=True)

    async def end(self):
        self.player.stop()
        try:
            await self._restore_routes()
        finally:
            self.translating = False

    def add_translation(self, samples):
        self.player.play(self.matcher.match(samples))

    def is_finished(self):
        return self.player.is_finished()

    def _measure(self, samples):
        """Listens to the finished voice, with the volume and effects that the others hear."""
        if not self.translating and time.monotonic() - self.last_speech < SPEECH_PAUSE:
            self.matcher.voice.update(samples)

    def _remember(self, routes):
        self.cfg["routes"] = routes
        save_config(self.cfg)

    async def _restore_routes(self):
        """Puts the routes back. Also works after a crash, because they are saved."""
        old = self.cfg["routes"]
        if not old:
            return
        for bus in old["buses"]:
            if bus not in old["voice_routes"]:
                await request("route", channel=old["voice_input"], bus=bus, on=False)
            await request("route", channel=old["microphone"], bus=bus, on=True)
        for bus in old["voice_routes"]:
            await request("route", channel=old["voice_input"], bus=bus, on=True)
        self._remember(None)

    def _find_source(self):
        source = read_config().get("inputs", {}).get(self.microphone, {}).get("device")
        if not source:
            raise EquinoxError(tr("No microphone is chosen for {key} in Equinox.", key=self.microphone))
        return source


class EquinoxMixer:
    """Works with the channels of Equinox, so nothing has to be changed in other programs."""

    # The setting that holds what to listen to.
    source_key = "listen_source"
    virtual_microphone = None

    def __init__(self, cfg):
        self.cfg = cfg
        self.channels = {}

    async def open(self):
        """Nothing to prepare: Equinox already has all devices."""

    async def close(self):
        pass

    async def refresh(self):
        """Raises:
            EquinoxError: If Equinox is gone.
        """
        self.channels = await request("state")

    async def restore(self):
        """Puts back what a crash left changed."""
        await restore_fader(self.cfg)

    def output(self):
        return EquinoxOutput(self.cfg)

    def outputs(self):
        """The outputs of the microphone by key, with their names."""
        microphone = self.channels.get(self.cfg["microphone"])
        return {bus: device_name(self.channels, bus) for bus in output_buses(microphone)} if microphone else {}

    def sources(self):
        """The channels that can be listened to, with their names."""
        return listen_sources(self.channels, self.cfg["voice_input"])

    async def listen(self, source, with_voice):
        """Opens a channel, and the headphones to play its translation on.

        Raises:
            EquinoxError: If Equinox isn't ready.
        """
        await restore_fader(self.cfg)
        await self.refresh()
        sources = self.sources()
        if not sources:
            raise EquinoxError(tr("Equinox needs a second virtual input to listen to."))
        if source not in sources:
            raise EquinoxError(tr("The channel {key} is hidden in Equinox.", key=source))
        channel, output = self.channels[source], None
        if with_voice:
            # The channel is recorded in front of its fader.
            output = ListenOutput(EquinoxFader(self.cfg, source), self.cfg["listen_original"], headphones(channel),
                                  10 ** (channel["gain"] / 20))
            output.begin()
        return ListenSource(f"{NODE_PREFIX}{source.lower()}.monitor", output)
