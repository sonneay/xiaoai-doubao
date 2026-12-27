#!/usr/bin/env python3
"""Push files to the speaker over ONE SSH connection and verify each one by SHA-256.

The patched firmware's dropbear has no SFTP subsystem, so the bytes go through a shell channel
("cat > path" on the stdin of an exec channel). A device-side script can run in the same connection
afterwards, for example to restart the app once config.ini has changed.

Usage:
  python tools/lx06/put_files.py [--mode 600] [--run <device-script>] <local> <remote> [<local> <remote> ...]

Only names, sizes and hashes are printed, and the device script's output is shown with credential-looking
values masked. config.ini contains keys: deploy it with care and never paste it into a chat log.
"""
import argparse
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sshlib  # noqa: E402
from remote_run import redact  # noqa: E402


def drain(chan):
    out = b""
    while True:
        try:
            data = chan.recv(65536)
        except Exception as e:
            out += b"\n[recv stopped: %s]" % type(e).__name__.encode()
            break
        if not data:
            break
        out += data
    return out.decode("utf-8", "replace").strip()


def run(client, cmd, timeout, stdin_bytes=None):
    chan = client.get_transport().open_session(timeout=timeout)
    chan.settimeout(timeout)
    chan.set_combine_stderr(True)
    chan.exec_command(cmd)
    if stdin_bytes is not None:
        view = memoryview(stdin_bytes)
        while view:
            sent = chan.send(view[:32768])
            view = view[sent:]
        chan.shutdown_write()
    out = drain(chan)
    rc = chan.recv_exit_status()
    return rc, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", metavar="local remote", help="pairs of local path and remote path")
    ap.add_argument("--mode", default="600", help="chmod applied to every uploaded file (default 600)")
    ap.add_argument("--run", metavar="DEVICE_SCRIPT", help="device-side script to run in the same connection")
    ap.add_argument("--timeout", type=int, default=600, help="read timeout per step (default 600)")
    args = ap.parse_args()

    if len(args.files) % 2 or not args.files:
        ap.error("files must be given as <local> <remote> pairs")
    pairs = [(Path(args.files[i]), args.files[i + 1]) for i in range(0, len(args.files), 2)]
    for local, _ in pairs:
        if not local.is_file():
            ap.error("local file not found: %s" % local)
    for _, remote in pairs:
        if not remote.startswith("/") or any(c in remote for c in "'\"`$ ;&|<>()*?"):
            ap.error("remote path must be absolute and contain no shell characters: %r" % remote)

    client = sshlib.connect()
    try:
        for local, remote in pairs:
            data = local.read_bytes()
            t0 = time.time()
            rc, out = run(client, "umask 077 && cat > '%s' && sync && chmod %s '%s' && echo PUT_OK"
                           % (remote, args.mode, remote), args.timeout, stdin_bytes=data)
            if rc != 0 or "PUT_OK" not in out:
                sys.exit("ABORT: upload of %s failed rc=%s: %s" % (remote, rc, out))
            rc, out = run(client, "sha256sum '%s' | cut -c1-64" % remote, args.timeout)
            want = hashlib.sha256(data).hexdigest()
            if rc != 0 or out.strip() != want:
                sys.exit("ABORT: sha256 of %s does not match after upload (want %s, got %r)" % (remote, want, out))
            print("put %s -> %s (%d bytes, mode %s, sha256 ok) in %.1fs"
                  % (local.name, remote, len(data), args.mode, time.time() - t0), flush=True)

        if args.run:
            script = Path(args.run).read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
            rc, out = run(client, script, args.timeout)
            sys.stdout.write(redact(out) + "\n")
            print("[rc=%d]" % rc)
            return rc
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
