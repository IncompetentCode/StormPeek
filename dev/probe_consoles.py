"""Counts the console windows that flash up while StormPeek launches.

Reproduces a double-click: a stale lock (a definitely-dead pid) plus a
cold battle-tag cache, then launches the exe with no arguments so it takes
the frozen default dashboard path. That path runs the single-instance
powershell checks and, on parsing the newest replay, the tag helper; all
three are console apps. Counts the ConsoleWindowClass windows that appear
after launch, by owning pid, excluding whatever was already on the desktop.
Prints the count. Usage: python dev/probe_consoles.py [exe]
"""

import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
DATA = os.path.expandvars(r'%LOCALAPPDATA%\HotsSpy')
LOCK = os.path.join(DATA, 'instance.lock')
EXE = sys.argv[1] if len(sys.argv) > 1 else \
    r'I:\_PiProjects\HotsSpy\dist\StormPeek\StormPeek.exe'


def console_pids():
    found = set()
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, lp):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, buf, 256)
            if buf.value == 'ConsoleWindowClass':
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                found.add(pid.value)
        return True

    user32.EnumWindows(proto(callback), 0)
    return found


def stop_existing():
    subprocess.run(['taskkill', '/F', '/IM', 'StormPeek.exe'],
                   capture_output=True)
    time.sleep(1)


def main():
    stop_existing()
    # Fresh data dir (cold tag cache), then a lock pointing at a pid that
    # has already exited.
    shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(DATA, exist_ok=True)
    dead = subprocess.Popen([sys.executable, '-c', 'pass'])
    dead.wait()
    with open(LOCK, 'w', encoding='utf-8') as handle:
        json.dump({'pid': dead.pid, 'port': 8899}, handle)

    baseline = console_pids()
    # No arguments: the frozen build defaults to the dashboard.
    subprocess.Popen([EXE])
    seen = set()
    deadline = time.time() + 12
    while time.time() < deadline:
        seen |= console_pids() - baseline
        time.sleep(0.03)

    print('console windows during launch: %d' % len(seen))
    stop_existing()


if __name__ == '__main__':
    main()