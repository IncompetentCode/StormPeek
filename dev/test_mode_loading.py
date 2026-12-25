"""Regression checks for the Open to Last loading transition.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_mode_loading.py

The watcher tests use temporary files and synthetic cached data. The browser
check renders the real page without starting a dashboard instance.
"""

import os
import sys
import tempfile
import threading
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import webui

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


def test_last_enters_loading():
    with tempfile.TemporaryDirectory() as folder:
        watcher = webui.Watcher(folder)
        watcher.state.update({'phase': 'ready', 'status': 'ready',
                              'mode': 'open'})
        watcher.set_mode('last')
        check('Last enters loading immediately',
              watcher.state['phase'] == 'loading' and
              watcher.state['status'] == 'loading replay data')
        check('Last clears the pinned replay',
              watcher.state['mode'] == 'last' and watcher.pinned is None)


def test_cached_match_stays_loading():
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'cached.StormReplay')
        with open(path, 'wb') as handle:
            handle.write(b'replay')
        stat = os.stat(path)
        signature = (path, stat.st_mtime, stat.st_size)
        metadata = {'players': [{'name': 'A', 'color': '#ffffff'}]}
        watcher = webui.Watcher(folder)
        watcher.match_cache[signature] = (metadata, [])
        started = threading.Event()
        release = threading.Event()
        errors = []

        def slow_refresh(_path, _players):
            started.set()
            release.wait(5)

        def parse():
            try:
                watcher.parse_newest()
            except Exception as error:
                errors.append(error)

        watcher.refresh_tags = slow_refresh
        with patch.object(webui, 'find_newest_replay',
                          return_value=(path, stat.st_mtime, stat.st_size)), \
                patch.object(webui, 'MATCH_CACHE_PATH',
                             os.path.join(folder, 'missing-cache.json')), \
                patch.object(webui, 'load_replay',
                             side_effect=AssertionError('unexpected decode')):
            thread = threading.Thread(target=parse)
            thread.start()
            did_start = started.wait(3)
            check('cached match shows loading during tag refresh',
                  did_start and watcher.state['phase'] == 'loading',
                  watcher.state['phase'])
            release.set()
            thread.join(5)
        check('cached match finishes without errors',
              not thread.is_alive() and not errors and
              watcher.state['phase'] == 'ready', str(errors))


def test_browser_loading_animation():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.set_content(webui.PAGE.replace('poll();', ''))
            page.evaluate("""
              render({server_id: 'loading-test', phase: 'loading',
                      status: 'loading replay data', mode: 'last',
                      match: null, messages: []});
            """)
            check('loading overlay is visible',
                  'show' in page.locator('#dimmer').get_attribute('class') and
                  'show' in page.locator('#loademoji').get_attribute('class'))
            check('loading spinner is running',
                  page.evaluate("""
                    document.getAnimations().some(function (a) {
                      return a.animationName === 'spin' &&
                             a.playState === 'running';
                    })
                  """))
            check('loading page has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_last_enters_loading()
    test_cached_match_stays_loading()
    test_browser_loading_animation()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
