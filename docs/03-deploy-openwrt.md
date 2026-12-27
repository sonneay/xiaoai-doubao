# 03 · 部署到 LX06，并用 OpenWrt 托管运行包

前提：已按 [01](01-flash-windows.md) 刷好带 SSH 的 `LX06_1.94.13_patched.squashfs`，
并按 [02](02-build-lx06.md) 得到 `www/xiaoai-lx06.tar.gz`。

## 1. 把运行包放到 OpenWrt

OpenWrt 的 `uhttpd` 默认把 `/www` 作为 80 端口的站点根目录。先确认闪存空间：

```sh
ssh root@<OPENWRT_IP> "df -h /www /overlay /tmp"
```

至少需要约 15 MB 空余；不够可以挂 USB 存储或换到 NAS/其它常开主机。上传：

```powershell
scp .\www\xiaoai-lx06.tar.gz root@<OPENWRT_IP>:/www/xiaoai-lx06.tar.gz
```

本次包大小 **14,793,409 字节**，SHA-256
`d19fdb6ffe233eb65a175a1b3d3b9d3661c07f79addae6b7cb117bff4aa4dcad`。
（重建后哈希可能不同；以你 `render_init.py` 计算出的为准。）

验证路由器 HTTP：

```powershell
curl.exe -sSI http://<OPENWRT_IP>/xiaoai-lx06.tar.gz
curl.exe -fsSL -o $env:TEMP\lx06-check.tar.gz http://<OPENWRT_IP>/xiaoai-lx06.tar.gz
Get-FileHash $env:TEMP\lx06-check.tar.gz -Algorithm SHA256
```

我们实测路由器的响应是 `HTTP/1.1 200 OK`，`Content-Length: 14793409`，哈希一致。
音箱侧也用 `curl -sS <url> | sha256sum` 复核过。

## 2. 放 Key（只在本地，不提交）

在仓库根目录创建 `.secrets/`（已被 `.gitignore` 忽略）：

| 文件 | 内容 |
|---|---|
| `.secrets/volc_key.txt` | 语音 O2 Key（UUID）。在火山引擎「豆包语音 → 端到端实时语音大模型」开通并创建 |
| `.secrets/volc_websearch_key.txt` | **可选**。联网搜索 Key，见下 |

Key 是 36 位 UUID/字符串，文件只放一行、不要带空格。用不回显输入写入：

```powershell
$k = Read-Host -AsSecureString
[IO.File]::WriteAllText("$PWD\.secrets\volc_key.txt", (New-Object Net.NetworkCredential('', $k).Password).Trim())
```

**不要把 Key 发到聊天、写进命令行参数或提交到 Git。**

### 联网搜索（可选）

配置用的是 O2 的 `websearch_type=web`（**普通版**）。按[火山引擎 O2 文档](https://docs.volcengine.com/docs/doubao-voice/end-to-endreal-time-speech-large-model-api-access-document?lang=zh)，
`volc_websearch_api_key` 是“融合信息搜索 API”/“搜索 Agent 服务”的访问密钥。
普通版在 **豆包搜索 Custom 版（原名 联网搜索 / 融合信息搜索）** 开通和创建：

1. 打开 [联网搜索控制台 → API Key 管理](https://console.volcengine.com/search-infinity/api-key)；
2. 选「按量后付费」或「订阅套餐」，创建 API Key；同时确认已开通 **web 搜索**；
3. 复制到 `.secrets/volc_websearch_key.txt`。

> 它不是语音 O2 Key，不要混填。也不要用 `web_agent`/`web_global_api` 的 Key
> 顶替：前者还需要 `websearch_bot_id`（ask-echo 搜索 Agent），后者只适用于
> S2S 全双工版本；本仓库的 config 使用默认 `web`。

## 3. 生成 config.ini

```powershell
$env:XIAOAI_LOCATION = "浙江省某某市某某区"   # 可选；不设时会要求先询问城市
python tools/render_config.py
```

脚本会读 `.secrets/volc_key.txt`（必须）、`.secrets/volc_websearch_key.txt`（有就启用），
写 `.secrets/config.ini`，只打印“websearch enabled / location set”等布尔信息。

生成的配置里：

- `system_role` 会被追加“用户所在地区… / 不知道地点先问、不要猜、不知道就直说”的提示；
- 有搜索 Key 时，把 `# websearch_api_key = ...` 这一行替换成真正的
  `websearch_api_key = ...`，程序就会向 O2 发送 `enable_volc_websearch: true`；
- `websearch_type = web` 保持普通版。

## 4. 生成 init.sh

```powershell
python tools/render_init.py --url http://<OPENWRT_IP>/xiaoai-lx06.tar.gz
```

读取 `templates/init_lx06.sh`，把 `__PKG_URL__` 和由包计算的
`__PKG_SHA256__` 填好，写到 `deploy/init.sh`。模板（v4，12-27 更新）含：

- 从 HTTP 地址下载运行包到 `/tmp/xiaoai-lx06.tar.gz.part`；
- 下载后的 **SHA-256 比对**（避免完整性问题或跑到被改过的包）；
- `chmod 700 /data/xiaoai-plus/usage`（否则会话会被拒绝，见排障）；
- 程序本体从 `/data` 上的 squashfs 镜像 loop 挂载，失败时回退到 `/tmp` 里的普通二进制（见第 10 节）；
- 解压后、启动程序前：96 MiB zram（lzo）+ `swappiness=100` + drop caches；
- 原来的守护循环（程序崩溃自动重启，600 秒内 5 次退出则停止），豆包进程 `oom_score_adj=300`
  （原厂进程保持 0，内存耗尽时只牺牲豆包）。

## 5. 上传并启动

音箱的 dropbear **没有 sftp 子系统**，所以脚本用 SSH 的 `cat > 文件` 上传文本，
再做远端 `sha256sum` 校验。先设置：

```powershell
$env:XIAOAI_HOST = "<LX06_IP>"
python tools/deploy_remote.py
```

它会：

1. `mkdir -p /data/xiaoai-plus && chmod 700 /data/xiaoai-plus`；
2. 上传 `/data/init.sh`（755）和 `/data/xiaoai-plus/config.ini`（600）；
3. 校验两个文件的 SHA-256；
4. 用 `sh -c 'trap "" HUP; sh /data/init.sh ... &'` 启动守护。

启动后看 `/tmp/xiaoai-plus.log`：应能看到下载成功、zram 启用、
`app components started`。约 1–2 分钟后对音箱说“豆包豆包”测试。

只更新 `init.sh`（例如换下载 URL）时用 `python tools/update_init_only.py`；
只更新配置不用重新上传 init，用 `python tools/push_config_restart.py` 会覆盖
config.ini 并优雅 SIGTERM 当前进程，让守护脚本 5 秒后拉起新进程。

## 6. 重启自启验证

`/etc/rc.local` 自带：

```sh
[ -f "/data/init.sh" ] && sh /data/init.sh >/dev/null 2>&1 &
```

所以上传后不用再改 rootfs。运行：

```powershell
python tools/reboot_and_verify.py
```

它 SSH 发 `sync; reboot`，等 SSH 恢复，再等 `pidof xiaoai_plus_speaker`
出现，并打印最近的日志、内存和 OOM 检查结果。我们切换到 OpenWrt 后重启，
SSH 约 67 秒回来，日志出现 `downloaded and extracted runtime package`、
`zram swap enabled (96 MiB, swappiness=100)`、`app components started`。

**此时确保 `/data/init.sh` 的 `PKG_URL` 已指向 OpenWrt 而不是电脑临时 HTTP；
电脑上的临时服务可以停掉。**

## 7. 常用只读检查

```powershell
python tools/speaker_diag.py          # 8 秒内存/进程/dmesg 对比
python tools/check_ota_patch.py       # 确认 03-ota.patch 已生效
python tools/check_volc_ws.py         # 只做 O2 WebSocket 握手鉴权（不打印 Key）
```

`check_volc_ws.py` 在服务开通但未生效时返回 403 `requested resource not granted`；
正常是 `HANDSHAKE_101_SWITCHING_PROTOCOLS`。

## 8. 低内存背景

本机 `MemTotal≈118760 kB`、`/tmp` tmpfs 只有 **58 MiB**（不是 manual 里写的
120 MB；那是把整机内存当成了 tmpfs）。直接加载 KWS 模型会被 OOM 杀
（rc=137）；因此：

- `zram_swapon` 是一个仅调用 `swapon("/dev/zram0")` 的静态 C 小工具（BusyBox
  有 mkswap 但没有 swapon applet）；放进运行包后再由 init.sh 配置
  `/sys/block/zram0/disksize=100663296`、`mkswap`、启动它；
- **冷启动**解压运行包（约 24 MB 解压前 14.8 MB）在 58 MiB 内没问题；
  但如果 `/tmp` 里已有旧的 `xiaoai-plus`（24 MB），再下载+解压新副本峰值会
  超过 58 MiB，`tar` 会报 `No space left on device`，不要在这个状态反复重启
  init.sh；清掉旧目录、重新冷启动，或将来按上游建议先 zram 再 remount
  tmpfs 到更大上限。
- 启用 zram 之前的一次失败重试中，内核 OOM 曾杀掉原厂 `mipns-xiaomi` 等进程，
  procd 会自动拉起；zram 生效后的正常冷启动没有新 OOM。用
  `dmesg | grep -i -e out_of_memory -e Killed` 与 `tools/speaker_diag.py` 复核。

## 9. 安全收尾

- 在米家 App 把固件自动升级关掉（额外保险）；系统侧由 `03-ota.patch` 拦截。
- 不要把 `/data/init.sh` 的地址改成这台电脑的临时服务长期依赖；OpenWrt 需在线。
- 更换运行包后要重新运行 `render_init.py` 更新 `PKG_SHA256` 并重新上传 init。
- 如果不继续用，把 `/data/init.sh` 移除/清空后重启即可停止豆包自启；原厂系统仍在。

## 10. 运行镜像放 `/data`（init.sh v4，12-27 更新）

`templates/init_lx06.sh` 现在是 v4：程序本体不再是 `/tmp` 里的普通文件，而是
`/data/xiaoai-plus/xiaoai-plus.sqsh`（xz squashfs，约 7.0 MB），开机时 `mount -o loop,ro` 到
`/tmp/xiaoai-plus/bin`。原因、构建方法和踩过的坑见 [02 §5](02-build-lx06.md#5-12-27-更新bullseye-工具链--闪存镜像v42当前在用)。

### v4 多做了什么

- **镜像的安装与校验**：运行包根目录带 `xiaoai-plus.sqsh` 时，首次启动校验 SHA-256 后原子地拷到 `/data`，
  并写 `.sha256` 旁车文件；之后每次启动都重新校验镜像。手工放一个镜像到 `/data`（没有旁车文件）时，
  按首次信任记录其哈希。
- **省 `/tmp`**：镜像可用时，解压运行包会跳过里面的 `xiaoai_plus_speaker`（省约 19 MB tmpfs）；
  挂载成功后再删掉 `/tmp` 里的镜像副本。
- **失败回退**：镜像缺失 / 校验失败 / 挂载失败 → 照旧用 `/tmp/xiaoai-plus/xiaoai_plus_speaker`
  （即 v4 之前的行为）。
- **守护**：挂载点消失时重新挂载；程序仍以 `nice -n -10` 运行，但 `oom_score_adj = 300`
  （原厂进程保持 0），内存耗尽时只牺牲豆包，原厂语音和 Wi-Fi 不受牵连。
- `MALLOC_ARENA_MAX=2`；每分钟一行的内存时序 `/tmp/memtrace.log`（纯 shell 内建，不 fork）。

### 空间预算（先算再传）

`/data` 闪存可用约 9.4 MB，镜像约 7.0 MB，脚本要求装完后至少留 `DATA_RESERVE_KB=1536` KB 给小米自己的
日志。也就是说 **`/data` 放不下两份镜像**：更新必须“先删旧的、再原位写入”，装完后只剩约 2.4 MB，
中间不要断电。

### 更新镜像（一条 SSH 连接）

```powershell
$env:XIAOAI_HOST = "<LX06_IP>"
python tools/lx06/image_redeploy.py --image build\xiaoai-plus.sqsh --yes --selftest --measure
```

顺序：停守护和程序 → 卸载 → 删旧镜像 → 原位上传 → 校验 → 写 `.sha256` →
`sh /data/init.sh --no-download` 重启 → 检查挂载/进程/日志。上传后校验不过会把坏文件删掉，
下次正常开机自动回退到运行包里的普通二进制。`--selftest` 会跑一次 `--crash-selftest`
（故意触发 `std::terminate`：应看到 `[crash]` 行、rc=134、约 1 秒退出）；`--measure` 多测 2 分钟
（寄存器转储次数、syslog 增长、CPU、内存）。不加 `--yes` 时会先要你确认。

### 换回 `/tmp` 里的普通程序

```sh
kill $(cat /tmp/xiaoai-init.pid)          # 停守护
kill $(pidof xiaoai_plus_speaker)         # 停程序
umount /tmp/xiaoai-plus/bin
rm -f /data/xiaoai-plus/xiaoai-plus.sqsh /data/xiaoai-plus/xiaoai-plus.sqsh.sha256
```

然后重启音箱，init.sh 会从运行包解出普通二进制（路由器上的包不要带 `xiaoai-plus.sqsh`）。

### 唤醒词表和灵敏度

词表里每条唤醒词自带阈值，`config.ini` 的 `kws_threshold` 只是全局缺省值。上游词表
`keywords/keywords_doubao_repeat_end.txt` 里：4 条标准发音“豆包豆包”是 `#0.10`，4 条容错发音
（`dōu` / `bǎo` 变体）是 `#0.18`。实测离得远一点、说得轻一点时，命中的总是容错发音，
0.18 经常差一点（得分 0.12–0.19）。`templates/keywords_doubao_repeat_end.txt` 把这 4 条降到
**0.12**，其余不变。

把词表放到 `/data`（不要改 `/tmp` 里的运行目录，重启就没了），同一条连接里切换配置并重启程序：

```powershell
python tools/lx06/put_files.py --run tools\lx06\device\apply_sensitive_keywords.sh `
    templates\keywords_doubao_repeat_end.txt /data/xiaoai-plus/keywords_doubao_repeat_end.txt
```

设备脚本把 `config.ini` 的 `keywords_file` 指向新词表（原配置留作 `config.ini.before-kws`），
然后结束程序进程，守护 5 秒后重新拉起并重读配置。日志里新的 `kws-score` 行应显示
`threshold=0.120000`（`python tools/lx06/remote_run.py tools\lx06\device\check_doubao.sh`）。

代价：电视或聊天里相似的音更容易误唤醒。多了就回退：
`cd /data/xiaoai-plus && cp -p config.ini.before-kws config.ini && chmod 600 config.ini && kill $(pidof xiaoai_plus_speaker)`。
还不够灵敏时的下一个旋钮是 `s32_shift`（13 → 12，约 +6 dB）。小米的远场唤醒是针对 6 麦阵列的私有模型，
开源唤醒模型在距离上仍有差距。

## 11. 少开 SSH 连接

116 MB 内存的机器上，每次 SSH 登录都是一笔内存开销；排查时尽量把多条命令写成一个脚本、用一条连接跑完：

```powershell
python tools/lx06/remote_run.py tools\lx06\device\remote_verify.sh   # 只读：内存/zram/进程/日志/dmesg
python tools/lx06/remote_run.py tools\lx06\device\check_doubao.sh     # 只读：豆包唤醒记录、kws 得分、崩溃标记
python tools/lx06/remote_run.py tools\lx06\device\monitor_10min.sh    # 只读：逐秒采样 10 分钟（配合语音测试）
python tools/lx06/pull_files.py /data/log/messages.0.gz               # 取文件到 logs\pulled-*（含设备信息，不要公开）
```

`remote_run.py` 默认把输出里像密钥的值（`api_key=`、`token=`、`Authorization:` 等）打码；
Git Bash 下传以 `/` 开头的路径时要在命令前加 `MSYS_NO_PATHCONV=1`，否则路径会被改写成 Windows 路径。
