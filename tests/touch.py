#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise both WP8 touch controllers without phone firmware."""
from struct import pack

from mdp4 import MIXER, PLL_CTRL, run_qtest_qmp

GPIO = 0x008010b0  # TLMM pin 11
POWER = 0x00801100  # BTN0 pin 16
QUP = 0x16280000
MS = 1_000_000


def run_input(check, *options):
    def connected(qtest, qmp):
        def touch(x, down=None, *, y=None):
            events = [dict(type='abs', data=dict(axis='x', value=x))]
            if y is not None:
                events.append(dict(type='abs', data=dict(axis='y', value=y)))
            if down is not None:
                events.append(dict(type='btn', data=dict(button='left', down=down)))
            qmp('input-send-event', events=events)

        check(qtest, qmp, touch)

    run_qtest_qmp(connected, *options)


def check_lumia(qtest, qmp, touch):
    def status(pin=GPIO):
        return tuple(qtest(f'readl {pin + offset:#x}') & 1 for offset in (4, 12))

    def clear(pin=GPIO):
        qtest(f'writel {pin + 12:#x} 1')

    def receive(button=False):
        # START (read from 0x4b), followed by ten tagged bytes.
        qtest(f'writel {QUP + 0x110:#x} 0x040a0197')
        data = [qtest(f'readw {QUP + 0x218:#x}') & 255 for _ in range(10)]
        if button:
            assert data[:3] == [7, 0, 9], data
            return data[3]
        assert data[:3] == [10, 0, 1], data
        return data[3], data[5] | data[6] << 8

    qtest(f'writel {GPIO + 8:#x} 9')  # Enabled, active low, level triggered.
    assert status() == (1, 0)
    touch(0, True)
    assert status() == (0, 1)
    clear()
    qtest(f'clock_step {MS}')
    assert status() == (0, 1), 'unread report lost its interrupt'
    clear()
    assert receive() == (3, 0)
    qtest(f'clock_step {MS}')
    assert status() == (1, 0), 'stale interrupt after read'

    # Edge-triggered firmware must not receive a second falling edge.
    qtest(f'writel {GPIO + 8:#x} 13')
    touch(0, False)
    assert status() == (0, 1)
    clear()
    qtest(f'clock_step {MS}')
    assert status() == (0, 0)
    assert receive() == (0, 0)
    assert status() == (1, 0)
    qtest(f'writel {GPIO + 8:#x} 9')
    touch(0, True)
    clear()
    assert receive() == (3, 0)

    # Stall the guest across the next press. Keep its origin, the most
    # recent move, and both releases. The gap between reports is real.
    touch(0, False)
    touch(8192, True)
    for x in range(10000, 32000, 100):
        touch(x)
    touch(32767)
    touch(32767, False)
    for expected in [(0, 0), (3, 119), (3, 479), (0, 479)]:
        assert status() == (0, 1)
        clear()
        assert receive() == expected
        assert status() == (1, 0)
        qtest(f'clock_step {MS}')
    assert status() == (1, 0)
    print('Lumia HID reasserts unread reports and preserves drag boundaries')

    def key(code, down):
        data = dict(key=dict(type='qcode', data=code), down=down)
        qmp('input-send-event', events=[dict(type='key', data=data)])

    def power(down):
        key('f12', down)

    # Preserve the tail of a published drag and the complete newest drag.
    # Mix a navigation key into the first tap that must be evicted.
    touch(0, True)
    touch(4000)
    touch(5000, False)
    for i in range(36):
        x = 8000 + i * 500
        touch(x, True)
        if i == 0:
            key('f2', True)
        touch(x, False)
        if i == 0:
            key('f2', False)
    touch(32000, True)
    touch(16000)
    touch(16000, False)

    def read_next(button=False):
        assert status() == (0, 1)
        clear()
        result = receive(button)
        qtest(f'clock_step {MS}')
        return result

    assert [read_next() for _ in range(3)] == [(3, 0), (3, 58), (0, 73)]
    assert [read_next(True) for _ in range(2)] == [1, 0]
    tail = []
    while status() == (0, 1):
        assert len(tail) < 64
        tail.append(read_next())
    assert tail[-3:] == [(3, 467), (3, 233), (0, 233)], tail
    taps = tail[:-3]
    assert len(taps) == 56
    for i in range(0, len(taps), 2):
        assert taps[i][0] == 3 and taps[i + 1] == (0, taps[i][1])
    assert status() == (1, 0)

    # Key changes can also fill the queue while a drag is still held.
    touch(0, True)
    for _ in range(40):
        key('f2', True)
        key('f2', False)
    touch(32767)
    touch(32767, False)
    assert read_next() == (3, 0)
    for _ in range(31):
        assert [read_next(True), read_next(True)] == [1, 0]
    assert [read_next(), read_next()] == [(3, 479), (0, 479)]
    assert status() == (1, 0)
    print('Lumia HID overflow keeps the published contact, navigation key and final drag')

    # A short host keypress can finish before the GPIO driver arms release.
    qtest(f'writel {POWER + 8:#x} 9')
    assert status(POWER) == (1, 0)
    power(True)
    assert status(POWER) == (0, 1)
    clear(POWER)
    power(False)
    assert status(POWER) == (1, 0)
    qtest(f'writel {POWER + 8:#x} 11')
    assert status(POWER) == (1, 1)
    clear(POWER)
    qtest(f'writel {POWER + 8:#x} 9')

    # A live mixer can reprogram the PLL without losing an active drag.
    qtest(f'writel {MIXER:#x} 0x100')
    qtest(f'writel {PLL_CTRL:#x} 0')
    touch(0, True)
    assert status() == (0, 1) and status(POWER) == (1, 0)
    clear()
    assert receive() == (3, 0)
    qtest(f'writel {MIXER:#x} 0')
    qtest(f'writel {PLL_CTRL:#x} 0')
    touch(0, False)
    assert status() == (0, 1)
    clear()
    assert receive() == (0, 0)

    # Wake once. Repeated taps and the tail of a held contact must not reach
    # the lock screen or start a second power toggle.
    touch(0, True)
    assert status(POWER) == (0, 1) and status() == (1, 0)
    clear(POWER)
    qtest(f'writel {POWER + 8:#x} 11')
    touch(0, False)
    qtest(f'clock_step {200 * MS}')
    assert status(POWER) == (1, 1)
    clear(POWER)
    qtest(f'writel {POWER + 8:#x} 9')
    touch(0, True)
    assert status(POWER) == (1, 0)
    qtest(f'writel {PLL_CTRL:#x} 1')
    touch(32767)
    touch(32767, False)
    assert status() == (1, 0)
    touch(32767, True)
    assert status() == (0, 1)
    clear()
    assert receive() == (3, 479)
    touch(32767, False)
    clear()
    assert receive() == (0, 479)
    print('Power key, tap to wake and post-wake HID contacts stay separate')


def tablet_report(qtest):
    """Poll HID GET_REPORT through the WinRT EHCI controller at address 0."""
    command = 0x090e0020
    port = command + 0x44
    head = 0x40010000
    setup, data, status = head + 0x40, head + 0x60, head + 0x80
    buffer = head + 0x1000

    def words(address, *values):
        raw = pack(f'<{len(values)}I', *values)
        qtest(f'write {address:#x} {len(raw)} 0x{raw.hex()}')

    def report(*, with_y=False):
        # One circular asynchronous queue head. Send an eight-byte setup
        # request, receive the six-byte tablet report, then acknowledge it.
        words(buffer, 0x010001a1, 6 << 16, 0, 0)
        words(setup, data, 1, 0x00080280, buffer, 0, 0, 0, 0)
        words(data, status, 1, 0x80060180, buffer + 8, 0, 0, 0, 0)
        words(status, 1, 1, 0x80000080, 0, 0, 0, 0, 0)
        words(head, head | 2, 0x0040e000, 1 << 30, 0, setup, 1, 0, 0, 0, 0, 0, 0)
        qtest(f'writel {command + 0x18:#x} {head:#x}')
        qtest(f'writel {command:#x} 0x21')
        qtest(f'clock_step {2 * MS}')
        qtest(f'writel {command:#x} 0')
        qtest(f'clock_step {MS}')
        for stage in (setup, data, status):
            assert not qtest(f'readl {stage + 8:#x}') & 0x7fff00ff
        value = qtest(f'readl {buffer + 8:#x}')
        if with_y:
            y = (value >> 24) | ((qtest(f'readw {buffer + 12:#x}') & 255) << 8)
            return value & 255, (value >> 8) & 0xffff, y
        return value & 255, (value >> 8) & 0xffff

    qtest(f'writel {command + 0x40:#x} 1')  # Route port 1 to EHCI, then reset it.
    qtest(f'writel {port:#x} 0x1100')
    qtest(f'clock_step {50 * MS}')
    qtest(f'writel {port:#x} 0x1000')
    assert qtest(f'readl {port:#x}') & 5 == 5
    assert report() == (0, 0)  # Activate the absolute input handler.
    return report


def check_tablet_edges(report, touch, maximum):
    for x, y in [(32767, 15159), (24680, 32767), (32767, 32767), (0, 0)]:
        for pressed in (True, False):
            touch(x, pressed, y=y)
            expected = (int(pressed), min(x, maximum), min(y, maximum))
            actual = report(with_y=True)
            assert actual == expected, (actual, expected)


def check_standard_tablet(qtest, qmp, touch):
    check_tablet_edges(tablet_report(qtest), touch, 32767)
    print('Standard USB tablet still reports both inclusive axis maxima')


def check_tablet(qtest, qmp, touch):
    report = tablet_report(qtest)
    assert any(m['absolute'] and m['current'] for m in qmp('query-mice'))
    # Delay polling until after the whole drag. Keep its first and last
    # positions while merging the intervening moves, including ring wrap.
    for _ in range(6):
        touch(5000, True)
        for x in (6250, 7600, 8500):
            touch(x)
        touch(8500, False)
        actual = [report() for _ in range(3)]
        assert actual == [(1, 5000), (1, 8500), (0, 8500)], actual

    # QMP positions the pointer before its next button event. This must
    # not move the previous lift while it is still in the tablet queue.
    touch(5000, True)
    touch(5000, False)
    touch(25000)
    qmp('input-send-event', events=[dict(type='btn', data=dict(button='left', down=True))])
    touch(25000, False)
    actual = [report() for _ in range(4)]
    assert actual == [(1, 5000), (0, 5000), (1, 25000), (0, 25000)], actual

    # A full sixteen reports. All eight taps must arrive intact and the
    # next drag must still work.
    expected = []
    for x in range(1200, 2000, 100):
        touch(x, True)
        touch(x, False)
        expected.extend([(1, x), (0, x)])
    actual = [report() for _ in expected]
    assert actual == expected, actual
    assert report() == expected[-1]
    touch(9000, True)
    assert report() == (1, 9000)
    touch(4000)
    touch(2000)
    touch(2000, False)
    assert [report(), report()] == [(1, 2000), (0, 2000)]
    # One more contact after a full ring must not overwrite the eighth
    # release. A previous contact may already be visible to the guest.
    for polled in (False, True):
        touch(9000, True)
        if polled:
            assert report() == (1, 9000)
        touch(7500)
        touch(7500, False)
        for x in range(1000, 9000, 1000):
            touch(x, True)
            touch(x, False)
        touch(32000, True)
        touch(21000)
        touch(17000)
        touch(17000, False)
        queued = [] if polled else [(1, 9000)]
        queued.extend([(1, 7500), (0, 7500)])
        for x in range(4000, 9000, 1000):
            queued.extend([(1, x), (0, x)])
        queued.extend([(1, 32000), (1, 17000), (0, 17000)])
        actual = [report() for _ in queued]
        assert actual == queued, actual
        assert report() == (0, 17000)
    print('9513 USB tablet retains the drag origin, last move and release across delayed polls')
    check_tablet_edges(report, touch, 32766)
    print('9513 USB tablet keeps right and bottom contacts inside the display')


if __name__ == '__main__':
    run_input(check_lumia, '-M', 'winrt-qcom-cypress-touch=on',
              '-global', 'qcom-msm8660-input.hid-over-i2c=on',
              '-global', 'qcom-msm8660-input.x-offset=0')
    run_input(check_standard_tablet, '-device', 'usb-tablet,port=1,msos-desc=off')
    run_input(check_tablet, '-device', 'usb-tablet,port=1,msos-desc=off,windows-phone=on')
