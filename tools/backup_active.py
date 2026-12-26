"""Read-only double backup of the ACTIVE system partition, then verify it is stock 1.94.13.

Follows the upstream runbook's safety verdicts: two reads, equal SHA-256,
prefix equals the official LX06_1.94.13.squashfs. Never writes the device.
"""
import sys
from flashlib import (BACKUP, IMAGES, STATE, load_state, now, run_update, save_state,
                      sha256_file)

sys.stdout.reconfigure(errors="backslashreplace")

SIZE = 0x02800000
STOCK_SHA = "317a54909f12b63f22128965bf9005c06435d15f61c4202bb88c4524bf1e2ef4"
STOCK_SIZE = 37500699
SYSTEM = {"boot0": "system0", "boot1": "system1"}


def main():
    if load_state("usb.json") is None:
        print("STOP: no caught USB device state")
        return 2
    bp = load_state("boot-part.json")
    if bp is None or bp.get("boot_part") not in SYSTEM:
        print("STOP: no validated boot_part")
        return 2
    if load_state("backup.json") is not None:
        print("STOP: state/backup.json already exists; not overwriting an existing backup record")
        return 3

    active = bp["boot_part"]
    system = SYSTEM[active]
    print("Active slot: %s -> backing up %s (read-only), %d bytes" % (active, system, SIZE))

    stock = IMAGES / "LX06_1.94.13.squashfs"
    if sha256_file(stock) != STOCK_SHA:
        print("STOP: local stock image hash mismatch")
        return 4

    BACKUP.mkdir(parents=True, exist_ok=True)
    files = [BACKUP / ("%s.%d.bin" % (system, i)) for i in (1, 2)]
    for f in files:
        if f.exists():
            print("STOP: output already exists: %s" % f.name)
            return 4

    digests = []
    for i, dest in enumerate(files, 1):
        print("Reading %s, pass %d ..." % (system, i), flush=True)
        rc, out = run_update(["mread", "store", system, "normal", hex(SIZE), str(dest)],
                             timeout=300, log_name="backup.log")
        tail = "\n".join(out.strip().splitlines()[-6:])
        print("rc=%r\n%s" % (rc, tail))
        low = out.lower()
        if not (rc == 0 and "err" not in low and "fail" not in low and "timeout" not in low):
            print("STOP: mread did not report clean success; not continuing")
            return 5
        if not dest.is_file():
            print("STOP: backup file was not created")
            return 5
        actual = dest.stat().st_size
        if actual != SIZE:
            print("STOP: backup length %d != expected %d" % (actual, SIZE))
            return 5
        h = sha256_file(dest)
        digests.append(h)
        print("pass %d sha256=%s" % (i, h), flush=True)

    if digests[0] != digests[1]:
        print("STOP: two reads of %s differ; no writes; investigate before continuing" % system)
        return 6

    prefix_hash = sha256_file(files[0], limit=STOCK_SIZE)
    print("Read1 prefix[0:%d] sha256=%s" % (STOCK_SIZE, prefix_hash))
    if prefix_hash != STOCK_SHA:
        print("STOP: %s content does NOT match official stock LX06 1.94.13; do not write" % system)
        print("STOP: active=%s, two-read digest=%s" % (active, digests[0]))
        return 7

    # Also confirm pass 2 has the same stock prefix (redundant after full hash equality).
    save_state("backup.json", {
        "recorded_at": now(),
        "active_boot": active,
        "system_partition": system,
        "range_bytes": SIZE,
        "range_hex": hex(SIZE),
        "read1_sha256": digests[0],
        "read2_sha256": digests[1],
        "two_reads_identical": True,
        "stock_prefix_sha256": prefix_hash,
        "stock_image": "LX06_1.94.13.squashfs",
        "stock_image_sha256": STOCK_SHA,
        "stock_prefix_matches": True,
        "files": [f.name for f in files],
        "read_only": True,
    })
    print("OK: %s backed up twice identically; first %d bytes match official LX06 1.94.13." %
          (system, STOCK_SIZE))
    print("Files: %s" % ", ".join(f.name for f in files))
    return 0


if __name__ == "__main__":
    sys.exit(main())