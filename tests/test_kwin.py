"""Tests for KDE Plasma 6 KWin rule generation, idempotent editing, and D-Bus scripting."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stickytop.kwin import (
    KWIN_RULE_SECTION,
    apply_keep_above_dbus,
    generate_kwin_rule_section,
    install_kwin_rule,
    parse_kwin_script_path,
    remove_kwin_rule,
)


class KWinRuleTests(unittest.TestCase):
    def test_generate_rule_section_contains_required_keys(self) -> None:
        text = generate_kwin_rule_section()
        self.assertIn(f"[{KWIN_RULE_SECTION}]", text)
        self.assertIn("above=true", text)
        self.assertIn("aboverule=2", text)
        self.assertNotIn("skiptaskbar", text)
        self.assertNotIn("skipswitcher", text)
        self.assertIn("title=StickyTop - ", text)
        self.assertIn("titlematch=2", text)
        self.assertIn("types=1", text)

    def test_install_and_remove_preserves_existing_rules_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rules_path = Path(tmp) / "kwinrulesrc"
            rules_path.write_text(
                "[General]\ncount=1\nrules=custom-rule\n\n"
                "[custom-rule]\nDescription=Keep my terminal\nwmclass=kitty\n",
                encoding="utf-8",
            )

            path1, reconf1 = install_kwin_rule(rules_path, reconfigure=False)
            self.assertEqual(path1, rules_path)
            self.assertFalse(reconf1)

            content = rules_path.read_text(encoding="utf-8")
            self.assertIn("count=2", content)
            self.assertIn("rules=custom-rule,stickytop-always-on-top", content)
            self.assertIn("[custom-rule]", content)
            self.assertIn(f"[{KWIN_RULE_SECTION}]", content)

            # Second install must stay idempotent
            install_kwin_rule(rules_path, reconfigure=False)
            content_again = rules_path.read_text(encoding="utf-8")
            self.assertIn("count=2", content_again)
            self.assertEqual(content_again.count(KWIN_RULE_SECTION), 2)  # rules= + [section]

            # Remove restores count=1 and keeps custom-rule
            remove_kwin_rule(rules_path, reconfigure=False)
            after_remove = rules_path.read_text(encoding="utf-8")
            self.assertIn("count=1", after_remove)
            self.assertIn("rules=custom-rule", after_remove)
            self.assertNotIn(KWIN_RULE_SECTION, after_remove)
            self.assertIn("[custom-rule]", after_remove)

    def test_parse_kwin_script_path_handles_plasma6_and_legacy_outputs(self) -> None:
        self.assertEqual(parse_kwin_script_path("0"), "/Scripting/Script0")
        self.assertEqual(parse_kwin_script_path("5\n"), "/Scripting/Script5")
        self.assertEqual(
            parse_kwin_script_path("method return time=1.2 sender=:1.1\n   int32 12\n"),
            "/Scripting/Script12",
        )
        self.assertEqual(parse_kwin_script_path("/Scripting/Script3\n"), "/Scripting/Script3")
        self.assertIsNone(parse_kwin_script_path("-1"))
        self.assertIsNone(parse_kwin_script_path(""))

    def test_apply_keep_above_dbus_invokes_load_run_and_stop(self) -> None:
        calls: list[list[str]] = []

        def fake_run(cmd, **_kwargs):
            calls.append(cmd)
            if "loadScript" in " ".join(cmd):
                return subprocess.CompletedProcess(cmd, 0, stdout="7\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with (
            patch.dict(
                os.environ,
                {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"},
                clear=False,
            ),
            patch(
                "stickytop.kwin.shutil.which",
                side_effect=lambda name: "/usr/bin/qdbus6" if name == "qdbus6" else None,
            ),
            patch("stickytop.kwin.subprocess.run", side_effect=fake_run),
        ):
            ok = apply_keep_above_dbus(keep_above=True, note_id="abcd1234")

        self.assertTrue(ok)
        self.assertEqual(len(calls), 3)
        self.assertIn("org.kde.kwin.Scripting.loadScript", calls[0])
        self.assertEqual(calls[1][2:4], ["/Scripting/Script7", "org.kde.kwin.Script.run"])
        self.assertEqual(calls[2][2:4], ["/Scripting/Script7", "org.kde.kwin.Script.stop"])


if __name__ == "__main__":
    unittest.main()
