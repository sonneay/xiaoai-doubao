#!/bin/bash
# Pack the bullseye-built binary into an xz squashfs image for /data (loop-mounted by init.sh v4).
# No -Xbcj: the 4.9 kernel's squashfs xz decoder is not guaranteed to carry the BCJ filters.
# Usage (in WSL): bash wsl/package-sqsh.sh [binary]        (squashfs-tools must be installed in WSL)
#   LX06_OUT  output directory, default: the build/ directory of this repository
# Output: xiaoai-plus.sqsh (the image) and xiaoai_plus_speaker (the same binary, for the tarball fallback).
# The image embeds the file's mtime, so every run produces a new SHA-256; record the one you deployed.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$HERE/common.sh"

BIN="${1:-$APP/build-armv7-bullseye/xiaoai_plus_speaker}"
OUT="${LX06_OUT:-$(cd "$HERE/.." && pwd)/build}"
if [ ! -f "$BIN" ]; then
    echo "binary not found: $BIN" >&2
    exit 1
fi

STAGE="$(mktemp -d /tmp/lx06-sqsh-stage.XXXXXX)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/rootfs" "$OUT"
install -m 755 "$BIN" "$STAGE/rootfs/xiaoai_plus_speaker"
rm -f "$OUT/xiaoai-plus.sqsh"
mksquashfs "$STAGE/rootfs" "$OUT/xiaoai-plus.sqsh" -comp xz -b 131072 -noappend -all-root -no-progress
if [ "$BIN" -ef "$OUT/xiaoai_plus_speaker" ]; then
    :   # already the same file
else
    cp -f "$BIN" "$OUT/xiaoai_plus_speaker"
fi

echo "--- image ---"
ls -la "$OUT/xiaoai-plus.sqsh" "$BIN"
unsquashfs -s "$OUT/xiaoai-plus.sqsh" | grep -E "^Compression|Block size|Inode count"
echo "--- sha256 (image, binary) ---"
sha256sum "$OUT/xiaoai-plus.sqsh" "$BIN"
echo "--- content check (must equal the binary's sha256) ---"
unsquashfs -cat "$OUT/xiaoai-plus.sqsh" xiaoai_plus_speaker 2>/dev/null | sha256sum
echo PACKAGE_SQSH_OK
