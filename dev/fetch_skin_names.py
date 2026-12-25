#!/usr/bin/env python3
"""Build the local replay skin-name catalog from Nexus Compendium.

The public skin pages list every skin and tint with its replay internal ID.
The Nexus API can also resolve one ID at a time:
https://nexuscompendium.com/api/internalid/skin/INTERNAL_ID

Run after a game update:

    python dev/fetch_skin_names.py --force

The dashboard reads the resulting JSON locally. It does not call Nexus at
runtime, and an unknown internal ID remains visible as a fallback.
"""

import argparse
import concurrent.futures
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'assets', 'skin_names.json')
BASE_URL = 'https://nexuscompendium.com'
USER_AGENT = 'Mozilla/5.0 (compatible; HotsSpy skin catalog update)'


def _fetch_text(url):
    request = urllib.request.Request(url, headers={
        'User-Agent': USER_AGENT,
        'Accept': 'text/html, application/json',
    })
    last_error = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode('utf-8')
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code in (404, 410):
                raise
        except (OSError, UnicodeError) as error:
            last_error = error
        if attempt < 3:
            time.sleep(0.5 * (2 ** attempt))
    raise last_error


def _clean_html(value):
    value = re.sub(r'<[^>]+>', '', value)
    return re.sub(r'\s+', ' ', html.unescape(value)).strip()


def _internal_id(value):
    return _clean_html(value)


def _parse_skin_page(document, slug):
    base_name = re.search(r'<h2>(.*?) &lt;', document, re.S)
    base_id = re.search(
        r'Internal ID:\s*<div class="code">([^<]+)</div>', document)
    if not base_name or not base_id:
        raise ValueError('%s: base skin name or internal ID is missing' % slug)

    entries = {
        _internal_id(base_id.group(1)): _clean_html(base_name.group(1)),
    }
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', document, re.S)
    for row in rows:
        internal_id = re.search(
            r'Internal ID:\s*<div class="code">([^<]+)</div>', row)
        name = re.search(
            r'<td valign="top"><b>(.*?)</b><ul>', row, re.S)
        if internal_id and name:
            entries[_internal_id(internal_id.group(1))] = _clean_html(
                name.group(1))
    if not all(entries.values()):
        raise ValueError('%s: empty skin name' % slug)
    return entries


def _skin_slugs(document):
    slugs = re.findall(r'<a href="/skins/([^"/]+)"><img\b', document)
    slugs = list(dict.fromkeys(slugs))
    if not slugs:
        raise ValueError('the Nexus skin list contains no skin links')
    expected = re.search(r'total of <b>(\d+)</b> Tints', document)
    return slugs, int(expected.group(1)) if expected else None


def _fetch_page(slug):
    try:
        document = _fetch_text(BASE_URL + '/skins/' +
                               urllib.parse.quote(slug, safe=''))
        return slug, _parse_skin_page(document, slug), None
    except Exception as error:
        return slug, {}, error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--force', action='store_true',
                        help='rebuild even when the JSON file exists')
    parser.add_argument('--workers', type=int, default=4,
                        help='concurrent page requests (default: 4)')
    parser.add_argument('--output', default=OUT,
                        help='output JSON path (default: assets/skin_names.json)')
    args = parser.parse_args()

    if os.path.exists(args.output) and not args.force:
        with open(args.output, encoding='utf-8') as handle:
            count = len(json.load(handle))
        print('%s already has %d skin names; use --force to rebuild' %
              (args.output, count))
        return 0

    try:
        document = _fetch_text(BASE_URL + '/skins')
        slugs, expected = _skin_slugs(document)
        entries = {}
        errors = []
        with concurrent.futures.ThreadPoolExecutor(
                max_workers=max(1, args.workers)) as pool:
            futures = [pool.submit(_fetch_page, slug) for slug in slugs]
            for completed, future in enumerate(
                    concurrent.futures.as_completed(futures), 1):
                slug, page_entries, error = future.result()
                if error:
                    errors.append('%s: %s' % (slug, error))
                    continue
                for internal_id, name in page_entries.items():
                    previous = entries.get(internal_id)
                    if previous is not None and previous != name:
                        errors.append('%s: conflicting name for %s' %
                                      (slug, internal_id))
                    entries[internal_id] = name
                if completed % 50 == 0 or completed == len(futures):
                    print('fetched %d/%d skin pages' %
                          (completed, len(futures)), flush=True)
        if errors:
            raise RuntimeError('%d catalog errors; first: %s' %
                               (len(errors), errors[0]))
        if expected is not None and len(entries) != expected:
            raise RuntimeError('parsed %d tint names, expected %d' %
                               (len(entries), expected))

        temporary = args.output + '.tmp'
        with open(temporary, 'w', encoding='utf-8') as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2,
                      sort_keys=True)
            handle.write('\n')
        os.replace(temporary, args.output)
    except Exception as error:
        print('could not update skin names: %s' % error)
        return 1

    print('wrote %d skin names from %d skin pages to %s' %
          (len(entries), len(slugs), args.output))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
