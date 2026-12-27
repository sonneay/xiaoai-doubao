date; grep -E "^(allocstall_normal|allocstall_movable|compact_stall|compact_success|compact_fail|pgmajfault|pswpin|pswpout|oom_kill|kswapd_low_wmark_hit_quickly|kswapd_high_wmark_hit_quickly|pageoutrun) " /proc/vmstat | tr '\n' ';'; echo
vmstat 1 600 &
VMP=$!
i=0
while [ $i -lt 298 ]; do
  i=$((i + 1))
  d="$(ps | awk 'NR>1 && $4 ~ /D/ {printf "%s:%s ", $1, $5}')"
  mf=""; while read -r k v _; do [ "$k" = "MemFree:" ] && { mf=$v; break; }; done < /proc/meminfo
  su=""; while read -r a b c d2 _; do su=$d2; done < /proc/swaps
  t=""; { read -r t _ < /sys/class/thermal/thermal_zone0/temp; } 2>/dev/null
  read -r l1 _ < /proc/loadavg
  echo "S $(date +%H:%M:%S) free=$mf swap=$su T=$t load=$l1 D=[ $d ]"
  sleep 2
done
kill $VMP 2>/dev/null
date; grep -E "^(allocstall_normal|allocstall_movable|compact_stall|compact_success|compact_fail|pgmajfault|pswpin|pswpout|oom_kill|kswapd_low_wmark_hit_quickly|kswapd_high_wmark_hit_quickly|pageoutrun) " /proc/vmstat | tr '\n' ';'; echo
echo "###END"
