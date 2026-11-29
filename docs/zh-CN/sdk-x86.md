# Windows Phone 8 SDK · x86

[项目首页](../../README.zh-CN.md) · [English](../en/sdk-x86.md)

SDK 的 x86 镜像 `8.0.9903.10` 可以在 Apple Silicon Mac 上通过通用 QEMU 的 PC 机型、IDE 磁盘和标准 VGA 进入主屏。下图截取了 VGA 帧缓冲左上角 480 × 800 的手机画面。

<a href="../screenshots/sdk-x86-9903-start.png"><img src="../screenshots/sdk-x86-9903-start.png" height="300" alt="红色的 Windows Phone 8 SDK 磁贴主屏，左上角为 Fake GSM Network 磁贴"></a>

## 启动 SDK 镜像

在仓库根目录运行 `mkdir -p guest/images`。从自备的 Windows Phone 8.0 SDK 中提取 WVGA 规格的 `Flash.vhd` 放入 `guest/images/`，再运行以下命令。

```sh
brew install qemu
qemu-system-i386 -machine pc -accel tcg,thread=multi -cpu max -smp 2 -m 1024 \
  -drive if=ide,format=vpc,file=guest/images/Flash.vhd,snapshot=on -boot c \
  -vga std -nic none -display cocoa
```

QEMU 将使用两个模拟 CPU 和 1 GiB 内存，在 Cocoa 窗口中启动。由于直接使用通用 PC 标准 VGA（而非定制的手机窗口），窗口尺寸大于左上角 `480 × 800` 的手机画面，点击窗口内部会捕获宿主鼠标光标（按 **Ctrl+Alt+G** 释放）。`snapshot=on` 会将磁盘写入放在临时层，退出 QEMU 时丢弃本次变更。

同一系统构建号的 ARM 零售版使用独立的启动步骤与定制显示、触控模拟。[Lumia 820 零售版指南](lumia820.md)
