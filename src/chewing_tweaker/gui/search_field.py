"""Preserve Chewing phonetic input in the dictionary search field."""

import subprocess

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QInputMethodEvent
from PySide6.QtWidgets import QLineEdit

from ..dictionary import BOPOMOFO, TONES, SYLLABLE
from ..libchewing import KEYS

SYMBOLS_BY_KEY = {key: symbol for symbol, key in KEYS.items()}
GROUPS = (BOPOMOFO[:21], BOPOMOFO[21:24], BOPOMOFO[24:])
PHONETIC = BOPOMOFO + TONES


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

    def inputMethodQuery(self, query):
        if query == Qt.InputMethodQuery.ImEnabled and self.syllable:
            return False
        return super().inputMethodQuery(query)

    def inputMethodEvent(self, event):
        preedit = event.preeditString()
        if self.syllable:
            # Reset can emit a final preedit update for the old native composition.
            event.accept()
            return
        if (not self.direct_bopomofo or event.commitString() or not preedit
                or not SYLLABLE.fullmatch(preedit) or preedit[0] not in BOPOMOFO):
            super().inputMethodEvent(event)
            return

        # The first phonetic preedit distinguishes Chinese-mode input from
        # ordinary Latin keys. Take over this syllable before Chewing sees its tone.
        self.syllable = preedit
        method = QGuiApplication.inputMethod()
        method.reset()
        method.update(Qt.InputMethodQuery.ImEnabled)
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
