import json
from urllib.parse import parse_qsl, urlsplit

from websockets.asyncio.server import broadcast, serve

from .config import MAX_SECONDS, MIN_SECONDS
from .constants import WEB_DIR
from .i18n import current_language, tr
from .languages import LANGUAGES, language_names
from .translator import TranslationError

MAX_LENGTH = 110


def page_texts():
    """The texts of the control page in the language of the interface."""
    return {"search": tr("Translate into …"), "spoken": tr("I speak"), "output": tr("AI voice on"),
            "all": tr("All outputs"), "only": tr("Only {output}"), "test": tr("Test"),
            "test_hint": tr("Only you hear the translation"), "start": tr("Start"), "stop": tr("Stop"),
            "nothing": tr("Nothing found. Your own language isn't listed."), "duration": tr("Duration"),
            "monitor": tr("Hear yourself"), "monitor_hint": tr("You hear the translation that the others get"),
            "listen": tr("Translate others"), "listen_stop": tr("Stop listening"),
            "reward": tr("Show the reward"), "reward_stop": tr("Hide the reward"),
            "offline": tr("{app} isn't running.", app="Pulsar")}


class Overlay:
    """The subtitles for a browser source."""

    def __init__(self):
        self.pages = set()
        self.source = self.text = ""
        self.hidden = False

    def show(self, text):
        """Shows the latest words that fit on the screen. An empty text hides the subtitles."""
        self.source = text
        if len(text) > MAX_LENGTH:
            text = text[-MAX_LENGTH:].partition(" ")[2]
        self.text = "" if self.hidden else text.strip()
        broadcast(self.pages, self.message())

    def message(self):
        return json.dumps({"text": self.text})

    async def on_page(self, page):
        self.pages.add(page)
        try:
            await page.send(self.message())
            await page.wait_closed()
        finally:
            self.pages.discard(page)


class Server:
    """Serves the subtitles, the control page and the commands for stream decks. Only for this computer."""

    def __init__(self, engine):
        self.engine = engine
        self.hosts = set()

    def listen(self, port):
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        # Without the origins, any website in the browser could read the subtitles.
        return serve(self._on_page, "127.0.0.1", port, process_request=self._answer,
                     origins=[f"http://{host}" for host in self.hosts])

    async def _on_page(self, page):
        others = urlsplit(page.request.path).path == "/live/others"
        await (self.engine.others_overlay if others else self.engine.overlay).on_page(page)

    def _answer(self, page, request):
        url = urlsplit(request.path)
        if self._is_foreign(request.headers):
            return page.respond(403, "Only for this computer")
        if url.path in ("/live", "/live/others"):
            return None
        if url.path in ("/", "/others"):
            return self._respond(page, 200, "text/html", (WEB_DIR / "subtitles.html").read_text("utf-8"))
        if url.path == "/control":
            return self._respond(page, 200, "text/html", self._control_page())
        if url.path.startswith("/api/"):
            status, answer = self.command(url.path.removeprefix("/api/"), dict(parse_qsl(url.query)))
            return self._respond(page, status, "application/json", json.dumps(answer))
        return page.respond(404, "Not found")

    def _is_foreign(self, headers):
        """Whether a website is behind the request. Otherwise any page open in the browser could start
        a translation. Browsers send Sec-Fetch-Site, stream decks and scripts don't.
        """
        site = headers.get("Sec-Fetch-Site", "none")
        return headers.get("Host") not in self.hosts or site not in ("none", "same-origin")

    def _respond(self, page, status, content_type, content):
        response = page.respond(status, content)
        del response.headers["Content-Type"]
        response.headers["Content-Type"] = f"{content_type}; charset=utf-8"
        return response

    def _control_page(self):
        page = (WEB_DIR / "control.html").read_text("utf-8")
        data = {"texts": page_texts(), "languages": language_names()}
        # A "</script>" in a text would end the script early.
        page = page.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
        page = page.replace("__LANGUAGE__", current_language())
        for name, color in self.engine.colors.items():
            page = page.replace(f"__{name}__", color)
        return page

    def command(self, name, query):
        """Runs a command such as toggle with lang=ja.

        Returns:
            The HTTP status, and the new state or an error.
        """
        cfg = self.engine.cfg
        language = query.get("lang", cfg["target"])
        seconds = query.get("seconds", str(cfg["seconds"]))
        if language not in LANGUAGES:
            return 400, {"error": f"Unknown language: {language}"}
        if not seconds.isdecimal() or not MIN_SECONDS <= int(seconds) <= MAX_SECONDS:
            return 400, {"error": f"Use {MIN_SECONDS} to {MAX_SECONDS} seconds"}
        if name == "languages":
            return 200, {"languages": language_names(), "speaks": cfg["spoken"]}
        if name == "toggle":
            name = "stop" if self.engine.is_running() else "start"
        try:
            if name in ("start", "test"):
                self.engine.translate(language, int(seconds), test=name == "test")
            elif name == "stop":
                self.engine.stop_translation()
            elif name == "listen":
                wanted = {"on": True, "off": False}.get(query.get("to"), not self.engine.listener.is_running())
                if wanted:
                    self.engine.listen(query.get("lang", cfg["listen_target"]))
                else:
                    self.engine.stop_listening()
            elif name == "monitor":
                wanted = {"on": True, "off": False}.get(query.get("to"), not cfg["monitor"])
                self.engine.set_monitor(wanted)
            elif name == "reward":
                reward = self.engine.reward
                reward.switch({"on": True, "off": False}.get(query.get("to"), not reward.active))
            elif name == "speaks" and "lang" in query:
                self.engine.set("spoken", language)
            elif name == "output" and query.get("only", "") in ("", *self.engine.outputs):
                self.engine.set("output", query.get("only", ""))
            elif name != "status":
                return 404, {"error": "Use start, test, stop, toggle, status, languages, speaks?lang=, "
                                      "output?only=B2, without only= for all of them, or listen, monitor and "
                                      "reward, which switch over without to=on or to=off"}
        except TranslationError as e:
            return 400, {"error": str(e)}
        return 200, self.engine.state()
