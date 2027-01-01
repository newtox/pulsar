import queue
import subprocess
import threading
import time

import numpy as np

from .audio import BLOCK_SIZE, DEVICE_RATE

RECONNECT_SECONDS = 2


class SoundError(Exception):
    """The sound isn't set up the way a translation needs it. The message is shown as it is."""


def pulse_format():
    return [f"--rate={DEVICE_RATE}", "--channels=1", "--format=float32le", "--raw"]


class Recorder:
    """Records a device and hands every block to the callback."""

    def __init__(self, source, callback):
        self.source = source
        self.callback = callback
        self.process = None
        self.stopped = threading.Event()

    def start(self):
        self._record()
        threading.Thread(target=self._read, daemon=True).start()

    def stop(self):
        self.stopped.set()
        self.process.kill()
        self.process.wait()

    def _record(self):
        # Ctrl+C must not stop the recording before the microphone is back.
        self.process = subprocess.Popen(["parec", f"--device={self.source}", "--latency-msec=20", *pulse_format()],
                                        stdout=subprocess.PIPE, start_new_session=True)

    def _read(self):
        """Starts again when the device disappears, e.g. because the microphone was unplugged."""
        while not self.stopped.is_set():
            while block := self.process.stdout.read(BLOCK_SIZE * 4):
                self.callback(np.frombuffer(block[: len(block) // 4 * 4], dtype="<f4"))
            if not self.stopped.wait(RECONNECT_SECONDS):
                self.process.wait()
                self._record()


class Player:
    """Plays translated speech on a device, or on the default one."""

    def __init__(self, sink=None):
        self.sink = sink
        self.process = None
        self.chunks = None
        self.writer = None
        self.play_until = 0.0

    def start(self):
        command = ["pacat", "--playback", "--latency-msec=60"]
        if self.sink:
            command.append(f"--device={self.sink}")
        self.process = subprocess.Popen([*command, *pulse_format()], stdin=subprocess.PIPE, start_new_session=True)
        self.chunks = queue.Queue()
        self.writer = threading.Thread(target=self._write, args=(self.process, self.chunks), daemon=True)
        self.writer.start()

    def stop(self):
        """Silences the device at once, whatever is still waiting."""
        self.play_until = 0.0
        if self.process:
            self.process.kill()
            self.process.wait()
            self.chunks.put(None)
            self.writer.join()
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                # Speech that was still waiting is meant to be thrown away.
                pass
            self.process = None

    def play(self, samples):
        self.chunks.put(samples.astype("<f4").tobytes())
        start = max(self.play_until, time.monotonic() + 0.1)
        self.play_until = start + len(samples) / DEVICE_RATE

    def is_finished(self):
        return time.monotonic() > self.play_until

    def _write(self, process, chunks):
        try:
            while (chunk := chunks.get()) is not None:
                process.stdin.write(chunk)
                process.stdin.flush()
        except OSError:
            pass
