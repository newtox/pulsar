from PySide6 import QtCore, QtWidgets

from ..i18n import tr


class ListenPage(QtWidgets.QWidget):
    """The tab that translates what others say."""

    def __init__(self, win):
        super().__init__()
        self.win, self.cfg, self.engine = win, win.cfg, win.engine
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(14, 8, 14, 6)
        box.setSpacing(10)
        self.status = QtWidgets.QLabel(objectName="live", wordWrap=True)
        box.addWidget(self.status)
        form = QtWidgets.QFormLayout()
        form.setSpacing(8)
        self.source = QtWidgets.QComboBox()
        self.source.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.source.activated.connect(lambda: win.change(self._source_key(), self.source.currentData()))
        self.target = self._chooser("listen_target", [(name, code) for code, name in win.names.items()])
        self.output = self._chooser("listen_output", [
            (tr("Voice and subtitles"), "both"), (tr("Only voice"), "voice"), (tr("Only subtitles"), "subtitles")])
        self.original = self._chooser("listen_original", [
            (tr("As loud as before"), 0), (tr("Quieter"), 12), (tr("Silent"), 60)])
        form.addRow(tr("Listen to"), self.source)
        form.addRow(tr("Translate into"), self.target)
        form.addRow(tr("Show as"), self.output)
        form.addRow(tr("Original meanwhile"), self.original)
        self.form = form
        box.addLayout(form)
        self.hint = QtWidgets.QLabel(objectName="sub", wordWrap=True)
        box.addWidget(self.hint)
        self.text = QtWidgets.QLabel(objectName="heard", wordWrap=True)
        self.text.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.text.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        box.addWidget(self.text, 1)
        self.button = QtWidgets.QPushButton(objectName="primary")
        self.button.clicked.connect(self.toggle)
        box.addWidget(self.button)

    def _chooser(self, key, options):
        chooser = QtWidgets.QComboBox()
        chooser.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for name, value in options:
            chooser.addItem(name, value)
        chooser.setCurrentIndex(chooser.findData(self.cfg[key]))
        chooser.activated.connect(lambda: self.win.change(key, chooser.currentData()))
        return chooser

    def _source_key(self):
        return "listen_source" if self.engine.uses_equinox() else "listen_app"

    def toggle(self):
        if not self.cfg["gemini_key"]:
            self.win.enter_key()
        elif self.engine.listener.is_running():
            self.engine.call(self.engine.stop_listening)
        else:
            self.engine.call(self.engine.listen, self.cfg["listen_target"])

    def refresh(self, state):
        """Shows what is going on and what was said last."""
        running = state["listening"]
        self.win.show_status(self.status, state["listen_text"], running, state["listen_error"])
        sources = self.engine.sources()
        self._fill_sources(sources)
        for chooser in (self.source, self.target, self.output, self.original):
            chooser.setEnabled(not running)
        self.form.setRowVisible(self.original, self.cfg["listen_output"] != "subtitles")
        self.hint.setText(self._hint(bool(sources)))
        missing = state["needs_key"]
        self.button.setText(tr("Enter the Gemini key …") if missing else tr("Stop") if running else tr("Listen"))
        self.button.setEnabled(running or missing or bool(sources))
        self.text.setText(self.engine.listener.subtitles.current())

    def _hint(self, has_sources):
        if self.engine.uses_equinox():
            if not has_sources:
                return tr("Equinox needs a second virtual input to listen to.")
            return tr("Put Discord, the game or the browser on this channel in Equinox. Everything on it is sent to "
                      "Google, also what others say. Tell them before.")
        if not has_sources:
            return tr("No program plays sound. Start one first.")
        return tr("Everything this program plays is sent to Google, also what others say. Tell them before.")

    def _fill_sources(self, sources):
        if [*sources] != [self.source.itemData(i) for i in range(self.source.count())] or \
                [*sources.values()] != [self.source.itemText(i) for i in range(self.source.count())]:
            self.source.clear()
            for key, name in sources.items():
                self.source.addItem(name, key)
        # Without a choice, it's the first one.
        chosen = self.cfg[self._source_key()]
        self.source.setCurrentIndex(self.source.findData(chosen) if chosen else 0)
