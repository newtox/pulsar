"""The subtitles over other windows. They run as a program of their own, which always uses X11:
under Wayland, a window can neither choose its place nor stay above a game.
"""
import json
import os
import sys
import threading

from PySide6 import QtCore, QtWidgets

MAX_WIDTH = 900
MARGIN = 80
HINT_MS = 8000


class SubtitleWindow(QtWidgets.QWidget):
    """Shows the text it gets and grows upwards, so the last line stays where the user dragged it."""

    def __init__(self, anchor):
        # KWin keeps windows that bypass it above everything else, even above a game in fullscreen.
        super().__init__(None, QtCore.Qt.WindowType.FramelessWindowHint
                         | QtCore.Qt.WindowType.BypassWindowManagerHint
                         | QtCore.Qt.WindowType.WindowStaysOnTopHint
                         | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(QtCore.Qt.CursorShape.SizeAllCursor)
        # The middle of the lower edge.
        self.anchor = QtCore.QPoint(*anchor) if anchor else None
        self.grabbed = None
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.label = QtWidgets.QLabel(alignment=QtCore.Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.label.setStyleSheet("background: rgba(0, 0, 0, 180); color: white; border-radius: 12px;"
                                 " padding: 10px 22px; font-size: 17pt; font-weight: 600;")
        box.addWidget(self.label)

    def show_text(self, text):
        """Shows the text. An empty one hides the window."""
        if not text:
            self.hide()
            return
        self.label.setText(text)
        self._place()
        self.show()
        self.raise_()

    def _screen(self):
        app = QtWidgets.QApplication
        return (self.anchor and app.screenAt(self.anchor)) or app.primaryScreen()

    def _place(self):
        area = self._screen().geometry()
        if self.anchor is None or not area.contains(self.anchor):
            # The screen it was on may be gone.
            self.anchor = QtCore.QPoint(area.center().x(), area.bottom() - MARGIN)
        width = min(MAX_WIDTH, area.width() * 4 // 5)
        # A wrapping label would rather be narrow and high than wide.
        self.label.setWordWrap(False)
        width = min(width, self.label.sizeHint().width())
        self.label.setWordWrap(True)
        height = self.label.heightForWidth(width)
        left = min(max(self.anchor.x() - width // 2, area.left()), area.right() + 1 - width)
        top = max(self.anchor.y() - height, area.top())
        self.setGeometry(left, top, width, height)

    def mousePressEvent(self, event):
        self.grabbed = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.grabbed is not None:
            self.move(event.globalPosition().toPoint() - self.grabbed)

    def mouseReleaseEvent(self, _event):
        """Tells Pulsar the new place, which saves it."""
        self.grabbed = None
        rect = self.geometry()
        self.anchor = QtCore.QPoint(rect.center().x(), rect.bottom())
        print(json.dumps([self.anchor.x(), self.anchor.y()]), flush=True)


class Reader(QtCore.QObject):
    """Reads one JSON string per line from Pulsar, in another thread."""
    text = QtCore.Signal(str)
    ended = QtCore.Signal()

    def start(self):
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in sys.stdin:
            self.text.emit(json.loads(line))
        self.ended.emit()


def main():
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    # Pulsar's own style and platform theme don't matter here and only make the start slower.
    os.environ.pop("QT_QPA_PLATFORMTHEME", None)
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    window = SubtitleWindow(json.loads(sys.argv[1]))
    reader = Reader()
    reader.text.connect(window.show_text)
    reader.ended.connect(app.quit)
    reader.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
