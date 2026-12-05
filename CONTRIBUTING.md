# Contributing to StickyTop

Thank you for your interest in **StickyTop**! This project aims to stay small, clean, and easy to modify.

## Project Structure

```text
StickyTop/
├── src/stickytop/
│   ├── colors.py       # 5 pastel palettes and font size ranges/presets
│   ├── config.py       # XDG configuration (~/.config/stickytop/config.json)
│   ├── storage.py      # Plain .txt persistence + state.json metadata
│   ├── ipc.py          # UNIX domain socket server/client for live commands
│   ├── kwin.py         # KWin helpers for KDE Plasma 6 (Wayland/X11)
│   ├── qt_compat.py    # PySide6 / PyQt6 compatibility layer
│   ├── note_window.py  # Floating sticky-note widget
│   ├── app.py          # System tray, window lifecycle, and IPC integration
│   └── cli.py          # `stickytop` CLI entry point
├── data/               # .desktop entry, AppStream .metainfo.xml, and SVG icon
├── flatpak/            # Flatpak manifest for Flathub / KDE Discover
└── tests/              # Unit and offscreen Qt6 test suite (stdlib unittest)
```

## Design Principles

1. **Zero heavy dependencies in the core:** `colors.py`, `config.py`, `storage.py`, `ipc.py`, `kwin.py`, and `cli.py` use only the Python standard library so the CLI stays fast and easy to test headlessly.
2. **Human-readable notes:** Note bodies always live in plain UTF-8 `.txt` files.
3. **Small, tested changes:** Non-GUI logic and window behavior should include tests under `tests/`.

## Running Checks Locally

```bash
# Lint and formatting (requires dev extras: pip install -e ".[dev]")
ruff check src tests
ruff format --check src tests

# Unit tests (including headless Qt6 tests when PySide6/PyQt6 is installed)
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Good First PR Ideas

- Improve color palette contrast or accessibility in [src/stickytop/colors.py](src/stickytop/colors.py).
- Add unit tests or batch export support for all notes.
- Refine Flatpak packaging and add screenshots for Flathub / KDE Discover.
