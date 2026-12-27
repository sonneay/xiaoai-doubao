#!/bin/bash
# List weak-undefined references among the objects that are really linked into xiaoai_plus_speaker and
# that the final binary does not define. Every name printed is a call the linker turned into a NOP:
# that is how pthread_detach went missing on the bullseye toolchain (docs/04). What is left should be
# only optional glibc/gcc hooks (_ITM_*, __gcov_*, _nl_current_LC_*_used, __pthread_cleanup_upto, ...).
# Usage (in WSL): bash wsl/audit-weak-refs.sh     (needs a configured build-armv7-bullseye tree)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$HERE/common.sh"

if [ ! -f "$APP/build-armv7-bullseye/CMakeFiles/xiaoai_plus_speaker.dir/link.txt" ]; then
    echo "no configured build tree: $APP/build-armv7-bullseye (run build-main-bullseye.sh first)" >&2
    exit 1
fi
DOCKER_BUILDKIT=0 docker run --rm \
  -v "$APP:/workspace" \
  -v "$HERE/audit-weak-refs-inner.sh:/w/inner.sh:ro" \
  "$IMAGE" bash /w/inner.sh
