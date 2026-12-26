"""Send only a WebSocket upgrade request to Volcano O2 to inspect auth response.

Reads the key from .secrets/volc_key.txt. Never prints the request headers/key.
"""
import base64
import os
import socket
import ssl
import sys

sys.stdout.reconfigure(errors="backslashreplace")
from pathlib import Path

root = Path(__file__).resolve().parent.parent
key = (root / ".secrets" / "volc_key.txt").read_text(encoding="utf-8-sig").strip()
host = "openspeech.bytedance.com"
path = "/api/v3/realtime/dialogue"
ws_key = base64.b64encode(os.urandom(16)).decode()
request = (
    f"GET {path} HTTP/1.1\r\n"
    f"Host: {host}\r\n"
    "Upgrade: websocket\r\n"
    "Connection: Upgrade\r\n"
    f"Sec-WebSocket-Key: {ws_key}\r\n"
    "Sec-WebSocket-Version: 13\r\n"
    f"X-Api-Key: {key}\r\n"
    "X-Api-Resource-Id: volc.speech.dialog\r\n"
    "X-Api-App-Key: PlgvMymc7f3tQnJ6\r\n"
    "\r\n"
)
ctx = ssl.create_default_context()
try:
    raw = socket.create_connection((host, 443), timeout=20)
    sock = ctx.wrap_socket(raw, server_hostname=host)
    sock.settimeout(20)
    sock.sendall(request.encode())
    data = b""
    while b"\r\n\r\n" not in data and len(data) < 65536:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    header_end = data.find(b"\r\n\r\n")
    if header_end < 0:
        print("INVALID RESPONSE (no header end):", data[:500])
        sys.exit(2)
    head = data[:header_end].decode("latin1", "replace")
    rest = data[header_end + 4:]
    lines = head.split("\r\n")
    print("STATUS:", lines[0])
    for line in lines[1:]:
        name = line.split(":", 1)[0].lower()
        if name in ("x-tt-logid", "server", "content-type", "content-length", "connection", "upgrade", "sec-websocket-accept", "date", "x-request-id"):
            print("HEADER:", line)
        elif "error" in name or "reason" in name:
            print("HEADER:", line[:500])
    # 403 responses usually have a JSON/binary error body.
    if not lines[0].startswith("HTTP/1.1 101"):
        more = rest
        try:
            while len(more) < 8192:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                more += chunk
        except TimeoutError:
            pass
        print("BODY_BYTES:", len(more))
        print("BODY:", more[:4096].decode("utf-8", "replace").replace(key, "<REDACTED>"))
    else:
        print("HANDSHAKE_101_SWITCHING_PROTOCOLS")
    sock.close()
except Exception as e:
    print("REQUEST_FAILED:", type(e).__name__, str(e))
    sys.exit(3)