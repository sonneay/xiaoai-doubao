# Switch Doubao to the more sensitive keyword list and restart the app so it re-reads config.ini.
# Run through tools/lx06/put_files.py --run, after uploading templates/keywords_doubao_repeat_end.txt
# to /data/xiaoai-plus/keywords_doubao_repeat_end.txt in the same connection.
# Rollback: cd /data/xiaoai-plus && cp -p config.ini.before-kws config.ini && chmod 600 config.ini && kill $(pidof xiaoai_plus_speaker)
cd /data/xiaoai-plus || exit 1
LIST=/data/xiaoai-plus/keywords_doubao_repeat_end.txt
[ -f "$LIST" ] || { echo "missing $LIST (upload templates/keywords_doubao_repeat_end.txt first)"; exit 1; }
echo "list: $(sha256sum "$LIST" | cut -c1-64) $(wc -c < "$LIST") bytes, thresholds 0.12: $(grep -c '#0.12' "$LIST")"
echo "before: $(grep -n '^keywords_file' config.ini)"
[ -f config.ini.before-kws ] || cp -p config.ini config.ini.before-kws
sed -i 's|^keywords_file[[:space:]]*=.*|keywords_file = /data/xiaoai-plus/keywords_doubao_repeat_end.txt|' config.ini
chmod 600 config.ini
echo "after:  $(grep -n '^keywords_file' config.ini)"
sync
P="$(pidof xiaoai_plus_speaker)"; echo "restarting app (pid $P) so it re-reads the config"; kill "$P" 2>/dev/null
i=0; while [ $i -lt 20 ] && [ "$(pidof xiaoai_plus_speaker)" = "$P" ]; do sleep 1; i=$((i + 1)); done
echo "old process gone after ${i}s; waiting for the guardian to start it again (5 s) and load the models"
sleep 24
echo "new app pid: $(pidof xiaoai_plus_speaker)  arecord: $(pidof arecord)"
grep "loaded .* keyword labels\|kws keywords:\|exited with rc=" /tmp/xiaoai-plus.log | tail -3 | cut -c1-150
echo "next kws-score line should show threshold=0.120000; check with tools/lx06/device/check_doubao.sh"
df -k /data | tail -1
echo "###END"
