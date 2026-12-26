"""Ask update.exe to reset the device out of USB flashing mode (no flash write)."""
import sys

sys.stdout.reconfigure(errors="backslashreplace")
from flashlib import run_update

rc, out = run_update(["reset"], timeout=20, log_name="boot-calibration.log")
print("reset rc=", rc)
print(out)
