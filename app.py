from functools import partial
from math import ceil
from pathlib import Path
from string import Template
import json
import sys
import time
import unicodedata

from cryptography.exceptions import InvalidTag
from PySide6.QtCore import (
    QEasingCurve, QEvent, QLockFile, QPoint, QRectF, QSettings, QStandardPaths, Qt, QTimer,
    Signal, QVariantAnimation,
)
from PySide6.QtGui import QColor, QIcon, QIntValidator, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QKeySequenceEdit, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea, QSpinBox, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from typing_backend import KeyboardError, keyboard_for
from dock_tools import ClipboardPage, NotesPage
from hotkeys import LocalHotkeys, make_hotkeys, shortcut_key
from autoclicker import AutoClickerPage
from clipboard_worker import run_clipboard_worker
from vault import Vault


ASSETS = Path(__file__).parent / "assets"
PANEL_RADIUS = 19
TOGGLE_SIZE = 44
RAIL_WIDTH = 58
RAIL_GAP = 8
RAIL_INSET = (RAIL_WIDTH - TOGGLE_SIZE) // 2
PAGES = {
    "vault": "Cofre", "notes": "Notas rápidas", "clipboard": "Área de transferência",
    "clicker": "Autoclicker", "settings": "Ajustes",
}
SHORTCUTS = (
    ("dock", "Mostrar dock", "Ctrl+Shift+F7"),
    ("vault", "Abrir cofre", "Ctrl+Shift+F8"),
    ("notes", "Abrir notas", "Ctrl+Shift+F9"),
    ("clipboard", "Abrir histórico", "Ctrl+Shift+F10"),
    ("clicker_toggle", "Iniciar/parar cliques", "Ctrl+Shift+F11"),
)


class LauncherButton(QPushButton):
    dragged = Signal(QPoint)
    drag_finished = Signal()

    def __init__(self, parent, system_move):
        super().__init__(parent)
        self.system_move = system_move
        self.press_point = None
        self.dragging = False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.dragging = False
            self.press_point = event.globalPosition().toPoint()
            self.drag_origin = self.mapToGlobal(QPoint())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.press_point is not None:
            distance = event.globalPosition().toPoint() - self.press_point
            if self.dragging or distance.manhattanLength() >= QApplication.startDragDistance():
                start_move = not self.dragging
                self.dragging = True
                self.setDown(False)
                if not self.system_move:
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                if self.system_move:
                    if start_move:
                        self.window().windowHandle().startSystemMove()
                else:
                    self.dragged.emit(self.drag_origin + distance)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_point = None
            if self.dragging:
                self.dragging = False
                self.unsetCursor()
                if not self.system_move:
                    self.drag_finished.emit()
                self.setDown(False)
                event.accept()
                return
        super().mouseReleaseEvent(event)


def dock_icon(name):
    pixmap = QPixmap(40, 40)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#eee9ff"), 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    if name in ("vault", "vault_open"):
        painter.drawRoundedRect(QRectF(4, 9, 12, 8), 2, 2)
        if name == "vault_open":
            painter.drawArc(QRectF(9, 3, 6, 9), 0, 180 * 16)
        else:
            painter.drawArc(QRectF(7, 3, 6, 10), 0, 180 * 16)
        painter.drawLine(10, 12, 10, 14)
    elif name == "notes":
        painter.drawRoundedRect(QRectF(4, 3, 12, 14), 2, 2)
        for y, end in ((7, 13), (10, 13), (13, 10)):
            painter.drawLine(7, y, end, y)
    elif name == "clipboard":
        painter.drawLine(6, 5, 4, 5)
        painter.drawLine(4, 5, 4, 17)
        painter.drawLine(4, 17, 16, 17)
        painter.drawLine(16, 17, 16, 5)
        painter.drawLine(16, 5, 14, 5)
        painter.drawRoundedRect(QRectF(7, 3, 6, 4), 1, 1)
        painter.drawLine(7, 11, 13, 11)
        painter.drawLine(7, 14, 11, 14)
    elif name == "clicker_stop":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ff8996"))
        painter.drawRoundedRect(QRectF(5, 5, 10, 10), 2, 2)
    elif name == "clicker":
        painter.drawEllipse(QRectF(4, 4, 12, 12))
        painter.drawEllipse(QRectF(8, 8, 4, 4))
        painter.drawLine(10, 2, 10, 4)
        painter.drawLine(16, 10, 18, 10)
    else:
        for y, x in ((5, 7), (10, 13), (15, 8)):
            painter.drawLine(3, y, x - 2, y)
            painter.drawLine(x + 2, y, 17, y)
            painter.drawEllipse(QRectF(x - 2, y - 2, 4, 4))
    painter.end()
    return QIcon(pixmap)


def launcher_icon(points_right, active=False):
    pixmap = QPixmap(40, 40)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#ded9ed"), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    start, end = (10, 14) if points_right else (14, 10)
    painter.drawLine(start, 6, end, 10)
    painter.drawLine(end, 10, start, 14)
    for y in (6, 10, 14):
        painter.drawPoint(6, y)
    if active:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ff8996"))
        painter.drawEllipse(QRectF(15, 2, 4, 4))
    painter.end()
    return QIcon(pixmap)


def application_icon():
    return QIcon(str(ASSETS / "icon.svg"))


def round_button(symbol, label):
    button = QPushButton(symbol)
    button.setObjectName("roundButton")
    button.setFixedSize(28, 28)
    button.setAccessibleName(label)
    button.setToolTip(label)
    return button


class EntryDialog(QDialog):
    def __init__(self, parent, alias="", secret=""):
        super().__init__(parent)
        self.setWindowTitle("Editar entrada" if alias else "Nova entrada")
        form = QFormLayout(self)
        self.alias = QLineEdit(alias)
        self.secret = QLineEdit(secret)
        self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Apelido", self.alias)
        form.addRow("Senha", self.secret)
        buttons = QDialogButtonBox()
        buttons.addButton("Salvar", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancelar", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


class Dock(QWidget):
    closed = Signal()

    def __init__(self, path, platform):
        super().__init__()
        self.path = path
        self.vault = None
        self.pending_alias = None
        self.target = None
        self.position = 0
        self.deadline = 0.0
        self.settings = QSettings()
        self.hotkeys = None
        self.hotkey_editors = {}
        self.use_shape_mask = platform == "xcb"
        self.can_pin = not platform.startswith("wayland")
        self.can_anchor = self.can_pin
        self.edge = self.settings.value("edge", "left")
        self.launcher_position = self.settings.value("launcherPosition", type=QPoint) if self.settings.contains("launcherPosition") else None
        self.launcher_offset = 0
        self.rail_direction = 1
        self.rail_open = False
        self.page = None
        self.destination = (False, None)
        self.transition = None
        self.fade_effects = []
        self.rail_progress = 0.0
        self.rail_motion = None
        self.screen_for_dock = None
        self.keyboard = None
        self.keyboard_notice = ""
        try:
            self.keyboard = keyboard_for(platform)
        except KeyboardError as error:
            self.keyboard_notice = str(error)

        self.setWindowTitle("Paste Dock")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.themes = json.loads((ASSETS / "themes.json").read_text(encoding="utf-8"))
        self.theme_sheet = Template((ASSETS / "dock.qss").read_text(encoding="utf-8"))
        theme = self.settings.value("theme", "Atlântico")
        if theme not in self.themes:
            theme = "Atlântico"
        self.setStyleSheet(self.theme_sheet.substitute(self.themes[theme]))
        self.shell = QHBoxLayout(self)
        self.shell.setContentsMargins(0, 0, 0, 0)
        self.shell.setSpacing(0)
        self.rail = QWidget()
        self.rail.setFixedWidth(RAIL_WIDTH)
        self.toggle_button = LauncherButton(self.rail, system_move=not self.can_anchor)
        self.toggle_button.setObjectName("dockToggle")
        self.toggle_button.setFixedSize(TOGGLE_SIZE, TOGGLE_SIZE)
        self.toggle_button.clicked.connect(self.toggle_rail)
        self.toggle_button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.toggle_button.customContextMenuRequested.connect(self.stop_clicker_from_launcher)
        self.toggle_button.dragged.connect(self.drag_launcher)
        self.toggle_button.drag_finished.connect(self.save_position)
        self.shortcuts = {}
        for page, label in PAGES.items():
            button = QPushButton(dock_icon(page), "", self.rail)
            button.setObjectName("dockShortcut")
            button.setFixedSize(TOGGLE_SIZE, TOGGLE_SIZE)
            button.setCheckable(True)
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(partial(self.open_page, page))
            self.shortcuts[page] = button
        self.toggle_button.raise_()
        self.shell.addWidget(self.rail)
        self.panel = QFrame()
        self.panel.setObjectName("dockPanel")
        self.shell.addWidget(self.panel, 1, Qt.AlignmentFlag.AlignVCenter)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(16, 11, 16, 15)
        layout.setSpacing(13)

        self.panel_header = QFrame()
        self.panel_header.setObjectName("dockHeader")
        heading = QHBoxLayout(self.panel_header)
        heading.setContentsMargins(0, 0, 0, 9)
        heading.setSpacing(8)
        self.panel_close = round_button("×", "Fechar painel")
        self.panel_close.setObjectName("panelClose")
        self.panel_close.setFixedSize(28, 28)
        self.panel_close.clicked.connect(lambda: self.open_page(self.page))
        self.header_icon = QLabel()
        self.header_icon.setObjectName("headerIcon")
        self.header_icon.setFixedSize(32, 32)
        self.header_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.addWidget(self.header_icon)
        self.title = QLabel()
        self.title.setObjectName("dockTitle")
        heading.addWidget(self.title, 1)
        heading.addWidget(self.panel_close)
        layout.addWidget(self.panel_header)

        self.preferences = QScrollArea()
        self.preferences.setFrameShape(QFrame.Shape.NoFrame)
        self.preferences.setWidgetResizable(True)
        self.preferences.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preferences.viewport().setObjectName("entryViewport")
        settings_content = QWidget()
        settings_content.setObjectName("entryContent")
        preferences = QFormLayout(settings_content)
        preferences.setContentsMargins(0, 0, 5, 0)
        preferences.setSpacing(8)
        preferences.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.preferences.setWidget(settings_content)
        position_section = QLabel("Janela")
        position_section.setObjectName("sectionTitle")
        preferences.addRow(position_section)
        self.theme_picker = QComboBox()
        self.theme_picker.addItems(list(self.themes))
        self.theme_picker.setCurrentText(theme)
        self.theme_picker.currentTextChanged.connect(self.change_theme)
        preferences.addRow("Tema", self.theme_picker)
        self.pin = QCheckBox("Sempre no topo")
        self.pin.setEnabled(self.can_pin)
        self.pin.setChecked(self.can_pin and self.settings.value("pinned", True, type=bool))
        self.pin.toggled.connect(self.pin_changed)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.pin.isChecked())
        preferences.addRow(self.pin)
        self.edge_button = QPushButton()
        self.edge_button.clicked.connect(self.change_edge)
        self.edge_button.setEnabled(self.can_anchor)
        preferences.addRow("Posição", self.edge_button)

        self.vault_page = QWidget()
        vault_layout = QVBoxLayout(self.vault_page)
        vault_layout.setContentsMargins(0, 0, 0, 0)
        vault_layout.setSpacing(10)
        self.lock_button = round_button("", "Bloquear cofre")
        self.lock_button.setIcon(dock_icon("vault"))
        self.lock_button.clicked.connect(self.lock)
        heading.insertWidget(2, self.lock_button)
        layout.addWidget(self.preferences, 1)
        layout.addWidget(self.vault_page, 1)
        self.notes_page = NotesPage(path.with_name("notes.txt"))
        self.clipboard_page = ClipboardPage(
            QApplication.clipboard(), self.settings, isolate_reads=platform in ("windows", "xcb")
        )
        self.clicker = AutoClickerPage(self.settings, platform)
        self.clicker.mode.currentIndexChanged.connect(self.anchor)
        self.clicker.advanced.toggled.connect(self.anchor)
        self.clicker.running_changed.connect(self.update_status_icons)
        layout.addWidget(self.notes_page, 1)
        layout.addWidget(self.clipboard_page, 1)
        layout.addWidget(self.clicker, 1)

        self.unlock_panel = QWidget()
        self.unlock_form = QFormLayout(self.unlock_panel)
        self.master = QLineEdit()
        self.master.setEchoMode(QLineEdit.EchoMode.Password)
        self.master.returnPressed.connect(self.unlock)
        self.confirmation = QLineEdit()
        self.confirmation.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirmation.returnPressed.connect(self.unlock)
        self.unlock_form.addRow("Senha mestra", self.master)
        self.unlock_form.addRow("Confirme a senha", self.confirmation)
        self.unlock_button = QPushButton()
        self.unlock_button.setObjectName("unlockButton")
        self.unlock_button.clicked.connect(self.unlock)
        self.unlock_form.addRow(self.unlock_button)
        vault_layout.addWidget(self.unlock_panel)

        self.entries_panel = QWidget()
        entries_layout = QVBoxLayout(self.entries_panel)
        options = QHBoxLayout()
        self.add_button = QPushButton("+ Nova entrada")
        self.add_button.clicked.connect(lambda: self.edit_entry())
        options.addWidget(self.add_button)
        options.addStretch()
        self.vault_timeout = QSpinBox()
        self.vault_timeout.setRange(1, 1440)
        self.vault_timeout.setValue(self.settings.value("vaultIdleMinutes", 5, type=int))
        self.vault_timeout.setSuffix(" min")
        self.vault_timeout.setKeyboardTracking(False)
        self.vault_timeout.setToolTip("Tempo sem interação antes de bloquear o cofre.")
        timeout_label = QLabel("Bloquear após")
        timeout_label.setBuddy(self.vault_timeout)
        options.addWidget(timeout_label)
        options.addWidget(self.vault_timeout)
        delay_seconds = min(15, max(1, self.settings.value("delay", 3, type=int)))
        self.delay = QLineEdit(str(delay_seconds))
        self.delay.setValidator(QIntValidator(1, 15, self.delay))
        self.delay.setMaxLength(2)
        self.delay.setFixedWidth(52)
        self.delay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.delay.setAccessibleName("Atraso em segundos")
        self.delay.editingFinished.connect(self.save_delay)
        preferences.addRow("Atraso (s)", self.delay)
        self.close_vault_on_selection = QCheckBox("Recolher cofre ao selecionar uma senha")
        self.close_vault_on_selection.setChecked(
            self.settings.value("closeVaultOnSelection", True, type=bool)
        )
        self.close_vault_on_selection.toggled.connect(
            lambda enabled: self.settings.setValue("closeVaultOnSelection", enabled)
        )
        preferences.addRow(self.close_vault_on_selection)
        shortcuts_section = QLabel("Atalhos de teclado")
        shortcuts_section.setObjectName("sectionTitle")
        preferences.addRow(shortcuts_section)
        self.hotkey_status = QLabel()
        self.hotkey_status.setWordWrap(True)
        self.hotkey_status.setObjectName("mutedText")
        preferences.addRow(self.hotkey_status)
        for token, (key, label, default) in enumerate(SHORTCUTS, start=1):
            editor = QKeySequenceEdit()
            editor.setMaximumSequenceLength(1)
            editor.setClearButtonEnabled(True)
            editor.setAccessibleName(label)
            editor.setKeySequence(QKeySequence(self.settings.value(f"shortcut/{key}", default)))
            editor.editingFinished.connect(partial(self.change_hotkey, token, key, default))
            preferences.addRow(label, editor)
            self.hotkey_editors[key] = editor
        exit_button = QPushButton("Sair do Paste Dock")
        exit_button.setObjectName("secondaryAction")
        exit_button.clicked.connect(self.close)
        preferences.addRow(exit_button)
        entries_layout.setContentsMargins(0, 0, 0, 0)
        entries_layout.addLayout(options)
        self.vault_remaining = QLabel()
        self.vault_remaining.setObjectName("mutedText")
        entries_layout.addWidget(self.vault_remaining)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.viewport().setObjectName("entryViewport")
        self.scroll.setWidgetResizable(True)
        entries_layout.addWidget(self.scroll)
        vault_layout.addWidget(self.entries_panel, 1)

        self.notice = QLabel(" ".join(filter(None, (
            "Ancoragem lateral e fixação indisponíveis no Wayland." if not self.can_pin else "",
            self.keyboard_notice,
        ))))
        self.notice.setWordWrap(True)
        self.notice.setVisible(bool(self.notice.text()))
        layout.addWidget(self.notice)
        self.status = QLabel()
        self.status.setObjectName("dockStatus")
        self.status.hide()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        vault_layout.addWidget(self.status)
        self.cancel_button = QPushButton("Cancelar digitação")
        self.cancel_button.clicked.connect(lambda: self.finish("Digitação cancelada."))
        vault_layout.addWidget(self.cancel_button)

        self.typing_timer = QTimer(self, interval=25)
        self.typing_timer.timeout.connect(self.tick)
        self.idle_timer = QTimer(self, interval=self.vault_timeout.value() * 60_000, singleShot=True)
        self.idle_timer.timeout.connect(self.lock)
        self.vault_timeout.valueChanged.connect(self.change_vault_timeout)
        self.vault_clock = QTimer(self, interval=1000)
        self.vault_clock.timeout.connect(self.update_vault_remaining)
        app = QApplication.instance()
        app.installEventFilter(self)
        app.primaryScreenChanged.connect(self.refresh_dock_screen)
        app.screenRemoved.connect(self.refresh_dock_screen)
        self.refresh_dock_screen()
        self.update_panels()
        self.update_dock()

    def refresh_dock_screen(self):
        app = QApplication.instance()
        screen = app.screenAt(self.launcher_position) if self.launcher_position is not None else None
        self.set_dock_screen(screen or app.primaryScreen())

    def set_dock_screen(self, screen):
        if screen is self.screen_for_dock:
            return
        if self.screen_for_dock is not None:
            self.screen_for_dock.availableGeometryChanged.disconnect(self.anchor)
        self.screen_for_dock = screen
        if screen is not None:
            screen.availableGeometryChanged.connect(self.anchor)
            self.anchor()

    def anchor(self):
        if self.screen_for_dock is None:
            return
        area = self.screen_for_dock.availableGeometry()
        rail_span = len(self.shortcuts) * (TOGGLE_SIZE + RAIL_GAP)
        rail_height = RAIL_WIDTH + rail_span * self.rail_open
        height = 235
        if self.page == "settings":
            height = 496
        elif self.page == "notes":
            height = 315
        elif self.page == "clipboard":
            height = 430
        elif self.page == "clicker":
            panel_layout = self.panel.layout()
            margins = panel_layout.contentsMargins()
            height = (
                self.clicker.content_height() + self.panel_header.sizeHint().height()
                + panel_layout.spacing() + margins.top() + margins.bottom()
            )
        elif self.vault is not None:
            visible_rows = min(max(len(self.vault.entries), 1), 5)
            height = 171 + 38 * visible_rows
        if self.page == "vault" and not self.status.isHidden():
            height += 42
        if self.page in ("vault", "settings") and self.notice.text():
            height += 56
        if self.pending_alias is not None:
            height += 42
        self.panel.setFixedHeight(min(height, area.height()))
        self.setFixedSize(
            min(444, area.width()) if self.page else RAIL_WIDTH,
            min(max(height, rail_height) if self.page else rail_height, area.height()),
        )
        right = self.edge == "right"
        inset = self.width() - RAIL_WIDTH + RAIL_INSET if right else RAIL_INSET
        position = self.launcher_position
        if position is None:
            x = area.right() + 1 - RAIL_INSET - TOGGLE_SIZE if right else area.left() + RAIL_INSET
            position = QPoint(x, area.center().y() - TOGGLE_SIZE // 2)
        launcher_x = max(area.left(), min(position.x(), area.right() + 1 - TOGGLE_SIZE))
        launcher_y = max(area.top(), min(position.y(), area.bottom() + 1 - TOGGLE_SIZE))
        below = area.bottom() + 1 - launcher_y - TOGGLE_SIZE
        above = launcher_y - area.top()
        self.rail_direction = -1 if below < rail_span and above > below else 1
        if not self.rail_open:
            minimum_offset = maximum_offset = RAIL_INSET
        elif self.rail_direction > 0:
            minimum_offset = RAIL_INSET
            maximum_offset = max(minimum_offset, self.height() - RAIL_INSET - TOGGLE_SIZE - rail_span)
        else:
            minimum_offset = RAIL_INSET + rail_span
            maximum_offset = max(minimum_offset, self.height() - RAIL_INSET - TOGGLE_SIZE)
        offset = (self.height() - TOGGLE_SIZE) // 2
        offset = min(max(offset, minimum_offset), maximum_offset)
        corner_x = max(area.left() - RAIL_INSET, min(launcher_x - inset, area.right() + 1 - self.width() + RAIL_INSET))
        corner_y = max(area.top() - RAIL_INSET, min(launcher_y - offset, area.bottom() + 1 - self.height() + RAIL_INSET))
        self.launcher_offset = launcher_y - corner_y
        if self.can_anchor:
            self.move(corner_x, corner_y)
        self.position_shortcuts()

    def position_shortcuts(self):
        self.shell.activate()
        x = (self.rail.width() - TOGGLE_SIZE) // 2
        step = self.rail_direction * round((TOGGLE_SIZE + RAIL_GAP) * self.rail_progress)
        for index, button in enumerate((self.toggle_button, *self.shortcuts.values())):
            button.move(x, self.launcher_offset + index * step)
        if self.use_shape_mask:
            self.update_shape()

    def update_shape(self):
        region = QRegion()
        for button in (self.toggle_button, *self.shortcuts.values()):
            if not button.isHidden():
                shape = QPainterPath()
                position = button.mapTo(self, button.rect().topLeft())
                shape.addEllipse(QRectF(position.x(), position.y(), TOGGLE_SIZE, TOGGLE_SIZE))
                region = region.united(QRegion(shape.toFillPolygon().toPolygon()))
        if self.page:
            card = QPainterPath()
            card.addRoundedRect(QRectF(self.panel.geometry()), PANEL_RADIUS, PANEL_RADIUS)
            region = region.united(QRegion(card.toFillPolygon().toPolygon()))
        self.setMask(region)

    def update_dock(self):
        right = self.edge == "right"
        self.shell.setDirection(QHBoxLayout.Direction.RightToLeft if right else QHBoxLayout.Direction.LeftToRight)
        self.panel.setVisible(self.page is not None)
        self.preferences.setVisible(self.page == "settings")
        self.vault_page.setVisible(self.page == "vault")
        self.notes_page.setVisible(self.page == "notes")
        self.clipboard_page.setVisible(self.page == "clipboard")
        self.clicker.setVisible(self.page == "clicker")
        self.notice.setVisible(self.page in ("vault", "settings") and bool(self.notice.text()))
        self.lock_button.setVisible(self.page == "vault" and self.vault is not None)
        if self.page:
            self.header_icon.setPixmap(self.shortcuts[self.page].icon().pixmap(20, 20))
        self.title.setText(PAGES.get(self.page, ""))
        for page, button in self.shortcuts.items():
            button.setVisible(self.rail_open)
            button.setChecked(self.page == page)
        edge_label = "Mover à esquerda" if right else "Mover à direita"
        self.edge_button.setText(edge_label)
        label = "Recolher atalhos" if self.rail_open else "Mostrar atalhos"
        self.toggle_button.setAccessibleName(label)
        self.update_status_icons()
        self.update_vault_remaining()
        self.anchor()

    def update_status_icons(self):
        running = self.clicker.running
        self.toggle_button.setIcon(launcher_icon((self.edge == "right") == self.rail_open, running))
        tip = self.toggle_button.accessibleName()
        self.toggle_button.setToolTip(
            f"{tip} · Clique direito para parar o autoclicker" if running
            else f"{tip} · Arraste para mover"
        )
        clicker = self.shortcuts["clicker"]
        clicker.setIcon(dock_icon("clicker_stop" if running else "clicker"))
        clicker.setToolTip("Parar autoclicker" if running else "Autoclicker")
        clicker.setAccessibleName(clicker.toolTip())
        vault = self.shortcuts["vault"]
        unlocked = self.vault is not None
        vault.setIcon(dock_icon("vault_open" if unlocked else "vault"))
        vault.setToolTip("Cofre desbloqueado" if unlocked else "Cofre bloqueado")
        vault.setAccessibleName(vault.toolTip())

    def stop_clicker_from_launcher(self):
        if self.clicker.running:
            self.clicker.stop()

    def toggle_rail(self):
        rail_open, _ = self.destination
        self.navigate(not rail_open, None)

    def open_page(self, page):
        if page == "clicker" and self.clicker.running:
            self.clicker.stop()
            return
        rail_open, current = self.destination
        if rail_open:
            self.navigate(True, None if page == current else page)

    def navigate(self, rail_open, page, *, keep_typing=False):
        self.destination = (rail_open, page)
        if page != "vault" and self.pending_alias is not None and not keep_typing:
            self.finish("Digitação cancelada.")
        self.clear_transition()
        outgoing = []
        if self.page and self.page != page:
            outgoing.append(self.panel)
            self.panel.setEnabled(False)
        if self.rail_open and not rail_open:
            outgoing.extend(self.shortcuts.values())
            self.rail_motion = (self.rail_progress, 0.0)
        self.fade(outgoing, 1.0, 0.0, 200 if self.rail_motion else 90, self.show_destination)

    def show_destination(self):
        self.clear_transition()
        previous_rail, previous_page = self.rail_open, self.page
        self.rail_open, self.page = self.destination
        opening_rail = self.rail_open and (not previous_rail or self.rail_progress < 1)
        if not self.rail_open:
            self.rail_progress = 0.0
        self.update_dock()
        self.panel.setEnabled(True)
        if self.page == "vault" and self.vault is None:
            self.master.setFocus()
        if self.page == "notes":
            self.notes_page.editor.setFocus()
        incoming = []
        if opening_rail:
            incoming.extend(self.shortcuts.values())
            self.rail_motion = (self.rail_progress, 1.0)
        if self.page and self.page != previous_page:
            incoming.append(self.panel)
        self.fade(incoming, 0.25 if opening_rail else 0.0, 1.0, 250 if opening_rail else 155,
                  self.clear_transition)

    def fade(self, widgets, start, end, duration, finished):
        if not widgets:
            finished()
            return
        for widget in widgets:
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(start)
            widget.setGraphicsEffect(effect)
        self.fade_effects = widgets
        self.transition = QVariantAnimation(self)
        self.transition.setStartValue(start)
        self.transition.setEndValue(end)
        self.transition.setDuration(duration)
        easing = QEasingCurve.Type.OutCubic if end > start else QEasingCurve.Type.InQuad
        self.transition.setEasingCurve(easing)
        self.transition.valueChanged.connect(self.update_opacity)
        self.transition.finished.connect(finished)
        self.transition.start()

    def update_opacity(self, value):
        if self.rail_motion is not None:
            start, end = self.rail_motion
            progress = (value - 0.25) / 0.75 if end > start else 1.0 - value
            self.rail_progress = start + (end - start) * progress
            self.position_shortcuts()
        for widget in self.fade_effects:
            widget.graphicsEffect().setOpacity(value)

    def clear_transition(self):
        if self.transition is not None:
            self.transition.stop()
            self.transition.deleteLater()
            self.transition = None
        for widget in self.fade_effects:
            widget.setGraphicsEffect(None)
        self.fade_effects = []
        self.rail_motion = None

    def change_edge(self):
        self.edge = "left" if self.edge == "right" else "right"
        self.launcher_position = None
        self.settings.remove("launcherPosition")
        self.settings.setValue("edge", self.edge)
        self.refresh_dock_screen()
        self.update_dock()

    def enable_hotkeys(self, platform):
        self.hotkeys = make_hotkeys(self, platform)
        self.hotkey_status.setText(self.hotkey_hint())
        for token, (page, label, _) in enumerate(SHORTCUTS, start=1):
            sequence = self.hotkey_editors[page].keySequence()
            if sequence.isEmpty():
                continue
            try:
                if not self.register_hotkey(token, page, sequence):
                    self.hotkey_status.setText(f"{label}: combinação indisponível.")
            except ValueError as error:
                self.hotkey_status.setText(f"{label}: {error}")

    def hotkey_hint(self):
        if isinstance(self.hotkeys, LocalHotkeys):
            return "Atalhos disponíveis quando o Paste Dock está em foco."
        return "Atalhos globais. Limpe um campo para desativá-lo."

    def register_hotkey(self, token, page, sequence):
        shortcut_key(sequence)
        for other, editor in self.hotkey_editors.items():
            if other != page and editor.keySequence() == sequence:
                return False
        return self.hotkeys.register(token, sequence, partial(self.show_from_shortcut, page))

    def change_hotkey(self, token, page, default):
        if self.hotkeys is None:
            return
        editor = self.hotkey_editors[page]
        current = editor.keySequence()
        previous = QKeySequence(self.settings.value(f"shortcut/{page}", default))
        if current == previous:
            return
        self.hotkeys.unregister(token)
        try:
            if not current.isEmpty() and not self.register_hotkey(token, page, current):
                raise ValueError("Combinação indisponível ou já usada.")
        except ValueError as error:
            editor.setKeySequence(previous)
            if not previous.isEmpty():
                self.register_hotkey(token, page, previous)
            self.hotkey_status.setText(str(error))
            return
        self.settings.setValue(f"shortcut/{page}", current.toString(QKeySequence.SequenceFormat.PortableText))
        self.hotkey_status.setText(self.hotkey_hint())

    def show_from_shortcut(self, page):
        if page == "clicker_toggle":
            if self.pending_alias is not None:
                self.finish("Digitação cancelada.")
            self.clicker.toggle()
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if page == "dock":
            if not self.destination[0]:
                self.navigate(True, None)
        elif self.destination != (True, page):
            self.navigate(True, page)

    def drag_launcher(self, position):
        if self.pending_alias is not None:
            self.finish("Digitação cancelada.")
        center = position + QPoint(TOGGLE_SIZE // 2, TOGGLE_SIZE // 2)
        screen = QApplication.screenAt(center) or self.screen_for_dock
        if screen is None:
            return
        self.launcher_position = position
        self.edge = "right" if center.x() > screen.availableGeometry().center().x() else "left"
        self.set_dock_screen(screen)
        self.update_dock()

    def save_position(self):
        self.launcher_position = self.toggle_button.mapToGlobal(QPoint())
        self.settings.setValue("launcherPosition", self.launcher_position)
        self.settings.setValue("edge", self.edge)

    def eventFilter(self, watched, event):
        if self.vault is not None and event.type() in (
            QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel
        ):
            self.idle_timer.start()
            self.update_vault_remaining()
        return super().eventFilter(watched, event)

    def change_vault_timeout(self, minutes):
        self.settings.setValue("vaultIdleMinutes", minutes)
        self.idle_timer.setInterval(minutes * 60_000)
        self.update_vault_remaining()

    def update_vault_remaining(self):
        if self.page == "vault" and self.vault is not None:
            minutes, seconds = divmod(max(0, (self.idle_timer.remainingTime() + 999) // 1000), 60)
            text = f"Bloqueio em {minutes}:{seconds:02d}"
            if text != self.vault_remaining.text():
                self.vault_remaining.setText(text)

    def change_theme(self, theme):
        self.setStyleSheet(self.theme_sheet.substitute(self.themes[theme]))
        self.settings.setValue("theme", theme)

    def pin_changed(self, pinned):
        self.settings.setValue("pinned", pinned)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, pinned)
        self.show()
        self.anchor()

    def update_panels(self):
        unlocked = self.vault is not None
        creating = not self.path.exists()
        self.unlock_form.setRowVisible(self.confirmation, creating)
        self.unlock_button.setText("Criar cofre" if creating else "Desbloquear")
        self.unlock_panel.setVisible(not unlocked)
        self.entries_panel.setVisible(unlocked)
        self.lock_button.setVisible(unlocked and self.page == "vault")
        self.cancel_button.setEnabled(self.pending_alias is not None)
        self.cancel_button.setVisible(self.pending_alias is not None)
        if unlocked:
            self.render_entries()
        else:
            self.scroll.setWidget(QWidget())
            self.master.setFocus()
        self.anchor()

    def show_status(self, message=""):
        if self.status.text() == message:
            return
        visibility_changed = self.status.isHidden() == bool(message)
        self.status.setText(message)
        self.status.setVisible(bool(message))
        if visibility_changed:
            self.anchor()

    def unlock(self):
        password = self.master.text()
        creating = not self.path.exists()
        if creating and (len(password) < 12 or password != self.confirmation.text()):
            self.show_status("Use pelo menos 12 caracteres e confirme a senha mestra.")
            return
        self.master.clear()
        self.confirmation.clear()
        try:
            if creating:
                self.vault = Vault.create(self.path, password.encode("utf-8"))
            else:
                self.vault = Vault.unlock(self.path, password.encode("utf-8"))
        except InvalidTag:
            self.show_status("Senha mestra incorreta ou cofre danificado.")
            return
        except (OSError, ValueError, KeyError, TypeError):
            self.show_status("Não foi possível abrir ou criar o cofre.")
            return
        self.idle_timer.start()
        self.vault_clock.start()
        self.update_status_icons()
        self.update_vault_remaining()
        self.show_status()
        self.update_panels()

    def lock(self):
        self.finish("Cofre bloqueado.")
        self.idle_timer.stop()
        self.vault_clock.stop()
        self.vault = None
        self.update_status_icons()
        for dialog in self.findChildren(QDialog):
            dialog.reject()
        self.update_panels()

    def render_entries(self):
        content = QWidget()
        content.setObjectName("entryContent")
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 4, 0)
        rows.setSpacing(2)
        for alias in sorted(self.vault.entries, key=str.casefold):
            entry_row = QFrame()
            entry_row.setObjectName("vaultRow")
            row = QHBoxLayout(entry_row)
            row.setContentsMargins(0, 0, 0, 2)
            row.setSpacing(2)
            type_button = QPushButton()
            type_button.setObjectName("entryButton")
            text = type_button.fontMetrics().elidedText(alias, Qt.TextElideMode.ElideRight, 163)
            type_button.setText(text.replace("&", "&&"))
            type_button.setToolTip(alias)
            type_button.setEnabled(self.keyboard is not None)
            type_button.clicked.connect(partial(self.start_typing, alias))
            edit_button = round_button("✎", f"Editar {alias}")
            edit_button.clicked.connect(partial(self.edit_entry, alias))
            remove_button = round_button("−", f"Excluir {alias}")
            remove_button.clicked.connect(partial(self.remove_entry, alias))
            row.addWidget(type_button, 1)
            row.addWidget(edit_button)
            row.addWidget(remove_button)
            rows.addWidget(entry_row)
        if not self.vault.entries:
            rows.addWidget(QLabel("Nenhuma entrada no cofre."))
        rows.addStretch()
        self.scroll.setWidget(content)

    def edit_entry(self, original=None):
        if self.pending_alias is not None:
            return
        dialog = EntryDialog(self, original or "", self.vault.entries.get(original, ""))
        try:
            while dialog.exec() == QDialog.DialogCode.Accepted:
                alias = dialog.alias.text().strip()
                secret = dialog.secret.text()
                if not alias or not secret or any(unicodedata.category(c) == "Cc" for c in secret):
                    QMessageBox.warning(dialog, "Entrada inválida", "Informe um apelido e uma senha sem caracteres de controle.")
                    continue
                if alias != original and alias in self.vault.entries:
                    QMessageBox.warning(dialog, "Apelido em uso", "Escolha outro apelido.")
                    continue
                entries = self.vault.entries.copy()
                if original is not None:
                    del entries[original]
                entries[alias] = secret
                self.save_entries(entries)
                break
        finally:
            dialog.secret.clear()
            dialog.deleteLater()

    def remove_entry(self, alias):
        if self.pending_alias is not None:
            return
        box = QMessageBox(
            QMessageBox.Icon.Question, "Excluir entrada", "",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self,
        )
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Excluir a entrada “{alias}”?")
        box.setDefaultButton(QMessageBox.StandardButton.No)
        answer = box.exec()
        box.deleteLater()
        if answer == QMessageBox.StandardButton.Yes and self.vault is not None:
            entries = self.vault.entries.copy()
            del entries[alias]
            self.save_entries(entries)

    def save_entries(self, entries):
        try:
            self.vault.save(entries)
        except OSError:
            self.show_status("Não foi possível gravar o cofre.")
            return
        self.show_status()
        self.render_entries()
        self.anchor()

    def save_delay(self):
        text = self.delay.text()
        if self.delay.hasAcceptableInput() and text.isdecimal():
            self.settings.setValue("delay", int(text))
        seconds = min(15, max(1, self.settings.value("delay", 3, type=int)))
        self.delay.setText(str(seconds))
        return seconds

    def start_typing(self, alias):
        if self.pending_alias is not None or self.keyboard is None:
            return
        if self.clicker.running:
            self.clicker.stop()
        self.pending_alias = alias
        self.position = 0
        self.deadline = time.monotonic() + self.save_delay()
        self.cancel_button.show()
        self.cancel_button.setEnabled(True)
        self.scroll.setEnabled(False)
        self.add_button.setEnabled(False)
        self.delay.setEnabled(False)
        self.pin.setEnabled(False)
        if self.close_vault_on_selection.isChecked():
            self.navigate(True, None, keep_typing=True)
        self.anchor()
        self.typing_timer.start()
        self.tick()

    def tick(self):
        remaining = self.deadline - time.monotonic()
        alias = self.status.fontMetrics().elidedText(self.pending_alias, Qt.TextElideMode.ElideRight, 215)
        if remaining > 0:
            self.show_status(f"{alias} · {ceil(remaining)} s\nClique no campo de destino.")
            return
        try:
            focused = self.keyboard.focused()
            if not focused or int(self.winId()) in focused:
                self.finish("Digitação cancelada. Selecione um campo em outra janela.")
                return
            if self.target is None:
                self.target = focused
                self.show_status(f"Digitando {alias}…")
            elif focused != self.target:
                self.finish("Digitação interrompida. O foco mudou.")
                return
            secret = self.vault.entries[self.pending_alias]
            self.keyboard.type_character(secret[self.position])
            self.position += 1
            if self.position == len(secret):
                self.finish("Digitação concluída.")
        except KeyboardError as error:
            self.finish(str(error))

    def finish(self, message):
        self.typing_timer.stop()
        self.pending_alias = None
        self.target = None
        self.cancel_button.hide()
        self.scroll.setEnabled(True)
        self.add_button.setEnabled(True)
        self.delay.setEnabled(True)
        self.pin.setEnabled(self.can_pin)
        self.show_status(message)
        self.anchor()

    def closeEvent(self, event):
        if not self.notes_page.save():
            QMessageBox.warning(self, "Notas rápidas", "Não foi possível salvar a nota. O aplicativo continua aberto.")
            event.ignore()
            return
        self.lock()
        self.clicker.stop()
        super().closeEvent(event)
        if event.isAccepted():
            self.closed.emit()


class DockTray(QSystemTrayIcon):
    def __init__(self, dock, icon):
        super().__init__(icon, dock)
        self.dock = dock
        self.setToolTip("Paste Dock")
        self.menu = QMenu(dock)
        self.show_action = self.menu.addAction("Mostrar dock", self.show_dock)
        self.hide_action = self.menu.addAction("Ocultar dock", self.hide_dock)
        self.menu.addSeparator()
        self.stop_clicker_action = self.menu.addAction("Parar autoclicker", lambda: dock.clicker.stop())
        self.menu.addAction("Sair do Paste Dock", dock.close)
        self.menu.aboutToShow.connect(self.update_menu)
        self.setContextMenu(self.menu)
        self.activated.connect(self.toggle_dock)

    def show_dock(self):
        self.dock.showNormal()
        self.dock.anchor()
        self.dock.raise_()
        self.dock.activateWindow()

    def hide_dock(self):
        if self.dock.pending_alias is not None:
            self.dock.finish("Digitação cancelada.")
        self.dock.hide()

    def update_menu(self):
        visible = self.dock.isVisible()
        self.show_action.setEnabled(not visible)
        self.hide_action.setEnabled(visible)
        self.stop_clicker_action.setVisible(self.dock.clicker.running)

    def toggle_dock(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.dock.isVisible():
                self.hide_dock()
            else:
                self.show_dock()


def main():
    if sys.argv[1:] == ["--fixed-pointer"]:
        from fixed_pointer import main as fixed_pointer_main
        return fixed_pointer_main()
    if sys.argv[1:] == ["--clipboard-worker"]:
        return run_clipboard_worker()
    app = QApplication(sys.argv)
    app.setApplicationName("Paste Dock")
    app.setDesktopFileName("paste-dock")
    app.setOrganizationName("Paste Dock")
    icon = application_icon()
    app.setWindowIcon(icon)
    directory = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    directory.mkdir(parents=True, exist_ok=True)
    instance_lock = QLockFile(str(directory / "vault.lock"))
    if not instance_lock.tryLock(0):
        QMessageBox.information(None, "Paste Dock", "O cofre está em uso por outra instância.")
        return 1
    window = Dock(directory / "vault.json", app.platformName())
    window.closed.connect(app.quit)
    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        app.setQuitOnLastWindowClosed(False)
        window.setWindowFlag(Qt.WindowType.Tool)
        tray = DockTray(window, icon)
        tray.show()
    window.enable_hotkeys(app.platformName())
    window.show()
    try:
        return app.exec()
    finally:
        window.clipboard_page.shutdown()
        window.clicker.shutdown()
        window.hotkeys.close()
        if tray is not None:
            tray.hide()
        if hasattr(window.keyboard, "close"):
            window.keyboard.close()
        instance_lock.unlock()


if __name__ == "__main__":
    sys.exit(main())
