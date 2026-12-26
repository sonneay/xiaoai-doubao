"""Single guarded write of the patched image to the ACTIVE system partition.

Gate order mirrors the upstream runbook:
  re-calibrate boot_part == recorded active slot
  verify immutable backup manifest + local image hash
  write active system partition ONCE
  read back exactly image length, compare SHA-256, only then reset
No env changes; no other partition is written.
"""
import sys
import time
from pathlib import Path

from flashlib import (BACKUP, IMAGES, load_state, now, run_update, save_state,
                      sha256_file)
from catch_window import present_usb_ids

sys.stdout.reconfigure(errors="backslashreplace")

PATCH = IMAGES / "LX06_1.94.13_patched.squashfs"
PATCH_SIZE = 38453248
PATCH_SHA = "3fbcfcd8a2130f5421d0bc3a3b22cb5a3de59b5d3678a3a14b23541aa9474225"
STOCK_SHA = "317a54909f12b63f22128965bf9005c06435d15f61c4202bb88c4524bf1e2ef4"
STOCK_SIZE = 37500699
MAX_IMAGE = 0x02800000
SYSTEM = {"boot0": "system0", "boot1": "system1"}
CONFIRMATION = "我确认刷写，接受变砖风险"


def test_results():
    cmds = ["test 1 = 1", "test 1 = 0", "test ${boot_part} = boot0", "test ${boot_part} = boot1"]
    results = []
    for cmd in cmds:
        rc, out = run_update(["bulkcmd", "     " + cmd], timeout=60, log_name="flash.log")
        low = out.lower()
        ok = rc == 0 and "bulkinreply success" in low and "failed" not in low
        bad = ("failed" in low or "fail" in low) and not ok
        if not (ok or bad):
            raise RuntimeError("unknown U-Boot test status for %r (rc=%r)" % (cmd, rc))
        results.append(ok)
    if results[:2] != [True, False] or results[2:] not in ([True, False], [False, True]):
        raise RuntimeError("boot_part calibration failed: %r" % results)
    return "boot0" if results[2] else "boot1"


def worldcup_present():
    return any("VID_1B8E&PID_C003" in x.upper() for x in present_usb_ids())


def main():
    # ---- preconditions -------------------------------------------------
    usb = load_state("usb.json")
    bp = load_state("boot-part.json")
    bk = load_state("backup.json")
    if not usb or not bp or not bk:
        print("STOP: missing usb/boot-part/backup state; nothing written")
        return 2
    if not worldcup_present():
        print("STOP: WorldCup device is not present; nothing written")
        return 2
    recorded = bp["boot_part"]
    if recorded not in SYSTEM:
        print("STOP: invalid recorded boot_part")
        return 2
    system = SYSTEM[recorded]
    print("Recorded active slot: %s -> target %s" % (recorded, system))

    if sha256_file(PATCH) != PATCH_SHA or PATCH.stat().st_size != PATCH_SIZE:
        print("STOP: patched image hash/size mismatch; nothing written")
        return 3
    if not (0 < PATCH_SIZE < MAX_IMAGE):
        print("STOP: patched image length out of range; nothing written")
        return 3
    if PATCH.read_bytes()[:4] != b"hsqs":
        print("STOP: patched image magic mismatch; nothing written")
        return 3

    if bk.get("active_boot") != recorded or bk.get("system_partition") != system:
        print("STOP: backup record is for a different slot; nothing written")
        return 3
    for name in bk["files"]:
        f = BACKUP / name
        if not f.is_file():
            print("STOP: backup file missing: %s; nothing written" % name)
            return 3
    if sha256_file(BACKUP / bk["files"][0]) != bk["read1_sha256"] or \
       sha256_file(BACKUP / bk["files"][1]) != bk["read2_sha256"]:
        print("STOP: backup file no longer matches its recorded SHA-256; nothing written")
        return 3
    if bk["read1_sha256"] != bk["read2_sha256"]:
        print("STOP: recorded backups differ; nothing written")
        return 3
    if sha256_file(BACKUP / bk["files"][0], limit=STOCK_SIZE) != STOCK_SHA:
        print("STOP: backup no longer matches stock rootfs; nothing written")
        return 3
    print("Preconditions OK: image hash/size/magic, backup manifest, backup hashes.")

    # ---- re-calibrate active slot immediately before writing ----------
    try:
        active_now = test_results()
    except Exception as e:
        print("STOP: re-calibration failed (%s); nothing written" % e)
        return 4
    print("Re-calibrated active slot now: %s" % active_now)
    if active_now != recorded or active_now != "boot1":
        print("STOP: active slot changed or unexpected; nothing written")
        return 4

    print("\nWRITING %s once: %s (%d bytes, sha256 %s)" %
          (system, PATCH.name, PATCH_SIZE, PATCH_SHA), flush=True)
    save_state("write-plan.json", {
        "prepared_at": now(),
        "confirmation_recorded": CONFIRMATION,
        "target_boot": recorded,
        "target_partition": system,
        "image": PATCH.name,
        "image_size": PATCH_SIZE,
        "image_sha256": PATCH_SHA,
        "stock_backup_sha256": bk["read1_sha256"],
        "active_slot_recalibrated": active_now,
        "writes_device": True,
    })

    started = time.monotonic()
    rc, out = run_update(["partition", system, str(PATCH)], timeout=300, log_name="flash.log")
    print("partition command returned rc=%r after %.1fs" % (rc, time.monotonic() - started))
    print("\n".join(out.strip().splitlines()[-15:]))
    low = out.lower()
    clear_success = "mwrite success" in low and "err:" not in low and "failed" not in low
    save_state("partition-command.json", {
        "sent_at": now(),
        "target_partition": system,
        "rc": rc,
        "clear_mwrite_success": clear_success,
        "out_tail": "\n".join(out.strip().splitlines()[-25:]),
    })
    if not clear_success:
        print("STOP: partition command output is not a clear mwrite success.")
        print("Do NOT retry; device was not reset. Readback is still needed for diagnosis.")
        return 5

    # ---- read back exact image length and compare ---------------------
    readback = BACKUP / "flash-readback.bin"
    if readback.exists():
        print("STOP: readback file already exists; not overwriting. Do not retry write.")
        return 6
    print("\nReading back %d bytes from %s ..." % (PATCH_SIZE, system), flush=True)
    rc, out = run_update(["mread", "store", system, "normal", hex(PATCH_SIZE), str(readback)],
                         timeout=300, log_name="flash.log")
    print("readback rc=%r" % (rc,))
    print("\n".join(out.strip().splitlines()[-6:]))
    low = out.lower()
    if not (rc == 0 and "err" not in low and "fail" not in low and "timeout" not in low):
        print("STOP: readback command did not report clean success; NO reset. Do not retry blindly.")
        return 6
    if not readback.is_file() or readback.stat().st_size != PATCH_SIZE:
        print("STOP: readback missing or wrong length; NO reset.")
        return 6
    rb_sha = sha256_file(readback)
    print("readback sha256=%s" % rb_sha)
    if rb_sha != PATCH_SHA:
        print("STOP: READBACK HASH MISMATCH; NO reset; do not retry write; ask for help.")
        save_state("flash-result.json", {
            "at": now(), "target_partition": system, "readback_sha256": rb_sha,
            "expected_sha256": PATCH_SHA, "hash_match": False, "reset_sent": False,
        })
        return 7
    save_state("flash-readback.json", {
        "at": now(), "target_partition": system, "readback_file": readback.name,
        "readback_size": PATCH_SIZE, "readback_sha256": rb_sha,
        "expected_sha256": PATCH_SHA, "hash_match": True,
    })
    print("Readback matches patched image SHA-256 exactly. Sending reset ...", flush=True)

    # ---- reset only now -----------------------------------------------
    rc, out = run_update(["reset"], timeout=30, log_name="flash.log")
    print("reset rc=%r; output: %s" % (rc, out.strip()))
    reset_ok = "reset succesful" in out.lower()
    gone = False
    if reset_ok:
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if not worldcup_present():
                gone = True
                break
            time.sleep(0.25)
    save_state("flash-result.json", {
        "at": now(),
        "target_boot": recorded,
        "target_partition": system,
        "image_sha256": PATCH_SHA,
        "image_size": PATCH_SIZE,
        "partition_command": "update.exe partition %s <patched image> (once)" % system,
        "mwrite_success": clear_success,
        "readback_sha256": rb_sha,
        "hash_match": True,
        "reset_command": "update.exe reset",
        "reset_output_success": reset_ok,
        "device_left_flashing_mode": gone,
    })
    if not reset_ok or not gone:
        print("WARNING: write verified but reset not confirmed (reset_ok=%s gone=%s)." % (reset_ok, gone))
        print("Do not retry write. Check speaker state before doing anything else.")
        return 8
    print("OK: system1 write verified and device reset into normal boot. Flash step complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())