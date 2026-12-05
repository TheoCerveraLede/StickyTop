"""Unix domain socket IPC for live communication between StickyTop CLI and GUI."""

import json
import os
import socket
import threading
from collections.abc import Callable
from pathlib import Path


def get_socket_path() -> Path:
    """Return the runtime Unix socket path for the current user."""
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        return Path(runtime_dir) / "stickytop.sock"
    return Path(f"/tmp/stickytop-{os.getuid()}.sock")


def _probe_socket(sock_path: Path, timeout: float = 0.4) -> bool:
    if not sock_path.exists():
        return False
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(str(sock_path))
        return True
    except OSError:
        return False
    finally:
        client.close()


def send_command(
    payload: dict,
    sock_path: Path | None = None,
    timeout: float = 2.5,
) -> dict:
    """Send a JSON command to a running StickyTop daemon and return its parsed response."""
    target = Path(sock_path) if sock_path is not None else get_socket_path()
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(str(target))
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        client.sendall(raw)

        chunks: list[bytes] = []
        while True:
            data = client.recv(4096)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break
        line = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8")
        if not line:
            return {"ok": False, "error": "Empty response from StickyTop daemon."}
        response = json.loads(line)
        if isinstance(response, dict):
            return response
        return {"ok": False, "error": "Invalid response payload."}
    finally:
        client.close()


def is_daemon_running(sock_path: Path | None = None) -> bool:
    """Return True if a live StickyTop IPC server responds at ``sock_path``."""
    target = Path(sock_path) if sock_path is not None else get_socket_path()
    if not _probe_socket(target):
        return False
    try:
        resp = send_command({"cmd": "ping"}, sock_path=target, timeout=1.0)
        return bool(resp.get("ok"))
    except OSError:
        return False


class IPCServer:
    """Threaded Unix socket server accepting line-delimited JSON commands."""

    def __init__(
        self,
        handler: Callable[[dict], dict],
        sock_path: Path | None = None,
    ) -> None:
        self.handler = handler
        self.sock_path = Path(sock_path) if sock_path is not None else get_socket_path()
        self._sock: socket.socket | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Bind the socket (cleaning stale leftovers if inactive) and start listening."""
        self.sock_path.parent.mkdir(parents=True, exist_ok=True)
        if self.sock_path.exists():
            if _probe_socket(self.sock_path):
                raise RuntimeError(f"StickyTop IPC server already running at {self.sock_path}")
            self.sock_path.unlink()

        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(self.sock_path))
        srv.listen(16)
        srv.settimeout(0.25)
        self._sock = srv
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._serve_loop, name="stickytop-ipc", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop accepting connections and remove the socket file."""
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        try:
            if self.sock_path.exists():
                self.sock_path.unlink()
        except OSError:
            pass

    def _serve_loop(self) -> None:
        assert self._sock is not None
        while not self._stop_event.is_set():
            try:
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            self._handle_connection(conn)

    def _handle_connection(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(2.0)
            chunks: list[bytes] = []
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
            raw_line = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8").strip()
            if not raw_line:
                return
            try:
                request = json.loads(raw_line)
                if not isinstance(request, dict):
                    response = {"ok": False, "error": "Request must be a JSON object."}
                elif request.get("cmd") == "ping":
                    response = {"ok": True, "pong": True}
                else:
                    response = self.handler(request)
            except Exception as exc:  # noqa: BLE001
                response = {"ok": False, "error": str(exc)}
            encoded = (json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8")
            conn.sendall(encoded)
        except OSError:
            pass
        finally:
            conn.close()
