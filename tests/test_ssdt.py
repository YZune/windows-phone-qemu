"""Check display power state selection with synthetic ASL fragments."""
# SPDX-License-Identifier: GPL-2.0-or-later
import unittest

from emulator.lumia820.prepare_ssdt import display_power_states


GRAPHICS = '''"GRAPHICS_F_STATES", 0x03, Zero, Package (0x04) {
    "FSTATE_SET", Package (0x06) { "FSTATE", Zero, "ALL_ON", Zero, Zero, 0x03 },
    Package (0x06) { "FSTATE", One, "CLK_OFF", 0x2710, Zero, 0x02 },
    Package (0x06) { "FSTATE", 0x02, "PWR_OFF", 0x000186A0, Zero, One }
}'''
PANEL = '''"PRIMDISPLAY_F_STATES", 0x02, Zero, Package (0x03) {
    "FSTATE_SET", Package (0x06) { "FSTATE", Zero, "ALL_ON", Zero, Zero, 0x02 },
    Package (0x06) { "FSTATE", One, "PWR_OFF", One, One, One }
}'''
GPU = GRAPHICS + '"MDPBLT_F_STATES"' + PANEL + '"HDMI_F_STATES"'


class DisplayTableTests(unittest.TestCase):
    def test_only_9903_needs_the_primary_display_kept_on(self):
        for wp80 in (False, True):
            with self.subTest(wp80=wp80):
                result = display_power_states(GPU, wp80=wp80)
                self.assertNotIn('"CLK_OFF"', result)
                self.assertEqual(result.count('One, Zero, Package (0x02)'), 2 if wp80 else 1)
                self.assertIn('"ALL_ON", Zero, Zero, 0x03', result)
                self.assertIn('"ALL_ON", Zero, Zero, 0x02', result)
                if wp80:
                    self.assertNotIn('"PWR_OFF"', result)
                else:
                    self.assertIn(PANEL, result)

    def test_unknown_intermediate_state_is_not_deleted(self):
        with self.assertRaisesRegex(ValueError, "Unexpected DSDT"):
            display_power_states(GPU.replace('"CLK_OFF"', '"OTHER"'), wp80=True)
