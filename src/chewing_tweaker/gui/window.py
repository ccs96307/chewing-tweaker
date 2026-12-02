"""Desktop views for dictionary search, verified changes and backup history."""

from functools import partial
import logging
import os

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QRunnable, QSettings, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView,
    QDialogButtonBox, QInputDialog, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..cli import show_result
from ..dictionary import BOPOMOFO, MAX_FREQUENCY, TONES, TweakerError, pronunciation
from ..environment import Environment, engine_processes, package_version
from ..ibus import RestartError
from ..i18n import error_text, translate
from ..libchewing import Engine
from ..service import Service
from .search_field import SearchField, standard_chewing_keyboard

FONT_MIN = 8
FONT_MAX = 28
FONT_SETTING = "appearance/fontSize"

STYLE = """
QMainWindow, QDialog, QScrollArea#workspace, QWidget#workspace-content { background: #f4f5fb; color: #20243b; }
QLabel { color: #22263d; }
QLabel#title { font-weight: 700; color: #1d2240; }
QLabel#section { font-weight: 700; }
QLabel#status { color: #4d5270; }
QLabel#path { color: #555e81; }
QFrame#panel { background: #ffffff; border: 1px solid #dce0ed; border-radius: 14px; }
QPushButton, QComboBox, QLineEdit {
    border: 1px solid #cfd4e6; border-radius: 8px; padding: 7px 12px;
    min-height: 22px; background: #ffffff; color: #272b46;
}
QPushButton:hover, QComboBox:hover { background: #eef0ff; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus { border: 1px solid #544cba; }
QPushButton:disabled, QComboBox:disabled { background: #f0f1f6; color: #72778d; }
QPushButton#primary { background: #4d45a7; color: #ffffff; border-color: #4d45a7; font-weight: bold; }
QPushButton#primary:hover { background: #403990; }
QPushButton#primary:disabled { background: #e9e8f4; border-color: #d9d8e8; color: #706b89; }
QTableWidget, QPlainTextEdit {
    background: #ffffff; color: #22263d; border: 1px solid #dce0ed; border-radius: 7px;
    selection-background-color: #e1defb; selection-color: #292352; alternate-background-color: #f8f8fd;
}
QPlainTextEdit { padding: 8px; }
QHeaderView::section {
    background: #eef0fa; color: #3d4361; border: 0; padding: 8px;
    border-bottom: 1px solid #dce0ed; font-weight: 650;
}
"""


class Signals(QObject):
    finished = Signal(object, object)


class Work(QRunnable):
    def __init__(self, action):
        super().__init__()
        self.action = action
        self.signals = Signals()

    def run(self):
        try:
            result = self.action()
        except (TweakerError, OSError, UnicodeError) as error:
            self.signals.finished.emit(None, error)
        else:
            self.signals.finished.emit(result, None)


def button(label, action, *, primary=False):
    widget = QPushButton(label)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(action)
    return widget


def heading(text, style):
    result = QLabel(text)
    result.setObjectName(style)
    return result


def panel():
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(12)
    return frame, layout


class Window(QMainWindow):
    def __init__(self, lang, path=None):
        super().__init__()
        self.lang = lang
        self.t = partial(translate, lang)
        t = self.t
        self.service = Service(Environment.detect(path))
        self.pending = None
        self.results = {}
        self.busy = False
        self.worker = None
        self.completion = None
        self.settings = QSettings("Chewing Tweaker", "Chewing Tweaker")
        self.default_font_size = min(FONT_MAX, max(12, QApplication.font().pointSize()))
        self.setWindowTitle("Chewing Tweaker")
        self.setMinimumSize(QSize(870, 560))
        self.resize(1080, 680)
        root = QWidget()
        root.setObjectName("workspace-content")
        scroll = QScrollArea()
        scroll.setObjectName("workspace")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(root)
        self.setCentralWidget(scroll)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 22, 24, 17)
        layout.setSpacing(16)
        intro = QHBoxLayout()
        labels = QVBoxLayout()
        labels.addWidget(heading("Chewing Tweaker", "title"))
        self.health = heading("", "status")
        self.health.setWordWrap(True)
        labels.addWidget(self.health)
        intro.addLayout(labels, 1)
        self.backups = button(t("Backup history", "備份紀錄"), self.open_history)
        intro.addWidget(self.backups)
        layout.addLayout(intro)
        self.update_health()

        workspace = QHBoxLayout()
        workspace.setSpacing(16)
        layout.addLayout(workspace, 1)
        dictionaries, left = panel()
        preview, right = panel()
        workspace.addWidget(dictionaries, 3)
        workspace.addWidget(preview, 2)
        left.addWidget(heading(t("Dictionaries", "辭典"), "section"))

        lookup = QHBoxLayout()
        self.search_text = SearchField(standard_chewing_keyboard())
        self.search_text.setPlaceholderText(t("Enter a phrase or Bopomofo", "輸入字詞或注音"))
        self.search_text.returnPressed.connect(self.search)
        self.search_button = button(t("Search", "搜尋"), self.search, primary=True)
        lookup.addWidget(self.search_text, 1)
        lookup.addWidget(self.search_button)
        left.addLayout(lookup)

        self.scope = QComboBox()
        self.scope.addItems([t("All dictionaries", "所有辭典"), "word.dat", "tsi.dat",
                             t("User dictionary", "使用者詞庫")])
        self.scope.currentIndexChanged.connect(self.populate)
        left.addWidget(self.scope)
        self.path = heading(str(self.service.env.user), "path")
        self.path.setWordWrap(True)
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        left.addWidget(self.path)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([
            t("Phrase", "字詞"), t("Bopomofo", "注音"), "word.dat", "tsi.dat", t("User", "使用者"),
        ])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        row_header = self.table.verticalHeader()
        self.default_row_height = row_header.defaultSectionSize()
        row_header.hide()
        self.table.setAlternatingRowColors(True)
        column_header = self.table.horizontalHeader()
        column_header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        column_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self.controls)
        self.table.cellDoubleClicked.connect(self.edit_frequency)
        left.addWidget(self.table, 1)

        edits = QHBoxLayout()
        self.frequency = button(t("Edit user frequency", "編輯使用者詞頻"), self.edit_frequency)
        self.priority = button(t("Move to first", "移到首選"), self.prioritize)
        edits.addWidget(self.frequency)
        edits.addWidget(self.priority)
        left.addLayout(edits)

        right.addWidget(heading(t("Engine preview", "引擎預覽"), "section"))
        self.verify = button(t("Check candidates", "檢查候選順序"), self.verify_candidates)
        right.addWidget(self.verify)
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setPlaceholderText(t(
            "Select an entry to check composition and the candidate menu.",
            "選擇詞條後，即可檢查自動組字與候選選單。",
        ))
        right.addWidget(self.output, 1)
        self.apply_button = button(t("Apply verified changes", "套用已驗證變更"), self.apply, primary=True)
        right.addWidget(self.apply_button)

        self.message = heading(t("Ready", "就緒"), "status")
        self.message.setWordWrap(True)
        footer = QHBoxLayout()
        footer.addWidget(self.message, 1)
        footer.addWidget(button(t("Font size", "字體大小"), self.open_font_settings))
        layout.addLayout(footer)
        saved = self.settings.value(FONT_SETTING, self.default_font_size, type=int)
        self.set_font_size(saved if FONT_MIN <= saved <= FONT_MAX else self.default_font_size)
        self.controls()

    def set_font_size(self, size: int):
        font = QApplication.font()
        font.setPointSize(size)
        QApplication.setFont(font)
        self.setStyleSheet(STYLE + f"""
            QWidget {{ font-size: {size}pt; }}
            QLabel#title {{ font-size: {size + 14}pt; }}
            QLabel#section {{ font-size: {size + 2}pt; }}
        """)
        self.output.document().setDefaultFont(self.output.font())
        row_height = max(self.default_row_height, self.table.fontMetrics().height() + 12)
        self.table.verticalHeader().setDefaultSectionSize(row_height)

    def open_font_settings(self):
        t = self.t
        dialog = QDialog(self)
        dialog.setWindowTitle(t("Font size", "字體大小"))
        layout = QHBoxLayout(dialog)
        label = QLabel(t("Font size", "字體大小"))
        size = QSpinBox()
        label.setBuddy(size)
        size.setRange(FONT_MIN, FONT_MAX)
        size.setSuffix(" pt")
        size.setKeyboardTracking(False)
        size.setValue(QApplication.font().pointSize())
        layout.addWidget(label)
        layout.addWidget(size)
        actions = QDialogButtonBox()
        actions.addButton(t("Reset", "恢復預設"), QDialogButtonBox.ButtonRole.ResetRole).clicked.connect(
            lambda: size.setValue(self.default_font_size)
        )
        actions.addButton(t("Done", "完成"), QDialogButtonBox.ButtonRole.AcceptRole)
        actions.accepted.connect(dialog.accept)
        layout.addWidget(actions)

        def change(value):
            self.set_font_size(value)
            self.settings.setValue(FONT_SETTING, value)
            self.settings.sync()
            dialog.adjustSize()

        size.valueChanged.connect(change)
        dialog.exec()

    def update_health(self):
        t = self.t
        version = package_version("ibus-chewing")
        try:
            engine_version = Engine().version().decode()
        except TweakerError:
            engine_version = t("unavailable", "無法載入")
        running = bool(engine_processes())
        status = t("Engine running", "引擎執行中") if running else t("Engine stopped", "引擎已停止")
        self.health.setText(f"{status}  ·  IBus Chewing {version}  ·  libchewing {engine_version}")

    def work(self, action, done):
        if self.busy:
            return
        self.busy = True
        self.controls()
        self.message.setText(self.t("Working…", "處理中…"))
        self.worker = Work(action)
        self.completion = done
        self.worker.signals.finished.connect(self.complete_work, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(self.worker)

    @Slot(object, object)
    def complete_work(self, value, error):
        callback, self.completion = self.completion, None
        self.busy = False
        self.worker = None
        self.controls()
        self.message.setText(self.t("Ready", "就緒"))
        if error is not None:
            self.update_health()
            if isinstance(error, RestartError) and error.backup_id:
                self.pending = None
                self.controls()
                self.search()
            message = error_text(self.lang, error)
            logging.getLogger(__name__).warning("%s", message)
            self.message.setText(message.splitlines()[0])
            QMessageBox.warning(self, self.t("Operation failed", "操作失敗"), message)
        else:
            callback(value)

    def selection(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def controls(self):
        selection = self.selection()
        self.search_button.setEnabled(not self.busy)
        self.scope.setEnabled(not self.busy)
        self.backups.setEnabled(not self.busy)
        self.frequency.setEnabled(not self.busy and selection is not None)
        self.verify.setEnabled(not self.busy and selection is not None)
        self.priority.setEnabled(not self.busy and selection is not None and len(selection[0]) == 1)
        self.apply_button.setEnabled(not self.busy and self.pending is not None)

    def search(self):
        self.search_text.finish_input()
        query = self.search_text.text().strip()
        if not query or self.busy:
            return
        self.pending = None
        self.output.clear()
        if all(ch in BOPOMOFO + TONES or ch.isspace() for ch in query):
            try:
                action = partial(self.service.search, None, pronunciation(query))
            except TweakerError as error:
                self.message.setText(error_text(self.lang, error))
                self.controls()
                return
        else:
            action = partial(self.service.search, query, None)
        self.work(action, self.show_search)

    def show_search(self, results):
        self.results = results
        self.populate()

    def populate(self):
        source = (None, "word", "tsi", "user")[self.scope.currentIndex()]
        self.table.clearSelection()
        self.table.setRowCount(0)
        rows = [(key, values) for key, values in self.results.items() if source is None or source in values]
        if source is not None:
            try:
                path = self.service.env.user if source == "user" else self.service.env.files()[source + ".dat"]
            except TweakerError:
                path = "–"
        else:
            path = self.service.env.user
        self.path.setText(str(path))
        self.table.setRowCount(len(rows))
        for index, (key, values) in enumerate(rows):
            phrase, phonetic = key
            for column, text in enumerate([phrase, " ".join(phonetic),
                                           *(values.get(name, "–") for name in ("word", "tsi", "user"))]):
                item = QTableWidgetItem(str(text))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, key)
                if column > 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(index, column, item)
        if rows:
            self.table.selectRow(0)
        self.message.setText(self.t("{} matching entries", "{} 筆符合的詞條").format(len(rows)))
        self.controls()

    def verify_candidates(self):
        key = self.selection()
        if not key:
            return
        self.pending = None
        self.output.clear()
        self.work(partial(self.service.candidates, key[1]),
                  lambda result: self.output.setPlainText(show_result(result, self.t)))

    def prioritize(self):
        key = self.selection()
        if key:
            self.prepare(partial(self.service.prioritize, *key))

    def edit_frequency(self, *_):
        key = self.selection()
        if not key or self.busy:
            return
        t = self.t
        current = min(self.results[key].get("user", 0), MAX_FREQUENCY)
        number, accepted = QInputDialog.getInt(
            self, t("Edit user frequency", "編輯使用者詞頻"),
            f"{key[0]}  ·  {' '.join(key[1])}", current, 0, MAX_FREQUENCY
        )
        if accepted:
            label = t("Validated user frequency", "已驗證的使用者詞頻")
            description = f"{label}  {key[0]}  {number:,}"
            self.prepare(partial(self.service.set_frequency, *key, number), description)

    def prepare(self, action, description=""):
        self.pending = None
        self.output.clear()
        self.work(action, partial(self.show_plan, description))

    def show_plan(self, description, plan):
        t = self.t
        if plan.before:
            description = "\n\n".join([
                show_result(plan.before, t, prefix=t("Before · ", "變更前 · ")),
                show_result(plan.after, t, prefix=t("After · ", "變更後 · ")),
            ])
        if plan.changes_file:
            self.pending = plan
        else:
            description += "\n\n" + t("No change needed.", "無須變更。")
        self.output.setPlainText(f"{description}\n\n{t('Target', '目標')}\n{plan.target}")
        self.controls()

    def apply(self):
        plan = self.pending
        if plan is None:
            return
        t = self.t
        message = t("Apply this change and save a reversal backup?", "要套用這項變更並保存還原用備份嗎？")
        if self.service.may_restart_ibus(plan.target):
            message += "\n\n" + t(
                "If Chewing is running, IBus will briefly stop and restart.",
                "若新酷音正在執行，儲存時會短暫停止並重新啟動 IBus。",
            )
        answer = QMessageBox.question(
            self, t("Confirm dictionary change", "確認辭典變更"),
            message + f"\n\n{plan.target}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        def applied(version):
            self.pending = None
            self.search()
            self.update_health()
            self.controls()
            if version is None:
                notice = t("No change needed.", "無須變更。")
            else:
                notice = f"{t('Reversal backup', '還原用備份')}\n{version}"
            QMessageBox.information(self, "Chewing Tweaker", notice)

        self.work(partial(self.service.apply, plan), applied)

    def closeEvent(self, event):
        if self.busy and self.pending is not None:
            event.ignore()
        else:
            super().closeEvent(event)

    def open_history(self):
        if self.busy:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.t("Backup history", "備份紀錄"))
        dialog.resize(560, 270)
        layout = QVBoxLayout(dialog)
        targets = QComboBox()
        targets.addItems([self.t("User dictionary", "使用者詞庫"),
                          self.t("User word override", "使用者字庫覆寫")])
        versions = QComboBox()
        layout.addWidget(targets)
        layout.addWidget(versions)
        layout.addStretch()

        def target():
            return ("user", "word")[targets.currentIndex()]

        def refresh():
            versions.clear()
            try:
                versions.addItems(self.service.history(target()).list())
            except OSError as error:
                QMessageBox.warning(dialog, self.t("Operation failed", "操作失敗"),
                                    error_text(self.lang, error))

        def save():
            name = target()
            dialog.accept()
            self.work(partial(self.service.backup, name), lambda version: self.message.setText(
                self.t("Backup saved", "已儲存備份") + f"  {version}"
            ))

        def restore():
            name, version = target(), versions.currentText()
            if version:
                dialog.accept()
                self.prepare(partial(self.service.restore, name, version),
                             self.t("Validated backup", "已驗證的備份") + f"\n{version}")

        actions = QHBoxLayout()
        actions.addWidget(button(self.t("Back up current file", "備份目前檔案"), save))
        restore_button = button(self.t("Preview restoration", "預覽還原"), restore, primary=True)
        versions.currentIndexChanged.connect(lambda index: restore_button.setEnabled(index >= 0))
        restore_button.setEnabled(False)
        actions.addWidget(restore_button)
        layout.addLayout(actions)
        targets.currentIndexChanged.connect(refresh)
        refresh()
        dialog.exec()


def launch(lang, path=None):
    # Let Qt process IBus key replies in order before the search field takes over a syllable.
    os.environ.setdefault("IBUS_ENABLE_SYNC_MODE", "1")
    app = QApplication([])
    window = Window(lang, path)
    window.show()
    try:
        return app.exec()
    finally:
        QThreadPool.globalInstance().waitForDone()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
