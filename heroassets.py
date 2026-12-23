"""Hero portrait assets, stored locally in hero_portraits/.

fetch_heroes.py downloads the whole set from HotsCompanion once; this
module only reads from disk, so the dashboard never depends on the network
for portraits. Heroes missing from the local set show an empty circle.
"""

import os
import re
import sys

BASE = 'https://hotscompanion.com/heroes/'
if getattr(sys, 'frozen', False):
    _BASE = getattr(sys, '_MEIPASS',
                    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
else:
    _BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(_BASE, 'assets', 'hero_portraits')


def slug_for(name):
    """HotsCompanion slug rule, per character: apostrophes and dots vanish,
    hyphens stay, everything else non-alphanumeric (spaces, accents) becomes
    one dash. That yields l-cio for Lúcio and xalatath for Xal'atath."""
    out = []
    for char in (name or '').lower():
        if char == '-':
            out.append(char)
        elif char in "'.":
            continue
        elif ('a' <= char <= 'z') or ('0' <= char <= '9'):
            out.append(char)
        else:
            out.append('-')
    return re.sub(r'-{2,}', '-', ''.join(out)).strip('-')


def load(name):
    """PNG bytes for a hero from the local set, or None when absent."""
    slug = slug_for(name)
    if not slug:
        return None
    path = os.path.join(CACHE_DIR, slug + '.png')
    if os.path.exists(path):
        with open(path, 'rb') as handle:
            return handle.read()
    return None