# Windows Phone on QEMU

[English](README.md) · 简体中文

在 Apple Silicon Mac 上运行 Nokia Lumia 800、Lumia 820 的零售系统，或 FLUID8660 的开发版系统。仓库提供 QEMU 补丁、固件准备工具和 macOS 启动器。运行系统需要自备有权使用的固件或 SDK 镜像。

| Lumia 800 · Windows Phone 7.8 | FLUID8660 · Windows Phone 8 | Lumia 820 · Windows Phone 8 |
| :---: | :---: | :---: |
| <a href="docs/screenshots/lumia800-8862-start.png"><img src="docs/screenshots/lumia800-8862-start.png" height="225" alt="Lumia 800 的简体中文磁贴主屏和底部三枚导航键"></a> | <a href="docs/screenshots/qcdx-9513-calculator.png"><img src="docs/screenshots/qcdx-9513-calculator.png" height="225" alt="在 build 9513 的计算器中输入 6 × 7 后显示 42"></a> | <a href="docs/screenshots/lumia820-9903-start.png"><img src="docs/screenshots/lumia820-9903-start.png" height="225" alt="香港版 Lumia 820 已配置磁盘上的繁体中文磁贴主屏"></a> |

[Tango 首次启动欢迎页](docs/screenshots/lumia800-8773-welcome.png) · [x86 SDK 磁贴主屏](docs/screenshots/sdk-x86-9903-start.png)

## 选择机型或镜像

| 机型或镜像 | Apple Silicon 上的实测情况 | 操作指南 |
| --- | --- | --- |
| Lumia 800 RM-801 · 7.5 Tango（8773）和 7.8（8862） | 两版零售内核均可进入首次设置和磁贴主屏，已验证触控、导航键、简体中文和保留 eMMC 的重启。图形界面使用独立的 CERF 外设进程。 | [Lumia 800 指南](docs/zh-CN/lumia800.md) |
| FLUID8660 / QCDX · 8.0.9513.258 | 可进入主屏、滑动应用列表并操作计算器。可选的导航服务支持返回和开始，Shell 已确认收到搜索请求，搜索页面仍待验证。 | [Build 9513 指南](docs/zh-CN/qcdx-9513.md) |
| Lumia 820 RM-825 · 8.0.9903.10 | 原始盘可进入首次设置，离线时会停在 Nokia 保固登记。在完成应用预装并启用 `SkipOOBE` 的磁盘上，已验证主屏、计算器和三枚导航键。部分 Adreno 绘制仍可能导致画面停止刷新。 | [Lumia 820 指南](docs/zh-CN/lumia820.md) |
| Lumia 820 RM-825 · 8.10.12393.890（Lumia Cyan） | 原始盘可离线完成首次设置并进入主屏。使用已配置磁盘在 Cocoa 中重启后可回到主屏。已实测打开应用列表、设置、计算器和通知中心。 | [Lumia Cyan 指南](docs/zh-CN/lumia820.md#windows-phone-81-lumia-cyan) |
| Windows Phone 8 SDK · x86 8.0.9903.10 | 使用通用 QEMU 的 PC 机型可进入 SDK 磁贴主屏。 | [SDK x86 指南](docs/zh-CN/sdk-x86.md) |

## 快速开始

如尚未安装 Apple 命令行开发工具，请先运行 `xcode-select --install`。要运行上述 ARM 客体，请从仓库根目录执行以下命令。构建器会下载五个固定版本的源码包。硬件测试无需手机固件或 Lumia 800 外设程序。[构建选项、Metal 与 QMP](docs/zh-CN/build.md)

```sh
brew install python@3.12 ninja pkgconf glib pixman libpng libslirp
python3.12 emulator/qemu/build.py /tmp/wp-qemu-build
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
python3.12 tests/touch.py
python3.12 tests/lumia800.py
python3.12 tests/tcg.py
```

按机型指南准备镜像。Lumia 800 还需要构建外设进程。之后可以在 `launchers/` 双击对应文件，也可以从终端运行。例如，启动 Lumia 800 的 Windows Phone 7.8 或 FLUID8660 的 build 9513，可分别使用以下命令。

```sh
./launchers/lumia800-wp78.command
./launchers/qcdx-9513.command
```

## 仓库结构

| 位置 | 内容 |
| --- | --- |
| [launchers/](launchers/) | 按机型命名的 macOS 启动器，包括 Lumia 800 内核探针和 9513 的 Metal 入口 |
| [emulator/](emulator/) | `qemu/` 存放构建器和补丁序列，`lumia800/`、`lumia820/` 和 `qcdx-9513/` 存放各自的机型代码，另有 WP8 共用启动器和 QMP 工具 |
| [docs/zh-CN/](docs/zh-CN/) · [docs/en/](docs/en/) · [docs/screenshots/](docs/screenshots/) | 中英文构建与机型指南，以及模拟器实测原图 |
| [tests/](tests/) | 启动器测试、文档检查和 QEMU 图形寄存器测试 |
| [licenses/](licenses/) | 第三方许可证和版权声明 |

本地固件放在 `guest/`，宿主程序放在 `runtime/`，会话磁盘与日志保存在 `runs/`。报告问题时，请附上客体构建号、macOS 版本、渲染模式和复现步骤，并摘录相关日志。

## 许可

项目自有脚本、测试、WP8 导航服务及文档采用 **GPL-2.0-or-later**。QEMU 补丁沿用各个上游文件的许可。Lumia 800 可选外设组件的使用范围和署名要求见 **CE Runtime Foundation License 1.1**。[GPL 正文](LICENSE) · [第三方来源与许可](docs/zh-CN/third-party.md)

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)
