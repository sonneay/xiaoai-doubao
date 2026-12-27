#!/bin/bash
# Main binary with the bullseye (glibc 2.31) toolchain: -Os + section GC so the xz squashfs image
# fits the ~9 MB left on /data.
# Output: xiaoai-plus/build-armv7-bullseye/xiaoai_plus_speaker (stripped) and
#         xiaoai_plus_speaker.unstripped (kept for wsl/symbolize.sh and the crash log).
# Usage (in WSL): bash wsl/build-main-bullseye.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$HERE/common.sh"

OLD="$APP/build-armv7/_deps"
ARGS=()
src_arg NLOHMANN_JSON "$OLD/nlohmann_json-src"
src_arg IXWEBSOCKET "$OLD/ixwebsocket-src"
src_arg SPDLOG "$OLD/spdlog-src"

echo "=== LX06 main binary build (bullseye) starting $(date) ==="
docker_run /workspace bash -lc '
    set -e
    REL="-Os -DNDEBUG -ffunction-sections -fdata-sections"
    B=/workspace/build-armv7-bullseye
    if [ ! -f "$B/CMakeCache.txt" ]; then
      SYSROOT=/opt/sysroot cmake -S /workspace -B "$B" \
        -DCMAKE_TOOLCHAIN_FILE=/workspace/armv7-linux-gnueabihf.cmake \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_FLAGS_RELEASE="$REL" -DCMAKE_CXX_FLAGS_RELEASE="$REL" \
        "$@" \
        -DSHERPA_ONNX_STATIC_ROOT=/workspace/assets/sherpa_onnx_static_bullseye
    fi
    cmake --build "$B" --target xiaoai_plus_speaker --parallel "${BUILD_JOBS}"
    if arm-linux-gnueabihf-nm "$B/xiaoai_plus_speaker" 2>/dev/null | grep -q " main$"; then
      # fresh link output: keep the unstripped copy, then strip the build output in place
      cp -f "$B/xiaoai_plus_speaker" "$B/xiaoai_plus_speaker.unstripped"
      arm-linux-gnueabihf-strip --strip-unneeded "$B/xiaoai_plus_speaker"
    else
      # Nothing was relinked, so the build output is already the stripped binary of the last run.
      echo "nothing relinked; keeping the existing unstripped copy"
    fi
    # glibc < 2.34 keeps pthreads in libpthread.a and the linker does not pull an archive member for
    # a weak reference: without -Wl,--undefined=pthread_detach every std::thread::detach() throws.
    if arm-linux-gnueabihf-nm "$B/xiaoai_plus_speaker.unstripped" 2>/dev/null | grep -qw pthread_detach; then
      echo "pthread_detach: linked"
    else
      echo "WARNING: pthread_detach is NOT linked (or no unstripped copy); std::thread::detach() would throw (see docs/04)"
    fi
    ls -la "$B/xiaoai_plus_speaker"
    arm-linux-gnueabihf-size "$B/xiaoai_plus_speaker"
    arm-linux-gnueabihf-readelf -A "$B/xiaoai_plus_speaker" | grep -E "Tag_CPU_arch|Tag_ABI_VFP_args|Tag_FP_arch"
    strings -a "$B/xiaoai_plus_speaker" | grep -m2 -E "GNU C Library|GCC: \("
' _ "${ARGS[@]}"
echo "=== main build (bullseye) finished $(date) ==="
ls -lh "$APP/build-armv7-bullseye/xiaoai_plus_speaker"
sha256sum "$APP/build-armv7-bullseye/xiaoai_plus_speaker"
echo MAIN_BULLSEYE_BUILD_OK
