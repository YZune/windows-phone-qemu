# 在 macOS 上构建

以下命令从仓库根目录运行，实测宿主为 Apple Silicon。需要 Apple Clang、macOS SDK 和 Python 3.11 或更新版本。`xcode-select --install` 可安装命令行开发工具。

## QEMU 和 qemu-img

```sh
brew install python@3.12 ninja pkgconf glib pixman libpng libslirp
python3.12 scripts/build_qemu.py /tmp/wp-qemu-build
```

构建器校验五个公开源码包的 SHA-256，依次应用补丁，并构建 `arm-softmmu`。输出为 `runtime/qemu-system-arm-wp`、`runtime/qemu-img` 和 `runtime/pc-bios/vgabios-stdvga.bin`。从不同机型入口运行时会选择相应的机器模型。QEMU 上游要求解压和编译路径不含空格或冒号，项目本身可以放在带空格的路径下。[固定源码](../scripts/qemu-sources.lock) · [补丁顺序](../patches/qemu/series)

重复执行同一命令会复用源码和 Ninja 构建目录。`--cache DIR` 可以指定已有的源码包目录，包名形式为 `仓库名-提交前十位.tar.gz`。`--runtime DIR` 可将运行文件安装到指定目录。若修改了补丁，可指定新的构建目录验证。

Metal 模式需要完整 Xcode 和其中的 Metal Toolchain。用 `xcrun -sdk macosx --find metal` 检查工具是否可用，然后重新执行构建命令并加上 `--metal`。如果系统默认采用 Command Line Tools，可只为本次构建选择 Xcode。

```sh
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
  python3.12 scripts/build_qemu.py /tmp/wp-qemu-build --metal
```

## Lumia 800 图形界面的外设进程

`libCerfCore` 在独立进程中提供显示、触控、中断和存储。命令使用 CMake 3.25+、Ninja、nlohmann-json 和 libslirp 4.9+。内核探针和两种 WP8 入口可直接使用上一节的 QEMU。[CERF 用途与署名条款](../licenses/CERF-1.1.txt)

```sh
brew install cmake ninja nlohmann-json libslirp
repo="$PWD"
work=$(mktemp -d /tmp/wp-cerf.XXXXXX)
git clone --no-checkout https://github.com/gweslab/libCerfCore.git "$work/core"
git -C "$work/core" checkout --detach 6961cd1df1135bc08289a799ba8e5d027b42cc07
git -C "$work/core" submodule update --init --recursive
git -C "$work/core" apply "$repo/tools/wp7-lumia800/interface/cerf-hardware.patch"
cmake -S "$repo/tools/wp7-lumia800/interface" -B "$work/obj" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCERF_SOURCE_DIR="$work/core" \
  -DCMAKE_PREFIX_PATH="$(brew --prefix nlohmann-json);$(brew --prefix libslirp)"
cmake --build "$work/obj"
cmake --install "$work/obj" --prefix "$repo/runtime/wp7-lumia800-peripherals"
```

安装目录中的 `cerf-peripherals` 与 `db.json` 必须来自同一次构建。启动器在此目录下关联每个会话的数据盘。Cocoa 窗口的 **QEMU → About QEMU** 可以查看 CERF 署名。

## WP8 9513 的可选导航服务

```sh
brew install llvm lld
sh tools/wp8-navigation/build.sh build/WP8Navigation.exe
```

该服务为 ARMv7 Thumb 可执行文件。可以用 `WP8_LLVM_BIN` 指定带有 Clang 和 LLVM 导入库工具的目录，或使用已安装的 DevEco Studio LLVM。`lld-link` 负责链接。服务的安装位置和磁盘写入层见机型说明。[9513 客体配置](guests.md#wp8-build-9513)

## 无固件验证

```sh
runtime/qemu-system-arm-wp --version
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
```

两项 qtest 直接读写虚拟设备寄存器，分别覆盖 MDP4 显示提交和 Adreno 225 上下文切换。可用 `WP8_TEST_QEMU` 指向其他待测的宿主构建。
