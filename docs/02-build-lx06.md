# 02 · 在 Windows/WSL2 里交叉编译 LX06 的程序

我们构建的是 [dudulabubu/lx06-xiaomi-doubao](https://github.com/dudulabubu/lx06-xiaomi-doubao)
的提交 `9222e9117c53578aa12b316bbd5d680a8e018345`。源码本身不在本仓库重复分发，
请从上游克隆并切到这个提交。

> 12-27 起，音箱上实际运行的是第 5 节的 **bullseye 构建**（源码补丁 `patches/` + `wsl/` 脚本，
> 程序做成 squashfs 镜像放 `/data`）。第 1–4 节的 bookworm 构建仍是 bullseye 构建的前置步骤
> （下载依赖源码、打包模型和运行包）。

## 环境

- Windows 11，已经启用 WSL2（Ubuntu 24.04 足够）
- WSL 里装 Docker Engine：`apt-get install docker.io`，如无 systemd 可手动起 `dockerd`
- 可用代理；本机是 Windows 代理 `127.0.0.1:7890`。WSL 用 `.wslconfig` 的
  `networkingMode=mirrored` + `autoProxy=true` 后可访问 127.0.0.1 的 Windows 代理
- 约 5–10 GB 空闲磁盘

代理是这次踩坑最多的环境点：

1. Docker 守护进程拉 `debian:bookworm-slim` 需要代理。systemd 下可在
   `/etc/systemd/system/docker.service.d/http-proxy.conf` 给 dockerd 设置
   `HTTP_PROXY/HTTPS_PROXY=http://127.0.0.1:7890` 并重启 docker。
2. `docker build` / `docker run` 里的 apt、Git 也要联网。给命令加
   `--network host`，并传入 `HTTP_PROXY/HTTPS_PROXY/NO_PROXY`（Dockerfile 的 RUN
   与 CMake FetchContent 才会走代理）。
3. Ubuntu 的 docker 包可能没带 buildx。设 `DOCKER_BUILDKIT=0` 用经典构建器即可。
4. 上游 `scripts/build_lx06.sh` 的 `docker run` 没传代理，CMake 在拉
   `nlohmann_json` 时会卡住。我们改成同样的 `docker run` 加
   `--network host -e HTTP_PROXY=…` 重新跑通。

## 1. 工具链镜像

上游 `xiaoai-plus/toolchain/Dockerfile` 基于 `debian:bookworm-slim`，安装
`crossbuild-essential-armhf`、armhf 的 OpenSSL/zlib/webrtc-audio-processing 等，
构建 `/opt/sysroot`。在 WSL 里：

```bash
cd ~/lx06-xiaomi-doubao/xiaoai-plus/toolchain
DOCKER_BUILDKIT=0 docker build --network host --platform linux/amd64 \
  --build-arg HTTP_PROXY=http://127.0.0.1:7890 \
  --build-arg HTTPS_PROXY=http://127.0.0.1:7890 \
  --build-arg NO_PROXY=localhost,127.0.0.1,::1,192.168.0.0/16,10.0.0.0/8,172.16.0.0/12 \
  -t xiaoai-plus-toolchain:dev .
```

## 2. sherpa-onnx v1.12.25 静态库

```bash
cd ~/lx06-xiaomi-doubao/xiaoai-plus
git clone --depth 1 --branch v1.12.25 https://github.com/k2-fsa/sherpa-onnx.git assets/sherpa-onnx-src
git -C assets/sherpa-onnx-src apply --ignore-whitespace "$PWD/toolchain/sherpa-kws-observability.patch"
```

补丁给 KWS 加了分数日志并关掉 ONNX worker 空转。然后在容器里 CMake 构建静态库：

```bash
docker run --rm --platform linux/amd64 --network host \
  -e BUILD_JOBS=6 -e HTTP_PROXY=http://127.0.0.1:7890 -e HTTPS_PROXY=http://127.0.0.1:7890 \
  -v "$PWD":/workspace -w /workspace/assets/sherpa-onnx-src xiaoai-plus-toolchain:dev \
  bash -lc '
    set -e
    mkdir -p build-arm-static && cd build-arm-static
    SYSROOT=/opt/sysroot cmake .. \
      -DCMAKE_TOOLCHAIN_FILE=/workspace/armv7-linux-gnueabihf.cmake \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_INSTALL_PREFIX=/workspace/assets/sherpa_onnx_static \
      -DBUILD_SHARED_LIBS=OFF -DSHERPA_ONNX_ENABLE_C_API=ON \
      -DSHERPA_ONNX_ENABLE_BINARY=OFF -DSHERPA_ONNX_ENABLE_TESTS=OFF \
      -DSHERPA_ONNX_ENABLE_PYTHON=OFF -DSHERPA_ONNX_ENABLE_TTS=OFF \
      -DSHERPA_ONNX_ENABLE_SPEAKER_DIARIZATION=OFF \
      -DSHERPA_ONNX_ENABLE_PORTAUDIO=OFF -DSHERPA_ONNX_ENABLE_WEBSOCKET=OFF
    cmake --build . --parallel 6 && cmake --install .
  '
```

CMake 会自动下载 onnxruntime 等预编译依赖，必须能联网。完成后
`assets/sherpa_onnx_static/lib/` 约有 86 MB 静态库（含 72 MB `libonnxruntime.a`）。

## 3. 主程序 `xiaoai_plus_speaker`

（等价于上游 `scripts/build_lx06.sh`，但加了 `--network host` 和代理环境。）

```bash
docker run --rm --platform linux/amd64 --network host \
  -e BUILD_JOBS=8 -e HTTP_PROXY=http://127.0.0.1:7890 -e HTTPS_PROXY=http://127.0.0.1:7890 \
  -v "$PWD":/workspace -w /workspace xiaoai-plus-toolchain:dev \
  bash -lc '
    set -e
    SYSROOT=/opt/sysroot cmake -S /workspace -B /workspace/build-armv7 \
      -DCMAKE_TOOLCHAIN_FILE=/workspace/armv7-linux-gnueabihf.cmake \
      -DCMAKE_BUILD_TYPE=Release
    cmake --build /workspace/build-armv7 --target xiaoai_plus_speaker -j8
    arm-linux-gnueabihf-strip --strip-unneeded /workspace/build-armv7/xiaoai_plus_speaker
  '
```

产物 `build-armv7/xiaoai_plus_speaker` 是 32 位 ARM EABI5、全静态、约
18,920,828 字节（本次 SHA-256 `d3d431c2…8af4e`，仅作参考；重建可能因工具链/
依赖更新时间不同而变化）。

## 4. 模型、CA 和打包

1. 下载 sherpa-onnx 官方 KWS 模型（`k2-fsa/sherpa-onnx` 的 `kws-models` release）：
   `sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20.tar.bz2`。解包后从 20 多个文件里只取
   **chunk-16** 四个文件并改名：
   | 原文件 | 目标 |
   |---|---|
   | `encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx` | `assets/encoder.onnx` |
   | `decoder-epoch-13-avg-2-chunk-16-left-64.onnx` | `assets/decoder.onnx` |
   | `joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx` | `assets/joiner.onnx` |
   | `tokens.txt` | `assets/tokens.txt` |
2. 从 `curl.se/ca/cacert.pem` 下载 CA bundle 作为 `assets/ca-certificates.crt`。
3. 编译 zram 小工具（本仓库 `templates/zram_swapon.c`）：
   ```bash
   arm-linux-gnueabihf-gcc -static -Os -s -o zram_swapon zram_swapon.c
   ```
   同样得到 ARM32 静态 ELF（本次约 359 KB，SHA-256 `9ce7c605…d5d68`）。
4. 打包根目录包含：
   ```
   xiaoai_plus_speaker
   zram_swapon
   assets/{encoder.onnx, decoder.onnx, joiner.onnx, tokens.txt, ca-certificates.crt}
   keywords/keywords_doubao_repeat_end.txt
   ```
   用 `tar --owner=0 --group=0 -czf xiaoai-lx06.tar.gz -C <stage> xiaoai_plus_speaker zram_swapon assets keywords` 打成约
   **14.8 MB** 的包（解压后约 24 MB）。不要把 `config.ini` 放进包里，它含 Key，
   应单独放 `/data/xiaoai-plus/config.ini`。

> 本仓库不附带模型权重、CA bundle、二进制或固件；这些请从各自官方来源下载。
> 模型下载走 GitHub release 时若直连极慢（本次直连 465 B/s），给 curl 显式加
> `--proxy http://127.0.0.1:7890` 后可到 3 MB/s。

## 5. 12-27 更新：bullseye 工具链 + 闪存镜像（v4.2，当前在用）

第 1–3 节的 bookworm 构建（glibc 2.36）能用，但在 LX06 上有两个代价：

- **内核日志洪流**：LX06 的 4.9 内核没有 32 位 ARM 的 time64 系统调用，glibc 2.36 睡眠/取时间时
  反复试探（`clock_nanosleep_time64`、`clock_gettime64` = syscall 403 等），内核每次都往
  dmesg/syslog 打一份寄存器 dump，约 120 次/分钟，syslog 增长 3300 B/s。
- **原厂会话一开始就卡顿**：18.9 MB 的程序放在 `/tmp`（tmpfs）里，代码页被压进 zram（池子约 31 MB）；
  “小爱同学”一开始会话，整机进入约 27 秒的换页/页缓存抖动。

现在的做法：换 **bullseye（glibc 2.31）工具链**重编，并把程序做成 **xz squashfs 镜像放 `/data`**，
由 `init.sh` v4 开机 loop 挂载（见 [03 §10](03-deploy-openwrt.md)）。代码页变成可丢弃的文件页，
不再占 zram。实测：寄存器转储 0 次/60 秒，syslog 增长约 21 B/s，zram 池 31 MB → 11.7 MB，
`MemAvailable` 15–21 MB → 约 31 MB。

### 5.1 应用源码补丁

`patches/0001-xiaoai-plus-v4.2.patch` 是相对上游 `9222e911` 的全部改动（**没有提交到上游**）：

| 文件 | 改动 |
|---|---|
| `src/compat/gcc11_symbols.cpp`（新） | 兼容 glibc 2.31 / GCC 10 工具链：补上 `__libc_single_threaded`（glibc ≥ 2.32 才有，恒为 0）和 GCC 11 的 `std::__throw_bad_array_new_length()`、`std::string::reserve()`（预编译的 onnxruntime 是 GCC 11 编的，引用了它们）；`--wrap` 版 `nanosleep` / `clock_nanosleep` 直接走 4.9 内核有的旧系统调用，避开 glibc 2.31 每次睡眠对 time64 调用的试探 |
| `src/compat/crash_diag.cpp`、`src/common/crash_diag.hpp`（新） | 崩溃自诊断：`std::terminate` 和致命信号处理把崩溃线程的返回地址（栈回溯 + 栈扫描）写进日志；`PR_SET_DUMPABLE=0`；`--crash-selftest` |
| `CMakeLists.txt` | 两个 compat 文件直接编进可执行文件；`-Wl,--wrap=nanosleep -Wl,--wrap=clock_nanosleep`；`-Wl,--undefined=pthread_detach`（见 5.3） |
| `src/main.cpp` | 启动即安装崩溃诊断；新增 `--crash-selftest` 参数 |
| `src/app/app.cpp` | `std::thread(...).detach()` 改为异常安全的 `SpawnDetached()` |
| `src/memory/http.cpp` | `SSL_R_UNEXPECTED_EOF_WHILE_READING` 加条件编译（bullseye 是 OpenSSL 1.1.1，没有这个宏） |

```bash
cd ~/lx06-xiaomi-doubao && git checkout 9222e911
bash <本仓库>/wsl/apply-patch.sh        # 已应用过的补丁会自动跳过
```

### 5.2 构建

脚本在本仓库 `wsl/`，在 WSL 里执行。上游检出目录默认 `~/lx06-xiaomi-doubao`（`LX06_REPO` 可改），
并行度用 `BUILD_JOBS`（默认 `nproc`），代理只从当前 shell 的 `HTTP_PROXY`/`HTTPS_PROXY` 读取并传进容器：

| 脚本 | 作用 | 产物 |
|---|---|---|
| `build-image-bullseye.sh` | 工具链镜像 `xiaoai-plus-toolchain:bullseye`（apt 源指向 archive.debian.org，bullseye 已归档） | 只需构建一次 |
| `build-sherpa-bullseye.sh` | sherpa-onnx 静态库（`-Os`）；第 2 节已下载的依赖源码会被复用，没有则由 CMake 下载 | `assets/sherpa_onnx_static_bullseye/lib/*.a` |
| `build-main-bullseye.sh` | 主程序（`-Os -ffunction-sections -fdata-sections`）；保留未裁符号副本并自检 `pthread_detach` | `build-armv7-bullseye/xiaoai_plus_speaker` 和 `.unstripped` |
| `package-sqsh.sh` | 打成 xz squashfs（块 128 KiB；不用 `-Xbcj`：4.9 内核的 squashfs 解码器不一定带 BCJ 过滤器） | `build/xiaoai-plus.sqsh` |

```bash
export HTTP_PROXY=http://127.0.0.1:7890 HTTPS_PROXY=http://127.0.0.1:7890   # 需要代理时
bash wsl/build-image-bullseye.sh
bash wsl/build-sherpa-bullseye.sh
bash wsl/build-main-bullseye.sh
bash wsl/package-sqsh.sh
```

本次产物：二进制 **15,913,640 字节**（bookworm 版 18,920,828），SHA-256
`98919ca84c61908b354651ab6f8fc4c765d98a2882cfb3b7c8c22252c2454082`；
镜像 **7,213,056 字节**，SHA-256 `66ae9a228fe54c0c6fa93a50172c4b1eae929f25d48aacb449106e4ec7fb4f21`。
镜像带文件 mtime，每次打包哈希都会变，以你打包时打印的为准。

### 5.3 换工具链时踩的坑（重要）

1. **静态链接丢了 `pthread_detach`。** libstdc++ 只以弱引用提到 pthread 函数，GNU ld 不会为弱引用
   从归档里抽取成员；glibc < 2.34 的 pthread 在单独的 `libpthread.a` 里（2.34 起并入 libc），
   于是 `pthread_detach` 未定义，ARM 链接器把对它的调用直接变成 NOP，`std::thread::detach()` 必然抛
   `std::system_error`，而 `std::thread(...).detach()` 的临时对象在异常展开时被析构 → `std::terminate`。
   症状是**每次唤醒豆包程序就退出（rc=134）**，而 bookworm 构建从不出这个问题。
   修复：`-Wl,--undefined=pthread_detach` 把引用变成强引用；`SpawnDetached()` 保证 detach 失败也不终止进程。
   重建后跑一遍 `bash wsl/audit-weak-refs.sh`：它列出“真正参与链接的目标文件里、最终二进制又没有定义的弱引用”，
   正常只剩 glibc/gcc 的可选钩子（`_ITM_*`、`__gcov_*`、`_nl_current_LC_*_used`、`__pthread_cleanup_upto` 等），
   不应再出现 `pthread_*`。
2. **崩溃后进程要 36 秒才退出。** 固件把 `core_pattern` 设成管道（`|/bin/ash /usr/bin/coredump.sh`），
   它不理会 `RLIMIT_CORE=0`，内核会等它结束。崩溃诊断里用 `prctl(PR_SET_DUMPABLE, 0)` 让内核跳过它，
   现在崩溃约 1 秒退出。
3. **符号化**要用未裁符号副本：`bash wsl/symbolize.sh 0x地址 …`（容器里 `arm-linux-gnueabihf-addr2line -f -i -C`）。
   `__libc_do_syscall` 是唯一的 `svc` 指令点，内联展开后多个函数共享同一个地址，属正常。
4. 每次进程启动仍会有**一次** `syscall 403` 寄存器 dump（glibc 2.31 的 `clock_gettime64` 试探一次后缓存
   结果），可忽略。
5. 第 3 节的 bookworm 构建目录不要删：`build-sherpa-bullseye.sh` / `build-main-bullseye.sh` 会复用它下载好的
   依赖源码和预编译 onnxruntime，省去再次联网下载。
