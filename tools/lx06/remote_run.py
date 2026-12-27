#!/usr/bin/env python3
"""Run a command, or a whole device-side script, on the speaker over ONE SSH session.

Every SSH login costs memory on the 116 MB LX06. Scripts that need several commands belong in one
shell file sent through this tool (see tools/lx06/device/), not in several connections.

Usage:
  python tools/lx06/remote_run.py tools/lx06/device/remote_verify.sh
  python tools/lx06/remote_run.py - 'date; cat /proc/uptime; pidof xiaoai_plus_speaker'

Options:
  --timeout SECONDS  read timeout, default 300 (a device under memory pressure can stall for a while)
  --no-redact        keep credential-looking values in the output; by default they are masked
Connection settings come from tools/sshlib.py: XIAOAI_HOST, XIAOAI_SSH_USER, XIAOAI_SSH_PASSWORD,
XIAOAI_HOSTKEY_MD5. The exit status is the remote command's; the last line is "[rc=N] elapsed Xs".
"""
import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sshlib  # noqa: E402

REDACT = re.compile(
    r"(?i)((?:api[_-]?key|access[_-]?key|app[_-]?key|secret|token|password|passwd|authorization)\w*"
    r"\s*[\"']?\s*[=:]\s*[\"']?(?:bearer\s+)?)[^\s\"',&]+")


def redact(text):
    return REDACT.sub(r"\1<redacted>", text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="device-side shell script, or '-' for an inline command")
    ap.add_argument("command", nargs="?", help="inline command, when source is '-'")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--no-redact", action="store_true")
    args = ap.parse_args()

    if args.source == "-":
        if args.command is None:
            ap.error("an inline command is required after '-'")
        cmd = args.command
    else:
        data = Path(args.source).read_bytes()
        if b"\r" in data:
            data = data.replace(b"\r\n", b"\n")  # edited on Windows; the device shell chokes on CR
        cmd = data.decode("utf-8")

    t0 = time.time()
    client = sshlib.connect()
    try:
        print("connected in %.1fs" % (time.time() - t0), flush=True)
        chan = client.get_transport().open_session(timeout=args.timeout)
        chan.settimeout(args.timeout)
        chan.set_combine_stderr(True)
        chan.exec_command(cmd)
        while True:
            try:
                data = chan.recv(65536)
            except Exception as e:  # the device stalled: keep what was received so far
                print("\n[recv stopped after %.1fs: %s]" % (time.time() - t0, type(e).__name__), flush=True)
                return 124
            if not data:
                break
            text = data.decode("utf-8", "replace")
            if not args.no_redact:
                text = redact(text)
            sys.stdout.write(text)
            sys.stdout.flush()
        rc = chan.recv_exit_status()
        print("\n[rc=%d] elapsed %.1fs" % (rc, time.time() - t0))
        return rc
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
