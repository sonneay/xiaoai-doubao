# 02 · 在 Windows/WSL2 里交叉编译 LX06 的程序

我们构建的是 [dudulabubu/lx06-xiaomi-doubao](https://github.com/dudulabubu/lx06-xiaomi-doubao)
的提交 `9222e9117c53578aa12b316bbd5d680a8e018345`。源码本身不在本仓库重复分发，
请从上游克隆并切到这个提交。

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
