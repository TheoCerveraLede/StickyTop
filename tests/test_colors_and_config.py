"""Tests for StickyTop color palettes and XDG configuration persistence."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stickytop.colors import (
    COLOR_ORDER,
    DEFAULT_COLOR,
    FONT_SIZE_PRESETS,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    PALETTES,
    clamp_font_size,
    get_palette,
    is_valid_color,
    next_color,
    normalize_color,
)
from stickytop.config import (
    MIN_HEIGHT,
    MIN_WIDTH,
    AppConfig,
    get_config_dir,
    get_data_dir,
    load_config,
    save_config,
)


class ColorsTests(unittest.TestCase):
    def test_five_palettes_exist(self) -> None:
        self.assertEqual(len(COLOR_ORDER), 5)
        self.assertEqual(set(COLOR_ORDER), set(PALETTES.keys()))
        for name in COLOR_ORDER:
            pal = get_palette(name)
            self.assertTrue(pal.bg.startswith("#"))
            self.assertTrue(pal.header.startswith("#"))
            self.assertTrue(pal.border.startswith("#"))
            self.assertTrue(pal.text.startswith("#"))

    def test_color_normalization_and_cycling(self) -> None:
        self.assertTrue(is_valid_color("BLUE"))
        self.assertFalse(is_valid_color("neon-orange"))
        self.assertEqual(normalize_color("  Pink "), "pink")
        self.assertEqual(normalize_color("unknown"), DEFAULT_COLOR)
        self.assertEqual(next_color("yellow"), "pink")
        self.assertEqual(next_color("purple"), "yellow")

    def test_font_size_clamp_and_presets(self) -> None:
        self.assertEqual(clamp_font_size(2), MIN_FONT_SIZE)
        self.assertEqual(clamp_font_size(99), MAX_FONT_SIZE)
        self.assertEqual(clamp_font_size(15), 15)
        self.assertEqual(FONT_SIZE_PRESETS["M"], 13)


class ConfigTests(unittest.TestCase):
    def test_xdg_dirs_respect_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "XDG_CONFIG_HOME": f"{tmp}/cfg",
                "XDG_DATA_HOME": f"{tmp}/data",
            }
            with patch.dict(os.environ, env, clear=False):
                self.assertEqual(get_config_dir(), Path(tmp) / "cfg" / "stickytop")
                self.assertEqual(get_data_dir(), Path(tmp) / "data" / "stickytop")

    def test_load_missing_and_corrupt_config_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            self.assertEqual(load_config(cfg_path), AppConfig())

            cfg_path.write_text("{broken json", encoding="utf-8")
            self.assertEqual(load_config(cfg_path), AppConfig())

    def test_save_and_reload_normalizes_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "stickytop" / "config.json"
            dirty = AppConfig(
                default_color="GREEN",
                default_font_size=100,
                default_pinned=False,
                default_width=50,
                default_height=40,
                confirm_delete=False,
            )
            saved = save_config(dirty, cfg_path)
            self.assertEqual(saved.default_color, "green")
            self.assertEqual(saved.default_font_size, MAX_FONT_SIZE)
            self.assertEqual(saved.default_width, MIN_WIDTH)
            self.assertEqual(saved.default_height, MIN_HEIGHT)
            self.assertFalse(saved.default_pinned)
            self.assertFalse(saved.confirm_delete)

            reloaded = load_config(cfg_path)
            self.assertEqual(reloaded, saved)
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["default_color"], "green")


if __name__ == "__main__":
    unittest.main()
