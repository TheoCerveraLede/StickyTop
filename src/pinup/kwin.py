"""KDE Plasma 6 / KWin Wayland helper for always-on-top sticky note windows."""

import configparser
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from . import APP_ID
from .config import _atomic_write_text

KWIN_RULE_SECTION = "pinup-always-on-top"
KWIN_RULE_PROPERTIES: dict[str, str] = {
    "Description": "PinUp Sticky Notes",
    "above": "true",
    "aboverule": "3",
    "skiptaskbar": "true",
    "skiptaskbarrule": "2",
    "skipswitcher": "true",
    "skipswitcherrule": "2",
    "title": "PinUp - ",
    "titlematch": "2",
    "types": "1",
    "wmclasscomplete": "false",
    "wmclassmatch": "0",
}


def is_kde_wayland() -> bool:
    """Return True if running under a KDE Plasma Wayland session."""
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    return "KDE" in desktop and session_type == "wayland"


def get_kwin_rules_path() -> Path:
    """Return the path to ``kwinrulesrc`` under ``XDG_CONFIG_HOME``."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "kwinrulesrc"


def generate_kwin_rule_section() -> str:
    """Return the INI section text for the PinUp KWin window rule."""
    lines = [f"[{KWIN_RULE_SECTION}]"]
    for key, value in KWIN_RULE_PROPERTIES.items():
        lines.append(f"{key}={value}")
    return "\n".join(lines) + "\n"


def _load_kwin_config(rules_path: Path) -> configparser.RawConfigParser:
    parser = configparser.RawConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    if rules_path.exists():
        parser.read(rules_path, encoding="utf-8")
    return parser


def _serialize_kwin_config(parser: configparser.RawConfigParser) -> str:
    chunks: list[str] = []
    for section in parser.sections():
        chunks.append(f"[{section}]")
        for key, value in parser.items(section):
            chunks.append(f"{key}={value}")
        chunks.append("")
    return "\n".join(chunks)


def _parse_rules_list(raw_rules: str) -> list[str]:
    return [item.strip() for item in raw_rules.split(",") if item.strip()]


def install_kwin_rule(
    rules_path: Path | None = None,
    *,
    reconfigure: bool = True,
) -> tuple[Path, bool]:
    """Idempotently install the PinUp rule in ``kwinrulesrc``.

    Returns ``(rules_path, reconfigured_ok)``.
    """
    target = Path(rules_path) if rules_path is not None else get_kwin_rules_path()
    parser = _load_kwin_config(target)

    if not parser.has_section("General"):
        parser.add_section("General")

    existing_rules = _parse_rules_list(parser.get("General", "rules", fallback=""))
    if not existing_rules:
        # Preserve legacy numeric rule sections if an existing file used count=N without rules=
        numeric_sections = [s for s in parser.sections() if s.isdigit()]
        existing_rules.extend(numeric_sections)

    if KWIN_RULE_SECTION not in existing_rules:
        existing_rules.append(KWIN_RULE_SECTION)

    parser.set("General", "rules", ",".join(existing_rules))
    parser.set("General", "count", str(len(existing_rules)))

    if parser.has_section(KWIN_RULE_SECTION):
        parser.remove_section(KWIN_RULE_SECTION)
    parser.add_section(KWIN_RULE_SECTION)
    for key, value in KWIN_RULE_PROPERTIES.items():
        parser.set(KWIN_RULE_SECTION, key, value)

    _atomic_write_text(target, _serialize_kwin_config(parser))
    reconfigured = reconfigure_kwin() if reconfigure else False
    return target, reconfigured


def remove_kwin_rule(
    rules_path: Path | None = None,
    *,
    reconfigure: bool = True,
) -> tuple[Path, bool]:
    """Remove the PinUp rule from ``kwinrulesrc`` if present."""
    target = Path(rules_path) if rules_path is not None else get_kwin_rules_path()
    if not target.exists():
        return target, False

    parser = _load_kwin_config(target)
    changed = False

    if parser.has_section(KWIN_RULE_SECTION):
        parser.remove_section(KWIN_RULE_SECTION)
        changed = True

    if parser.has_section("General"):
        rules_list = _parse_rules_list(parser.get("General", "rules", fallback=""))
        if KWIN_RULE_SECTION in rules_list:
            rules_list = [r for r in rules_list if r != KWIN_RULE_SECTION]
            parser.set("General", "rules", ",".join(rules_list))
            parser.set("General", "count", str(len(rules_list)))
            changed = True
        elif changed:
            remaining = [s for s in parser.sections() if s != "General"]
            parser.set("General", "count", str(len(remaining)))

    if changed:
        _atomic_write_text(target, _serialize_kwin_config(parser))
        reconfigured = reconfigure_kwin() if reconfigure else False
        return target, reconfigured
    return target, False


def reconfigure_kwin() -> bool:
    """Ask KWin over D-Bus to reload window rules (best-effort)."""
    for binary in ("qdbus6", "qdbus"):
        exe = shutil.which(binary)
        if not exe:
            continue
        try:
            proc = subprocess.run(
                [exe, "org.kde.KWin", "/KWin", "reconfigure"],
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )
            if proc.returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass

    dbus_send = shutil.which("dbus-send")
    if dbus_send:
        try:
            proc = subprocess.run(
                [
                    dbus_send,
                    "--session",
                    "--dest=org.kde.KWin",
                    "/KWin",
                    "org.kde.KWin.reconfigure",
                ],
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            pass
    return False


def parse_kwin_script_path(raw_output: str) -> str | None:
    """Parse ``loadScript`` output from ``qdbus6`` or ``dbus-send`` into a D-Bus object path."""
    text = raw_output.strip()
    if not text:
        return None

    for token in text.split():
        cleaned = token.strip('"')
        if cleaned.startswith("/"):
            return cleaned

    for line in reversed(text.splitlines()):
        tokens = line.strip().split()
        if not tokens:
            continue
        candidate = tokens[-1].strip('"')
        try:
            script_id = int(candidate)
        except ValueError:
            continue
        if script_id >= 0:
            return f"/Scripting/Script{script_id}"
        return None
    return None


def _run_dbus_method(
    path: str,
    member: str,
    arg: str | None = None,
    *,
    capture: bool = False,
) -> subprocess.CompletedProcess[str] | None:
    """Invoke a D-Bus method on ``org.kde.KWin`` via ``qdbus6``, ``qdbus``, or ``dbus-send``."""
    for binary in ("qdbus6", "qdbus"):
        exe = shutil.which(binary)
        if exe:
            cmd = [exe, "org.kde.KWin", path, member]
            if arg is not None:
                cmd.append(arg)
            return subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )

    dbus_send = shutil.which("dbus-send")
    if dbus_send:
        cmd = [dbus_send, "--session", "--dest=org.kde.KWin"]
        if capture:
            cmd.append("--print-reply")
        cmd.extend([path, member])
        if arg is not None:
            cmd.append(f"string:{arg}")
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
    return None


def apply_keep_above_dbus(
    wm_class: str = "pinup",
    keep_above: bool = True,
    note_id: str | None = None,
) -> bool:
    """Best-effort Plasma 6 KWin script over D-Bus to toggle keepAbove for PinUp windows."""
    if not is_kde_wayland():
        return False

    val = "true" if keep_above else "false"
    escaped_class = wm_class.replace('"', "").lower()
    if note_id is not None:
        target_caption = f"PinUp - {note_id}".replace('"', "")
        condition = f'(w.caption || "") === "{target_caption}"'
    else:
        condition = (
            f'(w.resourceClass || "").toLowerCase().indexOf("{escaped_class}") !== -1 || '
            '(w.desktopFileName || "").toLowerCase().indexOf("pinup") !== -1 || '
            '(w.caption || "").indexOf("PinUp - ") === 0'
        )
    script_body = (
        "var wins = workspace.windowList();\n"
        "for (var i = 0; i < wins.length; ++i) {\n"
        "  var w = wins[i];\n"
        f"  if ({condition}) {{\n"
        f"    w.keepAbove = {val};\n"
        "    w.skipTaskbar = true;\n"
        "    w.skipSwitcher = true;\n"
        "  }\n"
        "}\n"
    )

    tmp_path: str | None = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="pinup_kwin_", suffix=".js")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(script_body)

        load_proc = _run_dbus_method(
            "/Scripting",
            "org.kde.kwin.Scripting.loadScript",
            tmp_path,
            capture=True,
        )
        if load_proc is None or load_proc.returncode != 0:
            return False

        obj_path = parse_kwin_script_path(load_proc.stdout)
        if not obj_path:
            return False

        run_proc = _run_dbus_method(obj_path, "org.kde.kwin.Script.run")
        _run_dbus_method(obj_path, "org.kde.kwin.Script.stop")
        return run_proc is not None and run_proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
