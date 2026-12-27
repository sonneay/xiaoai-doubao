#!/bin/bash
# Symbolize the addresses printed by "[crash]" lines (pc=, lr=, and the stack scan after "stack:")
# against the unstripped binary kept by build-main-bullseye.sh.
# Usage (in WSL):
#   bash wsl/symbolize.sh 0xc537e6 0xc51f21        # addresses as arguments, or
#   grep -o '0x[0-9a-f]*' crash.log | bash wsl/symbolize.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$HERE/common.sh"

BIN="$APP/build-armv7-bullseye/xiaoai_plus_speaker.unstripped"
if [ ! -f "$BIN" ]; then
    echo "missing $BIN (run build-main-bullseye.sh first; it must be the build that produced the crash)" >&2
    exit 1
fi

ADDRS="$(mktemp /tmp/lx06-addrs.XXXXXX)"
trap 'rm -f "$ADDRS"' EXIT
if [ "$#" -gt 0 ]; then
    printf '%s\n' "$@"
else
    cat
fi | tr -d '\r' | sed -E 's/^(pc|lr)=//' > "$ADDRS"

DOCKER_BUILDKIT=0 docker run --rm \
  -v "$BIN:/bin/app.bin:ro" \
  -v "$ADDRS:/w/addrs.txt:ro" \
  -v "$HERE/symbolize-inner.sh:/w/inner.sh:ro" \
  "$IMAGE" bash /w/inner.sh
