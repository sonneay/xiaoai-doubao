#!/bin/bash
# Runs inside the toolchain container (called by audit-weak-refs.sh): audit only the objects that are
# really linked (taken from the link map); weak-undefined references among them that the final binary
# does not define = calls turned into NOPs.
T=arm-linux-gnueabihf
cd /workspace/build-armv7-bullseye
LINK=$(cat CMakeFiles/xiaoai_plus_speaker.dir/link.txt)
eval $LINK -o /tmp/app2 -Wl,-Map=/tmp/app.map >/tmp/link.out 2>&1; echo "link rc=$?"
BIN=/tmp/app2
$T-nm $BIN | awk '{t=$(NF-1); if (t ~ /^[TtWwVvBbDdRr]$/) print $NF}' | sort -u > /tmp/defined.txt
# objects linked directly
tr ' ' '\n' < CMakeFiles/xiaoai_plus_speaker.dir/link.txt | grep -E '\.o$' | sort -u > /tmp/objs.txt
# archive members pulled in (map file; skip the blank line that follows the header)
awk '/^Archive member included/{f=1;b=0;next} f&&/^$/{if(b){f=0}else{b=1};next} f{print $1}' /tmp/app.map | sort -u > /tmp/members.txt
echo "--- map sample:"; grep -n -A3 "^Archive member included" /tmp/app.map | cut -c1-140 | head -6
echo "direct objects: $(wc -l < /tmp/objs.txt), archive members pulled: $(wc -l < /tmp/members.txt)"
: > /tmp/weak.txt
while read -r o; do $T-nm -o "$o" 2>/dev/null | awk '{t=$(NF-1); if (t=="w") print $NF}' >> /tmp/weak.txt; done < /tmp/objs.txt
cut -d'(' -f1 /tmp/members.txt | sort -u > /tmp/arcs.txt
while read -r a; do
  [ -f "$a" ] || continue
  # nm -A -o prints "archive:member.o:addr type name"
  $T-nm -A -o "$a" 2>/dev/null > /tmp/ar_nm.txt
  grep -F "$a(" /tmp/members.txt | while read -r m; do
    mem=${m#*(}; mem=${mem%)}
    grep -F "$a:$mem:" /tmp/ar_nm.txt | awk '{t=$(NF-1); if (t=="w") print $NF}'
  done >> /tmp/weak.txt
done < /tmp/arcs.txt
sort -u /tmp/weak.txt > /tmp/weak_s.txt
echo "weak-undefined names among linked objects: $(wc -l < /tmp/weak_s.txt)"
echo "--- weak-undefined references NOT defined in the final binary (should be glibc/gcc hooks only):"
comm -23 /tmp/weak_s.txt /tmp/defined.txt
echo "--- pthread symbols linked from libpthread.a (pthread_detach must be here):"
grep -F "libpthread.a(" /tmp/members.txt | sed -e 's/.*libpthread\.a(//' -e 's/\.o)//' | sort | tr '\n' ' '; echo
echo "--- audit done"
