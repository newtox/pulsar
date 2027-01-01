import os

from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__, desktop_entry
from ..accents import accent_icon, accent_names
from ..config import save_config
from ..constants import APP_NAME, RESOURCES, TWITCH_CLIENT_ID
from ..i18n import available_languages, tr
from ..languages import language_names, same_language, search
from .channels import ChannelsDialog, MicrophoneDialog
from .icons import icon
from .key_dialog import KeyDialog
from .listen import ListenPage
from .locate import install_path, reveal, show_location_label
from .style import COLORS, apply_theme
from .twitch import TwitchPage
from .update import Updater

ICON_PATH = RESOURCES / "icon.png"
REPO_URL = "https://github.com/newtox/pulsar"
REFRESH_MS = 250
DURATIONS = (30, 60, 120, 300, 600)


def duration_name(seconds):
    return tr("{n} s", n=seconds) if seconds < 60 or seconds % 60 else tr("{n} min", n=seconds // 60)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, cfg, engine):
        super().__init__()
        self.cfg, self.engine = cfg, engine
        self.tray = None
        self.restart_requested = False
        self.update_path = None
        self.names = language_names()
        self.state = engine.state()
        self.updater = Updater(self)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QtGui.QIcon(str(ICON_PATH)))
        # There is nothing in it that could use a whole screen.
        self.setMaximumSize(640, 900)
        self.resize(*(cfg["window"] or (460, 640)))
        self.menu_icons = []
        self._build()
        self._build_menu()
        hints = QtWidgets.QApplication.instance().styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self.on_color_scheme)
        self.restyle()
        self.fill_languages()
        self.timer = QtCore.QTimer(self, interval=REFRESH_MS, timeout=self.refresh)
        self.timer.start()
        self.search.setFocus()
        self.refresh()
        if cfg["update_check"]:
            QtCore.QTimer.singleShot(8000, lambda: self.updater.check_now(manual=False))

    # The update dialog reports its progress through this.
    @property
    def status_note(self):
        return self.note.text()

    @status_note.setter
    def status_note(self, text):
        self.note.setText(text)

    def _build(self):
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.setCentralWidget(self.tabs)
        speak = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(speak)
        box.setContentsMargins(14, 8, 14, 6)
        box.setSpacing(10)
        self.status = QtWidgets.QLabel()
        self.status.setObjectName("live")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.key_button = QtWidgets.QPushButton(tr("Enter the Gemini key …"))
        self.key_button.setObjectName("primary")
        self.key_button.clicked.connect(self.enter_key)
        box.addWidget(self.key_button)

        form = QtWidgets.QFormLayout()
        form.setSpacing(8)
        self.spoken = QtWidgets.QComboBox()
        for code, name in self.names.items():
            self.spoken.addItem(name, code)
        self.spoken.activated.connect(lambda: self.change("spoken", self.spoken.currentData()))
        form.addRow(tr("I speak"), self.spoken)
        self.output = QtWidgets.QComboBox()
        self.output.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.output.activated.connect(lambda: self.change("output", self.output.currentData()))
        form.addRow(tr("AI voice on"), self.output)
        self.form = form
        box.addLayout(form)
        self.output_hint = QtWidgets.QLabel()
        self.output_hint.setObjectName("sub")
        self.output_hint.setWordWrap(True)
        box.addWidget(self.output_hint)

        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText(tr("Translate into …"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill_languages)
        self.search.returnPressed.connect(self.toggle)
        self.search.installEventFilter(self)
        box.addWidget(self.search)
        self.list = QtWidgets.QListWidget()
        self.list.setAccessibleName(tr("Translate into …"))
        self.list.currentItemChanged.connect(self._on_language)
        self.list.itemDoubleClicked.connect(lambda _item: self.toggle())
        box.addWidget(self.list, 1)

        row = QtWidgets.QHBoxLayout()
        self.duration = QtWidgets.QComboBox()
        self.duration.setToolTip(tr("Duration"))
        self.duration.setAccessibleName(tr("Duration"))
        for seconds in sorted({*DURATIONS, self.cfg["seconds"]}):
            self.duration.addItem(duration_name(seconds), seconds)
        self.duration.activated.connect(lambda: self.change("seconds", self.duration.currentData()))
        self.test_button = QtWidgets.QPushButton(tr("Test"))
        self.test_button.setToolTip(tr("Only you hear the translation"))
        self.test_button.clicked.connect(lambda: self.start(test=True))
        self.monitor_button = QtWidgets.QPushButton(tr("Hear yourself"))
        self.monitor_button.setCheckable(True)
        self.monitor_button.setToolTip(tr("You hear the translation that the others get"))
        self.monitor_button.clicked.connect(lambda on: self.engine.call(self.engine.set_monitor, on))
        self.toggle_button = QtWidgets.QPushButton()
        self.toggle_button.setObjectName("primary")
        self.toggle_button.clicked.connect(self.toggle)
        row.addWidget(self.duration)
        row.addWidget(self.test_button)
        row.addWidget(self.monitor_button)
        row.addWidget(self.toggle_button, 1)
        box.addLayout(row)
        self.tabs.addTab(speak, tr("Speak"))
        self.listen_page = ListenPage(self)
        self.tabs.addTab(self.listen_page, tr("Listen"))
        # A build without the ID can't sign in anybody.
        self.twitch_page = None
        if TWITCH_CLIENT_ID:
            self.twitch_page = TwitchPage(self, [(duration_name(seconds), seconds) for seconds in
                                                 sorted({*DURATIONS, self.cfg["reward_seconds"]})])
            self.tabs.addTab(self.twitch_page, "Twitch")
        self.note = QtWidgets.QLabel()
        self.note.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.statusBar().addWidget(self.note, 1)

    def _build_menu(self):
        bar = self.menuBar()
        file_menu = bar.addMenu(tr("&File"))
        self._mark(file_menu.addAction(tr("Open control page in the browser"), self.open_control_page), "link")
        self._mark(file_menu.addAction(tr("Copy address of the subtitles for speaking"),
                                   lambda: self.copy_address("/")), "copy")
        self._mark(file_menu.addAction(tr("Copy address of the subtitles for listening"),
                                   lambda: self.copy_address("/others")), "copy")
        file_menu.addSeparator()
        self._mark(file_menu.addAction(tr("Quit"), self.quit_app), "quit").setShortcut(QtGui.QKeySequence("Ctrl+Q"))

        settings = bar.addMenu(tr("&Settings"))
        self._mark(settings.addAction(tr("Gemini key …"), self.enter_key), "key")
        self.devices_action = self._mark(settings.addAction("", self.choose_devices), "route")
        equinox = settings.addAction(tr("Work with Equinox"))
        equinox.setCheckable(True)
        equinox.setChecked(self.engine.uses_equinox())
        equinox.toggled.connect(self.use_equinox)
        settings.addSeparator()
        themes = (("dark", tr("Dark")), ("light", tr("Light")), ("system", tr("System")))
        self._choices(settings, tr("Theme"), "theme", themes, self.cfg["theme"], self.set_theme)
        self._choices(settings, tr("Accent color"), "palette", accent_names(), self.cfg["accent"], self.set_accent,
                      accent_icon)
        self._choices(settings, tr("Language"), "link", available_languages().items(), self.cfg["language"],
                      self.set_language)
        settings.addSeparator()
        autostart = settings.addAction(tr("Start at login"))
        autostart.setCheckable(True)
        autostart.setChecked(desktop_entry.autostart_enabled())
        autostart.toggled.connect(self.set_autostart)
        self.autostart_action = autostart
        tray = settings.addAction(tr("Minimize to tray on close"))
        tray.setCheckable(True)
        tray.setChecked(self.cfg["close_to_tray"])
        tray.setEnabled(QtWidgets.QSystemTrayIcon.isSystemTrayAvailable())
        tray.toggled.connect(lambda on: self._set("close_to_tray", on))
        settings.addSeparator()
        if os.environ.get("APPIMAGE"):
            self._mark(settings.addAction(tr("Add to application menu"), self.add_to_app_menu), "menu_add")
            self._mark(settings.addAction(tr("Remove from application menu"), self.remove_from_app_menu),
                       "menu_remove")
            settings.addSeparator()
        auto = settings.addAction(tr("Check for updates at start"))
        auto.setCheckable(True)
        auto.setChecked(self.cfg["update_check"])
        auto.toggled.connect(lambda on: self._set("update_check", on))

        help_menu = bar.addMenu(tr("&Help"))
        self._mark(help_menu.addAction(tr("Project on GitHub"),
                                       lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(REPO_URL))), "github")
        self._mark(help_menu.addAction(show_location_label(), self.show_location), "folder")
        help_menu.addSeparator()
        self._mark(help_menu.addAction(tr("Check for updates …"), lambda: self.updater.check_now(manual=True)),
                   "update")
        help_menu.addSeparator()
        self._mark(help_menu.addAction(tr("About {app}", app=APP_NAME), self.show_about), "info")

    def apply_icons(self):
        """Redraws all icons in the current theme's colors."""
        for action, name in self.menu_icons:
            action.setIcon(icon(name))

    def _set(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)

    # Translation

    def change(self, key, value):
        self.engine.call(self.engine.set, key, value)
        if key == "spoken":
            # The list depends on it right away, not only after the engine's turn.
            self.cfg[key] = value
            self.fill_languages()

    def fill_languages(self):
        """Lists the languages that match the search, without the one the user speaks."""
        text = self.search.text()
        codes = [code for code in search(self.names, text) if not same_language(code, self.cfg["spoken"])]
        chosen = codes[0] if codes and (text or self.cfg["target"] not in codes) else self.cfg["target"]
        self.list.blockSignals(True)
        self.list.clear()
        for code in codes:
            item = QtWidgets.QListWidgetItem(self.names[code])
            item.setData(QtCore.Qt.ItemDataRole.UserRole, code)
            self.list.addItem(item)
            if code == chosen:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self._on_language(self.list.currentItem())

    def _on_language(self, item, _previous=None):
        if item is not None:
            code = item.data(QtCore.Qt.ItemDataRole.UserRole)
            if code != self.cfg["target"]:
                self._set("target", code)
            self.list.scrollToItem(item)
        self.refresh()

    def eventFilter(self, _widget, event):
        """The arrow keys in the search field move through the list."""
        if event.type() == QtCore.QEvent.Type.KeyPress and event.key() in (QtCore.Qt.Key.Key_Up,
                                                                           QtCore.Qt.Key.Key_Down):
            step = 1 if event.key() == QtCore.Qt.Key.Key_Down else -1
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
            return True
        return False

    def start(self, test=False):
        if self.list.currentItem() is not None:
            self.engine.call(self.engine.translate, self.cfg["target"], self.cfg["seconds"], test)

    def toggle(self):
        if self.engine.is_running():
            self.engine.call(self.engine.stop_translation)
        else:
            self.start()

    def refresh(self):
        """Shows what is going on, also when a stream deck or the control page changed something."""
        self.state = state = self.engine.state()
        running = state["running"]
        self.show_status(self.status, state["text"], running, state["error"])
        self.key_button.setVisible(state["needs_key"])
        if self.spoken.currentData() != state["speaks"]:
            self.spoken.setCurrentIndex(self.spoken.findData(state["speaks"]))
            self.fill_languages()
        self._show_outputs(state["outputs"], state["output"])
        if microphone := state["virtual_microphone"]:
            self.output_hint.setText(
                tr("In Discord, in games and for your stream, choose {microphone} as the microphone.",
                   microphone=microphone))
            self.output_hint.show()
        self.devices_action.setText(tr("Microphone …") if microphone else tr("Equinox channels …"))
        self.duration.setCurrentIndex(self.duration.findData(self.cfg["seconds"]))
        item = self.list.currentItem()
        ready = item is not None and not state["needs_key"] and state["state"] != "waiting"
        start = tr("Start: {language}", language=item.text()) if item is not None else tr("Start")
        self.toggle_button.setText(tr("Stop") if running else start)
        self.toggle_button.setEnabled(running or ready)
        self.test_button.setEnabled(ready and not running)
        self.monitor_button.setChecked(state["monitor"])
        self.listen_page.refresh(state)
        if self.twitch_page:
            self.twitch_page.refresh()
        if self.tray is not None:
            self.tray.show_state(state)

    def show_status(self, label, text, running, error):
        """Green while something runs, yellow after an error."""
        kind = "live" if running else "error" if error else ""
        label.setText(text)
        if label.property("kind") != kind:
            label.setProperty("kind", kind)
            label.style().polish(label)

    def _show_outputs(self, outputs, chosen):
        """Offers the outputs of the microphone and says who hears what. Nothing to choose with a single one."""
        self.form.setRowVisible(self.output, len(outputs) > 1)
        self.output_hint.setVisible(len(outputs) > 1)
        options = [(tr("All outputs"), ""), *((tr("Only {output}", output=name), key) for key, name in outputs.items())]
        if options != [(self.output.itemText(i), self.output.itemData(i)) for i in range(self.output.count())]:
            self.output.clear()
            for text, key in options:
                self.output.addItem(text, key)
        self.output.setCurrentIndex(self.output.findData(chosen))
        others = ", ".join(name for key, name in outputs.items() if key != chosen)
        self.output_hint.setText(
            tr("Programs that use {others} as a microphone keep hearing your own voice.", others=others) if chosen
            else tr("Everybody hears the translation: {others}", others=others))

    # Setup

    def enter_key(self):
        dialog = KeyDialog(self, self.cfg["gemini_key"])
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.change("gemini_key", dialog.key())

    def choose_devices(self):
        """Lets the user choose the microphone, and with Equinox the channel of the AI voice."""
        mixer = self.engine.mixer
        with_equinox = self.engine.uses_equinox()
        # While it changes from one to the other, there is nothing to choose yet.
        if not hasattr(mixer, "channels" if with_equinox else "microphones"):
            return
        dialog = (ChannelsDialog(self, mixer.channels, self.cfg) if with_equinox
                  else MicrophoneDialog(self, mixer.microphones, self.cfg))
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            if with_equinox:
                self._set("microphone", dialog.microphone.currentData())
                self._set("voice_input", dialog.voice_input.currentData())
            else:
                self._set("solo_microphone", dialog.microphone.currentData())
            self.engine.reconnect()

    def use_equinox(self, on):
        self._set("mixer", "equinox" if on else "solo")
        self.engine.reconnect()

    def address(self, path):
        return f"http://127.0.0.1:{self.engine.port}{path}"

    def copy_address(self, path):
        QtWidgets.QApplication.clipboard().setText(self.address(path))
        self.note.setText(tr("Copied. Add it as a browser source, e.g. 1920 × 300."))

    def open_control_page(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(self.address("/control")))

    # Window

    def restyle(self):
        """Applies the theme and the accent color, also to the control page."""
        apply_theme(QtWidgets.QApplication.instance(), self.cfg["theme"], self.cfg["accent"])
        self.engine.colors = dict(COLORS)
        self.apply_icons()
        if self.tray is not None:
            self.tray.apply_icons()

    def show_about(self):
        QtWidgets.QMessageBox.about(
            self, tr("About {app}", app=APP_NAME),
            f"<h3>{APP_NAME} {__version__}</h3>"
            f"<p>{tr('Speak another language live with an AI voice.')}</p>"
            f'<p><a href="{REPO_URL}">{REPO_URL}</a></p>'
            f"<p>{tr('Unofficial project, not affiliated with Google.')}</p>")

    def show_window(self):
        """Brings the window to the front, also from the tray."""
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        self.updater.show_pending()

    def _choices(self, menu, title, glyph, options, current, action, picture=None):
        """Adds a submenu where one of the options is checked."""
        sub = menu.addMenu(title)
        self._mark(sub.menuAction(), glyph)
        group = QtGui.QActionGroup(self)
        for value, label in options:
            entry = sub.addAction(label)
            if picture:
                entry.setIcon(picture(value))
            entry.setCheckable(True)
            entry.setChecked(value == current)
            entry.triggered.connect(lambda _=False, v=value: action(v))
            group.addAction(entry)

    def _mark(self, action, name):
        """Remembers which icon the menu action gets, so it can be redrawn when the theme changes."""
        self.menu_icons.append((action, name))
        return action

    def set_theme(self, name):
        self._set("theme", name)
        self.restyle()

    def set_accent(self, name):
        self._set("accent", name)
        self.restyle()

    def on_color_scheme(self, _scheme):
        """Follows the system's light or dark mode when the theme is set to system."""
        if self.cfg["theme"] == "system":
            self.restyle()

    def set_language(self, code):
        """Saves the language and offers to restart, because it only applies at startup."""
        if code == self.cfg["language"]:
            return
        self._set("language", code)
        answer = QtWidgets.QMessageBox.question(
            self, APP_NAME, tr("The language will change after a restart. Restart now?"))
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self.restart_requested = True
            QtWidgets.QApplication.quit()

    def set_autostart(self, on):
        """Adds or removes Pulsar from the desktop's autostart."""
        try:
            if on:
                desktop_entry.enable_autostart()
            else:
                desktop_entry.disable_autostart()
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, APP_NAME, tr("Could not change the autostart: {error}", error=e))
        self.autostart_action.blockSignals(True)
        self.autostart_action.setChecked(desktop_entry.autostart_enabled())
        self.autostart_action.blockSignals(False)

    def add_to_app_menu(self):
        try:
            desktop_entry.install(os.environ["APPIMAGE"], ICON_PATH)
        except (OSError, KeyError) as e:
            QtWidgets.QMessageBox.warning(self, APP_NAME, tr("Could not create the menu entry: {error}", error=e))
            return
        QtWidgets.QMessageBox.information(
            self, APP_NAME,
            tr("{app} is now in your application menu. If you move the AppImage, add it again.", app=APP_NAME))

    def remove_from_app_menu(self):
        desktop_entry.remove()
        self.note.setText(tr("Menu entry removed."))

    def offer_app_menu(self):
        """Asks once whether to add the AppImage to the application menu, if it isn't there yet."""
        appimage = os.environ.get("APPIMAGE")
        if not appimage or self.cfg["menu_entry_asked"] or desktop_entry.is_installed(appimage):
            return
        self._set("menu_entry_asked", True)
        answer = QtWidgets.QMessageBox.question(self, APP_NAME, tr("Add {app} to your application menu?", app=APP_NAME))
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self.add_to_app_menu()

    def show_location(self):
        """Shows the AppImage or install folder in the file manager, or its path if that doesn't work."""
        path = install_path()
        if not reveal(path):
            QtWidgets.QMessageBox.information(self, APP_NAME, str(path))

    def closeEvent(self, event):
        """Closing hides the window in the tray if that's turned on, otherwise it quits."""
        if not (self.isMaximized() or self.isFullScreen()):
            self._set("window", [self.width(), self.height()])
        if self.tray is not None and self.cfg["close_to_tray"]:
            event.ignore()
            self.hide()
            return
        event.accept()
        QtWidgets.QApplication.quit()

    def quit_app(self):
        QtWidgets.QApplication.quit()
