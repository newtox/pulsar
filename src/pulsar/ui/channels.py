from PySide6 import QtWidgets

from ..i18n import tr
from .dialogs import fix_size


def named(channel):
    """A mixer channel with its key and its own name, if it has one."""
    return channel["key"] if channel["name"] == channel["key"] else f"{channel['key']} · {channel['name']}"


class ChannelsDialog(QtWidgets.QDialog):
    """Chooses the microphone in Equinox, and the virtual input that plays the translation."""

    def __init__(self, parent, channels, cfg):
        super().__init__(parent)
        self.setWindowTitle(tr("Equinox channels"))
        box = QtWidgets.QVBoxLayout(self)
        text = QtWidgets.QLabel(tr("During a translation, Pulsar takes the microphone off its outputs and plays the "
                                   "AI voice there through the virtual input. No app should use that input."))
        text.setWordWrap(True)
        box.addWidget(text)
        form = QtWidgets.QFormLayout()
        self.microphone = self._chooser(channels, "HW", cfg["microphone"])
        self.voice_input = self._chooser(channels, "V", cfg["voice_input"])
        form.addRow(tr("Microphone"), self.microphone)
        form.addRow(tr("AI voice"), self.voice_input)
        box.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox()
        save = buttons.addButton(tr("Save"), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        buttons.addButton(tr("Cancel"), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        fix_size(self, text)

    def _chooser(self, channels, prefix, current):
        chooser = QtWidgets.QComboBox()
        for key, channel in channels.items():
            if key.startswith(prefix):
                chooser.addItem(named(channel), key)
        if chooser.findData(current) < 0:
            chooser.addItem(current, current)
        chooser.setCurrentIndex(chooser.findData(current))
        return chooser
