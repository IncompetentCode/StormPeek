"""Checks for the top-level failure handler in hots.py.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_startup_errors.py

Unit checks call the handler with synthetic exceptions. The end-to-end
checks launch the real app under pythonw: once with ports 8899..8908
filled so the dashboard cannot bind, which must log the failure and show
a visible message box, and once normally, which must stay silent.
"""

import ctypes
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import hots

PYW = os.path.join(ROOT, '.venv', 'Scripts', 'pythonw.exe')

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


def read(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.read()
    except OSError:
        return ''


def wait_for(predicate, timeout, interval=0.25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return None


def kill_tree(pid):
    subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)],
                   capture_output=True)


def visible_windows_with(fragment):
    """(pid, title) pairs for visible windows whose title contains the
    fragment."""
    user32 = ctypes.windll.user32
    found = []
    proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                   ctypes.c_void_p)

    def callback(hwnd, lparam):
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if fragment.lower() in buf.value.lower():
                    found.append((pid.value, buf.value))
        return True

    user32.EnumWindows(proc_type(callback), 0)
    return found


def test_handler_unit(tmpdir):
    log = os.path.join(tmpdir, 'startup_errors.log')
    hots.STARTUP_ERROR_LOG = log

    try:
        raise ValueError('boom')
    except ValueError:
        hots._log_failure()
    content = read(log)
    check('failure is logged with type and message',
          'ValueError: boom' in content)
    check('log entry carries a timestamp header',
          content.startswith('----\n') and len(content.splitlines()) > 2,
          repr(content.splitlines()[:2]))

    try:
        raise KeyError('second')
    except KeyError:
        hots._log_failure()
    check('entries append under a separator',
          read(log).count('----\n') == 2)

    hots.STARTUP_ERROR_LOG = os.path.join(tmpdir, 'missing', 'dir',
                                          'startup_errors.log')
    try:
        raise OSError('unwritable log')
    except OSError:
        hots._log_failure()  # must not raise
    check('unwritable log path is swallowed', True)
    hots.STARTUP_ERROR_LOG = log


def test_console_detection():
    check('console detected under python.exe', hots._console_available())


def test_guarded_run(tmpdir):
    log = os.path.join(tmpdir, 'guarded.log')
    real_main = hots.main
    real_console = hots._console_available
    real_show = hots._show_failure

    def boom(*args, **kwargs):
        raise RuntimeError('kaboom')

    def bye(*args, **kwargs):
        raise SystemExit(3)

    try:
        # Without a console: log, no re-raise, exit code 1.
        hots.main = boom
        hots.STARTUP_ERROR_LOG = log
        hots._console_available = lambda: False
        hots._show_failure = lambda: None
        code = hots._run_guarded()
        check('guarded run returns 1 without console', code == 1)
        check('guarded run logged the failure',
              'RuntimeError: kaboom' in read(log))

        # With a console: log and re-raise so the traceback prints.
        log2 = os.path.join(tmpdir, 'guarded2.log')
        hots.STARTUP_ERROR_LOG = log2
        hots._console_available = real_console
        hots._show_failure = real_show
        try:
            hots._run_guarded()
            check('guarded run re-raises with console', False)
        except RuntimeError:
            check('guarded run re-raises with console', True)
            check('guarded run logs with console too',
                  'RuntimeError: kaboom' in read(log2))

        # SystemExit must pass through untouched.
        hots.main = bye
        try:
            hots._run_guarded()
            check('systemexit passes through', False)
        except SystemExit as error:
            check('systemexit passes through', error.code == 3)
    finally:
        hots.main = real_main
        hots._console_available = real_console
        hots._show_failure = real_show


def log_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def launch_app(folder):
    return subprocess.Popen([PYW, os.path.join(ROOT, 'hots.py'),
                             folder], cwd=ROOT)


def server_up():
    try:
        with open(os.path.join(ROOT, 'data', 'dashboard_port.txt'),
                  encoding='utf-8') as handle:
            port = int(handle.read().strip())
        with urllib.request.urlopen(
                'http://127.0.0.1:%d/api/state' % port, timeout=2) as res:
            return res.status == 200
    except Exception:
        return None


def test_end_to_end():
    if not os.path.exists(PYW):
        check('e2e: pythonw present', False, PYW)
        return
    real_log = hots.STARTUP_ERROR_LOG
    folder = tempfile.mkdtemp(prefix='hotspeek_e2e_')

    # Happy path: a normal launch must serve and log nothing.
    before = log_size(real_log)
    proc = launch_app(folder)
    check('e2e happy: normal launch serves',
          bool(wait_for(server_up, 25)))
    time.sleep(1)
    check('e2e happy: normal launch logs nothing',
          log_size(real_log) == before)
    import json
    pid = None
    try:
        with open(os.path.join(ROOT, 'data', 'instance.lock'),
                  encoding='utf-8') as handle:
            pid = json.load(handle).get('pid')
    except (OSError, ValueError):
        pass
    if pid:
        kill_tree(pid)
    wait_for(lambda: proc.poll() is not None, 10)

    # Failure path: fill 8899..8908 with plain listeners so the bind
    # cannot succeed, then launch. Plain sockets matter: a socket with
    # SO_REUSEADDR would let the dashboard rebind the port on Windows.
    occupants = []
    occupied = True
    for port in range(8899, 8909):
        sock = socket.socket()
        try:
            sock.bind(('127.0.0.1', port))
            sock.listen(1)
            occupants.append(sock)
        except OSError:
            occupied = False
            break
    if not occupied:
        check('e2e failure: ports could be filled', False)
        return

    before_content = read(real_log)

    def new_entry():
        content = read(real_log)
        if content.startswith(before_content):
            return content[len(before_content):] or None
        return None

    proc = launch_app(folder)
    entry = wait_for(new_entry, 30)
    check('e2e failure: bind failure is logged',
          bool(entry) and 'OSError' in (entry or ''),
          repr((entry or '')[-200:]))
    check('e2e failure: message box is visible',
          bool(wait_for(lambda: visible_windows_with('StormPeek'), 15)))
    for pid, title in visible_windows_with('StormPeek'):
        kill_tree(pid)
    wait_for(lambda: proc.poll() is not None, 10)
    for sock in occupants:
        sock.close()


def main():
    tmpdir = tempfile.mkdtemp(prefix='hotspeek_test_')
    real_log = hots.STARTUP_ERROR_LOG
    try:
        test_handler_unit(tmpdir)
        test_console_detection()
        test_guarded_run(tmpdir)
    finally:
        hots.STARTUP_ERROR_LOG = real_log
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