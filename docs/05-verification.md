# 05 · 本次实机验证记录

日期：2026-12-26。设备由机主自行接线；所有写操作前均由机主明确确认“接受变砖风险”。
这里只记录可复核的哈希与结果，不包含备份、Key 或完整日志。

## 刷机

| 项目 | 值 |
|---|---|
| 设备/固件 | LX06，`/usr/share/mico/version` → `HARDWARE 'LX06'`, `ROM '1.94.13'` |
| 当前启动槽 | `boot_part=boot1`；四项测试 `[true, false, false, true]` |
| 原 `system1` 40 MiB 两次读取 SHA-256 | `dff7c1f95c2508ffcce66fa8b5138ec8de37b22c5a27ffb89c27caa8953d4d45` |
| 前 37,500,699 字节 vs 原厂 | 等于 `317a54909f12b63f22128965bf9005c06435d15f61c4202bb88c4524bf1e2ef4` |
| 写入 | 仅 `system1` 一次；命令输出含 `mwrite success`；未动其它分区/环境变量 |
| 写入后回读 38,453,248 字节 | SHA-256 `3fbcfcd8a2130f5421d0bc3a3b22cb5a3de59b5d3678a3a14b23541aa9474225`（与补丁镜像一致） |
| reset 后 | WorldCup 设备消失；重启进 `LX06`，`/` 挂载 `/dev/mtdblock5`（system1） |

`/proc/mtd` 显示：`system0=0x02800000`，`system1=0x02860000`，`data=0x013a000`. 
备份按上游安全流程只读前 `0x02800000`（40 MiB）。

## 固件 / 文件指纹（本次）

| 文件 | SHA-256 |
|---|---|
| `LX06_1.94.13_patched.squashfs` | `3fbcfcd8…4225` |
| `/bin/ota`（已带 03-ota.patch） | `fd5ae41cf5522c26d2ac295751a8023685cb608dda9e4c264f9039452eaaa38e` |
| `/bin/flash.sh`（已带 03-ota.patch） | `dfc836d7826c7deb11bb3df58a83e6886bdcea6b7f99b94e1c3649b5f7bfb655` |
| `/etc/init.d/wireless`（已带 03-ota.patch） | `f9c81321ab3a26da6a615aac430d2c9eaebbaec7616757ab1c157f4b27a0e104` |
| `xiaoai_plus_speaker`（构建于提交 9222e911） | `d3d431c252ac5423cf843c41b21e8092e2898ef4d7c2900b25097e192fc8af4e` |
| `zram_swapon` | `9ce7c605b3b390b60137603eceb47619d72ffff0641a79ea18a835252dfd5d68` |
| `xiaoai-lx06.tar.gz` | `d19fdb6ffe233eb65a175a1b3d3b9d3661c07f79addae6b7cb117bff4aa4dcad`（14,793,409 bytes） |

`03-ota.patch` 的三处拦截在运行的 rootfs 中逐行核对到：`/bin/ota` 的
`download_upgrade()`/`upgrade()` 均 `return 1`，`/bin/flash.sh` 的
`upgrade_param_check()` 返回失败，`/etc/init.d/wireless` 的升级下载函数
`echo "download_fail"; exit 3`。

## 运行与交互

- 运行环境：`MemTotal=118760 kB`（约 116 MiB），`/tmp` tmpfs 58.0 MiB，无 swap。
- 给 `/data/init.sh` 加 zram 后：`/dev/zram0` 96 MiB（lzo），`swappiness=100`，
  `free` 可见 Swap 约 95 MiB；`dmesg` 无新 OOM。冷启动自动流程成功。
- 配置：`python tools/render_config.py` / `... --check-config` 返回
  `config valid`；启用 `websearch_api_key`（type=web）后系统提示词包含机主
  指定的默认地区。
- 对话实测日志：唤醒词命中 → O2 WebSocket 握手 `HTTP 101` →
  `duplex session.created` → `transcription.completed` →
  `output_audio.done` → `player playback`，用量正常写入 `/data/.../usage`。
  机主确认豆包语音可正常回答，原厂“小爱同学”仍可在豆包说话时接管。
- 天气/位置：未加位置且未开 websearch 时模型会猜地点；加上
  `system_role` 地区并配置联网搜索 Key 后，机主确认天气测试“可以了”。
- OpenWrt 托管切换：`PKG_URL` 改为 `http://<OPENWRT_IP>/xiaoai-lx06.tar.gz`
  后，从电脑和音箱都校验包哈希一致；重启音箱后日志为
  `downloaded and extracted runtime package on attempt 1` →
  `zram swap enabled (96 MiB, swappiness=100)` → `app components started`。
  电脑上的临时 `http.server` 已停止，端口无监听。

> 语音对话的最终听感由机主现场确认；自动验证只覆盖了进程、日志、哈希、
> WebSocket 鉴权和内存状态。刷机前的原栈仅读过一部分；`system0` 没写过。
