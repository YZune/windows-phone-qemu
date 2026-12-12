# 在 macOS 上构建 ARM 模拟器

[项目首页](../../README.zh-CN.md) · [English](../en/build.md)

三种 ARM 客体共用为 Apple Silicon 构建的 QEMU。编译 QEMU 需要 Apple Clang 和 macOS SDK。如需安装 Apple 命令行开发工具，请运行 `xcode-select --install`。构建和固件提取脚本需要 Python 3.11 或更新版本，示例使用 Homebrew 的 `python@3.12`。启动器和 `qmp.py` 也可使用命令行开发工具自带的 `python3`，包括 Python 3.9。以下命令均从仓库根目录运行。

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

着色器安装在 `runtime/pc-bios/qcom-adreno-a2xx.metallib`。可用 `./launchers/qcdx-9513-metal.command` 启用，也可给任一 Lumia 820 启动器传入 `--metal`。

启用 Metal 后，符合条件的线性条带复制和按纹素中心一比一采样的 RGBA8 三角形仍由 CPU 处理，省去每个条带暂存整张纹理和等待 GPU 的时间。带小数偏移的采样仍使用双线性过滤。

有 Metal 设备时可运行下面的可选测试。测试会核对条带复制、裁剪后的三角形、红蓝通道交换和四分之一像素偏移的逐像素结果与 GPU 提交次数，再启用 Metal 校验模式重测。

```sh
python3.12 tests/metal.py
```

## 验证构建

```sh
runtime/qemu-system-arm-wp --version
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
python3.12 tests/touch.py
python3.12 tests/lumia800.py
python3.12 tests/tcg.py
python3.12 tests/cocoa.py /tmp/wp-qemu-build
python3.12 -m unittest discover -s tests -v
```

硬件测试通过 qtest 和 QMP 运行，无需客体固件，覆盖 MDP4 显示时序、Adreno 命令处理、顶点索引、顶点位置含 NaN 的三角形、地址翻译、纹理采样、混合和内存拷贝。Adreno 测试还检查 DOT3 和 DOT4 写入部分分量、仅 W 分量为 NaN 的情况，以及对不同高度的分块纹理进行过滤后的结果。

输入测试覆盖 9513 延迟读取 USB 触点、两种 USB 平板的坐标上限，以及 Lumia 820 触控中断与亮屏。测试还用模拟外设验证 Lumia 800 在哪些情况下需要通过套接字重新读取计时器。设置 `WP8_TEST_QEMU` 可测试安装在其他位置的模拟器。unittest 套件检查启动器、文档、显示表和 XAP 安装器，客体部署服务的测试需要 C 编译器。

`tests/tcg.py` 在 TCG 上用主机计时和指令计数各执行一次小型 ARM 程序。在代码和数据共用的内存页上，CPU 只在已确认没有代码的区域内写入时才会跳过重复扫描。测试检查该区域加入新代码、未对齐的写入跨入代码区域，以及修改跨页 Thumb 指令的两部分后，CPU 能否执行更新后的指令。

`tests/cocoa.py` 的参数是传给 `build.py` 的工作目录。它编译应用补丁后的视图方法和输入队列，用模拟的客体时钟检查短按、被合并的拖动、中途反向、拖动中切换焦点、边缘滚动、自动松手和队列满载，无需打开窗口。它还会检查两次独立的小幅手势是否被误合并，以及上一次滚动的惯性是否会打断新的拖动。

拖动中途窗口失去焦点时，手机仍可接收后续移动，直到松手。如果 Mac 不再发送这次拖动的事件，QEMU 会在 120 毫秒后松开触点。再次按下会取消上一次的超时处理。

双指滚动时，即使窗口失去焦点或指针移出手机画面，QEMU 也会保留这次滚动的起点。后续每次滚动都会重新计时。手势结束时触点随即松开，如果 macOS 不再发送事件，触点会在 150 毫秒后自动松开。

如果客体长时间不读取触摸报告，队列装满后仍可能丢失输入。窗口和手机触控器会保留已开始的拖动及其松手事件和最新触点，必要时会舍弃还未上报的较早整段手势。WP8 硬件测试覆盖了延迟读取时的两种情况，分别是 9513 USB 平板设备积压八次点击后再拖动，以及 Lumia 820 在触摸中穿插导航按键。

要检查 macOS 窗口的输入处理，请用窗口模式启动 ARM 客体。切到其他应用，再单击手机画面中的按钮。依次尝试轻点、向左右各快速拖动一次、按住并拖出屏幕边缘、松手后再次点击。QMP 输入会绕过这条窗口输入路径。

在应用列表上用双指向上、向下各短滚一次，再单击一行。双指滑动会移动一个模拟触点，松手后的惯性滚动由 Windows Phone 处理。对于没有明确结束事件的精确滚动，窗口会在短暂停顿后自动松开触点。在 Lumia 800 上还可以对比上下拖动时停住再松手和快速甩动，前者应当更早停下。

为减少误点，窗口会先累积小幅双指移动，再按下模拟触点。只有一次滚动事件时，横向需要 112 个手机像素，纵向需要 96 个。连续移动时分别降到 60 和 48 个像素。手势开始后会保留累积的完整位移。小范围移动可以直接按住拖动，点击和按住拖动不受这些距离限制。

当 macOS 合并了多个拖动事件时，窗口会按需在最后一段路径上补一个位置，让手机识别出滑动的起点。在 Lumia 800 上，QEMU 会在竖向拖动的第一个补点后留出 20 毫秒的客体时间，让列表有机会从这个位置开始滚动。可以尝试慢起步后快拖、中途转向，以及距离较短、松手后回弹的拖动。窗口保留实际落点，由 Windows Phone 判断是否翻页。

再把指针靠近屏幕边缘，向同侧滚动。窗口会在模拟触点按下前给它留出移动空间。视图测试从距四条边各 3 和 80 像素的位置滚动 114 像素，检查一次送达和分 19 次送达的距离是否一致。

在已配置的 Lumia 上，等手机自动熄屏后轻点一次。亮屏后应停留在锁屏界面，松手再向上滑动即可解锁。等下次熄屏后再试一次。升级已有环境时，请为 WP7 重新构建 [Lumia 800 外设程序](lumia800.md)，为 WP8.0 重新生成 [9903 显示表](lumia820.md#还原零售磁盘)。

## 启动客体和查看画面

Lumia 800 指南还包含 CERF 外设的构建步骤。另两种 ARM 客体直接使用上面构建的 QEMU。[Lumia 800](lumia800.md) · [FLUID8660 build 9513](qcdx-9513.md) · [Lumia 820](lumia820.md)

启动器会打印会话目录，其中包含 `qmp.sock`。另开终端，进入仓库根目录，将 `run` 改为实际会话目录。`480 × 800` 触屏的横纵坐标范围分别为 `0..479` 和 `0..799`。为 `shot` 指定 `home.png` 之类的文件名，截图会保存到 `$run` 内。

等待 WP8 客体初始化 `qcdx` 显示器后再截图。如果启动时 QEMU 报告 `qcdx` 尚无显示控制台，等显示器初始化后重试 `shot`。以下示例查询状态、保存截图、点击、向上滑动、发送 F2 按键事件并结束会话。

```sh
run="runs/9513-EXAMPLE"
python3 emulator/qmp.py "$run" status
python3 emulator/qmp.py "$run" shot home.png
python3 emulator/qmp.py "$run" tap 120 260
python3 emulator/qmp.py "$run" swipe 240 650 240 180
python3 emulator/qmp.py "$run" key f2
python3 emulator/qmp.py "$run" quit
```

对于窗口模式或 `--headless` 模式的 Lumia 800，将 `run` 设为该机型的会话目录。`status`、`tap`、`swipe`、`key`（含电源键 `f12`）和 `quit` 的用法相同。截图时选择主显示器。

```sh
python3 emulator/qmp.py "$run" shot home.png --device primary
```
