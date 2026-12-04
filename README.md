# PinUp

[![CI](https://github.com/TheoCerveraLede/PinUp/actions/workflows/ci.yml/badge.svg)](https://github.com/TheoCerveraLede/PinUp/actions/workflows/ci.yml)

**PinUp** is a minimalist, open-source, collaborative floating sticky-notes (*post-it*) application designed primarily for **KDE Plasma 6** (Wayland & X11) and packaged for **KDE Discover** via Flathub.

Its philosophy is extreme simplicity: clean, single-color sticky notes that float above your desktop without interrupting windows behind them, storing every note as a plain, human-readable `.txt` file.

![PinUp Sticky Notes](docs/screenshots/pinup-notes.png)

---

## Key Features

- **Real floating post-its:** Frameless, uniform single-color notes with hidden scrollbars, enabled **Always on Top** by default, and focus-on-click behavior so they never get in the way of background windows.
- **Minimalist window chrome:** Only a `⋯` options menu and a `×` close button on a transparent draggable top bar, plus full-edge and corner resizing.
- **Plain `.txt` storage:** Each note lives as an independent UTF-8 text file in `~/.local/share/pinup/notes/<id>.txt`—no proprietary formats or opaque databases.
- **Simple, practical customization:**
  - **5 classic pastel colors:** `yellow`, `pink`, `blue`, `green`, `purple`.
  - **Adjustable font size:** `9` to `32` pt (`S`, `M`, `L`, `XL` presets and quick shortcuts).
- **CLI + live IPC commands:** Create, edit, list, show, hide, export to `.txt`, or delete notes from scripts or KDE global shortcuts. Changes reflect live when the GUI is running.
- **System tray integration:** Quickly create notes, toggle visibility for all notes, restore hidden notes, or open the notes folder.

---

## Installation

### Option 1: Install as a global `pinup` command with `uv` (recommended, no `sudo`)

Requires **Python 3.10+**:

```bash
uv tool install git+https://github.com/TheoCerveraLede/PinUp.git
pinup
```

### Option 2: Local development setup

```bash
git clone https://github.com/TheoCerveraLede/PinUp.git
cd PinUp
uv venv --python 3.13
source .venv/bin/activate
uv pip install -e ".[dev]"
pinup
```

*(You can also use `python3 -m venv .venv` and `pip install -e ".[dev]"` if `python3-venv` is installed on your system.)*

### Option 3: Local Flatpak build (Flathub / KDE Discover ready)

```bash
flatpak-builder --user --install --force-clean /tmp/pinup-build flatpak/io.github.theocerveralede.PinUp.json
flatpak run io.github.theocerveralede.PinUp
```

---

## Usage & CLI Commands

Running `pinup` with no arguments launches the GUI with your sticky notes and a system tray icon.

| Command | Description |
| --- | --- |
| `pinup` / `pinup gui` | Start the GUI app (or show notes if already running). |
| `pinup new "Buy coffee"` | Create a new note (`--color`, `--font-size`, `--x`, `--y`, `--unpinned`, `--no-gui`). |
| `pinup list` | List stored notes (`--json` for structured output, `--all` for geometry details). |
| `pinup show [id]` | Show a note by ID (or unique prefix) or `all`. |
| `pinup hide [id]` | Hide a note or `all` without deleting them. |
| `pinup toggle` | Toggle visibility of all sticky notes (great for a KDE global shortcut). |
| `pinup edit <id> --color blue --font-size 16` | Update text (`--text`), color, font size, or pin state (`--pin` / `--unpin`). |
| `pinup save <id> [path.txt]` | Export a note to a specific `.txt` file. |
| `pinup delete <id>` | Delete a note permanently (or `--all` to clear all notes). |
| `pinup config --color green --font-size 14` | Set default options for newly created notes. |
| `pinup kwin-setup [--apply \| --remove]` | Show or apply an optional KWin rule for pure Wayland mode. |
| `pinup quit` | Gracefully stop the running PinUp daemon. |

### Note Controls & Shortcuts

- **Top bar:** Drag any empty area to move; click `⋯` for all options (*New Note*, *Always on Top*, *Color*, *Font Size*, *Save as .txt...*, *Hide Note*, *Delete Note*); click `×` to delete.
- **Resize:** Drag any border, corner, or the bottom-right grip.
- **Keyboard shortcuts:**
  - `Ctrl + N`: New note
  - `Ctrl + S`: Export note as `.txt`
  - `Ctrl + P`: Toggle Always on Top
  - `Ctrl + +` / `Ctrl + -` / `Ctrl + 0`: Increase, decrease, or reset font size
  - `Ctrl + W`: Hide note (kept on disk and accessible from the tray menu)
  - `Ctrl + Shift + D`: Delete note permanently

---

## KDE Plasma 6 (Wayland) Notes

On Wayland sessions, **PinUp** automatically defaults to XWayland (`QT_QPA_PLATFORM=xcb` when `DISPLAY` is available) so **Always on Top**, exact `(x, y)` positioning, and taskbar visibility work reliably out of the box.

If you explicitly run in pure Wayland mode (`QT_QPA_PLATFORM=wayland pinup`), you can optionally install a KWin window rule to enforce Always on Top:

```bash
pinup kwin-setup --apply
```

This idempotently adds a rule to `~/.config/kwinrulesrc` (`above=true`) and reconfigures KWin. You can remove it anytime with `pinup kwin-setup --remove`.

---

## Roadmap & Contributing

PinUp is intentionally small and beginner-friendly. Contributions are welcome—ideas for upcoming improvements include:

- [ ] Additional translations (i18n) and font family selector.
- [ ] Quick search from the system tray or CLI (`pinup search`).
- [ ] Native global shortcut support via XDG GlobalShortcuts portal / KGlobalAccel.
- [ ] Official Flathub submission to appear directly in **KDE Discover**.

See [CONTRIBUTING.md](CONTRIBUTING.md) to get started.

## License

Distributed under the **MIT** License. See [LICENSE](LICENSE) for details.
