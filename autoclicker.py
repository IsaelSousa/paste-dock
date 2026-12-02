import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
from random import randint
import sys

from PySide6.QtCore import QPoint, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from typing_backend import Input, InputData, MouseInput, bind


class WindowsMouse:
    def __init__(self):
        user32 = ct.WinDLL("user32")
        self.send = bind(user32, "SendInput", wt.UINT, wt.UINT, ct.POINTER(Input), ct.c_int)

    def click(self, button):
        down, up = ((0x02, 0x04), (0x08, 0x10), (0x20, 0x40))[button]
        events = (Input * 2)(*(
            Input(0, InputData(mouse=MouseInput(0, 0, 0, flag))) for flag in (down, up)
        ))
        if self.send(2, events, ct.sizeof(Input)) != 2:
            raise OSError("O Windows bloqueou o clique.")

    def close(self):
        pass


class X11Mouse:
    def __init__(self):
        from Xlib import X, display, error
        from Xlib.ext import xtest

        try:
            self.display = display.Display()
        except error.DisplayConnectionError as problem:
            raise OSError("Não foi possível conectar ao X11.") from problem
        if not self.display.has_extension("XTEST"):
            self.display.close()
            raise OSError("A extensão XTEST está indisponível.")
        self.press, self.release = X.ButtonPress, X.ButtonRelease
        self.fake_input = xtest.fake_input

    def click(self, button):
        x_button = (1, 3, 2)[button]
        self.fake_input(self.display, self.press, x_button)
        self.fake_input(self.display, self.release, x_button)
        self.display.flush()

    def close(self):
        self.display.close()


class WaylandMouse:
    def __init__(self):
        from evdev import UInput, ecodes

        self.buttons = (ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE)
        self.key_event = ecodes.EV_KEY
        self.device = UInput({
            ecodes.EV_KEY: self.buttons,
            ecodes.EV_REL: (ecodes.REL_X, ecodes.REL_Y),
        }, name="Paste Dock Mouse")

    def click(self, button):
        for value in (1, 0):
            self.device.write(self.key_event, self.buttons[button], value)
            self.device.syn()

    def close(self):
        self.device.close()


def mouse_for(platform):
    if sys.platform == "win32" and platform == "windows":
        return WindowsMouse(), ""
    if platform.startswith("wayland") or (platform == "xcb" and os.environ.get("XDG_SESSION_TYPE") == "wayland"):
        try:
            return WaylandMouse(), ""
        except (ImportError, OSError) as error:
            return None, f"Mouse virtual indisponível: {error}"
    if platform == "xcb":
        try:
            return X11Mouse(), ""
        except (ImportError, OSError) as error:
            return None, str(error)
    return None, "Cliques automáticos disponíveis no Windows e em sessões X11."


class PointPicker(QWidget):
    picked = Signal(QPoint)
    cancelled = Signal()

    def __init__(self, screen):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.setStyleSheet("background: #142338")
        self.setWindowOpacity(0.18)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.screen().geometry().topLeft() + event.position().toPoint())
        else:
            self.cancelled.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()


class AutoClickerPage(QWidget):
    running_changed = Signal(bool)

    def __init__(self, settings, platform):
        super().__init__()
        self.settings = settings
        self.mouse, self.notice = mouse_for(platform)
        self.running = False
        self.cycles = 0
        self.remaining_clicks = 0
        self.position = settings.value("clicker/position", type=QPoint) if settings.contains("clicker/position") else None
        self.timer = QTimer(self, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.click)
        self.picker_timer = QTimer(self, singleShot=True, interval=3000)
        self.picker_timer.timeout.connect(self.capture_point)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form_panel = QWidget()
        form_panel.setObjectName("entryContent")
        form = QFormLayout(form_panel)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(7)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.interval = self.number(form, "Intervalo (ms)", "interval", 10, 3_600_000, 100)
        self.mode = self.choice(form, "Posição", "mode", ("Seguir cursor", "Ponto fixo"))
        self.wayland = platform.startswith("wayland") or (
            platform == "xcb" and os.environ.get("XDG_SESSION_TYPE") == "wayland"
        )
        self.pickers = []
        self.worker = None
        self.point_label = QLabel()
        self.pick = QPushButton("Capturar em 3 s")
        self.pick.clicked.connect(self.pick_point)
        self.point_panel = QWidget()
        point = QHBoxLayout(self.point_panel)
        point.setContentsMargins(0, 0, 0, 0)
        point.addWidget(self.point_label, 1)
        point.addWidget(self.pick)
        form.addRow(self.point_panel)
        self.mode.currentIndexChanged.connect(self.update_point)
        self.advanced = QPushButton("Avançado")
        self.advanced.setCheckable(True)
        form.addRow(self.advanced)
        advanced_panel = QWidget()
        extra = QFormLayout(advanced_panel)
        extra.setContentsMargins(0, 0, 0, 0)
        extra.setSpacing(7)
        extra.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.advanced.toggled.connect(advanced_panel.setVisible)
        advanced_panel.hide()
        form.addRow(advanced_panel)
        self.variation = self.number(extra, "Variação ± (ms)", "variation", 0, 60_000, 0)
        self.button = self.choice(extra, "Botão", "button", ("Esquerdo", "Direito", "Meio"))
        self.click_type = self.choice(extra, "Tipo", "type", ("Simples", "Duplo", "Triplo"))
        self.limit = self.number(extra, "Repetições", "limit", 0, 1_000_000, 10)
        self.limit.setSpecialValueText("Até parar")
        self.delay = self.number(extra, "Início em (s)", "delay", 0, 300, 3)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setObjectName("entryViewport")
        self.scroll.setWidget(form_panel)
        layout.addWidget(self.scroll, 1)
        self.status = QLabel(self.notice)
        self.status.setObjectName("mutedText")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.action = QPushButton("Iniciar")
        self.action.setObjectName("clickerAction")
        self.action.clicked.connect(self.toggle)
        self.action.setEnabled(self.mouse is not None)
        layout.addWidget(self.action)
        self.options = form_panel
        self.update_point()

    def content_height(self):
        form = self.options.layout()
        form.invalidate()
        status_height = 2 * self.status.fontMetrics().lineSpacing()
        return form.sizeHint().height() + status_height + self.action.sizeHint().height() + 2 * self.layout().spacing()

    def number(self, form, label, key, minimum, maximum, default):
        field = QSpinBox()
        field.setRange(minimum, maximum)
        field.setValue(self.settings.value(f"clicker/{key}", default, type=int))
        field.valueChanged.connect(lambda value: self.settings.setValue(f"clicker/{key}", value))
        form.addRow(label, field)
        return field

    def choice(self, form, label, key, names):
        field = QComboBox()
        field.addItems(names)
        field.setCurrentIndex(min(len(names) - 1, max(0, self.settings.value(f"clicker/{key}", 0, type=int))))
        field.currentIndexChanged.connect(lambda index: self.settings.setValue(f"clicker/{key}", index))
        form.addRow(label, field)
        return field

    def update_point(self):
        fixed = self.mode.currentIndex() == 1
        self.point_panel.setVisible(fixed)
        self.pick.setText("Escolher ponto" if self.wayland else "Capturar em 3 s")
        self.action.setEnabled(self.mouse is not None or (fixed and self.wayland))
        self.point_label.setText(
            f"{self.position.x()}, {self.position.y()}" if self.position is not None else "Escolha um ponto"
        )

    def pick_point(self):
        if self.wayland:
            self.clear_pickers()
            for screen in QApplication.screens():
                picker = PointPicker(screen)
                picker.picked.connect(self.save_point)
                picker.cancelled.connect(self.clear_pickers)
                self.pickers.append(picker)
                picker.showFullScreen()
            return
        self.status.setText("Leve o cursor ao ponto desejado.")
        self.picker_timer.start()

    def capture_point(self):
        self.save_point(QCursor.pos())

    def clear_pickers(self):
        for picker in self.pickers:
            picker.hide()
            picker.deleteLater()
        self.pickers.clear()

    def save_point(self, point):
        self.clear_pickers()
        self.position = point
        self.settings.setValue("clicker/position", self.position)
        self.update_point()
        self.status.setText("Ponto salvo.")

    def toggle(self):
        if self.running:
            self.stop()
            return
        if self.mouse is None and not (self.wayland and self.mode.currentIndex() == 1):
            return
        self.fixed_position = self.position if self.mode.currentIndex() == 1 else None
        if self.mode.currentIndex() == 1 and (
            self.fixed_position is None or QApplication.screenAt(self.fixed_position) is None
        ):
            self.status.setText("Capture um ponto em uma tela disponível.")
            return
        self.picker_timer.stop()
        self.cycles = 0
        self.remaining_clicks = 0
        self.running = True
        self.running_changed.emit(True)
        self.options.setEnabled(False)
        self.action.setText("Parar")
        if self.wayland and self.fixed_position is not None:
            self.worker = QProcess(self)
            worker = self.worker
            worker.readyReadStandardOutput.connect(lambda: self.worker_output(worker))
            worker.finished.connect(lambda: self.worker_finished(worker))
            worker.errorOccurred.connect(lambda: self.worker_finished(worker))
            args = [] if getattr(sys, "frozen", False) else [str(Path(__file__).with_name("app.py"))]
            self.status.setText("Autorize o ponteiro e selecione o monitor do ponto escolhido.")
            worker.start(sys.executable, [*args, "--fixed-pointer"])
            return
        self.start_countdown()

    def worker_finished(self, worker):
        if worker is self.worker:
            self.worker_output(worker)
            if worker is self.worker:
                self.stop("O controle do ponteiro foi encerrado.")

    def worker_output(self, worker):
        while worker is self.worker and worker.canReadLine():
            reply = bytes(worker.readLine()).decode().strip()
            if reply == "ready":
                self.start_countdown()
            elif reply == "clicked":
                self.after_click()
            else:
                self.stop(reply)

    def start_countdown(self):
        delay = self.delay.value()
        self.status.setText(f"Iniciando em {delay} s…" if delay else "Em execução.")
        self.timer.start(delay * 1000)

    def click(self):
        point = self.fixed_position if self.fixed_position is not None else QCursor.pos()
        follows_wayland_pointer = self.wayland and self.fixed_position is None
        if not follows_wayland_pointer and QApplication.screenAt(point) is None:
            self.stop("O ponto saiu da área disponível.")
            return
        over_dock = (
            any(window.isVisible() and window.underMouse() for window in QApplication.topLevelWidgets())
            if follows_wayland_pointer else QApplication.topLevelAt(point) is not None
        )
        if over_dock:
            if self.fixed_position is not None:
                self.stop("O ponto está sobre o Paste Dock.")
            else:
                self.status.setText("Mova o cursor para fora do Paste Dock.")
                self.timer.start(100)
            return
        if self.remaining_clicks == 0:
            self.remaining_clicks = self.click_type.currentIndex() + 1
        if self.worker is not None:
            rect = QApplication.screenAt(point).geometry()
            click = [(point.x() - rect.x() + 0.5) / rect.width(),
                     (point.y() - rect.y() + 0.5) / rect.height(), self.button.currentIndex()]
            self.worker.write((json.dumps(click) + "\n").encode())
            return
        if self.fixed_position is not None:
            QCursor.setPos(point)
        try:
            self.mouse.click(self.button.currentIndex())
        except OSError as error:
            self.stop(str(error))
            return
        self.after_click()

    def after_click(self):
        self.remaining_clicks -= 1
        if self.remaining_clicks:
            self.timer.start(40)
            return
        self.cycles += 1
        if self.limit.value() and self.cycles >= self.limit.value():
            self.stop(f"Concluído · {self.cycles} repetições.")
            return
        self.status.setText(f"Em execução · {self.cycles} repetições")
        variation = self.variation.value()
        self.timer.start(max(10, self.interval.value() + randint(-variation, variation)))

    def stop(self, message="Parado."):
        self.timer.stop()
        self.clear_pickers()
        worker, self.worker = self.worker, None
        if worker is not None:
            if worker.state() != QProcess.ProcessState.NotRunning:
                worker.kill()
                worker.waitForFinished(1000)
            worker.deleteLater()
        self.picker_timer.stop()
        was_running = self.running
        self.running = False
        self.options.setEnabled(True)
        self.action.setText("Iniciar")
        self.status.setText(message)
        if was_running:
            self.running_changed.emit(False)

    def shutdown(self):
        self.stop()
        if self.mouse is not None:
            self.mouse.close()
