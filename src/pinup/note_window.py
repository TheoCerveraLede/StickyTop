"""Floating frameless sticky-note window widget for PinUp."""

from pathlib import Path

from .colors import (
    COLOR_ORDER,
    DEFAULT_FONT_SIZE,
    PALETTES,
    clamp_font_size,
    get_palette,
)
from .qt_compat import QtCore, QtGui, QtWidgets, Signal
from .storage import Note

Qt = QtCore.Qt


def _make_color_icon(hex_color: str, border_hex: str, size: int = 14) -> QtGui.QIcon:
    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QtGui.QColor(hex_color))
    painter.setPen(QtGui.QPen(QtGui.QColor(border_hex), 1.2))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return QtGui.QIcon(pixmap)


class _DragBar(QtWidgets.QFrame):
    """Top bar drag handle that moves the note without stealing background focus."""

    def __init__(self, note_window: "StickyNoteWindow") -> None:
        super().__init__(note_window)
        self._note_window = note_window
        self._dragging = False
        self._drag_offset = QtCore.QPoint()
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._note_window.ensure_interactive_focus()
            handle = self._note_window.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._dragging = True
            self._drag_offset = (
                event.globalPosition().toPoint() - self._note_window.frameGeometry().topLeft()
            )
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            self._note_window.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _ResizeGrip(QtWidgets.QWidget):
    """Bottom-right corner resize handle supporting Wayland system resize + X11 fallback."""

    def __init__(self, note_window: "StickyNoteWindow") -> None:
        super().__init__(note_window)
        self._note_window = note_window
        self._resizing = False
        self._start_pos = QtCore.QPoint()
        self._start_size = QtCore.QSize()
        self._grip_color = QtGui.QColor("#6E6327")
        self.setFixedSize(14, 14)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setToolTip("Resize note")

    def set_grip_color(self, hex_color: str) -> None:
        self._grip_color = QtGui.QColor(hex_color)
        self.update()

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        pen = QtGui.QPen(self._grip_color, 1.3)
        painter.setPen(pen)
        painter.drawLine(4, 12, 12, 4)
        painter.drawLine(8, 12, 12, 8)
        painter.end()

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._note_window.ensure_interactive_focus()
            handle = self._note_window.windowHandle()
            edges = Qt.Edge.BottomEdge | Qt.Edge.RightEdge
            if handle is not None and handle.startSystemResize(edges):
                event.accept()
                return
            self._resizing = True
            self._start_pos = event.globalPosition().toPoint()
            self._start_size = self._note_window.size()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._resizing and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._start_pos
            new_w = max(self._note_window.minimumWidth(), self._start_size.width() + delta.x())
            new_h = max(self._note_window.minimumHeight(), self._start_size.height() + delta.y())
            self._note_window.resize(new_w, new_h)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._resizing and event.button() == Qt.MouseButton.LeftButton:
            self._resizing = False
            event.accept()
            return
        super().mouseReleaseEvent(event)


class StickyNoteWindow(QtWidgets.QWidget):
    """A single frameless, always-on-top capable post-it window."""

    new_note_requested = Signal(str)
    content_changed = Signal(str, str)
    metadata_changed = Signal(str, dict)
    delete_requested = Signal(str)
    hide_requested = Signal(str)
    export_requested = Signal(str, str)

    def __init__(self, note: Note, confirm_delete: bool = True) -> None:
        super().__init__()
        self.note_id = note.id
        self._color = note.color
        self._font_size = note.font_size
        self._pinned = note.pinned
        self._confirm_delete = confirm_delete
        self._loading = False

        self.setObjectName("PinUpNote")
        self.setMinimumSize(180, 150)
        self.setWindowTitle(f"PinUp - {note.id}")

        self._save_timer = QtCore.QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(300)
        self._save_timer.timeout.connect(self._emit_content_save)

        self._geom_timer = QtCore.QTimer(self)
        self._geom_timer.setSingleShot(True)
        self._geom_timer.setInterval(350)
        self._geom_timer.timeout.connect(self._emit_geometry_save)

        self._build_ui()
        self._setup_shortcuts()
        self.apply_note(note, update_geometry=True)

    def _build_ui(self) -> None:
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._container = QtWidgets.QFrame(self)
        self._container.setObjectName("NoteContainer")
        outer.addWidget(self._container)

        main_layout = QtWidgets.QVBoxLayout(self._container)
        main_layout.setContentsMargins(1, 1, 1, 1)
        main_layout.setSpacing(0)

        # Header bar
        self._header = _DragBar(self)
        self._header.setObjectName("NoteHeader")
        self._header.setFixedHeight(30)
        header_layout = QtWidgets.QHBoxLayout(self._header)
        header_layout.setContentsMargins(5, 2, 5, 2)
        header_layout.setSpacing(2)

        self._btn_new = QtWidgets.QToolButton(self._header)
        self._btn_new.setText("+")
        self._btn_new.setToolTip("New note (Ctrl+N)")
        self._btn_new.clicked.connect(lambda: self.new_note_requested.emit(self.note_id))
        header_layout.addWidget(self._btn_new)

        self._btn_pin = QtWidgets.QToolButton(self._header)
        self._btn_pin.setText("Pin")
        self._btn_pin.setCheckable(True)
        self._btn_pin.setToolTip("Toggle Always on Top (Ctrl+P)")
        self._btn_pin.toggled.connect(self._on_pin_toggled)
        header_layout.addWidget(self._btn_pin)

        self._drag_label = QtWidgets.QLabel("···", self._header)
        self._drag_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drag_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        header_layout.addWidget(self._drag_label, 1)

        self._btn_color = QtWidgets.QToolButton(self._header)
        self._btn_color.setText("●")
        self._btn_color.setToolTip("Change note color")
        self._btn_color.clicked.connect(self._show_color_menu)
        header_layout.addWidget(self._btn_color)

        self._btn_font_down = QtWidgets.QToolButton(self._header)
        self._btn_font_down.setText("A-")
        self._btn_font_down.setToolTip("Smaller font (Ctrl+-)")
        self._btn_font_down.clicked.connect(lambda: self.change_font_size(-1))
        header_layout.addWidget(self._btn_font_down)

        self._btn_font_up = QtWidgets.QToolButton(self._header)
        self._btn_font_up.setText("A+")
        self._btn_font_up.setToolTip("Larger font (Ctrl++)")
        self._btn_font_up.clicked.connect(lambda: self.change_font_size(1))
        header_layout.addWidget(self._btn_font_up)

        self._btn_save = QtWidgets.QToolButton(self._header)
        self._btn_save.setText(".txt")
        self._btn_save.setToolTip("Save copy as .txt (Ctrl+S)")
        self._btn_save.clicked.connect(self._on_export_clicked)
        header_layout.addWidget(self._btn_save)

        self._btn_close = QtWidgets.QToolButton(self._header)
        self._btn_close.setText("×")
        self._btn_close.setToolTip("Delete note (or Ctrl+W to hide)")
        self._btn_close.clicked.connect(self._on_delete_clicked)
        header_layout.addWidget(self._btn_close)

        main_layout.addWidget(self._header)

        # Note body
        self._editor = QtWidgets.QPlainTextEdit(self._container)
        self._editor.setObjectName("NoteEditor")
        self._editor.setFrameStyle(QtWidgets.QFrame.Shape.NoFrame)
        self._editor.setPlaceholderText("Write a quick note...")
        self._editor.textChanged.connect(self._on_text_changed)
        main_layout.addWidget(self._editor, 1)

        # Footer strip with subtle resize grip
        footer = QtWidgets.QHBoxLayout()
        footer.setContentsMargins(6, 0, 2, 2)
        footer.addStretch(1)
        self._grip = _ResizeGrip(self)
        footer.addWidget(self._grip)
        main_layout.addLayout(footer)

    def _setup_shortcuts(self) -> None:
        bindings = [
            ("Ctrl+N", lambda: self.new_note_requested.emit(self.note_id)),
            ("Ctrl+S", self._on_export_clicked),
            ("Ctrl+W", lambda: self.hide_requested.emit(self.note_id)),
            ("Ctrl+Shift+D", self._on_delete_clicked),
            ("Ctrl+P", self._btn_pin.toggle),
            ("Ctrl++", lambda: self.change_font_size(1)),
            ("Ctrl+=", lambda: self.change_font_size(1)),
            ("Ctrl+-", lambda: self.change_font_size(-1)),
            ("Ctrl+0", lambda: self.set_font_size(DEFAULT_FONT_SIZE)),
        ]
        for key, callback in bindings:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            shortcut.activated.connect(callback)

    def set_confirm_delete(self, confirm: bool) -> None:
        self._confirm_delete = bool(confirm)

    def _apply_window_flags(self, pinned: bool) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if pinned:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if was_visible:
            self.show_passive()

    def show_passive(self) -> None:
        """Show the sticky note without stealing focus from background windows."""
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()

    def ensure_interactive_focus(self) -> None:
        """Enable focus when the user explicitly interacts with this note."""
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.activateWindow()

    def apply_note(self, note: Note, *, update_geometry: bool = False) -> None:
        """Synchronize widget state from a ``Note`` object."""
        self._loading = True
        try:
            self._color = note.color
            self._font_size = note.font_size
            if self._editor.toPlainText() != note.content:
                self._editor.setPlainText(note.content)

            if self._btn_pin.isChecked() != note.pinned:
                self._btn_pin.setChecked(note.pinned)
            if self._pinned != note.pinned or self.windowFlags() == Qt.WindowType.Widget:
                self._pinned = note.pinned
                self._apply_window_flags(note.pinned)

            if update_geometry:
                self.resize(note.width, note.height)
                self.move(note.x, note.y)

            self._apply_theme()
        finally:
            self._loading = False

    def _apply_theme(self) -> None:
        palette = get_palette(self._color)
        font = QtGui.QFont(self._editor.font())
        font.setPointSize(self._font_size)
        self._editor.setFont(font)
        self._grip.set_grip_color(palette.muted_text)

        self.setStyleSheet(
            f"""
            QFrame#NoteContainer {{
                background-color: {palette.bg};
                border: 1px solid {palette.border};
                border-radius: 6px;
            }}
            QFrame#NoteHeader {{
                background-color: {palette.header};
                border-top-left-radius: 5px;
                border-top-right-radius: 5px;
                border-bottom: 1px solid {palette.border};
            }}
            QLabel {{
                color: {palette.muted_text};
                font-weight: bold;
                background: transparent;
            }}
            QToolButton {{
                background: transparent;
                color: {palette.text};
                border: none;
                border-radius: 3px;
                padding: 2px 5px;
                font-size: 11px;
                font-weight: 600;
            }}
            QToolButton:hover {{
                background-color: rgba(0, 0, 0, 0.10);
            }}
            QToolButton:checked {{
                background-color: rgba(0, 0, 0, 0.18);
            }}
            QPlainTextEdit#NoteEditor {{
                background-color: {palette.bg};
                color: {palette.text};
                selection-background-color: {palette.border};
                padding: 6px 8px;
                border: none;
            }}
            """
        )

    def _show_color_menu(self) -> None:
        menu = QtWidgets.QMenu(self)
        for name in COLOR_ORDER:
            pal = PALETTES[name]
            action = menu.addAction(_make_color_icon(pal.bg, pal.border), pal.label)
            action.setCheckable(True)
            action.setChecked(name == self._color)
            action.triggered.connect(lambda _checked=False, c=name: self.set_color(c))
        menu.exec(self._btn_color.mapToGlobal(QtCore.QPoint(0, self._btn_color.height())))

    def set_color(self, color_name: str) -> None:
        if color_name == self._color:
            return
        self._color = color_name
        self._apply_theme()
        self.metadata_changed.emit(self.note_id, {"color": color_name})

    def change_font_size(self, delta: int) -> None:
        self.set_font_size(self._font_size + delta)

    def set_font_size(self, size: int) -> None:
        clamped = clamp_font_size(size)
        if clamped == self._font_size:
            return
        self._font_size = clamped
        self._apply_theme()
        self.metadata_changed.emit(self.note_id, {"font_size": clamped})

    def _on_pin_toggled(self, checked: bool) -> None:
        if self._loading:
            return
        self._pinned = bool(checked)
        self._apply_window_flags(self._pinned)
        self.metadata_changed.emit(self.note_id, {"pinned": self._pinned})

    def _on_text_changed(self) -> None:
        if not self._loading:
            self._save_timer.start()

    def _emit_content_save(self) -> None:
        self.content_changed.emit(self.note_id, self._editor.toPlainText())

    def _emit_geometry_save(self) -> None:
        self.metadata_changed.emit(
            self.note_id,
            {
                "x": self.x(),
                "y": self.y(),
                "width": self.width(),
                "height": self.height(),
            },
        )

    def flush_pending_saves(self) -> None:
        """Immediately emit any pending text or geometry changes."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._emit_content_save()
        if self._geom_timer.isActive():
            self._geom_timer.stop()
            self._emit_geometry_save()

    def _on_export_clicked(self) -> None:
        self.flush_pending_saves()
        default_name = str(Path.home() / f"pinup-{self.note_id}.txt")
        dest, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Export Note as Plain Text",
            default_name,
            "Text Files (*.txt);;All Files (*)",
        )
        if dest:
            self.export_requested.emit(self.note_id, dest)

    def _on_delete_clicked(self) -> None:
        text = self._editor.toPlainText().strip()
        if self._confirm_delete and text:
            reply = QtWidgets.QMessageBox.question(
                self,
                "Delete Note",
                "Delete this sticky note permanently?",
                QtWidgets.QMessageBox.StandardButton.Yes
                | QtWidgets.QMessageBox.StandardButton.No,
                QtWidgets.QMessageBox.StandardButton.No,
            )
            if reply != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        self.delete_requested.emit(self.note_id)

    def moveEvent(self, event: QtGui.QMoveEvent) -> None:
        super().moveEvent(event)
        if not self._loading and self.isVisible():
            self._geom_timer.start()

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        if not self._loading and self.isVisible():
            self._geom_timer.start()

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        self.ensure_interactive_focus()
        super().mousePressEvent(event)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.flush_pending_saves()
        event.ignore()
        self.hide_requested.emit(self.note_id)
