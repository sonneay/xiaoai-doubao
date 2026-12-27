date; cat /proc/uptime
F='key|token|secret|authorization|bearer|password'
P="$(pidof xiaoai_plus_speaker)"; echo "app=[$P] arecord=[$(pidof arecord)] aplay=[$(pidof aplay)] guardian=[$(cat /tmp/xiaoai-init.pid)]"
echo "=== crash markers"; grep -n -A4 "\[crash\]" /tmp/xiaoai-plus.log | cut -c1-1600 | tail -14
echo "=== init.sh (last 4)"; grep "init.sh" /tmp/xiaoai-plus.log | tail -4 | cut -c1-120
echo "=== app log tail (no bf lines), last 70"
grep -v "lx06-bf" /tmp/xiaoai-plus.log | grep -viE "$F" | tail -70 | cut -c1-190
echo "=== last bf line (KWS alive?)"; grep "lx06-bf" /tmp/xiaoai-plus.log | tail -2 | cut -c1-110
echo "=== app CPU over 2s + threads"
A=$(awk '{print $14+$15}' /proc/$P/stat 2>/dev/null); sleep 2; B=$(awk '{print $14+$15}' /proc/$P/stat 2>/dev/null); echo "app_ticks/2s=$((B-A))"
grep -E "^(State|Threads|VmRSS|VmSwap)" /proc/$P/status 2>/dev/null | tr -s '\n' ' '; echo
for t in /proc/$P/task/*; do printf "%s:%s:%s " "${t##*/}" "$(cut -d' ' -f3 $t/stat)" "$(cat $t/wchan 2>/dev/null)"; done; echo
echo "=== memory"; grep -E "^(MemFree|MemAvailable|SwapFree)" /proc/meminfo | tr -s ' \n' ' '; echo
echo "###END"
