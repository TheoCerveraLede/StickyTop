"""XDG-compliant user configuration management for StickyTop."""

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .colors import DEFAULT_COLOR, DEFAULT_FONT_SIZE, clamp_font_size, normalize_color

DEFAULT_WIDTH = 280
DEFAULT_HEIGHT = 250
MIN_WIDTH = 180
MIN_HEIGHT = 150


@dataclass
class AppConfig:
    """Global defaults for newly created sticky notes and UI behavior."""

    default_color: str = DEFAULT_COLOR
    default_font_size: int = DEFAULT_FONT_SIZE
    default_pinned: bool = True
    default_width: int = DEFAULT_WIDTH
    default_height: int = DEFAULT_HEIGHT
    confirm_delete: bool = True

    def normalized(self) -> "AppConfig":
        """Return a copy with validated/clamped field values."""
        return AppConfig(
            default_color=normalize_color(self.default_color),
            default_font_size=clamp_font_size(self.default_font_size),
            default_pinned=bool(self.default_pinned),
            default_width=max(MIN_WIDTH, int(self.default_width)),
            default_height=max(MIN_HEIGHT, int(self.default_height)),
            confirm_delete=bool(self.confirm_delete),
        )


def get_config_dir() -> Path:
    """Return ``$XDG_CONFIG_HOME/stickytop`` (default ``~/.config/stickytop``)."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "stickytop"


def get_data_dir() -> Path:
    """Return ``$XDG_DATA_HOME/stickytop`` (default ``~/.local/share/stickytop``)."""
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / "stickytop"


def get_config_path() -> Path:
    """Return full path to ``config.json``."""
    return get_config_dir() / "config.json"


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_config(config_path: Path | None = None) -> AppConfig:
    """Load configuration from disk, returning defaults if missing or invalid."""
    path = config_path or get_config_path()
    if not path.exists():
        return AppConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppConfig()
    except (OSError, json.JSONDecodeError):
        return AppConfig()

    cfg = AppConfig(
        default_color=raw.get("default_color", DEFAULT_COLOR),
        default_font_size=raw.get("default_font_size", DEFAULT_FONT_SIZE),
        default_pinned=raw.get("default_pinned", True),
        default_width=raw.get("default_width", DEFAULT_WIDTH),
        default_height=raw.get("default_height", DEFAULT_HEIGHT),
        confirm_delete=raw.get("confirm_delete", True),
    )
    return cfg.normalized()


def save_config(config: AppConfig, config_path: Path | None = None) -> AppConfig:
    """Persist validated configuration atomically to disk."""
    path = config_path or get_config_path()
    normalized = config.normalized()
    payload = json.dumps(asdict(normalized), indent=2, ensure_ascii=False) + "\n"
    _atomic_write_text(path, payload)
    return normalized
