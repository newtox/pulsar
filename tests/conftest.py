import asyncio
import contextlib
import copy
import json
import os
import socket
import threading
import time
import types

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pulsar import config, equinox, listener, outputs, solo, translator  # noqa: E402
from pulsar.engine import Engine  # noqa: E402

CHANNELS = [
    {"key": "HW1", "name": "Rode", "mute": False, "routes": ["B1", "B2"]},
    {"key": "V1", "name": "System Audio", "mute": False, "routes": ["A1"]},
    {"key": "V2", "name": "Discord", "mute": False, "gain": -3.0, "routes": ["A1", "B2"]},
    {"key": "B1", "name": "Main Mic", "mute": False},
    {"key": "B2", "name": "B2", "mute": False},
]


def wait_for(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("nothing happened")


class FakeEquinox:
    """Listens on a socket like Equinox and switches its routes."""

    def __init__(self, path):
        self.path = path
        self.channels = copy.deepcopy(CHANNELS)
        self.sock = None

    def start(self):
        self.path.unlink(missing_ok=True)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(self.path))
        self.sock.listen(8)
        self.thread = threading.Thread(target=self._serve, args=(self.sock,), daemon=True)
        self.thread.start()

    def stop(self):
        self.sock.shutdown(socket.SHUT_RDWR)
        # Otherwise the thread could take a connection from the next test.
        self.thread.join()
        self.sock.close()
        self.path.unlink(missing_ok=True)

    def channel(self, key):
        return next(channel for channel in self.channels if channel["key"] == key)

    def routes(self):
        return {key: sorted(self.channel(key)["routes"]) for key in ("HW1", "V1")}

    def _serve(self, sock):
        while True:
            try:
                conn, _ = sock.accept()
            except OSError:
                return
            with conn, conn.makefile("rb") as lines:
                line = lines.readline()
                if not line:
                    # Pulsar quit before it asked anything.
                    continue
                request = json.loads(line)
                if request["command"] == "route":
                    routes = self.channel(request["channel"])["routes"]
                    if request["on"] and request["bus"] not in routes:
                        routes.append(request["bus"])
                    elif not request["on"] and request["bus"] in routes:
                        routes.remove(request["bus"])
                elif request["command"] == "gain":
                    self.channel(request["channel"])["gain"] = request["db"]
                conn.sendall(json.dumps({"ok": True, "channels": self.channels}).encode() + b"\n")


class FakeRecorder:
    """A microphone that hears a voice all the time, unless it's quiet."""

    level = 0.2
    sources = []

    def __init__(self, source, callback):
        self.sources.append(source)
        self.callback = callback
        self.stopped = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.stopped.set()

    def _run(self):
        while not self.stopped.wait(0.01):
            self.callback(np.full(480, self.level, dtype=np.float32))


class FakePlayer:
    played = []

    def __init__(self, sink=None):
        self.sink = sink

    def start(self):
        pass

    def stop(self):
        pass

    def play(self, samples):
        self.played.append((self.sink, samples))

    def is_finished(self):
        return True


class FakeSession:
    """Answers every chunk it hears with a transcript and some speech."""

    go_away = None

    def __init__(self):
        self.heard = asyncio.Queue()

    async def send_realtime_input(self, audio):
        await self.heard.put(audio.data)

    async def receive(self):
        await self.heard.get()
        speech = (np.ones(2400) * 3000).astype("<i2").tobytes()
        words = types.SimpleNamespace(text="Hello ")
        part = types.SimpleNamespace(inline_data=types.SimpleNamespace(data=speech))
        yield types.SimpleNamespace(go_away=self.go_away, server_content=types.SimpleNamespace(
            input_transcription=types.SimpleNamespace(text="Hallo "), output_transcription=words,
            model_turn=types.SimpleNamespace(parts=[part])))


@pytest.fixture
def mixer(tmp_path, monkeypatch):
    fake = FakeEquinox(tmp_path / "equinox")
    monkeypatch.setattr(equinox, "socket_path", lambda: fake.path)
    devices = {"inputs": {"HW1": {"device": "rode"}}, "buses": {"A1": {"device": "headset"}}}
    (tmp_path / "equinox.json").write_text(json.dumps(devices))
    monkeypatch.setattr(equinox, "CONFIG_FILE", tmp_path / "equinox.json")
    fake.start()
    yield fake
    with contextlib.suppress(OSError):
        fake.stop()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config" / "config.json")
    return config.normalize({"gemini_key": "key", "update_check": False, "language": "en"})


@pytest.fixture
def engine(cfg, mixer, monkeypatch):
    """The engine with a fake Equinox, sound and Gemini, on a free port."""
    monkeypatch.setattr(equinox, "Recorder", FakeRecorder)
    monkeypatch.setattr(listener, "Recorder", FakeRecorder)
    monkeypatch.setattr(solo, "Recorder", FakeRecorder)
    for module in (equinox, outputs, solo):
        monkeypatch.setattr(module, "Player", FakePlayer)
    monkeypatch.setattr(FakePlayer, "played", [])

    @contextlib.asynccontextmanager
    async def connect(key, language):
        yield FakeSession()

    monkeypatch.setattr(translator, "connect", connect)
    monkeypatch.setattr(listener, "connect", connect)
    monkeypatch.setattr("pulsar.engine.RETRY_SECONDS", 0.1)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    engine = Engine(cfg, port)
    engine.start()
    wait_for(lambda: engine.state()["state"] == "idle")
    yield engine
    engine.shut_down()
