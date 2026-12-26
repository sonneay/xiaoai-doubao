"""Fallback catcher: continuously run the read-only ``update.exe identify``.

The official Windows guidance is to hammer identify during the ~1s power-on
window. This only sends identify; it never writes, resets, or changes env.
"""
from __future__ import annotations

import argparse
import sys
import time

from flashlib import append_log, load_state, now, run_update, save_state
from catch_window import present_usb_ids


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=float, default=180.0)
    args = parser.parse_args()
    if not 3 <= args.duration <= 900:
        parser.error("--duration must be 3..900 seconds")
    if load_state("usb.json") is not None:
        print("STOP: state/usb.json already exists; identify was already caught once.")
        return 3

    started = time.monotonic()
    deadline = started + args.duration
    attempts = 0
    last_report = started
    append_log("identify-hammer.log", f"\n===== {now()} hammer started duration={args.duration}s =====")
    print(f"WAITING: repeatedly calling read-only identify for {args.duration:.0f}s ...", flush=True)
    known_usb = set(present_usb_ids())
    while time.monotonic() < deadline:
        usb_now = set(present_usb_ids())
        for x in sorted(usb_now - known_usb):
            append_log("catch.log", f"{now()} USB_NEW: {x}")
            print(f"USB_NEW: {x}", flush=True)
        for x in sorted(known_usb - usb_now):
            append_log("catch.log", f"{now()} USB_GONE: {x}")
            print(f"USB_GONE: {x}", flush=True)
        known_usb = usb_now
        rc, out = run_update(["identify"], timeout=8, log_name="identify-hammer.log")
        attempts += 1
        # Windows update.exe exits with 0xFFFFFF85 even when identify printed a
        # firmware version; judge success from the output only.
        if "This firmware version is" in out and "ERR" not in out:
            version_line = next((ln.strip() for ln in out.splitlines()
                                 if "This firmware version is" in ln), "")
            save_state("usb.json", {
                "caught_at": now(),
                "waited_seconds": round(time.monotonic() - started, 3),
                "identify_attempts": attempts,
                "firmware_version_line": version_line,
                "identify_output": out,
                "method": "identify-hammer",
            })
            print(f"OK: identify succeeded after {attempts} attempts ({time.monotonic()-started:.1f}s).")
            print("    " + version_line)
            print("NEXT: read-only calibration and backup. Do not reset or unplug yet.")
            return 0
        if time.monotonic() - last_report >= 10:
            last_report = time.monotonic()
            print(f"WAITING: {last_report-started:.0f}s elapsed, identify attempts={attempts} (no device yet)",
                  flush=True)
        time.sleep(0.02)

    print(f"STOP: WINDOW_TIMEOUT: identify hammered {attempts} times in {args.duration:.0f}s; no device answered.")
    print("No writes were performed.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
