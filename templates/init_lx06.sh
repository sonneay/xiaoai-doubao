#!/bin/sh
# LX06 XiaoAI + Doubao auto-boot & guardian script (/data/init.sh)
# PKG_URL and PKG_SHA256 are filled by tools/render_init.py.
#
# 由于老款小爱音箱 Pro (LX06) 的 /data 闪存可用空间仅约 9 MB，放不下完整程序与 ONNX 模型，
# 本脚本在开机时从 HTTP(S) 地址下载运行包到 /tmp（内存盘）中解压并守护运行。
# /data 中仅需存放本脚本（~6 KB）与 config.ini（~3 KB）。
# 本机实测：/tmp 上限 58 MiB、总内存约 116 MiB；下面会用 96 MiB zram swap 给 ONNX 运行时腾内存。
#
# 使用方法：
#   1. 用 tools/render_init.py 生成 deploy/init.sh（填入下载地址，并自动写入运行包 SHA-256）；
#   2. 上传到音箱 /data/init.sh 并 chmod 755 /data/init.sh；
#   3. 准备好 /data/xiaoai-plus/config.ini（chmod 600），用法见 TEMPLATES / README；
#   4. 更新运行包后建议直接重启音箱；--no-download 只适合 /tmp 中已有运行目录的临时重启。

PKG_URL="__PKG_URL__"
PKG_SHA256="__PKG_SHA256__"
RUNTIME_DIR="/tmp/xiaoai-plus"
CONFIG_DIR="/data/xiaoai-plus"
CONFIG_FILE="${CONFIG_DIR}/config.ini"
LOG_FILE="/tmp/xiaoai-plus.log"
LOCK_FILE="/tmp/xiaoai-init.pid"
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

# Download runtime package into /tmp with retries (skipped on live hot-restart)
DOWNLOADED=0
if [ "$NO_DOWNLOAD" -eq 1 ] && [ -x "${RUNTIME_DIR}/xiaoai_plus_speaker" ]; then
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
            if tar -xzf "$TMP_TGZ" -C "${RUNTIME_DIR}.new" 2>>"$LOG_FILE" && [ -x "${RUNTIME_DIR}.new/xiaoai_plus_speaker" ]; then
                rm -f "$TMP_TGZ"
                rm -rf "$RUNTIME_DIR"
                mv "${RUNTIME_DIR}.new" "$RUNTIME_DIR"
                DOWNLOADED=1
                log "downloaded and extracted runtime package on attempt $ATTEMPT"
                break
            else
                log "tar extract failed on attempt $ATTEMPT, retrying..."
                rm -rf "${RUNTIME_DIR}.new" "$TMP_TGZ"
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

# Guardian loop: restart on unexpected exit, stop if crashing >= 5 times in 10 minutes
CRASH_COUNT=0
WINDOW_START="$(date +%s)"

while true; do
    trim_log
    log "starting xiaoai_plus_speaker (nice -10)"
    cd "$RUNTIME_DIR" || exit 1
    # 与原厂 mipns-xiaomi 使用相同的 nice -10 调度优先级，防止 48kHz 8声道录音 overrun
    nice -n -10 ./xiaoai_plus_speaker -c "$CONFIG_FILE" >> "$LOG_FILE" 2>&1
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
