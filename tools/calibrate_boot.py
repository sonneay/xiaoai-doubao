"""Read-only boot_part calibration (four U-Boot test expressions, no writes)."""
import sys
import time
from flashlib import append_log, load_state, run_update, save_state, now

sys.stdout.reconfigure(errors="backslashreplace")


def main():
    if load_state("usb.json") is None:
        print("STOP: no state/usb.json (no caught flashing device)")
        return 2
    if load_state("boot-part.json") is not None:
        print("STOP: state/boot-part.json already exists; refusing to recalibrate blindly")
        return 3

    commands = ["test 1 = 1", "test 1 = 0", "test ${boot_part} = boot0", "test ${boot_part} = boot1"]
    results = []
    records = []
    for cmd in commands:
        rc, out = run_update(["bulkcmd", "     " + cmd], timeout=60, log_name="boot-calibration.log")
        low = out.lower()
        ok = rc == 0 and "bulkinreply success" in low and "failed" not in low
        bad = ("failed" in low or "fail" in low) and not ok
        print("--- %s ---\nrc=%r\n%s" % (cmd, rc, out.strip()))
        if not (ok or bad):
            print("STOP: unknown U-Boot test status for %r; not saving calibration" % cmd)
            return 4
        results.append(ok)
        records.append({"cmd": cmd, "rc": rc, "ok": ok, "out": out})

    if results[:2] != [True, False] or results[2:] not in ([True, False], [False, True]):
        print("STOP: boot_part calibration failed: results=%r" % results)
        return 5
    boot_part = "boot0" if results[2] else "boot1"
    save_state("boot-part.json", {
        "recorded_at": now(),
        "boot_part": boot_part,
        "test_results": results,
        "tests": records,
        "read_only": True,
    })
    append_log("boot-calibration.log", "\n%s CALIBRATED boot_part=%s results=%r\n" % (now(), boot_part, results))
    print("OK: read-only boot_part calibration succeeded -> boot_part=%s" % boot_part)
    if boot_part != "boot0":
        print("STOP-WARNING: active slot is not boot0; the LX06 issue only wrote system0. Do not write.")
        return 6
    print("NEXT: read system0 twice for backup, verify against stock LX06_1.94.13 image.")
    return 0


if __name__ == "__main__":
    sys.exit(main())