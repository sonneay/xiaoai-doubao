"""Small SSH helper for the patched LX06 (optional pinned host key, legacy ssh-rsa).

Environment:
  XIAOAI_HOST         speaker LAN IP (required; or pass host=...)
  XIAOAI_SSH_USER     default root
  XIAOAI_SSH_PASSWORD default open-xiaoai (open-xiaoai patch default; change it!)
  XIAOAI_HOSTKEY_MD5  optional expected MD5 fingerprint, e.g. "aa:bb:..."
"""
import sys
import hashlib
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "pylib"))
import paramiko
from cryptography.hazmat.primitives import hashes as _crypto_hashes

HOST = os.environ.get("XIAOAI_HOST", "")
USER = os.environ.get("XIAOAI_SSH_USER", "root")
PASSWORD = os.environ.get("XIAOAI_SSH_PASSWORD", "open-xiaoai")
EXPECTED_MD5 = os.environ.get("XIAOAI_HOSTKEY_MD5", "")

# The patched rootfs runs an older dropbear offering only ssh-rsa.
if "ssh-rsa" not in paramiko.Transport._preferred_keys:
    paramiko.Transport._preferred_keys = tuple(paramiko.Transport._preferred_keys) + ("ssh-rsa",)
paramiko.RSAKey.HASHES["ssh-rsa"] = _crypto_hashes.SHA1
paramiko.Transport._key_info["ssh-rsa"] = paramiko.RSAKey


def connect(host=None):
    host = host or HOST
    if not host:
        raise RuntimeError("XIAOAI_HOST is not set (export XIAOAI_HOST=<speaker LAN IP>)")
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, port=22, username=USER, password=PASSWORD, timeout=15,
              banner_timeout=15, auth_timeout=15, look_for_keys=False, allow_agent=False)
    key = c.get_transport().get_remote_server_key()
    fp = key.get_fingerprint().hex(":")
    if EXPECTED_MD5 and fp != EXPECTED_MD5:
        c.close()
        raise RuntimeError("SSH host key fingerprint changed: %s" % fp)
    return c


def run(client, cmd, timeout=30):
    stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    rc = stdout.channel.recv_exit_status()
    return rc, out, err
