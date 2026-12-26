"""Push the regenerated config.ini and gracefully restart xiaoai_plus_speaker via its guardian."""
import hashlib
import time
from deploy_remote import CONFIG_LOCAL, sha, upload_via_cat
from sshlib import connect, run


def main():
    c = connect()
    rc, out, _ = run(c, "pidof xiaoai_plus_speaker")
    old = [int(x) for x in out.split() if x.isdigit()]
    old_pid = old[0] if old else None
    print("old xiaoai_plus_speaker pid:", old_pid)

    upload_via_cat(c, CONFIG_LOCAL, "/data/xiaoai-plus/config.ini")
    run(c, "chmod 600 /data/xiaoai-plus/config.ini")
    rc, out, _ = run(c, "sha256sum /data/xiaoai-plus/config.ini")
    print(out.strip())
    if sha(CONFIG_LOCAL) not in out:
        raise SystemExit("config sha mismatch after upload")
    rc, out, _ = run(c, "stat -c '%a %s %n' /data/xiaoai-plus/config.ini")
    print(out.strip())

    if old_pid is None:
        print("STOP: xiaoai_plus_speaker is not running; not sending kill")
        c.close()
        return 2
    rc, out, _ = run(c, "kill %d" % old_pid)
    print("sent SIGTERM to", old_pid, "rc", rc)
    new_pid = None
    for attempt in range(1, 41):
        time.sleep(1)
        rc, out, err = run(c, "pidof xiaoai_plus_speaker")
        pids = [int(x) for x in out.split() if x.isdigit()]
        if pids and pids[0] != old_pid:
            new_pid = pids[0]
            print("new xiaoai_plus_speaker pid:", new_pid, "after", attempt, "s")
            break
    if new_pid is None:
        print("STOP: guardian did not restart xiaoai_plus_speaker within 40s")
        c.close()
        return 3
    time.sleep(3)
    rc, out, _ = run(c, "tail -n 20 /tmp/xiaoai-plus.log")
    print(out)
    c.close()
    print("CONFIG_PUSHED_AND_RESTARTED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
