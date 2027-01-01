from PySide6 import QtCore, QtGui, QtWidgets

from ..i18n import tr

REWARDS_URL = "https://dashboard.twitch.tv/viewer-rewards/channel-points/rewards"


class TwitchPage(QtWidgets.QWidget):
    """The tab for the channel point reward."""

    def __init__(self, win, durations):
        super().__init__()
        self.win, self.cfg, self.engine = win, win.cfg, win.engine
        self.reward = win.engine.reward
        self.opened = None
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(14, 8, 14, 6)
        box.setSpacing(10)
        self.status = QtWidgets.QLabel(objectName="live", wordWrap=True)
        box.addWidget(self.status)
        self.form = QtWidgets.QFormLayout()
        self.form.setSpacing(8)
        self.channel = QtWidgets.QLabel()
        self.duration = QtWidgets.QComboBox()
        for name, seconds in durations:
            self.duration.addItem(name, seconds)
        self.duration.setCurrentIndex(self.duration.findData(self.cfg["reward_seconds"]))
        self.duration.activated.connect(lambda: win.change("reward_seconds", self.duration.currentData()))
        self.form.addRow(tr("Channel"), self.channel)
        self.form.addRow(tr("Duration"), self.duration)
        box.addLayout(self.form)
        self.hint = QtWidgets.QLabel(objectName="sub", wordWrap=True)
        box.addWidget(self.hint)
        self.code = QtWidgets.QLabel(objectName="heard")
        self.code.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.code.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.code)
        self.last = QtWidgets.QLabel(wordWrap=True)
        self.last.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        box.addWidget(self.last)
        box.addStretch(1)
        row = QtWidgets.QHBoxLayout()
        self.edit = QtWidgets.QPushButton(tr("Price and name …"))
        self.edit.setToolTip(tr("Opens the reward on Twitch"))
        self.edit.clicked.connect(lambda: self._open(REWARDS_URL))
        self.sign_out = QtWidgets.QPushButton(tr("Sign out"))
        self.sign_out.clicked.connect(lambda: self.engine.call(self.reward.sign_out))
        row.addWidget(self.edit)
        row.addWidget(self.sign_out)
        box.addLayout(row)
        self.button = QtWidgets.QPushButton(objectName="primary")
        self.button.clicked.connect(self.press)
        box.addWidget(self.button)

    def press(self):
        """Does what the big button says."""
        if self.reward.login:
            self.engine.call(self.reward.cancel_sign_in)
        elif self.reward.twitch.channel:
            self.engine.call(self.reward.switch, not self.reward.active)
        else:
            self.engine.call(self.reward.sign_in)

    def refresh(self):
        reward, login, channel = self.reward, self.reward.login, self.reward.twitch.channel
        self.win.show_status(self.status, reward.text(), reward.connected, reward.error)
        for label in (self.channel, self.duration):
            self.form.setRowVisible(label, bool(channel))
        self.channel.setText(channel["name"] if channel else "")
        self.edit.setVisible(bool(channel))
        self.sign_out.setVisible(bool(channel))
        self.code.setVisible(bool(login))
        self.code.setText(login["code"] if login else "")
        self.last.setText(reward.last)
        if login:
            self.hint.setText(tr("Your browser opens Twitch. Check that it shows this code and that you are signed in "
                                 "with your streaming channel, then confirm."))
            self.button.setText(tr("Cancel"))
            if login["code"] and self.opened != login["code"]:
                self.opened = login["code"]
                self._open(login["url"])
        elif channel:
            self.hint.setText(tr("Viewers write a language into the reward and you speak it. They only see the reward "
                                 "while it's switched on. If something doesn't work, they get their points back."))
            self.button.setText(tr("Hide the reward") if reward.active else tr("Show the reward"))
        else:
            self.hint.setText(tr("Let viewers choose with channel points which language you speak. Your channel has to "
                                 "be affiliate or partner."))
            self.button.setText(tr("Sign in to Twitch"))

    def _open(self, url):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))
