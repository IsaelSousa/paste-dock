from base64 import b64decode, b64encode
import json
from pathlib import Path
import sys
from threading import Thread

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, QProcess, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication


def read_clipboard(clipboard):
    mime = clipboard.mimeData()
    if mime is None:
        return None
    if mime.hasImage():
        value = clipboard.image()
        return value if not value.isNull() and value.sizeInBytes() <= 16 * 1024 * 1024 else None
    if mime.hasText() and not any(url.isLocalFile() for url in mime.urls()):
        value = mime.text()
        return value if len(value) <= 100_000 and value.strip() else None
    return None


class ClipboardWorker(QObject):
    entry = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.started.connect(self.send)
        self.process.readyReadStandardOutput.connect(self.receive)
        self.process.readyReadStandardError.connect(self.process.readAllStandardError)
        self.process.finished.connect(self.reset)
        self.process.errorOccurred.connect(self.reset)
        self.timeout = QTimer(self, interval=3000, singleShot=True)
        self.timeout.timeout.connect(self.process.kill)
        self.revision = 0
        self.active = None
        self.pending = False

    def request(self):
        self.revision += 1
        self.pending = True
        if self.process.state() == QProcess.ProcessState.NotRunning:
            args = [] if getattr(sys, "frozen", False) else [str(Path(__file__).with_name("app.py"))]
            self.process.start(sys.executable, [*args, "--clipboard-worker"])
        elif self.process.state() == QProcess.ProcessState.Running:
            self.send()

    def invalidate(self):
        self.revision += 1
        self.pending = False

    def send(self):
        if self.pending and self.active is None:
            self.pending = False
            self.active = self.revision
            self.process.write(b"read\n")
            self.timeout.start()

    def receive(self):
        while self.process.canReadLine():
            self.timeout.stop()
            response = json.loads(bytes(self.process.readLine()))
            if self.active == self.revision and response is not None:
                if "text" in response:
                    self.entry.emit(response["text"])
                else:
                    image = QImage.fromData(b64decode(response["png"]), "PNG")
                    if not image.isNull():
                        self.entry.emit(image)
            self.active = None
            self.send()

    def reset(self, *_):
        self.timeout.stop()
        self.active = None
        self.pending = False

    def close(self):
        self.invalidate()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(500)


class ClipboardServer(QObject):
    requested = Signal()
    disconnected = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.input = binary_stream("stdin", -10, "rb")
        self.output = binary_stream("stdout", -11, "wb")
        self.requested.connect(self.reply)
        self.disconnected.connect(app.quit)

    def listen(self):
        for _ in self.input:
            self.requested.emit()
        self.disconnected.emit()

    def reply(self):
        value = read_clipboard(self.app.clipboard())
        response = None
        if isinstance(value, str):
            response = {"text": value}
        elif isinstance(value, QImage):
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            if value.save(buffer, "PNG"):
                response = {"png": b64encode(bytes(buffer.data())).decode("ascii")}
        self.output.write(json.dumps(response).encode("utf-8") + b"\n")
        self.output.flush()


def binary_stream(name, handle_id, mode):
    stream = getattr(sys, name)
    if stream is not None:
        return stream.buffer
    import ctypes
    import msvcrt
    import os

    get_handle = ctypes.windll.kernel32.GetStdHandle
    get_handle.restype = ctypes.c_void_p
    descriptor = msvcrt.open_osfhandle(get_handle(handle_id), os.O_BINARY)
    return open(descriptor, mode)


def run_clipboard_worker():
    app = QApplication([sys.argv[0]])
    server = ClipboardServer(app)
    Thread(target=server.listen, daemon=True).start()
    return app.exec()
