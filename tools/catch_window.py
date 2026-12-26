"""Wait for the Amlogic WorldCup flashing device, immediately identify it once.

This only runs ``update.exe identify``. It never writes, resets, or changes env.
A successful identify is persisted to state/usb.json.
"""
from __future__ import annotations

import argparse
import ctypes
import sys
import time
from ctypes import wintypes

from flashlib import STATE, append_log, now, run_update, save_state, load_state

DIGCF_PRESENT = 0x2
DIGCF_ALLCLASSES = 0x4
ERROR_NO_MORE_ITEMS = 259
TARGET_MARK = "VID_1B8E&PID_C003"

setupapi = ctypes.WinDLL("setupapi", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", GUID),
                ("DevInst", wintypes.DWORD), ("Reserved", ctypes.c_void_p)]


setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
setupapi.SetupDiGetClassDevsW.restype = wintypes.HANDLE
setupapi.SetupDiEnumDeviceInfo.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(SP_DEVINFO_DATA)]
setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [wintypes.HANDLE, ctypes.POINTER(SP_DEVINFO_DATA),
                                                  wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
setupapi.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wintypes.HANDLE]
setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL


def present_usb_ids():
    """Return instance IDs of all currently present USB devices (incl. driverless)."""
    h = setupapi.SetupDiGetClassDevsW(None, None, None, DIGCF_PRESENT | DIGCF_ALLCLASSES)
    if not h or h == wintypes.HANDLE(-1).value:
        return []
    found = []
    try:
        i = 0
        while True:
            did = SP_DEVINFO_DATA()
            did.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if not setupapi.SetupDiEnumDeviceInfo(h, i, ctypes.byref(did)):
                if ctypes.get_last_error() != ERROR_NO_MORE_ITEMS:
                    raise OSError(ctypes.get_last_error(), "SetupDiEnumDeviceInfo failed")
                break
            buf = ctypes.create_unicode_buffer(512)
            if setupapi.SetupDiGetDeviceInstanceIdW(h, ctypes.byref(did), buf, len(buf), None):
                inst = buf.value
                found.append(inst)
            i += 1
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(h)
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=float, default=120.0,
                        help="seconds to wait for the device window (3..300)")
    parser.add_argument("--poll-ms", type=float, default=15.0)
    args = parser.parse_args()
    if not 3 <= args.duration <= 900:
        parser.error("--duration must be 3..900 seconds")
    if load_state("usb.json") is not None:
        print("STOP: state/usb.json already exists; identify was already caught once. No action taken.")
        return 3

    started = time.monotonic()
    deadline = started + args.duration
    append_log("catch.log", f"\n===== {now()} catch started duration={args.duration}s =====")
    print(f"WAITING: watching for WorldCup device for {args.duration:.0f}s ...", flush=True)
    known_usb = set(present_usb_ids())
    ids = []
    ticks = 0
    last_heartbeat = started
    while time.monotonic() < deadline:
        usb_now = present_usb_ids()
        for x in sorted(set(usb_now) - known_usb):
            append_log("catch.log", f"{now()} USB_NEW: {x}")
            print(f"USB_NEW: {x}", flush=True)
        for x in sorted(known_usb - set(usb_now)):
            append_log("catch.log", f"{now()} USB_GONE: {x}")
            print(f"USB_GONE: {x}", flush=True)
        known_usb = set(usb_now)
        ids = [x for x in usb_now if TARGET_MARK in x.upper()]
        if ids:
            break
        ticks += 1
        if time.monotonic() - last_heartbeat >= 10:
            last_heartbeat = time.monotonic()
            print(f"WAITING: {time.monotonic() - started:.0f}s elapsed, still no device", flush=True)
        time.sleep(args.poll_ms / 1000.0)

    if not ids:
        msg = f"WINDOW_TIMEOUT: no WorldCup device seen during {args.duration:.0f}s ({ticks} polls)."
        append_log("catch.log", msg + "\n")
        print("STOP: " + msg + "\nNo device commands were sent. Power is unchanged.")
        return 2

    seen = time.monotonic()
    append_log("catch.log", f"{now()} device present: {ids!r} after {(seen-started)*1000:.0f}ms")
    print(f"DEVICE_SEEN: {ids[0]} after {(seen-started):.2f}s; running identify now ...", flush=True)

    attempts = []
    success = None
    attempt_deadline = time.monotonic() + 2.0
    while time.monotonic() < attempt_deadline:
        rc, out = run_update(["identify"], timeout=8, log_name="usb-identify.log")
        attempts.append({"rc": rc, "out": out})
        print(f"identify attempt {len(attempts)}: rc={rc}", flush=True)
        # Windows update.exe exits with 0xFFFFFF85 even when identify printed a
        # firmware version; judge success from the output only.
        if "This firmware version is" in out and "ERR" not in out:
            success = out
            break
        if not any(TARGET_MARK in x.upper() for x in present_usb_ids()):
            print("DEVICE_LEFT: window closed before identify succeeded.", flush=True)
            break
        time.sleep(0.03)

    if success is None:
        append_log("catch.log", f"{now()} identify failed; attempts={len(attempts)}\n")
        print("STOP: device was seen but identify did not succeed in its window.")
        print("No writes were performed. The speaker should keep booting normally; ask before retrying.")
        for i, a in enumerate(attempts):
            print(f"--- attempt {i+1} rc={a['rc']} ---\n{a['out'].strip()[:800]}")
        return 4

    # The burn-mode connection normally stays up after identify until reset.
    after = [x for x in present_usb_ids() if TARGET_MARK in x.upper()]
    version_line = next((ln.strip() for ln in success.splitlines() if "This firmware version is" in ln), "")
    state = {
        "caught_at": now(),
        "instance_ids": after or ids,
        "waited_seconds": round(seen - started, 3),
        "identify_attempts": len(attempts),
        "firmware_version_line": version_line,
        "identify_output": success,
    }
    save_state("usb.json", state)
    append_log("catch.log", f"{now()} IDENTIFY OK: {version_line} attempts={len(attempts)}\n")
    print("OK: identify succeeded; device is in USB flashing mode and still connected.")
    print("    " + version_line)
    print("NEXT: run the read-only calibration and backup. Do not reset or unplug yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
