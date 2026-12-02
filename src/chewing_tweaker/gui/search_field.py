"""Preserve Chewing phonetic input in the dictionary search field."""

import os
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QInputMethodEvent
from PySide6.QtWidgets import QLineEdit

from ..dictionary import BOPOMOFO, TONES, SYLLABLE
from ..libchewing import KEYS

SYMBOLS_BY_KEY = {key: symbol for symbol, key in KEYS.items()}
GROUPS = (BOPOMOFO[:21], BOPOMOFO[21:24], BOPOMOFO[24:])
PHONETIC = BOPOMOFO + TONES


def configure_qt_input_method():
    # The compositor input context can consume the tone key before Qt sees it.
    # When the session offers IBus, prefer its Qt plugin in this process only.
    modules = os.environ.get("QT_IM_MODULES", "").split(";")
    if "wayland" in modules and "ibus" in modules:
        wayland, ibus = modules.index("wayland"), modules.index("ibus")
        if ibus == wayland + 1:
            modules[wayland], modules[ibus] = modules[ibus], modules[wayland]
            os.environ["QT_IM_MODULES"] = ";".join(modules)
    os.environ.setdefault("IBUS_ENABLE_SYNC_MODE", "1")


def standard_chewing_keyboard() -> bool:
    try:
        result = subprocess.run(
            ["gsettings", "get", "org.freedesktop.IBus.Chewing", "kb-type"],
            capture_output=True, text=True, timeout=2, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "'default'"


class SearchField(QLineEdit):
    def __init__(self, direct_bopomofo: bool):
        super().__init__()
        self.direct_bopomofo = direct_bopomofo
        self.syllable = ""
        self.accept_pending_preedit = False

    def inputMethodQuery(self, query):
        if query == Qt.InputMethodQuery.ImEnabled and self.syllable:
            return False
        return super().inputMethodQuery(query)

    def inputMethodEvent(self, event):
        preedit = event.preeditString()
        phonetic = (preedit and preedit[0] in BOPOMOFO and SYLLABLE.fullmatch(preedit)
                    and not event.commitString())
        if self.syllable:
            # Key replies queued before Reset can contain more of this syllable.
            if self.accept_pending_preedit and phonetic:
                self.syllable = preedit
                if preedit[-1] in TONES:
                    self.finish_input()
                else:
                    self.show_syllable()
            event.accept()
            return
        if not self.direct_bopomofo or not phonetic:
            super().inputMethodEvent(event)
            return

        # The first phonetic preedit distinguishes Chinese-mode input from
        # ordinary Latin keys. Take over this syllable before Chewing sees its tone.
        self.syllable = preedit
        self.accept_pending_preedit = True
        method = QGuiApplication.inputMethod()
        method.update(Qt.InputMethodQuery.ImEnabled)
        method.reset()
        if preedit[-1] in TONES:
            self.finish_input()
        else:
            self.show_syllable()
        event.accept()

    def show_syllable(self):
        event = QInputMethodEvent(self.syllable, [])
        super().inputMethodEvent(event)

    def finish_input(self, tone: str = "", *, discard: bool = False):
        if not self.syllable:
            return
        text = self.syllable + tone
        self.syllable = ""
        self.accept_pending_preedit = False
        event = QInputMethodEvent()
        if not discard:
            # Qt uses UTF-16 offsets even when Python strings contain supplementary characters.
            encoded = self.text().encode("utf-16-le")
            cursor = self.cursorPosition() * 2
            left = encoded[:cursor].decode("utf-16-le")
            right = encoded[cursor:].decode("utf-16-le")
            if left and left[-1] in PHONETIC:
                text = " " + text
            if right and right[0] in PHONETIC:
                text += " "
            event.setCommitString(text)
        super().inputMethodEvent(event)
        QGuiApplication.inputMethod().update(Qt.InputMethodQuery.ImEnabled)

    def keyPressEvent(self, event):
        if not self.syllable:
            super().keyPressEvent(event)
            return
        self.accept_pending_preedit = False
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.finish_input(discard=True)
        elif key == Qt.Key.Key_Backspace and not event.modifiers():
            if len(self.syllable) == 1:
                self.finish_input(discard=True)
            else:
                self.syllable = self.syllable[:-1]
                self.show_syllable()
        elif key == Qt.Key.Key_Space and not event.modifiers():
            self.finish_input()
        elif not event.modifiers() and event.text() in SYMBOLS_BY_KEY:
            symbol = SYMBOLS_BY_KEY[event.text()]
            if symbol in TONES:
                self.finish_input(symbol)
            else:
                self.syllable = "".join(
                    symbol if symbol in group else next((part for part in self.syllable if part in group), "")
                    for group in GROUPS
                )
                self.show_syllable()
        else:
            self.finish_input()
            super().keyPressEvent(event)
            return
        event.accept()

    def focusOutEvent(self, event):
        self.finish_input()
        super().focusOutEvent(event)

    def mousePressEvent(self, event):
        self.finish_input()
        super().mousePressEvent(event)
