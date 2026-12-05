"""Color palettes and font size constants for StickyTop sticky notes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class NotePalette:
    """Visual color palette for a single sticky note."""

    name: str
    label: str
    bg: str
    header: str
    border: str
    text: str
    muted_text: str


PALETTES: dict[str, NotePalette] = {
    "yellow": NotePalette(
        name="yellow",
        label="Yellow",
        bg="#FFF49C",
        header="#F5E26B",
        border="#DFC84A",
        text="#232014",
        muted_text="#6E6327",
    ),
    "pink": NotePalette(
        name="pink",
        label="Pink",
        bg="#FFD1DC",
        header="#F4B6C6",
        border="#DE98AB",
        text="#2A181D",
        muted_text="#784A57",
    ),
    "blue": NotePalette(
        name="blue",
        label="Blue",
        bg="#CFEBFF",
        header="#B3DCFA",
        border="#8DC2EB",
        text="#14232E",
        muted_text="#406580",
    ),
    "green": NotePalette(
        name="green",
        label="Green",
        bg="#D4F7C5",
        header="#B9EBA5",
        border="#95D47E",
        text="#182914",
        muted_text="#486E3D",
    ),
    "purple": NotePalette(
        name="purple",
        label="Purple",
        bg="#E6D4FF",
        header="#D4BAFA",
        border="#B896EB",
        text="#221830",
        muted_text="#5E4A7A",
    ),
}

COLOR_ORDER: tuple[str, ...] = ("yellow", "pink", "blue", "green", "purple")
DEFAULT_COLOR = "yellow"

MIN_FONT_SIZE = 9
MAX_FONT_SIZE = 32
DEFAULT_FONT_SIZE = 13

FONT_SIZE_PRESETS: dict[str, int] = {
    "S": 11,
    "M": 13,
    "L": 16,
    "XL": 20,
}


def is_valid_color(name: str) -> bool:
    """Return True if ``name`` matches one of the built-in palettes."""
    return name.strip().lower() in PALETTES


def normalize_color(name: str | None) -> str:
    """Normalize a color name or fall back to ``DEFAULT_COLOR``."""
    if not name:
        return DEFAULT_COLOR
    key = name.strip().lower()
    return key if key in PALETTES else DEFAULT_COLOR


def get_palette(name: str | None) -> NotePalette:
    """Return the ``NotePalette`` for ``name`` (falling back to yellow)."""
    return PALETTES[normalize_color(name)]


def next_color(current: str | None) -> str:
    """Return the next color name in ``COLOR_ORDER``."""
    normalized = normalize_color(current)
    idx = COLOR_ORDER.index(normalized)
    return COLOR_ORDER[(idx + 1) % len(COLOR_ORDER)]


def clamp_font_size(size: int) -> int:
    """Clamp font point size to the supported ``[MIN_FONT_SIZE, MAX_FONT_SIZE]`` range."""
    return max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(size)))
