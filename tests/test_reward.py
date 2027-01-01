import asyncio
import http.server
import json
import threading
from urllib.parse import parse_qsl, urlsplit

import pytest
from websockets.asyncio.server import serve

from conftest import wait_for
from pulsar import reward, twitch
from pulsar.twitch import Twitch
from pulsar.ui.window import MainWindow
from pulsar.wishes import find_language


class FakeTwitch:
    """Answers like Twitch: old tokens are refused, and every refresh token works only once."""

    def __init__(self):
        self.rewards, self.settled = [], {}
        self.tokens = 0
        self.confirmed = self.revoked = self.no_affiliate = False
        self.sockets = []
        self.subscriptions = 0
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def handle_any(self):
                url = urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                status, answer = fake.answer(self.command, url.path, dict(parse_qsl(url.query)), body,
                                             self.headers.get("Authorization"))
                content = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            do_GET = do_POST = do_PATCH = handle_any

            def log_message(self, *_args):
                pass

        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.ready = threading.Event()
        threading.Thread(target=lambda: asyncio.run(self._serve_events()), daemon=True).start()
        self.ready.wait(5)

    def stop(self):
        self.web.shutdown()
        self.web.server_close()
        self.loop.call_soon_threadsafe(self.stopped.set)

    async def _serve_events(self):
        self.loop, self.stopped = asyncio.get_running_loop(), asyncio.Event()

        async def on_socket(socket):
            self.sockets.append(socket)
            await socket.send(json.dumps({"payload": {"session": {"id": "S", "keepalive_timeout_seconds": 10}}}))
            await socket.wait_closed()

        async with serve(on_socket, "127.0.0.1", 0) as server:
            self.events = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            self.ready.set()
            await self.stopped.wait()

    def send(self, kind, payload):
        message = json.dumps({"metadata": {"message_type": kind}, "payload": payload})
        asyncio.run_coroutine_threadsafe(self.sockets[-1].send(message), self.loop).result(5)

    def drop(self):
        asyncio.run_coroutine_threadsafe(self.sockets[-1].close(), self.loop).result(5)

    def redeem(self, key, text):
        self.send("notification", {"event": {"id": key, "user_name": "viewer", "user_input": text}})

    def token(self):
        self.tokens += 1
        return 200, {"access_token": f"a{self.tokens}", "refresh_token": f"r{self.tokens}"}

    def answer(self, method, path, query, body, authorization):
        if path == "/device":
            return 200, {"device_code": "d", "user_code": "ABCD", "verification_uri": "https://twitch.example",
                         "interval": 0.05, "expires_in": 5}
        if path == "/token":
            form = dict(parse_qsl(body))
            if form["grant_type"] == "refresh_token":
                valid = form["refresh_token"] == f"r{self.tokens}" and not self.revoked
                return self.token() if valid else (400, {"message": "Invalid refresh token"})
            return self.token() if self.confirmed else (400, {"message": "authorization_pending"})
        if authorization != f"Bearer a{self.tokens}" or self.revoked:
            return 401, {"message": "Invalid OAuth token"}
        if path == "/users":
            return 200, {"data": [{"id": "42", "display_name": "Streamer"}]}
        if path == "/eventsub/subscriptions":
            self.subscriptions += 1
            return 202, {"data": [{}]}
        if path.endswith("/redemptions"):
            self.settled[query["id"]] = json.loads(body)["status"]
        elif self.no_affiliate:
            return 403, {"message": "The broadcaster doesn't have partner or affiliate status."}
        elif method == "POST":
            self.rewards.append({"id": "R", "is_enabled": True, **json.loads(body)})
        elif method == "PATCH":
            self.rewards[0].update(json.loads(body))
        return 200, {"data": self.rewards}

    def is_visible(self):
        return bool(self.rewards) and self.rewards[0]["is_enabled"]


@pytest.fixture
def fake(monkeypatch):
    fake = FakeTwitch()
    address = f"http://127.0.0.1:{fake.web.server_port}"
    monkeypatch.setattr(twitch, "AUTH_URL", address)
    monkeypatch.setattr(twitch, "API_URL", address)
    monkeypatch.setattr(reward, "EVENTS_URL", fake.events)
    monkeypatch.setattr(reward, "RETRY_SECONDS", 0.1)
    yield fake
    fake.stop()


@pytest.fixture
def signed_in(engine, fake):
    fake.confirmed = True
    engine.call(engine.reward.sign_in)
    wait_for(lambda: engine.reward.twitch.channel and not engine.reward.login)
    return engine.reward


@pytest.fixture
def shown(engine, signed_in):
    engine.call(signed_in.switch, True)
    wait_for(lambda: signed_in.connected)
    return signed_in


@pytest.mark.parametrize("text, code", [
    ("Japanisch", "ja"), ("JA", "ja"), ("jp", "ja"), ("日本語", "ja"), ("Japansich", "ja"),
    ("auf japanisch bitte", "ja"), ("Spanish please!", "es"), ("Español", "es"), ("turkce", "tr"),
    ("Chinesisch", "zh-Hans"), ("pt", "pt-BR"),
    ("Portugiesisch (Portugal)", "pt-PT"), ("العربية", "ar"), ("asdfe", None), ("Klingonisch", None),
    ("Schwäbisch", None), ("no idea", None), ("was ist das", None), ("🎉", None), ("?", None), ("", None)])
def test_find_language(text, code):
    assert find_language(text) == code


def test_sign_in_waits_for_the_streamer(engine, fake):
    with_code = engine.reward
    engine.call(with_code.sign_in)
    wait_for(lambda: with_code.login and with_code.login["code"] == "ABCD")
    engine.call(with_code.cancel_sign_in)
    wait_for(lambda: not with_code.login)
    assert not with_code.twitch.channel and not with_code.error
    engine.call(with_code.sign_in)
    fake.confirmed = True
    wait_for(lambda: with_code.twitch.channel)
    assert with_code.twitch.channel == {"id": "42", "name": "Streamer"}
    assert with_code.twitch.file.stat().st_mode & 0o077 == 0
    # The login is still there after a restart.
    assert Twitch("id").channel == with_code.twitch.channel


def test_redemptions(engine, cfg, fake, shown):
    assert fake.is_visible() and fake.rewards[0]["is_user_input_required"] and len(fake.rewards[0]["prompt"]) <= 200
    fake.redeem("1", "Japanisch")
    wait_for(engine.is_running)
    assert engine.translator.language == "ja" and engine.translator.seconds == 300
    fake.redeem("1", "Japanisch")
    fake.redeem("2", "English")
    wait_for(lambda: "2" in fake.settled)
    assert engine.is_running() and "1" not in fake.settled
    engine.call(engine.stop_translation)
    wait_for(lambda: "1" in fake.settled)
    fake.redeem("3", "asdfe")
    wait_for(lambda: "3" in fake.settled)
    assert "asdfe" in shown.last
    # The streamer speaks German.
    fake.redeem("4", "de")
    wait_for(lambda: "4" in fake.settled)
    assert not engine.is_running()
    assert fake.settled == {"1": "FULFILLED", "2": "CANCELED", "3": "CANCELED", "4": "CANCELED"}


def test_without_the_text_field_it_is_the_chosen_language(engine, cfg, fake, shown):
    cfg["target"] = "fr"
    fake.redeem("1", "")
    wait_for(engine.is_running)
    assert engine.translator.language == "fr"


def test_points_come_back_when_the_sound_is_gone(engine, mixer, fake, shown):
    fake.redeem("1", "ja")
    wait_for(engine.is_running)
    mixer.stop()
    wait_for(lambda: fake.settled == {"1": "CANCELED"})


def test_hiding_and_signing_out(engine, cfg, fake, shown):
    engine.call(shown.switch, False)
    wait_for(lambda: not fake.is_visible() and not cfg["reward_visible"])
    engine.call(shown.switch, True)
    wait_for(lambda: shown.connected and fake.is_visible())
    assert len(fake.rewards) == 1
    engine.call(shown.sign_out)
    wait_for(lambda: not shown.twitch.channel)
    assert not fake.is_visible() and not shown.twitch.file.exists()


def test_quitting_hides_the_reward_and_gives_points_back(engine, fake, shown):
    fake.redeem("1", "ja")
    wait_for(engine.is_running)
    engine.shut_down()
    assert not fake.is_visible() and "1" in fake.settled


def test_hidden_after_a_crash(engine, cfg, fake, signed_in):
    fake.rewards = [{"id": "R", "is_enabled": True}]
    cfg["reward_visible"] = True
    engine.call(signed_in.start)
    wait_for(lambda: not fake.is_visible())


def test_keeps_what_the_streamer_changed(engine, cfg, fake, signed_in):
    fake.rewards = [{"id": "R", "is_enabled": False, "title": "Mine", "is_user_input_required": False}]
    engine.call(signed_in.switch, True)
    wait_for(lambda: signed_in.connected)
    assert fake.rewards[0]["title"] == "Mine" and fake.rewards[0]["is_user_input_required"]
    engine.call(signed_in.switch, False)
    wait_for(lambda: not fake.is_visible())
    fake.rewards[0]["is_user_input_required"] = False
    engine.call(signed_in.switch, True)
    wait_for(lambda: signed_in.connected)
    assert not fake.rewards[0]["is_user_input_required"]


def test_new_token_and_new_connection(engine, fake, shown):
    fake.tokens += 1
    shown.twitch.login["refresh_token"] = f"r{fake.tokens}"
    fake.redeem("1", "asdfe")
    wait_for(lambda: "1" in fake.settled)
    fake.send("session_reconnect", {"session": {"reconnect_url": fake.events}})
    wait_for(lambda: len(fake.sockets) == 2)
    fake.redeem("2", "asdfe")
    wait_for(lambda: "2" in fake.settled)
    assert fake.subscriptions == 1
    fake.drop()
    wait_for(lambda: fake.subscriptions == 2)
    fake.redeem("3", "asdfe")
    wait_for(lambda: "3" in fake.settled)


def test_revoked_login(engine, fake, signed_in):
    fake.revoked = True
    engine.call(signed_in.switch, True)
    wait_for(lambda: signed_in.error)
    assert not signed_in.active and not signed_in.twitch.channel


def test_channel_without_points(engine, fake, signed_in):
    fake.no_affiliate = True
    engine.call(signed_in.switch, True)
    wait_for(lambda: "affiliate" in signed_in.error)
    assert not signed_in.active


def test_command(engine, fake):
    status, answer = engine.server.command("reward", {})
    assert status == 400 and "Sign in" in answer["error"]


def test_tab(engine, cfg, fake, monkeypatch):
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    opened = []
    monkeypatch.setattr("pulsar.ui.twitch.TwitchPage._open", lambda _self, url: opened.append(url))
    monkeypatch.setattr("pulsar.ui.window.TWITCH_CLIENT_ID", "")
    assert MainWindow(cfg, engine).twitch_page is None
    monkeypatch.setattr("pulsar.ui.window.TWITCH_CLIENT_ID", "id")
    window = MainWindow(cfg, engine)
    window.show()
    page = window.twitch_page
    window.tabs.setCurrentWidget(page)

    def settle(check):
        def step():
            QtWidgets.QApplication.processEvents()
            window.refresh()
            return check()
        wait_for(step)

    assert page.button.text() == "Sign in to Twitch"
    page.button.click()
    settle(lambda: page.code.text() == "ABCD")
    fake.confirmed = True
    settle(lambda: page.channel.text() == "Streamer")
    assert opened == ["https://twitch.example"]
    page.button.click()
    settle(lambda: page.status.text() == "The reward is visible")
    fake.redeem("1", "Japanisch")
    settle(lambda: page.last.text() == "viewer wished for Japanese")
    page.button.click()
    settle(lambda: page.button.text() == "Show the reward" and not fake.is_visible())
    window.timer.stop()
    window.hide()
