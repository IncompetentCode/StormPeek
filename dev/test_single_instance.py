"""Checks for the single-instance behaviour in webui.py.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_single_instance.py

One instance per installation: a launch with a live earlier instance
raises its window instead of starting a second one. Unit checks cover
the no-lock, recycled-pid and windowless cases; the end-to-end check
launches the real app twice, minimises the first window, and verifies
the relaunch exits zero, the running instance survives, its window is
restored and raised to the foreground, and neither the lock nor the
port file moves. The test leaves no instance running.
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import webui

PY = os.path.join(ROOT, '.venv', 'Scripts', 'python.exe')
PYW = os.path.join(ROOT, '.venv', 'Scripts', 'pythonw.exe')
if not os.path.exists(PY):
    PY = sys.executable

failures = []
total_checks = [0]


def check(name, ok, detail=''):
    total_checks[0] += 1
    line = ('PASS  ' if ok else 'FAIL  ') + name
    if detail:
        line += '   [' + detail + ']'
    print(line)
    if not ok:
        failures.append(name)


def pid_alive(pid):
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == 259
    finally:
        kernel32.CloseHandle(handle)


def wait_for(predicate, timeout, interval=0.25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            result = predicate()
        except Exception:
            result = None
        if result:
            return result
        time.sleep(interval)
    return None


def kill_tree(pid):
    if pid:
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)],
                       capture_output=True)


def write_lock(path, pid):
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump({'pid': pid, 'port': 8899}, handle)


def try_read_lock(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def read_text(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.read()
    except OSError:
        return ''


def server_up():
    try:
        with open(os.path.join(ROOT, 'data', 'dashboard_port.txt'),
                  encoding='utf-8') as handle:
            port = int(handle.read().strip())
        with urllib.request.urlopen('http://127.0.0.1:%d/api/state' % port,
                                    timeout=2) as res:
            return res.status == 200
    except Exception:
        return False


def is_iconic(hwnd):
    return bool(ctypes.windll.user32.IsIconic(hwnd))


def foreground_hwnd():
    return ctypes.windll.user32.GetForegroundWindow()


def minimize_window(hwnd):
    ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE


def all_stormpeek_windows():
    user32 = ctypes.windll.user32
    proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND,
                                   wintypes.LPARAM)
    found = []

    def callback(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == 'StormPeek':
                found.append(int(hwnd))
        return True

    user32.EnumWindows(proc_type(callback), 0)
    return found


def test_unit(tmpdir):
    lock = os.path.join(tmpdir, 'instance.lock')
    real_lock = webui.LOCK_FILE
    webui.LOCK_FILE = lock
    try:
        check('no lock: nothing to raise', webui._raise_previous() is False)

        # A recycled pid pointing at an unrelated process is not raised
        # and is left alone.
        sleeper = subprocess.Popen(
            [PY, '-c', 'import time; time.sleep(90)'], cwd=ROOT)
        wait_for(lambda: webui._process_command_line(sleeper.pid), 10)
        write_lock(lock, sleeper.pid)
        check('unrelated pid: not raised', webui._raise_previous() is False)
        time.sleep(0.3)
        check('unrelated pid survives', pid_alive(sleeper.pid))
        kill_tree(sleeper.pid)
        wait_for(lambda: not pid_alive(sleeper.pid), 10)

        # A process that looks like StormPeek but has no window, such as
        # a crashed window with a surviving server, is not raised; the
        # terminate path replaces it.
        windowless = subprocess.Popen(
            [PY, '-c', 'import time; time.sleep(90)', 'hots.py'], cwd=ROOT)
        wait_for(lambda: webui._process_command_line(windowless.pid), 10)
        write_lock(lock, windowless.pid)
        check('windowless instance: not raised',
              webui._raise_previous() is False)
        webui._terminate_previous()
        check('windowless instance is replaced',
              bool(wait_for(lambda: not pid_alive(windowless.pid), 10)))

        dead = subprocess.Popen([PY, '-c', 'pass'], cwd=ROOT)
        dead.wait()
        write_lock(lock, dead.pid)
        check('stale lock: not raised', webui._raise_previous() is False)
    finally:
        webui.LOCK_FILE = real_lock


def test_end_to_end():
    folder = tempfile.mkdtemp(prefix='hotspeek_si_')
    real_lock = webui.LOCK_FILE
    port_file = os.path.join(ROOT, 'data', 'dashboard_port.txt')
    for path in (port_file, real_lock):
        if os.path.exists(path):
            os.remove(path)

    proc_a = subprocess.Popen([PYW, os.path.join(ROOT, 'hots.py'),
                               folder], cwd=ROOT)
    pid_a = None
    try:
        pid_a = (wait_for(lambda: try_read_lock(real_lock), 25) or {}).get(
            'pid')
        check('e2e: first instance starts', bool(pid_a), str(pid_a))
        if not pid_a:
            return
        check('e2e: first instance serves', bool(wait_for(server_up, 25)))
        hwnds = wait_for(lambda: webui._stormpeek_windows(pid_a), 15)
        check('e2e: first instance window exists', bool(hwnds))
        if not hwnds:
            return
        hwnd = hwnds[0]
        port_before = read_text(port_file)

        # Minimise, then relaunch: the relaunch must restore the window,
        # raise it and exit without starting anything of its own.
        minimize_window(hwnd)
        check('e2e: window minimized',
              bool(wait_for(lambda: is_iconic(hwnd), 5)))

        proc_b = subprocess.Popen([PYW, os.path.join(ROOT, 'hots.py'),
                                   folder], cwd=ROOT)
        check('e2e: relaunch exits on its own',
              bool(wait_for(lambda: proc_b.poll() is not None, 30)))
        check('e2e: relaunch exits zero', proc_b.returncode == 0,
              str(proc_b.returncode))
        check('e2e: running instance survives', pid_alive(pid_a))
        check('e2e: lock unchanged',
              (try_read_lock(real_lock) or {}).get('pid') == pid_a)
        check('e2e: port file unchanged', read_text(port_file) == port_before)
        check('e2e: window restored',
              bool(wait_for(lambda: not is_iconic(hwnd), 10)))
        check('e2e: window raised to the foreground',
              bool(wait_for(lambda: foreground_hwnd() == hwnd, 10)))
        time.sleep(0.5)
        check('e2e: exactly one window',
              len(all_stormpeek_windows()) == 1)
    finally:
        kill_tree(pid_a)
        wait_for(lambda: proc_a.poll() is not None, 10)
        if os.path.exists(real_lock):
            os.remove(real_lock)


def main():
    tmpdir = tempfile.mkdtemp(prefix='hotspeek_test_')
    test_unit(tmpdir)
    test_end_to_end()

    print()
    if failures:
        print('%d of %d checks failed' % (len(failures), total_checks[0]))
        for name in failures:
            print('  failed: ' + name)
        return 1
    print('all %d checks passed' % total_checks[0])
    return 0


if __name__ == '__main__':
    sys.exit(main())