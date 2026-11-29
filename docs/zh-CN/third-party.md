# 第三方来源与许可

[项目首页](../../README.zh-CN.md) · [English](../en/third-party.md)

项目自有的启动器、构建与提取脚本、测试、WP8 导航服务及文档采用 GNU General Public License 第 2 版或任何更新版本（**GPL-2.0-or-later**）。[GPL 正文](../../LICENSE)

## QEMU 与构建依赖

ARM 模拟器基于 BlueRain-debug 的 `qemu-alpha`，固定提交为 `821040b644bf0c78be398bff10cea0d8d243732a`。QEMU 整体采用 GPLv2，各个文件保留自己的声明。`emulator/qemu/patches/` 中的补丁遵循所修改文件的许可。AArch64 CSSC 修正出自 Jim MacArthur，Lumia 820 HID 适配基于 BlueRain-debug 的 Cypress 输入工作。[固定版本源码](https://github.com/BlueRain-debug/qemu-alpha/tree/821040b644bf0c78be398bff10cea0d8d243732a) · [QEMU 许可说明](https://www.qemu.org/docs/master/about/license.html)

Cocoa 补丁涉及 Mike Kronenberg 的 MIT 许可显示驱动。Lumia 800 补丁还涉及使用 LGPL-2.1-or-later 的 `target/arm/cpu.h` 和 `target/arm/tcg/translate-vfp.c`，原文件列出的版权人为 Fabrice Bellard、CodeSourcery、OpenedHand 和 Linaro。[Cocoa 原始版权与 MIT 许可](../../licenses/QEMU-Cocoa-MIT.txt) · [LGPL 2.1 正文](../../licenses/LGPL-2.1.txt)

构建器按固定提交获取 DTC、keycodemapdb、Berkeley SoftFloat 和 TestFloat，并校验各归档的摘要。标准 VGA BIOS 由构建器从 QEMU 源码包复制到本地运行目录。这些依赖和 BIOS 保留上游许可。[源码版本与摘要](../../emulator/qemu/sources.lock) · [上游 BIOS 说明](https://github.com/BlueRain-debug/qemu-alpha/blob/821040b644bf0c78be398bff10cea0d8d243732a/pc-bios/README)

## CE Runtime Foundation

Lumia 800 的可选外设进程使用 `libCerfCore` 提交 `6961cd1df1135bc08289a799ba8e5d027b42cc07` 及其固定子模块。`emulator/lumia800/peripherals/` 下的 `cerf-hardware.patch`、`peripherals.cpp` 和 `protocol.h` 随该组件按 CE Runtime Foundation License 1.1 提供。QEMU 通过本地套接字与它通信。该许可规定了包括非商业用途在内的使用范围，以及分发声明和界面署名要求。[CERF 1.1 正文及 Required Notice](../../licenses/CERF-1.1.txt) · [固定版本源码](https://github.com/gweslab/libCerfCore/tree/6961cd1df1135bc08289a799ba8e5d027b42cc07) · [上游依赖声明](https://github.com/gweslab/libCerfCore/blob/6961cd1df1135bc08289a799ba8e5d027b42cc07/THIRD_PARTY_NOTICES.md)

Required Notice: Copyright 2019-2026 Yaroslav Kibysh. CE Runtime Foundation - https://cerf.cx

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)

## 客体镜像与运行截图

使用者自行准备有权使用的 Windows Phone 镜像、Nokia FFU/ESCO、SDK、QCDX UEFI/NVRAM 和从固件派生的 ACPI 表。这些材料遵循各自的授权。文档中的截图取自模拟器运行过程，画面中的 Windows Phone 与 Nokia 界面素材、名称和标识归各自权利人。[运行截图](../screenshots/)
