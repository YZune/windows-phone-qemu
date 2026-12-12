#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the Lumia 800 socket protocol with a synthetic peripheral and no ROM."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from socket import AF_UNIX, SOCK_STREAM, socket
from struct import Struct
from tempfile import TemporaryDirectory

from mdp4 import run_qtest

REQUEST = Struct('<Q6I')
REPLY = Struct('<QHH3I')
HELLO, TICK, READ, WRITE = range(4)
GPT = 0xc0100008
WORD = f'readl {GPT:#x}'


def peripheral(server):
    reads = 0
    with server.accept()[0] as client, client.makefile('rb') as stream:
        while data := stream.read(REQUEST.size):
            now, command, addr, size, _, _, features = REQUEST.unpack(data)
            deadline, stable, irq, value = 2**64 - 1, 0, 0, 0
            if command == HELLO:
                value = 4
            elif command == READ and addr == GPT and size == 4:
                assert features & 1
                reads += 1
                value = reads
                # An old v4 peer leaves the upper half of status at zero.
                if reads != 5:
                    stable = 1000
                if reads == 6:
                    deadline = now + 50
                if reads == 7:
                    irq = 1
            client.sendall(REPLY.pack(deadline, 0, stable, irq, 0, value))


def check(qtest):
    assert qtest(WORD) == 1
    qtest('clock_step 999')
    assert qtest(WORD) == 1
    qtest('clock_step 1')
    assert qtest(WORD) == 2
    qtest('writel 0xc0100010 0')
    assert qtest(WORD) == 3
    qtest('readl 0xc0100004')
    assert qtest(WORD) == 4
    qtest(f'readw {GPT:#x}')
    assert qtest(WORD) == 5
    assert qtest(WORD) == 6
    qtest('clock_step 50')
    assert qtest(WORD) == 7
    assert qtest(WORD) == 8
    print('GPT read window respects tick, write, address, width, legacy peer, deadline and IRQ')


def main():
    with TemporaryDirectory(prefix='wp7-', dir='/tmp') as temp:
        endpoint = Path(temp) / 'peripheral.sock'
        ram = Path(temp) / 'memory'
        with ram.open('wb') as f:
            f.truncate((512 << 20) + (256 << 10) + 480 * 800 * 4)
        with socket(AF_UNIX, SOCK_STREAM) as server, ThreadPoolExecutor(max_workers=1) as pool:
            server.bind(str(endpoint))
            server.settimeout(5)
            server.listen(1)
            peer = pool.submit(peripheral, server)
            run_qtest(check, machine_args=(
                '-M', f'lumia800,peripheral-socket={endpoint},shared-file={ram},memory-backend=ram',
                '-object', f'memory-backend-file,id=ram,size=512M,share=on,mem-path={ram}',
                '-nic', 'none'))
            peer.result(timeout=5)


if __name__ == '__main__':
    main()
