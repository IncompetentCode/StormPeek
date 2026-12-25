"""Regression checks for the per-player longest-kill-streak column.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_kill_streak.py

The watcher check uses synthetic cached data. The browser check renders the
real page with synthetic player rows and does not start a dashboard instance.
"""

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


def test_mapping():
    check('HighestKillStreak is mapped per player',
          ('highest_kill_streak', 'HighestKillStreak') in hots.SCORE_STATUSES)
    check('score cache version includes the streak field',
          hots.SCORESTATS_CACHE_VERSION >= 12,
          str(hots.SCORESTATS_CACHE_VERSION))


def test_cached_refresh():
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'cached.StormReplay')
        with open(path, 'wb') as handle:
            handle.write(b'replay')
        stat = os.stat(path)
        signature = (path, stat.st_mtime, stat.st_size)
        metadata = {
            'file': os.path.basename(path),
            'players': [{
                'name': 'A', 'color': '#ffffff', 'user_id': 'u', 'slot_id': 0,
                'stats': {'cc_applied': 1, 'on_fire': 2},
            }],
        }
        watcher = webui.Watcher(folder)
        watcher.match_cache[signature] = (metadata, [])
        watcher.refresh_tags = lambda _path, _players: None
        reads = []

        def fake_read_stats(_path):
            reads.append(_path)
            return [{
                'user_id': 'u', 'slot_id': 0,
                'cc_applied': 1, 'on_fire': 2,
                'highest_kill_streak': 7,
            }]

        with patch.object(webui, 'find_newest_replay',
                          return_value=(path, stat.st_mtime, stat.st_size)), \
                patch.object(webui, 'MATCH_CACHE_PATH',
                             os.path.join(folder, 'match.json')), \
                patch.object(webui, 'read_match_stats',
                             side_effect=fake_read_stats):
            watcher.parse_newest()
        check('missing streak refreshes cached player stats',
              reads == [path] and
              metadata['players'][0]['stats']['highest_kill_streak'] == 7)
        check('streak cache refresh reaches ready state',
              watcher.state['phase'] == 'ready')


def test_browser_column():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 720})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.set_content(webui.PAGE.replace('poll();', ''))
            page.evaluate("""
              var players = dummyPlayers();
              var streaks = [1, 2, 3, 2, 4, 14, 8, 12, 12, 17];
              players.forEach(function (p, i) {
                p.name = 'Player ' + i;
                p.team = i % 2;
                p.owner = i === 0;
                p.stats.kills = i;
                p.stats.highest_kill_streak = streaks[i];
              });
              render({server_id: 'streak-test', phase: 'ready', mode: 'last',
                      match: {file: 'streak-test.StormReplay', players: players},
                      messages: []});
            """)
            result = page.evaluate("""() => {
              const headers = Array.from(document.querySelectorAll('table.score th'));
              const index = headers.findIndex(th => th.textContent.includes('⚔'));
              const rows = Array.from(document.querySelectorAll('table.score tbody tr'));
              const firstWithOne = rows.find(row => row.cells[index].textContent === '1');
              return {
                index: index,
                header: headers[index] && headers[index].textContent,
                previousHeader: headers[index - 1] && headers[index - 1].textContent,
                headerTooltip: headers[index] && headers[index].title,
                headerTooltips: headers.slice(1).map(th => th.title),
                value: firstWithOne && firstWithOne.cells[index].textContent,
                title: firstWithOne && firstWithOne.cells[index].title,
                best: rows.filter(row => row.cells[index].classList.contains('best'))
                  .map(row => row.cells[index].textContent),
                values: rows.map(row => row.cells[index].textContent)
              };
            }""")
            check('sword column follows deaths',
                  result['header'] == '⚔' and result['previousHeader'] == 'D' and
                  result['headerTooltip'].startswith('Longest kill streak'),
                  repr(result))
            check('column headers have descriptive tooltips',
                  all(title and title != 'sort' and 'Click to sort.' in title
                      for title in result['headerTooltips']),
                  repr(result['headerTooltips']))
            check('streak cells show values and a descriptive tooltip',
                  result['value'] == '1' and
                  result['title'] == 'Longest kill streak: 1', repr(result))
            check('streak leaders use the maximum value', result['best'] == ['17'],
                  repr(result['best']))
            page.evaluate("clickSort('highest_kill_streak')")
            sorted_values = page.evaluate("""() => {
              const headers = Array.from(document.querySelectorAll('table.score th'));
              const index = headers.findIndex(th => th.textContent.includes('⚔'));
              return Array.from(document.querySelectorAll('table.score tbody tr'))
                .map(row => Number(row.cells[index].textContent));
            }""")
            check('streak column sorts numerically',
                  sorted_values == sorted(sorted_values, reverse=True),
                  repr(sorted_values))
            check('streak browser has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_mapping()
    test_cached_refresh()
    test_browser_column()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
