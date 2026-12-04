"""Tests for KDE Plasma 6 KWin rule generation and idempotent editing."""

from pathlib import Path
import tempfile
import unittest

from pinup.kwin import (
    KWIN_RULE_SECTION,
    generate_kwin_rule_section,
    install_kwin_rule,
    remove_kwin_rule,
)


class KWinRuleTests(unittest.TestCase):
    def test_generate_rule_section_contains_required_keys(self) -> None:
        text = generate_kwin_rule_section()
        self.assertIn(f"[{KWIN_RULE_SECTION}]", text)
        self.assertIn("above=true", text)
        self.assertIn("aboverule=2", text)
        self.assertIn("skiptaskbar=true", text)
        self.assertIn("skipswitcher=true", text)
        self.assertIn("wmclass=io.github.theocerveralede.pinup", text)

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
            self.assertIn("rules=custom-rule,pinup-always-on-top", content)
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


if __name__ == "__main__":
    unittest.main()
