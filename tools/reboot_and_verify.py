"""Reboot the speaker over SSH, wait for it to return, and verify rc.local autostart."""
import time
from pathlib import Path

from sshlib import connect, run

ROOT = Path(__file__).resolve().parent.parent


def say(s):
    print(s, flush=True)


c = connect()
say("connected; issuing sync + reboot")
try:
    run(c, "sync; (sleep 1; reboot) >/dev/null 2>&1 &", timeout=10)
except Exception as e:
    say("reboot command channel closed: %r" % (e,))
try:
    c.close()
except Exception:
    pass

t0 = time.monotonic()
c = None
while time.monotonic() - t0 < 150:
    time.sleep(2)
    try:
        c = connect()
        rc, out, err = run(c, "cat /proc/uptime", timeout=10)
        say("SSH back after %.1fs; uptime=%s" % (time.monotonic() - t0, out.strip()))
        break
    except Exception as e:
        say("waiting for SSH: %.0fs (%s)" % (time.monotonic() - t0, type(e).__name__))
        c = None
if c is None:
    say("STOP: speaker SSH did not return within 150s")
    raise SystemExit(2)

# Wait for rc.local -> /data/init.sh -> download -> zram -> xiaoai_plus_speaker.
t1 = time.monotonic()
started = False
last_state = ""
while time.monotonic() - t1 < 180:
    try:
        rc, out, _ = run(c, "pidof xiaoai_plus_speaker; echo ---; cat /proc/swaps; echo ---; tail -6 /tmp/xiaoai-plus.log 2>/dev/null", timeout=10)
        if out.split("\n", 1)[0].strip().isdigit():
            started = True
            say("runtime process appeared after %.1fs:\n%s" % (time.monotonic() - t1, out.strip()))
            break
        state = out.strip()[-200:]
        if state != last_state:
            say("waiting for autostart: %.0fs" % (time.monotonic() - t1))
            last_state = state
    except Exception as e:
        say("poll error: %r" % (e,))
    time.sleep(3)

if not started:
    say("STOP: xiaoai_plus_speaker did not autostart within 180s")
    try:
        rc, out, _ = run(c, "tail -40 /tmp/xiaoai-plus.log 2>/dev/null; ps | grep -E 'init|dropbear' | head")
        say(out)
    except Exception:
        pass
    raise SystemExit(3)

time.sleep(12)
rc, out, _ = run(c, "echo ---LOG---; tail -25 /tmp/xiaoai-plus.log; echo ---PS---; pidof xiaoai_plus_speaker; pidof mipns-xiaomi; pidof mico_aivs_lab; echo ---FREE---; free -m; echo ---SWAPS---; cat /proc/swaps; echo ---OOM---; dmesg | grep 'Out of memory: Kill process' | tail -3")
say(out)
(ROOT / "logs").mkdir(parents=True, exist_ok=True)
(ROOT / "logs" / "postboot-check.txt").write_text(out, encoding="utf-8")
say("BOOT_AUTOSTART_CHECK_DONE")
c.close()
