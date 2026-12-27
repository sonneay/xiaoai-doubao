# Third party sources and licenses

This repository is a small, independent set of flashing/deployment helpers and
notes for the old Xiaomi XiaoAi Speaker Pro (LX06). It would not exist without
the following open-source projects. No upstream firmware, model weights,
binaries or API keys are redistributed here.

| Project | Use | License |
|---|---|---|
| [rolazd/xiaoai-doubao](https://github.com/rolazd/xiaoai-doubao) | OH2P port, safety flow, runbook ideas, original client | MIT |
| [dudulabubu/lx06-xiaomi-doubao](https://github.com/dudulabubu/lx06-xiaomi-doubao) | LX06 audio port, our build source (pinned commit `9222e9117c53578aa12b316bbd5d680a8e018345`), base `init_lx06.sh` and `config.ini.example` | MIT |
| [idootop/open-xiaoai](https://github.com/idootop/open-xiaoai) | Prebuilt `LX06_1.94.13_patched.squashfs` / stock image release, `03-ota.patch`, SSH/OTA patch approach | MIT |
| [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Local KWS engine (v1.12.25) and chunk-16 Zipformer KWS model | Apache-2.0 |
| [mcuee/libusb-win32](https://github.com/mcuee/libusb-win32) | libusb-win32 1.4.0.2 userspace DLL used with Khadas `update.exe` | LGPL-3.0 / GPL-2.0 (see upstream) |
| [khadas/utils](https://github.com/khadas/utils) | Amlogic Windows flash tool `update.exe` (fixed commit `0dee958a…`) | see upstream repository |
| [ewwink driver-usb-vcom-stb-b860h-760h-amlogic-mediatek](https://github.com/ewwink/driver-usb-vcom-stb-b860h-760h-amlogic-mediatek) | WorldCup (VID_1B8E&PID_C003) libusb-win32 driver package used on the test PC | see upstream repository |

The `templates/init_lx06.sh` in this repository is derived from
`dudulabubu/lx06-xiaomi-doubao/scripts/init_lx06.sh` (MIT) and adds a SHA-256
check, zram setup, the private usage-directory fix and the squashfs runtime
image described in `docs/04-troubleshooting.md`.

`patches/0001-xiaoai-plus-v4.2.patch` holds our changes to a checkout of
`dudulabubu/lx06-xiaomi-doubao` (MIT, as upstream): crash diagnostics, the
pthread_detach link fix, sleep wrappers for the 4.9 kernel and an OpenSSL 1.1.1
compatibility guard. It is a diff to apply to that project, not a redistribution
of its sources.

`templates/keywords_doubao_repeat_end.txt` is the upstream keyword list with
four thresholds changed (MIT, as upstream).
