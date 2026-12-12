#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run the applied Cocoa view and input queue without a window or firmware."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def check(work):
    source = (work / 'qemu/ui/cocoa.m').read_text()

    def section(start, stop):
        begin = source.index(start)
        return source[begin:source.index(stop, begin)]

    # Include the implementation from this build. Keep the transport stubs
    # and event fixtures separate so changes to the patch are tested directly.
    queue = (section('#define COCOA_INPUT_QUEUE_SIZE', 'static QemuMutex cocoa_dirty_lock;') +
             section('#define COCOA_PHONE_PAN_PIXELS', 'static CGInterpolationQuality zoom_interpolation'))
    view = section('- (BOOL)acceptsFirstMouse:(NSEvent *)event\n{', '- (void) grabMouse\n{')
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        (path / 'phone_queue.inc').write_text(queue)
        (path / 'phone_view.inc').write_text(view)
        binary = path / 'cocoa-test'
        subprocess.run(['clang', '-Wall', '-Werror', '-O2', '-framework', 'AppKit',
                        '-I', path, Path(__file__).with_suffix('.m'), '-o', binary], check=True)
        subprocess.run([binary], check=True, timeout=20)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path, help='QEMU work directory passed to build.py')
    check(parser.parse_args().work)
