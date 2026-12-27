# Shared settings for the wsl/*.sh build scripts (sourced from them; do not run).
#
#   LX06_REPO             upstream checkout, default ~/lx06-xiaomi-doubao (commit 9222e911 + patches/, see apply-patch.sh)
#   LX06_TOOLCHAIN_IMAGE  bullseye toolchain image, default xiaoai-plus-toolchain:bullseye (build-image-bullseye.sh)
#   BUILD_JOBS            parallel jobs, default $(nproc)
#   HTTP_PROXY/HTTPS_PROXY/NO_PROXY  optional; when set they are passed into every container
#                             (apt, Git and CMake FetchContent need them behind a proxy)

REPO="${LX06_REPO:-$HOME/lx06-xiaomi-doubao}"
APP="$REPO/xiaoai-plus"
IMAGE="${LX06_TOOLCHAIN_IMAGE:-xiaoai-plus-toolchain:bullseye}"
BUILD_JOBS="${BUILD_JOBS:-$(nproc)}"

if [ ! -d "$APP" ]; then
    echo "upstream checkout not found: $APP (clone dudulabubu/lx06-xiaomi-doubao or set LX06_REPO)" >&2
    exit 1
fi

# docker_run <workdir inside the container> <command...>
# The upstream xiaoai-plus tree is mounted at /workspace; BUILD_JOBS and proxy variables are passed through.
docker_run() {
    local wd="$1"
    shift
    local args=(--rm --platform linux/amd64 --network host -e BUILD_JOBS="$BUILD_JOBS" -v "$APP:/workspace" -w "$wd")
    local v
    for v in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy NO_PROXY no_proxy; do
        if [ -n "${!v:-}" ]; then
            args+=(-e "$v=${!v}")
        fi
    done
    DOCKER_BUILDKIT=0 docker run "${args[@]}" "$IMAGE" "$@"
}

# src_arg <FETCHCONTENT name> <source dir, host path>
# Reuse a source tree that the bookworm build already downloaded (docs/02 sections 2-3); when it is
# missing, CMake FetchContent downloads the dependency instead, so the scripts also work from scratch.
# The directory must lie inside the mounted tree: CMake sees it under /workspace, not under $APP.
src_arg() {
    local dir="$2"
    if [ ! -d "$dir" ]; then
        echo "note: $dir not found; CMake will download $1 (the container needs network/proxy access)"
        return 0
    fi
    case "$dir" in
        "$APP"/*) ;;
        *)
            echo "source dir $dir is outside $APP and would not exist inside the container" >&2
            return 1
            ;;
    esac
    ARGS+=("-DFETCHCONTENT_SOURCE_DIR_$1=/workspace/${dir#"$APP"/}")
}
