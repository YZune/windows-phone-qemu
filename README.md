# Windows Phone on QEMU

在 Apple Silicon Mac 上，用 QEMU 的 ARM 软件模拟器运行 Lumia 800 的 Windows Phone 7.5 / 7.8，以及两种 Windows Phone 8 镜像。仓库提供机型补丁、macOS 启动器、固件提取工具和硬件回归测试。运行系统需要自行准备有权使用的镜像。

| 机型或镜像 | 系统版本 | 已观察到的行为 |
| --- | --- | --- |
| Nokia Lumia 800 RM-801 | 7.5 Tango · 8773、7.8 · 8862 | 从零售内核进入首次设置和磁贴主屏。两版都验证过简体中文、触控、导航键和保留 eMMC 的原窗口重启。图形界面需要独立的 CERF 外设进程。 |
| FLUID8660 / QCDX | 8.0.9513.258 | 可进入主屏、滑动应用列表和操作计算器。导航适配层验证过返回和开始，搜索键请求得到 Shell 确认，搜索页面仍待验证。 |
| Nokia Lumia 820 RM-825 | 8.0.9903.10 | 原始盘可进入首次设置。已完成配置的磁盘实测可进入主屏和计算器。离线首启会停在 Nokia 保固步骤，部分 Adreno 绘制仍可能导致画面停更。 |

## 开始使用

先在仓库根目录构建宿主程序。下面的两项图形寄存器测试可以在没有手机镜像时运行。

```sh
brew install python@3.12 ninja pkgconf glib pixman libpng libslirp
python3.12 scripts/build_qemu.py /tmp/wp-qemu-build
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
```

选择目标机型，按说明准备固件。Lumia 800 图形界面还需要构建外设进程。完成后可双击对应的 `.command`，也可以在终端运行。[构建说明](docs/build.md) · [各机型的镜像与启动步骤](docs/guests.md)

```sh
./"Start WP7.5 Tango Lumia 800.command"
./"Start WP7 Lumia 800.command"
./"Start WP8 9513.command"
./"Start Lumia 820 Retail.command"
```

Lumia 800 默认复用各自的 eMMC，`--fresh` 可单独体验首次设置。WP8 ARM 启动器每次创建新的 qcow2 写入层和 NVRAM 副本，并打印本次运行目录。两种 WP8 ARM 配置默认使用软件渲染，Metal 可按需构建和启用。持有 Windows Phone 8 SDK 的读者也可以用通用 QEMU 运行 x86 对照镜像。[SDK x86 运行步骤](docs/guests.md#windows-phone-8-sdk--x86-对照)

## 项目结构

| 目录 | 内容 |
| --- | --- |
| `patches/qemu/`、`scripts/` | QEMU 补丁应用顺序、上游版本与 SHA-256、构建入口 |
| `tools/wp7-lumia800/` | 固件提取、内核探针、Lumia 800 机型补丁、QEMU 与 CERF 外设接口 |
| `tools/lumia820/` | 将 RM-825 FFU 还原为磁盘，从该磁盘生成虚拟机的 ACPI 表 |
| `tools/wp8/`、`tools/wp8-navigation/` | WP8 启动器和 9513 客体的 ARM 导航服务 |
| `tools/ui.py`、`tests/` | QMP 截图与输入工具、无需客体系统的 QEMU 回归测试 |

提交问题时，请写明机型、系统构建号、宿主 macOS 版本、渲染模式和复现步骤。涉及 GPU 寄存器的改动可用 `tests/` 中的 qtest 验证。公开日志请只摘录相关部分，磁盘写入层和完整运行目录可能含有个人设置。

## 许可

项目自有脚本和文档采用 **GPL-2.0-or-later**。QEMU 补丁遵循对应上游文件的许可。Lumia 800 图形界面用到的 CERF 外设组件受 **CE Runtime Foundation License 1.1** 的用途限制，商业用途需向其权利人另行取得授权。手机系统、厂商固件和 SDK 的权利归各自权利人。[GPL 正文](LICENSE) · [第三方来源与许可范围](THIRD_PARTY.md)

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)
