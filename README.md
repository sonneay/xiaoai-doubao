# xiaoai-doubao —— LX06 的 Windows 刷机与低内存豆包部署

这是一套已经在真机上走通的工具、模板和踩坑记录：在 **Windows 11** 上给老款
**小米小爱音箱 Pro（LX06，固件 1.94.13）**刷入 open-xiaoai 的
`LX06_1.94.13_patched.squashfs`，再部署 `dudulabubu/lx06-xiaomi-doubao`
的豆包端到端语音程序，并让它在只有约 116 MB 内存、58 MiB `/tmp` 的机器上稳定运行。

> 刷机有变砖风险，改造会失去保修。本仓库不包含任何小米原厂固件、模型权重、
> 预编译程序或 API Key；刷机前请自己阅读并评估风险。

## 实测结果

| 项目 | 结果 |
|---|---|
| 设备 | LX06，固件 1.94.13，内核 aarch64，用户态 ARMv7 hard-float |
| 当前启动槽 | **boot1 → system1**（issue #8 原作者是 boot0 → system0） |
| 写入范围 | 仅 `system1` 一次；不动 `system0`、boot 分区、环境变量，不切槽 |
| 原厂 / 补丁镜像 | `317a5490…e2ef4` / `3fbcfcd8…4225`（见 [验证记录](docs/05-verification.md)） |
| 运行方式 | `/etc/rc.local` → `/data/init.sh` → 从 OpenWrt HTTP 拉运行包 → SHA-256 校验 → 96 MiB zram → `xiaoai_plus_speaker` |
| 实测通过 | 刷机回读、SSH、重启自启、豆包唤醒/对话（HTTP 101）、天气联网搜索、原厂“小爱同学”共存 |

## 为什么不是直接照抄 issue #8

参考：[rolazd/xiaoai-doubao#8](https://github.com/rolazd/xiaoai-doubao/issues/8)。
那台 LX06 当前活动槽是 `boot0 → system0`；我们实测这台是 `boot1 → system1`。
因此只读校准活动槽后，**只写了正在使用的 system1**，没有按 issue #8 去写
system0，也没有 setenv/saveenv 或切换启动槽。其余步骤沿用了上游的安全闸门：
识别进入刷机窗口 → 双读 40 MiB 备份 → 与原厂根文件系统哈希一致 → 写入一次
→ 按镜像长度回读且哈希一致 → 才 reset。

## 目录

```
tools/        实测使用的自动化脚本（Python）
templates/    改进后的 init.sh、config.ini 模板、zram swapon 源码
docs/         步骤、排障和验证记录
requirements.txt
```

`images/ tool/ driver/ www/ backup/ state/ logs/ .secrets/ deploy/ build/`
等目录是运行/构建时生成的，已在 `.gitignore` 中忽略：**不要提交备份、密钥或日志**。

## 快速开始

1. **Windows 刷机** → [docs/01-flash-windows.md](docs/01-flash-windows.md)
2. **交叉编译与打包** → [docs/02-build-lx06.md](docs/02-build-lx06.md)
3. **部署到音箱 + OpenWrt 托管** → [docs/03-deploy-openwrt.md](docs/03-deploy-openwrt.md)
4. **遇到的问题与修复** → [docs/04-troubleshooting.md](docs/04-troubleshooting.md)
5. **本次实测记录 / 哈希** → [docs/05-verification.md](docs/05-verification.md)

环境变量（在 PowerShell 用 `$env:XIAOAI_HOST=...`，bash 用 `export ...`）：

| 变量 | 用途 |
|---|---|
| `XIAOAI_HOST` | 刷机后音箱的局域网 IP（SSH 脚本都读它） |
| `XIAOAI_SSH_USER` / `XIAOAI_SSH_PASSWORD` | 默认 `root` / open-xiaoai 镜像的默认密码，建议改成自己的密码 |
| `XIAOAI_HOSTKEY_MD5` | 可选。首次连接后把 MD5 指纹填进来，之后指纹变了会拒绝连接 |
| `XIAOAI_LOCATION` | 可选。写进 `system_role` 的默认地区，例如“浙江省某市某区”；不填时会要求它先问城市、不要猜 |

Key 只放在 `.secrets/`（已忽略）：`volc_key.txt`（语音 O2 Key，UUID）和可选的
`volc_websearch_key.txt`（豆包搜索 Custom / 融合信息搜索 Key）。脚本不会回显它们。

## 特别提醒

- **不要留下公开的默认 SSH 密码**。open-xiaoai 补丁默认 `root / open-xiaoai`；改成自己的密码或只允许可信局域网。
- `/data/init.sh` 每次开机都会下载运行包，所以 OpenWrt（或任何 HTTP(S) 主机）必须在线；更换镜像/地址时要同时更新 `PKG_SHA256`。
- 系统更新已被 `03-ota.patch` 拦掉；不要切回未打补丁的槽位，也可在米家 App 里关闭自动升级作为第二层。
- 低内存机型务必保留 `init.sh` 里的 zram 和 usage 权限修复，否则会 OOM 或报 `daily usage read failed`。

## 许可

本仓库代码以 MIT 许可发布；上游来源与各自许可见 [THIRD_PARTY.md](THIRD_PARTY.md)。
