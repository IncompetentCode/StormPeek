"""Checks for the single-path vignette controller in webui.py.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_vignette.py

Launches the real dashboard against the replay library, loads the page
in Chromium through Playwright and drives every vignette path: talents
open and backdrop close, credits open and close-link close, alternating
reopens, a stale index, and the onclick attributes themselves. State
assertions read vigMode and vigIndex, the invariant a future vignette
must not break. It also checks that the music popup appears left of Last,
changes volume, and fades out when the track stops, and that the icon has
no title tooltip. The test leaves no instance running.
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
    for name in ('medicare4all', 'dinowitlaser'):
        try:
            with urllib.request.urlopen(
                    'http://127.0.0.1:%d/audio/%s.mp3' % (port, name),
                    timeout=5) as res:
                payload = res.read()
                content_type = res.headers.get_content_type()
            with open(os.path.join(ROOT, 'assets', 'audio',
                                   '%s.mp3' % name), 'rb') as handle:
                expected = handle.read()
            check('bundled %s sound is served' % name,
                  content_type == 'audio/mpeg' and payload == expected)
        except Exception as error:
            check('bundled %s sound is served' % name, False, str(error))


def test_page(port):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 720})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto('http://127.0.0.1:%d/' % port)
            # Hero names are the talent controls once the scoreboard renders.
            check('scoreboard renders',
                  bool(wait_for(
                      lambda: page.evaluate(
                          "document.querySelectorAll('table.score .hero').length "
                          '> 0'), 40)))
            header_height_before_music = page.evaluate(
                "document.querySelector('header').getBoundingClientRect().height")
            initial_gall = (
                page.locator('#gall-emoji').get_attribute('src')
                == '/appicon.png'
                and page.locator('#gall-toggle').evaluate(
                    "e => !e.hasAttribute('title')"))
            page.click('#gall-toggle')
            check('Gall Cool toggles to Gall Wow and plays bundled music',
                  initial_gall and bool(wait_for(
                      lambda: page.evaluate(
                          "gallWowOn && "
                          "document.getElementById('gall-wow-sound').currentTime > 0 && "
                          "!document.getElementById('gall-wow-sound').paused && "
                          "document.getElementById('music-popup').classList.contains('show')"),
                      10))
                  and page.locator('#gall-emoji').get_attribute('src')
                  == '/gall_wow.png'
                  and page.locator('#gall-toggle').evaluate(
                      "e => !e.hasAttribute('title')"))
            check('music popup sits left of Last and has a volume slider',
                  page.locator('#music-popup').evaluate(
                      "e => e.classList.contains('show')")
                  and page.evaluate("""() => {
                    const popup = document.getElementById('music-popup')
                      .getBoundingClientRect();
                    const last = document.getElementById('btn-last')
                      .getBoundingClientRect();
                    return popup.right <= last.left;
                  }""")
                  and page.locator('#music-volume').count() == 1)
            check('music popup does not stretch the title bar',
                  abs(page.evaluate(
                      "document.querySelector('header').getBoundingClientRect().height")
                      - header_height_before_music) < 1)
            check('visualizer has 40 smooth logarithmic pastel bands',
                  page.evaluate("""() => {
                    const canvas = document.getElementById('music-visualizer');
                    const firstRatio = musicBandFrequency(10, 12000) /
                      musicBandFrequency(0, 12000);
                    const secondRatio = musicBandFrequency(20, 12000) /
                      musicBandFrequency(10, 12000);
                    return canvas.width === 120 && canvas.height === 32
                      && MUSIC_BANDS === 40 && musicBandLevels.length === 40
                      && MUSIC_FFT_SIZE === 4096
                      && musicAnalyser.fftSize === MUSIC_FFT_SIZE
                      && musicFrequencies instanceof Float32Array
                      && musicBandTargets.length === MUSIC_BANDS
                      && musicBandFloor.length === MUSIC_BANDS
                      && musicBandCeiling.length === MUSIC_BANDS
                      && Math.abs(firstRatio - secondRatio) < 0.000001
                      && MUSIC_ATTACK_RATE > MUSIC_RELEASE_RATE
                      && musicBandColor(0) !== musicBandColor(20);
                  }"""))
            page.locator('#music-volume').evaluate(
                "e => { e.value = '0.35'; "
                "e.dispatchEvent(new Event('input', {bubbles: true})); }")
            check('music volume slider controls playback',
                  abs(page.evaluate(
                      "document.getElementById('gall-wow-sound').volume")
                      - 0.35) < 0.001)
            page.click('#gall-toggle')
            check('Gall Cool restores and stops bundled music',
                  bool(wait_for(
                      lambda: page.evaluate(
                          "gallWowOn === false && "
                          "document.getElementById('gall-wow-sound').paused && "
                          "document.getElementById('gall-wow-sound').currentTime === 0 && "
                          "getComputedStyle(document.getElementById('music-popup')).display === 'none'"),
                      3))
                  and page.locator('#gall-emoji').get_attribute('src')
                  == '/appicon.png')
            check('table has no separate Talents buttons',
                  page.evaluate(
                      "document.querySelectorAll('table.score .toggle').length")
                  == 0)
            check('footer keeps the compact team summary',
                  page.locator('.scorefoot .side').count() == 2
                  and page.locator('.scorefoot .teamcard').count() == 0
                  and page.locator('.scorefoot .lv').count() == 2)
            fit_results = []
            for width, height in ((1280, 720), (1540, 866), (1600, 900)):
                page.set_viewport_size({'width': width, 'height': height})
                page.wait_for_timeout(150)
                fit_results.append(page.evaluate("""() => {
                  const host = document.getElementById('teams');
                  const table = document.querySelector('table.score');
                  const foot = document.querySelector('.scorefoot');
                  return host.scrollHeight <= host.clientHeight
                    && host.scrollWidth <= host.clientWidth
                    && table.scrollWidth <= table.clientWidth
                    && foot.scrollWidth <= foot.clientWidth;
                }"""))
            page.set_viewport_size({'width': 1280, 'height': 720})
            check('scoreboard fits all tested viewports', all(fit_results),
                  repr(fit_results))

            onclick = page.evaluate(
                "document.querySelector('table.score .hero')"
                ".getAttribute('onclick')")
            check('hero name calls the single open path',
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

            page.hover('#helpbtn')
            check('help hover shows replay notes without a vignette',
                  page.evaluate(
                      "getComputedStyle(document.getElementById('replay-help'))"
                      ".display") == 'block'
                  and page.evaluate('vigMode') is None
                  and page.evaluate(
                      "!!document.querySelector('#replay-help br')")
                  and 'automatically' in page.text_content('#replay-help')
                  and 'incomplete' in page.text_content('#replay-help'))
            page.mouse.move(0, 0)
            check('help popup hides after hover',
                  page.evaluate(
                      "getComputedStyle(document.getElementById('replay-help'))"
                      ".display") == 'none')

            # Talents: open from the hero name, then close on the backdrop.
            page.click('table.score .hero')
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
            page.click('#medicare4all-credit')
            check('MEDICARE4ALL click plays bundled audio',
                  bool(wait_for(lambda: page.evaluate(
                      "document.getElementById('medicare4all-sound')"
                      ".currentTime > 0 && "
                      "!document.getElementById('medicare4all-sound').paused"),
                      5)))
            page.click('#dinowitlaser-credit')
            check('DinoWitLaser click plays bundled audio',
                  bool(wait_for(lambda: page.evaluate(
                      "document.getElementById('dinowitlaser-sound')"
                      ".currentTime > 0 && "
                      "!document.getElementById('dinowitlaser-sound').paused"),
                      5)))
            page.click('#vignette .panel.credits .t.close')
            check('close link clears the state',
                  page.evaluate('vigMode') is None
                  and page.evaluate('vigIndex') == -1)

            # Alternating reopens: every close leaves clean state, so the
            # next open is consistent.
            page.click('table.score .hero')
            page.evaluate('closeVignette()')
            page.click("button[title='credits']")
            page.evaluate('closeVignette()')
            page.click('table.score .hero')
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