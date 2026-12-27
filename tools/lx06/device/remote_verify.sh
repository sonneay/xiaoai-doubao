# One-session read-only health check for the LX06 (run via ssh_exec.py, see below).
#   MSYS_NO_PATHCONV=1 python .\ssh_exec.py "$(cat remote_verify.sh)" > ..\logs\verify-<time>.txt
echo "### boot"
date; cat /proc/uptime
echo "### xiaoai-plus log (this boot)"
tail -40 /tmp/xiaoai-plus.log | cut -c1-200
echo "### memtrace"
cat /tmp/memtrace.log 2>&1
echo "### watermark / memory"
echo "min_free_kbytes=$(cat /proc/sys/vm/min_free_kbytes) swappiness=$(cat /proc/sys/vm/swappiness)"
grep -E "^(MemTotal|MemFree|MemAvailable|Cached|Buffers|AnonPages|Shmem|Slab|SReclaimable|SUnreclaim|KernelStack|PageTables|SwapTotal|SwapFree|SwapCached|CmaTotal|CmaFree)" /proc/meminfo
cat /proc/swaps
echo "mm_stat: $(cat /sys/block/zram0/mm_stat)"
echo "io_stat: $(cat /sys/block/zram0/io_stat)"
grep -E "^(pswpin|pswpout|pgmajfault|oom_kill|allocstall_normal|allocstall_movable) " /proc/vmstat | tr '\n' ';'; echo
echo "### pids + oom_score_adj"
for n in xiaoai_plus_speaker arecord mipns-xiaomi mico_aivs_lab messagingagent mediaplayer; do
  for p in $(pidof $n); do echo "$n pid=$p adj=$(cat /proc/$p/oom_score_adj 2>/dev/null) score=$(cat /proc/$p/oom_score 2>/dev/null)"; done
done
echo "### init.sh related processes"
ps | grep -E "init.sh|xiaoai_plus|arecord|sleep" | grep -v grep
P="$(pidof xiaoai_plus_speaker)"
echo "### xiaoai_plus_speaker ($P) smaps by mapping: rss+swap rss swap pss name (kB, top 12)"
awk '/^[0-9a-f]+-[0-9a-f]+ /{name=$6; if(name=="")name="[anon]"} /^Rss:/{rss=$2} /^Pss:/{pss=$2} /^Swap:/{sw=$2; R[name]+=rss; S[name]+=sw; Q[name]+=pss; rss=0;sw=0;pss=0} END{for(n in R) print R[n]+S[n], R[n], S[n], Q[n], n}' /proc/$P/smaps 2>&1 | sort -n | tail -12
echo "### per-proc: rss+swap rss swap thr name pid (top 14)"
awk 'FNR==1{if(n!="")print r+0+s+0, r+0, s+0, t+0, n, p; n="";r=0;s=0;t=0;f=FILENAME;gsub(/[^0-9]/,"",f);p=f} /^Name:/{n=$2} /^VmRSS:/{r=$2} /^VmSwap:/{s=$2} /^Threads:/{t=$2} END{if(n!="")print r+0+s+0, r+0, s+0, t+0, n, p}' /proc/[0-9]*/status 2>/dev/null | sort -n | tail -14
echo "### idle cpu per process (ticks over 5s; 100 ticks = 1 core-second)"
cat /proc/[0-9]*/stat > /tmp/.zc_st1 2>/dev/null
CA="$(head -1 /proc/stat)"
sleep 5
cat /proc/[0-9]*/stat > /tmp/.zc_st2 2>/dev/null
CB="$(head -1 /proc/stat)"
awk 'FNR==1{f++} {pid=$1; p=$0; sub(/^[0-9]+ \(/,"",p); n=p; sub(/\).*/,"",n); rest=p; sub(/^[^)]*\) +/,"",rest); split(rest,F," "); c=F[12]+F[13]; if(f==1)c1[pid]=c; else{c2[pid]=c; nm[pid]=n}} END{for(k in c2) if(k in c1) print c2[k]-c1[k], k, nm[k]}' /tmp/.zc_st1 /tmp/.zc_st2 | sort -n | tail -8
rm -f /tmp/.zc_st1 /tmp/.zc_st2
echo "cpu_total A: $CA"; echo "cpu_total B: $CB"
echo "### wifi"
grep -E "wlan0" /proc/net/wireless | tail -1
iw dev wlan0 link 2>&1 | grep -E "signal|SSID|freq"
echo "### dmesg non-flood (last 25)"
D="$(dmesg)"
printf '%s\n' "$D" | grep -vE "syscall [0-9]+$|\] x[0-9]+ ?: |pc : \[|sp : |Code: |CPU: [0-9]+ PID|Hardware name|task: |PC is at|LR is at|\] *$" | tail -25 | cut -c1-200
echo "### syslog: OOM / wifi drop / app restart events"
grep -E "CTRL-EVENT-DISCONNECTED|Out of memory|Killed process|invoked oom-killer|recorder exited|exited with rc=|stop_service|start_service|Connecting|Associated with" /tmp/log/messages | tail -20 | cut -c1-200
echo "### syslog size"; ls -la /tmp/log/messages /data/log/ 2>&1 | tail -8
echo "###END"
