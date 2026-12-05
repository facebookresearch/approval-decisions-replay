# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Run one reviewed producer with a guard against Python network/process I/O."""

from __future__ import annotations

import runpy
import socket
import sys
from pathlib import Path


class OfflineViolation(PermissionError):
    """A producer attempted an operation outside recorded replay."""


def offline_audit(event: str, arguments: tuple[object, ...]) -> None:
    if event == "socket.__new__":
        if arguments[1] != socket.AF_UNIX:
            raise OfflineViolation("only local Unix sockets are allowed")
        return
    if event in {"socket.bind", "socket.connect", "socket.sendto", "socket.sendmsg"}:
        sock = arguments[0]
        if not isinstance(sock, socket.socket) or sock.family != socket.AF_UNIX:
            raise OfflineViolation("only local Unix sockets are allowed")
        return
    if event.startswith("socket.") or event in {
        "subprocess.Popen",
        "os.system",
        "os.exec",
        "os.posix_spawn",
        "os.fork",
        "os.forkpty",
        "ctypes.dlopen",
        "ctypes.dlsym",
    }:
        raise OfflineViolation("network resolution or process execution is not allowed")


def main() -> None:
    script = Path(sys.argv[1]).absolute()
    sys.argv = sys.argv[1:]
    sys.path.insert(0, str(script.parent))
    sys.addaudithook(offline_audit)
    runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    main()
