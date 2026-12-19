"""Send only a presentation shortcut from the director to its controller."""

import os
import socket
import sys

key = sys.argv[1]
if key == "pause":
    key = " "
if len(key) == 1 and key in " gnodmflbhe1234swyukjz":
    with socket.socket(
        socket.AF_UNIX, socket.SOCK_STREAM if sys.platform == "darwin" else socket.SOCK_SEQPACKET
    ) as sock:
        sock.settimeout(3)
        sock.connect(os.environ["CANVAS_VIEW_SOCKET"])
        sock.sendall(("main:" + key).encode())
        if sys.platform == "darwin":
            sock.shutdown(socket.SHUT_WR)
        sock.recv(131072)
