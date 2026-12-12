#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional macOS qtest for 9513 restores, compositing and Metal dispatch."""
from pathlib import Path

from adreno225 import (GPU, GPU_RAM, MARKER, RAM, RECT, SAMPLE, TABLE, VARYING_SHADER,
                       initialize, setup_linear_target, submit, upload_shader, write_floats)
from mdp4 import BINARY, run_qtest_qmp

WIDTH, HEIGHT = 480, 224
TEXTURE, TARGET = 0x10000, 0x190000


def check_restore(qtest, qmp, verify):
    # The compositor restores a strip of its 480 x 800 backing texture
    # into GMEM. Distinct byte lanes expose accidental red/blue swaps.
    initialize(qtest)
    entry = TABLE + ((GPU_RAM + 0x100000) >> 20) * 4
    qtest(f'writel {entry:#x} {(RAM + 0x100000) | 2:#x}')
    size = WIDTH * HEIGHT * 4
    # Multiples of four keep quarter-pixel interpolation away from ties.
    source = bytes((i * 97 + i // 1031 + 37) & 252 for i in range(size))
    for offset in range(0, size, 2048):
        part = source[offset:offset + 2048]
        qtest(f'write {RAM + TEXTURE + size + offset:#x} {len(part)} 0x{part.hex()}')
    vertices = 0x1000
    setup_linear_target(qtest, vertices, 96, TARGET)
    for i, (x, y) in enumerate([(0, HEIGHT), (WIDTH, HEIGHT), (0, 0)]):
        values = [x, y, 0, 1, x / WIDTH, (y + HEIGHT) / 800, 0, 1]
        write_floats(qtest, RAM + vertices + 32 * i, values)
    registers = {
        0x2000: WIDTH, 0x2001: 0x215, 0x200f: WIDTH | (HEIGHT << 16),
        0x2082: WIDTH | (HEIGHT << 16), 0x2319: GPU_RAM + TARGET,
        0x231a: WIDTH // 32, 0x231b: 0x3c158, 0x4806: ((WIDTH // 32) << 22) | 2,
        0x4807: (GPU_RAM + TEXTURE) | 6, 0x4808: (WIDTH - 1) | (799 << 13), 0x480b: 0x200,
    }
    for register, value in registers.items():
        qtest(f'writel {GPU + register * 4:#x} {value:#x}')

    devices = qmp('qom-list', path='/machine/unattached')
    device = next(d['name'] for d in devices if d['type'] == 'child<qcom-mdp4-probe>')

    def stats():
        line = qmp('qom-get', path=f'/machine/unattached/{device}', property='metal-stats')
        return {k: int(v) for k, v in (item.split('=') for item in line.split())}

    def check_strip(swap, draw, primitives, shifted=False):
        before = stats()
        commands = [*upload_shader(0, VARYING_SHADER), *upload_shader(1, SAMPLE),
                    0x2208, 4, *draw, 0x2208, 6, *RECT, *MARKER]
        submit(qtest, commands, len(commands), MARKER[-1])
        after = stats()
        expected = bytearray(source)
        if shifted:
            below = source[4 * WIDTH:] + bytes(4 * WIDTH)
            expected = bytearray((3 * a + b) // 4 for a, b in zip(source, below))
        if swap:
            expected[0::4], expected[2::4] = expected[2::4], expected[0::4]
        actual = qtest(f'read {RAM + TARGET:#x} {size:#x}').to_bytes(size, 'big')
        assert actual == expected, (verify, swap, primitives, shifted)
        dispatched = primitives if verify or swap or shifted else 0
        assert after['dispatches'] - before['dispatches'] == dispatched, after
        assert not after['rejected'] and not after['different_pixels'], after
        if verify:
            checked = WIDTH * HEIGHT * primitives
            assert after['checked_pixels'] - before['checked_pixels'] == checked, after

    for swap in (False, True):
        qtest(f'writel {GPU + 0x4809 * 4:#x} {(0x688 if swap else 0x60a) << 1:#x}')
        check_strip(swap, RECT, 1)
    print(f'Metal verify={verify} matched both strips and dispatch counts', stats())

    # Two clipped triangles with a common W, bilinear filtering and a
    # replace blend. Reset the viewport and vertex buffer for the resolve.
    triangles = vertices + 0x100
    corners = [(0, 0), (WIDTH, 0), (WIDTH, 800), (0, 0), (WIDTH, 800), (0, 800)]
    # The D3D viewport puts the first vertex slightly off a half-pixel
    # offset. It uses integer sample positions for coverage.
    for swap, shift, half in [(False, 0, 1), (True, 0, 1), (False, 0, 0), (False, .25, 0)]:
        offsets = (0, 0) if half else (-.5 + 1 / 131072, -.5 - 1 / 65536)
        write_floats(qtest, GPU + 0x210f * 4, [1, offsets[0], 1, offsets[1], 1])
        for i, (x, y) in enumerate(corners):
            write_floats(qtest, RAM + triangles + 32 * i,
                         [x * 1600, (y - HEIGHT) * 1600, 0, 1600, x / WIDTH, (y + shift) / 800, 1, 1])
        sampling = ((0x688 if swap else 0x60a) << 1) | (1 << 21) | (1 << 19)
        draw = [0x4800, (GPU_RAM + triangles) | 3, 0x4801, 192,
                0x2201, 0x10001, 0x2202, 0xc00, 0x2206, 0x43f,
                0x2302, half,
                0x4806, ((WIDTH // 32) << 22) | (2 << 13) | (2 << 10) | 2,
                0x4809, sampling, 0xc0022200, 0, 0x84, 6,
                0x2302, 1, 0x2206, 0xb00, 0x2202, 0xc20,
                0x4800, (GPU_RAM + vertices) | 3, 0x4801, 96]
        check_strip(swap, draw, 2, bool(shift))
    print(f'Metal verify={verify} matched filtered triangles and dispatch counts', stats())


if __name__ == '__main__':
    for verify in (False, True):
        run_qtest_qmp(lambda qtest, qmp: check_restore(qtest, qmp, verify),
                      '-L', str(Path(BINARY).resolve().parent / 'pc-bios'),
                      '-global', 'qcom-mdp4-probe.metal=on',
                      '-global', 'qcom-mdp4-probe.metal-verify=' + ('on' if verify else 'off'))
