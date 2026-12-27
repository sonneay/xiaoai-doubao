#!/bin/bash
# Runs inside the toolchain container (called by symbolize.sh):
#   /bin/app.bin = unstripped ARMv7 binary, /w/addrs.txt = one address per line.
T=arm-linux-gnueabihf
while read -r a; do
    [ -n "$a" ] || continue
    case "$a" in
        0x*|0X*) ;;
        *) a="0x$a" ;;
    esac
    echo "-- $a"
    # -a prints the resolved address too (inlining can move it); drop addr2line's banner line.
    $T-addr2line -e /bin/app.bin -f -i -C -a "$a" | tail -n +2
done < /w/addrs.txt
