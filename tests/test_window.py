import pytest
from PySide6 import QtCore, QtTest, QtWidgets

from conftest import FakePlayer, wait_for
from pulsar.ui.channels import ChannelsDialog
from pulsar.ui.key_dialog import KeyDialog
from pulsar.ui.style import COLORS, apply_theme
from pulsar.ui.window import MainWindow


def settle(check):
    def step():
        QtWidgets.QApplication.processEvents()
        return check()
    wait_for(step)


@pytest.fixture
def window(engine, cfg):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    apply_theme(app, "dark")
    window = MainWindow(cfg, engine)
    window.show()
    yield window
    window.timer.stop()
    window.hide()


def listed(window):
    return [window.list.item(row).text() for row in range(window.list.count())]


def test_search_and_start(window, cfg, mixer):
    assert window.toggle_button.text() == "Start: English" and "German" not in listed(window)
    QtTest.QTest.keyClicks(window.search, "ja")
    assert listed(window)[:2] == ["Japanese", "Javanese"]
    QtTest.QTest.keyClick(window.search, QtCore.Qt.Key.Key_Down)
    assert cfg["target"] == "jv"
    QtTest.QTest.keyClick(window.search, QtCore.Qt.Key.Key_Return)
    settle(lambda: window.status.text().startswith("Live: Javanese") and FakePlayer.played)
    assert window.toggle_button.text() == "Stop" and not window.test_button.isEnabled()
    window.toggle_button.click()
    settle(lambda: window.status.text() == "Ready")
    assert mixer.routes()["HW1"] == ["B1", "B2"]


def test_hear_yourself(window, cfg):
    window.monitor_button.click()
    settle(lambda: cfg["monitor"] and window.monitor_button.isChecked())
    window.engine.call(window.engine.set_monitor, False)
    settle(lambda: not window.monitor_button.isChecked())


def test_own_language_disappears(window, cfg):
    window.spoken.setCurrentIndex(window.spoken.findData("en"))
    window.spoken.activated.emit(window.spoken.currentIndex())
    assert "English" not in listed(window) and "German" in listed(window) and cfg["target"] != "en"
    settle(lambda: window.state["speaks"] == "en")


def test_nothing_found(window):
    window.search.setText("xyz")
    assert listed(window) == [] and not window.toggle_button.isEnabled()


def test_missing_key(window, cfg):
    cfg["gemini_key"] = ""
    window.refresh()
    assert window.key_button.isVisible() and not window.toggle_button.isEnabled()
    dialog = KeyDialog(window, "")
    dialog.field.setText(" abc ")
    assert dialog.key() == "abc"


def test_channels(window, cfg):
    dialog = ChannelsDialog(window, window.engine.mixer.channels, cfg)
    assert dialog.microphone.currentText() == "HW1 · Rode"
    assert dialog.voice_input.currentText() == "V1 · System Audio"


def test_theme_reaches_the_control_page(window):
    window.set_theme("light")
    window.set_accent("green")
    assert window.engine.colors == COLORS and COLORS["window"] == "#f3f4fb"


def test_outputs_say_who_hears_what(window, cfg, mixer):
    settle(lambda: window.output.count() == 3)
    assert window.output.isVisible() and window.output.itemText(1) == "Only Equinox-B1 · Main Mic"
    window.output.setCurrentIndex(window.output.findData("B2"))
    window.output.activated.emit(window.output.currentIndex())
    settle(lambda: "Equinox-B1 · Main Mic as a microphone keep hearing your own" in window.output_hint.text())
    mixer.channel("HW1")["routes"].remove("B2")
    settle(lambda: not window.output.isVisible() and not window.output_hint.isVisible())


def test_windows_cant_fill_the_screen(window, cfg):
    for dialog in (KeyDialog(window, ""), ChannelsDialog(window, window.engine.mixer.channels, cfg)):
        dialog.show()
        QtWidgets.QApplication.processEvents()
        assert dialog.minimumSize() == dialog.maximumSize() == dialog.size()
        text = dialog.findChild(QtWidgets.QLabel)
        assert text.height() >= text.heightForWidth(text.width())
        dialog.close()
    assert window.maximumHeight() <= 900


def test_listening_tab(window, cfg, mixer):
    page = window.listen_page
    settle(lambda: page.source.count() == 1)
    assert page.source.itemText(0) == "V2 · Discord" and page.button.text() == "Listen"
    page.button.click()
    settle(lambda: page.text.text().startswith("Hello"))
    assert page.status.property("kind") == "live" and not page.source.isEnabled()
    page.button.click()
    settle(lambda: page.button.text() == "Listen" and page.target.isEnabled())
    page.output.setCurrentIndex(page.output.findData("subtitles"))
    page.output.activated.emit(page.output.currentIndex())
    settle(lambda: cfg["listen_output"] == "subtitles" and not page.form.isRowVisible(page.original))
