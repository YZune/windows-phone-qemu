#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the A225 zero-index context switch and visibility setup packets."""
from mdp4 import run_qtest

GPU = 0x04300000
GPU_SMMU = 0x07c00000
TABLE = 0x41000000
GPU_RAM = 0x04000000
RAM = 0x42000000
RPTR_MIRROR = 0x80
SENTINEL = 0x84


def initialize(qtest):
    # Map one MiB through each observed GPU context to its test RAM.
    qtest(f'writel {TABLE + (GPU_RAM >> 20) * 4:#x} {RAM | 2:#x}')
    for context in (GPU_SMMU, GPU_SMMU + 0x1000):
        qtest(f'writel {context + 0x10:#x} {TABLE:#x}')
        qtest(f'writel {context:#x} 1')


def submit(qtest, commands, expected_rptr, expected_sentinel):
    qtest(f'writel {GPU + 0xf0:#x} 1')
    qtest(f'writel {GPU + 0xf0:#x} 0')
    qtest(f'writel {GPU + 0x700:#x} {GPU_RAM:#x}')
    qtest(f'writel {GPU + 0x704:#x} 4')
    qtest(f'writel {GPU + 0x70c:#x} {GPU_RAM + RPTR_MIRROR:#x}')
    qtest(f'writel {GPU + 0x7d8:#x} 0')
    qtest(f'writel {RAM + SENTINEL:#x} 0')
    qtest(f'writel {RAM + RPTR_MIRROR:#x} 0')
    for index, word in enumerate(commands):
        qtest(f'writel {RAM + index * 4:#x} {word:#x}')
    qtest(f'writel {GPU + 0x714:#x} {len(commands):#x}')
    qtest('clock_step 1000000')
    rptr = qtest(f'readl {GPU + 0x710:#x}')
    mirror = qtest(f'readl {RAM + RPTR_MIRROR:#x}')
    sentinel = qtest(f'readl {RAM + SENTINEL:#x}')
    assert (rptr, mirror, sentinel) == (expected_rptr, expected_rptr,
                                        expected_sentinel), (rptr, mirror, sentinel)


def check(qtest):
    initialize(qtest)
    bin_data = [0xc0022f00, 0x20400000, 0x20401000, 1]
    empty_draw = [0xc0042200, 0, 0x4000, 0, 0x2049f000, 0]
    marker = [0xc0013d00, GPU_RAM + SENTINEL, 0x13579bdf]
    submit(qtest, bin_data + empty_draw + marker, 13, marker[-1])
    print('A225 context switch retires both packets and executes the next memory write')
    submit(qtest, [*bin_data[:-1], 2] + empty_draw + marker, 0, 0)
    print('Unsupported visibility setup leaves the ring and memory unchanged')
    invalid_draw = [*empty_draw[:3], 3, *empty_draw[4:]]
    submit(qtest, bin_data + invalid_draw + marker, 4, 0)
    print('A drawing packet with indices remains pending at its own read pointer')


if __name__ == '__main__':
    run_qtest(check, '-global', 'qcom-mdp4-probe.gpu-chip-id=0x02020500')
