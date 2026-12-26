"""Capture speaker diagnostics locally and print compact summaries (no secrets)."""
import re
import time
from pathlib import Path

import sshlib
from sshlib import connect, run

root = Path(__file__).resolve().parent.parent
c = connect()


def sh(cmd, timeout=60):
    return run(c, cmd, timeout)[1]


def snapshot(tag):
    out = {}
    out["dmesg"] = sh("dmesg")
    out["ps"] = sh("ps")
    out["meminfo"] = sh("cat /proc/meminfo")
    out["swaps"] = sh("cat /proc/swaps")
    out["mmstat"] = sh("cat /sys/block/zram0/mm_stat")
    (root / "logs").mkdir(parents=True, exist_ok=True)
    (root / "logs" / ("diag-" + tag + "-dmesg.txt")).write_text(out["dmesg"], encoding="utf-8")
    (root / "logs" / ("diag-" + tag + "-ps.txt")).write_text(out["ps"], encoding="utf-8")
    return out


def summarize(out):
    d = out["dmesg"]
    lines = d.splitlines()
    oom = [ln for ln in lines if "Out of memory: Kill process" in ln]
    print("dmesg_lines=%d syscall403=%d oom_kill_lines=%d" % (len(lines), d.count("syscall 403"), len(oom)))
    print("last_oom: %s" % (oom[-1].strip() if oom else None))
    m = dict(re.findall(r"(\w+):\s+(\d+)", out["meminfo"]))
    for k in ("MemTotal", "MemFree", "MemAvailable", "SwapTotal", "SwapFree", "SwapCached", "Cached"):
        if k in m:
            print("  %s=%s kB" % (k, m[k]))
    print("swaps:", " | ".join(ln.strip() for ln in out["swaps"].splitlines()))
    print("mm_stat:", out["mmstat"].strip())
    for ln in out["ps"].splitlines():
        if any(s in ln for s in ("xiaoai_plus_speaker", "/data/init.sh", "mipns-xiaomi", "mico_aivs_lab", "messagingagent", "arecord")):
            print("  ", ln)


a = snapshot("a")
print("=== snapshot A ===")
summarize(a)
time.sleep(8)
b = snapshot("b")
print("=== snapshot B after 8s ===")
summarize(b)
c.close()
