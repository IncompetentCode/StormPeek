"""Checks for the single-path vignette controller in webui.py.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_vignette.py

Launches the real dashboard against the replay library, loads the page
in Chromium through Playwright and drives every vignette path: talents
open and backdrop close, credits open and close-link close, alternating
reopens, a stale index, and the onclick attributes themselves. State
assertions read vigMode and vigIndex, the invariant a future vignette
must not break. The test leaves no instance running.
"""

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


def locked_pid():
    try:
        with open(os.path.join(ROOT, 'data', 'instance.lock'),
                  encoding='utf-8') as handle:
            return json.load(handle).get('pid')
    except (OSError, ValueError):
        return None


def test_static_page(port):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/' % port,
                                    timeout=5) as res:
            html = res.read().decode('utf-8')
    except Exception as error:
        check('page fetch', False, str(error))
        return
    check('page has no stale names',
          'detailOpen' not in html and 'openDetail(' not in html
          and 'openCredits(' not in html)
    check('page uses the single open path',
          "openVignette('credits')" in html and 'openVignette(' in html)


def test_page(port):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto('http://127.0.0.1:%d/' % port)
            # The talents button is drawn once the scoreboard renders.
            check('scoreboard renders',
                  bool(wait_for(
                      lambda: page.evaluate(
                          "document.querySelectorAll('.toggle').length "
                          '> 0'), 40)))

            onclick = page.evaluate(
                "document.querySelector('.toggle')"
                ".getAttribute('onclick')")
            check('talents button calls the single open path',
                  bool(onclick) and onclick.startswith(
                      "openVignette('talents', ")
                  and onclick.endswith(')'), repr(onclick))
            credits_onclick = page.evaluate(
                "document.querySelector(\"button[title='credits']\")"
                ".getAttribute('onclick')")
            check('credits button calls the single open path',
                  credits_onclick == "openVignette('credits')",
                  repr(credits_onclick))
            check('page loaded without script errors',
                  not errors, '; '.join(errors[:3]))

            # Talents: open, then close by clicking the backdrop itself.
            page.click('.toggle')
            check('talents open sets mode and index',
                  page.evaluate('vigMode') == 'talents'
                  and page.evaluate('vigIndex') == 0)
            check('talents open shows the panel',
                  page.evaluate(
                      "document.getElementById('vignette').className")
                  == 'open'
                  and page.evaluate(
                      "!!document.querySelector('#vignette .talentgrid')"))
            page.evaluate("document.getElementById('vignette').click()")
            check('backdrop close clears the state',
                  page.evaluate('vigMode') is None
                  and page.evaluate('vigIndex') == -1
                  and page.evaluate(
                      "document.getElementById('vignette').innerHTML") == '')

            # Credits: open through the header button, close through the
            # close link inside the panel.
            page.click("button[title='credits']")
            check('credits open',
                  page.evaluate('vigMode') == 'credits'
                  and page.evaluate(
                      "!!document.querySelector('#vignette .panel.credits')"))
            page.click('#vignette .panel.credits .t.close')
            check('close link clears the state',
                  page.evaluate('vigMode') is None
                  and page.evaluate('vigIndex') == -1)

            # Alternating reopens: every close leaves clean state, so the
            # next open is consistent.
            page.click('.toggle')
            page.evaluate('closeVignette()')
            page.click("button[title='credits']")
            page.evaluate('closeVignette()')
            page.click('.toggle')
            check('alternating reopens stay consistent',
                  page.evaluate('vigMode') == 'talents'
                  and page.evaluate('vigIndex') == 0)
            page.evaluate('closeVignette()')

            # A stale index must close cleanly, not draw the wrong panel.
            page.evaluate('vigIndex = 99; drawVignette();')
            check('stale index closes cleanly',
                  page.evaluate('vigMode') is None
                  and page.evaluate(
                      "document.getElementById('vignette').innerHTML") == '')

            check('no script errors after driving the page',
                  not errors, '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    folder = os.path.join(os.path.expanduser('~'), 'Documents',
                          'Heroes of the Storm')
    if not os.path.isdir(folder):
        check('replay folder present', False, folder)
        return 1

    # Drop a stale port file so the new instance's port is unambiguous.
    port_file = os.path.join(ROOT, 'data', 'dashboard_port.txt')
    if os.path.exists(port_file):
        os.remove(port_file)

    proc = subprocess.Popen([PYW, os.path.join(ROOT, 'hots.py'),
                             folder], cwd=ROOT)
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