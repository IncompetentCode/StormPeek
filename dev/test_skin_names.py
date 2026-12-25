"""Regression checks for replay skin names and player-line badges.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_skin_names.py

The browser check renders the page directly and does not start a dashboard.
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


def test_skin_values():
    check('stored skin identifier is preserved',
          hots.replay_skin({'m_skin': b'WitchDoctorWinter'}) ==
          'WitchDoctorWinter')
    check('string skin identifiers are preserved',
          hots.replay_skin({'m_skin': 'NovaUltimate'}) == 'NovaUltimate')
    check('random hero placeholder is not presented as a skin',
          hots.replay_skin({'m_skin': b'Random'}) is None)
    check('missing skin is blank', hots.replay_skin({}) is None)


def test_catalog():
    check('base skin uses its full display name',
          webui.SKIN_NAMES.get('WitchDoctorWinter') ==
          'Gingerdread Nazeebo')
    check('variant skin uses its tint display name',
          webui.SKIN_NAMES.get('OrpheaMobster19Var2') ==
          'Lovely Baby-Face Orphea')
    check('catalog has no blank names',
          all(isinstance(name, str) and name.strip()
              for name in webui.SKIN_NAMES.values()))


def test_cached_skin_migration():
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'cached.StormReplay')
        with open(path, 'wb') as handle:
            handle.write(b'replay')
        stat = os.stat(path)
        signature = (path, stat.st_mtime, stat.st_size)
        key = '%s|%d:%d' % (path, stat.st_mtime, stat.st_size)
        old_metadata = {
            'file': os.path.basename(path),
            'players': [{'name': 'A', 'color': '#ffffff', 'user_id': 'u',
                         'slot_id': 0}],
        }
        new_metadata = {
            'file': os.path.basename(path),
            'players': [{'name': 'A', 'color': '#ffffff', 'user_id': 'u',
                         'slot_id': 0, 'skin': 'WitchDoctorWinter'}],
        }
        cache_path = os.path.join(folder, 'match.json')
        with open(cache_path, 'w', encoding='utf-8') as handle:
            json.dump({key: [old_metadata, []]}, handle)
        stats = [{'user_id': 'u', 'slot_id': 0, 'cc_applied': 0,
                  'on_fire': 0, 'highest_kill_streak': 1, 'awards': []}]
        common = [
            patch.object(webui, 'find_newest_replay',
                         return_value=signature),
            patch.object(webui, 'MATCH_CACHE_PATH', cache_path),
            patch.object(webui, 'read_match_stats', return_value=stats),
        ]
        watcher = webui.Watcher(folder)
        watcher.refresh_tags = lambda _path, _players: None
        with common[0], common[1], common[2], \
                patch.object(webui, 'load_replay',
                             return_value=(new_metadata, [])) as decode:
            watcher.parse_newest()
        check('old cached rows decode once to add skin metadata',
              decode.call_count == 1 and
              watcher.state['match']['players'][0]['skin'] ==
              'WitchDoctorWinter')

        current_watcher = webui.Watcher(folder)
        current_watcher.refresh_tags = lambda _path, _players: None
        with common[0], common[1], common[2], \
                patch.object(webui, 'load_replay',
                             side_effect=AssertionError('unexpected decode')) as decode:
            current_watcher.parse_newest()
        check('current cached rows reuse skin metadata',
              decode.call_count == 0 and
              current_watcher.state['match']['players'][0]['skin'] ==
              'WitchDoctorWinter')


def test_browser_layout():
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
              var skins = ['WitchDoctorWinter', 'OrpheaMobster19Var2',
                           'FalstadPirateVar4', 'DiabloSummer18Var2',
                           'BrightwingBright19Var1', 'TyrandeSuperVar3',
                           'IllidanWar3', 'UnknownSkin', 'NovaUltimate',
                           null];
              players.forEach(function (p, i) {
                p.name = 'Player ' + i;
                p.hero = 'Hero ' + i;
                p.skin = skins[i];
                p.tag = '#' + (1000 + i);
                p.team = i < 5 ? 0 : 1;
                p.owner = i === 0;
                p.tandem = i < 2 ? 'party-a' : null;
                p.stats.awards = i === 0 ? ['MVP'] : [];
              });
              render({server_id: 'skin-test', phase: 'ready', mode: 'last',
                      match: {file: 'skin-test.StormReplay', players: players},
                      messages: []});
            """)
            result = page.evaluate("""() => {
              const row = document.querySelector('table.score tbody tr');
              const host = document.getElementById('teams');
              return {
                heroChildren: Array.from(row.querySelector('.herorow').children)
                  .map(element => element.className),
                playerChildren: Array.from(row.querySelector('.pl').children)
                  .map(element => element.className),
                skin: row.querySelector('.skin').textContent,
                skinTitle: row.querySelector('.skin').title,
                variantSkin: document.querySelectorAll(
                  'table.score tbody tr')[1].querySelector('.skin').textContent,
                fallbackSkin: document.querySelectorAll(
                  'table.score tbody tr')[7].querySelector('.skin').textContent,
                fallbackTitle: document.querySelectorAll(
                  'table.score tbody tr')[7].querySelector('.skin').title,
                skinImages: document.querySelectorAll('.skin img').length,
                heroBadges: row.querySelectorAll(
                  '.herorow .groupbadge, .herorow .award').length,
                playerGroupBadges: row.querySelectorAll(
                  '.pl .groupbadge').length,
                playerAwards: row.querySelectorAll('.pl .award').length,
                tag: row.querySelector('.tagcopy').getAttribute('data-tag'),
                tagCopy: row.querySelector('.tagcopy').getAttribute('onclick'),
                blankSkins: Array.from(document.querySelectorAll(
                  'table.score tbody tr')).filter(
                    row => !row.querySelector('.skin')).length,
                horizontalOverflow: host.scrollWidth > host.clientWidth,
                verticalOverflow: host.scrollHeight > host.clientHeight,
              };
            }""")
            check('skin text sits beside the hero name',
                  result['heroChildren'] == ['hero', 'skin'] and
                  result['skin'] == 'Gingerdread Nazeebo', repr(result))
            check('full display name and raw ID remain in the tooltip',
                  result['skinTitle'] ==
                  'Replay skin: Gingerdread Nazeebo '
                  '(internal ID: WitchDoctorWinter)', result['skinTitle'])
            check('variant tint uses its official display name',
                  result['variantSkin'] == 'Lovely Baby-Face Orphea',
                  result['variantSkin'])
            check('unknown ID falls back to the raw text',
                  result['fallbackSkin'] == 'UnknownSkin' and
                  result['fallbackTitle'] == 'Replay skin ID: UnknownSkin',
                  repr(result))
            check('no skin image is rendered', result['skinImages'] == 0)
            check('group and award badges move to the player line',
                  result['heroBadges'] == 0 and
                  result['playerGroupBadges'] == 1 and
                  result['playerAwards'] == 1 and
                  result['playerChildren'] ==
                  ['playername', 'tagcopy', 'plbadges'], repr(result))
            check('battle tag copy control is preserved',
                  result['tag'] == '#1000' and
                  result['tagCopy'] == 'copyTag(this)', repr(result))
            check('missing skin leaves no empty skin element',
                  result['blankSkins'] == 1, str(result['blankSkins']))
            check('browser layout has no table overflow',
                  not result['horizontalOverflow'] and
                  not result['verticalOverflow'], repr(result))
            page.click('table.score .hero')
            check('hero name still opens Talents',
                  page.evaluate('vigMode') == 'talents')
            check('skin browser has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_skin_values()
    test_catalog()
    test_cached_skin_migration()
    test_browser_layout()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
