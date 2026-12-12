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
# One EXEC_END clause per test. Sample slot 1, divide RGB by alpha,
# and select C1.w for transparent pixels. Only the second case uses tint.
STRAIGHT = [
    0x15001, 0x2000, 0, *SAMPLE[3:6],
    0x4c800100, 0, 0xe2000000, 0x14070000, 0x1b00, 0xe1000100,
    0x14078000, 0x241b1b00, 0xad000100, 0x14088000, 0, 0xe2000000,
]
STRAIGHT_TINT = [
    0x16001, 0x2000, 0, *TINT[3:6],
    0x14088000, 0, 0xe1000100, 0x4c800000, 0, 0xe2000001,
    0x14070001, 0x1b00, 0xe1010000, 0x14070001, 0x60000, 0xe1000100,
    0x14078000, 0x241b1b00, 0xad010101,
]


def initialize(qtest):
    # Map one MiB through each observed GPU context to its test RAM.
    qtest(f'writel {TABLE + (GPU_RAM >> 20) * 4:#x} {RAM | 2:#x}')
    for context in (GPU_SMMU, GPU_SMMU + 0x1000):
        qtest(f'writel {context + 0x10:#x} {TABLE:#x}')
        qtest(f'writel {context:#x} 1')


def post(qtest, commands, *, halted=False):
    qtest(f'writel {GPU + 0xf0:#x} 1')
    qtest(f'writel {GPU + 0xf0:#x} 0')
    qtest(f'writel {GPU + 0x700:#x} {GPU_RAM:#x}')
    qtest(f'writel {GPU + 0x704:#x} 6')  # 128-word ring.
    qtest(f'writel {GPU + 0x70c:#x} {GPU_RAM + RPTR_MIRROR:#x}')
    if not halted:
        qtest(f'writel {GPU + 0x7d8:#x} 0')
    qtest(f'writel {RAM + SENTINEL:#x} 0')
    qtest(f'writel {RAM + RPTR_MIRROR:#x} 0')
    for index, word in enumerate(commands):
        qtest(f'writel {RAM + index * 4:#x} {word:#x}')
    qtest(f'writel {GPU + 0x714:#x} {len(commands):#x}')


def check_progress(qtest, expected_rptr, expected_sentinel=0):
    mirror = qtest(f'readl {RAM + RPTR_MIRROR:#x}')
    rptr = qtest(f'readl {GPU + 0x710:#x}')
    sentinel = qtest(f'readl {RAM + SENTINEL:#x}')
    assert (rptr, mirror, sentinel) == (expected_rptr, expected_rptr,
                                        expected_sentinel), (rptr, mirror, sentinel)


def submit(qtest, commands, expected_rptr, expected_sentinel):
    post(qtest, commands)
    qtest('clock_step 1000000')
    check_progress(qtest, expected_rptr, expected_sentinel)


def check_me_init(qtest):
    initialize(qtest)
    init = [0xc0114800, *range(18)]
    # Build 9513 checks the first ME_INIT before the timer can run.
    post(qtest, init)
    check_progress(qtest, len(init))
    qtest('clock_step 1000000')
    check_progress(qtest, len(init))

    # A same-size batch, or an init followed by work, is still asynchronous.
    for commands in ([0x80000000] * 16 + MARKER, init + MARKER):
        post(qtest, commands)
        check_progress(qtest, 0)
        qtest('clock_step 1000000')
        check_progress(qtest, len(commands), MARKER[-1])
    for commands in (init[:-1], [0xc0114801, *range(18)]):
        post(qtest, commands)
        check_progress(qtest, 0)
        qtest('clock_step 1000000')
        check_progress(qtest, 0)
    post(qtest, init, halted=True)
    qtest('clock_step 1000000')
    check_progress(qtest, 0)
    qtest(f'writel {GPU + 0x7d8:#x} 0')
    qtest('clock_step 1000000')
    check_progress(qtest, len(init))
    print('QCDX standalone ME_INIT publishes both read pointers before the first timer')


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


def check_dot_masks(qtest):
    """A dot product broadcasts to the selected lanes, even for W alone."""
    vertices, surface = 0x1000, 0x2000
    setup_linear_target(qtest, vertices, 24, surface)
    write_floats(qtest, RAM + vertices, [0, 0, 4, 0, 0, 4])
    qtest(f'writel {GPU + 0x2206 * 4:#x} 0x43f')
    write_floats(qtest, GPU + 0x210f * 4, [1, 0, 1, 0, 1, 0])
    write_floats(qtest, GPU + 0x4000 * 4, [
        .125, .25, .5, .25, 0, 0, 1, 1,           # DOT3 = .5, DOT4 = .75
        1, 0, 0, 1, 0, 1, 0, 2,                   # X + 1, Y + 2
        0, 0, 0, 0, 0, 0, 0, 1,                   # Z = 0, W = 1
        0, 0, 0, float('nan'),
    ])
    transform = [0x15001, 0x2000, 0, *VERTEX_SHADER[3:6],
                 0x0001803e, 0, 0x8f010200, 0x0002803e, 0, 0x8f010300,
                 0x0004803e, 0, 0x8f010400, 0x0008803e, 0, 0x8f010500]
    color = [0x2001, 0x2000, 0, 0x00058000, 0, 0x10000100,
             0x000a8000, 0, 0x0f000100]
    inside = RAM + surface + (3 * 32 + 2) * 4
    outside = RAM + surface + 4
    for w, expected in ((0x8f010500, 0xbf80bf80), (0x8f010600, 0xaabbccdd)):
        transform[-1] = w
        for address in (inside, outside):
            qtest(f'writel {address:#x} 0xaabbccdd')
        commands = [*upload_shader(0, transform), *upload_shader(1, color), *RECT, *MARKER]
        submit(qtest, commands, len(commands), MARKER[-1])
        assert qtest(f'readl {inside:#x}') == expected
        assert qtest(f'readl {outside:#x}') == 0xaabbccdd
    print('A225 DOT3 and DOT4 preserve disjoint masks and discard a NaN W')


def check_nan_transform(qtest):
    """Cyan can submit a NaN matrix just before a page turn completes."""
    vertices, indices, surface = 0x1000, 0x1100, 0x5000
    setup_linear_target(qtest, vertices, 48, surface)
    write_floats(qtest, RAM + vertices, [2, 2, 6, 2, 2, 6, -1, 12, 6, 12, 2, 18])
    write_floats(qtest, GPU + 0x4000 * 4, [1, 0, 0, 1] + [float('nan')] * 4)
    qtest(f'writel {GPU + 0x2206 * 4:#x} 0x43f')
    write_floats(qtest, GPU + 0x210f * 4, [1, 0, 1, 0, 1, 0])
    # The first triangle has an invalid position. The second is visible.
    for i, word in enumerate([0x00040003, 0x00000005, 0x00020001]):
        qtest(f'writel {RAM + indices + i * 4:#x} {word:#x}')
    draw = [0xc0042200, 0, 0x4004, 6, GPU_RAM + indices, 12]
    visible = RAM + surface + (3 * 32 + 3) * 4
    hidden = RAM + surface + (13 * 32 + 2) * 4
    for address in (visible, hidden):
        qtest(f'writel {address:#x} 0xaabbccdd')

    # DOT4 writes NaN to a temporary. Export Z and scalar W from that
    # temporary, as in the compositor. Neither triangle covers a sample.
    transform = [0x14001, 0x2000, 0, *VERTEX_SHADER[3:6],
                 0x14040000, 0, 0xaf010100,
                 0x1403803e, 0, 0xc2010100,
                 0x1484803e, 0xc6, 0xe2000000]
    commands = [*upload_shader(0, transform), *upload_shader(1, SOLID), *draw, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])
    assert qtest(f'readl {visible:#x}') == qtest(f'readl {hidden:#x}') == 0xaabbccdd

    # CNDGTEv selects C1 (NaN) only for vertices with X < 0. Discard
    # that triangle, but draw the next one in the very same packet.
    select = [*VERTEX_SHADER[:6], 0x000f803e, 0x006c0000, 0xcd010101]
    commands = [*upload_shader(0, select), *upload_shader(1, SOLID), *draw, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])
    assert qtest(f'readl {hidden:#x}') == 0xaabbccdd
    assert qtest(f'readl {visible:#x}') == 0xff0000ff

    # Neither an invalid varying nor a NaN pixel color may reach a store
    # when the geometry itself is valid.
    bad_varying = [0x13001, 0x2000, 0, *VERTEX_SHADER[3:], 0x000f8000, 0, 0x02010100]
    bad_color = [*SOLID[:5], 0x02010100]
    for vertex, pixel in ((bad_varying, SOLID), (VERTEX_SHADER, bad_color)):
        shaders = [*upload_shader(0, vertex), *upload_shader(1, pixel)]
        submit(qtest, [*shaders, *draw, *MARKER], len(shaders), 0)
        assert qtest(f'readl {hidden:#x}') == 0xaabbccdd

    # The final export wins over an earlier NaN in the same register.
    restored = [0x13001, 0x2000, 0, *select[3:], *VERTEX_SHADER[-3:]]
    commands = [*upload_shader(0, restored), *upload_shader(1, SOLID), *draw, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])
    assert qtest(f'readl {hidden:#x}') == 0xff0000ff
    print('A225 NaN positions discard only affected triangles, invalid colors still stop')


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
    # The compositor uses a two-address packet during Start transitions.
    short_bin = [0xc0012f00, 0x20400000, 0x20401000]
    submit(qtest, short_bin + MARKER, len(short_bin + MARKER), MARKER[-1])
    submit(qtest, [*short_bin[:2], 0x20401001, *MARKER], 0, 0)
    print('A225 short bin setup accepts aligned addresses only')
    empty_draw = [0xc0042200, 0, 0x4000, 0, 0x2049f000, 0]
    submit(qtest, bin_data + empty_draw + MARKER, 13, MARKER[-1])
    print('A225 context switch retires both packets and executes the next memory write')
    submit(qtest, [*bin_data[:-1], 2] + empty_draw + MARKER, 0, 0)
    print('Unsupported visibility setup leaves the ring and memory unchanged')
    invalid_draw = [*empty_draw[:3], 3, *empty_draw[4:]]
    submit(qtest, bin_data + invalid_draw + MARKER, 4, 0)
    print('A drawing packet with indices remains pending at its own read pointer')
    check_shader(qtest)
    check_dot_masks(qtest)
    check_nan_transform(qtest)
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

    # The next header in the *same virtual command page* is now in new RAM.
    # Neither the fetch translation nor the old packet may be reused.
    qtest(f'writel {TABLE + entry:#x} {old | 2:#x}')
    for i, word in enumerate([0xc0013d00, alias + entry, new | 2, *MARKER[:-1], 0xbad]):
        qtest(f'writel {old + 4 * i:#x} {word:#x}')
    for i, word in enumerate(MARKER):
        qtest(f'writel {new + 12 + 4 * i:#x} {word:#x}')
    submit(qtest, [0xc0013f00, target, 6], 3, MARKER[-1])


def check_packets(qtest):
    # Place the indirect packet across a page boundary for both the inline
    # and allocated payloads. Only the complete packet may write memory.
    for count in (63, 64, 65, 257):
        words = [0xc0003d00 | ((count - 1) << 16), GPU_RAM + 0x8000,
                 *range(1, count)]
        data = pack(f'<{len(words)}I', *words)
        qtest(f'write {RAM + 0x5ff0:#x} {len(data)} 0x{data.hex()}')
        commands = [0xc0013f00, GPU_RAM + 0x5ff0, len(words), *MARKER]
        submit(qtest, commands, len(commands), MARKER[-1])
        for i in (1, 3, count - 1):
            assert qtest(f'readl {RAM + 0x8000 + 4 * (i - 1):#x}') == i

    # Unmapped tail, then a valid retry on a different physical page.
    qtest(f'writel {RAM + 0xffff8:#x} {MARKER[0]:#x}')
    qtest(f'writel {RAM + 0xffffc:#x} {MARKER[1]:#x}')
    commands = [0xc0013f00, GPU_RAM + 0xffff8, len(MARKER)]
    submit(qtest, commands, 0, 0)
    qtest(f'writel {TABLE + ((GPU_RAM >> 20) + 1) * 4:#x} {(RAM + 0x100000) | 2:#x}')
    qtest(f'writel {RAM + 0x100000:#x} {MARKER[-1]:#x}')
    submit(qtest, commands, len(commands), MARKER[-1])


def check_empty_resolve(qtest):
    """9513 unbinds the FLOAT3 stream before an empty GMEM resolve."""
    initialize(qtest)
    vertices, surface = 0x1000, 0x2000
    setup_linear_target(qtest, vertices, 36, surface)
    for register, value in {
        0x2001: 0x245, 0x200f: 0x10001, 0x2082: 0x10001,
        0x2319: GPU_RAM + surface, 0x231a: 1, 0x231b: 0x3c058,
    }.items():
        qtest(f'writel {GPU + register * 4:#x} {value:#x}')
    vertex = [*VERTEX_SHADER[:4], 0x390a88, 3, *VERTEX_SHADER[6:]]
    shaders = [*upload_shader(0, vertex), *upload_shader(1, SOLID)]
    qtest(f'writel {RAM + surface:#x} 0xaabbccdd')
    for mode, address, length, empty in [
            (4, 0, 0, False), (6, 0, 36, False),
            (6, (GPU_RAM + vertices) | 3, 0, False), (6, 0, 0, True)]:
        qtest(f'writel {GPU + 0x2208 * 4:#x} {mode}')
        qtest(f'writel {GPU + 0x4800 * 4:#x} {address:#x}')
        qtest(f'writel {GPU + 0x4801 * 4:#x} {length}')
        commands = [*shaders, *RECT, *MARKER]
        submit(qtest, commands, len(commands) if empty else len(shaders),
               MARKER[-1] if empty else 0)
        assert qtest(f'readl {RAM + surface:#x}') == 0xaabbccdd
    print('Empty FLOAT3 resolves retire without writes, malformed streams still stop')


def draw_gmem(qtest, shader, *, xs=(0, 1, 0), ys=(.125, .5, .5), ws=(1, 1, 1),
              texture=0x10000, r8=False, tiled=False, bilinear=False,
              swizzle=0x688, blend_control=0x07010701,
              blend=None, clear=1, fault=False, triangle=False, width=32, height=32,
              index_offset=None):
    """Clear GMEM, draw a primitive and resolve the whole surface to RAM."""
    vertices, surface = 0x1000, 0x2000
    rgb, alpha = blend or (1, 1)
    coords = [(0, 0, xs[0]), (width, 0, xs[1]), (0, height, xs[2])]
    for i, ((x, y, u), v, w) in enumerate(zip(coords, ys, ws)):
        if shader == SOLID:
            u = v = 0  # Constant varyings exercise the solid fast path.
        write_floats(qtest, RAM + vertices + 32 * i, [x * w, y * w, 0, w, u, v, rgb, alpha])
    if index_offset is not None:
        # Two triangles share the diagonal at vertices 1 and 2. Keep the
        # fourth vertex in the same homogeneous coordinate system.
        w = ws[1]
        uv = 0 if shader == SOLID else .875
        write_floats(qtest, RAM + vertices + 96, [width * w, height * w, 0, w,
                                                 uv, uv, rgb, alpha])
    setup_linear_target(qtest, vertices, 96 if index_offset is None else 128, surface)
    texture_height = 256 if r8 else 64
    registers = {
        0x2000: width, 0x2001: 0x45, 0x2201: blend_control,
        0x200f: width | (height << 16), 0x2082: width | (height << 16),
        0x2319: GPU_RAM + surface, 0x231a: width // 32, 0x231b: 0x3c058,
        # Slot 1 holds a four-page texture, clamped to its edges.
        0x4806: (tiled << 31) | (2 << 22) | (2 << 13) | (2 << 10) | 2,
        0x4807: (GPU_RAM + texture) | (2 if r8 else 6),
        0x4808: 63 | ((texture_height - 1) << 13),
        0x4809: (swizzle << 1) | (bilinear << 21) | (bilinear << 19),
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
    if index_offset is not None:
        address = 0x1800 + index_offset
        indices = pack('<6H', 0, 1, 2, 2, 1, 3)
        qtest(f'write {RAM + address:#x} 12 0x{indices.hex()}')
        draw = [0xc0042200, 0, 0x4204, 6, GPU_RAM + address, len(indices)]
    if fault:
        submit(qtest, commands + draw + MARKER, len(commands), 0)
        commands = vs  # CP reset leaves GMEM available for inspection.
    else:
        commands += draw
    commands = [*commands, 0x2208, 6, *RECT, *MARKER]
    submit(qtest, commands, len(commands), MARKER[-1])
    size = width * height * 4
    return qtest(f'read {RAM + surface:#x} {size:#x}').to_bytes(size, 'big')


def check_texel_centers(qtest, images):
    # Put high-contrast neighbors on both axes, including across page
    # boundaries. A quarter-level shift still rounds to the same byte.
    # A larger subpixel translation must go through the bilinear filter.
    source = bytes(c for y in range(64) for x in range(64) for c in
                   ((x & 1) * 255, (y & 1) * 255, ((x ^ y) & 1) * 255, 255 - x))
    for off in range(0, len(source), 1024):
        qtest(f'write {RAM + 0x10000 + off:#x} 1024 0x{source[off:off + 1024].hex()}')
    for step in (0, -1, 1, 8):
        uv = step / (2048 * 64)
        pixels = draw_gmem(qtest, SAMPLE, width=64, height=64, triangle=True,
                           xs=(uv, 1 + uv, uv), ys=(uv, uv, 1 + uv), ws=(1600,) * 3,
                           bilinear=True, blend=(1, 1), blend_control=0x00010001)
        images[f'texel centers {step}'] = pixels
    assert images['texel centers -1'] == images['texel centers 0'] == images['texel centers 1']
    assert images['texel centers 8'] != images['texel centers 0']


def check_blits(qtest, images):
    """Compare direct RAM blits, including partial tiles and a late fault."""
    vertices = 0x1000
    for i, (x, y, u, v) in enumerate([(0, 0, 0, 0), (128, 0, 1, 0), (0, 96, 0, 1)]):
        write_floats(qtest, RAM + vertices + 32 * i, [x, y, 0, 1, u, v, 1, 1])
    setup_linear_target(qtest, vertices, 96, 0x20000)
    # A clipped rectangle spans multiple pages and starts inside a
    # four-pixel tile run. The source has distinct RGB and alpha lanes.
    for y in range(64):
        for x in range(0, 64, 8):
            address = RAM + 0x10000 + (y * 64 + x) * 4
            qtest(f'writel {address:#x} {0xff702000 | (x + y):#x}')
    registers = {
        0x2000: 128, 0x200e: 3 | (7 << 16), 0x200f: 126 | (87 << 16),
        0x2082: 128 | (96 << 16), 0x4806: (2 << 22) | (2 << 13) | (2 << 10) | 2,
        0x4807: (GPU_RAM + 0x10000) | 6, 0x4808: 63 | (63 << 13),
        0x4809: (0x688 << 1) | (1 << 21) | (1 << 19), 0x480b: 0x200,
    }
    for register, value in registers.items():
        qtest(f'writel {GPU + register * 4:#x} {value:#x}')
    shaders = [*upload_shader(0, VARYING_SHADER), *upload_shader(1, SAMPLE)]
    commands = [*shaders, *RECT, *MARKER]
    size = 128 * 96 * 4
    for layout in (0x215, 0x255):
        for fault in (False, True):
            surface = 0xf8000 if fault else 0x20000
            qtest(f'memset {RAM + surface:#x} {size} 170')
            qtest(f'writel {GPU + 0x2001 * 4:#x} {(GPU_RAM + surface) | layout:#x}')
            submit(qtest, commands, len(shaders) if fault else len(commands),
                   0 if fault else MARKER[-1])
            pixels = qtest(f'read {RAM + surface:#x} {size:#x}').to_bytes(size, 'big')
            if fault:
                assert pixels == b'\xaa' * size
            else:
                assert pixels.count(b'\xaa' * 4) == 128 * 96 - 123 * 80
                images[f'blit {layout:#x}'] = pixels


def check_restore(qtest, images):
    """A clipped 9513 restore with rows that straddle texture pages."""
    vertices, texture, surface = 0x1000, 0x10000, 0x20000
    width, height = 96, 48
    size = width * height * 4
    source = bytes((i * 37 + i // 113) & 255 for i in range(size))
    for i in range(0, size, 1024):
        qtest(f'write {RAM + texture + i:#x} 1024 0x{source[i:i + 1024].hex()}')
    setup_linear_target(qtest, vertices, 96, surface)
    registers = {
        0x2000: width, 0x200e: 3 | (4 << 16), 0x200f: 94 | (47 << 16),
        0x2082: width | (height << 16), 0x4806: (3 << 22) | 2,
        0x4807: (GPU_RAM + texture) | 6, 0x4808: 95 | (47 << 13), 0x480b: 0x200,
    }
    for register, value in registers.items():
        qtest(f'writel {GPU + register * 4:#x} {value:#x}')
    commands = [*upload_shader(0, VARYING_SHADER), *upload_shader(1, SAMPLE), *RECT, *MARKER]
    for swap, swizzle, dx, dy in [(0, 0x688, 1, 1), (1, 0x60a, 1, 1),
                                   (1, 0x688, 1, 1), (1, 0x60a, .5, 1),
                                   (1, 0x60a, 1, 1.5)]:
        for i, (x, y, u, v) in enumerate([(0, height, 0, dy), (width, height, dx, dy),
                                           (0, 0, 0, 0)]):
            write_floats(qtest, RAM + vertices + 32 * i, [x, y, 0, 1, u, v, 0, 1])
        qtest(f'writel {GPU + 0x4809 * 4:#x} {swizzle << 1:#x}')
        qtest(f'writel {GPU + 0x2001 * 4:#x} {(GPU_RAM + surface) | (swap << 9) | 0x45:#x}')
        qtest(f'memset {RAM + surface:#x} {size} 170')
        submit(qtest, commands, len(commands), MARKER[-1])
        pixels = qtest(f'read {RAM + surface:#x} {size:#x}').to_bytes(size, 'big')
        images[f'restore {swap} {swizzle} {dx} {dy}'] = pixels
        if dx == dy == 1 and swap == (swizzle == 0x60a):
            expected = bytearray(b'\xaa' * size)
            for y in range(4, 47):
                span = slice((y * width + 3) * 4, (y * width + 94) * 4)
                expected[span] = source[span]
            assert pixels == expected


def check_coverage(qtest):
    # With half-pixel centers the descending diagonal of this triangle
    # excludes ties. Check the two sides independently of the rasterizer.
    for width, height in ((96, 32), (96, 73), (96, 96), (256, 11)):
        pixels = draw_gmem(qtest, SOLID, triangle=True, clear=0,
                           width=width, height=height)
        expected = b''.join(
            b'\xff' * 4 if (2 * x + 1) * height + (2 * y + 1) * width < 2 * width * height
            else b'\x00\x00\x00\xff'
            for y in range(height) for x in range(width))
        assert pixels == expected, (width, height)

        # Both triangles write 25% gray with 50% alpha over black. A gap
        # stays black and a double write produces a brighter seam.
        pixels = draw_gmem(qtest, SOLID, index_offset=0, blend=(.25, .5),
                           clear=0, width=width, height=height)
        assert pixels == b'\x40\x40\x40\xff' * (width * height), (width, height)


def check_pixels(qtest, images):
    initialize(qtest)
    check_coverage(qtest)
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

    # ONE/ZERO for RGB and alpha replaces the clear color, including
    # when bilinear taps come from separate linear texture pages.
    images['replace'] = draw_gmem(qtest, SAMPLE, bilinear=True, clear=.5,
                                  blend=(1, 1), blend_control=0x00010001)
    assert images['replace'] == images['bilinear']

    # The last texture page lies outside the mapped MiB. Unused pages
    # must not fault and a late failed fetch must leave all of GMEM intact.
    qtest(f'memset {RAM + 0xfd000:#x} 12288 17')
    assert draw_gmem(qtest, SAMPLE, ys=(0, .125, .125), texture=0xfd000) == b'\x11' * 4096
    assert draw_gmem(qtest, SAMPLE, texture=0xfd000, fault=True) == b'\xff' * 4096
    # Even a zero-weight bilinear tap on the missing page is checked.
    assert draw_gmem(qtest, SAMPLE, ys=(47.5 / 64,) * 3, bilinear=True,
                     texture=0xfd000, fault=True) == b'\xff' * 4096
    assert draw_gmem(qtest, SAMPLE, ys=(1e38,) * 3, fault=True) == b'\xff' * 4096

    # Exercise zero alpha, nonzero alpha and interpolation across the boundary.
    write_floats(qtest, GPU + 0x4007 * 4, [.25])
    qtest(f'memset {RAM + 0x10000:#x} 4096 0')
    straight = draw_gmem(qtest, STRAIGHT)
    assert straight[:4] == bytes([64, 64, 64, 0]), straight[:4]
    assert straight[-4:] == bytes([255, 255, 255, 68]), straight[-4:]
    images['straight alpha'] = straight
    images['straight alpha tinted'] = draw_gmem(
        qtest, STRAIGHT_TINT, triangle=True, width=128, height=64,
        bilinear=True, blend=(.5, .75), clear=.25)
    # Pixel center (0.5, 0.5) selects texel (1, 0) with a 64-wide source.
    qtest(f'writel {RAM + 0x10004:#x} 0x00000001')
    assert draw_gmem(qtest, STRAIGHT, ys=(0,) * 3, fault=True) == b'\xff' * 4096

    # An unsaturated constant export and a white texture multiplied by
    # interpolated tint must use the same blend factors outside [0, 1].
    qtest(f'memset {RAM + 0x10000:#x} 16384 255')
    for shader in (SOLID, TINT):
        for rgb, alpha, clear, expected in [(0, -.5, .25, 96), (0, 0, .25, 64),
                                             (.5, .5, 1, 255), (.5, 1, 1, 128),
                                             (.5, 1.5, 1, 0)]:
            pixels = draw_gmem(qtest, shader, blend=(rgb, alpha), clear=clear)
            assert pixels == bytes([expected] * 3 + [255]) * 1024, (shader, alpha, pixels[:4])
    # Vary channels and alpha across every pipe, tile edge and corner.
    # Also sample just one tile column at a time.
    for page in range(4):
        pixels = bytes(v for i in range(1024) for v in
                       ((i * 11) & 255, (i >> 2) & 255, page * 63, (0, 85, 255)[i % 3]))
        for offset in range(0, 4096, 1024):
            address = RAM + 0x10000 + page * 4096 + offset
            qtest(f'write {address:#x} 1024 0x{pixels[offset:offset + 1024].hex()}')
    for swizzle in (0x688, 0x60a):
        for control in (0x07010706, 0x07060706):
            images[f'tile {swizzle:#x} {control:#x}'] = draw_gmem(
                qtest, SAMPLE, ys=(0, 0, 1), tiled=True, bilinear=True,
                swizzle=swizzle, blend_control=control, blend=(1, 1),
                clear=.25, width=128, height=64)
    for x in (0, .625):
        images[f'tile column {x}'] = draw_gmem(
            qtest, SAMPLE, xs=(x, x + .25, x), ys=(0, 0, 1),
            triangle=True, tiled=True, bilinear=True, width=128, height=64)
    # The second packet reuses the same indices with different vertex
    # data. A transformed vertex must never carry over to the next draw.
    for offset, ws in [(0, (1, 2, 3)), (2, (1, 3, 2))]:
        image = draw_gmem(qtest, SAMPLE, ws=ws, tiled=True, bilinear=True,
                          index_offset=offset)
        assert len(set(image[3::4])) > 4
        images[f'indexed {offset}'] = image
    assert images['indexed 0'] != images['indexed 2']
    # Perspective tiles near the parallel dispatch threshold. Odd heights
    # leave a shorter final row band. Compare every byte to the interpreter.
    for height in (31, 32, 47, 63, 64, 79):
        images[f'perspective tile {height}'] = draw_gmem(
            qtest, SAMPLE, ws=(1, 1.25, 2), tiled=True, bilinear=True,
            width=64, height=height, index_offset=0)
    check_texel_centers(qtest, images)
    check_blits(qtest, images)
    check_restore(qtest, images)
    check_packets(qtest)
    check_remap(qtest)


if __name__ == '__main__':
    run_qtest(check_me_init)
    run_qtest(check_empty_resolve)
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
    print('A225 triangle coverage and shared edges match exact pixel centers')
    print('A225 cache honors section remapping in a single command batch')
    print('A225 cross-page packets and tiled bilinear samples match uncached execution')
    print('A225 bilinear samples near texel centers match the interpreter')
    print('A225 GMEM texture samples match the interpreter and faults preserve the clear')
    print('A225 tiled and linear RAM blits match the interpreter and preflight every page')
    print('A225 clipped restores, channel swaps, scaling and wrap match the interpreter')
    print('A225 straight alpha and tinted tiles match the interpreter')
    print('A225 premultiplied solid and tinted draws match for alpha from -0.5 to 1.5')
