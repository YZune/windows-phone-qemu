#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise CPU stores to pages shared with translated ARM and Thumb code."""
from pathlib import Path
from struct import pack_into
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from mdp4 import run_qtest

BASE = 0x40100000
RESULTS = BASE + 0x4000


def test_program():
    image = bytearray(0xc000)
    words = []
    literals = []

    def load(reg, value):
        # LDR rN, [pc, #offset] with the literal pool at +0x400.
        offset = 0x400 + 4 * (len(literals) - len(words)) - 8
        assert 0 <= offset < 0x1000
        words.append(0xe59f0000 | (reg << 12) | offset)
        literals.append(value)

    def call(address):
        load(3, BASE + address)
        words.extend([0xe12fff33, 0xe4850004])  # BLX r3 and STR r0, [r5], #4

    def store(address, value, opcode=0xe5c30000):
        load(3, BASE + address)
        load(0, value)
        words.extend([opcode, 0xf57ff04f, 0xf57ff06f])  # store, DSB, ISB

    # With translation off Cortex-A15 treats RAM as device memory and
    # faults on the unaligned STRH. Map this 1 MiB section as normal RAM.
    pack_into('<I', image, 0x8000 + (BASE >> 20) * 4, BASE | 0xc0e)
    load(0, BASE + 0x8000)
    words.extend([
        0xee020f10,  # TTBR0
        0xe3a00003,  # MOV r0, #3
        0xee030f10,  # DACR, domain 0
        0xee110f10,  # read SCTLR
        0xe3c00002,  # clear A
        0xe3800001,  # set M
        0xee010f10,  # write SCTLR
        0xf57ff06f,  # ISB
    ])

    # Two routines share a page. Only the first has run when we start
    # writing the data gap. The next BLX adds code to that same gap.
    for offset in (0x1000, 0x1100):
        pack_into('<II', image, offset, 0xe3a00001, 0xe12fff1e)  # MOV r0, #1 and BX lr
    load(5, RESULTS)
    call(0x1000)
    store(0x1200, 2)
    store(0x1100, 3)
    call(0x1000)
    call(0x1100)
    store(0x1100, 4)
    call(0x1100)

    # Start in a data region but include the first byte of a translated
    # instruction in the following region. STRH must invalidate it too.
    store(0x1200, 5)
    store(0x10ff, 0x0600, 0xe1c300b0)  # STRH r0, [r3]
    call(0x1100)
    store(0x1000, 7)
    call(0x1000)

    # Thumb-2 MOVW straddles a 4 KiB boundary. Change each half in turn.
    pack_into('<HHH', image, 0x2ffe, 0xf240, 0x0008, 0x4770)  # MOVW r0, #8 and BX lr
    call(0x2fff)
    store(0x3200, 0)
    store(0x3000, 9)
    call(0x2fff)
    store(0x2e00, 0)
    store(0x2ffe, 0x41)
    call(0x2fff)
    # A wide branch ends the TB. No following code in this region can
    # accidentally cover up a missing link to the second physical page.
    pack_into('<HH', image, 0x5ffe, 0xf000, 0xb87f)  # B.W +0xfe
    for offset, value in ((0x6100, 10), (0x6108, 11)):
        pack_into('<HH', image, offset, 0x2000 | value, 0x4770)
    call(0x5fff)
    store(0x6200, 0)
    store(0x6000, 0x83)
    call(0x5fff)
    load(0, 0x1234)
    words.extend([0xe5850000, 0xeafffffe])  # STR r0, [r5] and B .
    assert len(words) * 4 < 0x400
    pack_into(f'<{len(words)}I', image, 0, *words)
    pack_into(f'<{len(literals)}I', image, 0x400, *literals)
    return image


def check(qtest):
    expected = [1, 1, 3, 4, 6, 7, 8, 9, 0x1009, 10, 11]
    deadline = monotonic() + 5
    while qtest(f'readl {RESULTS + 4 * len(expected):#x}') != 0x1234:
        if monotonic() > deadline:
            raise TimeoutError('ARM test did not finish')
        sleep(.01)
    results = [qtest(f'readl {RESULTS + 4 * i:#x}') for i in range(len(expected))]
    assert results == expected, (results, expected)


def main():
    with TemporaryDirectory(prefix='tcg-store-', dir='/tmp') as tmp:
        image = Path(tmp) / 'test.bin'
        image.write_bytes(test_program())
        for options in [(), ('-icount', 'shift=3')]:
            run_qtest(check, '-device',
                      f'loader,file={image},addr={BASE:#x},force-raw=on,cpu-num=0',
                      *options, machine_args=('-M', 'virt', '-cpu', 'cortex-a15', '-m', '64M'),
                      accelerator='tcg,thread=single')
            print('ARM and Thumb code writes on shared pages passed', *options)


if __name__ == '__main__':
    main()
