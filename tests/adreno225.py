#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check A225 command processing, address translation and shader output."""
from struct import pack, unpack

from mdp4 import run_qtest

GPU = 0x04300000
GPU_SMMU = 0x07c00000
TABLE = 0x41000000
GPU_RAM = 0x04000000
RAM = 0x42000000
RPTR_MIRROR = 0x200
SENTINEL = 0x204
VERTEX_SHADER = [
    0x12001, 0x2000, 0,       # EXEC_END: one fetch and one ALU instruction.
    0x1000, 0x250b08, 2,     # Fetch XY01 into R1.
    0x000f803e, 0, 0xc2010100,  # MAXv exports R1 as the vertex position.
]
RECT = [0xc0022200, 0, 0x88, 3]
MARKER = [0xc0013d00, GPU_RAM + SENTINEL, 0x13579bdf]
VARYING_SHADER = [
    0x54001, 0x2000, 0,          # EXEC_END: two fetches and two exports.
    0x1000, 0x260688, 8,         # Fetch XYZW into R1.
    0x2000, 0x260688, 0x408,     # Fetch UV and two tint factors into R2.
    0x000f803e, 0, 0xc2010100,   # Export position.
    0x000f8000, 0, 0xc2020200,   # Export interpolated R0.
]
SOLID = [0x1001, 0x2000, 0, 0x000f8000, 0, 0x02000000]
SAMPLE = [0x12001, 0x2000, 0, 0x10100001, 0x1ffff688, 2,
          0x140f8000, 0, 0xe2000000]
TINT = [0x12001, 0x2000, 0, 0x10101001, 0x1ffff688, 2,
        0x140f8000, 0x00060000, 0xe1000100]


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
    qtest(f'writel {GPU + 0x704:#x} 6')  # 128-word ring.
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


def write_floats(qtest, address, values):
    for index, value in enumerate(values):
        bits, = unpack('<I', pack('<f', value))
        qtest(f'writel {address + index * 4:#x} {bits:#x}')


def upload_shader(stage, program):
    return [0xc0002b00 | ((len(program) + 1) << 16), stage, len(program), *program]


def setup_linear_target(qtest, vertices, vertex_bytes, surface):
    # Linear RGBA8 target, 32-pixel pitch and scissor, blending disabled.
    registers = {
        0x2000: 32, 0x2001: (GPU_RAM + surface) | 0x45,
        0x200f: 32 | (32 << 16), 0x2082: 32 | (32 << 16),
        0x2104: 15, 0x2202: 0xc20, 0x2206: 0xb00, 0x2208: 4, 0x2302: 1,
        0x4800: (GPU_RAM + vertices) | 3, 0x4801: vertex_bytes,
    }
    for register, value in registers.items():
        qtest(f'writel {GPU + register * 4:#x} {value:#x}')


def check_shader(qtest):
    vertices = 0x1000
    surface = 0x2000
    write_floats(qtest, RAM + vertices, [0, 0, 4, 0, 0, 4])
    setup_linear_target(qtest, vertices, 24, surface)
    # C0 supplies zero, C1 covers all three comparisons with zero,
    # and C2 supplies the color selected by nonnegative lanes.
    write_floats(qtest, GPU + 0x4000 * 4, [0, 0, 0, 0, -1, 0, 1, -1, .25, .5, .75, .25])
    pixel_shader = [
        0x3001, 0x2000, 0,       # EXEC_END: three ALU instructions.
        0x4c800100, 0, 0,        # RECIP_IEEE R1.w = 1 / C0.w.
        0x000f0002, 0, 0x41000100,  # MULv R2 = C0 * R1.
        0x000f8000, 0, 0x2d010202,  # CNDGTEv exports C2 or R2 per lane.
    ]
    for visibility in (0, 0x200):
        qtest(f'writel {RAM + surface:#x} 0')
        draw = [RECT[0], 0, RECT[2] | visibility, 3]
        commands = [*upload_shader(0, VERTEX_SHADER), *upload_shader(1, pixel_shader),
                    *draw, *MARKER]
        submit(qtest, commands, len(commands), MARKER[-1])
        pixel = qtest(f'readl {RAM + surface:#x}')
        assert pixel == 0x00bf8000, (hex(visibility), hex(pixel))
    print('A225 shader selects RGBA lanes and renders zero times an infinite reciprocal')


def check_vertex_offset(qtest):
    vertices = 0x1000
    indices = 0x1100
    surface = 0x3000
    write_floats(qtest, RAM + vertices, [2, 2, 6, 2, 2, 6, 6, 6,
                                        2, 14, 6, 14, 2, 18, 6, 18])
    setup_linear_target(qtest, vertices, 64, surface)
    red = [0xc0042d00, 0, 0x3f800000, 0, 0, 0x3f800000]
    blue = [0xc0042d00, 0, 0, 0, 0x3f800000, 0x3f800000]
    green = [0xc0042d00, 0, 0, 0x3f800000, 0, 0x3f800000]
    set_vertex_offset = [0xc0012d00, 0x00040102]  # VGT_INDX_OFFSET
    draw_strip = [0xc0022200, 0, 0x86, 4]
    commands = [*upload_shader(0, VERTEX_SHADER), *upload_shader(1, SOLID),
                *set_vertex_offset, 0, *red, *draw_strip,
                *set_vertex_offset, 4, *blue, *draw_strip, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])

    def pixel(y):
        return qtest(f'readl {RAM + surface + (y * 32 + 3) * 4:#x}')

    actual = (pixel(3), pixel(9), pixel(15))
    assert actual == (0xff0000ff, 0, 0xffff0000), tuple(hex(value) for value in actual)
    print('A225 auto-indexed strips use their own base vertices in a shared buffer')

    # Indexed vertices 4, 5, 6 wrap to 0, 1, 2 after adding a base of -4.
    qtest(f'writel {RAM + indices:#x} 0x00050004')
    qtest(f'writel {RAM + indices + 4:#x} 6')
    draw_indexed = [0xc0042200, 0, 4, 3, GPU_RAM + indices, 6]
    commands = [*upload_shader(0, VERTEX_SHADER), *upload_shader(1, SOLID),
                *set_vertex_offset, 0xfffffffc, *green, *draw_indexed, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])
    actual = (pixel(3), pixel(9), pixel(15))
    assert actual == (0xff00ff00, 0, 0xffff0000), tuple(hex(value) for value in actual)
    print('A225 indexed triangles add the base vertex with 24-bit wraparound')


def check(qtest):
    initialize(qtest)
    bin_data = [0xc0022f00, 0x20400000, 0x20401000, 1]
    empty_draw = [0xc0042200, 0, 0x4000, 0, 0x2049f000, 0]
    submit(qtest, bin_data + empty_draw + MARKER, 13, MARKER[-1])
    print('A225 context switch retires both packets and executes the next memory write')
    submit(qtest, [*bin_data[:-1], 2] + empty_draw + MARKER, 0, 0)
    print('Unsupported visibility setup leaves the ring and memory unchanged')
    invalid_draw = [*empty_draw[:3], 3, *empty_draw[4:]]
    submit(qtest, bin_data + invalid_draw + MARKER, 4, 0)
    print('A drawing packet with indices remains pending at its own read pointer')
    check_shader(qtest)
    check_vertex_offset(qtest)


def check_remap(qtest):
    target, alias = GPU_RAM + 0x100000, GPU_RAM + 0x300000
    old, new = RAM + 0x100000, RAM + 0x200000
    entry = (target >> 20) * 4
    qtest(f'writel {TABLE + entry:#x} {old | 2:#x}')
    qtest(f'writel {TABLE + (alias >> 20) * 4:#x} {TABLE | 2:#x}')

    # CP_MEM_WRITE rewrites the target section descriptor through an alias.
    # All three writes and the cache flush retire in the same callback.
    commands = [0xc0013d00, target, 1, 0xc0013d00, alias + entry, new | 2,
                0xc0004600, 22, 0xc0013d00, target, 2, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])
    actual = tuple(qtest(f'readl {p:#x}') for p in (TABLE + entry, old, new))
    assert actual == (new | 2, 1, 2), actual


def draw_gmem(qtest, shader, *, ys=(.125, .5, .5), ws=(1, 1, 1),
              texture=0x10000, r8=False, tiled=False, bilinear=False,
              blend=None, clear=1, fault=False, triangle=False, width=32, height=32):
    """Clear GMEM, draw a primitive and resolve the whole surface to RAM."""
    vertices, surface = 0x1000, 0x2000
    rgb, alpha = blend or (1, 1)
    coords = [(0, 0, 0), (width, 0, 1), (0, height, 0)]
    for i, ((x, y, u), v, w) in enumerate(zip(coords, ys, ws)):
        if shader == SOLID:
            u = v = 0  # Constant varyings exercise the solid fast path.
        write_floats(qtest, RAM + vertices + 32 * i, [x * w, y * w, 0, w, u, v, rgb, alpha])
    setup_linear_target(qtest, vertices, 96, surface)
    texture_height = 256 if r8 else 64
    registers = {
        0x2000: width, 0x2001: 0x45, 0x2201: 0x07010701,  # GMEM, premultiplied alpha.
        0x200f: width | (height << 16), 0x2082: width | (height << 16),
        0x2319: GPU_RAM + surface, 0x231a: width // 32, 0x231b: 0x3c058,
        # Slot 1 holds a four-page texture, clamped to its edges.
        0x4806: (tiled << 31) | (2 << 22) | (2 << 13) | (2 << 10) | 2,
        0x4807: (GPU_RAM + texture) | (2 if r8 else 6),
        0x4808: 63 | ((texture_height - 1) << 13),
        0x4809: (0x688 << 1) | (bilinear << 21) | (bilinear << 19),
        0x480b: 0x200,
    }
    if ws != (1, 1, 1):
        registers.update({0x2206: 0x43f, 0x210f: 0x3f800000,
                          0x2111: 0x3f800000, 0x2113: 0x3f800000})
    for register, value in registers.items():
        qtest(f'writel {GPU + register * 4:#x} {value:#x}')

    def color(c, a):
        return [0xc0042d00, 0, *unpack('<4I', pack('<4f', c, c, c, a))]

    vs = upload_shader(0, VARYING_SHADER)
    commands = [*vs, *upload_shader(1, SOLID), *color(clear, 1), *RECT,
                *upload_shader(1, shader), *color(rgb, alpha)]
    if blend:
        commands += [0x2202, 0xc00]
    draw = [0xc0022200, 0, 0x84, 3] if triangle else RECT
    if fault:
        submit(qtest, commands + draw + MARKER, len(commands), 0)
        commands = vs  # CP reset leaves GMEM available for inspection.
    else:
        commands += draw
    commands = [*commands, 0x2208, 6, *RECT, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])
    size = width * height * 4
    return qtest(f'read {RAM + surface:#x} {size:#x}').to_bytes(size, 'big')


def check_pixels(qtest, images):
    initialize(qtest)
    for i in range(4):
        qtest(f'memset {RAM + 0x10000 + i * 4096:#x} 4096 {17 * (i + 1)}')
    for name, options in [
            ('diagonal', {}), ('reverse', dict(ys=(.875, .5, .5))),
            ('bilinear', dict(bilinear=True)), ('perspective', dict(ws=(1, .5, 1))),
            ('perspective sign change', dict(ws=(1, 4, 4))),
            ('R8', dict(r8=True)), ('tiled R8', dict(r8=True, tiled=True)),
            ('tiled RGBA', dict(tiled=True)),
            ('huge triangle', dict(ys=(1e30,) * 3, triangle=True)),
            ('parallel', dict(width=128, height=64))]:
        images[name] = draw_gmem(qtest, SAMPLE, **options)
    # Both supplied off-axis corners reach only y=32. The extrapolated
    # fourth corner puts 55 of 1024 samples in the fourth page (y>=48).
    assert images['diagonal'][:4] == b'\x11' * 4
    assert images['diagonal'].count(b'\x44' * 4) == 55
    assert images['reverse'][-4:] == b'\x11' * 4
    assert images['R8'][-4:] == b'\x44\x00\x00\xff'
    assert images['huge triangle'][:4] == b'\x44' * 4

    # The last texture page lies outside the mapped MiB. Unused pages
    # must not fault and a late failed fetch must leave all of GMEM intact.
    qtest(f'memset {RAM + 0xfd000:#x} 12288 17')
    assert draw_gmem(qtest, SAMPLE, ys=(0, .125, .125), texture=0xfd000) == b'\x11' * 4096
    assert draw_gmem(qtest, SAMPLE, texture=0xfd000, fault=True) == b'\xff' * 4096
    # Even a zero-weight bilinear tap on the missing page is checked.
    assert draw_gmem(qtest, SAMPLE, ys=(47.5 / 64,) * 3, bilinear=True,
                     texture=0xfd000, fault=True) == b'\xff' * 4096
    assert draw_gmem(qtest, SAMPLE, ys=(1e38,) * 3, fault=True) == b'\xff' * 4096

    # An unsaturated constant export and a white texture multiplied by
    # interpolated tint must use the same blend factors outside [0, 1].
    qtest(f'memset {RAM + 0x10000:#x} 16384 255')
    for shader in (SOLID, TINT):
        for rgb, alpha, clear, expected in [(0, -.5, .25, 96), (0, 0, .25, 64),
                                             (.5, .5, 1, 255), (.5, 1, 1, 128),
                                             (.5, 1.5, 1, 0)]:
            pixels = draw_gmem(qtest, shader, blend=(rgb, alpha), clear=clear)
            assert pixels == bytes([expected] * 3 + [255]) * 1024, (shader, alpha, pixels[:4])
    check_remap(qtest)


if __name__ == '__main__':
    a225 = ('-global', 'qcom-mdp4-probe.gpu-chip-id=0x02020005')
    for profile in (a225, ('-global', 'qcom-mdp4-probe.gpu-chip-id=0x02020500')):
        print(profile[1])
        run_qtest(check, *profile)
    reference, fast = {}, {}
    run_qtest(lambda q: check_pixels(q, reference), *a225,
              '-global', 'qcom-mdp4-probe.fast-fragments=off',
              '-global', 'qcom-mdp4-probe.draw-cache=off')
    run_qtest(lambda q: check_pixels(q, fast), *a225)
    for case, expected in reference.items():
        assert fast[case] == expected, case
    print('A225 cache honors section remapping in a single command batch')
    print('A225 GMEM texture samples match the interpreter and faults preserve the clear')
    print('A225 premultiplied solid and tinted draws match for alpha from -0.5 to 1.5')
