"""Optional Heroes Profile lookups for lifetime stats.

Heroes Profile holds win rates, rank and hero stats per BattleTag, but the
site sits behind a Cloudflare Turnstile challenge and its JSON API is paid.
Automated browsers (headless and headed Chromium, with and without stealth
patches) currently loop forever on the challenge in this environment, so
lookups fail closed: the dashboard links to each profile instead and shows
rank only when a fetch succeeds.

The plumbing stays useful: fetched pages are cached for a day, and once a
working bypass exists (for example cookies exported from a real browser)
only the fetch function needs to change.
"""

import json
import os
import re
import time

CACHE_PATH = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'heroesprofile_cache.json')
TTL_SECONDS = 24 * 3600
PROFILE_URL = 'https://www.heroesprofile.com/Profile/%s/%s/'


def _split_tag(battletag):
    if '#' in battletag:
        name, number = battletag.split('#', 1)
        return name, number
    return battletag, battletag


def _load_cache():
    if os.path.exists(CACHE_PATH):
        try:
            with open(CACHE_PATH, encoding='utf-8') as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                return data
        except (ValueError, OSError):
            pass
    return {}


def _save_cache(cache):
    with open(CACHE_PATH, 'w', encoding='utf-8') as handle:
        json.dump(cache, handle)


def fetch_page(battletag):
    """Return (html or None, cached bool) for one BattleTag."""
    cache = _load_cache()
    entry = cache.get(battletag)
    if entry and time.time() - entry.get('at', 0) < TTL_SECONDS:
        return entry.get('html'), True
    name, number = _split_tag(battletag)
    url = PROFILE_URL % (name, number)
    html = None
    try:
        from curl_cffi import requests
        response = requests.get(url, impersonate='chrome', timeout=30)
        if response.status_code == 200 and 'Just a moment' not in response.text[:2000]:
            html = response.text
    except Exception:
        html = None
    cache[battletag] = {'at': time.time(), 'html': html}
    _save_cache(cache)
    return html, False


RANK_PATTERN = re.compile(r'(Bronze|Silver|Gold|Platinum|Diamond|Master|'
                          r'Grandmaster|Grand Master)\s*(\d+)?', re.I)
WINRATE_PATTERN = re.compile(r'(\d{1,3}(?:\.\d+)?)\s*%\s*(?:overall\s*)?'
                             r'win\s*rate', re.I)


def parse_stats(html):
    """Best-effort extraction of rank and win rate from a profile page."""
    if not html:
        return {}
    stats = {}
    rank = RANK_PATTERN.search(html)
    if rank:
        stats['rank'] = rank.group(0)
    winrate = WINRATE_PATTERN.search(html)
    if winrate:
        stats['win_rate'] = winrate.group(1)
    return stats