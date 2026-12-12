#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read a QEMU guest screen or use its USB tablet. Coordinates are 480 by 800."""
import argparse
import json
import math
import socket
import time
from pathlib import Path


def absolute_axis(pixel, limit):
    """Match Cocoa's conversion before the phone scales back by truncation."""
    return math.ceil(pixel * 32767 / limit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    actions = parser.add_subparsers(dest='action', required=True)
    shot = actions.add_parser('shot')
    shot.add_argument('name')
    shot.add_argument('--device', default='qcdx', help='QEMU display ID, or "primary" for the first display')
    tap = actions.add_parser('tap')
    swipe = actions.add_parser('swipe')
    for action in (tap, swipe):
        action.add_argument('x', type=int)
        action.add_argument('y', type=int)
    swipe.add_argument('end_x', type=int)
    swipe.add_argument('end_y', type=int)
    swipe.add_argument('--seconds', type=float, default=0.55)
    key = actions.add_parser('key')
    key.add_argument('qcode')
    actions.add_parser('status')
    actions.add_parser('quit', help='Close this QEMU session')
    args = parser.parse_args()
    run = args.run.resolve()
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(15)
        sock.connect(str(run / 'qmp.sock'))
        with sock.makefile('rwb', buffering=0) as stream:
            def read():
                line = stream.readline()
                if not line:
                    raise RuntimeError('QEMU closed the monitor connection')
                return json.loads(line)

            def execute(name, **arguments):
                stream.write(json.dumps({'execute': name, 'arguments': arguments}).encode() + b'\n')
                while True:
                    reply = read()
                    if 'error' in reply:
                        raise RuntimeError(reply['error'])
                    if 'return' in reply:
                        return reply['return']

            def events(*items):
                execute('input-send-event', events=list(items))

            def position(x, y):
                if not (0 <= x < 480 and 0 <= y < 800):
                    parser.error('Coordinates must be inside the 480 by 800 screen')
                return [{'type': 'abs', 'data': {'axis': axis, 'value': absolute_axis(value, limit)}}
                        for axis, value, limit in [('x', x, 479), ('y', y, 799)]]

            def button(down):
                return {'type': 'btn', 'data': {'button': 'left', 'down': down}}

            if 'QMP' not in read():
                raise RuntimeError('Missing QMP greeting')
            execute('qmp_capabilities')
            if args.action == 'status':
                print(json.dumps({'guest': execute('query-status'), 'pointers': execute('query-mice')}, indent=2))
            elif args.action == 'quit':
                execute('quit')
            elif args.action == 'key':
                execute('send-key', keys=[{'type': 'qcode', 'data': args.qcode}], **{'hold-time': 130})
            elif args.action == 'shot':
                path = (run / args.name).resolve()
                if path.parent != run or path.suffix != '.png':
                    parser.error('Provide a PNG filename inside the run folder')
                display = {} if args.device == 'primary' else {'device': args.device}
                execute('screendump', filename=str(path), format='png', **display)
                print(path)
            else:
                if args.action == 'swipe':
                    position(args.end_x, args.end_y)
                    if not 0.05 <= args.seconds <= 10:
                        parser.error('Swipe duration must be between 0.05 and 10 seconds')
                events(*position(args.x, args.y))
                time.sleep(0.07)
                events(button(True))
                try:
                    if args.action == 'tap':
                        time.sleep(0.14)
                    else:
                        steps = max(4, math.ceil(args.seconds * 30))
                        for i in range(1, steps + 1):
                            time.sleep(args.seconds / steps)
                            events(*position(args.x + (args.end_x - args.x) * i / steps,
                                             args.y + (args.end_y - args.y) * i / steps))
                finally:
                    events(button(False))
                print(args.action, 'accepted by QEMU')


if __name__ == '__main__':
    main()
