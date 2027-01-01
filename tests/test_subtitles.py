import sys

import pytest
from PySide6 import QtCore, QtWidgets

from pulsar.ui.overlay import SubtitleOverlay
from pulsar.ui.subtitles import SubtitleWindow
from test_window import settle

# Answers every text with a position, like a user who drags the window right away.
CHILD = "import sys\nfor line in sys.stdin: print('[7, %d]' % len(line), flush=True)"


@pytest.fixture
def overlay(monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(SubtitleOverlay, "command", [sys.executable, "-c", CHILD])
    overlay = SubtitleOverlay(app)
    overlay.positions = []
    overlay.moved.connect(overlay.positions.append)
    yield overlay
    overlay.close()


def test_texts_go_to_the_window_and_its_place_comes_back(overlay):
    overlay.show("", None)
    settle(lambda: overlay.positions)
    overlay.show("Hallo", None)
    overlay.show("Hallo", None)
    settle(lambda: len(overlay.positions) == 2)
    assert overlay.positions[1] == [7, 8]
    overlay.close()
    assert overlay.process is None and not overlay.is_broken


def test_a_window_that_cant_open_is_tried_only_once(overlay, monkeypatch):
    monkeypatch.setattr(SubtitleOverlay, "command", [sys.executable, "-c", "raise SystemExit(1)"])
    failures = []
    overlay.failed.connect(lambda: failures.append(1))
    overlay.show("Hallo", None)
    settle(lambda: failures)
    overlay.show("Hallo", None)
    assert overlay.process is None
    overlay.close()
    assert not overlay.is_broken


def test_subtitles_grow_upwards_from_their_place(overlay):
    window = SubtitleWindow([400, 500])
    window.show_text("Hallo")
    small = window.geometry()
    window.show_text("Hallo, das hier ist ein sehr langer Satz. " * 4)
    large = window.geometry()
    assert large.bottom() == small.bottom() and large.height() > small.height()
    assert window.screen().geometry().contains(large)
    window.show_text("")
    assert not window.isVisible()
    gone = SubtitleWindow([99999, 99999])
    gone.show_text("Hallo")
    assert gone.screen().geometry().contains(gone.geometry())
    assert isinstance(gone.anchor, QtCore.QPoint)
