import json
import os
import sys

from PySide6 import QtCore

from ..i18n import tr
from ..log import log


class SubtitleOverlay(QtCore.QObject):
    """Runs the subtitle window, see subtitles.py, and sends it the texts."""

    moved = QtCore.Signal(list)
    failed = QtCore.Signal()
    command = [sys.executable, "-m", "pulsar.ui.subtitles"]

    def __init__(self, parent):
        super().__init__(parent)
        self.process = None
        self.shown = None
        self.is_broken = False
        self.hint_until = QtCore.QDeadlineTimer()

    def show(self, text, position):
        """Shows the text. The first time, it says for a moment where the subtitles are."""
        if self.is_broken:
            return
        if self.process is None:
            self._start(position)
            self.hint_until = QtCore.QDeadlineTimer(8000)
        if not text and not self.hint_until.hasExpired():
            text = tr("The subtitles appear here. Drag them wherever you like.")
        if text != self.shown:
            self.shown = text
            self.process.write(json.dumps(text).encode() + b"\n")

    def close(self):
        """The window closes when nothing can come anymore."""
        self.is_broken = False
        if self.process is not None:
            process, self.process, self.shown = self.process, None, None
            process.closeWriteChannel()
            if not process.waitForFinished(2000):
                process.kill()
                process.waitForFinished(1000)

    def _start(self, position):
        process = QtCore.QProcess(self)
        environment = QtCore.QProcessEnvironment.systemEnvironment()
        source = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        environment.insert("PYTHONPATH", source)
        process.setProcessEnvironment(environment)
        process.readyReadStandardOutput.connect(lambda: self._on_moved(process))
        process.finished.connect(lambda: self._on_finished(process))
        process.start(self.command[0], [*self.command[1:], json.dumps(position)])
        self.process = process

    def _on_finished(self, process):
        """Without X11 there is no window. Starting it again and again wouldn't help."""
        reason = bytes(process.readAllStandardError()).decode("utf-8", "replace").strip()
        process.deleteLater()
        if process is self.process:
            self.process, self.shown, self.is_broken = None, None, True
            log.warning("The subtitle window ended with %s: %s", process.exitCode(), reason)
            self.failed.emit()

    def _on_moved(self, process):
        while process.canReadLine():
            self.moved.emit(json.loads(bytes(process.readLine())))
