"""One read-only U-Boot test expression for output inspection."""
import sys

sys.stdout.reconfigure(errors="backslashreplace")
from flashlib import run_update

cmd = sys.argv[1] if len(sys.argv) > 1 else "test 1 = 1"
rc, out = run_update(["bulkcmd", "     " + cmd], timeout=60, log_name="boot-calibration.log")
print("cmd=%r rc=%r" % (cmd, rc))
print(out)
print("---ascii repr---")
print(ascii(out))
