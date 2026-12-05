"""End-to-end tests for the StickyTop CLI in isolated XDG directories."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stickytop.cli import main


class CLITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.env = {
            "XDG_DATA_HOME": str(self.base / "data"),
            "XDG_CONFIG_HOME": str(self.base / "config"),
            "XDG_RUNTIME_DIR": str(self.base / "run"),
        }
        (self.base / "run").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with patch.dict(os.environ, self.env, clear=False):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_full_note_lifecycle_via_cli(self) -> None:
        # 1. Create note
        code, out, err = self._run_cli(
            ["new", "Finish README", "--color", "blue", "--font-size", "16", "--no-gui"]
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Created note", out)

        # 2. List JSON
        code, out, _ = self._run_cli(["list", "--json"])
        self.assertEqual(code, 0)
        notes = json.loads(out)
        self.assertEqual(len(notes), 1)
        note_id = notes[0]["id"]
        self.assertEqual(notes[0]["color"], "blue")
        self.assertEqual(notes[0]["font_size"], 16)
        self.assertEqual(notes[0]["content"], "Finish README")

        # 3. Edit note by prefix
        code, _, err = self._run_cli(
            ["edit", note_id[:4], "--text", "Updated text", "--color", "green", "--unpin"]
        )
        self.assertEqual(code, 0, err)

        code, out, _ = self._run_cli(["list", "--json"])
        notes = json.loads(out)
        self.assertEqual(notes[0]["content"], "Updated text")
        self.assertEqual(notes[0]["color"], "green")
        self.assertFalse(notes[0]["pinned"])

        # 4. Hide / show / toggle
        self._run_cli(["hide", note_id])
        _, out, _ = self._run_cli(["list", "--json"])
        self.assertFalse(json.loads(out)[0]["visible"])

        self._run_cli(["toggle"])
        _, out, _ = self._run_cli(["list", "--json"])
        self.assertTrue(json.loads(out)[0]["visible"])

        # 5. Export .txt
        dest = self.base / "exported.txt"
        code, _, err = self._run_cli(["save", note_id, str(dest)])
        self.assertEqual(code, 0, err)
        self.assertEqual(dest.read_text(encoding="utf-8"), "Updated text")

        # 6. Delete note
        code, _, err = self._run_cli(["delete", note_id])
        self.assertEqual(code, 0, err)
        _, out, _ = self._run_cli(["list", "--json"])
        self.assertEqual(json.loads(out), [])

    def test_config_and_kwin_setup_commands(self) -> None:
        code, out, _ = self._run_cli(
            ["config", "--color", "purple", "--font-size", "18", "--pinned", "false"]
        )
        self.assertEqual(code, 0)
        cfg = json.loads(out)
        self.assertEqual(cfg["default_color"], "purple")
        self.assertEqual(cfg["default_font_size"], 18)
        self.assertFalse(cfg["default_pinned"])

        code, out, _ = self._run_cli(["kwin-setup"])
        self.assertEqual(code, 0)
        self.assertIn("[stickytop-always-on-top]", out)

        with patch("stickytop.kwin.reconfigure_kwin", return_value=False):
            code, out, _ = self._run_cli(["kwin-setup", "--apply"])
            self.assertEqual(code, 0)
            rules_file = self.base / "config" / "kwinrulesrc"
            self.assertTrue(rules_file.exists())
            self.assertIn("stickytop-always-on-top", rules_file.read_text(encoding="utf-8"))

            code, _, _ = self._run_cli(["kwin-setup", "--remove"])
            self.assertEqual(code, 0)
            self.assertNotIn("stickytop-always-on-top", rules_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
