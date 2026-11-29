# Nokia Lumia 820（RM-825）· Windows Phone 8 零售版

[项目首页](../../README.zh-CN.md) · [English](../en/lumia820.md)

香港零售版 `8.0.9903.10` 可进入首次设置，离线时会停在 Nokia 保固步骤。下图是用**已完成配置的本地磁盘**启动后得到的繁体中文磁贴主屏；同一磁盘已实测运行计算器并使用底部三枚导航键。部分 Adreno 绘制操作仍可能使画面停止刷新。

<a href="../screenshots/lumia820-9903-start.png"><img src="../screenshots/lumia820-9903-start.png" height="300" alt="已完成配置的 Lumia 820 上显示繁体中文磁贴和底部三枚导航键"></a>

## 还原零售磁盘

先构建共用的 ARM 模拟器，再准备有权使用的 RM-825 `1232.2109.1242.1001` FFU。实测香港版 FFU 的 SHA-256 为 `dd9b599f79f8a042716d4695ec92191d1a0d11293883ef76deafe20361f5902c`。运行 `mkdir -p downloads guest/firmware`，把 FFU 放入 `downloads/`，再从自备的 FLUID8660 / QCDX 镜像包中取出 `guest/firmware/QEMU_EFI-qcdx.fd` 和 `guest/firmware/nvram.fd`（对应 `guest.sha256` 中的两项固件摘要）。[构建 QEMU](build.md) · [Build 9513 指南](qcdx-9513.md) · [QCDX 文件摘要](../../emulator/qcdx-9513/guest.sha256)

在仓库根目录运行以下命令。解包工具逐块验证 FFU 的摘要，校验主备两份 GPT 后输出只读稀疏磁盘。ACPI 工具从磁盘读取并验证原始 DSDT，再用 `iasl` 编译适配显示、电源和触控的 SSDT。首次提取需要使用新的输出路径。

```sh
brew install acpica
python3.12 emulator/lumia820/unpack_ffu.py \
  downloads/RM825_1232.2109.1242.1001_RETAIL_apac_hong_kong_280_01_99634_prd_signed.ffu \
  guest/images/lumia820-stock.raw
python3.12 emulator/lumia820/prepare_ssdt.py guest/images/lumia820-stock.raw \
  guest/firmware/rm825-9903-qcdx-input.aml
./launchers/lumia820.command --fresh
```

用 iASL `20260408` 生成的 AML，其 SHA-256 为 `1569ec826a1806641201d6709191be6d19aacc707da668f9cac71f449aa805bd`。

## 启动已配置的磁盘与操作方式

离线首次设置会在完成应用预装（`PrepinCompleted=1`）后停在 Nokia 保固页面。到达该页面后，保留 `--fresh` 会话中的 `disk.qcow2`。关闭客体后，用离线编辑工具打开写入层中的 MainOS NTFS 分区，将 `Windows\System32\config\SOFTWARE` 的 `Microsoft\Shell\Oobe` 下名为 `SkipOOBE` 的 DWORD 值设为 `1`。实测按此设置准备的磁盘可启动到磁贴主屏。

将已配置的写入层放在 `runtime/lumia820-configured.qcow2`，并让它引用的后端磁盘保留在原路径。[离线磁盘编辑工具](qcdx-9513.md#离线编辑写入层)

```sh
./launchers/lumia820.command
```

用鼠标点击或拖动 `480 × 800` 的模拟触屏。`--fresh` 和已配置会话的 Cocoa 窗口均显示三枚导航键，按键由客体内置的 HID-over-I²C 驱动处理。**Esc** 返回，**F2** 打开开始页，**F3** 打开搜索页。

每次启动都会在 `runs/` 下创建独立写入层和 NVRAM 副本。使用 `--fresh` 时，新写入层基于 `guest/images/lumia820-stock.raw`。`--headless` 用于 QMP 检查，编译着色器后可加 `--metal` 尝试实验性渲染。[可选 Metal 渲染](build.md#windows-phone-8-的可选-metal-渲染) · [QMP 命令](build.md#启动客体和查看画面)
