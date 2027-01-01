"""Speaking and listening without Equinox, with devices that Pulsar creates itself."""
import asyncio
import contextlib
import os
import re

from .audio import LoudnessMatcher
from .devices import Player, Recorder, SoundError
from .i18n import tr
from .log import log
from .outputs import HeadphoneOutput, ListenOutput, ListenSource

PREFIX = "pulsar_"
MIX_SINK = PREFIX + "mix"
MICROPHONE = PREFIX + "mic"
MICROPHONE_LABEL = "Pulsar-Mic"
LISTEN_SINK = PREFIX + "listen"
LISTEN_LABEL = "Pulsar-Listen"
FOLLOW_SECONDS = 1
# The name of Pulsar's own playback, which must not be translated again.
OWN_APP = "pacat"

ENTRY = re.compile(r"\S.* #(\d+)")
FIELD = re.compile(r"\t(Name|Description|Sink|Owner Module): (.*)")
PROPERTY = re.compile(r'\t\t(\S+) = "(.*)"')


async def pactl(*arguments):
    """Runs pactl and returns what it prints.

    Raises:
        SoundError: If it isn't installed or reports an error.
    """
    try:
        process = await asyncio.create_subprocess_exec(
            "pactl", *arguments, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "LC_ALL": "C.UTF-8"})
    except OSError as e:
        raise SoundError(tr("pactl is missing. Install pulseaudio-utils.")) from e
    out, err = await process.communicate()
    if process.returncode:
        raise SoundError(tr("The sound system refuses: {error}", error=err.decode(errors="replace").strip()))
    return out.decode(errors="replace").strip()


def parse_listing(text):
    """Reads what pactl prints about devices or streams. Its JSON would be easier,
    but there every name with a letter like Ø or ü is only "(null)".
    """
    entries = []
    for line in text.splitlines():
        if match := ENTRY.fullmatch(line):
            entries.append({"index": int(match[1]), "name": "", "description": "", "sink": None,
                            "owner_module": None, "properties": {}})
        elif not entries:
            continue
        elif match := FIELD.fullmatch(line):
            key, value = match[1].lower().replace(" ", "_"), match[2]
            entries[-1][key] = None if value == "n/a" else int(value) if key == "sink" else value
        elif match := PROPERTY.fullmatch(line):
            entries[-1]["properties"][match[1]] = re.sub(r"\\(.)", r"\1", match[2])
    return entries


async def listing(kind):
    """Everything of one kind, e.g. sources."""
    return parse_listing(await pactl("list", kind))


async def own_modules():
    """The indexes of all loaded modules that belong to Pulsar."""
    rows = [line.split("\t") for line in (await pactl("list", "modules", "short")).splitlines()]
    return [row[0] for row in rows if len(row) > 2 and PREFIX in row[2]]


async def load_sink(name, label):
    return await pactl("load-module", "module-null-sink", f"sink_name={name}", "rate=48000", "channels=2",
                       f"sink_properties=device.description={label}")


async def load_loop(source, sink):
    """Plays a source on a sink all the time."""
    module = await pactl("load-module", "module-loopback", f"source={source}", f"sink={sink}", "latency_msec=30",
                         "source_dont_move=true")
    # The sound system may remember how a similar stream was left behind.
    await control_loop(module, "set-sink-input-mute", "0")
    await control_loop(module, "set-sink-input-volume", "100%")
    return module


async def control_loop(module, command, value):
    """Changes the volume of a loop.

    Raises:
        SoundError: If the loop is gone.
    """
    for stream in await listing("sink-inputs"):
        if stream["owner_module"] == module:
            await pactl(command, str(stream["index"]), value)
            return
    raise SoundError(tr("The connection to Pulsar's own device is gone."))


async def unload(modules):
    """Unloads modules, unless they are gone already. Their numbers may belong to another program then."""
    for module in set(modules) & set(await own_modules()):
        with contextlib.suppress(SoundError):
            await pactl("unload-module", module)


def app_name(stream):
    """The name of the program that plays a stream, or None for streams that no program plays."""
    properties = stream["properties"]
    name = properties.get("application.name") or properties.get("application.process.binary")
    return None if name == OWN_APP or stream["owner_module"] is not None else name


class SoloOutput:
    """Passes the microphone on to Pulsar-Mic, and replaces it there with the translation."""

    # The user hears the own translation on the default device.
    monitor_sink = None

    def __init__(self, mixer):
        self.mixer = mixer
        self.matcher = LoudnessMatcher()
        self.headphones = HeadphoneOutput(self.matcher.voice)
        self.player = Player(MIX_SINK)
        self.microphone = None
        self.recorder = None
        self.loop = None
        self.muted = False

    async def open(self, on_voice):
        """Starts recording the microphone.

        Args:
            on_voice: Called with every block of samples, from another thread.

        Raises:
            SoundError: If the microphone isn't there.
        """
        self.microphone = await self.mixer.find_microphone()

        def on_block(samples):
            self.matcher.voice.update(samples)
            on_voice(samples)

        self.loop = await load_loop(self.microphone, MIX_SINK)
        self.recorder = Recorder(self.microphone, on_block)
        self.recorder.start()

    async def close(self):
        if self.recorder:
            self.recorder.stop()
        self.player.stop()
        await self.headphones.end()
        if self.loop:
            loop, self.loop = self.loop, None
            await unload([loop])

    async def begin(self):
        """Takes the own voice off Pulsar-Mic.

        Raises:
            SoundError: If the microphone is muted or gone.
        """
        if (await pactl("get-source-mute", self.microphone)).endswith("yes"):
            raise SoundError(tr("Your microphone is muted."))
        self.muted = True
        await control_loop(self.loop, "set-sink-input-mute", "1")
        self.player.start()

    async def end(self):
        self.player.stop()
        if self.muted:
            await control_loop(self.loop, "set-sink-input-mute", "0")
            self.muted = False

    def add_translation(self, samples):
        self.player.play(self.matcher.match(samples))

    def is_finished(self):
        return self.player.is_finished()


class LoopFader:
    """Turns down the loop that lets the user hear the original."""

    def __init__(self, loop):
        self.loop = loop

    async def lower(self, db):
        # The volume of PulseAudio is cubic. At 60 dB, nothing is meant to be left.
        percent = 0 if db >= 60 else 100 * 10 ** (-db / 60)
        await control_loop(self.loop, "set-sink-input-volume", f"{percent:.1f}%")

    async def restore(self):
        await control_loop(self.loop, "set-sink-input-volume", "100%")


class AppSource(ListenSource):
    """Leads the sound of one program through a device of its own. That separates it from everything else,
    and the user keeps hearing it on the device it had before.
    """

    def __init__(self, app, device, output, modules, sink):
        super().__init__(device, output)
        self.app, self.modules, self.sink = app, modules, sink
        # The sinks that the streams were on before, by the index of the stream.
        self.moved = {}
        self.fixed = set()
        self.following = asyncio.create_task(self._follow())

    async def close(self):
        self.following.cancel()
        await asyncio.wait([self.following])
        try:
            await super().close()
        finally:
            for stream in await self._streams():
                with contextlib.suppress(SoundError):
                    await pactl("move-sink-input", str(stream["index"]), self.moved.get(stream["index"], self.sink))
            await unload(self.modules)

    async def _streams(self):
        return [stream for stream in await listing("sink-inputs") if app_name(stream) == self.app]

    async def _follow(self):
        """Programs open a new stream for every video or call, so it has to keep looking."""
        while True:
            try:
                sinks = {sink["index"]: sink["name"] for sink in await listing("sinks")}
                for stream in await self._streams():
                    index, sink = stream["index"], sinks.get(stream["sink"], self.sink)
                    if sink != LISTEN_SINK and index not in self.fixed:
                        await self._move(index, sink)
            except SoundError as e:
                log.warning("Listening: %s", e)
            await asyncio.sleep(FOLLOW_SECONDS)

    async def _move(self, index, sink):
        try:
            await pactl("move-sink-input", str(index), LISTEN_SINK)
            self.moved[index] = sink
        except SoundError:
            # Some programs don't let their sound be moved.
            self.fixed.add(index)


class SoloMixer:
    """Works without Equinox: others hear the microphone Pulsar-Mic, and listening separates a single program."""

    # The setting that holds what to listen to.
    source_key = "listen_app"
    virtual_microphone = MICROPHONE_LABEL

    def __init__(self, cfg):
        self.cfg = cfg
        self.modules = []
        self.speaking = None
        self.microphones = {}
        self.apps = {}

    async def open(self):
        """Creates Pulsar-Mic, unless it's still there.

        Raises:
            SoundError: If that isn't possible.
        """
        if self.modules and set(self.modules) <= set(await own_modules()):
            return
        # Left behind by a crash.
        for module in await own_modules():
            await pactl("unload-module", module)
        sink = await load_sink(MIX_SINK, "Pulsar-Mix")
        self.modules = [sink, await pactl("load-module", "module-remap-source", f"source_name={MICROPHONE}",
                                          f"master={MIX_SINK}.monitor",
                                          f"source_properties=device.description={MICROPHONE_LABEL}")]

    async def close(self):
        modules, self.modules = self.modules, []
        with contextlib.suppress(SoundError):
            await unload(modules)

    async def refresh(self):
        """Looks which microphones and programs there are.

        Raises:
            SoundError: If Pulsar's own devices or the microphone are gone.
        """
        self.microphones = {source["name"]: source["description"] for source in await listing("sources")
                            if not source["name"].startswith(PREFIX) and not source["name"].endswith(".monitor")}
        names = sorted({name for stream in await listing("sink-inputs") if (name := app_name(stream))}, key=str.lower)
        self.apps = {name: name for name in names}
        needed = {*self.modules, *([self.speaking.loop] if self.speaking and self.speaking.loop else [])}
        if not needed <= set(await own_modules()):
            raise SoundError(tr("The microphone is gone."))

    async def restore(self):
        """Nothing outlives a crash but the devices, and open() removes those."""

    def output(self):
        self.speaking = SoloOutput(self)
        return self.speaking

    def outputs(self):
        return {MICROPHONE: MICROPHONE_LABEL}

    def sources(self):
        """The programs that can be listened to. The chosen one stays in the list while it's silent."""
        chosen = self.cfg[self.source_key]
        return {**self.apps, **({chosen: chosen} if chosen else {})}

    async def find_microphone(self):
        """The chosen microphone, or the default one of the system.

        Raises:
            SoundError: If it isn't there.
        """
        await self.refresh()
        name = self.cfg["solo_microphone"]
        if name:
            if name not in self.microphones:
                raise SoundError(tr("The chosen microphone isn't connected."))
            return name
        name = await pactl("get-default-source")
        if name in self.microphones:
            return name
        if not self.microphones:
            raise SoundError(tr("There is no microphone."))
        # Somebody made Pulsar-Mic the default, which would only hear itself.
        return next(iter(self.microphones))

    async def listen(self, source, with_voice):
        """Separates a program from the other sounds. It doesn't have to play yet.

        Raises:
            SoundError: If there's nothing to listen to, or the devices can't be created.
        """
        if not source:
            raise SoundError(tr("No program plays sound. Start one first."))
        sink = await pactl("get-default-sink")
        modules = [await load_sink(LISTEN_SINK, LISTEN_LABEL)]
        try:
            modules.append(await load_loop(f"{LISTEN_SINK}.monitor", sink))
        except SoundError:
            await unload(modules)
            raise
        output = None
        if with_voice:
            output = ListenOutput(LoopFader(modules[1]), self.cfg["listen_original"], sink)
            output.begin()
        return AppSource(source, f"{LISTEN_SINK}.monitor", output, modules, sink)
