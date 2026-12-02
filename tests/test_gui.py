import time

import pytest



def test_gui_search_and_real_priority_preview(lab, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    from chewing_tweaker.gui.window import Window

    app = qt.QApplication.instance() or qt.QApplication([])
    window = Window("zh-TW", lab.env.user)
    window.service = lab
    window.show()

    def wait():
        deadline = time.monotonic() + 10
        while window.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not window.busy

    try:
        window.search_text.setText("ㄇㄚ˙")
        window.search_button.click()
        wait()
        assert window.table.rowCount() == 2
        row = next(i for i in range(window.table.rowCount()) if window.table.item(i, 0).text() == "嗎")
        window.table.selectRow(row)
        window.priority.click()
        wait()
        assert window.pending.after.menu[0] == "嗎"
        assert window.pending.after.committed == "嗎"
        assert "變更後" in window.output.toPlainText()
        assert window.apply_button.isEnabled()
        assert not lab.env.override.exists()
    finally:
        window.close()


def test_font_size_changes_live_and_is_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    core = pytest.importorskip("PySide6.QtCore")
    from chewing_tweaker.gui import window

    app = qt.QApplication.instance() or qt.QApplication([])
    old_font = app.font()
    settings_file = str(tmp_path / "appearance.ini")

    def settings(*_):
        return core.QSettings(settings_file, core.QSettings.Format.IniFormat)

    monkeypatch.setattr(window, "QSettings", settings)
    first = window.Window("zh-TW")
    observed = []

    def adjust():
        dialog = first.findChild(qt.QDialog)
        spinner = dialog.findChild(qt.QSpinBox)
        spinner.setValue(21)
        observed.append((first.table.font().pointSize(), first.output.document().defaultFont().pointSize()))
        dialog.accept()

    try:
        first.show()
        core.QTimer.singleShot(0, adjust)
        first.open_font_settings()
        assert observed == [(21, 21)]
        assert settings().value(window.FONT_SETTING, type=int) == 21
        app.setFont(old_font)
        second = window.Window("en")
        second.show()
        assert second.search_text.font().pointSize() == 21
        second.close()
    finally:
        first.close()
        app.setFont(old_font)


def test_gui_apply_writes_override_and_reports_success(lab, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    from chewing_tweaker.gui.window import Window

    app = qt.QApplication.instance() or qt.QApplication([])
    window = Window("zh-TW", lab.env.user)
    window.service = lab
    notices = []
    monkeypatch.setattr(qt.QMessageBox, "question", lambda *_, **__: qt.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(qt.QMessageBox, "information", lambda *args: notices.append(args[-1]))
    monkeypatch.setattr(qt.QMessageBox, "warning", lambda *args: pytest.fail(args[-1]))
    try:
        window.show_plan("", lab.prioritize("嗎", ("ㄇㄚ˙",)))
        window.apply_button.click()
        deadline = time.monotonic() + 10
        while window.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not window.busy
        assert window.pending is None
        assert notices and "還原用備份" in notices[0]
        assert lab.env.override.is_file()
        assert lab.candidates(("ㄇㄚ˙",)).menu[0] == "嗎"
    finally:
        window.close()


def test_search_keeps_chewing_preedit_and_english_typing(lab, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    core = pytest.importorskip("PySide6.QtCore")
    gui = pytest.importorskip("PySide6.QtGui")
    qt_test = pytest.importorskip("PySide6.QtTest")
    from chewing_tweaker.gui import window

    monkeypatch.setattr(window, "standard_chewing_keyboard", lambda: True)
    app = qt.QApplication.instance() or qt.QApplication([])
    instance = window.Window("zh-TW", lab.env.user)
    instance.service = lab
    field = instance.search_text
    instance.show()
    field.setFocus()
    app.processEvents()
    try:
        qt_test.QTest.keyClicks(field, "a87 English")
        assert field.text() == "a87 English"
        field.clear()

        app.sendEvent(field, gui.QInputMethodEvent("ㄇ", []))
        assert not field.inputMethodQuery(core.Qt.InputMethodQuery.ImEnabled)
        qt_test.QTest.keyClicks(field, "87")
        assert field.text() == "ㄇㄚ˙"
        assert field.inputMethodQuery(core.Qt.InputMethodQuery.ImEnabled)
        qt_test.QTest.keyClick(field, core.Qt.Key.Key_Return)

        deadline = time.monotonic() + 10
        while instance.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not instance.busy
        assert {instance.table.item(i, 0).text() for i in range(instance.table.rowCount())} == {"嗎", "嘛"}
    finally:
        instance.close()


def test_search_field_handles_multiple_syllables_and_normal_commits(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    core = pytest.importorskip("PySide6.QtCore")
    gui = pytest.importorskip("PySide6.QtGui")
    qt_test = pytest.importorskip("PySide6.QtTest")
    from chewing_tweaker.gui.search_field import SearchField

    app = qt.QApplication.instance() or qt.QApplication([])
    field = SearchField(True)
    field.show()
    app.processEvents()

    def preedit(text):
        app.sendEvent(field, gui.QInputMethodEvent(text, []))

    try:
        preedit("ㄋ")
        preedit("ㄋㄧ")
        preedit("")
        qt_test.QTest.keyClicks(field, "3")
        preedit("ㄏ")
        qt_test.QTest.keyClicks(field, "cl")
        qt_test.QTest.keyClick(field, core.Qt.Key.Key_Backspace)
        qt_test.QTest.keyClicks(field, "l ")
        assert field.text() == "ㄋㄧˇ ㄏㄠ"

        preedit("ㄇ")
        qt_test.QTest.keyClick(field, core.Qt.Key.Key_Escape)
        assert field.text() == "ㄋㄧˇ ㄏㄠ"
        field.selectAll()
        commit = gui.QInputMethodEvent()
        commit.setCommitString("英文")
        app.sendEvent(field, commit)
        assert field.text() == "英文"
    finally:
        field.close()


@pytest.mark.parametrize(("key", "expected"), [
    (" ", "ㄇㄚ"), ("6", "ㄇㄚˊ"), ("3", "ㄇㄚˇ"),
    ("4", "ㄇㄚˋ"), ("7", "ㄇㄚ˙"),
])
def test_search_field_preserves_every_tone(key, expected, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    gui = pytest.importorskip("PySide6.QtGui")
    qt_test = pytest.importorskip("PySide6.QtTest")
    from chewing_tweaker.gui.search_field import SearchField

    app = qt.QApplication.instance() or qt.QApplication([])
    field = SearchField(True)
    try:
        app.sendEvent(field, gui.QInputMethodEvent("ㄇ", []))
        qt_test.QTest.keyClicks(field, "8" + key)
        assert field.text() == expected
        assert not field.syllable
    finally:
        field.close()


@pytest.mark.parametrize(("before", "after"), [
    ("wayland;ibus", "ibus;wayland"),
    ("custom;wayland;ibus;compose", "custom;ibus;wayland;compose"),
    ("ibus;wayland", "ibus;wayland"),
    ("wayland;fcitx", "wayland;fcitx"),
    ("wayland;fcitx;ibus", "wayland;fcitx;ibus"),
])
def test_qt_ibus_preferred_when_configured(before, after, monkeypatch):
    import os

    pytest.importorskip("PySide6.QtWidgets")
    from chewing_tweaker.gui.search_field import configure_qt_input_method

    monkeypatch.setenv("QT_IM_MODULES", before)
    monkeypatch.setenv("IBUS_ENABLE_SYNC_MODE", "0")
    configure_qt_input_method()
    assert os.environ["QT_IM_MODULES"] == after
    assert os.environ["IBUS_ENABLE_SYNC_MODE"] == "0"
