"""Send only a presentation shortcut from the director to its controller."""

import os
import socket
import sys

key = sys.argv[1]
if key == "pause":
    key = " "
if len(key) == 1 and key in " gnodmflbhe123swyukjz":
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
        sock.settimeout(3)
        sock.connect(os.environ["CANVAS_VIEW_SOCKET"])
        sock.send(("main:" + key).encode())
        sock.recv(131072)
