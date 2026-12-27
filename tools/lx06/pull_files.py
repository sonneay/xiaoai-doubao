#!/usr/bin/env python3
"""Pull files from the speaker over ONE SSH connection (binary-safe, read-only on the device).

Usage:
  python tools/lx06/pull_files.py /data/log/messages.0.gz [/path/inside/tar.gz ...]
Files land in logs/pulled-<YYYYMMDD-HHMM>/ with "/" replaced by "__" (logs/ is git-ignored).
Never point it at token/key files (/data/TOKEN, /data/xiaoai-plus/config.ini, usage/, ...): pulled
files keep whatever secrets the device has, so treat logs/pulled-* as private.
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sshlib  # noqa: E402

if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
    sys.exit(__doc__)

root = Path(__file__).resolve().parent.parent.parent
out = root / "logs" / ("pulled-" + datetime.now().strftime("%Y%m%d-%H%M"))
out.mkdir(parents=True, exist_ok=True)
client = sshlib.connect()
try:
    failed = 0
    for remote in sys.argv[1:]:
        if not remote.startswith("/") or any(c.isspace() for c in remote):
            print("SKIP %r: absolute path without whitespace expected" % remote)
            failed += 1
            continue
        stdin, stdout, stderr = client.exec_command("cat " + remote, timeout=180)
        data = stdout.read()
        rc = stdout.channel.recv_exit_status()
        if rc != 0:
            print("FAIL %s rc=%d %s" % (remote, rc, stderr.read().decode("utf-8", "replace").strip()))
            failed += 1
            continue
        target = out / remote.strip("/").replace("/", "__")
        target.write_bytes(data)
        print("ok   %s -> %s (%d bytes)" % (remote, target, len(data)))
finally:
    client.close()
raise SystemExit(1 if failed else 0)
