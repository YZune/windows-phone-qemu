"""Exercise the public launch commands without guest firmware or a window."""
# SPDX-License-Identifier: GPL-2.0-or-later
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from emulator import qmp

ROOT = Path(__file__).resolve().parents[1]


class InputTests(unittest.TestCase):
    def test_qmp_preserves_every_phone_pixel(self):
        for limit in (479, 799):
            with self.subTest(limit=limit):
                values = [qmp.absolute_axis(i, limit) for i in range(limit + 1)]
                self.assertEqual((values[0], values[-1]), (0, 32767))
                # Both Lumia controllers use QEMU's integer scaling.
                self.assertEqual([x * limit // 32767 for x in values], list(range(limit + 1)))


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project with spaces"
        self.root.mkdir()
        shutil.copytree(ROOT / "launchers", self.root / "launchers")
        for name in ("launch_wp8.py", "lumia800/launch.py", "lumia800/probe.py"):
            dest = self.root / "emulator" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / "emulator" / name, dest)

    def invoke(self, name, *args, check=True):
        return subprocess.run([self.root / "launchers" / name, *args], cwd=self.root.parent, text=True,
                              capture_output=True, check=check, timeout=10)

    def test_help_and_missing_inputs(self):
        entries = {"lumia800-wp78", "lumia800-tango", "lumia800-probe", "lumia820", "lumia820-wp81",
                   "qcdx-9513", "qcdx-9513-metal"}
        self.assertEqual({p.stem for p in (self.root / "launchers").glob("*.command")}, entries)
        for name in sorted(entries):
            with self.subTest(launcher=name):
                self.assertIn("usage:", self.invoke(name + ".command", "--help").stdout)
                result = self.invoke(name + ".command", check=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn("缺少", result.stderr)
                self.assertIn(str(self.root / "runtime/qemu-system-arm-wp"), result.stderr)
                self.assertFalse((self.root / "runs").exists())

    def test_lumia800_launchers_select_their_firmware(self):
        for name in ("qemu-system-arm-wp", "wp7-lumia800-peripherals/cerf-peripherals",
                     "wp7-lumia800-peripherals/db.json"):
            path = self.root / "runtime" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for entry, folder in (("lumia800-wp78", "lumia800-wp7"), ("lumia800-tango", "lumia800-wp7-8773")):
            with self.subTest(entry=entry):
                result = self.invoke(entry + ".command", check=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn(str(self.root / "guest/firmware" / folder / "boot.esco"), result.stderr)

    def test_lumia800_saved_window_timing(self):
        for name in ("qemu-system-arm-wp", "wp7-lumia800-peripherals/cerf-peripherals",
                     "wp7-lumia800-peripherals/db.json"):
            path = self.root / "runtime" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for suffix in ("", "-8773"):
            rom = self.root / "guest/firmware" / ("lumia800-wp7" + suffix)
            rom.mkdir(parents=True)
            for file in ("boot.esco", "userdata-erase.esco", "handoff.bin"):
                (rom / file).touch()
            saved = self.root / "runs" / ("wp7-lumia800-retail" + suffix)
            saved.mkdir(parents=True)
            (saved / "emmc.img").touch()
        # Stop at the launch boundary, before opening the peripheral socket.
        capture = ("import launch; launch.launch = lambda run, display, shift, *rest: "
                   "print(display, shift); launch.main()")
        for build, opts, expected in [
            ("8773", (), "cocoa 3"),
            ("8773", ("--headless",), "none 4"),
            ("8773", ("--fresh",), "cocoa 4"),
            ("8773", ("--icount-shift", "0"), "cocoa 0"),
            ("8862", (), "cocoa 3"),
            ("8862", ("--headless",), "none 4"),
            ("8862", ("--fresh",), "cocoa 4"),
            ("8862", ("--icount-shift", "4"), "cocoa 4"),
        ]:
            with self.subTest(build=build, opts=opts):
                result = subprocess.run([sys.executable, "-c", capture, "--os-build", build, *opts],
                                        cwd=self.root / "emulator/lumia800", capture_output=True,
                                        text=True, check=True, timeout=10)
                self.assertEqual(result.stdout.splitlines()[-1], expected)

    def install_wp8_fixtures(self):
        for name in ("runtime/pc-bios/vgabios-stdvga.bin", "guest/firmware/QEMU_EFI-qcdx.fd",
                     "guest/firmware/qcdx-8070.aml", "guest/firmware/rm825-9903-qcdx-input.aml",
                     "guest/firmware/nvram.fd", "guest/images/8070-M.vhd", "guest/images/lumia820-stock.raw"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.touch()
        # Record the arguments at the same process boundary as the actual tools.
        tools = {
            "qemu-img": """from pathlib import Path
disk = Path(sys.argv[-1])
if sys.argv[1:3] == ["info", "--output=json"]:
    print(disk.read_text())
else:
    assert sys.argv[1] == "create"
    disk.write_text(json.dumps(sys.argv[1:]))""",
            "qemu-system-arm-wp": """if sys.argv[1:] == ["-device", "usb-tablet,help"]:
    if not os.environ.get("TEST_LEGACY_TABLET"):
        print("  windows-phone=<bool>   - on/off (default: off)")
else:
    print(json.dumps([sys.argv[1:], os.environ.get("WP8_COCOA_NAVIGATION")]))""",
        }
        for name, code in tools.items():
            path = self.root / "runtime" / name
            path.write_text("#!/usr/bin/env python3\nimport json, os, sys\n" + code + "\n")
            path.chmod(0o755)

    def session(self, name, disk_copy, *args):
        lines = self.invoke(name, *args).stdout.splitlines()
        directory = Path(lines[0])
        qemu, navigation = json.loads(lines[-1])
        image = json.loads((directory / disk_copy).read_text())
        self.assertTrue((directory / "nvram.fd").is_file())
        return qemu, navigation, image[image.index("-F") + 1], Path(image[image.index("-b") + 1])

    def test_9513_vhd_and_optional_navigation(self):
        self.install_wp8_fixtures()
        entry = "qcdx-9513.command"
        qemu, navigation, fmt, base = self.session(entry, "sd.qcow2")
        self.assertEqual((fmt, base.name, navigation), ("vpc", "8070-M.vhd", None))
        self.assertIn("cocoa,show-cursor=on", qemu)
        self.assertNotIn("-icount", qemu)
        tablet = "usb-tablet,id=pointer,port=2,msos-desc=off"
        self.assertIn(tablet + ",windows-phone=on", qemu)
        with patch.dict(os.environ, TEST_LEGACY_TABLET="1"):
            older, *_ = self.session(entry, "sd.qcow2")
            self.assertIn(tablet, older)
        self.assertFalse(any("gpu-chip-id" in arg for arg in qemu))
        overlay = self.root / "runtime/wp8-9513-navigation-keys.qcow2"
        overlay.touch()
        (self.root / "runtime/pc-bios/qcom-adreno-a2xx.metallib").touch()
        for launcher in (entry, "qcdx-9513-metal.command"):
            with self.subTest(launcher=launcher):
                qemu, navigation, fmt, base = self.session(launcher, "sd.qcow2")
                self.assertEqual((fmt, base, navigation), ("qcow2", overlay, "1"))
                self.assertIn(tablet + ",windows-phone=on", qemu)
                self.assertNotIn("-icount", qemu)
        qemu, _, fmt, _ = self.session("qcdx-9513-metal.command", "sd.qcow2", "--fresh", "--headless")
        self.assertEqual((fmt, qemu[qemu.index("-display") + 1]), ("vpc", "none"))
        self.assertIn("qcom-mdp4-probe.metal=on", qemu)

    def test_sd_dma_defaults_and_profile_overrides(self):
        self.install_wp8_fixtures()
        with patch.dict(os.environ):
            for key in ("WP8_SD_DMA", "WP8_RETAIL_SD_DMA"):
                os.environ.pop(key, None)
            for entry, image, key in (("qcdx-9513.command", "sd.qcow2", "WP8_SD_DMA"),
                                      ("lumia820.command", "disk.qcow2", "WP8_RETAIL_SD_DMA")):
                with self.subTest(entry=entry):
                    qemu, *_ = self.session(entry, image)
                    self.assertIn("winrt-sdhci-dma=on", qemu[qemu.index("-M") + 1].split(","))
                    os.environ[key] = "off"
                    qemu, *_ = self.session(entry, image)
                    self.assertIn("winrt-sdhci-dma=off", qemu[qemu.index("-M") + 1].split(","))

    def test_820_prefers_panel_ssdt_with_legacy_fallback(self):
        self.install_wp8_fixtures()
        firmware = self.root / "guest/firmware"
        legacy = firmware / "rm825-9903-qcdx-input.aml"
        panel = firmware / "rm825-9903-qcdx-panel.aml"
        for expected in (legacy, panel):
            with self.subTest(ssdt=expected):
                expected.touch()
                qemu, *_ = self.session("lumia820.command", "disk.qcow2")
                self.assertIn(f"winrt-qcdx-ssdt={expected}", qemu[qemu.index("-M") + 1].split(","))

    def test_820_stock_and_configured_disks(self):
        self.install_wp8_fixtures()
        entry = "lumia820.command"
        overlay = self.root / "runtime/lumia820-configured.qcow2"
        overlay.touch()
        qemu, navigation, fmt, base = self.session(entry, "disk.qcow2")
        self.assertEqual((fmt, base, navigation), ("qcow2", overlay, "retail"))
        self.assertNotIn("-icount", qemu)
        self.assertIn("qcom-mdp4-probe.gpu-chip-id=0x02020005", qemu)
        custom = self.root / "runtime/custom dev disk.qcow2"
        custom.write_text(json.dumps({"format": "qcow2"}))
        qemu, navigation, fmt, base = self.session(entry, "disk.qcow2", "--disk", str(custom))
        self.assertEqual((fmt, base, navigation), ("qcow2", custom, "retail"))
        self.assertNotIn("-icount", qemu)
        for args in ((), ("--disk", str(custom))):
            with self.subTest(headless=args):
                qemu, *_ = self.session(entry, "disk.qcow2", "--headless", *args)
                self.assertEqual(qemu[qemu.index("-icount") + 1], "shift=2")
        conflict = self.invoke(entry, "--fresh", "--disk", str(custom), check=False)
        self.assertEqual(conflict.returncode, 1)
        qemu, navigation, fmt, base = self.session(entry, "disk.qcow2", "--fresh", "--headless")
        self.assertEqual((fmt, base.name, navigation), ("raw", "lumia820-stock.raw", None))
        self.assertNotIn("-icount", qemu)
        self.assertIn("-no-reboot", qemu)

    def test_custom_disk_uses_probed_format_instead_of_extension(self):
        self.install_wp8_fixtures()
        for filename, actual in (("dev.raw", "qcow2"), ("dev.qcow2", "raw"), ("dev", "vpc")):
            with self.subTest(filename=filename):
                custom = self.root / filename
                custom.write_text(json.dumps({"format": actual}))
                _, _, fmt, base = self.session("lumia820.command", "disk.qcow2", "--disk", custom)
                self.assertEqual((fmt, base), (actual, custom))
                self.assertEqual(json.loads(custom.read_text()), {"format": actual})

    def test_bad_custom_disk_does_not_create_a_session(self):
        self.install_wp8_fixtures()
        custom = self.root / "dev.qcow2"
        for info in ('{"format": "vmdk"}', '{}', '[]', 'invalid JSON'):
            with self.subTest(info=info):
                custom.write_text(info)
                result = self.invoke("lumia820.command", "--disk", custom, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertFalse((self.root / "runs").exists())

    def test_820_wp81_isolated_media_and_guest_reset(self):
        self.install_wp8_fixtures()
        (self.root / "runtime/lumia820-configured.qcow2").touch()
        disk = self.root / "guest/images/lumia820-wp81-stock.raw"
        ssdt = self.root / "guest/firmware/rm825-12393-qcdx-input.aml"
        disk.touch()
        ssdt.touch()
        entry = "lumia820-wp81.command"
        qemu, navigation, fmt, base = self.session(entry, "disk.qcow2")
        self.assertEqual((fmt, base, navigation), ("raw", disk, "retail"))
        self.assertIn("qcom-mdp4-probe.gpu-chip-id=0x02020500", qemu)
        self.assertIn(f"winrt-qcdx-ssdt={ssdt}", qemu[qemu.index("-M") + 1].split(","))
        self.assertNotIn("-no-reboot", qemu)
        overlay = self.root / "runtime/lumia820-wp81-configured.qcow2"
        overlay.touch()
        qemu, _, fmt, base = self.session(entry, "disk.qcow2")
        self.assertEqual((fmt, base), ("qcow2", overlay))
        self.assertIn("qcom-mdp4-probe.gpu-chip-id=0x02020500", qemu)
        self.assertNotIn("-icount", qemu)
        qemu, *_ = self.session(entry, "disk.qcow2", "--headless")
        self.assertNotIn("-icount", qemu)
        _, _, fmt, base = self.session(entry, "disk.qcow2", "--fresh")
        self.assertEqual((fmt, base), ("raw", disk))


if __name__ == "__main__":
    unittest.main()
