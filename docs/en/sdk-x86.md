# Windows Phone 8 SDK · x86

[Project home](../../README.md) · [简体中文](../zh-CN/sdk-x86.md)

The x86 SDK image (`8.0.9903.10`) reaches Start on an Apple Silicon Mac using stock QEMU’s PC machine, IDE disk and standard VGA. The screenshot shows the 480 × 800 phone area at the top left of the VGA framebuffer.

<a href="../screenshots/sdk-x86-9903-start.png"><img src="../screenshots/sdk-x86-9903-start.png" height="300" alt="Red Windows Phone 8 SDK Start screen with the Fake GSM Network tile"></a>

## Boot the SDK image

From the repository root, run `mkdir -p guest/images`. Extract the WVGA `Flash.vhd` image from your Windows Phone 8.0 SDK into `guest/images/`, then run the following commands.

```sh
brew install qemu
qemu-system-i386 -machine pc -accel tcg,thread=multi -cpu max -smp 2 -m 1024 \
  -drive if=ide,format=vpc,file=guest/images/Flash.vhd,snapshot=on -boot c \
  -vga std -nic none -display cocoa
```

This starts a Cocoa window with two emulated CPUs and 1 GiB of RAM. Because it uses stock PC VGA rather than the custom phone window, the window is larger than the `480 × 800` phone region at the top left, and clicking inside grabs the host pointer (press **Ctrl+Alt+G** to release it). With `snapshot=on`, disk writes are temporary and are discarded when QEMU exits.

The ARM retail image of the same OS build has a separate boot procedure and custom display/touch stack. [Lumia 820 retail guide](lumia820.md)
