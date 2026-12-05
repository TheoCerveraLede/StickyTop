"""Command-line interface for StickyTop sticky notes."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import APP_NAME, __version__
from .colors import COLOR_ORDER, MAX_FONT_SIZE, MIN_FONT_SIZE
from .config import load_config, save_config
from .ipc import is_daemon_running, send_command
from .kwin import (
    generate_kwin_rule_section,
    get_kwin_rules_path,
    install_kwin_rule,
    remove_kwin_rule,
)
from .storage import Note, NoteLookupError, NoteStore


def _parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"Expected boolean (true/false), got: {value!r}")


def _font_size_type(value: str) -> int:
    try:
        num = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid font size: {value!r}") from exc
    if not (MIN_FONT_SIZE <= num <= MAX_FONT_SIZE):
        raise argparse.ArgumentTypeError(
            f"Font size must be between {MIN_FONT_SIZE} and {MAX_FONT_SIZE}."
        )
    return num


def _format_note_row(note: Note | dict, detailed: bool = False) -> str:
    if isinstance(note, Note):
        nid = note.id
        color = note.color
        font_size = note.font_size
        pinned = note.pinned
        visible = note.visible
        x, y, w, h = note.x, note.y, note.width, note.height
        preview = note.preview(52)
    else:
        nid = note["id"]
        color = note["color"]
        font_size = note["font_size"]
        pinned = note["pinned"]
        visible = note["visible"]
        x, y, w, h = note["x"], note["y"], note["width"], note["height"]
        content = note.get("content", "")
        first_line = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")
        preview = first_line[:51] + "…" if len(first_line) > 52 else (first_line or "(empty)")

    flags = f"{'pin' if pinned else 'unpin'},{'vis' if visible else 'hid'}"
    base = f"{nid}  {color:<6}  {font_size:>2}pt  [{flags}]  {preview}"
    if detailed:
        return f"{base}\n    pos=({x},{y}) size={w}x{h}"
    return base


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stickytop",
        description=f"{APP_NAME} — Minimalist floating post-it sticky notes for KDE Plasma.",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")

    # gui
    sub.add_parser("gui", help="Launch the StickyTop GUI (default when no command is given).")

    # new
    p_new = sub.add_parser("new", help="Create a new sticky note.")
    p_new.add_argument("text", nargs="?", default="", help="Initial note text.")
    p_new.add_argument("--color", choices=COLOR_ORDER, help="Note color palette.")
    p_new.add_argument("--font-size", type=_font_size_type, help="Font size in pt (9-32).")
    p_new.add_argument("--x", type=int, help="Initial X coordinate.")
    p_new.add_argument("--y", type=int, help="Initial Y coordinate.")
    p_new.add_argument(
        "--unpinned",
        action="store_true",
        help="Create the note without keeping it always on top.",
    )
    p_new.add_argument(
        "--no-gui",
        action="store_true",
        help="Create the note on disk only without contacting a running GUI.",
    )

    # list
    p_list = sub.add_parser("list", help="List stored sticky notes.")
    p_list.add_argument("--json", action="store_true", help="Output JSON.")
    p_list.add_argument("--all", action="store_true", help="Show geometry and detailed info.")

    # show
    p_show = sub.add_parser("show", help="Show a note by ID (or 'all').")
    p_show.add_argument("id", nargs="?", default="all", help="Note ID/prefix or 'all'.")

    # hide
    p_hide = sub.add_parser("hide", help="Hide a note by ID (or 'all').")
    p_hide.add_argument("id", nargs="?", default="all", help="Note ID/prefix or 'all'.")

    # toggle
    sub.add_parser("toggle", help="Toggle visibility of all sticky notes.")

    # edit
    p_edit = sub.add_parser("edit", help="Modify an existing sticky note.")
    p_edit.add_argument("id", help="Note ID or unique prefix.")
    p_edit.add_argument("--text", help="Replace note plain-text content.")
    p_edit.add_argument("--color", choices=COLOR_ORDER, help="Change note color.")
    p_edit.add_argument("--font-size", type=_font_size_type, help="Change font size (9-32).")
    pin_group = p_edit.add_mutually_exclusive_group()
    pin_group.add_argument("--pin", action="store_true", help="Keep note above other windows.")
    pin_group.add_argument("--unpin", action="store_true", help="Allow note behind other windows.")

    # save
    p_save = sub.add_parser("save", help="Export a note as a plain .txt file.")
    p_save.add_argument("id", help="Note ID or unique prefix.")
    p_save.add_argument(
        "dest",
        nargs="?",
        help="Destination .txt path (default: ./stickytop-<id>.txt).",
    )

    # delete
    p_del = sub.add_parser("delete", help="Delete one note or all notes permanently.")
    p_del.add_argument("id", nargs="?", help="Note ID or unique prefix.")
    p_del.add_argument("--all", action="store_true", help="Delete every note.")

    # config
    p_cfg = sub.add_parser("config", help="View or update default StickyTop settings.")
    p_cfg.add_argument("--color", choices=COLOR_ORDER, help="Default color for new notes.")
    p_cfg.add_argument("--font-size", type=_font_size_type, help="Default font size (9-32).")
    p_cfg.add_argument(
        "--pinned", type=_parse_bool, help="Default always-on-top state (true/false)."
    )

    # kwin-setup
    p_kwin = sub.add_parser(
        "kwin-setup",
        help="Show or install KWin window rule for Plasma 6 Wayland.",
    )
    kwin_group = p_kwin.add_mutually_exclusive_group()
    kwin_group.add_argument("--apply", action="store_true", help="Write rule to kwinrulesrc.")
    kwin_group.add_argument("--remove", action="store_true", help="Remove rule from kwinrulesrc.")

    # quit
    sub.add_parser("quit", help="Stop the running StickyTop GUI daemon.")

    return parser


def _cmd_gui() -> int:
    if is_daemon_running():
        resp = send_command({"cmd": "show", "id": "all"})
        if not resp.get("ok"):
            print(f"Error: {resp.get('error', 'Failed to contact StickyTop.')}", file=sys.stderr)
            return 1
        return 0
    from .app import run_gui

    return run_gui(sys.argv)


def _cmd_new(args: argparse.Namespace) -> int:
    pinned = False if args.unpinned else None
    if not args.no_gui and is_daemon_running():
        payload: dict = {"cmd": "new", "text": args.text}
        if args.color is not None:
            payload["color"] = args.color
        if args.font_size is not None:
            payload["font_size"] = args.font_size
        if args.x is not None:
            payload["x"] = args.x
        if args.y is not None:
            payload["y"] = args.y
        if pinned is not None:
            payload["pinned"] = pinned
        resp = send_command(payload)
        if not resp.get("ok"):
            print(f"Error: {resp.get('error', 'Failed to create note.')}", file=sys.stderr)
            return 1
        note = resp["note"]
        print(f"Created note {note['id']} ({note['color']}, {note['font_size']}pt)")
        return 0

    store = NoteStore()
    note = store.create_note(
        content=args.text,
        color=args.color,
        font_size=args.font_size,
        x=args.x,
        y=args.y,
        pinned=pinned,
    )
    print(f"Created note {note.id} -> {store.note_file_path(note.id)}")
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    if is_daemon_running():
        resp = send_command({"cmd": "list"})
        if resp.get("ok"):
            notes = resp["notes"]
        else:
            notes = [n.to_dict() for n in NoteStore().list_notes()]
    else:
        notes = [n.to_dict() for n in NoteStore().list_notes()]

    if args.json:
        print(json.dumps(notes, indent=2, ensure_ascii=False))
        return 0

    if not notes:
        print("No notes found.")
        return 0

    for item in notes:
        print(_format_note_row(item, detailed=args.all))
    return 0


def _cmd_show_hide(command: str, target_id: str) -> int:
    if is_daemon_running():
        resp = send_command({"cmd": command, "id": target_id})
        if not resp.get("ok"):
            print(f"Error: {resp.get('error', 'IPC failure.')}", file=sys.stderr)
            return 1
        return 0

    store = NoteStore()
    visible = command == "show"
    if target_id == "all":
        for note in store.list_notes():
            store.update_metadata(note.id, visible=visible)
        print(f"Updated all notes: visible={visible}")
        return 0

    note = store.update_metadata(target_id, visible=visible)
    print(f"Note {note.id}: visible={note.visible}")
    return 0


def _cmd_toggle() -> int:
    if is_daemon_running():
        resp = send_command({"cmd": "toggle"})
        if not resp.get("ok"):
            print(f"Error: {resp.get('error', 'IPC failure.')}", file=sys.stderr)
            return 1
        print(f"Notes {resp.get('state', 'toggled')}")
        return 0

    store = NoteStore()
    notes = store.list_notes()
    target_visible = not any(n.visible for n in notes)
    for note in notes:
        store.update_metadata(note.id, visible=target_visible)
    print(f"Notes {'shown' if target_visible else 'hidden'}")
    return 0


def _cmd_edit(args: argparse.Namespace) -> int:
    pinned: bool | None = None
    if args.pin:
        pinned = True
    elif args.unpin:
        pinned = False

    if args.text is None and args.color is None and args.font_size is None and pinned is None:
        print(
            "Nothing to update. Pass --text, --color, --font-size, --pin, or --unpin.",
            file=sys.stderr,
        )
        return 2

    if is_daemon_running():
        payload: dict = {"cmd": "edit", "id": args.id}
        if args.text is not None:
            payload["text"] = args.text
        if args.color is not None:
            payload["color"] = args.color
        if args.font_size is not None:
            payload["font_size"] = args.font_size
        if pinned is not None:
            payload["pinned"] = pinned
        resp = send_command(payload)
        if not resp.get("ok"):
            print(f"Error: {resp.get('error', 'Failed to edit note.')}", file=sys.stderr)
            return 1
        note = resp["note"]
        print(f"Updated note {note['id']}")
        return 0

    store = NoteStore()
    resolved = store.resolve_id(args.id)
    if args.text is not None:
        store.update_content(resolved, args.text)
    if args.color is not None or args.font_size is not None or pinned is not None:
        store.update_metadata(
            resolved,
            color=args.color,
            font_size=args.font_size,
            pinned=pinned,
        )
    print(f"Updated note {resolved}")
    return 0


def _cmd_save(args: argparse.Namespace) -> int:
    store = NoteStore()
    resolved = store.resolve_id(args.id)
    dest = Path(args.dest) if args.dest else Path.cwd() / f"stickytop-{resolved}.txt"

    if is_daemon_running():
        resp = send_command({"cmd": "save", "id": resolved, "dest": str(dest)})
        if not resp.get("ok"):
            print(f"Error: {resp.get('error', 'Failed to save note.')}", file=sys.stderr)
            return 1
        print(f"Saved note {resolved} -> {resp['path']}")
        return 0

    exported = store.export_txt(resolved, dest)
    print(f"Saved note {resolved} -> {exported}")
    return 0


def _cmd_delete(args: argparse.Namespace) -> int:
    if not args.all and not args.id:
        print("Specify a note ID or pass --all.", file=sys.stderr)
        return 2

    if is_daemon_running():
        payload = {"cmd": "delete", "all": True} if args.all else {"cmd": "delete", "id": args.id}
        resp = send_command(payload)
        if not resp.get("ok"):
            print(f"Error: {resp.get('error', 'Failed to delete note.')}", file=sys.stderr)
            return 1
        if args.all:
            print(f"Deleted {resp['count']} note(s).")
        else:
            print(f"Deleted note {resp['note']['id']}.")
        return 0

    store = NoteStore()
    if args.all:
        count = store.delete_all()
        print(f"Deleted {count} note(s).")
        return 0
    deleted = store.delete_note(args.id)
    print(f"Deleted note {deleted.id}.")
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    cfg = load_config()
    changed = False
    if args.color is not None:
        cfg.default_color = args.color
        changed = True
    if args.font_size is not None:
        cfg.default_font_size = args.font_size
        changed = True
    if args.pinned is not None:
        cfg.default_pinned = args.pinned
        changed = True

    if changed:
        cfg = save_config(cfg)
        if is_daemon_running():
            send_command({"cmd": "reload_config"})

    print(json.dumps(asdict(cfg), indent=2, ensure_ascii=False))
    return 0


def _cmd_kwin_setup(args: argparse.Namespace) -> int:
    if args.apply:
        path, reconfigured = install_kwin_rule()
        status = (
            "and KWin reconfigured"
            if reconfigured
            else "(run KWin reconfigure or re-login if needed)"
        )
        print(f"Installed StickyTop KWin rule in {path} {status}.")
        return 0

    if args.remove:
        path, reconfigured = remove_kwin_rule()
        status = "and KWin reconfigured" if reconfigured else ""
        print(f"Removed StickyTop KWin rule from {path} {status}".strip() + ".")
        return 0

    print(f"Target KWin rules file: {get_kwin_rules_path()}\n")
    print(generate_kwin_rule_section())
    print("Run `stickytop kwin-setup --apply` to install automatically, or `--remove` to undo.")
    return 0


def _cmd_quit() -> int:
    if not is_daemon_running():
        print("StickyTop is not running.")
        return 0
    resp = send_command({"cmd": "quit"})
    if not resp.get("ok"):
        print(f"Error: {resp.get('error', 'Failed to stop StickyTop.')}", file=sys.stderr)
        return 1
    print("Stopped StickyTop.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and execute the requested StickyTop command."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        cmd = args.command or "gui"
        if cmd == "gui":
            return _cmd_gui()
        if cmd == "new":
            return _cmd_new(args)
        if cmd == "list":
            return _cmd_list(args)
        if cmd in {"show", "hide"}:
            return _cmd_show_hide(cmd, args.id)
        if cmd == "toggle":
            return _cmd_toggle()
        if cmd == "edit":
            return _cmd_edit(args)
        if cmd == "save":
            return _cmd_save(args)
        if cmd == "delete":
            return _cmd_delete(args)
        if cmd == "config":
            return _cmd_config(args)
        if cmd == "kwin-setup":
            return _cmd_kwin_setup(args)
        if cmd == "quit":
            return _cmd_quit()
    except NoteLookupError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 2
