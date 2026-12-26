"""Read-only verification that open-xiaoai 03-ota.patch is present in the running rootfs."""
import sys
sys.stdout.reconfigure(errors="backslashreplace")
from sshlib import connect, run

c = connect()
cmds = [
    "sha256sum /bin/ota /bin/flash.sh /etc/init.d/wireless",
    "grep -n -A3 -B2 'download upgrade failed' /bin/ota",
    "grep -n -A5 '^upgrade()' /bin/ota | head -12",
    "grep -n -A4 '^upgrade_param_check()' /bin/flash.sh | head -12",
    "grep -n -A4 'password=$3' /etc/init.d/wireless | head -12",
    "ps | grep -i ota | grep -v grep || true",
    "cat /proc/cmdline",
]
for cmd in cmds:
    rc, out, err = run(c, cmd)
    print("\n$ %s\n[rc=%s]\n%s" % (cmd, rc, out.rstrip()))
    if err.strip():
        print("[stderr]", err.strip())
c.close()