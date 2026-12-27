#!/usr/bin/env python3
"""Replace the runtime image (/data/xiaoai-plus/xiaoai-plus.sqsh) when /data has no room for two copies.

Everything goes over ONE SSH connection, in this order: stop the guardian and the app, unmount the old
image, delete it, upload the new image in place, verify its SHA-256, write the .sha256 sidecar, restart
init.sh with --no-download, then check the mount, the process and the log.

Between "delete" and "upload finished" the speaker runs without Doubao. If the upload fails the
script removes the bad file and leaves init.sh .sha256 pointing at the intended image, so the next
normal boot (without --no-download) falls back to the plain binary of the runtime package.

Usage:
  python tools/lx06/image_redeploy.py --image build/xiaoai-plus.sqsh [--expect SHA256] [--yes] [--selftest] [--measure]
    --expect    require the local image to have this SHA-256 (default: whatever the file hashes to)
    --yes       no confirmation prompt
    --selftest  also run "xiaoai_plus_speaker --crash-selftest" from the mounted image (v4.1 and
                later: it prints [crash] lines and exits with 134 on purpose)
    --measure   add a 2-minute measurement: kernel register dumps, syslog growth, CPU, memory
Build the image with wsl/package-sqsh.sh. The script asks before touching the device unless --yes is given.
"""
import argparse
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sshlib  # noqa: E402

SQ = "/data/xiaoai-plus/xiaoai-plus.sqsh"
ROOT = Path(__file__).resolve().parent.parent.parent

# 1) stop guardian + app, unmount, delete the old image, record the expected hash
STEP1 = r'''
rm -f /data/xiaoai-plus/xiaoai-plus.sqsh.new; sync
echo "free on /data before: $(df -k /data | tail -1)"
[ -f @SQ@ ] && echo "old image: $(sha256sum @SQ@ | cut -c1-64) (recorded: $(cut -c1-64 @SQ@.sha256 2>/dev/null)"
kids() { for f in /proc/[0-9]*/stat; do read -r pid comm state ppid rest < "$f" 2>/dev/null || continue; [ "$ppid" = "$1" ] && echo "$pid"; done; }
GP="$(cat /tmp/xiaoai-init.pid 2>/dev/null)"; echo "guardian: $GP children: $(kids "$GP" | tr '\n' ' ')"
KIDS="$(kids "$GP")"; kill "$GP" 2>/dev/null; for p in $KIDS; do kill "$p" 2>/dev/null; done
sleep 1; for p in $(pidof xiaoai_plus_speaker); do kill "$p" 2>/dev/null; done
i=0; while [ $i -lt 8 ] && [ -n "$(pidof xiaoai_plus_speaker)" ]; do sleep 1; i=$((i + 1)); done
for p in $(pidof xiaoai_plus_speaker) $(pidof arecord) $(pidof aplay); do kill -9 "$p" 2>/dev/null; done
echo "stopped after ${i}s; leftovers: [$(ps | grep -E 'init.sh|xiaoai_plus_speaker|arecord' | grep -v grep | cut -c1-60 | tr '\n' ';')]"
umount /tmp/xiaoai-plus/bin; echo "umount rc=$? ; mounts left: $(grep -c 'xiaoai-plus/bin' /proc/mounts)"
rm -f @SQ@
echo "@WANT@" > @SQ@.sha256
sync; echo "old image removed: $(df -k /data | tail -1)"
echo STEP1_DONE
'''

# 3) verify, restart, check (+ optional selftest and measurement)
STEP3 = r'''
echo "--- verify"; ls -la @SQ@ | cut -c1-90
GOT="$(sha256sum @SQ@ | awk '{print $1}')"; df -k /data | tail -1
if [ "$GOT" != "@WANT@" ]; then rm -f @SQ@; echo "ABORT: uploaded image is invalid and has been removed; the next normal boot falls back to the package binary"; echo "###END"; exit 0; fi
echo "sha ok: yes"
cd /tmp/xiaoai-plus && (sh /data/init.sh --no-download </dev/null >/dev/null 2>&1 &)
sleep 30
P="$(pidof xiaoai_plus_speaker)"; echo "app=$P exe=$(readlink /proc/$P/exe 2>/dev/null)"; grep "xiaoai-plus/bin" /proc/mounts
grep "init.sh" /tmp/xiaoai-plus.log | tail -5 | cut -c1-150
tail -3 /tmp/xiaoai-plus.log | cut -c1-150
@SELFTEST@
@MEASURE@
echo "###END"
'''
SELFTEST = r'''
echo "--- crash selftest from the mounted image (expect [crash] lines, rc=134, no 36s core wait)"
T0=$(cut -d. -f1 /proc/uptime); /tmp/xiaoai-plus/bin/xiaoai_plus_speaker --crash-selftest 2>&1; echo "selftest rc=$? after $(( $(cut -d. -f1 /proc/uptime) - T0 ))s"
'''
MEASURE = r'''
echo "--- flood by time window (first line of each register dump)"
dumpcount() { dmesg | sed -n 's/^\[ *\([0-9]*\)\.[0-9]*@[0-9]*\].*\(syscall [0-9]*\)$/\1 \2/p' | awk -v a="$1" -v b="$2" '$1>a && $1<=b'; }
A="$(cut -d. -f1 /proc/uptime)"; sleep 60; B="$(cut -d. -f1 /proc/uptime)"
echo "dumps in the 60s window (uptime $A-$B): $(dumpcount "$A" "$B" | wc -l)"; dumpcount "$A" "$B" | awk '{print $2,$3}' | sort | uniq -c | tr '\n' ';'; echo
a=$(wc -c < /tmp/log/messages); sleep 30; b=$(wc -c < /tmp/log/messages); echo "syslog growth: $(( (b-a)/30 )) B/s over 30s"
echo "--- memory"; grep -E "^(MemFree|MemAvailable|Cached|SwapFree)" /proc/meminfo | tr -s ' \n' ' '; echo
echo "zram orig/compr/mem: $(cat /sys/block/zram0/mm_stat | cut -d' ' -f1-3)"
grep -E "^(VmRSS|VmSwap|Threads)" /proc/"$(pidof xiaoai_plus_speaker)"/status | tr -s '\n' ' '; echo
'''


def drain(chan):
    out = b""
    while True:
        try:
            data = chan.recv(65536)
        except Exception as e:
            out += b"\n[recv stopped: %s]" % type(e).__name__.encode()
            break
        if not data:
            break
        out += data
    return out.decode("utf-8", "replace")


def run(client, cmd, timeout, stdin_bytes=None):
    chan = client.get_transport().open_session(timeout=timeout)
    chan.settimeout(timeout)
    chan.set_combine_stderr(True)
    chan.exec_command(cmd)
    if stdin_bytes is not None:
        view = memoryview(stdin_bytes)
        while view:
            sent = chan.send(view[:32768])
            view = view[sent:]
        chan.shutdown_write()
    out = drain(chan)
    return chan.recv_exit_status(), out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", default=str(ROOT / "build" / "xiaoai-plus.sqsh"), help="local squashfs image")
    ap.add_argument("--expect", help="required SHA-256 of the local image")
    ap.add_argument("--yes", action="store_true", help="no confirmation prompt")
    ap.add_argument("--selftest", action="store_true", help="run the crash selftest from the mounted image")
    ap.add_argument("--measure", action="store_true", help="2-minute measurement after the restart")
    args = ap.parse_args()

    image = Path(args.image)
    if not image.is_file():
        sys.exit("ABORT: image not found: %s (build it with wsl/package-sqsh.sh)" % image)
    data = image.read_bytes()
    want = hashlib.sha256(data).hexdigest()
    if args.expect and args.expect != want:
        sys.exit("ABORT: local image is %s, expected %s" % (want, args.expect))
    print("image: %s (%d bytes) sha256=%s" % (image, len(data), want))
    print("target: %s on the speaker; the old image is deleted before the upload" % SQ)
    if not args.yes:
        if input("type 'yes' to replace the runtime image: ").strip() != "yes":
            print("cancelled")
            return 1

    fill = {"@SQ@": SQ, "@WANT@": want,
            "@SELFTEST@": SELFTEST if args.selftest else "",
            "@MEASURE@": MEASURE if args.measure else ""}
    step1, step3 = STEP1, STEP3
    for key, value in fill.items():
        step1 = step1.replace(key, value)
        step3 = step3.replace(key, value)

    client = sshlib.connect()
    try:
        t0 = time.time()
        rc, out = run(client, step1, 300)
        print(out, flush=True)
        if "STEP1_DONE" not in out:
            sys.exit("ABORT: step 1 failed (device state as printed above)")
        rc, out = run(client, "cat > %s && sync && echo PUT_OK" % SQ, 600, stdin_bytes=data)
        print("upload of %d bytes in %.1fs: %s" % (len(data), time.time() - t0, out.strip()), flush=True)
        if "PUT_OK" not in out:
            sys.exit("ABORT: upload failed; remove %s on the device before the next start" % SQ)
        rc, out = run(client, step3, 600)
        print(out, flush=True)
        if "sha ok: yes" not in out:
            return 4
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
