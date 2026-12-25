"""Regression checks for party values, cache migration, and group badges.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_party_indicator.py

The test uses synthetic players and a mocked helper result. It does not start
the dashboard or read the user's replay library.
"""

import json
import os
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import hots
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


def lobby_rows():
    return [
        {'name': 'Alpha', 'battle_tag': 'Alpha#1', 'owner': True,
         'party_value': '101'},
        {'name': 'Beta', 'battle_tag': 'Beta#2', 'owner': False,
         'party_value': '101'},
        {'name': 'Gamma', 'battle_tag': 'Gamma#3', 'owner': False,
         'party_value': None},
    ]


def players():
    return [{'name': row['name'], 'color': '#ffffff', 'tandem': None,
             'skin': None} for row in lobby_rows()]


def write_json(path, value):
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump(value, handle)


def test_tag_cache_migration():
    path = r'C:\\replays\\party.StormReplay'
    rows = lobby_rows()
    old_rows = [{k: v for k, v in row.items() if k != 'party_value'}
                for row in rows]
    with tempfile.TemporaryDirectory() as folder:
        cache_path = os.path.join(folder, 'tags.json')
        write_json(cache_path, {path: old_rows})
        with patch.object(webui, 'TAG_CACHE_PATH', cache_path), \
                patch.object(hots, 'read_battletags', return_value=rows) as read:
            watcher = webui.Watcher(folder)
            current = players()
            watcher.refresh_tags(path, current)
        check('party values replace empty init-data values',
              [p['tandem'] for p in current] == ['101', '101', None])
        check('tags and owner still come from the helper',
              current[0]['tag'] == 'Alpha#1' and current[0]['owner'] and
              not current[1]['owner'])
        with open(cache_path, encoding='utf-8') as handle:
            cache = json.load(handle)
        check('old tag cache is versioned',
              cache.get('__version__') == webui.TAG_CACHE_VERSION and
              all('party_value' in row for row in cache[path]))
        with patch.object(webui, 'TAG_CACHE_PATH', cache_path), \
                patch.object(hots, 'read_battletags') as read:
            watcher.refresh_tags(path, current)
        check('versioned tag cache is reused', read.call_count == 0)


def test_cached_match_refresh():
    rows = lobby_rows()
    old_rows = [{k: v for k, v in row.items() if k != 'party_value'}
                for row in rows]
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'party.StormReplay')
        with open(path, 'wb') as handle:
            handle.write(b'replay')
        stat = os.stat(path)
        key = '%s|%d:%d' % (path, stat.st_mtime, stat.st_size)
        metadata = {'file': os.path.basename(path), 'players': players()}
        tag_path = os.path.join(folder, 'tags.json')
        match_path = os.path.join(folder, 'match.json')
        write_json(tag_path, {path: old_rows})
        write_json(match_path, {key: [metadata, []]})
        with patch.object(webui, 'TAG_CACHE_PATH', tag_path), \
                patch.object(webui, 'MATCH_CACHE_PATH', match_path), \
                patch.object(webui, 'find_newest_replay',
                             return_value=(path, stat.st_mtime, stat.st_size)), \
                patch.object(webui, 'load_replay',
                             side_effect=AssertionError('unexpected decode')) as decode, \
                patch.object(hots, 'read_battletags', return_value=rows):
            watcher = webui.Watcher(folder)
            try:
                watcher.parse_newest()
                error = None
            except Exception as exc:
                error = exc
        check('cached match reaches ready state',
              error is None and watcher.state['phase'] == 'ready',
              str(error or ''))
        check('cached match does not decode again', decode.call_count == 0)
        check('cached match receives party values',
              [p['tandem'] for p in watcher.state['match']['players']] ==
              ['101', '101', None])


def test_browser_badges():
    from playwright.sync_api import sync_playwright

    html = webui.PAGE.replace('poll();', '')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.set_content(html)
            page.evaluate("""
              var players = dummyPlayers();
              var assignments = [
                [0, 0, 'party-a'], [1, 0, 'party-a'],
                [2, 0, 'party-b'], [3, 0, 'party-b'], [4, 0, null],
                [5, 1, 'party-c'], [6, 1, 'party-c'],
                [7, 1, 'party-d'], [8, 1, 'party-d'], [9, 1, null]
              ];
              players.forEach(function (p, i) { p.owner = i === 0; });
              assignments.forEach(function (a) {
                players[a[0]].team = a[1];
                players[a[0]].tandem = a[2];
              });
              render({server_id: 'party-test', phase: 'ready', mode: 'last',
                      match: {file: 'party-test.StormReplay', players: players},
                      messages: []});
            """)
            badges = page.locator('.groupbadge').all_text_contents()
            check('shared party values render per-team badges',
                  badges == ['G1', 'G1', 'G2', 'G2',
                             'G1', 'G1', 'G2', 'G2'], repr(badges))
            check('browser has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_tag_cache_migration()
    test_cached_match_refresh()
    test_browser_badges()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
