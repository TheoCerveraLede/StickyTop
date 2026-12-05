"""Offscreen Qt6 tests for StickyNoteWindow flags, minimal header, menu, and resizing."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from stickytop.app import _configure_qt_platform
    from stickytop.note_window import StickyNoteWindow, hit_test_resize_edges
    from stickytop.qt_compat import QtCore, QtWidgets
    from stickytop.storage import Note

    QT_AVAILABLE = True
    Qt = QtCore.Qt
except ImportError:
    QT_AVAILABLE = False


def _sample_note(pinned: bool = True) -> "Note":
    return Note(
        id="abcd1234",
        content="Test sticky note",
        color="yellow",
        font_size=13,
        x=100,
        y=100,
        width=280,
        height=250,
        pinned=pinned,
        visible=True,
        created_at="2026-12-04T00:00:00+00:00",
        updated_at="2026-12-04T00:00:00+00:00",
    )


@unittest.skipUnless(QT_AVAILABLE, "PySide6/PyQt6 not installed in this Python interpreter")
class StickyNoteWindowQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_initial_window_flags_include_frameless_and_stays_on_top(self) -> None:
        mask = Qt.WindowType.WindowType_Mask
        win = StickyNoteWindow(_sample_note(pinned=True))
        flags = win.windowFlags()
        self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
        self.assertEqual(flags & mask, Qt.WindowType.Window)
        self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
        win.close()

    def test_configure_qt_platform_prefers_xcb_when_display_set(self) -> None:
        with patch.dict(os.environ, {"DISPLAY": ":0"}, clear=True):
            _configure_qt_platform()
            self.assertEqual(os.environ.get("QT_QPA_PLATFORM"), "xcb")

        with patch.dict(
            os.environ,
            {"DISPLAY": ":0", "QT_QPA_PLATFORM": "wayland"},
            clear=True,
        ):
            _configure_qt_platform()
            self.assertEqual(os.environ.get("QT_QPA_PLATFORM"), "wayland")

        with patch.dict(os.environ, {}, clear=True):
            _configure_qt_platform()
            self.assertIsNone(os.environ.get("QT_QPA_PLATFORM"))

    def test_header_has_only_three_dots_menu_and_close_button(self) -> None:
        win = StickyNoteWindow(_sample_note(pinned=True))
        buttons = win._header.findChildren(QtWidgets.QToolButton)
        self.assertEqual(len(buttons), 2)
        self.assertEqual([b.text() for b in buttons], ["⋯", "×"])
        win.close()

    def test_options_menu_contains_all_actions_and_pin_checked_by_default(self) -> None:
        win = StickyNoteWindow(_sample_note(pinned=True))
        menu = win.build_options_menu()
        actions = menu.actions()
        labels = [a.text() for a in actions if not a.isSeparator()]

        self.assertTrue(any(lbl.startswith("New Note") for lbl in labels))
        pin_action = next(a for a in actions if a.text().startswith("Always on Top"))
        self.assertTrue(pin_action.isCheckable())
        self.assertTrue(pin_action.isChecked())

        color_action = next(a for a in actions if a.text() == "Color")
        self.assertIsNotNone(color_action.menu())
        self.assertEqual(len(color_action.menu().actions()), 5)

        font_action = next(a for a in actions if a.text().startswith("Font Size"))
        self.assertIsNotNone(font_action.menu())
        self.assertGreaterEqual(len(font_action.menu().actions()), 6)

        self.assertTrue(any(lbl.startswith("Save as .txt") for lbl in labels))
        self.assertTrue(any(lbl.startswith("Hide Note") for lbl in labels))
        self.assertTrue(any(lbl.startswith("Delete Note") for lbl in labels))
        win.close()

    def test_toggle_pinned_updates_flags_and_emits_metadata(self) -> None:
        win = StickyNoteWindow(_sample_note(pinned=True))
        emitted: list[tuple[str, dict]] = []
        win.metadata_changed.connect(lambda nid, fields: emitted.append((nid, fields)))

        win.toggle_pinned()
        self.assertFalse(bool(win.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
        self.assertEqual(emitted[-1], ("abcd1234", {"pinned": False}))

        win.toggle_pinned()
        self.assertTrue(bool(win.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
        self.assertEqual(emitted[-1], ("abcd1234", {"pinned": True}))
        win.close()

    def test_hit_test_resize_edges_detects_all_edges_and_corners(self) -> None:
        w, h = 280, 250
        self.assertEqual(hit_test_resize_edges(QtCore.QPoint(140, 125), w, h), Qt.Edge(0))
        self.assertEqual(hit_test_resize_edges(QtCore.QPoint(2, 125), w, h), Qt.Edge.LeftEdge)
        self.assertEqual(hit_test_resize_edges(QtCore.QPoint(278, 125), w, h), Qt.Edge.RightEdge)
        self.assertEqual(hit_test_resize_edges(QtCore.QPoint(140, 2), w, h), Qt.Edge.TopEdge)
        self.assertEqual(hit_test_resize_edges(QtCore.QPoint(140, 248), w, h), Qt.Edge.BottomEdge)
        self.assertEqual(
            hit_test_resize_edges(QtCore.QPoint(2, 2), w, h),
            Qt.Edge.LeftEdge | Qt.Edge.TopEdge,
        )
        self.assertEqual(
            hit_test_resize_edges(QtCore.QPoint(278, 248), w, h),
            Qt.Edge.RightEdge | Qt.Edge.BottomEdge,
        )

    def test_uniform_color_and_hidden_scrollbars(self) -> None:
        win = StickyNoteWindow(_sample_note(pinned=True))
        self.assertEqual(
            win._editor.verticalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        self.assertEqual(
            win._editor.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        qss = win.styleSheet()
        self.assertIn("QFrame#NoteHeader", qss)
        self.assertIn("background-color: transparent;", qss)
        self.assertNotIn("border-bottom:", qss)
        self.assertNotIn("#F5E26B", qss)
        win.close()


if __name__ == "__main__":
    unittest.main()
