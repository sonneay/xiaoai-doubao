# 04 · 排障：这次实际踩过的坑

按出现顺序整理。症状 → 原因 → 处理。

| 症状 | 原因 | 处理 |
|---|---|---|
| 电源循环后 Windows 没有“叮”一声，设备管理器无新设备，等待脚本超时 | 充电线/未插到底/口不对（我们最早几轮就是这样） | 换能传数据的 Micro-USB 线、插到底、换后置 USB 2.0；每次只拔音箱电源 3 秒再插回，并让 `catch_window.py` 在等待 |
| 设备出现为 `WorldCup Device` 但 `update.exe` 退出 `0xC0000135`/`0xC000007B` | Khadas 目录缺 x86 `libusb0.dll` 或架构不对 | 从 libusb-win32 1.4.0.2 的 `bin/x86/libusb0_x86.dll` 复制为 `tool/libusb0.dll`；不要用 amd64 的 DLL 给 32 位 `update.exe` 加载 |
| `update.exe identify` 打印 `This firmware version is 0-7-0-16`，但脚本当失败 | Windows 版 identify 成功退出码也是 `0xFFFFFF85`（非 0） | 用输出判断成功，不要用 rc==0；脚本 `catch_window.py` 已这样处理 |
| 成功识别后设备 `bulkcmd` 突然 timeout | 之前把“成功也返回非 0”误判成失败，程序一遍遍执行 identify 把设备打呆了 | 用 `update.exe reset`（成功输出 `[update]:reset succesful`，设备消失），再重新上电抓窗口；重新抓后只调用一次 identify |
| 启动槽测试为 `boot1` 而不是 issue #8 的 `boot0` | 这台设备当前用 system1 | 不切槽、不写 env；只读确认后备份/写 `system1`。见 [01](01-flash-windows.md) |
| 第二次启动时报 `tar: write error: No space left on device` | `/tmp` 只有 58 MiB，旧运行目录 24 MB + 新包 14.8 MB + 新解压 24 MB 峰值不够 | 停守护，清 `/tmp/xiaoai-plus`、`.new`、`.part` 后冷启动；不要反复重试。后续可考虑在 zram 生效后 `mount -o remount,size=96M /tmp`（这次未改，因为冷启动够用） |
| 程序加载唤醒模型时被 `Killed`，rc=137 | 总内存仅 116 MB、0 swap，直接加载模型时 OOM | `init.sh` 用 96 MiB zram（lzo）+ swappiness=100 + drop caches；见 [03](03-deploy-openwrt.md) 的 `zram_swapon`。修复后的干净冷启动没有新 OOM |
| 唤醒命中后说 `daily usage read failed; refusing new session` | `/data/xiaoai-plus/usage` 是 0755；程序要求该目录仅 root 可访问（0700）；上游 init.sh 建目录没 chmod | `chmod 700 /data/xiaoai-plus/usage`，并在模板 init.sh 中补 `chmod 700`，使其重启后生效。无需重启立即下一次唤醒即可 |
| O2 WebSocket 握手返回 `403`，`requested resource not granted` | 豆包语音账号还没开通「端到端实时语音大模型」，或 Key 属于别的服务/项目 | 火山引擎 → 豆包语音 → 开通管理 → 端到端实时语音大模型，确认价格后开通；新建或复用正确应用下的 Key。我们开通后约 30 秒生效，`check_volc_ws.py` 从 403 变 `101 Switching Protocols` |
| 能回答但天气默认地点不对 | config 没有给模型任何位置，且 `websearch_api_key` 为空 → `enable_volc_websearch=false`，模型只能猜 | 在 `system_role` 里设置默认地区（`render_config.py` 的 `XIAOAI_LOCATION`）；并获取联网搜索 Key。设置后模型不再猜地点，未联网时明确说查不到 |
| 不知道联网搜索 Key 在哪创建 | 容易和语音 API Key 混淆 | 豆包搜索 Custom（原联网搜索/融合信息搜索）控制台：[API Key 管理](https://console.volcengine.com/search-infinity/api-key)，创建 `websearch_api_key`，类型用 `web`；填进 `.secrets/volc_websearch_key.txt`。详见 [03](03-deploy-openwrt.md#联网搜索可选) |
| 日志 `mphelper pause exceeded 1s; killed=true, reaped=true` | 程序 `PauseMphelperBounded()` 自己 `posix_spawn("/usr/bin/mphelper", "pause")`，等 1 秒后 `kill(pid, SIGKILL)`；杀的是它自己启动的临时子进程，不是 OOM 或原厂崩溃 | 通常可忽略；我们在该警告后仍正常收到“在呢”与回答。若同时 OOM 则按 OOM 处理，检查 dmesg 是否有 `Killed process` |
| `dmesg` 持续出现 `xiaoai_plus_spe… syscall 403` 和寄存器 dump | 旧 4.9 内核缺少 64 位时间系统调用（ARM 上 `clock_gettime64` 等），静态 glibc 调用后陷入内核打印；glibc 回退旧时间调用 | 我们实测聊天/播放仍正常，属内核日志噪音，不是致命错误；未进一步修（编译更旧 glibc/time32 的工具链是理论方向）。也会看到 `zram_swapon` 打 `syscall 397/398`，同样可忽略 |
| `daily usage file invalid` / 用量写失败 | 使用量文件应是 600、内容为十进制数字+换行；root 可读 | 正常自动创建；不要手工放坏内容。目录/文件权限必须 0700/0600、root 所有 |
| `ssh: subsystem request failed` / Paramiko SFTP EOF | 此 dropbear 没开 sftp-server | 用 SSH 的 `cat > /path` 上传（`tools/deploy_remote.py` 的 `upload_via_cat`），不要依赖 scp/SFTP 上传 |
| Paramiko 报 `IncompatiblePeer (no acceptable host key)` / `KeyError 'ssh-rsa'` | 固件 dropbear 只提供 ssh-rsa；Paramiko 5 默认禁用 | `tools/sshlib.py` 只为本次进程把 ssh-rsa + SHA-1 加回偏好/验证表；可选用 `XIAOAI_HOSTKEY_MD5` 固定指纹。验证后可改掉默认密码 |
| 刚重启后 SSH `Authentication timeout` | 音箱刚回到系统，CPU/内存瞬间紧张 | 等几秒重试；`reboot_and_verify.py` 会轮询重连和进程出现，不会把临时失败当最终结果 |
| 开机自启失败 | `PKG_URL` 指向已关掉的电脑临时 HTTP；或路由器 IP 变了 / 文件不在 `/www` | `curl -I <url>` 检查；用 `render_init.py` 重写 URL/SHA 并 `update_init_only.py` 上传；保持 OpenWrt `/www/xiaoai-lx06.tar.gz` |
| `check-config` 通过但 `render_config` 曾覆盖 location | `render_config.py` 每次都从模板重新生成 | 改地点用 `$env:XIAOAI_LOCATION` 后重跑；不要在生成的 config.ini 上手工改（下次会被覆盖） |

## 额外注意

- `dmesg` 里 `Out of memory: Kill process … (xiaoai_plus_spe)` 出现在 zram **生效前**
  说明当时还没 swap；检查 `/proc/swaps` 与 `init.sh` 日志是否走到 `zram swap enabled`。
- 只有 `boot1` 的实测记录；如果 `calibrate_boot.py` 读到 boot0，请在
  **写任何分区前停下**，另行按上游安全流程确认 `system0` 与 OTA 的一致性。
- 一切操作都应保留 `state/` 和原始 40 MiB 备份；不要把它们推送到公开仓库。
