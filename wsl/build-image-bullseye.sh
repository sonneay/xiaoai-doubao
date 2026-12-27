#!/bin/bash
# Build the bullseye (glibc 2.31) cross toolchain image used by the other wsl/*.sh scripts.
# Usage (in WSL): bash wsl/build-image-bullseye.sh
# Pulling the base image needs the docker daemon to reach the registry (docs/02: proxy drop-in for dockerd);
# the apt steps inside the build use HTTP_PROXY/HTTPS_PROXY from your environment, when set.
set -euxo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${LX06_TOOLCHAIN_IMAGE:-xiaoai-plus-toolchain:bullseye}"
export DOCKER_BUILDKIT=0

CTX="$(mktemp -d /tmp/lx06-toolchain-bullseye.XXXXXX)"
trap 'rm -rf "$CTX"' EXIT
# The checkout may live on /mnt/c with CRLF line endings; a Dockerfile must be LF.
tr -d '\r' < "$HERE/Dockerfile.bullseye" > "$CTX/Dockerfile"
cd "$CTX"

ARGS=(--network host --platform linux/amd64)
for v in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy NO_PROXY no_proxy; do
    if [ -n "${!v:-}" ]; then
        ARGS+=("--build-arg" "$v=${!v}")
    fi
done

docker pull --platform linux/amd64 debian:bullseye-slim
docker build "${ARGS[@]}" -t "$IMAGE" .
docker run --rm --platform linux/amd64 "$IMAGE" bash -lc '
  arm-linux-gnueabihf-gcc --version | head -1
  strings /usr/arm-linux-gnueabihf/lib/libc.a | grep -m1 "GNU C Library"
  ls -la /usr/lib/arm-linux-gnueabihf/libwebrtc_audio_processing.a /opt/sysroot/usr/lib/libssl.a /opt/sysroot/usr/lib/libcrypto.a /opt/sysroot/usr/lib/libz.a
  cmake --version | head -1
'
docker image ls xiaoai-plus-toolchain
echo BUILD_IMAGE_BULLSEYE_OK
