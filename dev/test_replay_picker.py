"""Checks for the Last / Open replay picker in the header.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_replay_picker.py

Launches the real dashboard, loads the page in Chromium through Playwright
and drives the two new header buttons: Last is highlighted by default,
Open stops following the newest replay and opens the native file dialog,
the dialog can be cancelled with a window close message and confirmed by
typing a path into its edit control, and Last returns to following the
newest replay. The test leaves no instance running.
"""

import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PY = os.path.join(ROOT, '.venv', 'Scripts', 'python.exe')
PYW = os.path.join(ROOT, '.venv', 'Scripts', 'pythonw.exe')
if not os.path.exists(PY):
    PY = sys.executable

failures = []
total_checks = [0]

DIALOG_TITLE = 'Open a replay'
WM_CLOSE = 0x0010
WM_SETTEXT = 0x000C


def check(name, ok, detail=''):
    total_checks[0] += 1
    line = ('PASS  ' if ok else 'FAIL  ') + name
    if detail:
        line += '   [' + detail + ']'
    print(line)
    if not ok:
        failures.append(name)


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
    subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)],
                   capture_output=True)


def server_port(timeout=25):
    path = os.path.join(ROOT, 'data', 'dashboard_port.txt')
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with open(path, encoding='utf-8') as handle:
                return int(handle.read().strip())
        except (OSError, ValueError):
            time.sleep(0.3)
    return None


def state_up(port):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/api/state' % port,
                                    timeout=2) as res:
            return res.status == 200
    except Exception:
        return False


def get_state(port):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/api/state' % port,
                                    timeout=2) as res:
            return json.load(res)
    except Exception:
        return None


def locked_pid():
    try:
        with open(os.path.join(ROOT, 'data', 'instance.lock'),
                  encoding='utf-8') as handle:
            return json.load(handle).get('pid')
    except (OSError, ValueError):
        return None


# --- native dialog helpers, Win32 through ctypes -------------------------

user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                     ctypes.c_void_p)
EnumChildProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                   ctypes.c_void_p)


def window_title(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def find_dialog():
    """The file dialog window handle, or None."""
    found = []

    @EnumWindowsProc
    def visit(hwnd, _param):
        if window_title(hwnd) == DIALOG_TITLE:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(visit, None)
    return found[0] if found else None


def dialog_controls(hwnd):
    """(hwnd, class, title) of every child control, in enumeration order."""
    found = []

    @EnumChildProc
    def visit(hwnd_child, _param):
        class_buffer = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd_child, class_buffer, 64)
        found.append((hwnd_child, class_buffer.value, window_title(hwnd_child)))
        return True

    user32.EnumChildWindows(hwnd, visit, None)
    return found


def dialog_edit(hwnd):
    """The filename edit control inside the dialog, or None.

    The shell dialog has several edits; the filename field is the one
    just before the Open button, not the address band's edit.
    """
    controls = dialog_controls(hwnd)
    open_at = None
    for index, (_hwnd, class_name, title) in enumerate(controls):
        if class_name == 'Button' and title.lstrip('&').lower() == 'open':
            open_at = index
            break
    if open_at is None:
        return None
    for index in range(open_at - 1, -1, -1):
        if controls[index][1] == 'Edit':
            return controls[index][0]
    return None


def dialog_open_button(hwnd):
    for _hwnd, class_name, title in dialog_controls(hwnd):
        if class_name == 'Button' and title.lstrip('&').lower() == 'open':
            return _hwnd
    return None


def send(hwnd, message, wparam=0, lparam=0):
    return user32.SendMessageW(hwnd, message, wparam, lparam)


def test_static_page(port):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/' % port,
                                    timeout=5) as res:
            html = res.read().decode('utf-8')
    except Exception as error:
        check('page fetch', False, str(error))
        return
    check('header has Last and Open buttons',
          'id="btn-last"' in html and 'id="btn-open"' in html)
    check('header keeps the credits button',
          "openVignette('credits')" in html)


def test_page(port):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto('http://127.0.0.1:%d/' % port)
            # A plain browser page has no pywebview bridge; stub it with the
            # HTTP endpoint that carries the same switch.
            page.evaluate("""
                window.pywebview = { api: {
                  set_replay_mode: function (m) {
                    return fetch('/api/mode?mode=' + encodeURIComponent(m));
                  },
                  open_replay: function () {
                    return fetch('/api/mode?mode=open&dialog=1');
                  },
                } };
            """)
            check('scoreboard renders',
                  bool(wait_for(
                      lambda: page.evaluate(
                          "document.querySelectorAll('table.score .hero').length "
                          '> 0'), 40)))

            order = page.evaluate(
                """
                (function () {
                  var kids = Array.prototype.slice.call(
                      document.querySelector('header').children);
                  var names = kids.map(function (k) {
                    return k.id || k.className || k.tagName;
                  });
                  return names.join('|');
                })()
                """)
            check('Last and Open sit before Color, help, and Credits',
                  order.index('btn-last') < order.index('btn-open')
                  and order.index('btn-open') < order.index('hdrsep')
                  and order.index('hdrsep') < order.index('colorbtn')
                  and order.index('colorbtn') < order.index('help-wrap')
                  and order.index('help-wrap') < order.index('creditsbtn'),
                  order)
            check('Last is highlighted by default',
                  'on' in page.evaluate(
                      "document.getElementById('btn-last').className")
                  and 'on' not in page.evaluate(
                      "document.getElementById('btn-open').className"))
            check('Last heading names the newest replay',
                  page.evaluate(
                      "document.getElementById('game-heading').textContent")
                  == 'Most recent game')

            latest_map = get_state(port)['match']['map']

            # Open: the watch loop stops and the native dialog appears.
            page.click('#btn-open')
            check('open mode reaches the server',
                  bool(wait_for(
                      lambda: (get_state(port) or {}).get('mode')
                      == 'open', 10)))
            hwnd = wait_for(find_dialog, 10)
            check('file dialog opens', bool(hwnd))
            if not hwnd:
                return

            # Cancel by closing the dialog window.
            send(hwnd, WM_CLOSE)
            check('dialog closes on cancel',
                  bool(wait_for(lambda: find_dialog() is None, 10)))
            state = get_state(port) or {}
            check('cancel leaves the view frozen on the newest replay',
                  state.get('mode') == 'open'
                  and state.get('pinned_name') is None
                  and (state.get('match') or {}).get('map') == latest_map)

            # Confirm by typing a path into the edit control.
            page.click('#btn-open')
            hwnd = wait_for(find_dialog, 10)
            check('file dialog reopens', bool(hwnd))
            if not hwnd:
                return
            edit = wait_for(lambda: dialog_edit(hwnd), 5)
            check('dialog has a filename edit', bool(edit))
            open_button = dialog_open_button(hwnd)
            t_click = None
            if edit and open_button:
                import glob
                import hots
                files = sorted(
                    glob.glob(os.path.join(
                        hots.default_watch_folder(), '**', '*.StormReplay'),
                        recursive=True),
                    key=os.path.getmtime, reverse=True)

                def map_of(path):
                    name = os.path.basename(path)[:-len('.StormReplay')]
                    parts = name.split(' ', 2)
                    return parts[2] if len(parts) > 2 else name

                # Pick an older replay on a different map so the view must
                # change.
                target = next(f for f in files
                              if map_of(f) != map_of(files[0]))
                # Drop the cached decode so the pinned file really parses
                # and the loading indicator can be observed. The dialog
                # hands back slash-separated paths, so the cache key uses
                # them; pop both spellings.
                cache_path = os.path.join(ROOT, 'data', 'match_cache.json')
                try:
                    with open(cache_path, encoding='utf-8') as handle:
                        disk = json.load(handle)
                    st = os.stat(target)
                    for spelling in (target, target.replace(os.sep, '/')):
                        disk.pop('%s|%d:%d' % (spelling, st.st_mtime,
                                               st.st_size), None)
                    with open(cache_path, 'w', encoding='utf-8') as handle:
                        json.dump(disk, handle)
                except (OSError, ValueError):
                    pass
                send(edit, WM_SETTEXT, 0, target)
                t_click = time.time()
                send(open_button, 0x00F5, 0, 0)  # BM_CLICK
            check('dialog closes on confirm',
                  bool(wait_for(lambda: find_dialog() is None, 10)))
            # The indicator must show up at once, not after the poll
            # interval; sample fast enough to measure the gap.
            saw_loading_at = None
            deadline = time.time() + 10
            while time.time() < deadline:
                if (get_state(port) or {}).get('phase') == 'loading':
                    saw_loading_at = time.time()
                    break
                time.sleep(0.05)
            saw_loading = saw_loading_at is not None
            loading_gap = (saw_loading_at - t_click
                           if saw_loading_at is not None else None)
            pinned = wait_for(
                lambda: (get_state(port) or {}).get('pinned_name'), 10)
            # The watcher re-parses the pinned file on its next poll.
            changed = wait_for(
                lambda: ((get_state(port) or {}).get('match') or {})
                .get('map') != latest_map, 30)
            state = get_state(port) or {}
            check('confirmed pick pins the replay',
                  pinned == os.path.basename(target)
                  and state.get('mode') == 'open'
                  and changed,
                  str(state.get('pinned_name')))
            check('pinned parse shows the loading indicator', saw_loading)
            check('loading indicator appears within two seconds',
                  loading_gap is not None and loading_gap < 2.0,
                  str(loading_gap))
            check('status widget sits below the ghost while loading',
                  bool(wait_for(
                      lambda: 'centered' in page.evaluate(
                          "document.getElementById('phasebar').className"),
                      5)))
            check('Open is highlighted in open mode',
                  bool(wait_for(
                      lambda: 'on' in page.evaluate(
                          "document.getElementById('btn-open').className")
                      and 'on' not in page.evaluate(
                          "document.getElementById('btn-last').className"),
                      5)))
            check('Open heading names the selected replay',
                  page.evaluate(
                      "document.getElementById('game-heading').textContent")
                  == 'Selected replay')

            # Last returns to following the newest replay.
            page.click('#btn-last')
            check('last mode reaches the server',
                  bool(wait_for(
                      lambda: (get_state(port) or {}).get('mode')
                      == 'last', 10)))
            check('last mode shows the newest replay again',
                  bool(wait_for(
                      lambda: ((get_state(port) or {}).get('match') or {})
                      .get('map') == latest_map, 25)))
            check('Last is highlighted again',
                  bool(wait_for(
                      lambda: 'on' in page.evaluate(
                          "document.getElementById('btn-last').className"),
                      8)))
            check('Last heading returns to the newest replay',
                  page.evaluate(
                      "document.getElementById('game-heading').textContent")
                  == 'Most recent game')

            check('page loaded without script errors',
                  not errors, '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    folder = os.path.join(os.path.expanduser('~'), 'Documents',
                          'Heroes of the Storm')
    if not os.path.isdir(folder):
        check('replay folder present', False, folder)
        return 1

    port_file = os.path.join(ROOT, 'data', 'dashboard_port.txt')
    if os.path.exists(port_file):
        os.remove(port_file)

    # Run beside any live instance on its own port.
    env = dict(os.environ, HOTS_PORT='8910')
    proc = subprocess.Popen([PYW, os.path.join(ROOT, 'hots.py'),
                             folder], cwd=ROOT, env=env)
    port = None
    try:
        port = server_port()
        check('dashboard bound a port', bool(port), str(port))
        if not port:
            return 1
        check('dashboard answers', bool(wait_for(lambda: state_up(port), 25)))
        test_static_page(port)
        test_page(port)
    finally:
        pid = locked_pid()
        if pid:
            kill_tree(pid)
        wait_for(lambda: proc.poll() is not None, 10)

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