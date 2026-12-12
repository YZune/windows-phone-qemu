#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check MDP4 overlay latching and the DSI PHY power transition."""
import json
from pathlib import Path
from os import environ
from socket import AF_UNIX, SOCK_STREAM, socket
from subprocess import Popen, STDOUT, check_output
from tempfile import TemporaryDirectory
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[1]
BINARY = environ.get('WP8_TEST_QEMU', ROOT / 'runtime/qemu-system-arm-wp')
MACHINE = ('virt,winrt=on,highmem=off,gic-version=2,spcr=off,'
           'winrt-sp804=off,winrt-qcom-timer=on,winrt-qfprom-probe=on,'
           'winrt-qcdx-probe=on')
FLUSH = 0x5118000
MIXER = 0x5110100
INTERRUPT = 0x5100054
CLEAR = 0x5100058
PLL_CTRL = 0x4700200
PLL_READY = 0x4700280
FRAME_NS = 1_000_000_000 // 60


def check(qtest):
    for control in (0, 1, 3, 2, 1, 0):
        qtest(f'writel {PLL_CTRL:#x} {control}')
        assert qtest(f'readl {PLL_READY:#x}') == control & 1
        qtest(f'writel {PLL_READY:#x} {1 - (control & 1)}')
        assert qtest(f'readl {PLL_READY:#x}') == control & 1
    print('DSI PHY lock follows PLL enable and ignores writes to status')

    qtest(f'writel {MIXER:#x} 0x100')
    qtest(f'writel {FLUSH:#x} 1')
    qtest(f'clock_step {FRAME_NS - 1}')
    assert not qtest(f'readl {INTERRUPT:#x}') & 0x880
    qtest('clock_step 1')
    assert qtest(f'readl {INTERRUPT:#x}') & 0x880 == 0x880
    assert qtest(f'readl {FLUSH:#x}') == 1
    assert not qtest(f'readl {INTERRUPT:#x}') & 0x11
    print('Unconfigured RGB plane: overlay remains busy, no completion interrupt')

    qtest(f'writel {MIXER:#x} 0')
    qtest(f'writel {FLUSH:#x} 1')
    assert qtest(f'readl {FLUSH:#x}') == 1
    qtest(f'clock_step {FRAME_NS}')
    assert qtest(f'readl {FLUSH:#x}') == 0
    bits = qtest(f'readl {INTERRUPT:#x}')
    assert bits & 1 and not bits & 0x10, hex(bits)
    print(f'Disconnected mixer: overlay completes at frame boundary, IRQ status {bits:#x}')

    qtest(f'writel {CLEAR:#x} 0xffffffff')
    qtest(f'writel {FLUSH:#x} 0x11')
    qtest(f'clock_step {FRAME_NS}')
    assert qtest(f'readl {FLUSH:#x}') == 0x10
    print('Disconnected mixer with pending RGB bit: only overlay is acknowledged')

    qtest(f'clock_step {3 * FRAME_NS + 5_000_000}')
    qtest(f'writel {CLEAR:#x} 0xffffffff')
    qtest(f'clock_step {FRAME_NS - 5_000_001}')
    assert not qtest(f'readl {INTERRUPT:#x}') & 0x880
    qtest('clock_step 1')
    assert qtest(f'readl {INTERRUPT:#x}') & 0x880 == 0x880
    print('60 Hz panel keeps VSYNC and read pointer on the same frame boundary')


def run_qtest(check_registers, *options, machine_args=None, accelerator='qtest'):
    if machine_args is None:
        machine_args = ('-M', MACHINE, '-cpu', 'max', '-m', '1G',
                        '-global', 'qcom-mdp4-probe.boot-lcdc=on')
    with TemporaryDirectory(prefix='mdp-', dir='/tmp') as temp:
        sock = Path(temp) / 'qtest'
        with (Path(temp) / 'stderr').open('w+b') as log:
            vm = Popen([BINARY, *machine_args, '-accel', accelerator,
                        '-nodefaults', '-no-user-config', '-display', 'none',
                        '-serial', 'none', '-monitor', 'none',
                        '-qtest', f'unix:{sock},server=on,wait=off', '-qtest-log', 'none', *options],
                       stderr=log)
            try:
                deadline = monotonic() + 5
                with socket(AF_UNIX, SOCK_STREAM) as conn:
                    while True:
                        try:
                            conn.connect(str(sock))
                        except (FileNotFoundError, ConnectionRefusedError) as error:
                            if vm.poll() is not None or monotonic() > deadline:
                                log.seek(0)
                                raise RuntimeError(log.read().decode()) from error
                            sleep(.02)
                        else:
                            break
                    conn.settimeout(5)
                    with conn.makefile('rwb', buffering=0) as stream:
                        def qtest(command):
                            stream.write((command + '\n').encode())
                            reply = stream.readline().split()
                            assert reply and reply[0] == b'OK', (command, reply)
                            return int(reply[1], 0) if len(reply) > 1 else None

                        check_registers(qtest)
            finally:
                if vm.poll() is None:
                    vm.terminate()
                vm.wait(timeout=5)


def run_qtest_qmp(check, *options):
    """Expose the monitor alongside qtest for input and renderer checks."""
    with TemporaryDirectory(prefix='mdp-qmp-', dir='/tmp') as temp:
        endpoint = str(Path(temp) / 'qmp')

        def connected(qtest):
            with socket(AF_UNIX, SOCK_STREAM) as sock:
                sock.settimeout(5)
                sock.connect(endpoint)
                with sock.makefile('rwb', buffering=0) as stream:
                    def qmp(command, **arguments):
                        request = dict(execute=command, arguments=arguments)
                        stream.write(json.dumps(request).encode() + b'\n')
                        while True:
                            reply = json.loads(stream.readline())
                            assert 'error' not in reply, reply
                            if 'return' in reply:
                                return reply['return']

                    assert 'QMP' in json.loads(stream.readline())
                    qmp('qmp_capabilities')
                    check(qtest, qmp)

        run_qtest(connected, *options, '-qmp', f'unix:{endpoint},server=on,wait=off')


if __name__ == '__main__':
    # A property query creates a temporary device without a guest machine.
    options = check_output([BINARY, '-device', 'qcom-mdp4-probe,help'],
                           stderr=STDOUT, timeout=10)
    assert b'gpu-chip-id=' in options, options
    print('MDP4 properties can be queried before machine initialization')
    run_qtest(check)
