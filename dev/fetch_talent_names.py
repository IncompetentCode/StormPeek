"""Build a local talent id -> real display name table.

The Heroes of the Storm replays store talent choices as internal ids such
as "WitchDoctorWidowmakers". The heroes-talents repository publishes, per
hero, a JSON file whose talents carry "talentTreeId" (the exact id used in
replays) and "name" (the real display name). This script downloads those
files and writes a merged mapping to talent_names.json so the dashboard can
show real names instead of humanised ids.

Run it once (and again after new heroes release):

    python fetch_talent_names.py
"""

import json
import os
import sys
import urllib.request

REPO = 'heroespatchnotes/heroes-talents'
RAW = 'https://raw.githubusercontent.com/%s/master/hero/' % REPO
API = ('https://api.github.com/repos/%s/contents/hero' % REPO)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'talent_names.json')
ICONS_OUT = os.path.join(ROOT, 'talent_icons.json')
DESC_OUT = os.path.join(ROOT, 'talent_desc.json')


def _get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'HotsSpy'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def hero_short_names():
    listing = json.loads(_get(API))
    return sorted(row['name'][:-5] for row in listing
                  if row.get('name', '').endswith('.json'))


def main():
    force = '--force' in sys.argv
    if (os.path.exists(OUT) and os.path.exists(ICONS_OUT)
            and os.path.exists(DESC_OUT)) and not force:
        with open(OUT, encoding='utf-8') as handle:
            print('talent_names.json already has %d entries; '
                  'use --force to rebuild' % len(json.load(handle)))
        return 0
    names = {}
    icons = {}
    descs = {}
    for short in hero_short_names():
        try:
            data = json.loads(_get(RAW + short + '.json'))
        except Exception as error:
            print('skip %s: %s' % (short, error))
            continue
        for talents in (data.get('talents') or {}).values():
            for talent in talents or []:
                tid = talent.get('talentTreeId')
                name = talent.get('name')
                icon = talent.get('icon')
                if tid and name:
                    names[tid] = name
                if tid and icon:
                    icons[tid] = icon
                if tid and talent.get('description'):
                    descs[tid] = talent['description']
    with open(OUT, 'w', encoding='utf-8') as handle:
        json.dump(names, handle)
    with open(ICONS_OUT, 'w', encoding='utf-8') as handle:
        json.dump(icons, handle)
    with open(DESC_OUT, 'w', encoding='utf-8') as handle:
        json.dump(descs, handle)
    print('wrote %d names, %d icons, %d descriptions' % (len(names),
          len(icons), len(descs)))
    return 0


if __name__ == '__main__':
    sys.exit(main())