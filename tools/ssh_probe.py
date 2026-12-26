"""Read-only SSH probe of the freshly patched speaker.

Set XIAOAI_HOST=<speaker LAN IP>; optional XIAOAI_HOSTKEY_MD5 pins the host key.
"""
import sys
import os
import hashlib
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "pylib"))
sys.stdout.reconfigure(errors="backslashreplace")
import paramiko

from flashlib import append_log, now, save_state

# Paramiko 5 dropped plain ssh-rsa from its default host-key list; the patched
# LX06 dropbear only offers ssh-rsa. Allow just that legacy host-key algorithm
# for this local LAN connection.
if "ssh-rsa" not in paramiko.Transport._preferred_keys:
    paramiko.Transport._preferred_keys = tuple(paramiko.Transport._preferred_keys) + ("ssh-rsa",)
# Paramiko 5 also dropped SHA-1 ssh-rsa from the verify map / key info map.
# Re-enable only for this one local, freshly patched dropbear banner.
from cryptography.hazmat.primitives import hashes as _crypto_hashes
paramiko.RSAKey.HASHES["ssh-rsa"] = _crypto_hashes.SHA1
paramiko.Transport._key_info["ssh-rsa"] = paramiko.RSAKey

HOST = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("XIAOAI_HOST", "")
if not HOST:
    raise SystemExit("usage: set XIAOAI_HOST or pass <speaker-ip>")
USER = os.environ.get("XIAOAI_SSH_USER", "root")
PASSWORD = os.environ.get("XIAOAI_SSH_PASSWORD", "open-xiaoai")
EXPECTED_MD5 = os.environ.get("XIAOAI_HOSTKEY_MD5", "")

COMMANDS = [
    "id",
    "uname -a",
    "head -20 /proc/cpuinfo",
    "cat /usr/share/mico/version 2>&1",
    "cat /proc/cmdline",
    "cat /proc/mtd",
    "df -h",
    "ls -ld /data /data/xiaoai-plus /data/init.sh 2>&1",
    "ps | grep -E 'dropbear|mipns|mico|ota|xiaoai' | grep -v grep",
    "cat /proc/mounts | grep -E ' / | /data '",
]

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
t0 = time.time()
try:
    client.connect(HOST, port=22, username=USER, password=PASSWORD, timeout=15,
                   banner_timeout=15, auth_timeout=15, look_for_keys=False, allow_agent=False)
except Exception as e:
    print("SSH_CONNECT_FAILED:", type(e).__name__, e)
    append_log("ssh-probe.log", "%s SSH connect to %s failed: %r\n" % (now(), HOST, e))
    raise SystemExit(2)

transport = client.get_transport()
key = transport.get_remote_server_key()
fingerprint = key.get_fingerprint().hex(":")
if EXPECTED_MD5 and fingerprint != EXPECTED_MD5:
    client.close()
    raise SystemExit("host key fingerprint changed: %s" % fingerprint)
print("SSH CONNECTED to %s in %.2fs; host key=%s fingerprint(md5)=%s" %
      (HOST, time.time() - t0, key.get_name(), fingerprint))
append_log("ssh-probe.log", "\n===== %s SSH probe %s key=%s md5=%s =====\n" %
           (now(), HOST, key.get_name(), fingerprint))

results = {}
for cmd in COMMANDS:
    try:
        stdin, stdout, stderr = client.exec_command(cmd, timeout=20)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        rc = stdout.channel.recv_exit_status()
    except Exception as e:
        out, err, rc = "", repr(e), -1
    print("\n$ %s\n[rc=%s]\n%s%s" % (cmd, rc, out.rstrip(), ("\n[stderr] " + err.rstrip()) if err.strip() else ""))
    append_log("ssh-probe.log", "$ %s\n[rc=%s]\n%s%s\n" % (cmd, rc, out, ("[stderr]\n" + err) if err else ""))
    results[cmd] = {"rc": rc, "out": out, "err": err}

client.close()
save_state("ssh.json", {
    "at": now(),
    "host": HOST,
    "user": USER,
    "host_key_type": key.get_name(),
    "host_key_md5": fingerprint,
    "commands": {k: v["rc"] for k, v in results.items()},
})
print("\nSSH read-only probe finished.")
