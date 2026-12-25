"""Regression checks for the damage-taken column.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_damage_taken.py

The watcher check uses synthetic cached data. The browser check renders the
page directly and does not start a dashboard instance.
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
    check('DamageTaken is mapped per player',
          ('damage_taken', 'DamageTaken') in hots.SCORE_STATUSES)
    check('score cache version includes damage taken',
          hots.SCORESTATS_CACHE_VERSION >= 13,
          str(hots.SCORESTATS_CACHE_VERSION))
    check('self-healing and allied shielding stay separate tracks',
          ('self_healing', 'SelfHealing') in hots.SCORE_STATUSES and
          ('shielding', 'ProtectionGivenToAllies') in hots.SCORE_STATUSES)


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
                'stats': {'cc_applied': 1, 'on_fire': 2,
                          'highest_kill_streak': 7},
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
                'cc_applied': 1, 'on_fire': 2, 'highest_kill_streak': 7,
                'damage_taken': 72037,
            }]

        with patch.object(webui, 'find_newest_replay',
                          return_value=(path, stat.st_mtime, stat.st_size)), \
                patch.object(webui, 'MATCH_CACHE_PATH',
                             os.path.join(folder, 'match.json')), \
                patch.object(webui, 'read_match_stats',
                             side_effect=fake_read_stats):
            watcher.parse_newest()
        check('missing damage taken refreshes cached player stats',
              reads == [path] and
              metadata['players'][0]['stats']['damage_taken'] == 72037)
        check('damage cache refresh reaches ready state',
              watcher.state['phase'] == 'ready')


def test_browser_column():
    from playwright.sync_api import sync_playwright

    values = [29966, 32493, 34973, 72037, 16628,
              24552, 63278, 29426, 13072, 47356]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1266, 'height': 683})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.set_content(webui.PAGE.replace('poll();', ''))
            page.evaluate("""(values) => {
              var players = dummyPlayers();
              players.forEach(function (p, i) {
                p.name = 'Player ' + i;
                p.team = 0;
                p.owner = i === 0;
                p.stats.damage_taken = values[i];
                p.stats.self_healing = 15740;
                p.stats.shielding = 3685;
                p.stats.mercs = i % 3;
              });
              render({server_id: 'damage-test', phase: 'ready', mode: 'last',
                      match: {file: 'damage-test.StormReplay', players: players},
                      messages: []});
            }""", values)
            result = page.evaluate("""() => {
              const host = document.getElementById('teams');
              const headers = Array.from(document.querySelectorAll('table.score th'));
              const index = headers.findIndex(th => th.textContent === '🛡');
              const mercIndex = headers.findIndex(
                th => th.textContent === '🙇‍♂️');
              const rows = Array.from(document.querySelectorAll('table.score tbody tr'));
              return {
                index,
                header: headers[index] && headers[index].textContent,
                previousHeader: headers[index - 1] && headers[index - 1].textContent,
                nextHeader: headers[index + 1] && headers[index + 1].textContent,
                selfHeader: headers[index + 2] && headers[index + 2].textContent,
                selfHeaderTooltip: headers[index + 2] && headers[index + 2].title,
                selfValues: rows.map(row => row.cells[index + 2].textContent),
                headerTooltip: headers[index] && headers[index].title,
                mercHeader: headers[mercIndex] && headers[mercIndex].textContent,
                values: rows.map(row => row.cells[index].textContent),
                best: rows.filter(row => row.cells[index].classList.contains('best'))
                  .map(row => row.cells[index].textContent),
                horizontalOverflow: host.scrollWidth > host.clientWidth,
                verticalOverflow: host.scrollHeight > host.clientHeight,
              };
            }""")
            check('emoji columns keep the requested order',
                  result['header'] == '🛡' and
                  result['previousHeader'] == 'SIEGE' and
                  result['nextHeader'] == '💉' and
                  result['selfHeader'] == '🤳', repr(result))
            check('damage-taken header has a descriptive sort tooltip',
                  result['headerTooltip'] ==
                  'Total damage taken. Click to sort.', result['headerTooltip'])
            check('self-healing tooltip includes self-shielding only',
                  result['selfHeaderTooltip'] ==
                  'Self-healing and self-shielding. Allied shielding is not added. Click to sort.',
                  result['selfHeaderTooltip'])
            check('allied shielding is not added to self-healing values',
                  result['selfValues'] == ['15.7k'] * len(values),
                  repr(result['selfValues']))
            check('damage-taken cells show formatted replay values',
                  result['values'] == ['30.0k', '32.5k', '35.0k', '72.0k',
                                       '16.6k', '24.6k', '63.3k', '29.4k',
                                       '13.1k', '47.4k'], repr(result['values']))
            check('damage-taken leaders use the maximum value',
                  result['best'] == ['72.0k'], repr(result['best']))
            check('mercenary column uses the requested emoji',
                  result['mercHeader'] == '🙇‍♂️', result['mercHeader'])
            check('damage browser layout has no overflow',
                  not result['horizontalOverflow'] and
                  not result['verticalOverflow'], repr(result))
            page.evaluate("clickSort('damage_taken')")
            sorted_values = page.evaluate(
                'orderedPlayers.map(function (p) { return p.stats.damage_taken; })')
            check('damage-taken column sorts numerically',
                  sorted_values == sorted(values, reverse=True),
                  repr(sorted_values))
            check('damage browser has no script errors', not errors,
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
