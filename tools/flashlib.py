"""Shared helpers for the LX06 flashing runbook (read-only logging, state, hashing)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tool"
UPDATE = TOOL / "update.exe"
LOGS = ROOT / "logs"
STATE = ROOT / "state"
BACKUP = ROOT / "backup"
IMAGES = ROOT / "images"


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256_file(path: Path, limit: int | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        remaining = limit
        while True:
            n = 1048576 if remaining is None else min(1048576, remaining)
            if n <= 0:
                break
            block = f.read(n)
            if not block:
                break
            h.update(block)
            if remaining is not None:
                remaining -= len(block)
    return h.hexdigest()


def load_state(name: str):
    p = STATE / name
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save_state(name: str, obj):
    STATE.mkdir(parents=True, exist_ok=True)
    p = STATE / name
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def append_log(name: str, text: str):
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / name, "a", encoding="utf-8") as f:
        f.write(text)
        if not text.endswith("\n"):
            f.write("\n")


def run_update(args, *, timeout=180, log_name="update.log"):
    """Run update.exe once and return (returncode, combined output). Never retries."""
    cmd = [str(UPDATE), *[str(a) for a in args]]
    started = now()
    try:
        p = subprocess.run(cmd, cwd=str(TOOL), stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        rc = p.returncode
        try:
            out = p.stdout.decode("mbcs", errors="replace")
        except LookupError:
            out = p.stdout.decode("utf-8", errors="replace")
    except subprocess.TimeoutExpired as e:
        rc = None
        out = (e.stdout or b"").decode("utf-8", errors="replace")
        out += "\n<timeout after %s seconds>" % timeout
    with open(LOGS / log_name, "a", encoding="utf-8", errors="replace") as f:
        f.write(f"\n===== {started} rc={rc} args={args!r} =====\n{out}\n")
    return rc, out


def update_ok(rc, out):
    """Same conservative success criterion the upstream runbook uses for device commands."""
    low = out.lower()
    return rc == 0 and not any(x in low for x in ("err", "fail", "timeout"))
