"""Run one command over the pinned SSH connection and print rc/stdout/stderr."""
import sys
sys.stdout.reconfigure(errors="backslashreplace")
from sshlib import connect, run

cmd = sys.argv[1] if len(sys.argv) > 1 else "true"
c = connect()
rc, out, err = run(c, cmd, timeout=60)
print(out, end="")
if err.strip():
    print(err, file=sys.stderr, end="")
c.close()
sys.exit(rc if 0 <= rc <= 255 else 1)