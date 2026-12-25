"""Regression checks for audio metadata and the music track banner.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_music_track.py

The test uses an isolated HTTP server on an ephemeral port. It does not start
or stop the normal dashboard and does not touch its lock or port files.
"""

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import webui
from audio_metadata import read_audio_title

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


def wait_for(predicate, timeout, interval=0.2):
    import time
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


def syncsafe(value):
    return bytes(((value >> 21) & 0x7f, (value >> 14) & 0x7f,
                  (value >> 7) & 0x7f, value & 0x7f))


def id3v23_title(title):
    payload = b'\x03' + title.encode('utf-8')
    frame = (b'TIT2' + len(payload).to_bytes(4, 'big') + b'\x00\x00' +
             payload)
    return b'ID3\x03\x00\x00' + syncsafe(len(frame)) + frame


def test_metadata():
    opus = os.path.join(ROOT, 'assets', 'audio',
                        'my_hero_of_the_storm.opus')
    check('Opus TITLE comment is read from the bundled music',
          read_audio_title(opus) == 'My Hero of the Storm ♥',
          repr(read_audio_title(opus)))
    with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as handle:
        handle.write(id3v23_title('my hero of the storm'))
        mp3 = handle.name
    try:
        check('ID3v2 TIT2 title is read without a hardcoded fallback',
              read_audio_title(mp3) == 'my hero of the storm',
              repr(read_audio_title(mp3)))
    finally:
        os.unlink(mp3)
    with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as handle:
        handle.write(b'not an audio file')
        invalid = handle.name
    try:
        check('missing metadata returns no title', read_audio_title(invalid) is None)
    finally:
        os.unlink(invalid)


class FakeWatcher:
    lock = threading.Lock()
    state = {
        'server_id': 'music-track-test', 'mode': 'last', 'phase': 'empty',
        'status': 'no replay', 'match': None, 'messages': [],
    }


def status(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def test_browser(base):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1266, 'height': 683})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto(base + '/')
            header_before = page.evaluate(
                "document.querySelector('header').getBoundingClientRect().height")
            page.click('#gall-toggle')
            title = 'My Hero of the Storm ♥'
            ready = wait_for(lambda: page.evaluate(
                "gallWowOn && !document.getElementById('gall-wow-sound').paused && "
                "document.getElementById('music-popup').classList.contains('show') && "
                "document.getElementById('music-track-text').textContent === " +
                json.dumps(title)), 10)
            check('playback loads the title from the audio metadata', bool(ready),
                  repr(page.text_content('#music-track-text')))
            if not ready:
                return
            check('both scrolling copies contain the tagged title',
                  page.text_content('#music-track-copy') == title)
            layout = page.evaluate("""() => {
              const popup = document.getElementById('music-popup').getBoundingClientRect();
              const volume = document.getElementById('music-volume').getBoundingClientRect();
              const controls = document.querySelector('.music-controls').getBoundingClientRect();
              const track = document.getElementById('music-track').getBoundingClientRect();
              const header = document.querySelector('header').getBoundingClientRect();
              const last = document.getElementById('btn-last').getBoundingClientRect();
              return {
                belowVolume: track.top >= volume.bottom,
                trackFits: track.height === 14,
                trackMatchesVolume: track.width === volume.width &&
                  controls.width === volume.width &&
                  Math.abs(track.left - volume.left) < 0.01 &&
                  Math.abs(track.right - volume.right) < 0.01,
                popupInsideHeader: popup.top >= 0 && popup.bottom <= header.bottom + 1,
                popupLeftOfLast: popup.right <= last.left,
                headerHeight: header.height,
                documentOverflow: document.documentElement.scrollWidth > innerWidth ||
                  document.documentElement.scrollHeight > innerHeight,
              };
            }""")
            check('track banner matches the slider width and fits the popup',
                  layout['belowVolume'] and layout['trackFits'] and
                  layout['trackMatchesVolume'] and layout['popupInsideHeader'],
                  repr(layout))
            check('music popup stays left of Last without document overflow',
                  layout['popupLeftOfLast'] and not layout['documentOverflow'],
                  repr(layout))
            check('track banner does not stretch the title bar',
                  abs(layout['headerHeight'] - header_before) < 1,
                  '%s -> %s' % (header_before, layout['headerHeight']))
            animation = page.evaluate("""() => {
              const style = getComputedStyle(
                document.getElementById('music-track-scroll'));
              return {name: style.animationName, duration: style.animationDuration,
                transform: style.transform};
            }""")
            page.wait_for_timeout(600)
            moved = page.evaluate(
                "getComputedStyle(document.getElementById('music-track-scroll')).transform")
            check('track title scrolls slowly',
                  animation['name'] == 'musicTrackScroll' and
                  animation['duration'] == '24s' and moved != animation['transform'],
                  repr(animation) + ' -> ' + moved)
            page.locator('#music-volume').evaluate(
                "e => { e.value = '0.35'; "
                "e.dispatchEvent(new Event('input', {bubbles: true})); }")
            check('volume slider still controls the music',
                  abs(page.evaluate(
                      "document.getElementById('gall-wow-sound').volume") - 0.35) < 0.001)
            page.click('#gall-toggle')
            stopped = wait_for(lambda: page.evaluate(
                "document.getElementById('gall-wow-sound').paused && "
                "getComputedStyle(document.getElementById('music-popup')).display === 'none'"), 3)
            check('stopping music hides the track popup', bool(stopped))
            check('music track browser has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_metadata()
    webui.Handler.watcher = FakeWatcher()
    server = ThreadingHTTPServer(('127.0.0.1', 0), webui.Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = 'http://127.0.0.1:%d' % server.server_address[1]
    try:
        metadata_url = base + '/api/audio-metadata?file=my_hero_of_the_storm.opus'
        with urllib.request.urlopen(metadata_url, timeout=5) as response:
            payload = json.loads(response.read().decode('utf-8'))
            content_type = response.headers.get_content_type()
        check('local metadata endpoint returns the tagged title',
              content_type == 'application/json' and
              payload == {'title': 'My Hero of the Storm ♥'}, repr(payload))
        check('metadata endpoint rejects unknown audio files',
              status(base + '/api/audio-metadata?file=missing.mp3') == 404)
        traversal = urllib.parse.quote('../../hots.py', safe='')
        check('metadata endpoint rejects path traversal',
              status(base + '/api/audio-metadata?file=' + traversal) == 404)
        test_browser(base)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
