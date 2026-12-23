"""Checks for the command line guard in webui._terminate_previous.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_terminate_previous.py

The hardening checks use a temporary lock file. The end-to-end check uses
the real data/instance.lock and opens real dashboard windows: a relaunch
raises the running instance and exits instead of replacing it. The test
cleans up afterwards and leaves no instance running.
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import webui

STILL_ACTIVE = 259
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

PY = os.path.join(ROOT, '.venv', 'Scripts', 'python.exe')
if not os.path.exists(PY):
    PY = sys.executable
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


def pid_alive(pid):
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,
                                  False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def kill_tree(pid):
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


def wait_for(predicate, timeout, interval=0.2):
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return None


def wait_command_line(pid, timeout=10):
    return wait_for(lambda: webui._process_command_line(pid), timeout)


def test_matcher():
    check('matcher: dev launch via hots.py',
          webui._looks_like_stormpeek(
              r'"C:\py\python.exe" "I:\_PiProjects\HotsSpy\hots.py"'))
    check('matcher: release exe',
          webui._looks_like_stormpeek(r'"C:\dist\StormPeek\StormPeek.exe"'))
    check('matcher: unrelated interpreter',
          not webui._looks_like_stormpeek(
              r'"C:\ComfyUI\python.exe" main.py'))
    check('matcher: unrelated sleeper',
          not webui._looks_like_stormpeek(
              r'"C:\py\python.exe" -c "import time; time.sleep(60)"'))


def test_command_line_query():
    own = webui._process_command_line(os.getpid())
    check('cim query reads own process',
          bool(own) and 'python' in own.lower(), repr(own))


def test_lock_guard(lock_dir):
    lock = os.path.join(lock_dir, 'instance.lock')

    # An unrelated process behind a locked pid must survive.
    sleeper = subprocess.Popen([PY, '-c', 'import time; time.sleep(90)'],
                               cwd=ROOT)
    command = wait_command_line(sleeper.pid)
    check('unrelated pid: command line readable', bool(command), repr(command))
    write_lock(lock, sleeper.pid)
    webui._terminate_previous()
    time.sleep(0.5)
    check('unrelated pid survives', pid_alive(sleeper.pid))
    kill_tree(sleeper.pid)
    wait_for(lambda: not pid_alive(sleeper.pid), 10)

    # A process that looks like StormPeek must be killed.
    ours = subprocess.Popen(
        [PY, '-c', 'import time; time.sleep(90)', 'hots.py'], cwd=ROOT)
    command = wait_command_line(ours.pid)
    check('own pid: command line readable and matched',
          bool(command) and webui._looks_like_stormpeek(command), repr(command))
    write_lock(lock, ours.pid)
    webui._terminate_previous()
    check('own pid is killed',
          bool(wait_for(lambda: not pid_alive(ours.pid), 10)))

    # Degraded lock files must not raise or hang.
    dead = subprocess.Popen([PY, '-c', 'pass'], cwd=ROOT)
    dead.wait()
    write_lock(lock, dead.pid)
    webui._terminate_previous()
    check('stale lock: dead pid handled', True)

    with open(lock, 'w', encoding='utf-8') as handle:
        handle.write('{ not json')
    webui._terminate_previous()
    check('stale lock: garbage handled', True)

    write_lock(lock, os.getpid())
    webui._terminate_previous()
    check('lock with own pid handled', pid_alive(os.getpid()))

    os.remove(lock)
    webui._terminate_previous()
    check('missing lock file handled', True)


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
    real_lock = webui.LOCK_FILE
    folder = tempfile.mkdtemp(prefix='hotspeek_e2e_')
    if os.path.exists(real_lock):
        os.remove(real_lock)

    proc_a = subprocess.Popen([PYW, os.path.join(ROOT, 'hots.py'),
                               folder], cwd=ROOT)
    lock_a = wait_for(lambda: try_read_lock(real_lock), 25)
    pid_a = (lock_a or {}).get('pid')
    check('e2e: instance a writes the lock', bool(pid_a), 'pid=%s' % pid_a)
    check('e2e: instance a serves', bool(wait_for(server_up, 25)))
    # The window must exist before the relaunch so it takes the raise
    # path rather than finding no window to raise.
    check('e2e: instance a window exists',
          bool(pid_a) and bool(wait_for(
              lambda: webui._stormpeek_windows(pid_a), 15)))

    proc_b = subprocess.Popen([PYW, os.path.join(ROOT, 'hots.py'),
                               folder], cwd=ROOT)
    check('e2e: relaunch exits on its own',
          bool(wait_for(lambda: proc_b.poll() is not None, 30)))
    check('e2e: relaunch exits zero', proc_b.returncode == 0,
          str(proc_b.returncode))
    check('e2e: running instance survives', bool(pid_a) and pid_alive(pid_a))
    check('e2e: lock still holds the running instance',
          (try_read_lock(real_lock) or {}).get('pid') == pid_a)

    if pid_a:
        kill_tree(pid_a)
        wait_for(lambda: not pid_alive(pid_a), 10)
    wait_for(lambda: proc_a.poll() is not None, 10)
    # Leave the machine as found: no instance running.
    if os.path.exists(real_lock):
        os.remove(real_lock)


def main():
    test_matcher()
    test_command_line_query()
    lock_dir = tempfile.mkdtemp(prefix='hotspeek_test_')
    real_lock = webui.LOCK_FILE
    try:
        webui.LOCK_FILE = os.path.join(lock_dir, 'instance.lock')
        test_lock_guard(lock_dir)
    finally:
        webui.LOCK_FILE = real_lock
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