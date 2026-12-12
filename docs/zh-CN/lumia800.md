# Nokia Lumia 800（RM-801）· Windows Phone 7.5 和 7.8

[项目首页](../../README.zh-CN.md) · [English](../en/lumia800.md)

QEMU TCG 执行原版 Windows CE 内核。交互模式下，独立的 CERF 进程提供显示、触控、中断和 eMMC。两个零售版本均可进入首次设置和磁贴主屏，可以切换到简体中文，重启后保留语言设置。先构建共用的 ARM 模拟器。[构建 QEMU](build.md)

| 7.5 Tango · 8773 | 7.8 · 8862 |
| :---: | :---: |
| <a href="../screenshots/lumia800-8773-welcome.png"><img src="../screenshots/lumia800-8773-welcome.png" height="275" alt="零售版 8773 首次启动时的荷兰语欢迎界面和 Windows Phone 标志"></a> | <a href="../screenshots/lumia800-8862-start.png"><img src="../screenshots/lumia800-8862-start.png" height="275" alt="QEMU 窗口中显示的 Windows Phone 7.8 简体中文磁贴主屏"></a> |
| 首次启动时的荷兰语欢迎页 | 完成设置后的简体中文磁贴主屏 |

## 构建交互模式使用的外设进程

需要 CMake 3.25 或更新版本、Ninja、nlohmann-json 和 libslirp 4.9 或更新版本。在仓库根目录运行以下命令，获取固定版本的 `libCerfCore` 及其子模块、应用硬件补丁并安装外设程序。[CERF 许可证](../../licenses/CERF-1.1.txt)

如果只想运行无界面的 7.8 内核探针，可跳过本节；内核探针只需要 QEMU 和已提取的固件。

```sh
brew install cmake ninja nlohmann-json libslirp
repo="$PWD"
work=$(mktemp -d /tmp/wp-cerf.XXXXXX)
git clone --no-checkout https://github.com/gweslab/libCerfCore.git "$work/core"
git -C "$work/core" checkout --detach 6961cd1df1135bc08289a799ba8e5d027b42cc07
git -C "$work/core" submodule update --init --recursive
git -C "$work/core" apply "$repo/emulator/lumia800/peripherals/cerf-hardware.patch"
cmake -S "$repo/emulator/lumia800/peripherals" -B "$work/obj" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCERF_SOURCE_DIR="$work/core" \
  -DCMAKE_PREFIX_PATH="$(brew --prefix nlohmann-json);$(brew --prefix libslirp)"
cmake --build "$work/obj"
cmake --install "$work/obj" --prefix "$repo/runtime/wp7-lumia800-peripherals"
```

沿用上面的构建目录，可以不加载固件直接运行两项可选测试。触摸控制器测试覆盖读出触点前已松手的拖动、连续点按、交错触点和队列满时的行为。图形测试将外设进程的整行像素转换和三角形覆盖范围与逐像素结果对照，覆盖局部裁剪、通道顺序、透明度和共用边界。

```sh
cmake --build "$work/obj" --target maxtouch-test lumia800-graphics-test
"$work/obj/maxtouch-test"
"$work/obj/lumia800-graphics-test"
```

安装目录中的 `cerf-peripherals` 和 `db.json` 需来自同一次构建。启动器会将每次会话的数据目录关联到这里。Cocoa 窗口的 **QEMU → About QEMU** 显示 CERF 署名。

## 准备并启动一个固件版本

运行 `mkdir -p downloads/retail-wp7`，把自备的 RM-801 零售固件 ZIP 放入该目录。提取器校验归档的 SHA-1、Nokia VPL 中记录的 ESCO CRC 和 NK 分区范围，并写出 `userdata-erase.esco` 与内核引导交接文件。每次提取请选择新的输出目录，并加上 `--keep-esco` 额外保留图形会话所需的 `boot.esco`。

### Windows Phone 7.8 · 法国 059M405

此 ZIP 的 SHA-1 为 `c68bf66c8d1f3f509d5a9ed238a48500644078e1`（提取器默认校验该值；若使用其他 RM-801 归档，可通过 `--archive-sha1` 指定）。

```sh
python3.12 emulator/lumia800/prepare.py \
  downloads/retail-wp7/RM801_059M405_1750.0823.8862.13110_040.zip \
  guest/firmware/lumia800-wp7 --keep-esco
./launchers/lumia800-wp78.command
```

### Windows Phone 7.5 Tango · 荷兰 059N6L4

```sh
python3.12 emulator/lumia800/prepare.py \
  downloads/retail-wp7/RM801_059N6L4_1750.0805.8773.12220_004.zip \
  guest/firmware/lumia800-wp7-8773 \
  --archive-sha1 1ea4bd9897cdb71f7c8bb9638f4d92b7db9f5d57 --keep-esco
./launchers/lumia800-tango.command
```

在 Apple M5 Max 上实测使用全新 eMMC 启动 Tango 时，约两分半钟后出现上图的荷兰语欢迎页。

## 操作与存档

点击或拖动模拟触屏，也可以在触控板上双指滑动来移动一个模拟触点。**Esc** 返回，**F2** 或 **Home** 回到开始页，**F3** 发送搜索键，**F12** 模拟电源键。熄屏后轻点一次即可唤醒，松手后再上滑解锁。用于唤醒的这次手势即使继续拖动也不会操作锁屏。升级旧环境时，请同时重新构建 QEMU 和独立外设程序。

亮屏时，触摸中断可以唤醒正在休眠的处理器。拖动期间即使系统来不及读取触控数据，控制器也会分开上报按下、移动和松手，让系统能区分拖动与点击。

7.5 和 7.8 在窗口模式下重新打开已有 eMMC 镜像时默认使用 `--icount-shift 3`，让客体在拖动期间的两次显示时钟中断之间能执行更多指令。创建新 eMMC 镜像或使用无窗口模式时仍使用 `--icount-shift 4`。手动传入该选项可覆盖默认值。

各启动器会重新打开并锁定对应版本的 eMMC 目录（同一存档目录同时只允许一个会话）：7.8 保存在 `runs/wp7-lumia800-retail/`，Tango 保存在 `runs/wp7-lumia800-retail-8773/`。使用 `--fresh` 可在独立磁盘上体验首次设置或并行启动，使用 `--headless` 可配合 QMP 无窗口运行。下面的无窗口示例在第 5 秒和第 30 秒保存画面，然后退出。[QMP 截图与输入](build.md#启动客体和查看画面)

```sh
./launchers/lumia800-wp78.command --fresh --headless --capture-at 5 30
```

若要在不依赖 CERF 外设和显示窗口的情况下查看 7.8 的早期内核引导，可运行独立探针。内核检查点、SMD 通道和寄存器记录保存在命令打印的会话目录中。

```sh
./launchers/lumia800-probe.command --seconds 6
```

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)
