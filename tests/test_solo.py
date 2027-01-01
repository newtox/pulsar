import asyncio

import pytest
from PySide6 import QtWidgets

from conftest import FakePlayer, FakeRecorder, wait_for
from pulsar import equinox, solo
from pulsar.devices import SoundError
from pulsar.ui.channels import MicrophoneDialog
from test_engine import get, live


class FakePulse:
    """A sound system with two microphones, two sinks, Firefox and Discord, as pactl shows it."""

    def __init__(self):
        self.sinks = {1: "headset", 2: "speakers"}
        self.sources = ["rode", "webcam", "headset.monitor"]
        self.muted_source = False
        self.streams = {}
        self.modules = {"7": "module-alsa-card"}
        self.next_index = 10
        for name in ("Firefox", "Discord", "pacat"):
            self.play(name)

    def play(self, name, sink=1, module=None):
        self.next_index += 1
        self.streams[self.next_index] = {
            "index": self.next_index, "sink": sink, "mute": False, "volume": "100%", "owner_module": module,
            "properties": {"application.name": name} if name else {}}
        return self.next_index

    def stream(self, name):
        return next(s for s in self.streams.values() if s["properties"].get("application.name") == name)

    def sink_of(self, name):
        return self.sinks[self.stream(name)["sink"]]

    def loop(self, source):
        """The stream with which a source is played all the time."""
        module = next(index for index, text in self.modules.items() if f"source={source} " in text)
        return next(s for s in self.streams.values() if s["owner_module"] == module)

    def devices(self):
        return [name for name in (*self.sinks.values(), *self.sources) if name.startswith("pulsar")]

    async def pactl(self, command, *args):
        if command == "list" and args[0] != "modules":
            return "\n\n".join({
                "sink-inputs": [
                    f"Sink Input #{index}\n\tDriver: PipeWire\n\tOwner Module: {s['owner_module'] or 'n/a'}\n"
                    f"\tSink: {s['sink']}\n\tProperties:\n" + "\n".join(
                        f'\t\t{key} = "{value}"' for key, value in s["properties"].items())
                    for index, s in self.streams.items()],
                "sinks": [f"Sink #{index}\n\tName: {name}" for index, name in self.sinks.items()],
                "sources": [f"Source #{index}\n\tName: {name}\n\tDescription: {name.title()}"
                            for index, name in enumerate(self.sources)]}[args[0]])
        if command == "list":
            return "\n".join(f"{index}\t{text.split()[0]}\t{text}" for index, text in self.modules.items())
        if command == "load-module":
            return self._load(" ".join(args))
        if command == "unload-module":
            self._unload(args[0])
        elif command == "move-sink-input":
            sink = next(index for index, name in self.sinks.items() if name == args[1])
            self.streams[int(args[0])]["sink"] = sink
        elif command == "set-sink-input-mute":
            self.streams[int(args[0])]["mute"] = args[1] == "1"
        elif command == "set-sink-input-volume":
            self.streams[int(args[0])]["volume"] = args[1]
        return {"get-default-sink": "headset", "get-default-source": "rode",
                "get-source-mute": "Mute: yes" if self.muted_source else "Mute: no"}.get(command, "")

    def _load(self, text):
        self.next_index += 1
        module = str(self.next_index)
        self.modules[module] = text + " "
        values = dict(word.split("=", 1) for word in text.split()[1:])
        if "sink_name" in values:
            self.sinks[self.next_index] = values["sink_name"]
        elif "source_name" in values:
            self.sources.append(values["source_name"])
        else:
            self.play("", next(index for index, name in self.sinks.items() if name == values["sink"]), module)
        return module

    def _unload(self, module):
        text = self.modules.pop(module)
        gone = self.sinks.pop(int(module), None)
        if "module-remap-source" in text:
            self.sources.remove("pulsar_mic")
        self.streams = {index: s for index, s in self.streams.items() if s["owner_module"] != module}
        for stream in self.streams.values():
            if gone and stream["sink"] == int(module):
                stream["sink"] = 1


@pytest.fixture
def pulse(monkeypatch):
    fake = FakePulse()
    monkeypatch.setattr(solo, "pactl", fake.pactl)
    monkeypatch.setattr(solo, "FOLLOW_SECONDS", 0.05)
    return fake


@pytest.fixture
def alone(pulse, cfg, engine, monkeypatch, tmp_path):
    """The engine on a computer without Equinox."""
    monkeypatch.setattr(equinox, "CONFIG_FILE", tmp_path / "missing.json")
    engine.reconnect()
    wait_for(lambda: engine.state()["virtual_microphone"] and "pulsar_mic" in engine.state()["outputs"])
    return engine


def test_others_choose_pulsar_mic(alone, pulse, cfg):
    assert alone.state()["outputs"] == {"pulsar_mic": "Pulsar-Mic"}
    assert alone.state()["virtual_microphone"] == "Pulsar-Mic"
    assert sorted(pulse.devices()) == ["pulsar_mic", "pulsar_mix"] and not pulse.loop("rode")["mute"]
    get(alone, "/api/start")
    wait_for(lambda: live(alone) and FakePlayer.played)
    assert pulse.loop("rode")["mute"] and {sink for sink, _ in FakePlayer.played} == {"pulsar_mix"}
    get(alone, "/api/stop")
    wait_for(lambda: not alone.is_running() and not pulse.loop("rode")["mute"])
    alone.shut_down()
    assert pulse.devices() == [] and list(pulse.modules) == ["7"]


def test_a_test_leaves_the_microphone_on(alone, pulse):
    get(alone, "/api/test")
    wait_for(lambda: live(alone) and FakePlayer.played)
    assert not pulse.loop("rode")["mute"] and {sink for sink, _ in FakePlayer.played} == {None}


def test_hearing_yourself(alone, pulse):
    alone.call(alone.set_monitor, True)
    alone.call(alone.translate, "ja", 60)
    wait_for(lambda: {sink for sink, _ in list(FakePlayer.played)} == {"pulsar_mix", None})


def test_muted_microphone(alone, pulse):
    pulse.muted_source = True
    get(alone, "/api/start")
    wait_for(lambda: alone.state()["error"] == "Your microphone is muted.")
    assert not pulse.loop("rode")["mute"]


def test_another_microphone_keeps_the_device(alone, pulse, cfg):
    modules = [index for index, text in pulse.modules.items() if "pulsar_mic" in text]
    cfg["solo_microphone"] = "webcam"
    alone.reconnect()
    wait_for(lambda: FakeRecorder.sources[-1] == "webcam" and alone.state()["state"] == "idle")
    # Discord would lose a microphone that disappears.
    assert [index for index, text in pulse.modules.items() if "pulsar_mic" in text] == modules
    assert "source=webcam " in " ".join(pulse.modules.values()) and "source=rode " not in " ".join(
        pulse.modules.values())
    cfg["solo_microphone"] = "gone"
    alone.reconnect()
    wait_for(lambda: alone.state()["error"] == "The chosen microphone isn't connected.")


def test_devices_come_back_after_a_restart_of_the_sound(alone, pulse):
    for module in [index for index, text in pulse.modules.items() if "pulsar" in text]:
        pulse._unload(module)
    wait_for(lambda: sorted(pulse.devices()) == ["pulsar_mic", "pulsar_mix"] and alone.state()["state"] == "idle")


def test_listening_to_one_program(alone, pulse, cfg, monkeypatch):
    wait_for(lambda: alone.sources() == {"Discord": "Discord", "Firefox": "Firefox"})
    cfg["listen_app"] = "Firefox"
    monkeypatch.setattr(FakePlayer, "is_finished", lambda self: False)
    get(alone, "/api/listen?to=on")
    wait_for(lambda: pulse.sink_of("Firefox") == "pulsar_listen" and alone.subtitles())
    assert pulse.sink_of("Discord") == "headset" and FakeRecorder.sources[-1] == "pulsar_listen.monitor"
    assert alone.state()["listen_text"] == "Translating Firefox"
    wait_for(lambda: pulse.loop("pulsar_listen.monitor")["volume"] == "63.1%")
    monkeypatch.setattr(FakePlayer, "is_finished", lambda self: True)
    wait_for(lambda: pulse.loop("pulsar_listen.monitor")["volume"] == "100%")
    # A new tab on other speakers is separated too, and returns to where it was.
    del pulse.streams[pulse.stream("Firefox")["index"]]
    pulse.play("Firefox", sink=2)
    wait_for(lambda: pulse.sink_of("Firefox") == "pulsar_listen")
    get(alone, "/api/listen?to=off")
    wait_for(lambda: not alone.state()["listening"])
    assert pulse.sink_of("Firefox") == "speakers" and "pulsar_listen" not in pulse.devices()


def test_a_silent_program_stays_in_the_list(alone, pulse, cfg):
    cfg["listen_app"] = "Steam"
    wait_for(lambda: "Steam" in alone.sources())
    get(alone, "/api/listen?to=on")
    wait_for(lambda: alone.state()["listen_text"] in ("Listening to Steam", "Translating Steam"))
    cfg["listen_app"] = ""
    get(alone, "/api/listen?to=off")
    pulse.streams = {index: s for index, s in pulse.streams.items() if s["owner_module"]}
    wait_for(lambda: not alone.state()["listening"] and not alone.sources())
    get(alone, "/api/listen?to=on")
    wait_for(lambda: "No program" in (alone.state()["listen_error"] or ""))


def test_switching_to_equinox_removes_the_devices(alone, pulse, cfg, monkeypatch, tmp_path):
    get(alone, "/api/listen?to=on")
    wait_for(lambda: "pulsar_listen" in pulse.devices())
    monkeypatch.setattr(equinox, "CONFIG_FILE", tmp_path / "equinox.json")
    cfg["mixer"] = "equinox"
    alone.reconnect()
    wait_for(lambda: alone.state()["virtual_microphone"] is None and alone.state()["state"] == "idle")
    assert pulse.devices() == [] and not alone.state()["listening"]


def test_leftovers_of_a_crash_are_removed(pulse, cfg):
    async def crash_and_start():
        await solo.load_sink(solo.MIX_SINK, "Pulsar-Mix")
        mixer = solo.SoloMixer(cfg)
        await mixer.open()
        return mixer

    mixer = asyncio.run(crash_and_start())
    assert len([text for text in pulse.modules.values() if "sink_name=pulsar_mix" in text]) == 1
    assert set(mixer.modules) < set(pulse.modules) and "7" in pulse.modules


def test_missing_pactl(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(SoundError, match="pulseaudio-utils"):
        asyncio.run(solo.pactl("info"))


def test_microphone_dialog(cfg):
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    cfg["solo_microphone"] = "gone"
    dialog = MicrophoneDialog(None, {"rode": "RØDE NT-USB+"}, cfg)
    assert [dialog.microphone.itemData(i) for i in range(3)] == ["", "rode", "gone"]
    assert dialog.microphone.currentData() == "gone"


def test_names_with_special_letters():
    text = """Source #58
\tState: RUNNING
\tName: alsa_input.usb-RODE
\tDescription: RØDE NT-USB+ Mono
\tOwner Module: 4294967295
\tVolume: mono: 65536 / 100% / 0.00 dB
\t        balance 0.00

Sink Input #91
\tOwner Module: n/a
\tSink: 47
\tProperties:
\t\tapplication.name = "Müsik \\"Böx\\""
\t\tmedia.name = "Sink #3"
"""
    source, stream = solo.parse_listing(text)
    assert (source["index"], source["description"]) == (58, "RØDE NT-USB+ Mono")
    assert (stream["sink"], stream["owner_module"], solo.app_name(stream)) == (47, None, 'Müsik "Böx"')
