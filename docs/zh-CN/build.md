# 在 macOS 上构建 ARM 模拟器

[项目首页](../../README.zh-CN.md) · [English](../en/build.md)

三种 ARM 客体共用为 Apple Silicon 构建的 QEMU。构建器和固件提取脚本需要 Apple Clang、macOS SDK 以及 Python 3.11 或更新版本（macOS Command Line Tools 自带 Python 3.9，因此下面通过 Homebrew 安装并使用 `python@3.12`；启动器和 `qmp.py` 直接使用 `python3` 即可）。如需安装 Apple 命令行开发工具，请运行 `xcode-select --install`。以下命令均从仓库根目录运行。

SDK 的 x86 镜像直接使用通用 QEMU。[SDK x86 指南](sdk-x86.md)

## 构建 QEMU 和 qemu-img

```sh
brew install python@3.12 ninja pkgconf glib pixman libpng libslirp
python3.12 emulator/qemu/build.py /tmp/wp-qemu-build
```

构建器校验五个源码包的 SHA-256，依次应用补丁，编译 `arm-softmmu` 目标，再安装 `runtime/qemu-system-arm-wp`、`runtime/qemu-img` 和 `runtime/pc-bios/vgabios-stdvga.bin`。各启动器会选择对应的虚拟硬件。[源码版本与摘要](../../emulator/qemu/sources.lock) · [补丁顺序](../../emulator/qemu/patches/series)

仓库路径可以包含空格。请另选不含空格或冒号的专用构建目录。重复运行同一命令会复用源码和 Ninja 产物。修改构建器、源码锁或补丁后，请换一个构建目录。`--cache DIR` 可以共享按 `仓库名-提交前十位.tar.gz` 命名的缓存包，`--runtime DIR` 可以更改安装位置。启动器默认从仓库的 `runtime/` 目录加载程序。

## Windows Phone 8 的可选 Metal 渲染

默认使用软件渲染。若要编译实验性 Adreno 着色器，请安装完整的 Xcode 和 Metal Toolchain。如果当前使用 Command Line Tools，可在下面两条命令中临时选择 Xcode。

```sh
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcrun -sdk macosx --find metal
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
  python3.12 emulator/qemu/build.py /tmp/wp-qemu-build --metal
```

着色器安装在 `runtime/pc-bios/qcom-adreno-a2xx.metallib`。使用 `./launchers/qcdx-9513-metal.command` 或 `./launchers/lumia820.command --metal` 启用。

## 验证构建

```sh
runtime/qemu-system-arm-wp --version
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
python3.12 -m unittest discover -s tests
```

前两项 Python 测试直接通过 QEMU 的 qtest 接口验证 MDP4 显示提交和 Adreno 225 上下文切换，均可在没有客体固件时运行。设置 `WP8_TEST_QEMU` 可测试安装在其他位置的模拟器。unittest 套件只依赖 Python，用于检查启动器和文档。

## 启动客体和查看画面

Lumia 800 指南还包含 CERF 外设的构建步骤。另两种 ARM 客体直接使用上面构建的 QEMU。[Lumia 800](lumia800.md) · [FLUID8660 build 9513](qcdx-9513.md) · [Lumia 820](lumia820.md)

启动器会打印会话目录，其中包含 `qmp.sock`。另开终端，进入仓库根目录，将 `run` 改为实际会话目录。触屏坐标范围为 `480 × 800`（`0..479`、`0..799`），`shot` 只接受不带目录路径的纯 `.png` 文件名并保存在 `$run` 内。对于运行中的 WP8，以下命令可查询状态、保存截图、点击、向上滑动、发送按键（如 `esc`、`f2`、`f3`）并结束会话。

```sh
run="runs/9513-EXAMPLE"
python3 emulator/qmp.py "$run" status
python3 emulator/qmp.py "$run" shot home.png
python3 emulator/qmp.py "$run" tap 120 260
python3 emulator/qmp.py "$run" swipe 240 650 240 180
python3 emulator/qmp.py "$run" key f2
python3 emulator/qmp.py "$run" quit
```

对于交互模式或 `--headless` 模式的 Lumia 800 会话，`status`、`tap`、`swipe`、`key`（含电源键 `f12`）和 `quit` 用法相同；由于 Lumia 800 只有单一显示控制台（不同于 WP8 独立的 `qcdx` 显示 ID），截图时需加上 `--device primary`。

```sh
python3 emulator/qmp.py "$run" shot home.png --device primary
```
