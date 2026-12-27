#!/bin/bash
# sherpa-onnx ARMv7 static libraries with the bullseye (glibc 2.31) toolchain.
# Source trees that the bookworm build (docs/02 section 2) already downloaded are reused when present,
# including the prebuilt onnxruntime static library (it only has to link, not be rebuilt); otherwise
# CMake FetchContent downloads them.
# Output: xiaoai-plus/assets/sherpa_onnx_static_bullseye/lib/*.a
# Usage (in WSL): bash wsl/build-sherpa-bullseye.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$HERE/common.sh"

OLD="$APP/assets/sherpa-onnx-src/build-arm-static/_deps"
ARGS=()
src_arg EIGEN "$OLD/eigen-src"
src_arg JSON "$OLD/json-src"
src_arg KALDI_DECODER "$OLD/kaldi_decoder-src"
src_arg KALDI_NATIVE_FBANK "$OLD/kaldi_native_fbank-src"
src_arg KALDIFST "$OLD/kaldifst-src"
src_arg KISSFFT "$OLD/kissfft-src"
src_arg OPENFST "$OLD/openfst-src"
src_arg SIMPLE_SENTENCEPIECE "$OLD/simple-sentencepiece-src"
src_arg ONNXRUNTIME "$OLD/onnxruntime-src"

echo "=== sherpa-onnx ARM static build (bullseye) starting $(date) ==="
# The trailing "bash -lc <script> _ <args>" form hands ARGS to the script as "$@".
docker_run /workspace/assets/sherpa-onnx-src bash -lc '
    set -e
    REL="-Os -DNDEBUG -ffunction-sections -fdata-sections"
    mkdir -p build-arm-static-bullseye && cd build-arm-static-bullseye
    SYSROOT=/opt/sysroot cmake .. \
      -DCMAKE_TOOLCHAIN_FILE=/workspace/armv7-linux-gnueabihf.cmake \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_C_FLAGS_RELEASE="$REL" -DCMAKE_CXX_FLAGS_RELEASE="$REL" \
      "$@" \
      -DCMAKE_INSTALL_PREFIX=/workspace/assets/sherpa_onnx_static_bullseye \
      -DBUILD_SHARED_LIBS=OFF \
      -DSHERPA_ONNX_ENABLE_C_API=ON \
      -DSHERPA_ONNX_ENABLE_BINARY=OFF \
      -DSHERPA_ONNX_ENABLE_TESTS=OFF \
      -DSHERPA_ONNX_ENABLE_PYTHON=OFF \
      -DSHERPA_ONNX_ENABLE_TTS=OFF \
      -DSHERPA_ONNX_ENABLE_SPEAKER_DIARIZATION=OFF \
      -DSHERPA_ONNX_ENABLE_PORTAUDIO=OFF \
      -DSHERPA_ONNX_ENABLE_WEBSOCKET=OFF
    cmake --build . --parallel "${BUILD_JOBS}"
    cmake --install .
' _ "${ARGS[@]}"
echo "=== sherpa build (bullseye) finished $(date) ==="
ls -lh "$APP/assets/sherpa_onnx_static_bullseye/lib/"*.a
echo SHERPA_BULLSEYE_BUILD_OK
