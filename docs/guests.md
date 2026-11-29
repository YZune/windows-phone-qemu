# 准备镜像并启动

所有路径相对于仓库根目录。`guest/` 保存自备固件和只读底盘，`runtime/` 保存宿主程序及可选的预配置写入层，`runs/` 保存磁盘变更、日志和本地 QMP 套接字。启动器会创建所需的运行目录。[构建宿主程序](build.md)

## Lumia 800 · Windows Phone 7

将自己的 **RM-801** 零售固件 ZIP 放入 `downloads/retail-wp7/`，按版本运行对应命令。提取器校验归档摘要、Nokia VPL 中的 ESCO CRC 和 NK 分区范围，输出目录须为新路径。`--keep-esco` 保留图形界面启动所需的 ESCO。

```sh
# 7.8 · 法国 059M405
python3.12 tools/wp7-lumia800/prepare.py \
  downloads/retail-wp7/RM801_059M405_1750.0823.8862.13110_040.zip \
  guest/firmware/lumia800-wp7 --keep-esco
./"Start WP7 Lumia 800.command"

# 7.5 Tango · 荷兰 059N6L4
python3.12 tools/wp7-lumia800/prepare.py \
  downloads/retail-wp7/RM801_059N6L4_1750.0805.8773.12220_004.zip \
  guest/firmware/lumia800-wp7-8773 \
  --archive-sha1 1ea4bd9897cdb71f7c8bb9638f4d92b7db9f5d57 --keep-esco
./"Start WP7.5 Tango Lumia 800.command"
```

图形启动会运行原版 Windows CE 的 NK 内核，QEMU 执行 ARM 指令，CERF 提供外设。7.8 默认使用 `runs/wp7-lumia800-retail/`，Tango 使用 `runs/wp7-lumia800-retail-8773/`。点击或拖动操作触屏，Esc 返回，F2 或 Home 回到开始页，F3 搜索，F12 切换电源键。两版的系统设置中都可选择简体中文并重启。

```sh
# 单独的首次设置会话；采集 5 秒、30 秒时的画面后退出
./"Start WP7 Lumia 800.command" --fresh --headless --capture-at 5 30

# 仅验证 7.8 内核引导，输出 TCG 检查点，无需 CERF 外设
./"Start WP7 Lumia 800 Probe.command" --seconds 6
```

## WP8 build 9513

从自己有权使用的 FLUID8660/QCDX `8.0.9513.258` 配套包中准备下列四个文件。该包沿用 `8070-M.vhd` 文件名。UEFI、NVRAM 和 ACPI 表请配套使用。

```text
guest/images/8070-M.vhd
guest/firmware/QEMU_EFI-qcdx.fd
guest/firmware/nvram.fd
guest/firmware/qcdx-8070.aml
```

```sh
shasum -a 256 -c docs/wp8-9513.sha256
./"Start WP8 9513.command"
```

启动器基于 VHD 创建临时写入层，可用鼠标操作 480×800 的触屏。启用导航服务时，启动器会优先选择 `runtime/wp8-9513-navigation-keys.qcow2` 并显示窗口底部三键。`--fresh` 可以从原始 VHD 启动。实验性 Metal 入口为 `Start WP8 9513 Metal.command`，需要先编译着色器。

### 可选的导航写入层

编译 `WP8Navigation.exe`。在 `runtime/` 下创建以原始 VHD 为后端的新 qcow2 层，再用支持 qcow2 写入及离线 Windows 注册表的工具编辑这个新层的 Windows 分区。以下创建命令仅用于首次准备。[编译导航服务](build.md#wp8-9513-的可选导航服务)

```sh
(cd runtime && test ! -e wp8-9513-navigation-keys.qcow2 && \
  ./qemu-img create -f qcow2 -F vpc -b ../guest/images/8070-M.vhd wp8-9513-navigation-keys.qcow2)
```

将可执行文件放入客体 `Windows\System32\WP8Navigation.exe`。在该分区 `Windows\System32\config\SYSTEM` hive 的 `ControlSet001\Services\WP8Navigation` 键中配置以下值。保存并关闭离线编辑器后启动 QEMU。

| 值名 | 注册表类型 | 数据 |
| --- | --- | --- |
| `Type` | DWORD | `0x10` |
| `Start` | DWORD | `2` |
| `ErrorControl` | DWORD | `1` |
| `ObjectName` | SZ | `LocalSystem` |
| `ImagePath` | EXPAND_SZ | `%SystemRoot%\System32\WP8Navigation.exe` |
| `DisplayName` | SZ | `Windows Phone emulator navigation keys` |

## Lumia 820 · Windows Phone 8 零售版

已验证的输入为香港 RM-825 `1232.2109.1242.1001` FFU，SHA-256 为 `dd9b599f79f8a042716d4695ec92191d1a0d11293883ef76deafe20361f5902c`。另外准备上一节列出的 QCDX UEFI 和 NVRAM，放在相同位置。Lumia 820 的 SSDT 从自己的 RM-825 磁盘生成。

```sh
brew install acpica
python3.12 tools/lumia820/unpack_ffu.py \
  downloads/RM825_1232.2109.1242.1001_RETAIL_apac_hong_kong_280_01_99634_prd_signed.ffu \
  guest/images/lumia820-stock.raw
python3.12 tools/lumia820/prepare_ssdt.py guest/images/lumia820-stock.raw \
  guest/firmware/rm825-9903-qcdx-input.aml
./"Start Lumia 820 Retail.command" --fresh
```

FFU 工具逐块核验 SHA-256 和主备 GPT，再输出只读稀疏磁盘。ACPI 工具验证原始 DSDT，然后用 `iasl` 编译适配显示、电源和触控的 SSDT。在 iASL 20260408 上生成的 AML SHA-256 为 `1569ec826a1806641201d6709191be6d19aacc707da668f9cac71f449aa805bd`。

原始盘会进入首次设置，已知联网保固步骤会阻止离线完成设置。若已有完成配置的本地磁盘层，可将其置于 `runtime/lumia820-configured.qcow2` 并保持后端磁盘可读。普通入口会在该层上继续派生本次会话，`--fresh` 则选择原始盘。`--headless` 适用于 QMP 检查，`--metal` 可用于比较实验性渲染效果。

## Windows Phone 8 SDK · x86 对照

已有 Windows Phone 8.0 SDK 的 `Flash.vhd` 时，可用通用 `qemu-system-i386` 的 PC、IDE 和标准 VGA 运行。项目早期在 Apple Silicon 上用这一配置验证过 `8.0.9903.10` 的磁贴主页。把镜像放入 `guest/images/Flash.vhd` 后运行以下命令。`snapshot=on` 将本次磁盘写入保存在临时层。

```sh
brew install qemu
qemu-system-i386 -machine pc -accel tcg,thread=multi -cpu max -smp 2 -m 1024 \
  -drive if=ide,format=vpc,file=guest/images/Flash.vhd,snapshot=on -boot c \
  -vga std -nic none -display cocoa
```

## QMP 截图与输入

启动器会打印运行目录。将下例的 `run` 设为对应路径，WP8 支持状态查询、截图、点击和滑动。

```sh
python3 tools/ui.py "$run" status
python3 tools/ui.py "$run" shot home.png
python3 tools/ui.py "$run" swipe 240 650 240 180
python3 tools/ui.py "$run" quit
```

Lumia 800 截图使用 `shot home.png --device primary`。
