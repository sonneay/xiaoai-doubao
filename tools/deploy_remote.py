"""Upload init.sh + config.ini to the patched LX06, verify hashes, and optionally start."""
import argparse
import hashlib
import time
from pathlib import Path

from sshlib import connect, run

ROOT = Path(__file__).resolve().parent.parent
INIT_LOCAL = ROOT / "deploy" / "init.sh"
CONFIG_LOCAL = ROOT / ".secrets" / "config.ini"


def sha(p: Path):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def upload_via_cat(client, local: Path, remote: str):
    """No SFTP subsystem on this dropbear; write file bytes through a shell channel."""
    data = local.read_bytes()
    stdin, stdout, stderr = client.exec_command("cat > '" + remote + "'", timeout=30)
    stdin.write(data)
    stdin.flush()
    stdin.channel.shutdown_write()
    rc = stdout.channel.recv_exit_status()
    if rc != 0:
        raise RuntimeError("upload to %s failed rc=%s: %s" % (remote, rc, stderr.read().decode("utf-8", "replace")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-start", action="store_true")
    args = ap.parse_args()

    c = connect()
    rc, out, _ = run(c, "mkdir -p /data/xiaoai-plus && chmod 700 /data/xiaoai-plus && chown root:root /data/xiaoai-plus")
    if rc != 0:
        raise SystemExit("failed to create /data/xiaoai-plus")
    rc, out, _ = run(c, "ps | grep xiaoai_plus_speaker | grep -v grep || true")
    if out.strip():
        print("STOP: xiaoai_plus_speaker is already running; not overwriting a live install")
        print(out)
        return 3

    upload_via_cat(c, INIT_LOCAL, "/data/init.sh")
    upload_via_cat(c, CONFIG_LOCAL, "/data/xiaoai-plus/config.ini")
    run(c, "chmod 755 /data/init.sh && chmod 600 /data/xiaoai-plus/config.ini")

    rc, out, _ = run(c, "sha256sum /data/init.sh /data/xiaoai-plus/config.ini; stat -c '%a %U:%G %s %n' /data/init.sh /data/xiaoai-plus/config.ini")
    print(out.strip())
    local = {"init": sha(INIT_LOCAL), "config": sha(CONFIG_LOCAL)}
    ok = local["init"] in out and local["config"] in out
    if not ok:
        print("STOP: remote SHA-256 mismatch after upload")
        return 4
    print("Remote hashes match local init.sh and config.ini")

    if not args.no_start:
        rc, out, err = run(c, "sh -c 'trap \"\" HUP; sh /data/init.sh </dev/null >/dev/null 2>&1 &' ; echo STARTED", timeout=15)
        print("start command rc=%s out=%s" % (rc, out.strip()))
        time.sleep(1)
        rc, out, _ = run(c, "cat /tmp/xiaoai-init.pid 2>/dev/null; echo; ps | grep -E 'init.sh|xiaoai_plus' | grep -v grep || true")
        print(out.strip())
    c.close()
    print("DEPLOY_UPLOAD_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
