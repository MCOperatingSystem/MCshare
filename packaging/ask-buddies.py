"""Asks the Backup buddies service how it is and tells it to stop. For trying the packed Windows and Mac ones."""
import json
import os
import sys
import time

from PyQt6.QtNetwork import QLocalSocket

NAME = "mc-share-buddies-" + (os.environ["USERNAME"] if sys.platform == "win32" else str(os.getuid()))


def ask(cmd):
    sock = QLocalSocket()
    sock.connectToServer(NAME)
    if not sock.waitForConnected(1000):
        return None
    sock.write(json.dumps({"cmd": cmd}).encode() + b"\n")
    sock.flush()
    sock.waitForBytesWritten(2000)
    data = b""
    while not data.endswith(b"\n") and sock.waitForReadyRead(5000):
        data += bytes(sock.readAll())
    return json.loads(data or "null")


for _ in range(60):
    if reply := ask("status"):
        break
    time.sleep(1)
else:
    sys.exit("the Backup buddies service doesn't answer")
print("Backup buddies:", {k: v for k, v in reply.items() if k != "code"})
assert reply["ok"] and reply["code"]
ask("quit")
