"""Plain .txt note storage and JSON metadata persistence for PinUp."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import uuid

from .colors import clamp_font_size, normalize_color
from .config import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    MIN_HEIGHT,
    MIN_WIDTH,
    AppConfig,
    _atomic_write_text,
    get_data_dir,
    load_config,
)

RULE_DEFAULT_X = 120
RULE_DEFAULT_Y = 120
CASCADE_STEP = 34


class NoteLookupError(ValueError):
    """Raised when a note ID cannot be resolved uniquely."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Note:
    """In-memory representation of a PinUp sticky note."""

    id: str
    content: str
    color: str
    font_size: int
    x: int
    y: int
    width: int
    height: int
    pinned: bool
    visible: bool
    created_at: str
    updated_at: str

    def preview(self, max_len: int = 48) -> str:
        """Return a single-line summary of the note content."""
        first_line = ""
        for line in self.content.splitlines():
            stripped = line.strip()
            if stripped:
                first_line = stripped
                break
        if not first_line:
            return "(empty)"
        if len(first_line) <= max_len:
            return first_line
        return first_line[: max_len - 1] + "…"

    def to_metadata_dict(self) -> dict:
        """Serialize metadata fields (excluding plain text body)."""
        return {
            "id": self.id,
            "color": self.color,
            "font_size": self.font_size,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "pinned": self.pinned,
            "visible": self.visible,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_dict(self, include_content: bool = True) -> dict:
        """Serialize note metadata and optionally its text content."""
        data = self.to_metadata_dict()
        if include_content:
            data["content"] = self.content
        return data


class NoteStore:
    """Manages plain-text notes in ``notes/<id>.txt`` and metadata in ``state.json``."""

    def __init__(
        self,
        data_dir: Path | None = None,
        config: AppConfig | None = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir is not None else get_data_dir()
        self.notes_dir = self.data_dir / "notes"
        self.state_path = self.data_dir / "state.json"
        self._config = config.normalized() if config is not None else None
        self._lock = threading.RLock()
        self.notes_dir.mkdir(parents=True, exist_ok=True)

    @property
    def config(self) -> AppConfig:
        """Return active configuration defaults (loaded dynamically if unset)."""
        if self._config is not None:
            return self._config
        return load_config()

    def note_file_path(self, note_id: str) -> Path:
        """Return the ``.txt`` path for ``note_id``."""
        return self.notes_dir / f"{note_id}.txt"

    def _load_raw_state(self) -> dict[str, dict]:
        if not self.state_path.exists():
            return {}
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        notes = payload.get("notes", payload)
        if not isinstance(notes, dict):
            return {}
        return {
            str(k): v
            for k, v in notes.items()
            if isinstance(v, dict)
        }

    def _save_raw_state(self, state: dict[str, dict]) -> None:
        payload = json.dumps({"version": 1, "notes": state}, indent=2, ensure_ascii=False) + "\n"
        _atomic_write_text(self.state_path, payload)

    def _default_metadata(self, note_id: str, index: int = 0, timestamp: str | None = None) -> dict:
        cfg = self.config
        now = timestamp or _utc_now_iso()
        offset = (index % 8) * CASCADE_STEP
        return {
            "id": note_id,
            "color": cfg.default_color,
            "font_size": cfg.default_font_size,
            "x": RULE_DEFAULT_X + offset,
            "y": RULE_DEFAULT_Y + offset,
            "width": cfg.default_width,
            "height": cfg.default_height,
            "pinned": cfg.default_pinned,
            "visible": True,
            "created_at": now,
            "updated_at": now,
        }

    def _normalize_metadata(self, note_id: str, raw: dict) -> dict:
        cfg = self.config
        now = _utc_now_iso()
        return {
            "id": note_id,
            "color": normalize_color(raw.get("color", cfg.default_color)),
            "font_size": clamp_font_size(raw.get("font_size", cfg.default_font_size)),
            "x": int(raw.get("x", RULE_DEFAULT_X)),
            "y": int(raw.get("y", RULE_DEFAULT_Y)),
            "width": max(MIN_WIDTH, int(raw.get("width", DEFAULT_WIDTH))),
            "height": max(MIN_HEIGHT, int(raw.get("height", DEFAULT_HEIGHT))),
            "pinned": bool(raw.get("pinned", cfg.default_pinned)),
            "visible": bool(raw.get("visible", True)),
            "created_at": str(raw.get("created_at") or now),
            "updated_at": str(raw.get("updated_at") or now),
        }

    def sync_external_files(self) -> dict[str, dict]:
        """Reconcile ``state.json`` with ``.txt`` files currently in ``notes/``."""
        with self._lock:
            self.notes_dir.mkdir(parents=True, exist_ok=True)
            state = self._load_raw_state()
            txt_files = {p.stem: p for p in sorted(self.notes_dir.glob("*.txt"))}
            changed = False

            for stale_id in list(state.keys()):
                if stale_id not in txt_files:
                    del state[stale_id]
                    changed = True

            for idx, (note_id, path) in enumerate(txt_files.items()):
                if note_id not in state:
                    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(
                        timespec="seconds"
                    )
                    state[note_id] = self._default_metadata(
                        note_id, index=len(state) + idx, timestamp=mtime
                    )
                    changed = True
                else:
                    normalized = self._normalize_metadata(note_id, state[note_id])
                    if normalized != state[note_id]:
                        state[note_id] = normalized
                        changed = True

            if changed:
                self._save_raw_state(state)
            return state

    def _build_note(self, note_id: str, meta: dict) -> Note:
        path = self.note_file_path(note_id)
        content = path.read_text(encoding="utf-8") if path.exists() else ""
        norm = self._normalize_metadata(note_id, meta)
        return Note(
            id=note_id,
            content=content,
            color=norm["color"],
            font_size=norm["font_size"],
            x=norm["x"],
            y=norm["y"],
            width=norm["width"],
            height=norm["height"],
            pinned=norm["pinned"],
            visible=norm["visible"],
            created_at=norm["created_at"],
            updated_at=norm["updated_at"],
        )

    def resolve_id(self, id_or_prefix: str) -> str:
        """Resolve an exact note ID or unambiguous prefix."""
        query = id_or_prefix.strip()
        if not query:
            raise NoteLookupError("Note ID cannot be empty.")
        with self._lock:
            state = self.sync_external_files()
            if query in state:
                return query
            matches = sorted(nid for nid in state if nid.startswith(query))
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise NoteLookupError(
                    f"Ambiguous note ID '{query}': matches {', '.join(matches)}"
                )
            raise NoteLookupError(f"Note '{query}' not found.")

    def list_notes(self, visible_only: bool = False) -> list[Note]:
        """Return all notes ordered by creation time and ID."""
        with self._lock:
            state = self.sync_external_files()
            notes = [self._build_note(nid, meta) for nid, meta in state.items()]
            if visible_only:
                notes = [n for n in notes if n.visible]
            notes.sort(key=lambda n: (n.created_at, n.id))
            return notes

    def get_note(self, id_or_prefix: str) -> Note:
        """Load a single note by exact ID or unambiguous prefix."""
        with self._lock:
            note_id = self.resolve_id(id_or_prefix)
            state = self._load_raw_state()
            return self._build_note(note_id, state[note_id])

    def create_note(
        self,
        content: str = "",
        *,
        color: str | None = None,
        font_size: int | None = None,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        pinned: bool | None = None,
        visible: bool = True,
    ) -> Note:
        """Create a new ``.txt`` note and register its metadata."""
        with self._lock:
            state = self.sync_external_files()
            note_id = uuid.uuid4().hex[:8]
            while note_id in state or self.note_file_path(note_id).exists():
                note_id = uuid.uuid4().hex[:8]

            cfg = self.config
            meta = self._default_metadata(note_id, index=len(state))
            if color is not None:
                meta["color"] = normalize_color(color)
            if font_size is not None:
                meta["font_size"] = clamp_font_size(font_size)
            if x is not None:
                meta["x"] = int(x)
            if y is not None:
                meta["y"] = int(y)
            if width is not None:
                meta["width"] = max(MIN_WIDTH, int(width))
            else:
                meta["width"] = cfg.default_width
            if height is not None:
                meta["height"] = max(MIN_HEIGHT, int(height))
            else:
                meta["height"] = cfg.default_height
            if pinned is not None:
                meta["pinned"] = bool(pinned)
            meta["visible"] = bool(visible)

            _atomic_write_text(self.note_file_path(note_id), content)
            state[note_id] = meta
            self._save_raw_state(state)
            return self._build_note(note_id, meta)

    def update_content(self, id_or_prefix: str, content: str) -> Note:
        """Update the plain-text body of an existing note."""
        with self._lock:
            note_id = self.resolve_id(id_or_prefix)
            state = self._load_raw_state()
            _atomic_write_text(self.note_file_path(note_id), content)
            state[note_id]["updated_at"] = _utc_now_iso()
            self._save_raw_state(state)
            return self._build_note(note_id, state[note_id])

    def update_metadata(self, id_or_prefix: str, **fields) -> Note:
        """Update metadata fields (color, font_size, geometry, pinned, visible)."""
        with self._lock:
            note_id = self.resolve_id(id_or_prefix)
            state = self._load_raw_state()
            meta = dict(state[note_id])

            if "color" in fields and fields["color"] is not None:
                meta["color"] = normalize_color(fields["color"])
            if "font_size" in fields and fields["font_size"] is not None:
                meta["font_size"] = clamp_font_size(fields["font_size"])
            if "x" in fields and fields["x"] is not None:
                meta["x"] = int(fields["x"])
            if "y" in fields and fields["y"] is not None:
                meta["y"] = int(fields["y"])
            if "width" in fields and fields["width"] is not None:
                meta["width"] = max(MIN_WIDTH, int(fields["width"]))
            if "height" in fields and fields["height"] is not None:
                meta["height"] = max(MIN_HEIGHT, int(fields["height"]))
            if "pinned" in fields and fields["pinned"] is not None:
                meta["pinned"] = bool(fields["pinned"])
            if "visible" in fields and fields["visible"] is not None:
                meta["visible"] = bool(fields["visible"])

            meta["updated_at"] = _utc_now_iso()
            normalized = self._normalize_metadata(note_id, meta)
            state[note_id] = normalized
            self._save_raw_state(state)
            return self._build_note(note_id, normalized)

    def delete_note(self, id_or_prefix: str) -> Note:
        """Delete a note's ``.txt`` file and metadata entry."""
        with self._lock:
            note_id = self.resolve_id(id_or_prefix)
            state = self._load_raw_state()
            note = self._build_note(note_id, state[note_id])
            path = self.note_file_path(note_id)
            if path.exists():
                path.unlink()
            del state[note_id]
            self._save_raw_state(state)
            return note

    def delete_all(self) -> int:
        """Delete every note and return how many were removed."""
        with self._lock:
            state = self.sync_external_files()
            count = len(state)
            for note_id in list(state.keys()):
                path = self.note_file_path(note_id)
                if path.exists():
                    path.unlink()
            self._save_raw_state({})
            return count

    def export_txt(self, id_or_prefix: str, dest_path: Path) -> Path:
        """Export a note's UTF-8 plain text content to ``dest_path``."""
        note = self.get_note(id_or_prefix)
        target = Path(dest_path)
        _atomic_write_text(target, note.content)
        return target
