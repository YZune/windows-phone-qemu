"""Exercise the public launch commands without guest firmware or a window."""
# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project with spaces"
        self.root.mkdir()
        for entry in ROOT.glob("*.command"):
            shutil.copy2(entry, self.root)
        for name in ("wp8/launch.py", "wp7-lumia800/launch.py", "wp7-lumia800/probe.py"):
            dest = self.root / "tools" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / "tools" / name, dest)

    def invoke(self, name, *args, check=True):
        return subprocess.run([self.root / name, *args], cwd=self.root.parent, text=True,
                              capture_output=True, check=check, timeout=10)

    def test_help_and_missing_inputs(self):
        for entry in self.root.glob("*.command"):
            with self.subTest(entry=entry.name):
                self.assertIn("usage:", self.invoke(entry.name, "--help").stdout)
                result = self.invoke(entry.name, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn("缺少", result.stderr)
                self.assertFalse((self.root / "runs").exists())

    def install_wp8_fixtures(self):
        for name in ("runtime/pc-bios/vgabios-stdvga.bin", "guest/firmware/QEMU_EFI-qcdx.fd",
                     "guest/firmware/qcdx-8070.aml", "guest/firmware/rm825-9903-qcdx-input.aml",
                     "guest/firmware/nvram.fd", "guest/images/8070-M.vhd", "guest/images/lumia820-stock.raw"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.touch()
        # Record the arguments at the same process boundary as the actual tools.
        tools = {
            "qemu-img": 'from pathlib import Path\nPath(sys.argv[-1]).write_text(json.dumps(sys.argv[1:]))',
            "qemu-system-arm-wp": 'print(json.dumps([sys.argv[1:], os.environ.get("WP8_COCOA_NAVIGATION")]))',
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
        entry = "Start WP8 9513.command"
        qemu, navigation, fmt, base = self.session(entry, "sd.qcow2")
        self.assertEqual((fmt, base.name, navigation), ("vpc", "8070-M.vhd", None))
        self.assertIn("cocoa,show-cursor=on", qemu)
        overlay = self.root / "runtime/wp8-9513-navigation-keys.qcow2"
        overlay.touch()
        _, navigation, fmt, base = self.session(entry, "sd.qcow2")
        self.assertEqual((fmt, base, navigation), ("qcow2", overlay, "1"))
        (self.root / "runtime/pc-bios/qcom-adreno-a2xx.metallib").touch()
        qemu, _, fmt, _ = self.session("Start WP8 9513 Metal.command", "sd.qcow2", "--fresh", "--headless")
        self.assertEqual((fmt, qemu[qemu.index("-display") + 1]), ("vpc", "none"))
        self.assertIn("qcom-mdp4-probe.metal=on", qemu)

    def test_820_stock_and_configured_disks(self):
        self.install_wp8_fixtures()
        entry = "Start Lumia 820 Retail.command"
        overlay = self.root / "runtime/lumia820-configured.qcow2"
        overlay.touch()
        qemu, navigation, fmt, base = self.session(entry, "disk.qcow2")
        self.assertEqual((fmt, base, navigation), ("qcow2", overlay, "retail"))
        self.assertIn("shift=2", qemu)
        qemu, navigation, fmt, base = self.session(entry, "disk.qcow2", "--fresh", "--headless")
        self.assertEqual((fmt, base.name, navigation), ("raw", "lumia820-stock.raw", None))
        self.assertNotIn("-icount", qemu)


if __name__ == "__main__":
    unittest.main()
