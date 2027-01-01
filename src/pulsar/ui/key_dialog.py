from PySide6 import QtWidgets

from ..i18n import tr
from .dialogs import fix_size

KEY_URL = "https://aistudio.google.com/apikey"


class KeyDialog(QtWidgets.QDialog):
    def __init__(self, parent, key):
        super().__init__(parent)
        self.setWindowTitle(tr("Gemini key"))
        box = QtWidgets.QVBoxLayout(self)
        text = QtWidgets.QLabel(
            tr("The translation needs a key for Google's Gemini. Create one for free at {link} and paste it here.",
               link=f'<a href="{KEY_URL}">aistudio.google.com</a>')
            + "<br><br>" + tr("Without a payment method at Google it can't cost anything. Google may use what you "
                              "say to improve its products then."))
        text.setWordWrap(True)
        text.setOpenExternalLinks(True)
        box.addWidget(text)
        self.field = QtWidgets.QLineEdit(key)
        self.field.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.field.setPlaceholderText(tr("Key"))
        box.addWidget(self.field)
        buttons = QtWidgets.QDialogButtonBox()
        save = buttons.addButton(tr("Save"), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        buttons.addButton(tr("Cancel"), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        fix_size(self, text)

    def key(self):
        return self.field.text().strip()
