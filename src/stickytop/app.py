"""Main Qt6 application, system tray controller, and IPC bridge for StickyTop."""

import os
import queue
import sys
import threading
from pathlib import Path

from . import APP_ID, APP_NAME
from .colors import COLOR_ORDER, PALETTES
from .config import AppConfig, load_config, save_config
from .ipc import IPCServer
from .kwin import apply_keep_above_dbus
from .note_window import StickyNoteWindow
from .qt_compat import QtCore, QtGui, QtWidgets
from .storage import Note, NoteLookupError, NoteStore

Qt = QtCore.Qt

WELCOME_TEXT = (
    "Welcome to StickyTop!\n\n"
    "• Drag the top bar to move\n"
    "• Drag any border or corner to resize\n"
    "• Click ⋯ for colors, font size, Always on Top & .txt export\n"
    "• Notes are saved as plain .txt files"
)


def _find_svg_icon_path() -> Path | None:
    candidates = [
        Path(__file__).resolve().parents[2] / "data" / "icons" / f"{APP_ID}.svg",
        Path(sys.prefix) / "share" / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg",
        Path("/app/share/icons/hicolor/scalable/apps") / f"{APP_ID}.svg",
        Path("/usr/share/icons/hicolor/scalable/apps") / f"{APP_ID}.svg",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def _build_fallback_tray_icon() -> QtGui.QIcon:
    pixmap = QtGui.QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    painter.setBrush(QtGui.QColor("#FFF49C"))
    painter.setPen(QtGui.QPen(QtGui.QColor("#DFC84A"), 2))
    painter.drawRoundedRect(8, 10, 48, 46, 6, 6)

    painter.setBrush(QtGui.QColor("#F5E26B"))
    painter.drawRect(9, 11, 46, 10)

    painter.setBrush(QtGui.QColor("#D94848"))
    painter.setPen(QtGui.QPen(QtGui.QColor("#8C2424"), 1.5))
    painter.drawEllipse(26, 4, 12, 12)
    painter.end()
    return QtGui.QIcon(pixmap)


def load_app_icon() -> QtGui.QIcon:
    svg_path = _find_svg_icon_path()
    if svg_path is not None:
        icon = QtGui.QIcon(str(svg_path))
        if not icon.isNull():
            return icon
    icon = QtGui.QIcon.fromTheme(APP_ID)
    if not icon.isNull():
        return icon
    return _build_fallback_tray_icon()


def _configure_qt_platform() -> None:
    """Prefer XWayland (xcb) when DISPLAY is present for native Always-on-Top and positioning."""
    if not os.environ.get("QT_QPA_PLATFORM") and os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


class StickyTopApp:
    """Coordinates sticky-note windows, persistence, tray icon, and live IPC."""

    def __init__(self, argv: list[str] | None = None) -> None:
        _configure_qt_platform()
        self.qt_app = QtWidgets.QApplication(argv if argv is not None else sys.argv)
        self.qt_app.setApplicationName(APP_NAME)
        self.qt_app.setApplicationDisplayName(APP_NAME)
        self.qt_app.setDesktopFileName(APP_ID)
        self.qt_app.setQuitOnLastWindowClosed(False)

        self.config: AppConfig = load_config()
        self.store = NoteStore(config=self.config)
        self.windows: dict[str, StickyNoteWindow] = {}

        self._icon = load_app_icon()
        self.qt_app.setWindowIcon(self._icon)

        self._ipc_queue: queue.Queue[tuple[dict, dict, threading.Event]] = queue.Queue()
        self._ipc_server = IPCServer(self._enqueue_ipc_request)

        self._tray = QtWidgets.QSystemTrayIcon(self._icon, self.qt_app)
        self._tray_menu = QtWidgets.QMenu()
        self._tray.setContextMenu(self._tray_menu)
        self._tray.activated.connect(self._on_tray_activated)

        self._ipc_timer = QtCore.QTimer(self.qt_app)
        self._ipc_timer.setInterval(30)
        self._ipc_timer.timeout.connect(self._process_ipc_queue)

    def _enqueue_ipc_request(self, request: dict) -> dict:
        result_box: dict = {}
        done = threading.Event()
        self._ipc_queue.put((request, result_box, done))
        if not done.wait(timeout=4.0):
            return {"ok": False, "error": "GUI main thread timed out."}
        return result_box

    def _process_ipc_queue(self) -> None:
        while True:
            try:
                request, result_box, done = self._ipc_queue.get_nowait()
            except queue.Empty:
                break
            try:
                response = self.handle_ipc_command(request)
                result_box.update(response)
            except Exception as exc:  # noqa: BLE001
                result_box.update({"ok": False, "error": str(exc)})
            finally:
                done.set()

    def _create_window_for_note(self, note: Note) -> StickyNoteWindow:
        win = StickyNoteWindow(note, confirm_delete=self.config.confirm_delete)
        win.new_note_requested.connect(self._on_window_new_note)
        win.content_changed.connect(self._on_window_content_changed)
        win.metadata_changed.connect(self._on_window_metadata_changed)
        win.delete_requested.connect(self._on_window_delete)
        win.hide_requested.connect(self._on_window_hide)
        win.export_requested.connect(self._on_window_export)
        self.windows[note.id] = win
        return win

    def _ensure_window(self, note: Note) -> StickyNoteWindow:
        win = self.windows.get(note.id)
        if win is None:
            win = self._create_window_for_note(note)
        else:
            win.apply_note(note, update_geometry=False)
        return win

    def _schedule_kwin_keep_above(
        self,
        keep_above: bool,
        note_id: str | None = None,
        delay_ms: int = 200,
    ) -> None:
        """Apply KWin keepAbove asynchronously when running under native Wayland."""
        if not self.qt_app.platformName().lower().startswith("wayland"):
            return

        def _dispatch() -> None:
            threading.Thread(
                target=apply_keep_above_dbus,
                kwargs={"keep_above": keep_above, "note_id": note_id},
                daemon=True,
            ).start()

        QtCore.QTimer.singleShot(delay_ms, _dispatch)

    def _load_initial_notes(self) -> None:
        notes = self.store.list_notes()
        if not notes:
            notes = [self.store.create_note(content=WELCOME_TEXT)]
        elif not any(n.visible for n in notes):
            notes = [self.store.update_metadata(n.id, visible=True) for n in notes]

        for note in notes:
            win = self._create_window_for_note(note)
            if note.visible:
                win.show_passive()

        for note in notes:
            if note.visible and note.pinned:
                self._schedule_kwin_keep_above(True, note_id=note.id, delay_ms=150)
                self._schedule_kwin_keep_above(True, note_id=note.id, delay_ms=500)
        self._rebuild_tray_menu()

    def _on_window_new_note(self, _source_id: str) -> None:
        self.create_and_show_note()

    def _on_window_content_changed(self, note_id: str, text: str) -> None:
        try:
            self.store.update_content(note_id, text)
            self._rebuild_tray_menu()
        except NoteLookupError:
            pass

    def _on_window_metadata_changed(self, note_id: str, fields: dict) -> None:
        try:
            updated = self.store.update_metadata(note_id, **fields)
            if "pinned" in fields:
                self._schedule_kwin_keep_above(updated.pinned, note_id=note_id, delay_ms=150)
        except NoteLookupError:
            pass

    def _on_window_delete(self, note_id: str) -> None:
        self.delete_note(note_id)

    def _on_window_hide(self, note_id: str) -> None:
        self.hide_note(note_id)

    def _on_window_export(self, note_id: str, dest: str) -> None:
        try:
            self.store.export_txt(note_id, Path(dest))
        except (NoteLookupError, OSError) as exc:
            QtWidgets.QMessageBox.warning(None, APP_NAME, f"Failed to export note: {exc}")

    def create_and_show_note(
        self,
        content: str = "",
        *,
        color: str | None = None,
        font_size: int | None = None,
        x: int | None = None,
        y: int | None = None,
        pinned: bool | None = None,
        activate: bool = True,
    ) -> Note:
        note = self.store.create_note(
            content=content,
            color=color,
            font_size=font_size,
            x=x,
            y=y,
            pinned=pinned,
            visible=True,
        )
        win = self._ensure_window(note)
        if activate:
            win.show()
            win.ensure_interactive_focus()
        else:
            win.show_passive()
        if note.pinned:
            self._schedule_kwin_keep_above(True, note_id=note.id, delay_ms=150)
            self._schedule_kwin_keep_above(True, note_id=note.id, delay_ms=500)
        self._rebuild_tray_menu()
        return note

    def show_note(self, note_id: str, *, activate: bool = False) -> Note:
        note = self.store.update_metadata(note_id, visible=True)
        win = self._ensure_window(note)
        if activate:
            win.show()
            win.ensure_interactive_focus()
        else:
            win.show_passive()
        win.raise_()
        if note.pinned:
            self._schedule_kwin_keep_above(True, note_id=note.id, delay_ms=150)
            self._schedule_kwin_keep_above(True, note_id=note.id, delay_ms=500)
        self._rebuild_tray_menu()
        return note

    def hide_note(self, note_id: str) -> Note:
        win = self.windows.get(note_id)
        if win is not None:
            win.flush_pending_saves()
            win.hide()
        note = self.store.update_metadata(note_id, visible=False)
        self._rebuild_tray_menu()
        return note

    def show_all(self, *, activate: bool = False) -> int:
        notes = self.store.list_notes()
        for note in notes:
            self.show_note(note.id, activate=activate)
        return len(notes)

    def hide_all(self) -> int:
        notes = self.store.list_notes()
        for note in notes:
            self.hide_note(note.id)
        return len(notes)

    def toggle_all(self) -> str:
        notes = self.store.list_notes()
        any_visible = any(n.visible for n in notes)
        if any_visible:
            self.hide_all()
            return "hidden"
        self.show_all(activate=False)
        return "shown"

    def delete_note(self, note_id: str) -> Note:
        win = self.windows.pop(note_id, None)
        if win is not None:
            win.hide()
            win.deleteLater()
        deleted = self.store.delete_note(note_id)
        self._rebuild_tray_menu()
        return deleted

    def delete_all_notes(self) -> int:
        for win in list(self.windows.values()):
            win.hide()
            win.deleteLater()
        self.windows.clear()
        count = self.store.delete_all()
        self._rebuild_tray_menu()
        return count

    def _set_default_color(self, color_name: str) -> None:
        self.config.default_color = color_name
        self.config = save_config(self.config)
        self.store._config = self.config
        self._rebuild_tray_menu()

    def _open_notes_folder(self) -> None:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.store.notes_dir)))

    def _rebuild_tray_menu(self) -> None:
        self._tray_menu.clear()
        notes = self.store.list_notes()

        act_new = self._tray_menu.addAction("New Note")
        act_new.triggered.connect(lambda: self.create_and_show_note())

        any_visible = any(n.visible for n in notes)
        act_toggle = self._tray_menu.addAction(
            "Hide All Notes" if any_visible else "Show All Notes"
        )
        act_toggle.triggered.connect(self.toggle_all)

        hidden_notes = [n for n in notes if not n.visible]
        hidden_menu = self._tray_menu.addMenu(f"Hidden Notes ({len(hidden_notes)})")
        if not hidden_notes:
            empty_act = hidden_menu.addAction("(None)")
            empty_act.setEnabled(False)
        else:
            for note in hidden_notes:
                act = hidden_menu.addAction(f"[{note.id}] {note.preview(30)}")
                act.triggered.connect(
                    lambda _c=False, nid=note.id: self.show_note(nid, activate=True)
                )

        self._tray_menu.addSeparator()

        color_menu = self._tray_menu.addMenu("Default Color")
        for cname in COLOR_ORDER:
            pal = PALETTES[cname]
            act = color_menu.addAction(pal.label)
            act.setCheckable(True)
            act.setChecked(self.config.default_color == cname)
            act.triggered.connect(lambda _c=False, c=cname: self._set_default_color(c))

        act_folder = self._tray_menu.addAction("Open Notes Folder")
        act_folder.triggered.connect(self._open_notes_folder)

        self._tray_menu.addSeparator()
        act_quit = self._tray_menu.addAction("Quit StickyTop")
        act_quit.triggered.connect(self.quit)

        self._tray.setToolTip(f"{APP_NAME} ({len(notes)} notes)")

    def _on_tray_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_all()

    def handle_ipc_command(self, request: dict) -> dict:
        """Execute an IPC command on the Qt main thread and return JSON-serializable result."""
        cmd = request.get("cmd")

        if cmd == "new":
            note = self.create_and_show_note(
                content=str(request.get("text", "")),
                color=request.get("color"),
                font_size=request.get("font_size"),
                x=request.get("x"),
                y=request.get("y"),
                pinned=request.get("pinned"),
                activate=True,
            )
            return {"ok": True, "note": note.to_dict()}

        if cmd == "list":
            notes = self.store.list_notes()
            return {"ok": True, "notes": [n.to_dict() for n in notes]}

        if cmd == "show":
            target = request.get("id", "all")
            if target == "all":
                count = self.show_all(activate=False)
                return {"ok": True, "count": count}
            note = self.show_note(str(target), activate=True)
            return {"ok": True, "note": note.to_dict()}

        if cmd == "hide":
            target = request.get("id", "all")
            if target == "all":
                count = self.hide_all()
                return {"ok": True, "count": count}
            note = self.hide_note(str(target))
            return {"ok": True, "note": note.to_dict()}

        if cmd == "toggle":
            state = self.toggle_all()
            return {"ok": True, "state": state}

        if cmd == "edit":
            note_id = str(request.get("id", ""))
            resolved = self.store.resolve_id(note_id)
            if "text" in request and request["text"] is not None:
                self.store.update_content(resolved, str(request["text"]))
            meta_updates = {
                k: request[k]
                for k in ("color", "font_size", "pinned", "visible")
                if k in request and request[k] is not None
            }
            if meta_updates:
                note = self.store.update_metadata(resolved, **meta_updates)
            else:
                note = self.store.get_note(resolved)
            win = self._ensure_window(note)
            if note.visible:
                win.show_passive()
            else:
                win.hide()
            if "pinned" in meta_updates:
                self._schedule_kwin_keep_above(note.pinned, note_id=note.id, delay_ms=150)
            self._rebuild_tray_menu()
            return {"ok": True, "note": note.to_dict()}

        if cmd == "save":
            note_id = str(request.get("id", ""))
            resolved = self.store.resolve_id(note_id)
            win = self.windows.get(resolved)
            if win is not None:
                win.flush_pending_saves()
            dest = Path(str(request["dest"]))
            exported = self.store.export_txt(resolved, dest)
            return {"ok": True, "id": resolved, "path": str(exported)}

        if cmd == "delete":
            if request.get("all"):
                count = self.delete_all_notes()
                return {"ok": True, "count": count}
            note_id = str(request.get("id", ""))
            resolved = self.store.resolve_id(note_id)
            deleted = self.delete_note(resolved)
            return {"ok": True, "note": deleted.to_dict()}

        if cmd == "reload_config":
            self.config = load_config()
            self.store._config = self.config
            for win in self.windows.values():
                win.set_confirm_delete(self.config.confirm_delete)
            self._rebuild_tray_menu()
            return {"ok": True}

        if cmd == "quit":
            QtCore.QTimer.singleShot(25, self.quit)
            return {"ok": True}

        return {"ok": False, "error": f"Unknown command: {cmd}"}

    def quit(self) -> None:
        for win in self.windows.values():
            win.flush_pending_saves()
        self._ipc_timer.stop()
        self._ipc_server.stop()
        self._tray.hide()
        self.qt_app.quit()

    def run(self) -> int:
        self._ipc_server.start()
        self._ipc_timer.start()
        self._load_initial_notes()
        if QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            self._tray.show()
        return self.qt_app.exec()


def run_gui(argv: list[str] | None = None) -> int:
    """Entry point to start the StickyTop Qt6 GUI daemon."""
    app = StickyTopApp(argv)
    return app.run()
