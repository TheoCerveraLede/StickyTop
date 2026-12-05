"""Floating frameless sticky-note window widget for StickyTop."""

from pathlib import Path

from .colors import (
    COLOR_ORDER,
    DEFAULT_FONT_SIZE,
    FONT_SIZE_PRESETS,
    PALETTES,
    clamp_font_size,
    get_palette,
)
from .qt_compat import QtCore, QtGui, QtWidgets, Signal
from .storage import Note

Qt = QtCore.Qt
RESIZE_MARGIN = 7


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


def hit_test_resize_edges(
    pos: QtCore.QPoint,
    width: int,
    height: int,
    margin: int = RESIZE_MARGIN,
) -> Qt.Edge:
    """Return the window edges/corners near ``pos`` (in window coordinates)."""
    edges = Qt.Edge(0)
    if pos.x() <= margin:
        edges |= Qt.Edge.LeftEdge
    elif pos.x() >= width - margin:
        edges |= Qt.Edge.RightEdge

    if pos.y() <= margin:
        edges |= Qt.Edge.TopEdge
    elif pos.y() >= height - margin:
        edges |= Qt.Edge.BottomEdge

    return edges


def cursor_for_edges(edges: Qt.Edge) -> Qt.CursorShape | None:
    """Return the resize cursor shape matching ``edges``, or None."""
    if not edges:
        return None
    left = bool(edges & Qt.Edge.LeftEdge)
    right = bool(edges & Qt.Edge.RightEdge)
    top = bool(edges & Qt.Edge.TopEdge)
    bottom = bool(edges & Qt.Edge.BottomEdge)

    if (left and top) or (right and bottom):
        return Qt.CursorShape.SizeFDiagCursor
    if (right and top) or (left and bottom):
        return Qt.CursorShape.SizeBDiagCursor
    if left or right:
        return Qt.CursorShape.SizeHorCursor
    if top or bottom:
        return Qt.CursorShape.SizeVerCursor
    return None


class _DragBar(QtWidgets.QFrame):
    """Top bar drag handle that moves the note without stealing background focus."""

    def __init__(self, note_window: "StickyNoteWindow") -> None:
        super().__init__(note_window)
        self._note_window = note_window
        self._dragging = False
        self._drag_offset = QtCore.QPoint()
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            win_pos = self._note_window.mapFromGlobal(event.globalPosition().toPoint())
            if hit_test_resize_edges(
                win_pos, self._note_window.width(), self._note_window.height()
            ):
                super().mousePressEvent(event)
                return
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
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setToolTip("Resize note")

    def set_grip_color(self, hex_color: str) -> None:
        self._grip_color = QtGui.QColor(hex_color)
        self.update()

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        pen = QtGui.QPen(self._grip_color, 1.4)
        painter.setPen(pen)
        painter.drawLine(4, 14, 14, 4)
        painter.drawLine(8, 14, 14, 8)
        painter.drawLine(12, 14, 14, 12)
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
    """A single frameless, resizable, always-on-top capable post-it window."""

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
        self._flags_initialized = False

        self._resize_edges = Qt.Edge(0)
        self._resize_start_pos = QtCore.QPoint()
        self._resize_start_geom = QtCore.QRect()

        self.setObjectName("StickyTopNote")
        self.setMinimumSize(180, 150)
        self.setWindowTitle(f"StickyTop - {note.id}")
        self.setMouseTracking(True)

        self._save_timer = QtCore.QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(300)
        self._save_timer.timeout.connect(self._emit_content_save)

        self._geom_timer = QtCore.QTimer(self)
        self._geom_timer.setSingleShot(True)
        self._geom_timer.setInterval(350)
        self._geom_timer.timeout.connect(self._emit_geometry_save)

        self._build_ui()
        self._install_resize_filters()
        self._setup_shortcuts()
        self.apply_note(note, update_geometry=True)

    def _build_ui(self) -> None:
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._container = QtWidgets.QFrame(self)
        self._container.setObjectName("NoteContainer")
        self._container.setMouseTracking(True)
        outer.addWidget(self._container)

        main_layout = QtWidgets.QVBoxLayout(self._container)
        main_layout.setContentsMargins(1, 1, 1, 1)
        main_layout.setSpacing(0)

        # Minimal header bar: draggable area + 3-dots menu + close button
        self._header = _DragBar(self)
        self._header.setObjectName("NoteHeader")
        self._header.setFixedHeight(28)
        header_layout = QtWidgets.QHBoxLayout(self._header)
        header_layout.setContentsMargins(6, 2, 4, 2)
        header_layout.setSpacing(2)

        header_layout.addStretch(1)

        self._btn_menu = QtWidgets.QToolButton(self._header)
        self._btn_menu.setObjectName("NoteMenuButton")
        self._btn_menu.setText("⋯")
        self._btn_menu.setToolTip("Note options")
        self._btn_menu.setCursor(Qt.CursorShape.ArrowCursor)
        self._btn_menu.clicked.connect(self._show_options_menu)
        header_layout.addWidget(self._btn_menu)

        self._btn_close = QtWidgets.QToolButton(self._header)
        self._btn_close.setObjectName("NoteCloseButton")
        self._btn_close.setText("×")
        self._btn_close.setToolTip("Delete note (or Ctrl+W to hide)")
        self._btn_close.setCursor(Qt.CursorShape.ArrowCursor)
        self._btn_close.clicked.connect(self._on_delete_clicked)
        header_layout.addWidget(self._btn_close)

        main_layout.addWidget(self._header)

        # Note body
        self._editor = QtWidgets.QPlainTextEdit(self._container)
        self._editor.setObjectName("NoteEditor")
        self._editor.setFrameStyle(QtWidgets.QFrame.Shape.NoFrame)
        self._editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._editor.setPlaceholderText("Write a quick note...")
        self._editor.setMouseTracking(True)
        self._editor.viewport().setMouseTracking(True)
        self._editor.textChanged.connect(self._on_text_changed)
        main_layout.addWidget(self._editor, 1)

        # Footer strip with bottom-right resize grip
        footer = QtWidgets.QHBoxLayout()
        footer.setContentsMargins(6, 0, 2, 2)
        footer.addStretch(1)
        self._grip = _ResizeGrip(self)
        footer.addWidget(self._grip)
        main_layout.addLayout(footer)

    def _install_resize_filters(self) -> None:
        for widget in (self._container, self._header, self._editor, self._editor.viewport()):
            widget.installEventFilter(self)

    def _setup_shortcuts(self) -> None:
        bindings = [
            ("Ctrl+N", lambda: self.new_note_requested.emit(self.note_id)),
            ("Ctrl+S", self._on_export_clicked),
            ("Ctrl+W", lambda: self.hide_requested.emit(self.note_id)),
            ("Ctrl+Shift+D", self._on_delete_clicked),
            ("Ctrl+P", self.toggle_pinned),
            ("Ctrl++", lambda: self.change_font_size(1)),
            ("Ctrl+=", lambda: self.change_font_size(1)),
            ("Ctrl+-", lambda: self.change_font_size(-1)),
            ("Ctrl+0", lambda: self.set_font_size(DEFAULT_FONT_SIZE)),
        ]
        for key, callback in bindings:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            shortcut.activated.connect(callback)

    def _is_over_header_button(self, global_pos: QtCore.QPoint) -> bool:
        for btn in (self._btn_menu, self._btn_close):
            local = btn.mapFromGlobal(global_pos)
            if btn.rect().contains(local):
                return True
        return False

    def _update_hover_cursor(self, watched: QtCore.QObject, global_pos: QtCore.QPoint) -> None:
        if self._is_over_header_button(global_pos):
            return
        win_pos = self.mapFromGlobal(global_pos)
        edges = hit_test_resize_edges(win_pos, self.width(), self.height())
        cursor = cursor_for_edges(edges)
        if cursor is not None:
            if isinstance(watched, QtWidgets.QWidget):
                watched.setCursor(cursor)
            self.setCursor(cursor)
            return

        if watched is self._editor.viewport():
            self._editor.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        elif watched is self._header:
            self._header.setCursor(Qt.CursorShape.OpenHandCursor)
        elif isinstance(watched, QtWidgets.QWidget):
            watched.unsetCursor()
        self.unsetCursor()

    def _begin_edge_resize(self, global_pos: QtCore.QPoint) -> bool:
        if self._is_over_header_button(global_pos):
            return False
        win_pos = self.mapFromGlobal(global_pos)
        edges = hit_test_resize_edges(win_pos, self.width(), self.height())
        if not edges:
            return False

        self.ensure_interactive_focus()
        handle = self.windowHandle()
        if handle is not None and handle.startSystemResize(edges):
            return True

        self._resize_edges = edges
        self._resize_start_pos = global_pos
        self._resize_start_geom = self.geometry()
        return True

    def _apply_manual_resize(self, global_pos: QtCore.QPoint) -> None:
        delta = global_pos - self._resize_start_pos
        geom = QtCore.QRect(self._resize_start_geom)
        min_w = self.minimumWidth()
        min_h = self.minimumHeight()

        if self._resize_edges & Qt.Edge.RightEdge:
            geom.setWidth(max(min_w, self._resize_start_geom.width() + delta.x()))
        elif self._resize_edges & Qt.Edge.LeftEdge:
            new_left = min(
                self._resize_start_geom.right() - min_w + 1,
                self._resize_start_geom.left() + delta.x(),
            )
            geom.setLeft(new_left)

        if self._resize_edges & Qt.Edge.BottomEdge:
            geom.setHeight(max(min_h, self._resize_start_geom.height() + delta.y()))
        elif self._resize_edges & Qt.Edge.TopEdge:
            new_top = min(
                self._resize_start_geom.bottom() - min_h + 1,
                self._resize_start_geom.top() + delta.y(),
            )
            geom.setTop(new_top)

        self.setGeometry(geom)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        etype = event.type()
        if etype == QtCore.QEvent.Type.MouseMove and isinstance(event, QtGui.QMouseEvent):
            global_pos = event.globalPosition().toPoint()
            if self._resize_edges and (event.buttons() & Qt.MouseButton.LeftButton):
                self._apply_manual_resize(global_pos)
                return True
            self._update_hover_cursor(watched, global_pos)
        elif etype == QtCore.QEvent.Type.MouseButtonPress and isinstance(event, QtGui.QMouseEvent):
            self.ensure_interactive_focus()
            if event.button() == Qt.MouseButton.LeftButton:
                if self._begin_edge_resize(event.globalPosition().toPoint()):
                    return True
        elif etype == QtCore.QEvent.Type.MouseButtonRelease and isinstance(
            event, QtGui.QMouseEvent
        ):
            if self._resize_edges and event.button() == Qt.MouseButton.LeftButton:
                self._resize_edges = Qt.Edge(0)
                return True
        return super().eventFilter(watched, event)

    def set_confirm_delete(self, confirm: bool) -> None:
        self._confirm_delete = bool(confirm)

    def _apply_window_flags(self, pinned: bool) -> None:
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if pinned:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        was_visible = self.isVisible()
        old_pos = self.pos()
        self.setWindowFlags(flags)
        if was_visible:
            self.move(old_pos)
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

            if not self._flags_initialized or self._pinned != note.pinned:
                self._pinned = note.pinned
                self._apply_window_flags(note.pinned)
                self._flags_initialized = True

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
                background-color: transparent;
                border: none;
            }}
            QToolButton {{
                background: transparent;
                color: {palette.text};
                border: none;
                border-radius: 3px;
                padding: 2px 6px;
                font-size: 13px;
                font-weight: 600;
            }}
            QToolButton:hover {{
                background-color: rgba(0, 0, 0, 0.12);
            }}
            QPlainTextEdit#NoteEditor {{
                background-color: {palette.bg};
                color: {palette.text};
                selection-background-color: {palette.border};
                padding: 2px 10px 6px 10px;
                border: none;
            }}
            """
        )

    def build_options_menu(self) -> QtWidgets.QMenu:
        """Build the 3-dots options menu containing all note actions."""
        menu = QtWidgets.QMenu(self)

        act_new = menu.addAction("New Note\tCtrl+N")
        act_new.triggered.connect(lambda: self.new_note_requested.emit(self.note_id))

        act_pin = menu.addAction("Always on Top\tCtrl+P")
        act_pin.setCheckable(True)
        act_pin.setChecked(self._pinned)
        act_pin.toggled.connect(self.set_pinned)

        menu.addSeparator()

        color_menu = menu.addMenu("Color")
        for name in COLOR_ORDER:
            pal = PALETTES[name]
            act = color_menu.addAction(_make_color_icon(pal.bg, pal.border), pal.label)
            act.setCheckable(True)
            act.setChecked(name == self._color)
            act.triggered.connect(lambda _checked=False, c=name: self.set_color(c))

        font_menu = menu.addMenu(f"Font Size ({self._font_size}pt)")
        act_larger = font_menu.addAction("Larger (A+)\tCtrl++")
        act_larger.triggered.connect(lambda: self.change_font_size(1))
        act_smaller = font_menu.addAction("Smaller (A-)\tCtrl+-")
        act_smaller.triggered.connect(lambda: self.change_font_size(-1))
        font_menu.addSeparator()
        preset_labels = {
            "S": "Small",
            "M": "Medium",
            "L": "Large",
            "XL": "Extra Large",
        }
        for key, pt in FONT_SIZE_PRESETS.items():
            act = font_menu.addAction(f"{preset_labels[key]} ({pt}pt)")
            act.setCheckable(True)
            act.setChecked(self._font_size == pt)
            act.triggered.connect(lambda _checked=False, s=pt: self.set_font_size(s))

        menu.addSeparator()

        act_save = menu.addAction("Save as .txt...\tCtrl+S")
        act_save.triggered.connect(self._on_export_clicked)

        act_hide = menu.addAction("Hide Note\tCtrl+W")
        act_hide.triggered.connect(lambda: self.hide_requested.emit(self.note_id))

        act_delete = menu.addAction("Delete Note\tCtrl+Shift+D")
        act_delete.triggered.connect(self._on_delete_clicked)

        return menu

    def _show_options_menu(self) -> None:
        menu = self.build_options_menu()
        menu.exec(self._btn_menu.mapToGlobal(QtCore.QPoint(0, self._btn_menu.height())))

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

    def set_pinned(self, pinned: bool) -> None:
        target = bool(pinned)
        if target == self._pinned:
            return
        self._pinned = target
        self._apply_window_flags(self._pinned)
        self.metadata_changed.emit(self.note_id, {"pinned": self._pinned})

    def toggle_pinned(self) -> None:
        """Toggle Always on Top state."""
        self.set_pinned(not self._pinned)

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
        default_name = str(Path.home() / f"stickytop-{self.note_id}.txt")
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
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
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
        if event.button() == Qt.MouseButton.LeftButton:
            if self._begin_edge_resize(event.globalPosition().toPoint()):
                event.accept()
                return
        self.ensure_interactive_focus()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        global_pos = event.globalPosition().toPoint()
        if self._resize_edges and (event.buttons() & Qt.MouseButton.LeftButton):
            self._apply_manual_resize(global_pos)
            event.accept()
            return
        self._update_hover_cursor(self, global_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._resize_edges and event.button() == Qt.MouseButton.LeftButton:
            self._resize_edges = Qt.Edge(0)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.flush_pending_saves()
        event.ignore()
        self.hide_requested.emit(self.note_id)
