import asyncio
import contextlib
import threading

from . import equinox
from .config import save_config
from .constants import PORT
from .devices import SoundError
from .i18n import tr
from .languages import language_names
from .listener import Listener
from .reward import Reward
from .server import Overlay, Server
from .solo import SoloMixer
from .translator import TranslationError, Translator

RETRY_SECONDS = 3
SUBTITLE_INTERVAL = 0.2


class Engine:
    """Connects the sound, the translator and the web server in a thread of its own,
    so the window never has to wait for them.
    """

    def __init__(self, cfg, port=PORT):
        self.cfg, self.port = cfg, port
        self.names = language_names()
        # The theme colors for the control page, set by the window.
        self.colors = {}
        self.overlay = Overlay()
        self.others_overlay = Overlay()
        self.server = Server(self)
        self.translator = None
        self.listener = Listener(cfg)
        self.reward = Reward(self)
        self.mixer = None
        # The outputs of the microphone by key, with their names.
        self.outputs = {}
        self.problem = tr("Starting …")
        self.message = ""
        self.loop = None
        self.main = None
        self.changed = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=lambda: asyncio.run(self._run()), name="pulsar-engine", daemon=True)

    def start(self):
        self.thread.start()
        self.ready.wait(5)

    def shut_down(self):
        """Ends everything and waits until the sound is as it was before."""
        if self.thread.is_alive():
            self.loop.call_soon_threadsafe(self.main.cancel)
            self.thread.join(8)

    def call(self, function, *args, **kwargs):
        """Runs something in the engine's thread. Errors are shown in the state."""
        def work():
            try:
                function(*args, **kwargs)
            except TranslationError as e:
                self.message = str(e)
        self.loop.call_soon_threadsafe(work)

    def reconnect(self):
        """Sets up the sound again, after other devices were chosen."""
        self.loop.call_soon_threadsafe(self.changed.set)

    # Called from the engine's thread

    def is_running(self):
        return self.translator is not None and self.translator.is_running()

    def translate(self, language, seconds, test=False):
        """Starts a translation.

        Raises:
            TranslationError: If that isn't possible right now.
        """
        if self.translator is None:
            raise TranslationError(self.problem)
        self.message = ""
        self.translator.start(language, seconds, test)

    def stop_translation(self):
        if self.translator:
            self.translator.stop()

    def listen(self, language):
        """Starts to translate what others say.

        Raises:
            TranslationError: If that isn't possible right now.
        """
        self.listener.start(language)

    def stop_listening(self):
        self.listener.stop()

    def set_monitor(self, on):
        """Lets the user hear the own translation, also while one is running."""
        self.set("monitor", on)
        if self.translator:
            self.translator.monitored.update()

    def set(self, key, value):
        self.cfg[key] = value
        self.message = ""
        save_config(self.cfg)

    # Also called from the window

    def state(self):
        """What is going on, for the window, the control page and stream decks."""
        translator = self.translator
        running = self.is_running()
        language = translator.language if running else self.cfg["target"]
        test = running and translator.is_test
        return {
            "state": translator.state if translator else "waiting", "running": running, "language": language,
            "language_name": self.names[language], "remaining": translator.remaining() if running else 0,
            "speaks": self.cfg["spoken"], "outputs": self.outputs,
            "output": self.cfg["output"] if self.cfg["output"] in self.outputs else "",
            "test_device": tr("your headphones") if test else None, "needs_key": not self.cfg["gemini_key"],
            "error": self._error(), "text": self._text(translator, running),
            "monitor": self.cfg["monitor"],
            "can_reward": bool(self.reward.twitch.channel), "reward": self.reward.active,
            "reward_text": self.reward.text(),
            # What to choose as the microphone in other programs. With Equinox, nothing changes there.
            "virtual_microphone": self.mixer.virtual_microphone if self.mixer else None,
            "listening": self.listener.is_running(), "listen_text": self._listen_text(),
            "listen_error": None if self.listener.is_running() else self.listener.error or None,
        }

    def uses_equinox(self):
        return self.cfg["mixer"] == "equinox" or self.cfg["mixer"] == "auto" and equinox.CONFIG_FILE.exists()

    def subtitles(self):
        """What others just said, translated. Empty if the user only wants to hear it."""
        return "" if self.cfg["listen_output"] == "voice" else self.listener.subtitles.current()

    def _listen_text(self):
        listener = self.listener
        if not self.cfg["gemini_key"]:
            return tr("The Gemini key is missing.")
        if not listener.is_running():
            return listener.error or tr("Ready")
        if listener.is_connected:
            return tr("Translating {channel}", channel=listener.source_name)
        return tr("Listening to {channel}", channel=listener.source_name)

    def _error(self):
        if self.translator is None:
            return self.problem
        return self.message or ("" if self.is_running() else self.translator.error) or None

    def _text(self, translator, running):
        """The state as a sentence."""
        if not running:
            return self._error() or (tr("Ready") if self.cfg["gemini_key"] else tr("The Gemini key is missing."))
        if translator.state == "starting":
            return tr("Connecting …")
        if translator.state != "running":
            return tr("Finishing the last sentence …")
        values = {"language": self.names[translator.language], "seconds": translator.remaining()}
        if translator.is_test:
            return tr("Test: {language}, {seconds} s left, only you hear it", **values)
        return tr("Live: {language}, {seconds} s left", **values)

    async def _run(self):
        self.loop, self.main = asyncio.get_running_loop(), asyncio.current_task()
        self.changed = asyncio.Event()
        self.ready.set()
        self.reward.start()
        subtitles = asyncio.create_task(self._send_subtitles())
        try:
            while True:
                try:
                    async with self.server.listen(self.port):
                        await self._keep_connected()
                except OSError as e:
                    self.problem = tr("Port {port} can't be used: {error}", port=self.port, error=e.strerror or e)
                await asyncio.sleep(RETRY_SECONDS)
        except asyncio.CancelledError:
            pass
        finally:
            subtitles.cancel()
            await self._change_mixer(None)
            await self.reward.close()

    async def _send_subtitles(self):
        """Keeps the browser source for listening up to date, and hides old words in the one for speaking."""
        while True:
            if self.overlay.source and self.translator and not self.translator.subtitles.current():
                self.overlay.show("")
            if self.subtitles() != self.others_overlay.source:
                self.others_overlay.show(self.subtitles())
            await asyncio.sleep(SUBTITLE_INTERVAL)

    async def _change_mixer(self, mixer):
        await self.listener.close()
        if self.mixer:
            await self.mixer.close()
        self.mixer = self.listener.mixer = mixer

    async def _keep_connected(self):
        """Waits for the sound, and sets it up again when a device was gone or others were chosen."""
        while True:
            self.changed.clear()
            kind = equinox.EquinoxMixer if self.uses_equinox() else SoloMixer
            if type(self.mixer) is not kind:
                await self._change_mixer(kind(self.cfg))
            output = self.mixer.output()
            translator = Translator(self.cfg, output, self.overlay)
            try:
                await self.mixer.open()
                await output.open(translator.on_voice)
                self.translator = translator
                await self._refresh()
                if not self.listener.is_running():
                    await self.mixer.restore()
                await self._watch()
            except SoundError as e:
                self.problem = str(e)
                # The user may have to choose other channels to solve it.
                with contextlib.suppress(SoundError):
                    await self.mixer.refresh()
            finally:
                self.translator = None
                await self._disconnect(translator, output)
            if not self.changed.is_set():
                await asyncio.sleep(RETRY_SECONDS)

    async def _watch(self):
        """Returns when other devices were chosen.

        Raises:
            SoundError: If Equinox or a device is gone.
        """
        while not self.changed.is_set():
            try:
                await asyncio.wait_for(self.changed.wait(), RETRY_SECONDS)
            except TimeoutError:
                await self._refresh()

    async def _refresh(self):
        await self.mixer.refresh()
        # During a translation, the microphone is off some of its outputs.
        if not self.is_running():
            self.outputs = self.mixer.outputs()

    def sources(self):
        """What can be listened to, with the names."""
        return self.mixer.sources() if self.mixer else {}

    async def _disconnect(self, translator, output):
        translator.stop()
        if translator.task:
            await asyncio.wait([translator.task])
        try:
            await output.close()
        except SoundError:
            # The routes of Equinox stay saved and are put back once it runs again.
            pass
