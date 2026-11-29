# 第三方来源与许可范围

本仓库自有的启动器、构建和提取脚本、测试、WP8 导航服务及文档采用 GNU General Public License 第 2 版或任何更新版本（GPL-2.0-or-later）。[GPL 正文](LICENSE)

| 组件 | 来源与适用范围 |
| --- | --- |
| QEMU | 基于 BlueRain-debug 的 `qemu-alpha` 提交 `821040b644bf0c78be398bff10cea0d8d243732a`。QEMU 整体为 GPLv2，具体文件保留各自声明。`patches/qemu/` 和 `tools/wp7-lumia800/` 下针对 QEMU 的补丁保留这些声明。AArch64 CSSC 修正来自 Jim MacArthur，Lumia 820 HID 适配基于 BlueRain-debug 的 Cypress 输入工作。[固定源码](https://github.com/BlueRain-debug/qemu-alpha/tree/821040b644bf0c78be398bff10cea0d8d243732a) · [QEMU 许可说明](https://www.qemu.org/docs/master/about/license.html) |
| QEMU 构建依赖 | 构建器按提交和 SHA-256 获取 DTC、keycodemapdb、Berkeley SoftFloat 和 TestFloat。QEMU 自带的 VGA BIOS 由构建器从上游源码包复制到本地运行目录。各依赖和 BIOS 保留原作者的许可。[源码锁](scripts/qemu-sources.lock) · [上游 BIOS 说明](https://github.com/BlueRain-debug/qemu-alpha/blob/821040b644bf0c78be398bff10cea0d8d243732a/pc-bios/README) |
| CE Runtime Foundation | Lumia 800 的独立外设进程使用 `libCerfCore` 提交 `6961cd1df1135bc08289a799ba8e5d027b42cc07` 及其固定子模块。`tools/wp7-lumia800/interface/cerf-hardware.patch` 以及 CERF 侧的 `peripherals.cpp`、`protocol.h` 随该组件按 CERF 1.1 条款提供。许可列出了允许的非商业等用途，并规定了发行和界面署名要求。QEMU 通过本地套接字与该进程通信。[完整许可及 Required Notice](licenses/CERF-1.1.txt) · [固定源码](https://github.com/gweslab/libCerfCore/tree/6961cd1df1135bc08289a799ba8e5d027b42cc07) · [上游依赖声明](https://github.com/gweslab/libCerfCore/blob/6961cd1df1135bc08289a799ba8e5d027b42cc07/THIRD_PARTY_NOTICES.md) |
| Windows Phone、Nokia Lumia 与 QCDX 客体材料 | 项目只提供从用户本地输入提取、校验和启动的工具。Windows Phone 镜像、FFU/ESCO、SDK、UEFI/NVRAM 和从设备固件派生的 ACPI 表均由使用者自行准备，并遵循各自的授权。 |

Cocoa 补丁涉及 Mike Kronenberg 的 MIT 许可显示驱动。两份 Lumia 800 补丁还涉及 LGPL-2.1-or-later 的 `target/arm/cpu.h` 和 `target/arm/tcg/translate-vfp.c`，原文件列出的版权人为 Fabrice Bellard、CodeSourcery、OpenedHand 与 Linaro。[Cocoa 原始版权与 MIT 许可](licenses/QEMU-Cocoa-MIT.txt) · [LGPL 2.1 正文](licenses/LGPL-2.1.txt)

Required Notice: Copyright 2019-2026 Yaroslav Kibysh. CE Runtime Foundation - https://cerf.cx

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)
