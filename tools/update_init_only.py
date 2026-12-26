"""Fix the private usage-dir permissions and push only the updated init.sh."""
from deploy_remote import INIT_LOCAL, sha, upload_via_cat
from sshlib import connect, run

c = connect()
rc, out, err = run(c, "chmod 700 /data/xiaoai-plus/usage && ls -ld /data/xiaoai-plus/usage")
print(out.strip())
upload_via_cat(c, INIT_LOCAL, "/data/init.sh")
rc, out, err = run(c, "chmod 755 /data/init.sh; ls -l /data/init.sh; sha256sum /data/init.sh")
print(out.strip())
if sha(INIT_LOCAL) not in out:
    raise SystemExit("remote init.sh sha mismatch after update")
rc, out, err = run(c, "stat -c '%a %n' /data/xiaoai-plus /data/xiaoai-plus/usage /data/init.sh /data/xiaoai-plus/config.ini")
print(out.strip())
c.close()
print("INIT_AND_USAGE_PERMS_UPDATED")