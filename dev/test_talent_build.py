"""Regression checks for copying replay talent builds.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_talent_build.py

The tests use the bundled catalog and a synthetic browser page. They do not
start another dashboard instance.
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

SGT_HAMMER_BUILD = [
    'SgtHammerSiegeModeMaelstromRounds',
    'SgtHammerSiegeModeRegenerativeBioSteel',
    'SgtHammerGraduatingRange',
    'SgtHammerHeroicAbilityBluntForceGun',
    'SgtHammerHyperCoolingEngines',
    'SgtHammerNeosteelPlatingMechanicalKnowhow',
    'SgtHammerSiegeModeUltraCapacitors',
]
SGT_HAMMER_CODE = '[T3331314,SgtHammer]'


def check(name, ok, detail=''):
    total_checks[0] += 1
    line = ('PASS  ' if ok else 'FAIL  ') + name
    if detail:
        line += '   [' + detail + ']'
    print(line)
    if not ok:
        failures.append(name)


def first_choice_build(hero_id):
    tiers = hots._load_talent_build_data()['heroes'][hero_id]
    return [tier[0] for tier in tiers]


def test_build_codes():
    check('Sgt. Hammer example matches the requested format',
          hots.talent_build_code('Sgt. Hammer', SGT_HAMMER_BUILD) ==
          SGT_HAMMER_CODE)
    check('raw hero IDs are accepted',
          hots.talent_build_code('SgtHammer', SGT_HAMMER_BUILD) ==
          SGT_HAMMER_CODE)
    check('unknown hero names use the talent tier fallback',
          hots.talent_build_code('Not A Hero', SGT_HAMMER_BUILD) ==
          SGT_HAMMER_CODE)

    zagara = [
        'ZagaraMasteryCorpseFeeders', 'ZagaraCombatStyleMedusaBlades',
        'ZagaraMasteryBileDrop', 'ZagaraHeroicAbilityNydusAssault',
        'ZagaraMasteryProtectiveCoating', 'ZagaraMasteryCorrosiveSaliva',
        'ZagaraPackInstinct',
    ]
    check('real replay talent order produces the expected Zagara code',
          hots.talent_build_code('Zagara', zagara) ==
          '[T2232214,Zagara]')

    witch_doctor = first_choice_build('WitchDoctor')
    check('Nazeebo alias resolves to the catalog hero',
          hots.talent_build_code('Nazeebo', witch_doctor) ==
          '[T1111111,WitchDoctor]')
    lost_vikings = first_choice_build('LostVikings')
    check('The Lost Vikings alias resolves without punctuation',
          hots.talent_build_code('The Lost Vikings', lost_vikings) ==
          '[T1111111,LostVikings]')
    check('incomplete builds do not produce a code',
          hots.talent_build_code('Sgt. Hammer', SGT_HAMMER_BUILD[:6]) is None)
    check('unknown talents do not produce a code',
          hots.talent_build_code('Sgt. Hammer', ['unknown'] * 7) is None)


def test_cached_build_refresh():
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'cached.StormReplay')
        with open(path, 'wb') as handle:
            handle.write(b'replay')
        stat = os.stat(path)
        signature = (path, stat.st_mtime, stat.st_size)
        player = {
            'name': 'Build Tester', 'hero': 'Sgt. Hammer', 'skin': None,
            'team': 0, 'result': 'Win', 'user_id': 1, 'slot_id': 2,
            'color': '#ffffff',
        }
        metadata = {'file': 'cached.StormReplay', 'players': [player]}
        row = {
            'user_id': 1, 'slot_id': 2, 'talent_ids': SGT_HAMMER_BUILD,
            'talent_levels': [1, 4, 7, 10, 13, 16, 20],
            'cc_applied': 0, 'on_fire': 0, 'highest_kill_streak': 0,
            'damage_taken': 0,
        }
        cache_path = os.path.join(folder, 'match.json')
        watcher = webui.Watcher(folder)
        watcher.refresh_tags = lambda _path, _players: None
        with patch.object(webui, 'MATCH_CACHE_PATH', cache_path), \
                patch.object(webui, 'find_newest_replay',
                             return_value=signature), \
                patch.object(webui, 'load_replay',
                             return_value=(metadata, [])) as decode, \
                patch.object(webui, 'read_match_stats', return_value=[row]):
            watcher.parse_newest()
        check('cached replay refresh derives the build code',
              watcher.state['match']['players'][0]['stats']['build_code'] ==
              SGT_HAMMER_CODE)
        check('cached replay refresh does not decode again', decode.call_count == 1)

        second = webui.Watcher(folder)
        second.refresh_tags = lambda _path, _players: None
        with patch.object(webui, 'MATCH_CACHE_PATH', cache_path), \
                patch.object(webui, 'find_newest_replay',
                             return_value=signature), \
                patch.object(webui, 'load_replay',
                             side_effect=AssertionError('unexpected decode')):
            second.parse_newest()
        check('stored build code survives a subsequent cached read',
              second.state['match']['players'][0]['stats']['build_code'] ==
              SGT_HAMMER_CODE)


def test_browser_copy():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.set_content(webui.PAGE.replace('poll();', ''))
            page.evaluate("""() => {
              var players = dummyPlayers();
              players.forEach(function (p, i) {
                p.team = i === 0 ? 0 : 1;
                p.owner = i === 0;
              });
              var player = players[0];
              player.name = 'Build Tester';
              player.hero = 'Sgt. Hammer';
              player.tag = '#12345';
              player.stats.talents = [1, 4, 7, 10, 13, 16, 20].map(
                function (level) {
                  return {level: level, name: 'Talent', icon: null,
                          description: ''};
                });
              player.stats.build_code = '[T3331314,SgtHammer]';
              render({server_id: 'talent-build-test', phase: 'ready',
                      mode: 'last',
                      match: {file: 'build-test', players: players},
                      messages: []});
              openVignette('talents', 0);
              window.__copiedBuild = '';
              Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: {writeText: function (text) {
                  window.__copiedBuild = text;
                  return Promise.resolve();
                }}
              });
            }""")
            check('talent vignette shows the copy control',
                  page.locator('.copy-build').count() == 1 and
                  page.locator('.copy-build').get_attribute('data-build') ==
                  SGT_HAMMER_CODE)
            check('talent vignette displays the generated build code',
                  page.locator('.buildcode').inner_text() == SGT_HAMMER_CODE)
            page.evaluate("copyTag(document.querySelector('.tagcopy'))");
            page.wait_for_function("window.__copiedBuild === '#12345'");
            check('BattleTag copying still uses the shared clipboard helper',
                  page.evaluate('window.__copiedBuild') == '#12345')
            page.click('.copy-build')
            page.wait_for_function(
                "window.__copiedBuild === '[T3331314,SgtHammer]'")
            check('copy control writes the exact build string to clipboard',
                  page.evaluate('window.__copiedBuild') == SGT_HAMMER_CODE)
            check('copy control shows feedback without closing the vignette',
                  page.locator('.copy-build').inner_text() == 'copied' and
                  page.evaluate('vigMode') == 'talents')
            page.wait_for_timeout(1300)
            check('copy feedback restores the button label',
                  page.locator('.copy-build').inner_text() ==
                  'Copy talent build')

            page.evaluate("""() => {
              lastState.match.players[0].stats.build_code = null;
              drawVignette();
            }""")
            check('missing build code disables the copy control',
                  page.locator('.copy-build').is_disabled() and
                  page.locator('.copy-build').get_attribute('data-build') is None)
            check('talent build browser has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_build_codes()
    test_cached_build_refresh()
    test_browser_copy()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
