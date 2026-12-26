# 01 · Windows 11 刷机（LX06 / 1.94.13 / boot1 → system1）

这一篇记录我们在 **Windows 11 + LX06 1.94.13** 上实际执行的流程。只适用于
已经能拆机接主板 Micro-USB 调试口、且愿意承担刷机风险的 LX06；其它型号请
参考[rolazd/xiaoai-doubao 的移植须知](https://github.com/rolazd/xiaoai-doubao/blob/main/docs/移植到其他设备.md)。

> ⚠️ `tools/flash_active.py` 会向音箱写入。运行前必须确认备份/校验全部通过，
> 并由设备主人明确接受变砖风险。本仓库按我们这台设备的实际情况固定校验
> `boot1 → system1`；不要把它盲目用在 boot0 的机器上。

## 1. 准备文件

在仓库根目录下创建被 git 忽略的工作目录：

```
images/
  LX06_1.94.13.squashfs            # 原厂 rootfs，用作比对
  LX06_1.94.13_patched.squashfs    # open-xiaoai 发布的补丁 rootfs
tool/                              # Khadas update.exe + DLLs
driver/                            # WorldCup libusb-win32 驱动包
```

镜像来自 [open-xiaoai releases · LX06_1.94.13](https://github.com/idootop/open-xiaoai/releases/tag/LX06_1.94.13)：

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| `LX06_1.94.13.squashfs` | 37,500,699 | `317a54909f12b63f22128965bf9005c06435d15f61c4202bb88c4524bf1e2ef4` |
| `LX06_1.94.13_patched.squashfs` | 38,453,248 | `3fbcfcd8a2130f5421d0bc3a3b22cb5a3de59b5d3678a3a14b23541aa9474225` |

刷机工具用 Khadas `utils` 的 Windows 版 `update.exe`（Ver 1.7.1，2018/04），
来自固定提交 `0dee958a4c3c53c0546ef98758ed721183f11a5f` 的
`aml-flash-tool/tools/windows/`，同时要放进同目录的 DLL。**另外**把
libusb-win32 **1.4.0.2** 官方包的 `bin/x86/libusb0_x86.dll` 复制为
`tool/libusb0.dll`：Khadas 自带的旧 x86 DLL 缺导出，`update.exe` 会以
`0xC0000135`（缺 DLL）或 `0xC000007B` 退出。我们实测 `libusb0.dll` 用 1.4.0.2 才行。

### 驱动（本次使用的方案）

WorldCup 设备是 `USB\VID_1B8E&PID_C003`，旧 libusb-win32 驱动证书已过期。
本次用了一个自签的 libusb-win32 WorldCup 驱动包（ewwink 仓库），这说明能工作，
但会把一张自签证书加入本机信任，属于系统级安全变更：

```powershell
# 路径仅为示意；导入前先检查来源与证书指纹
Import-Certificate -FilePath .\driver\ewwink\...\libusb-win32.cer -CertStoreLocation Cert:\LocalMachine\Root
Import-Certificate -FilePath .\driver\ewwink\...\libusb-win32.cer -CertStoreLocation Cert:\LocalMachine\TrustedPublisher
pnputil.exe /add-driver .\driver\ewwink\...\WorldCup_Device.inf /install
```

装好后在设备管理器应看到 `libusb-win32 devices → WorldCup Device`。如果不想
改信任证书，请找有有效签名的官方 Amlogic Windows 驱动替代。刷完不再需要时
可以卸载 `oemNN.inf` 并删除信任证书。

## 2. 抓约 1 秒的刷机窗口

保持数据线插着、音箱接 12V 电源。启动监听：

```powershell
python tools/catch_window.py --duration 600
```

看到 `WAITING` 后把音箱**电源插头**拔掉停约 3 秒再插回（只动电源，不动 USB）。
脚本每 15 ms 用 SetupAPI 检查一次 present USB 设备，出现
`USB\VID_1B8E&PID_C003\...` 后立即调用一次 `update.exe identify`。
识别成功会写入 `state/usb.json`，并打印类似：
`This firmware version is 0-7-0-16`；设备随后会留在刷机模式，直到 reset。

**两个坑**

- Windows 的 `update.exe identify` **成功时退出码也不是 0**（本次是
  `4294966277` / `0xFFFFFF85`）。成功必须看输出里有没有
  `This firmware version is`，不要用 `returncode == 0` 判断，否则会一直重复
  identify，把设备打得不再响应。第一版脚本就踩过这个坑，后来用
  后来我们从日志里取回成功输出补写了状态；正式脚本已修正，后续不应再出现这个问题。
- 设备没出现时先排查物理：能传数据的 Micro-USB 线、插到底、换后置 USB 2.0 口、
  给音箱彻底断电 3 秒再上电。我们前几次失败就是线/接触问题，日志里没有任何
  USB 新设备；换线后立刻出现。`tools/find_speaker.py` 只用于刷机后的 SSH 扫描。

如果上一次 `state/usb.json` 是没校准就失效的会话，把它移走（比如归档到
`state/usb-old.json`）再重新抓；脚本会拒绝覆盖已有成功状态。

## 3. 只读校准当前启动槽

```powershell
python tools/calibrate_boot.py
```

它向 U-Boot 发 4 个只读 `bulkcmd` 测试：`test 1 = 1`、`test 1 = 0`、
`test ${boot_part} = boot0`、`test ${boot_part} = boot1`。
输出应满足前两项是 真/假，后两项二选一。本次结果是
`[true, false, false, true]` → **boot_part=boot1，活动 system1**。
脚本把结果写到 `state/boot-part.json`。本次脚本对 boot1 返回退出码 6
（提示“不是 issue #8 作者的 boot0”），但只读校准本身是成功的，后续按
boot1→system1 路径继续。

如果读到的是 boot0，**不要直接套用本仓库的 `flash_active.py`**（它强制要求
boot1）。需要自己按上游安全流程确认当前 system0 与原厂 1.94.13 一致，再把
目标改成 system0，并自行复核；或者停止。

## 4. 双读备份并校验是原厂 1.94.13

```powershell
python tools/backup_active.py
```

脚本对 `system1` 执行两次：
`update.exe mread store system1 normal 0x02800000 backup/system1.N.bin`。
校验：

1. 两次读取均为 **41,943,040 字节**（0x02800000，上游规定的 40 MiB 已知范围）；
2. 两次完整 SHA-256 完全相同（本次 `dff7c1f9…44d45`）；
3. 第一份前 37,500,699 字节的 SHA-256 等于原厂
   `LX06_1.94.13.squashfs` 的 `317a5490…2ef4`。

再提醒一次范围：`/proc/mtd` 里 system1 实际是 `0x02860000`，上游安全流程
只读前 40 MiB（足够覆盖 rootfs），本脚本按此执行；最后 384 KiB 没有读，
不要在文档里声称这是整块 0x02860000 的全量备份。

结果在 `state/backup.json` 和 `backup/`。**不要把备份文件上传到 GitHub。**

## 5. 只写一次 system1

确认 `state/usb.json`、`state/boot-part.json`、`state/backup.json` 存在且
设备仍为 WorldCup 状态后，才运行：

```powershell
python tools/flash_active.py
```

脚本会重新做一遍 4 项 U-Boot 测试确认仍是 boot1，重新校验本地补丁镜像/备份哈希，
然后依次：

1. `update.exe partition system1 <LX06_1.94.13_patched.squashfs>` —— **仅一次**；
2. 检查输出含 `mwrite success`（本次 rc=0，用时约 12 秒）；
3. `update.exe mread store system1 normal 0x24AC000 backup/flash-readback.bin`
   （38,453,248 字节）；
4. 回读 SHA-256 == `3fbcfcd8…4225` 才发送 `update.exe reset`；
5. 确认 WorldCup 设备消失。

整个过程 **不写 system0、不写 boot0/boot1、不 setenv/saveenv、不切槽**。
结果写入 `state/flash-result.json`。之后等约 1 分钟，音箱会启动新 rootfs 并
联网；`/dev/mtdblock5`（system1）挂载为 `/`，`/usr/share/mico/version` 为
`HARDWARE LX06 / ROM 1.94.13`。

## 6. 刷后只读确认

先找 IP（音箱刚刷完会重新联网），用扫描 `22` 端口 SSH banner 的工具：

```powershell
python tools/find_speaker.py 192.168.1.
$env:XIAOAI_HOST = "192.168.1.14"
python tools/ssh_probe.py
```

`ssh_probe.py` 默认使用 open-xiaoai 补丁的默认密码 `open-xiaoai`（root）；
首次连接会打印 MD5 主机指纹，可复制到 `XIAOAI_HOSTKEY_MD5` 以后固定。
我们的结果：`hostname=LX06`、`uname -a` 为 `aarch64`、`/proc/mtd` 中
`mtd5` 挂载 `/`，且 `mipns-xiaomi`、`mico_aivs_lab` 等原厂进程仍在运行。

完成刷机后可以删掉 `tool/` 里的私签证书/驱动。后续的豆包部署见
[03-deploy-openwrt.md](03-deploy-openwrt.md)。
