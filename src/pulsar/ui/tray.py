from PySide6 import QtCore, QtGui, QtWidgets

from .. import desktop_entry
from ..constants import APP_NAME
from ..i18n import tr
from .icons import icon


def live_icon(app_icon):
    """The app icon with a green dot."""
    pixmap = app_icon.pixmap(128, 128)
    size = pixmap.width()
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtGui.QPen(QtGui.QColor("white"), size * 0.05))
    painter.setBrush(QtGui.QColor("#1fb866"))
    painter.drawEllipse(QtCore.QRectF(size * 0.56, size * 0.56, size * 0.4, size * 0.4))
    painter.end()
    return QtGui.QIcon(pixmap)


class Tray(QtWidgets.QSystemTrayIcon):
    def __init__(self, win):
        super().__init__(win.windowIcon(), win)
        self.live = False
        self.win = win
        self.setToolTip(APP_NAME)
        menu = QtWidgets.QMenu()
        self.status_action = menu.addAction("")
        self.status_action.setEnabled(False)
        self.translate_action = menu.addAction("", win.toggle)
        self.listen_action = menu.addAction("", win.listen_page.toggle)
        menu.addSeparator()
        self.toggle_action = menu.addAction(tr("Show Pulsar"), self.toggle_window)
        menu.addSeparator()
        self.autostart_action = menu.addAction(tr("Start at login"))
        self.autostart_action.setCheckable(True)
        self.autostart_action.toggled.connect(win.set_autostart)
        menu.addSeparator()
        self.quit_action = menu.addAction(tr("Quit"), win.quit_app)
        menu.aboutToShow.connect(self.sync)
        self.menu = menu
        self.setContextMenu(menu)
        self.activated.connect(self.on_activated)
        self.apply_icons()

    def apply_icons(self):
        self.toggle_action.setIcon(icon("window"))
        self.quit_action.setIcon(icon("quit"))

    def show_state(self, state):
        """Shows in the icon, the tooltip and the menu whether a translation runs."""
        text = state["listen_text"] if state["listening"] and not state["running"] else state["text"]
        self.setToolTip(f"{APP_NAME}: {text}")
        self.status_action.setText(text)
        self.translate_action.setText(self.win.toggle_button.text())
        self.translate_action.setEnabled(self.win.toggle_button.isEnabled())
        self.listen_action.setText(tr("Stop listening") if state["listening"] else tr("Translate others"))
        self.listen_action.setEnabled(self.win.listen_page.button.isEnabled())
        live = state["running"] or state["listening"]
        if live != self.live:
            self.live = live
            self.setIcon(live_icon(self.win.windowIcon()) if self.live else self.win.windowIcon())

    def sync(self):
        """Updates the menu before it opens: show or hide, and whether autostart is on."""
        self.toggle_action.setText(tr("Hide Pulsar") if self.win.isVisible() else tr("Show Pulsar"))
        self.autostart_action.blockSignals(True)
        self.autostart_action.setChecked(desktop_entry.autostart_enabled())
        self.autostart_action.blockSignals(False)

    def on_activated(self, reason):
        """Clicking the tray icon shows or hides the window."""
        if reason in (QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
                      QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick):
            self.toggle_window()

    def toggle_window(self):
        """Hides the window if it's visible, otherwise shows it."""
        if self.win.isVisible() and not self.win.isMinimized():
            self.win.hide()
        else:
            self.win.show_window()

    def notify(self, text):
        """Shows a short message at the tray icon."""
        self.showMessage(APP_NAME, text, QtGui.QIcon(self.win.windowIcon()), 4000)
