"""Watch the replay folders while a game runs.

Logs every change to .StormReplay files (appearance, size, mtime) and, for
recently written files, tries to parse the partial MPQ: which members exist
and how many death events are readable. This answers whether a live feed is
possible from the file the game writes mid-match.
"""

import os
import sys
import time
import traceback

import mpyq

ROOTS = [
    r'C:\Users\BAWX24\Documents\Heroes of the Storm\Accounts\66543900'
    r'\1-Hero-1-7867359\Replays',
    r'C:\Users\BAWX24\Documents\Heroes of the Storm\Accounts\963251304'
    r'\1-Hero-1-11565621\Replays',
]
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   'live_probe.log')


def log(message):
    line = '%s %s' % (time.strftime('%H:%M:%S'), message)
    print(line, file=sys.stderr)
    with open(LOG, 'a', encoding='utf-8') as handle:
        handle.write(line + '\n')


def scan_replays():
    paths = []
    for root in ROOTS:
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                if name.lower().endswith('.stormreplay'):
                    paths.append(os.path.join(dirpath, name))
    return paths


def probe_partial(path):
    try:
        archive = mpyq.MPQArchive(path)
    except Exception as error:
        log('  open failed: %s: %s' % (type(error).__name__, error))
        return
    names = sorted(n.decode() if isinstance(n, bytes) else n
                   for n in archive.files)
    log('  entries: %s' % ', '.join(names))
    for member in ('replay.tracker.events', 'replay.game.events'):
        if member not in names:
            continue
        try:
            contents = archive.read_file(member)
        except Exception as error:
            log('  %s read failed: %s' % (member, error))
            continue
        log('  %s readable, %d bytes' % (member, len(contents)))


def main():
    log('probe started')
    state = {}
    first_pass = True
    while True:
        for path in scan_replays():
            try:
                stat = os.stat(path)
            except OSError:
                continue
            previous = state.get(path)
            if previous is None:
                state[path] = stat
                if not first_pass:
                    log('appeared %s size=%d' % (os.path.basename(path),
                                                 stat.st_size))
                continue
            if (stat.st_size, stat.st_mtime) == (previous.st_size,
                                                 previous.st_mtime):
                continue
            log('changed %s size=%d->%d mtime=%s' % (
                os.path.basename(path), previous.st_size, stat.st_size,
                time.strftime('%H:%M:%S', time.localtime(stat.st_mtime))))
            state[path] = stat
            if time.time() - stat.st_mtime < 300:
                probe_partial(path)
        first_pass = False
        time.sleep(2)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        log('probe stopped')