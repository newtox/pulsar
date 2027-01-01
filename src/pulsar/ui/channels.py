from PySide6 import QtWidgets

from ..i18n import tr
from .dialogs import fix_size


def named(channel):
    """A mixer channel with its key and its own name, if it has one."""
    return channel["key"] if channel["name"] == channel["key"] else f"{channel['key']} · {channel['name']}"


class DeviceDialog(QtWidgets.QDialog):
    """A text, some choices below it, and the buttons to save or cancel."""

    def __init__(self, parent, title, text):
        super().__init__(parent)
        self.setWindowTitle(title)
        box = QtWidgets.QVBoxLayout(self)
        label = QtWidgets.QLabel(text, wordWrap=True)
        box.addWidget(label)
        self.form = QtWidgets.QFormLayout()
        box.addLayout(self.form)
        buttons = QtWidgets.QDialogButtonBox()
        save = buttons.addButton(tr("Save"), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        buttons.addButton(tr("Cancel"), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        fix_size(self, label)

    def add_chooser(self, label, options, current):
        """Adds a choice. The current one is offered even if it isn't there right now."""
        chooser = QtWidgets.QComboBox()
        # A long device name must not make the dialog wider.
        chooser.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for value, name in {**options, **({} if current in options else {current: current})}.items():
            chooser.addItem(name, value)
        chooser.setCurrentIndex(chooser.findData(current))
        self.form.addRow(label, chooser)
        return chooser


class ChannelsDialog(DeviceDialog):
    """Chooses the microphone in Equinox, and the virtual input that plays the translation."""

    def __init__(self, parent, channels, cfg):
        super().__init__(parent, tr("Equinox channels"),
                         tr("During a translation, Pulsar takes the microphone off its outputs and plays the "
                            "AI voice there through the virtual input. No app should use that input."))

        def those(prefix):
            return {key: named(channel) for key, channel in channels.items() if key.startswith(prefix)}

        self.microphone = self.add_chooser(tr("Microphone"), those("HW"), cfg["microphone"])
        self.voice_input = self.add_chooser(tr("AI voice"), those("V"), cfg["voice_input"])


class MicrophoneDialog(DeviceDialog):
    """Chooses the microphone that Pulsar-Mic passes on."""

    def __init__(self, parent, microphones, cfg):
        super().__init__(parent, tr("Microphone"),
                         tr("Choose the microphone you speak into. In Discord, in games and for your stream, choose "
                            "Pulsar-Mic instead: it carries your voice, and the AI voice during a translation."))
        self.microphone = self.add_chooser(tr("Microphone"), {"": tr("Default of the system"), **microphones},
                                           cfg["solo_microphone"])
