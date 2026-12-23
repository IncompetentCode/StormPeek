"""Download every hero portrait from HotsCompanion into hero_portraits/.

The heroes index page embeds the full hero list as JSON (slug and name per
hero), so this script reads the list from there and fetches each portrait
once. Existing files are kept. Re-run when a new hero appears or to refresh
the local set; the dashboard only needs this to be run once.
"""

import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import heroassets

INDEX_URL = 'https://hotscompanion.com/heroes'
UA = {'User-Agent': 'HotsSpy'}


def hero_list():
    request = urllib.request.Request(INDEX_URL, headers=UA)
    with urllib.request.urlopen(request, timeout=30) as response:
        page = response.read().decode('utf-8', errors='replace')
    # The hero list travels inside a Next.js flight payload with escaped quotes.
    page = page.replace('\\"', '"')
    return re.findall(r'\{"slug":"([a-z0-9-]+)","name":"([^"]+)"', page)


def main():
    os.makedirs(heroassets.CACHE_DIR, exist_ok=True)
    pairs = hero_list()
    if not pairs:
        print('could not read the hero list')
        return 1
    saved = 0
    skipped = 0
    failed = []
    for slug, name in pairs:
        path = os.path.join(heroassets.CACHE_DIR, slug + '.png')
        if os.path.exists(path):
            skipped += 1
            continue
        miss = os.path.join(heroassets.CACHE_DIR, slug + '.miss')
        if os.path.exists(miss):
            os.remove(miss)
        try:
            request = urllib.request.Request(heroassets.BASE + slug + '.png',
                                             headers=UA)
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
            if response.status == 200 and data[:4] == b'\x89PNG':
                with open(path, 'wb') as handle:
                    handle.write(data)
                saved += 1
            else:
                failed.append(slug)
        except Exception:
            failed.append(slug)
    mismatch = [(name, slug) for slug, name in pairs
                if heroassets.slug_for(name) != slug]
    print('%d heroes listed, %d downloaded, %d already local, %d failed'
          % (len(pairs), saved, skipped, len(failed)))
    if failed:
        print('failed: %s' % ', '.join(failed))
    if mismatch:
        print('slug rule mismatches: %s' % ', '.join(
            '%s -> %s (expected %s)' % (name, got, want)
            for name, got, want in
            ((name, heroassets.slug_for(name), slug) for slug, name in pairs
             if heroassets.slug_for(name) != slug)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())