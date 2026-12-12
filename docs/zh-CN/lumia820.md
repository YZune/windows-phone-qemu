# Nokia Lumia 820（RM-825）· Windows Phone 8 与 8.1 零售版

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
  guest/firmware/rm825-9903-qcdx-panel.aml
./launchers/lumia820.command --fresh
```

用 iASL `20260408` 生成的 AML，其 SHA-256 为 `b3a68604039f57001d9c12936f12065fe183c23edbd6063527f17d720986ca1e`。

已有原始磁盘时，重新构建 QEMU 后只需执行上面的 `prepare_ssdt.py` 命令。新表让主显示控制器保持供电，手机仍能正常熄屏和锁屏。启动器和 XAP 安装器优先使用新表。只装有旧版 `rm825-9903-qcdx-input.aml` 时仍可启动，但测试中使用旧表第二次唤醒失败。Cyan 使用自己的表。

## 启动已配置的磁盘与操作方式

离线首次设置会在完成应用预装（`PrepinCompleted=1`）后停在 Nokia 保固页面。到达该页面后，保留 `--fresh` 会话中的 `disk.qcow2`。关闭客体后，用离线编辑工具打开写入层中的 MainOS NTFS 分区，将 `Windows\System32\config\SOFTWARE` 的 `Microsoft\Shell\Oobe` 下名为 `SkipOOBE` 的 DWORD 值设为 `1`。实测按此设置准备的磁盘可启动到磁贴主屏。

将已配置的写入层放在 `runtime/lumia820-configured.qcow2`，并让它引用的后端磁盘保留在原路径。[离线磁盘编辑工具](qcdx-9513.md#离线编辑写入层)

```sh
./launchers/lumia820.command
```

在 `480 × 800` 的模拟触屏上点击、拖动，或用触控板双指滑动。`--fresh` 和已配置会话的 Cocoa 窗口均显示三枚导航键，按键由客体内置的 HID-over-I²C 驱动处理。**Esc** 返回，**F2** 打开开始页，**F3** 打开搜索页。

两个零售版都可用 **F12**（或 **Fn+F12**）模拟电源键。自动熄屏后的第一次触摸只用来唤醒手机。松手并等锁屏画面出现后，再上滑解锁。在使用新显示表的已配置 9903 磁盘上，连续三次自动熄屏后都能唤醒并解锁。

在窗口模式下，两个版本的虚拟时钟都跟随主机时间。对已配置的 9903 磁盘，`--headless` 和 XAP 安装器仍使用 `-icount shift=2`。

每次启动都会在 `runs/` 下创建独立写入层和 NVRAM 副本。使用 `--fresh` 时，新写入层基于 `guest/images/lumia820-stock.raw`。可传 `--disk <path>` 指定自定义已配置磁盘或写入层，`--headless` 用于 QMP 检查，编译着色器后可加 `--metal` 尝试实验性渲染。[可选 Metal 渲染](build.md#windows-phone-8-的可选-metal-渲染) · [QMP 命令](build.md#启动客体和查看画面)

## 安装自编译 XAP 应用（WP 8.0）

请使用已配置的 Lumia 820 `8.0.9903.10` 磁盘，以及 1 至 32 个可信、自编译且 ProductID 互不重复的 WP 7.1 或 WP 8.0 XAP。安装器会核验 9903 原始 DSDT，在私有副本上操作，输入盘及各级后端镜像保持不变。每次输出都必须使用 `guest/` 以外的**新** `.qcow2` 路径。启动器会用 `qemu-img` 检测实际磁盘格式。

请安装 Python 3.11 以上版本、带有 `lld-link` 的 LLVM、`libhivex` 以及 `ntfsfix`、`ntfscp`、`ntfscat` 三个 NTFS 工具。安装器默认在临时目录构建 ARMv7 部署服务。可设置 `WP8_LLVM_BIN` 选择工具链，或用 `--deployer` 指定由当前源码构建的模板。如依赖位于 `/opt/homebrew` 和 `/usr/local` 以外，请使用 `--hivex-lib` 和 `--ntfs-bin`，或设置 `WP8_HIVEX_LIB` 和 `WP8_NTFS_BIN`。指定路径无效时安装会中止。

```sh
python3.12 emulator/lumia820/install_xap.py \
  --disk runtime/lumia820-configured.qcow2 \
  --output runtime/lumia820-dev.qcow2 \
  path/to/MyApp.xap
./launchers/lumia820.command --disk runtime/lumia820-dev.qcow2
```

**输出盘仅供离线开发使用。** 盘内启用了 BCD 的 `nointegritychecks` 和 `testsigning`，设置了 `DeveloperUnlockState=1`，并注册了高权限服务 `WP8XapDeployer`。宿主机把每个包的清单 ProductID 和 SHA-256 绑定到本批次。部署服务核对暂存副本后，仅向 `PacManSvc` 提交这些包，保留公共文档目录内的其他 XAP。批次日志用于防止重启时重复执行。

安装器会无头启动客体，默认最多等待 120 秒。启动较慢或一次安装多个包时可用 `--timeout` 延长超时。安装器核对本批次日志并逐个比对已安装的清单与输入包中的清单后，才会生成输出盘。使用 `--stage-only` 会输出带有待处理请求的磁盘。基于该盘新建的每个会话都会在首次启动时处理请求，跳过宿主机验证。

在 `8.0.9903.10` 实测中，自编译的 WP 8.0 XAP（`Pocket Counter`）与 WP 7.1 XAP（`Diag Counter`）均在单次离线部署中安装成功，冷启动后仍保留在应用列表中，可正常打开 Silverlight 界面并响应触控点击（计数 `0` → `1` → `2`）。

<a href="../screenshots/lumia820-9903-xap.png"><img src="../screenshots/lumia820-9903-xap.png" height="300" alt="自编译的 Pocket Counter XAP 在 Lumia 820 WP 8.0 上运行并点击两次按钮后显示 2"></a>

## Windows Phone 8.1 Lumia Cyan

使用香港零售版 RM-825 `3051.50009.1424.0007` FFU，产品代码为 `059Q862`。系统版本为 `8.10.12393.890`。该 FFU 的 SHA-256 为 `d1e3f1937fed612dfd150e977e438bb3f4b08c40a7c34bb81504ed429998888b`。按当前补丁序列构建 QEMU，沿用上文的 QCDX UEFI 和 NVRAM。[构建 QEMU](build.md) · [微软 Lumia Cyan 发布公告](https://blogs.windows.com/devices/2014/07/15/lumia-cyan-update/)

安装 `acpica`，将 FFU 放入 `downloads/retail-wp81/`，再从仓库根目录执行以下命令。SSDT 由这份固件自己的 DSDT 生成。

```sh
python3.12 emulator/lumia820/unpack_ffu.py \
  downloads/retail-wp81/RM825_3051.50009.1424.0007_RETAIL_apac_hong_kong_210_07_442716_prd_signed.ffu \
  guest/images/lumia820-wp81-stock.raw
python3.12 emulator/lumia820/prepare_ssdt.py guest/images/lumia820-wp81-stock.raw \
  guest/firmware/rm825-12393-qcdx-input.aml
./launchers/lumia820-wp81.command --fresh
```

首次启动会写入刷机后的初始化标记，并自动重启一次。在设置中跳过 Wi-Fi，选择稍后登录 Microsoft 帐户，并保持会话运行直到预装应用安装完成。最后询问是否开启行动数据时选择「否」，即可离线进入主屏。

<a href="../screenshots/lumia820-12393-start.png"><img src="../screenshots/lumia820-12393-start.png" height="300" alt="离线完成 Lumia Cyan 首次设置后的繁体中文磁贴主屏"></a>

如需复用设置，关闭客体后将会话的 `disk.qcow2` 复制到 `runtime/lumia820-wp81-configured.qcow2`，并让它引用的后端磁盘保留在原路径。之后用 `./launchers/lumia820-wp81.command` 启动时，会在已配置磁盘之上创建新的写入层。两种磁盘均启用 SDHCI DMA 和实时 TCG。会话写入层和 NVRAM 副本位于 `runs/820-wp81-*/guest/`。

默认的软件渲染和实验性 `--metal` 模式均从已配置磁盘进入了主屏。两种模式都能通过触控打开应用列表和计算器，输入 `6 × 7` 后显示 `42`。**Esc** 可返回应用列表，**F2** 可回到主屏。离线测试中，**F3** 显示了搜索载入画面。

在已配置的 Cyan 磁盘上，实测空闲约一分钟后屏幕自动熄灭。轻点一次出现锁屏画面。解锁后可滑动打开应用列表，再按 **F2** 回到主屏。
