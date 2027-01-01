import asyncio
import contextlib

import numpy as np
import pytest

from conftest import FakePlayer, FakeRecorder, FakeSession, wait_for
from pulsar import listener
from pulsar.listener import LEAD_BLOCKS, TAIL_BLOCKS, SpeechGate
from pulsar.subtitles import Subtitles
from test_engine import get, live

LOUD, QUIET = np.full(480, 0.2, dtype=np.float32), np.zeros(480, dtype=np.float32)


@pytest.fixture
def sessions(engine, monkeypatch):
    """Counts the connections to Gemini, with a list of what the next ones do."""
    opened = []

    @contextlib.asynccontextmanager
    async def connect(key, language):
        opened.append(language)
        if connect.error:
            raise connect.error
        yield FakeSession()

    connect.error = None
    monkeypatch.setattr(listener, "connect", connect)
    opened_by = type("Sessions", (), {"opened": opened, "connect": connect})
    return opened_by


def test_others_are_translated_on_the_headphones(engine, cfg, mixer):
    assert get(engine, "/api/listen")[1]["listening"]
    wait_for(lambda: FakePlayer.played and engine.subtitles().startswith("Hello"))
    assert FakeRecorder.sources[-1] == "tuxmeeter_v2.monitor"
    # Not on a channel of Equinox, where others would hear it too.
    assert FakePlayer.played[0][0] == "headset"
    assert engine.state()["listen_text"] == "Translating V2 · Discord"
    assert not get(engine, "/api/listen")[1]["error"]
    wait_for(lambda: not engine.state()["listening"])
    assert engine.subtitles() == "" and mixer.routes() == {"HW1": ["B1", "B2"], "V1": ["A1"]}


def test_original_is_quieter_while_the_translation_is_spoken(engine, cfg, mixer, monkeypatch):
    monkeypatch.setattr(FakePlayer, "is_finished", lambda self: False)
    get(engine, "/api/listen?to=on")
    wait_for(lambda: mixer.channel("V2")["gain"] == -15)
    assert cfg["fader"] == {"channel": "V2", "gain": -3.0, "lowered": -15.0}
    monkeypatch.setattr(FakePlayer, "is_finished", lambda self: True)
    wait_for(lambda: mixer.channel("V2")["gain"] == -3)
    monkeypatch.setattr(FakePlayer, "is_finished", lambda self: False)
    wait_for(lambda: mixer.channel("V2")["gain"] == -15)
    engine.shut_down()
    assert mixer.channel("V2")["gain"] == -3 and cfg["fader"] is None


def test_a_moved_fader_stays_where_it_is(engine, cfg, mixer, monkeypatch):
    monkeypatch.setattr(FakePlayer, "is_finished", lambda self: False)
    get(engine, "/api/listen?to=on")
    wait_for(lambda: mixer.channel("V2")["gain"] == -15)
    mixer.channel("V2")["gain"] = 0.0
    get(engine, "/api/listen?to=off")
    wait_for(lambda: not engine.state()["listening"])
    assert mixer.channel("V2")["gain"] == 0


def test_subtitles_need_no_sound(engine, cfg, mixer):
    cfg["listen_output"] = "subtitles"
    get(engine, "/api/listen?to=on")
    wait_for(lambda: engine.subtitles())
    assert not FakePlayer.played and mixer.channel("V2")["gain"] == -3


def test_both_directions_at_once(engine, mixer):
    get(engine, "/api/listen?to=on")
    get(engine, "/api/start?lang=ja")
    wait_for(lambda: live(engine) and {sink for sink, _ in FakePlayer.played} == {"headset", "tuxmeeter_v1"})
    get(engine, "/api/stop")
    wait_for(lambda: not engine.is_running())
    assert engine.state()["listening"]


def test_nothing_is_sent_while_nobody_speaks(engine, sessions, monkeypatch):
    monkeypatch.setattr(FakeRecorder, "level", 0.0)
    get(engine, "/api/listen?to=on")
    wait_for(lambda: engine.state()["listen_text"] == "Listening to V2 · Discord")
    asyncio.run(asyncio.sleep(0.3))
    assert sessions.opened == []
    monkeypatch.setattr(listener, "IDLE_SECONDS", 0.2)
    monkeypatch.setattr(listener, "TAIL_BLOCKS", 5)
    monkeypatch.setattr(FakeRecorder, "level", 0.2)
    wait_for(lambda: sessions.opened == ["de"])
    monkeypatch.setattr(FakeRecorder, "level", 0.0)
    wait_for(lambda: engine.state()["listen_text"].startswith("Listening"))
    monkeypatch.setattr(FakeRecorder, "level", 0.2)
    wait_for(lambda: sessions.opened == ["de", "de"])


def test_a_new_session_follows_when_google_ends_one(engine, sessions, monkeypatch):
    monkeypatch.setattr(FakeSession, "go_away", object())
    monkeypatch.setattr(listener, "LEAVE_SECONDS", 0.1)
    monkeypatch.setattr(listener, "QUIET_SECONDS", 0.1)
    monkeypatch.setattr(listener, "MAX_DRAIN_SECONDS", 0.3)
    get(engine, "/api/listen?to=on")
    wait_for(lambda: len(sessions.opened) >= 3)
    assert engine.state()["listening"]


def test_gives_up_when_gemini_refuses(engine, sessions, monkeypatch):
    monkeypatch.setattr(listener, "MAX_FAILURES", 2)
    sessions.connect.error = RuntimeError("quota exceeded")
    get(engine, "/api/listen?to=on")
    wait_for(lambda: engine.state()["listen_error"] == "quota exceeded")
    assert len(sessions.opened) == 2 and not engine.state()["listening"]


def test_needs_a_channel_of_its_own(engine, cfg, mixer):
    cfg["listen_source"] = "V1"
    get(engine, "/api/listen?to=on")
    wait_for(lambda: engine.state()["listen_error"])
    cfg["listen_source"] = ""
    mixer.channels = [channel for channel in mixer.channels if channel["key"] != "V2"]
    get(engine, "/api/listen?to=on")
    wait_for(lambda: "second virtual input" in (engine.state()["listen_error"] or ""))


def test_gate_keeps_the_start_of_a_word_and_ends_after_a_pause():
    gate = SpeechGate()
    assert not any(gate.filter(QUIET) for _ in range(500))
    assert len(gate.filter(LOUD)) == LEAD_BLOCKS + 1
    assert sum(len(gate.filter(QUIET)) for _ in range(1000)) == TAIL_BLOCKS
    assert len(gate.filter(LOUD)) == LEAD_BLOCKS + 1


def test_subtitles_start_over_after_a_pause_and_disappear(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(listener.time, "monotonic", lambda: now[0])
    subtitles = Subtitles()
    subtitles.add("One ")
    subtitles.add("two")
    assert subtitles.current() == "One two"
    now[0] += 3
    subtitles.add("Three")
    assert subtitles.current() == "Three"
    subtitles.add(" word" * 60)
    assert len(subtitles.current()) <= 160 and subtitles.current().startswith("word")
    now[0] += 7
    assert subtitles.current() == ""


def test_gaps_are_logged_without_what_was_said(engine, sessions, monkeypatch, caplog):
    caplog.set_level("INFO", "pulsar")
    monkeypatch.setattr(listener, "SLOW_SECONDS", 0)
    get(engine, "/api/listen?to=on")
    wait_for(lambda: "no answer" in caplog.text)
    get(engine, "/api/listen?to=off")
    wait_for(lambda: "connection over" in caplog.text)
    assert "connected" in caplog.text and "Hello" not in caplog.text
