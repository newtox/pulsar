import asyncio
import json
import urllib.error
import urllib.request

import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from conftest import FakePlayer, FakeSession, wait_for
from pulsar import config
from pulsar.engine import Engine

BEFORE = {"HW1": ["B1", "B2"], "V1": ["A1"]}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(engine, path, **headers):
    """The status and the answer of the web server."""
    request = urllib.request.Request(f"http://127.0.0.1:{engine.port}{path}", headers=headers)
    try:
        with opener.open(request) as response:
            status, body = response.status, response.read().decode()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read().decode()
    return status, json.loads(body) if path.startswith("/api") and body.startswith("{") else body


def live(engine):
    return engine.state()["state"] == "running" and FakePlayer.played


def test_translation_replaces_the_voice_and_puts_it_back(engine, mixer):
    get(engine, "/api/toggle?lang=ja")
    wait_for(lambda: live(engine))
    assert mixer.routes() == {"HW1": [], "V1": ["B1", "B2"]}
    assert FakePlayer.played[0][0] == "tuxmeeter_v1"
    state = get(engine, "/api/status")[1]
    assert (state["language"], state["test_device"]) == ("ja", None) and 55 <= state["remaining"] <= 60
    get(engine, "/api/toggle?lang=ja")
    wait_for(lambda: not engine.is_running(), 1)
    assert mixer.routes() == BEFORE


def test_only_one_output_keeps_the_voice_on_the_others(engine, mixer):
    wait_for(lambda: engine.outputs)
    state = get(engine, "/api/output?only=B2")[1]
    assert state["output"] == "B2" and state["outputs"] == {"B1": "Equinox-B1 · Main Mic", "B2": "Equinox-B2"}
    get(engine, "/api/start")
    wait_for(lambda: live(engine))
    assert mixer.routes() == {"HW1": ["B1"], "V1": ["B2"]}
    assert len(engine.state()["outputs"]) == 2
    assert get(engine, "/api/output?only=B3")[0] == 404
    assert get(engine, "/api/output")[1]["output"] == ""


def test_an_output_that_is_gone_means_all_of_them(engine, cfg, mixer):
    cfg["output"] = "B2"
    mixer.channel("HW1")["routes"].remove("B2")
    wait_for(lambda: list(engine.outputs) == ["B1"])
    assert engine.state()["output"] == ""
    get(engine, "/api/start")
    wait_for(lambda: live(engine))
    assert mixer.routes() == {"HW1": [], "V1": ["B1"]}


def test_a_test_changes_nothing_for_others(engine, mixer):
    get(engine, "/api/test?lang=fr")
    wait_for(lambda: live(engine))
    assert mixer.routes() == BEFORE
    assert FakePlayer.played[0][0] is None and engine.state()["test_device"]
    assert engine.overlay.text == ""


def test_hearing_yourself_can_be_switched_meanwhile(engine, mixer, cfg):
    def sinks():
        FakePlayer.played.clear()
        wait_for(lambda: len(FakePlayer.played) > 4)
        return {sink for sink, _ in list(FakePlayer.played)}

    get(engine, "/api/start")
    wait_for(lambda: live(engine))
    assert sinks() == {"tuxmeeter_v1"}
    assert get(engine, "/api/monitor")[1]["monitor"] is True
    # Not the default device, because that may be the virtual input that the others hear.
    assert sinks() == {"tuxmeeter_v1", "headset"}
    assert mixer.routes() == {"HW1": [], "V1": ["B1", "B2"]}
    assert get(engine, "/api/monitor?to=off")[1]["monitor"] is False
    assert sinks() == {"tuxmeeter_v1"}
    get(engine, "/api/monitor?to=on")
    get(engine, "/api/stop")
    wait_for(lambda: not engine.is_running())
    assert mixer.routes() == BEFORE and config.load_config()["monitor"] is True


def test_subtitles_disappear_in_a_pause(engine, monkeypatch):
    async def silence(_self):
        await asyncio.sleep(60)
        yield

    monkeypatch.setattr("pulsar.subtitles.SUBTITLE_SECONDS", 0.3)
    get(engine, "/api/start")
    wait_for(lambda: engine.overlay.text)
    monkeypatch.setattr(FakeSession, "receive", silence)
    wait_for(lambda: not engine.overlay.text)
    assert engine.is_running()


def test_time_runs_out(engine, mixer, monkeypatch):
    monkeypatch.setattr("pulsar.translator.MAX_DRAIN_SECONDS", 0.2)
    engine.call(engine.translate, "ja", 1)
    wait_for(lambda: live(engine))
    wait_for(lambda: not engine.is_running())
    assert mixer.routes() == BEFORE and engine.state()["text"] == "Ready"


def test_subtitles(engine):
    with connect(f"ws://127.0.0.1:{engine.port}/live", origin=f"http://127.0.0.1:{engine.port}", proxy=None) as page:
        assert json.loads(page.recv()) == {"text": ""}
        get(engine, "/api/start")
        texts = [json.loads(page.recv())["text"] for _ in range(40)]
    assert texts[0] == "Hallo" and max(map(len, texts)) <= 110


def test_subtitles_of_others(engine):
    origin = f"http://127.0.0.1:{engine.port}"
    assert get(engine, "/others")[0] == 200
    with connect(f"ws://127.0.0.1:{engine.port}/live/others", origin=origin, proxy=None) as page:
        assert json.loads(page.recv()) == {"text": ""}
        get(engine, "/api/listen?to=on")
        assert json.loads(page.recv(5))["text"].startswith("Hello")
        get(engine, "/api/listen?to=off")
        wait_for(lambda: json.loads(page.recv(5))["text"] == "")


def test_what_cant_be_translated(engine, mixer):
    assert get(engine, "/api/start?lang=de") == (400, {"error": "You speak this language yourself."})
    assert get(engine, "/api/start?lang=la")[0] == 400
    assert get(engine, "/api/start?seconds=5")[0] == 400
    assert get(engine, "/api/dance")[0] == 404
    assert get(engine, "/api/speaks?lang=pt-BR")[1]["speaks"] == "pt-BR"
    assert get(engine, "/api/start?lang=pt-PT")[0] == 400
    mixer.channel("HW1")["mute"] = True
    get(engine, "/api/start")
    wait_for(lambda: engine.state()["error"])
    assert "muted" in engine.state()["text"] and mixer.routes() == BEFORE


def test_missing_key(engine, cfg):
    cfg["gemini_key"] = ""
    assert engine.state()["needs_key"]
    assert get(engine, "/api/start")[0] == 400


def test_websites_are_kept_out(engine):
    assert get(engine, "/api/start", **{"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert get(engine, "/control", Host="evil.example")[0] == 403
    with pytest.raises(InvalidStatus):
        connect(f"ws://127.0.0.1:{engine.port}/live", origin="https://evil.example", proxy=None)
    assert not engine.is_running()


def test_pages(engine):
    engine.colors = {"accent": "#123456"}
    status, page = get(engine, "/control")
    assert status == 200 and "#123456" in page and "Japanese" in page and "__DATA__" not in page
    assert get(engine, "/")[0] == 200 and get(engine, "/nope")[0] == 404


def test_equinox_can_be_restarted(engine, mixer):
    mixer.stop()
    wait_for(lambda: engine.state()["state"] == "waiting")
    assert engine.state()["text"] == "Equinox isn't running."
    assert get(engine, "/api/start") == (400, {"error": "Equinox isn't running."})
    mixer.start()
    wait_for(lambda: engine.state()["state"] == "idle")


def test_routes_are_put_back_after_a_crash(engine, cfg, mixer):
    engine.shut_down()
    mixer.channel("HW1")["routes"], mixer.channel("V1")["routes"] = [], ["B1", "B2"]
    cfg["routes"] = {"microphone": "HW1", "buses": ["B1", "B2"], "voice_input": "V1", "voice_routes": ["A1"]}
    again = Engine(cfg, engine.port)
    again.start()
    wait_for(lambda: again.state()["state"] == "idle")
    assert mixer.routes() == BEFORE and cfg["routes"] is None
    again.shut_down()


def test_quitting_during_a_translation(engine, mixer):
    get(engine, "/api/start")
    wait_for(lambda: live(engine))
    engine.shut_down()
    assert mixer.routes() == BEFORE
    assert json.loads(config.CONFIG_FILE.read_text("utf-8"))["routes"] is None
