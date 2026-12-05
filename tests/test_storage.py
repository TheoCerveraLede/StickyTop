"""Tests for StickyTop plain .txt note storage and state.json metadata."""

import tempfile
import unittest
from pathlib import Path

from stickytop.config import AppConfig
from stickytop.storage import NoteLookupError, NoteStore


class NoteStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.store = NoteStore(data_dir=self.data_dir, config=AppConfig())

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_create_read_update_and_delete_note(self) -> None:
        note = self.store.create_note("Buy milk\nCall Ana", color="blue", font_size=16)
        txt_path = self.store.note_file_path(note.id)
        self.assertTrue(txt_path.exists())
        self.assertEqual(txt_path.read_text(encoding="utf-8"), "Buy milk\nCall Ana")
        self.assertEqual(note.color, "blue")
        self.assertEqual(note.font_size, 16)
        self.assertTrue(note.pinned)
        self.assertTrue(note.visible)

        updated = self.store.update_content(note.id, "Buy oat milk")
        self.assertEqual(updated.content, "Buy oat milk")
        self.assertEqual(txt_path.read_text(encoding="utf-8"), "Buy oat milk")

        meta_updated = self.store.update_metadata(
            note.id, color="pink", font_size=20, pinned=False, x=300, y=400
        )
        self.assertEqual(meta_updated.color, "pink")
        self.assertEqual(meta_updated.font_size, 20)
        self.assertFalse(meta_updated.pinned)
        self.assertEqual((meta_updated.x, meta_updated.y), (300, 400))

        # Prefix lookup works
        fetched = self.store.get_note(note.id[:4])
        self.assertEqual(fetched.id, note.id)

        self.store.delete_note(note.id)
        self.assertFalse(txt_path.exists())
        self.assertEqual(self.store.list_notes(), [])

    def test_external_txt_autodiscovery_and_stale_cleanup(self) -> None:
        ext_path = self.store.notes_dir / "shopping.txt"
        ext_path.write_text("Apples\nBread", encoding="utf-8")

        notes = self.store.list_notes()
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].id, "shopping")
        self.assertEqual(notes[0].content, "Apples\nBread")
        self.assertEqual(notes[0].color, "yellow")

        # Removing .txt manually cleans up stale state entry on next sync
        ext_path.unlink()
        self.assertEqual(self.store.list_notes(), [])

    def test_ambiguous_prefix_and_missing_id_raise(self) -> None:
        (self.store.notes_dir / "aa111111.txt").write_text("One", encoding="utf-8")
        (self.store.notes_dir / "aa222222.txt").write_text("Two", encoding="utf-8")

        with self.assertRaises(NoteLookupError):
            self.store.resolve_id("aa")
        with self.assertRaises(NoteLookupError):
            self.store.resolve_id("zzzz")

        self.assertEqual(self.store.resolve_id("aa1"), "aa111111")

    def test_export_txt_and_delete_all(self) -> None:
        n1 = self.store.create_note("First note")
        self.store.create_note("Second note")
        export_target = self.data_dir / "exports" / "backup.txt"
        result = self.store.export_txt(n1.id, export_target)
        self.assertEqual(result, export_target)
        self.assertEqual(export_target.read_text(encoding="utf-8"), "First note")

        removed = self.store.delete_all()
        self.assertEqual(removed, 2)
        self.assertEqual(self.store.list_notes(), [])


if __name__ == "__main__":
    unittest.main()
