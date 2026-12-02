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
