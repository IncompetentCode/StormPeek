#!/usr/bin/env python3
"""One-time setup for HotsSpy.

1. Installs Python dependencies, including Pillow for talent asset updates.
2. Syncs protocol definition files from the Blizzard/heroprotocol GitHub
   repository. The PyPI release ships protocol tables that stop at game
   build 91756; newer replays need the files from the repository master.
"""

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

REPO_TARBALL = 'https://github.com/Blizzard/heroprotocol/archive/refs/heads/master.tar.gz'


def pip_install():
    subprocess.check_call(
        [sys.executable, '-m', 'pip', 'install', '-r',
         os.path.join(os.path.dirname(os.path.abspath(__file__)), 'requirements.txt')])


def sync_protocols():
    import heroprotocol.versions as versions

    versions_dir = os.path.dirname(os.path.abspath(versions.__file__))
    local = {f for f in os.listdir(versions_dir) if f.startswith('protocol')}

    with tempfile.TemporaryDirectory() as tmp:
        archive_path = os.path.join(tmp, 'heroprotocol.tar.gz')
        urllib.request.urlretrieve(REPO_TARBALL, archive_path)
        with tarfile.open(archive_path) as tar:
            tar.extractall(tmp)
        source_dir = os.path.join(tmp, 'heroprotocol-master', 'heroprotocol', 'versions')
        added = 0
        for name in sorted(os.listdir(source_dir)):
            if name.startswith('protocol') and name not in local:
                shutil.copy(os.path.join(source_dir, name), versions_dir)
                added += 1
    print('Synced %d protocol files into %s' % (added, versions_dir))


def build_tags_helper():
    """Build the .NET helper that reads BattleTags and party values."""
    import shutil
    import subprocess

    here = os.path.dirname(os.path.abspath(__file__))
    project = os.path.join(here, 'tools', 'TagDump')
    if not shutil.which('dotnet'):
        print('dotnet not found; skipping the tag helper build')
        return
    subprocess.check_call(['dotnet', 'build', '-c', 'Release',
                           '-v', 'q', project])
    print('Built the tag helper')


def fetch_portraits():
    """Download the full hero portrait set once."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        dev = os.path.join(here, 'dev')
        if dev not in sys.path:
            sys.path.insert(0, dev)
        import fetch_heroes
        fetch_heroes.main()
    except Exception as error:
        print('hero portraits not fetched: %s' % error)
        print('run fetch_heroes.py later while online')


def main():
    pip_install()
    sync_protocols()
    build_tags_helper()
    fetch_portraits()
    print('Done. Try: python hots.py <replay-folder>')


if __name__ == '__main__':
    main()