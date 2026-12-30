"""One running copy per user: a second launch only talks to the first one."""

from __future__ import annotations

import os
import socket
import tempfile

_DIR = os.environ.get("XDG_RUNTIME_DIR")
if not _DIR or not os.path.isdir(_DIR):
    _DIR = tempfile.gettempdir()
SOCKET_PATH = os.path.join(_DIR, f"salah-widget-{os.getuid()}.sock")


def tell_running_copy(command: str) -> bool:
    """Send ``command`` to the copy that is running; False when there is none."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        try:
            s.connect(SOCKET_PATH)
            s.sendall(command.encode())
            s.shutdown(socket.SHUT_WR)
            s.recv(1)  # returns once the other side has read the command
            return True
        except OSError:
            return False


class Listener:
    """The receiving end. ``fileno`` goes to a Qt socket notifier."""

    def __init__(self) -> None:
        try:
            os.unlink(SOCKET_PATH)  # left behind by a crash: nobody answered on it
        except OSError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(SOCKET_PATH)
        os.chmod(SOCKET_PATH, 0o600)
        self.sock.listen(4)
        self.sock.setblocking(False)

    def fileno(self) -> int:
        return self.sock.fileno()

    def read(self) -> str:
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return ""
        with conn:
            conn.settimeout(1)
            try:
                return conn.recv(32).decode(errors="ignore")
            except OSError:
                return ""

    def close(self) -> None:
        self.sock.close()
        try:
            os.unlink(SOCKET_PATH)
        except OSError:
            pass
