"""Tests for StickyTop Unix domain socket IPC server and client."""

import shutil
import socket
import tempfile
import unittest
from pathlib import Path

from stickytop.ipc import IPCServer, is_daemon_running, send_command


class IPCTests(unittest.TestCase):
    def setUp(self) -> None:
        # Keep socket paths short to stay well under Linux AF_UNIX 108-byte limit.
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="stickytop_"))
        self.sock_path = self._tmp_dir / "p.sock"

    def tearDown(self) -> None:
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_server_roundtrip_and_ping(self) -> None:
        seen: list[dict] = []

        def handler(req: dict) -> dict:
            seen.append(req)
            if req.get("cmd") == "echo":
                return {"ok": True, "msg": req.get("msg")}
            return {"ok": False, "error": "bad cmd"}

        server = IPCServer(handler, sock_path=self.sock_path)
        server.start()
        try:
            self.assertTrue(is_daemon_running(self.sock_path))
            resp = send_command({"cmd": "echo", "msg": "hello"}, sock_path=self.sock_path)
            self.assertEqual(resp, {"ok": True, "msg": "hello"})
            self.assertEqual(seen, [{"cmd": "echo", "msg": "hello"}])
        finally:
            server.stop()

        self.assertFalse(self.sock_path.exists())
        self.assertFalse(is_daemon_running(self.sock_path))

    def test_stale_socket_is_cleaned_before_start(self) -> None:
        # Bind and close without unlinking to leave a genuine stale AF_UNIX socket.
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(str(self.sock_path))
        stale.close()
        self.assertTrue(self.sock_path.exists())
        self.assertFalse(is_daemon_running(self.sock_path))

        server = IPCServer(lambda req: {"ok": True, "echo": req}, sock_path=self.sock_path)
        server.start()
        try:
            self.assertTrue(is_daemon_running(self.sock_path))
            resp = send_command({"cmd": "test"}, sock_path=self.sock_path)
            self.assertTrue(resp["ok"])
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()
