"""Build current talent tables and local WebP icons from heroes-assets.

The current Heroes of the Storm data supplies replay talent IDs, names,
descriptions, and icon locations. Icons are cropped from the WebP sheets and
stored in assets/talent_icons so the dashboard does not download images.

Run after a game update:

    python dev/fetch_talent_names.py --force
    python dev/fetch_talent_names.py --builds-only
"""

import concurrent.futures
import html
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import urllib.request

from PIL import Image

REPO = 'myrddraall/heroes-assets'
RAW = 'https://raw.githubusercontent.com/%s/main/' % REPO
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(ROOT, 'assets')
OUT = os.path.join(ASSET_DIR, 'talent_names.json')
ICONS_OUT = os.path.join(ASSET_DIR, 'talent_icons.json')
DESC_OUT = os.path.join(ASSET_DIR, 'talent_desc.json')
BUILD_OUT = os.path.join(ASSET_DIR, 'talent_builds.json')
ICON_DIR = os.path.join(ASSET_DIR, 'talent_icons')


def _get_bytes(path):
    req = urllib.request.Request(RAW + path, headers={'User-Agent': 'HotsSpy'})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def _get_json(path):
    return json.loads(_get_bytes(path))


def _clean_description(value):
    if not value:
        return ''

    def scaling(match):
        try:
            percent = float(match.group(1)) * 100
        except ValueError:
            return ''
        if not math.isfinite(percent):
            return ''
        percent = round(percent, 6)
        sign = '+' if percent >= 0 else ''
        return ' (%s%s%% per level)' % (sign, format(percent, 'g'))

    value = re.sub(r'~~([^~]+)~~', scaling, value)
    value = re.sub(r'<n\s*/>', ' ', value, flags=re.I)
    value = re.sub(r'<img\b[^>]*>', '', value, flags=re.I)
    value = re.sub(r'<[^>]+>', '', value)
    value = html.unescape(value)
    return re.sub(r'\s+', ' ', value).strip()


def _alias_key(value):
    return re.sub(r'[^a-z0-9]', '', (value or '').lower())


def _fetch_hero(hero_id):
    try:
        hero = _get_json('live/heroes/%s.json' % hero_id)
        strings = _get_json('live/strings/en-US/heroes/%s.json' % hero_id)
        return hero_id, hero, strings, None
    except Exception as error:
        return hero_id, None, None, error


def _current_tables():
    index = _get_json('live/heroes/index.json')
    hero_rows = {row['id']: row for row in index}
    hero_ids = sorted(hero_rows)
    tables = {'names': {}, 'icons': {}, 'descs': {}, 'builds': {},
              'aliases': {}}
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(_fetch_hero, hero_ids)
        for hero_id, hero, strings, error in results:
            if error:
                errors.append('%s: %s' % (hero_id, error))
                continue
            texts = (strings or {}).get('talents') or {}
            tiers = []
            for level in (1, 4, 7, 10, 13, 16, 20):
                talents = (hero.get('talents') or {}).get(
                    'Level%d' % level) or []
                tiers.append([talent.get('talentId') for talent in talents])
            tables['builds'][hero_id] = tiers
            for key in ('id', 'hyperlinkId', 'unitId', 'attributeId'):
                alias = _alias_key(hero_rows[hero_id].get(key))
                if not alias:
                    continue
                previous = tables['aliases'].get(alias)
                if previous and previous != hero_id:
                    raise ValueError('talent build alias collision: %s' % alias)
                tables['aliases'][alias] = hero_id
            for talents in (hero.get('talents') or {}).values():
                for talent in talents or []:
                    talent_id = talent.get('talentId')
                    if not talent_id:
                        continue
                    text = texts.get(talent.get('linkId')) or {}
                    name = text.get('name')
                    icon = talent.get('icon')
                    description = _clean_description(
                        text.get('fullText') or text.get('shortText'))
                    if not name or not name.strip():
                        errors.append('%s: missing name' % talent_id)
                        continue
                    if not icon:
                        errors.append('%s: missing icon' % talent_id)
                        continue
                    if not description:
                        errors.append('%s: missing description' % talent_id)
                        continue
                    tables['names'][talent_id] = name.strip()
                    tables['icons'][talent_id] = icon
                    tables['descs'][talent_id] = description
    if errors:
        raise RuntimeError('%d current-data errors; first: %s' % (
            len(errors), errors[0]))
    return tables


def _webp_name(name):
    stem = os.path.splitext(os.path.basename(name))[0]
    return stem.replace("'", '') + '.webp'


def _build_icons(icon_map):
    pictures = _get_json('live/pictures.json').get('files') or {}
    jobs = {}
    for talent_id, icon_name in icon_map.items():
        row = pictures.get(icon_name)
        if row is None:
            raise ValueError('%s: no WebP picture for %s' % (
                talent_id, icon_name))
        output_name = _webp_name(icon_name)
        previous = jobs.get(output_name)
        if previous and previous[0] != icon_name:
            raise ValueError('icon filename collision: %s and %s' % (
                previous[0], icon_name))
        jobs[output_name] = (icon_name, row)

    resource_paths = sorted({
        row['sheet'] if 'sheet' in row else row['file']
        for _icon_name, row in jobs.values()
    })
    resources = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = {
            pool.submit(_get_bytes, 'live/' + path): path
            for path in resource_paths
        }
        for future in concurrent.futures.as_completed(futures):
            path = futures[future]
            resources[path] = future.result()

    temp_dir = tempfile.mkdtemp(prefix='.talent_icons_', dir=ASSET_DIR)
    try:
        for output_name, (_icon_name, row) in jobs.items():
            resource_path = row['sheet'] if 'sheet' in row else row['file']
            image = Image.open(io.BytesIO(resources[resource_path]))
            if 'sheet' in row:
                x, y, width, height = row['rect']
                if (x < 0 or y < 0 or width <= 0 or height <= 0
                        or x + width > image.width
                        or y + height > image.height):
                    raise ValueError('invalid crop for %s' % output_name)
                image = image.crop((x, y, x + width, y + height))
            image.save(os.path.join(temp_dir, output_name),
                       format='WEBP', quality=90, method=6)
        if os.path.exists(ICON_DIR):
            shutil.rmtree(ICON_DIR)
        os.rename(temp_dir, ICON_DIR)
        temp_dir = None
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)

    return {talent_id: _webp_name(name)
            for talent_id, name in icon_map.items()}


def main():
    builds_only = '--builds-only' in sys.argv
    force = '--force' in sys.argv
    assets_exist = (os.path.exists(OUT) and os.path.exists(ICONS_OUT)
                    and os.path.exists(DESC_OUT) and os.path.exists(BUILD_OUT))
    if not builds_only and assets_exist and not force:
        with open(OUT, encoding='utf-8') as handle:
            print('talent_names.json already has %d entries; '
                  'use --force to rebuild' % len(json.load(handle)))
        return 0
    try:
        tables = _current_tables()
        if builds_only:
            with open(BUILD_OUT, 'w', encoding='utf-8') as handle:
                json.dump({'heroes': tables['builds'],
                           'aliases': tables['aliases']}, handle)
            print('wrote %d talent build heroes; %s' % (
                len(tables['builds']), BUILD_OUT))
            return 0
        tables['icons'] = _build_icons(tables['icons'])
    except Exception as error:
        print('could not update talent assets: %s' % error)
        return 1
    for path, table in ((OUT, tables['names']),
                        (ICONS_OUT, tables['icons']),
                        (DESC_OUT, tables['descs']),
                        (BUILD_OUT, {'heroes': tables['builds'],
                                     'aliases': tables['aliases']})):
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(table, handle)
    print('wrote %d names, %d icons, %d descriptions; %d WebP files in %s' % (
        len(tables['names']), len(tables['icons']), len(tables['descs']),
        len(os.listdir(ICON_DIR)), ICON_DIR))
    return 0


if __name__ == '__main__':
    sys.exit(main())
