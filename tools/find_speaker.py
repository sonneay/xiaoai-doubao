"""Scan LAN for SSH banners (the patched LX06 should run dropbear on port 22)."""
import concurrent.futures
import re
import socket
import sys


def probe(ip):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        if s.connect_ex((ip, 22)) != 0:
            return None
        s.settimeout(1.0)
        data = s.recv(256)
        return ip, data.decode("latin1", "replace").strip()[:120]
    except Exception:
        return None
    finally:
        s.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    if len(sys.argv) < 2:
        print("usage: find_speaker.py <subnet-prefix e.g. 192.168.1.>")
        raise SystemExit(2)
    prefix = sys.argv[1]
    ips = [prefix + str(i) for i in range(1, 255)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as ex:
        for result in ex.map(probe, ips):
            if result:
                print(result[0], ascii(result[1]), flush=True)
