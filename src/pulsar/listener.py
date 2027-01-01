import asyncio
import time
from collections import deque

import numpy as np

from .audio import BLOCK_SIZE, DEVICE_RATE, SPEECH_LEVEL, Resampler
from .devices import Recorder
from .equinox import NODE_PREFIX, EquinoxError, ListenOutput, listen_sources, request, restore_fader
from .i18n import tr
from .log import log
from .translator import (
    GEMINI_CHUNK,
    GEMINI_INPUT_RATE,
    GEMINI_OUTPUT_RATE,
    MAX_DRAIN_SECONDS,
    MAX_QUEUED_BLOCKS,
    QUIET_SECONDS,
    BackgroundCloser,
    TranslationError,
    connect,
    decode,
    encode,
)

BLOCKS_PER_SECOND = DEVICE_RATE // BLOCK_SIZE
# The beginning of a word is quieter than the level that counts as speech.
LEAD_BLOCKS = BLOCKS_PER_SECOND // 3
# Without some silence, the model would never finish the last sentence.
TAIL_BLOCKS = 3 * BLOCKS_PER_SECOND
IDLE_SECONDS = 30
# Google ends every connection after about ten minutes and says so around 50 seconds before.
LEAVE_SECONDS = 35
MAX_FAILURES = 3
# Slower answers than this are written to the log.
SLOW_SECONDS = 8
SUBTITLE_SECONDS = 6
NEW_LINE_SECONDS = 2.5
MAX_SUBTITLE = 160


class SpeechGate:
    """Lets speech through together with the moment before and after it. Silence isn't sent,
    because everything that is counts towards the limit.
    """

    def __init__(self):
        self.before = deque(maxlen=LEAD_BLOCKS)
        self.quiet_blocks = TAIL_BLOCKS

    def filter(self, samples):
        """The blocks to send now: none, this one, or also the ones before it."""
        if np.sqrt(np.mean(samples**2)) > SPEECH_LEVEL:
            self.quiet_blocks = 0
            blocks = [*self.before, samples]
            self.before.clear()
            return blocks
        if self.quiet_blocks < TAIL_BLOCKS:
            self.quiet_blocks += 1
            return [samples]
        self.before.append(samples)
        return []


class Subtitles:
    """The latest words of the translation. They disappear when nobody has spoken for a while."""

    def __init__(self):
        self.text = ""
        self.changed_at = 0.0

    def add(self, text):
        now = time.monotonic()
        if now - self.changed_at > NEW_LINE_SECONDS:
            self.text = ""
        self.text, self.changed_at = self.text + text, now
        if len(self.text) > MAX_SUBTITLE:
            self.text = self.text[-MAX_SUBTITLE:].partition(" ")[2]

    def current(self):
        return self.text.strip() if time.monotonic() - self.changed_at < SUBTITLE_SECONDS else ""


class Listener:
    """Translates what others say on a virtual input of Equinox, until it's stopped.
    It's only connected to Gemini while somebody speaks.
    """

    def __init__(self, cfg):
        self.cfg = cfg
        self.language = cfg["listen_target"]
        self.source_name = ""
        self.subtitles = Subtitles()
        self.is_connected = False
        self.error = ""
        self.task = None
        self.done = None
        self.last_answer = 0.0
        self.has_answered = False
        self.waiting_since = None
        self.closer = BackgroundCloser()

    def is_running(self):
        return self.task is not None and not self.task.done()

    def start(self, language):
        """Starts to listen, unless it already does.

        Raises:
            TranslationError: If there's no key.
        """
        if self.is_running():
            return
        if not self.cfg["gemini_key"]:
            raise TranslationError(tr("The Gemini key is missing."))
        self.language, self.error = language, ""
        self.subtitles = Subtitles()
        self.done = asyncio.Event()
        self.task = asyncio.create_task(self._run())

    def stop(self):
        if self.done:
            self.done.set()

    async def close(self):
        """Stops and waits until the fader in Equinox is back."""
        self.stop()
        if self.task:
            await asyncio.wait([self.task])

    async def _run(self):
        loop = asyncio.get_running_loop()
        recorder = output = work = None
        try:
            await restore_fader(self.cfg)
            channels = await request("state")
            source = self._choose_source(channels)
            heard, gate = asyncio.Queue(), SpeechGate()
            if self.cfg["listen_output"] != "subtitles":
                output = ListenOutput(self.cfg, channels, source)
                output.begin()

            def on_block(samples):
                if output:
                    output.on_original(samples)
                for block in gate.filter(samples):
                    # A stalled connection must not fill up the memory.
                    if heard.qsize() < MAX_QUEUED_BLOCKS:
                        heard.put_nowait(block)

            # The recorder calls from another thread.
            recorder = Recorder(f"{NODE_PREFIX}{source.lower()}.monitor",
                                lambda samples: loop.call_soon_threadsafe(on_block, samples))
            recorder.start()
            work = asyncio.create_task(self._listen(heard, output))
            waiting = asyncio.create_task(self.done.wait())
            await asyncio.wait([work, waiting], return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
            if work.done():
                work.result()
        except Exception as e:
            self.error = str(e) or type(e).__name__
        finally:
            self.is_connected = False
            self.subtitles = Subtitles()
            if work:
                self.closer.close(work)
            if recorder:
                recorder.stop()
            if output:
                try:
                    await output.end()
                except EquinoxError as e:
                    self.error = tr("The channel may still be quiet in Equinox: {error}", error=e)

    def _choose_source(self, channels):
        sources = listen_sources(channels, self.cfg["voice_input"])
        if not sources:
            raise EquinoxError(tr("Equinox needs a second virtual input to listen to."))
        source = self.cfg["listen_source"] or next(iter(sources))
        if source not in sources:
            raise EquinoxError(tr("The channel {key} is hidden in Equinox.", key=source))
        self.source_name = sources[source]
        return source

    async def _listen(self, heard, output):
        """Opens a session whenever somebody starts to speak. Gives up if several in a row don't work.

        Raises:
            Exception: Why the last session failed.
        """
        failures = 0
        while True:
            first = await heard.get()
            self.has_answered, self.waiting_since = False, None
            over = asyncio.Event()
            session = asyncio.create_task(self._session(first, heard, output, over))
            waiting = asyncio.create_task(over.wait())
            try:
                await asyncio.wait([session, waiting], return_when=asyncio.FIRST_COMPLETED)
                if not over.is_set():
                    session.result()
                failures = 0
            except Exception as e:
                # The key must never end up in the log.
                reason = (str(e) or type(e).__name__).replace(self.cfg["gemini_key"], "…")
                log.warning("Listening: the connection failed: %s", reason)
                failures = 1 if self.has_answered else failures + 1
                if failures == MAX_FAILURES:
                    raise
                await asyncio.sleep(failures)
            finally:
                waiting.cancel()
                self.closer.close(session)
                self.is_connected = False

    async def _session(self, first, heard, output, over):
        leaving = asyncio.Event()
        async with connect(self.cfg["gemini_key"], self.language) as session:
            self.is_connected = True
            opened = time.monotonic()
            log.info("Listening: connected")
            sending = asyncio.create_task(self._send(session, first, heard, leaving, output))
            receiving = asyncio.create_task(self._receive(session, output, leaving))
            try:
                finished, _ = await asyncio.wait([sending, receiving], return_when=asyncio.FIRST_COMPLETED)
                for task in finished:
                    task.result()
                over.set()
            finally:
                log.info("Listening: connection over after %d s", time.monotonic() - opened)
                for task in (sending, receiving):
                    task.cancel()
                await asyncio.gather(sending, receiving, return_exceptions=True)

    async def _send(self, session, first, heard, leaving, output):
        """Sends what is heard. Returns when nobody has spoken for a while, or in the next pause
        after Google announced the end of the connection.
        """
        resampler = Resampler(GEMINI_INPUT_RATE)
        pending, deadline = first, None
        while True:
            if leaving.is_set() and deadline is None:
                deadline = time.monotonic() + LEAVE_SECONDS
            try:
                block = await asyncio.wait_for(heard.get(), 0.5 if leaving.is_set() else IDLE_SECONDS)
            except TimeoutError:
                if leaving.is_set():
                    break
                return
            pending = np.concatenate([pending, block])
            if len(pending) >= GEMINI_CHUNK:
                chunk, pending = pending[:GEMINI_CHUNK], pending[GEMINI_CHUNK:]
                if self.waiting_since is None and np.sqrt(np.mean(chunk**2)) > SPEECH_LEVEL:
                    self.waiting_since = time.monotonic()
                await session.send_realtime_input(audio=encode(resampler, chunk))
            if deadline and time.monotonic() > deadline:
                break
        await self._finish(session, resampler, output)

    async def _finish(self, session, resampler, output):
        """Waits for the last sentence. What is said meanwhile stays in the queue for the next session."""
        silence = np.zeros(GEMINI_CHUNK, dtype=np.float32)
        end = time.monotonic() + MAX_DRAIN_SECONDS
        self.last_answer = max(self.last_answer, time.monotonic() - QUIET_SECONDS / 2)
        while time.monotonic() < end and time.monotonic() - self.last_answer < QUIET_SECONDS:
            await session.send_realtime_input(audio=encode(resampler, silence))
            await asyncio.sleep(GEMINI_CHUNK / DEVICE_RATE)
        while output and not output.is_finished() and time.monotonic() < end:
            await asyncio.sleep(0.1)

    def _note_answer(self):
        if self.waiting_since and time.monotonic() - self.waiting_since > SLOW_SECONDS:
            log.warning("Listening: no answer from Google for %d s", time.monotonic() - self.waiting_since)
        self.waiting_since = None

    async def _receive(self, session, output, leaving):
        resampler = Resampler(GEMINI_OUTPUT_RATE)
        # receive() ends after every turn of the model, so it has to be restarted.
        while True:
            async for message in session.receive():
                if message.go_away:
                    log.info("Listening: Google ends the connection soon")
                    leaving.set()
                content = message.server_content
                if not content:
                    continue
                self.has_answered = True
                self._note_answer()
                if content.output_transcription and content.output_transcription.text:
                    self.subtitles.add(content.output_transcription.text)
                    self.last_answer = time.monotonic()
                for samples in decode(resampler, content):
                    self.last_answer = time.monotonic()
                    if output:
                        output.add_translation(samples)
