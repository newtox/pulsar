import asyncio
import time

import numpy as np

from .audio import DEVICE_RATE, Resampler
from .i18n import tr
from .languages import same_language
from .outputs import MonitoredOutput
from .subtitles import Subtitles

MODEL = "gemini-3.5-live-translate-preview"
# Both sample rates are dictated by the Gemini Live API.
GEMINI_INPUT_RATE = 16_000
GEMINI_OUTPUT_RATE = 24_000
GEMINI_CHUNK = DEVICE_RATE // 10
QUIET_SECONDS = 2.5
MAX_DRAIN_SECONDS = 8
MAX_QUEUED_BLOCKS = 1000


class TranslationError(Exception):
    """A translation can't start. The message is shown as it is."""


def connect(key, language):
    """A Gemini session that translates everything it hears into the language."""
    # Importing this takes seconds, which the window shouldn't wait for at the start.
    from google import genai
    from google.genai import types

    # The library defaults to v1, but the Live API is only documented for v1beta.
    client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1beta"))
    return client.aio.live.connect(model=MODEL, config=types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        translation_config=types.TranslationConfig(target_language_code=language),
    ))


def encode(resampler, samples):
    """A piece of speech the way Gemini wants it."""
    from google.genai import types

    pcm = (np.clip(resampler.down(samples), -1, 1) * 32767).astype("<i2").tobytes()
    return types.Blob(data=pcm, mime_type=f"audio/pcm;rate={GEMINI_INPUT_RATE}")


def decode(resampler, content):
    """The pieces of translated speech in an answer from Gemini."""
    for part in (content.model_turn and content.model_turn.parts) or []:
        if part.inline_data and part.inline_data.data:
            yield resampler.up(np.frombuffer(part.inline_data.data, dtype="<i2").astype(np.float32) / 32768)


class BackgroundCloser:
    """Ends connections without waiting for them, because that can take seconds."""

    def __init__(self):
        self.closing = set()

    def close(self, work):
        work.cancel()
        self.closing.add(work)
        work.add_done_callback(self._forget)

    def _forget(self, task):
        self.closing.discard(task)
        if not task.cancelled():
            task.exception()


class Translator:
    """Runs one translation at a time. Every run opens its own Gemini session, so it only costs while it runs."""

    def __init__(self, cfg, output, overlay):
        self.cfg, self.output, self.overlay = cfg, output, overlay
        self.monitored = MonitoredOutput(cfg, output)
        self.subtitles = Subtitles()
        self.on_samples = None
        self.language = cfg["target"]
        self.seconds = cfg["seconds"]
        self.is_test = False
        self.state = "idle"
        self.ends_at = 0.0
        self.last_audio = 0.0
        self.error = ""
        self.task = None
        self.time_up = self.done = None
        self.closer = BackgroundCloser()

    def on_voice(self, samples):
        if self.on_samples:
            self.on_samples(samples)

    def is_running(self):
        return self.task is not None and not self.task.done()

    def remaining(self):
        return max(0, round(self.ends_at - time.monotonic())) if self.state == "running" else 0

    def start(self, language, seconds, test=False):
        """Starts a translation, unless one is running.

        Raises:
            TranslationError: If there's no key, or the user speaks this language.
        """
        if self.is_running():
            return
        if not self.cfg["gemini_key"]:
            raise TranslationError(tr("The Gemini key is missing."))
        # The model doesn't say anything if it hears the target language.
        if same_language(language, self.cfg["spoken"]):
            raise TranslationError(tr("You speak this language yourself."))
        self.language, self.seconds, self.is_test = language, seconds, test
        self.state, self.error = "starting", ""
        self.time_up, self.done = asyncio.Event(), asyncio.Event()
        self.task = asyncio.create_task(self._run())

    def stop(self):
        """Ends the translation at once, even in the middle of a sentence."""
        if self.done:
            self.done.set()

    async def _run(self):
        loop = asyncio.get_running_loop()
        microphone = asyncio.Queue()

        def queue(samples):
            # A stalled connection must not fill up the memory.
            if microphone.qsize() < MAX_QUEUED_BLOCKS:
                microphone.put_nowait(samples)

        # The microphone is recorded in another thread.
        self.on_samples = lambda samples: loop.call_soon_threadsafe(queue, samples)
        done = self.done
        player = self.output.headphones if self.is_test else self.monitored
        # The subtitles of a test must not show up in the stream.
        self.overlay.hidden = self.is_test
        self.subtitles = Subtitles()
        work = None
        try:
            # Muting right away is safe, the microphone is already being queued.
            await player.begin()
            work = asyncio.create_task(self._translate(microphone, player, done))
            waiting = asyncio.create_task(done.wait())
            await asyncio.wait([work, waiting], return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
            if not done.is_set():
                work.result()
        except Exception as e:
            # The own voice has to come back, whatever happened to the translation.
            self.error = str(e) or type(e).__name__
        finally:
            done.set()
            self.on_samples = None
            self.overlay.show("")
            try:
                await player.end()
            except Exception as e:
                self.error = tr("Your microphone may still be off: {error}", error=e)
            self.state = "idle"
            if work:
                self.closer.close(work)

    async def _translate(self, microphone, player, done):
        async with connect(self.cfg["gemini_key"], self.language) as session:
            tasks = [asyncio.create_task(self._send(session, microphone, self.time_up)),
                     asyncio.create_task(self._receive(session, player, done)),
                     asyncio.create_task(self._wait_until_finished(player, self.time_up, done))]
            try:
                finished, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in finished:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    async def _send(self, session, microphone, time_up):
        """Streams the microphone until the time is up, then silence. Without the silence,
        the model would never finish the last sentence.
        """
        resampler = Resampler(GEMINI_INPUT_RATE)
        pending = np.zeros(0, dtype=np.float32)
        while True:
            pending = np.concatenate([pending, await microphone.get()])
            if len(pending) < GEMINI_CHUNK:
                continue
            chunk, pending = pending[:GEMINI_CHUNK], pending[GEMINI_CHUNK:]
            if time_up.is_set():
                chunk = np.zeros_like(chunk)
            await session.send_realtime_input(audio=encode(resampler, chunk))

    async def _receive(self, session, player, done):
        resampler = Resampler(GEMINI_OUTPUT_RATE)
        # receive() ends after every turn of the model, so it has to be restarted.
        while True:
            async for message in session.receive():
                if done.is_set():
                    return
                content = message.server_content
                if not content:
                    continue
                if content.input_transcription and content.input_transcription.text:
                    self.subtitles.add(content.input_transcription.text)
                    self.overlay.show(self.subtitles.current())
                for samples in decode(resampler, content):
                    player.add_translation(samples)
                    self.last_audio = time.monotonic()

    async def _wait_until_finished(self, player, time_up, done):
        """Waits for the time to run out and for the last sentence to be played."""
        self.ends_at = time.monotonic() + self.seconds
        self.state = "running"
        await asyncio.sleep(self.seconds)
        self.state = "finishing"
        time_up.set()
        self.last_audio = time.monotonic()
        deadline = time.monotonic() + MAX_DRAIN_SECONDS
        while time.monotonic() < deadline:
            quiet = time.monotonic() - self.last_audio > QUIET_SECONDS
            if quiet and player.is_finished():
                break
            await asyncio.sleep(0.1)
        done.set()
