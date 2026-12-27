#!/bin/sh
# LX06 XiaoAI + Doubao auto-boot & guardian script (/data/init.sh)
#
# 由于老款小爱音箱 Pro (LX06) 的 /data 闪存可用空间仅约 9 MB，放不下完整程序与 ONNX 模型，
# 本脚本在开机时从你的 HTTP/内网地址下载运行包到 /tmp（RAM 空间 ~120 MB）中解压并守护运行。
# /data 中仅需存放本脚本（~10 KB）与 config.ini（~1.5 KB）。
#
# v4（低内存改动）：程序本体不再常驻 /tmp，而是做成 xz 压缩的 squashfs 镜像放在
# /data/xiaoai-plus/xiaoai-plus.sqsh，开机时 loop 挂载到 /tmp/xiaoai-plus/bin。
# 这样程序代码页属于“可随时丢弃的文件页”，内核缺内存时直接丢掉、要用时再从闪存读回，
# 不必再压进 zram（之前 15.7 MB 代码常驻 zram，占 8–10 MB 实际内存）。
# 模型等小文件仍从运行包解压到 /tmp；镜像缺失或挂载失败时自动回退到 /tmp 里的普通程序文件。
#
# 使用方法：
#   1. 用 tools/render_init.py 生成 deploy/init.sh（填入下载地址，并自动写入运行包 SHA-256）；
#   2. 上传到音箱 /data/init.sh 并 chmod +x /data/init.sh；
#   3. 准备好 /data/xiaoai-plus/config.ini（chmod 600）；
#   4. 在线热更新二进制后可执行：/data/init.sh --no-download（跳过下载，直接用 /tmp/xiaoai-plus 重启）。
#   5. 运行包里可以带 xiaoai-plus.sqsh（程序镜像）；首次启动会自动拷到 /data 并记录 SHA-256。

PKG_URL="__PKG_URL__"
PKG_SHA256="__PKG_SHA256__"
RUNTIME_DIR="/tmp/xiaoai-plus"
CONFIG_DIR="/data/xiaoai-plus"
CONFIG_FILE="${CONFIG_DIR}/config.ini"
LOG_FILE="/tmp/xiaoai-plus.log"
LOCK_FILE="/tmp/xiaoai-init.pid"
SQSH_NAME="xiaoai-plus.sqsh"
SQSH_FILE="${CONFIG_DIR}/${SQSH_NAME}"
SQSH_SHA_FILE="${SQSH_FILE}.sha256"
APP_DIR="${RUNTIME_DIR}/bin"
# Keep this much free on /data after installing the image (Xiaomi's own logs live there too;
# the image is ~7.0 MB and /data has ~9.4 MB free, so the reserve cannot be larger).
DATA_RESERVE_KB=1536
NO_DOWNLOAD=0
[ "$1" = "--no-download" ] && NO_DOWNLOAD=1

# Prevent duplicate guardian instances
if [ -f "$LOCK_FILE" ]; then
    OLD_PID="$(cat "$LOCK_FILE" 2>/dev/null)"
    if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
        exit 0
    fi
fi
echo $$ > "$LOCK_FILE"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [init.sh] $1" >> "$LOG_FILE"
}

trim_log() {
    if [ -f "$LOG_FILE" ]; then
        SIZE="$(wc -c < "$LOG_FILE" 2>/dev/null || echo 0)"
        if [ "$SIZE" -gt 524288 ]; then
            tail -c 131072 "$LOG_FILE" > "${LOG_FILE}.tmp" 2>/dev/null && mv "${LOG_FILE}.tmp" "$LOG_FILE"
        fi
    fi
}

if [ ! -f "$CONFIG_FILE" ]; then
    log "missing $CONFIG_FILE, exiting"
    exit 1
fi

chmod 700 "$CONFIG_DIR" 2>/dev/null || true
chmod 600 "$CONFIG_FILE" 2>/dev/null || true
mkdir -p "${CONFIG_DIR}/usage" 2>/dev/null || true
chmod 700 "${CONFIG_DIR}/usage" 2>/dev/null || true

log "boot script started, waiting for mipns-xiaomi and network..."

# Wait for native mipns-xiaomi & audio subsystem to settle
i=0
while [ $i -lt 30 ]; do
    if pidof mipns-xiaomi >/dev/null 2>&1; then
        break
    fi
    sleep 2
    i=$((i + 1))
done
[ "$NO_DOWNLOAD" -eq 0 ] && sleep 5

# Is the runtime image on /data usable? (present and matching its recorded SHA-256)
image_ok() {
    [ -f "$SQSH_FILE" ] || return 1
    want="$(cat "$SQSH_SHA_FILE" 2>/dev/null)"
    [ -n "$want" ] || return 1
    [ "$(sha256sum "$SQSH_FILE" 2>/dev/null | awk '{print $1}')" = "$want" ]
}

# Trust-on-first-use for an image placed on /data by hand (no SHA file yet).
if [ -f "$SQSH_FILE" ] && [ ! -f "$SQSH_SHA_FILE" ]; then
    sha256sum "$SQSH_FILE" 2>/dev/null | awk '{print $1}' > "$SQSH_SHA_FILE"
    log "recorded sha256 of ${SQSH_FILE}"
fi

# Download runtime package into /tmp with retries (skipped on live hot-restart)
DOWNLOADED=0
FRESH=0
APP_MOUNTED=0
if [ "$NO_DOWNLOAD" -eq 1 ] && { [ -x "${APP_DIR}/xiaoai_plus_speaker" ] || [ -x "${RUNTIME_DIR}/xiaoai_plus_speaker" ]; }; then
    DOWNLOADED=1
    log "using existing runtime package in $RUNTIME_DIR (--no-download)"
else
    TMP_TGZ="/tmp/xiaoai-lx06.tar.gz.part"
    ATTEMPT=0
    while [ $ATTEMPT -lt 60 ]; do
        ATTEMPT=$((ATTEMPT + 1))
        rm -f "$TMP_TGZ"
        if curl -fsSL --connect-timeout 10 --max-time 60 "$PKG_URL" -o "$TMP_TGZ" 2>>"$LOG_FILE"; then
            GOT_SHA256="$(sha256sum "$TMP_TGZ" 2>/dev/null | awk '{print $1}')"
            if [ "$GOT_SHA256" != "$PKG_SHA256" ]; then
                log "runtime package sha256 mismatch on attempt $ATTEMPT (got $GOT_SHA256); retrying..."
                rm -f "$TMP_TGZ"
                sleep 5
                continue
            fi
            rm -rf "${RUNTIME_DIR}.new"
            mkdir -p "${RUNTIME_DIR}.new"
            # When a verified image is already on /data, the plain binary in the package is not needed:
            # skip it to save ~19 MB of tmpfs at boot.
            if image_ok; then
                echo "xiaoai_plus_speaker" > /tmp/.xiaoai-exclude
                tar -X /tmp/.xiaoai-exclude -xzf "$TMP_TGZ" -C "${RUNTIME_DIR}.new" 2>>"$LOG_FILE"
            else
                tar -xzf "$TMP_TGZ" -C "${RUNTIME_DIR}.new" 2>>"$LOG_FILE"
            fi
            if [ -d "${RUNTIME_DIR}.new/assets" ] || [ -f "${RUNTIME_DIR}.new/${SQSH_NAME}" ] || [ -x "${RUNTIME_DIR}.new/xiaoai_plus_speaker" ]; then
                DOWNLOADED=1
                FRESH=1
                log "downloaded and extracted runtime package on attempt $ATTEMPT"
                break
            else
                log "tar extract failed on attempt $ATTEMPT, retrying..."
                rm -rf "${RUNTIME_DIR}.new"
            fi
        else
            log "download failed on attempt $ATTEMPT, retrying in 5s..."
        fi
        sleep 5
    done
fi

if [ "$DOWNLOADED" -ne 1 ]; then
    log "failed to download runtime package after $ATTEMPT attempts, giving up"
    exit 1
fi

# A package may ship the runtime image; install it to /data once (atomically, verified).
install_image() {
    src="${RUNTIME_DIR}.new/${SQSH_NAME}"
    [ -f "$src" ] || return 0
    want="$(sha256sum "$src" 2>/dev/null | awk '{print $1}')"
    [ -n "$want" ] || return 1
    if [ -f "$SQSH_FILE" ] && [ "$(cat "$SQSH_SHA_FILE" 2>/dev/null)" = "$want" ]; then
        log "runtime image on /data already up to date"
        return 0
    fi
    size_kb=$(( $(wc -c < "$src") / 1024 ))
    free_kb="$(df -k "$CONFIG_DIR" 2>/dev/null | awk 'NR==2{print $4}')"
    if [ -z "$free_kb" ] || [ "$((free_kb - size_kb))" -lt "$DATA_RESERVE_KB" ]; then
        log "not enough free space on /data for the runtime image (${size_kb}KB, free ${free_kb}KB); keeping the tmpfs binary"
        return 1
    fi
    cp "$src" "${SQSH_FILE}.new" || return 1
    sync
    if [ "$(sha256sum "${SQSH_FILE}.new" 2>/dev/null | awk '{print $1}')" != "$want" ]; then
        log "runtime image copy did not verify; discarding"
        rm -f "${SQSH_FILE}.new"
        return 1
    fi
    mv -f "${SQSH_FILE}.new" "$SQSH_FILE"
    echo "$want" > "$SQSH_SHA_FILE"
    sync
    log "installed runtime image ${SQSH_FILE} (${size_kb}KB)"
}

# Swap old runtime dir for the new one (only right after a download; a --no-download restart reuses it).
if [ "$FRESH" -eq 1 ]; then
    install_image
    rm -rf "$RUNTIME_DIR"
    mv "${RUNTIME_DIR}.new" "$RUNTIME_DIR"
    rm -f /tmp/.xiaoai-exclude
fi

# Low-RAM LX06 (about 116 MB RAM): enable compressed zram swap before loading ONNX models.
if [ -x "${RUNTIME_DIR}/zram_swapon" ] && [ -e /sys/block/zram0/disksize ]; then
    if ! grep -q '/dev/zram0' /proc/swaps 2>/dev/null; then
        echo 1 > /sys/block/zram0/reset 2>/dev/null || true
        echo 100663296 > /sys/block/zram0/disksize 2>/dev/null || true
        /sbin/mkswap /dev/zram0 >/dev/null 2>&1 || true
        "${RUNTIME_DIR}/zram_swapon" /dev/zram0 >> "$LOG_FILE" 2>&1 || true
        echo 100 > /proc/sys/vm/swappiness 2>/dev/null || true
    fi
    if grep -q '/dev/zram0' /proc/swaps 2>/dev/null; then
        log "zram swap enabled (96 MiB, swappiness=$(cat /proc/sys/vm/swappiness))"
    else
        log "warning: zram swap is not active; low memory may kill the runtime"
    fi
fi
# Drop page cache once to make room for the wake-word models.
sync
echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true

# Low-RAM tuning: keep glibc from creating one malloc arena per thread.
export MALLOC_ARENA_MAX=2

# Mount the runtime image from flash. Success sets APP_BIN to the mounted binary and drops the
# tmpfs copies of the program (plain binary and image) so they stop costing RAM. Any failure keeps
# APP_BIN on the plain binary in /tmp, i.e. exactly the pre-v4 behaviour.
APP_BIN="${RUNTIME_DIR}/xiaoai_plus_speaker"
if image_ok && grep -q " $APP_DIR " /proc/mounts && [ -x "${APP_DIR}/xiaoai_plus_speaker" ]; then
    APP_BIN="${APP_DIR}/xiaoai_plus_speaker"
    APP_MOUNTED=1
    log "runtime already mounted at $APP_DIR"
elif image_ok; then
    mkdir -p "$APP_DIR"
    if mount -o loop,ro "$SQSH_FILE" "$APP_DIR" 2>>"$LOG_FILE" && [ -x "${APP_DIR}/xiaoai_plus_speaker" ]; then
        APP_BIN="${APP_DIR}/xiaoai_plus_speaker"
        APP_MOUNTED=1
        log "runtime mounted from $SQSH_FILE (code pages are file-backed; no zram cost)"
        rm -f "${RUNTIME_DIR}/xiaoai_plus_speaker" "${RUNTIME_DIR}/${SQSH_NAME}"
    else
        umount "$APP_DIR" 2>/dev/null
        log "loop mount of $SQSH_FILE failed; using the tmpfs binary"
    fi
fi
if [ "$APP_MOUNTED" -eq 0 ] && [ ! -x "$APP_BIN" ] && [ -f "/tmp/xiaoai-lx06.tar.gz.part" ]; then
    # The plain binary was skipped at extraction because the image looked good; get it back.
    tar -xzf "/tmp/xiaoai-lx06.tar.gz.part" -C "$RUNTIME_DIR" xiaoai_plus_speaker 2>>"$LOG_FILE"
fi
rm -f "/tmp/xiaoai-lx06.tar.gz.part"
if [ ! -x "$APP_BIN" ]; then
    log "no usable xiaoai_plus_speaker binary (mounted=${APP_MOUNTED}); giving up"
    exit 1
fi
log "using binary $APP_BIN"

# Memory time series for offline diagnosis: one line per minute in /tmp/memtrace.log (cleared by
# reboot). Shell builtins only, so the sampler itself never forks or allocates.
# NOTE: /tmp is lost on reboot/crash - if the device goes down, the trace of the incident is gone.
pids_of() {
    # Sets PIDS; returns through a variable instead of stdout so callers need no $( ) subshell.
    PIDS=""
    for f in /proc/[0-9]*/comm; do
        read -r c < "$f" 2>/dev/null || continue
        [ "$c" = "$1" ] || continue
        p="${f#/proc/}"
        PIDS="$PIDS ${p%/comm}"
    done
}

memtrace_loop() {
    n=0
    while true; do
        read -r up _ < /proc/uptime 2>/dev/null
        ma=""
        while read -r k v _; do [ "$k" = "MemAvailable:" ] && { ma=$v; break; }; done < /proc/meminfo
        mf=""
        while read -r k v _; do [ "$k" = "MemFree:" ] && { mf=$v; break; }; done < /proc/meminfo
        su=""
        while read -r a b c d _; do su=$d; done < /proc/swaps
        zu=""
        { read -r _ _ zu _ < /sys/block/zram0/mm_stat; } 2>/dev/null
        fw=""
        { read -r _ fw _ < /sys/block/zram0/io_stat; } 2>/dev/null
        ok=""
        while read -r k v; do [ "$k" = "oom_kill" ] && { ok=$v; break; }; done < /proc/vmstat
        pids_of xiaoai_plus_spe
        xa=$PIDS
        pids_of mipns-xiaomi
        mi=$PIDS
        pids_of arecord
        ar=$PIDS
        echo "up=$up free_kB=$mf avail_kB=$ma swap_used_kB=$su zram_mem_kB=$((zu / 1024)) zram_failw=$fw oom_kill=$ok app=[$xa] mipns=[$mi] arecord=[$ar]" >> /tmp/memtrace.log
        n=$((n + 1))
        if [ "$n" -ge 1440 ]; then
            : > /tmp/memtrace.log
            n=0
        fi
        sleep 60
    done
}
memtrace_loop &

# Guardian loop: restart on unexpected exit, stop if crashing >= 5 times in 10 minutes
CRASH_COUNT=0
WINDOW_START="$(date +%s)"

while true; do
    trim_log
    log "starting xiaoai_plus_speaker (nice -10)"
    cd "$RUNTIME_DIR" || exit 1
    if [ "$APP_MOUNTED" -eq 1 ] && ! grep -q " $APP_DIR " /proc/mounts; then
        # The mount disappeared (e.g. /tmp cleaned): restore it before starting the app.
        mkdir -p "$APP_DIR"
        if mount -o loop,ro "$SQSH_FILE" "$APP_DIR" 2>>"$LOG_FILE" && [ -x "$APP_BIN" ]; then
            log "runtime image re-mounted"
        else
            log "runtime image re-mount failed; guardian stopping"
            exit 1
        fi
    fi
    # 与原厂 mipns-xiaomi 使用相同的 nice -10 调度优先级，防止 48kHz 8声道录音 overrun
    nice -n -10 "$APP_BIN" -c "$CONFIG_FILE" >> "$LOG_FILE" 2>&1 &
    APP_PID=$!
    # Doubao is the designated OOM victim: +300 outranks every native process (they stay at 0), so
    # an OOM never takes down the native voice/Wi-Fi stack. Children (arecord/aplay) inherit the
    # value and kernel 4.9 then prefers the child, which only costs a guardian restart.
    echo 300 > "/proc/$APP_PID/oom_score_adj" 2>/dev/null || true
    wait "$APP_PID"
    RC=$?
    NOW="$(date +%s)"
    log "xiaoai_plus_speaker exited with rc=$RC"

    if [ $((NOW - WINDOW_START)) -gt 600 ]; then
        WINDOW_START="$NOW"
        CRASH_COUNT=1
    else
        CRASH_COUNT=$((CRASH_COUNT + 1))
    fi

    if [ "$CRASH_COUNT" -ge 5 ]; then
        log "crashed $CRASH_COUNT times within 10 minutes; stopping guardian"
        exit 1
    fi

    sleep 5
done
