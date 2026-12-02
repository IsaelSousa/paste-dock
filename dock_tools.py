from PySide6.QtCore import QIODevice, QSaveFile, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)
from clipboard_worker import ClipboardWorker, read_clipboard


class NotesPage(QWidget):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.dirty = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("notesEditor")
        self.editor.setPlaceholderText("Escreva uma nota…")
        self.editor.setAccessibleName("Nota rápida")
        layout.addWidget(self.editor)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.hide()
        layout.addWidget(self.status)
        self.timer = QTimer(self, interval=350, singleShot=True)
        self.timer.timeout.connect(self.save)
        try:
            self.editor.setPlainText(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except (OSError, UnicodeError):
            self.editor.setReadOnly(True)
            self.status.setText("Não foi possível abrir a nota.")
            self.status.show()
        self.editor.textChanged.connect(self.schedule_save)

    def schedule_save(self):
        self.dirty = True
        self.timer.start()

    def save(self):
        if not self.dirty:
            return True
        self.timer.stop()
        contents = self.editor.toPlainText().encode("utf-8")
        file = QSaveFile(str(self.path))
        saved = (
            file.open(QIODevice.OpenModeFlag.WriteOnly)
            and file.write(contents) == len(contents)
            and file.commit()
        )
        self.dirty = not saved
        self.status.setText("Não foi possível salvar a nota." if not saved else "")
        self.status.setVisible(not saved)
        return saved


class ClipboardPage(QWidget):
    def __init__(self, clipboard, settings, *, isolate_reads=False):
        super().__init__()
        self.clipboard = clipboard
        self.entries = []
        self.restoring = False
        self.worker = ClipboardWorker(self) if isolate_reads else None
        if self.worker is not None:
            self.worker.entry.connect(self.add_entry)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        tools = QHBoxLayout()
        self.capture = QPushButton()
        self.capture.setCheckable(True)
        self.capture.setChecked(settings.value("clipboardHistory", False, type=bool))
        self.capture.toggled.connect(lambda enabled: settings.setValue("clipboardHistory", enabled))
        self.capture.toggled.connect(self.refresh_controls)
        if self.worker is not None:
            self.capture.toggled.connect(lambda enabled: None if enabled else self.worker.invalidate())
        tools.addWidget(self.capture, 1)
        self.clear = QPushButton("Limpar")
        self.clear.clicked.connect(self.clear_history)
        tools.addWidget(self.clear)
        layout.addLayout(tools)
        self.status = QLabel()
        self.status.setObjectName("mutedText")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.list = QListWidget()
        self.list.setAccessibleName("Histórico da área de transferência")
        self.list.setIconSize(QSize(44, 32))
        self.list.currentRowChanged.connect(self.preview)
        self.list.itemDoubleClicked.connect(self.restore_item)
        layout.addWidget(self.list, 1)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.hide()
        layout.addWidget(self.image)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setAccessibleName("Prévia do texto copiado")
        self.text.setFixedHeight(74)
        self.text.hide()
        layout.addWidget(self.text)
        self.copy = QPushButton("Copiar item")
        self.copy.clicked.connect(self.restore_item)
        layout.addWidget(self.copy)
        self.refresh_controls()
        clipboard.dataChanged.connect(self.record)

    def refresh_controls(self):
        enabled = self.capture.isChecked()
        self.capture.setText("Pausar histórico" if enabled else "Ativar histórico")
        message = "Os itens ficam no histórico até você sair." if enabled else "Captura pausada."
        self.status.setText(message)
        self.clear.setEnabled(bool(self.entries))
        self.copy.setEnabled(self.list.currentRow() >= 0)

    def clear_history(self):
        if self.worker is not None:
            self.worker.invalidate()
        self.entries.clear()
        self.list.clear()
        self.preview(-1)
        self.refresh_controls()

    def record(self):
        if not self.capture.isChecked() or self.restoring:
            return
        if self.worker is not None:
            self.worker.request()
            return
        self.add_entry(read_clipboard(self.clipboard))

    def add_entry(self, entry):
        if entry is None or not self.capture.isChecked():
            return
        for index, previous in enumerate(self.entries):
            if type(previous) is type(entry) and previous == entry:
                if index == 0:
                    return
                self.entries.pop(index)
                self.list.takeItem(index)
                break
        self.entries.insert(0, entry)
        if isinstance(entry, QImage):
            item = QListWidgetItem(f"Imagem · {entry.width()} × {entry.height()}")
            item.setIcon(QIcon(self.thumbnail(entry, 44, 32)))
        else:
            summary = " ".join(entry.split())
            item = QListWidgetItem(summary[:65] + ("…" if len(summary) > 65 else ""))
        self.list.insertItem(0, item)
        while len(self.entries) > 20 or sum(
            value.sizeInBytes() if isinstance(value, QImage) else len(value) * 4
            for value in self.entries
        ) > 64 * 1024 * 1024:
            self.entries.pop()
            self.list.takeItem(self.list.count() - 1)
        self.list.setCurrentRow(0)
        self.refresh_controls()

    @staticmethod
    def thumbnail(image, width, height):
        return QPixmap.fromImage(image.scaled(
            width, height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        ))

    def preview(self, index):
        value = self.entries[index] if 0 <= index < len(self.entries) else None
        showing_image = isinstance(value, QImage)
        if showing_image:
            self.image.setPixmap(self.thumbnail(value, 260, 96))
        else:
            self.image.clear()
        self.image.setVisible(showing_image)
        self.text.setPlainText(value if isinstance(value, str) else "")
        self.text.setVisible(isinstance(value, str))
        self.copy.setEnabled(value is not None)

    def restore_item(self):
        index = self.list.currentRow()
        if not 0 <= index < len(self.entries):
            return
        value = self.entries[index]
        if self.worker is not None:
            self.worker.invalidate()
        self.restoring = True
        try:
            if isinstance(value, QImage):
                self.clipboard.setImage(value)
            else:
                self.clipboard.setText(value)
        finally:
            self.restoring = False

    def shutdown(self):
        if self.worker is not None:
            self.worker.close()
