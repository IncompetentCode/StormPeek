#!/usr/bin/env python3
"""HotsSpy: extract in-game chat from Heroes of the Storm replay files.

Reads .StormReplay files (MPQ archives) and pulls chat from both streams
that carry it: STriggerChatMessageEvent in replay.game.events holds both
teams' chat, and SChatMessage in replay.message.events adds the channel
for the recording player's team. Sender names, heroes, teams and match
timestamps are resolved for every message.

The entry point is the dashboard:

    python hots.py                    # watch the documents folder
    python hots.py replays/           # watch another folder
"""

import argparse
import collections
import colorsys
import importlib.util
import json
import os
import re
import subprocess
import sys
import traceback
import types
from datetime import datetime, timedelta

import prereqs

APP_DIR = os.path.dirname(os.path.abspath(__file__))

# Console child processes are launched without a console window so the GUI
# app does not flash one on start. 0 on platforms without the flag.
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def _frozen():
    """True inside a frozen build, PyInstaller or Nuitka."""
    if getattr(sys, 'frozen', False):
        return True
    # Nuitka does not set sys.frozen; its compiled modules carry
    # __compiled__ instead.
    return hasattr(sys.modules.get('__main__'), '__compiled__')


def bundle_path(*parts):
    """Read-only asset path inside the frozen bundle when frozen.

    PyInstaller unpacks data under sys._MEIPASS; a Nuitka standalone
    build places data next to the executable, which is also the
    directory __file__ points into.
    """
    base = getattr(sys, '_MEIPASS', APP_DIR) if _frozen() else APP_DIR
    return os.path.join(base, *parts)


def user_data_dir():
    """Writable dir for caches; LOCALAPPDATA when frozen, else project dir."""
    if _frozen():
        d = os.path.join(os.environ.get('LOCALAPPDATA') or
                         os.path.expanduser('~'), 'HotsSpy')
    else:
        d = os.path.join(APP_DIR, 'data')
    os.makedirs(d, exist_ok=True)
    return d


def _ensure_imp_shim():
    """heroprotocol imports the `imp` module, removed in Python 3.12.

    Install a minimal replacement so the library works unpatched.
    """
    try:
        import imp  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    shim = types.ModuleType('imp')

    def find_module(name, path=None):
        for base in path if path else sys.path:
            pathname = os.path.join(base, name + '.py')
            if os.path.isfile(pathname):
                return open(pathname, 'rb'), pathname, ('.py', 'r', 'py')
        raise ImportError(name)

    def load_module(name, file, pathname, description):
        if name in sys.modules:
            return sys.modules[name]
        spec = importlib.util.spec_from_file_location(name, pathname)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    shim.find_module = find_module
    shim.load_module = load_module
    sys.modules['imp'] = shim


def _force_utf8_streams():
    """Chat text can contain any Unicode; redirected output on Windows
    defaults to the locale code page and would crash on such characters."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8', errors='replace')
            except (ValueError, OSError):
                pass


_ensure_imp_shim()
_force_utf8_streams()

try:
    import mpyq
    from heroprotocol.versions import build, latest
    import heroprotocol.versions as _hv
except ImportError:
    sys.exit("Missing dependencies. Run: python setup.py")

# The library finds its protocol tables relative to its own __file__; in a
# frozen build that path is relative, so point it at the bundled copy.
if _frozen():
    _hv.__file__ = os.path.join(getattr(sys, '_MEIPASS', APP_DIR),
                                'heroprotocol', 'versions', '__init__.py')

CHAT_EVENT = 'NNet.Game.SChatMessage'
CHAT_GAME_EVENT = 'NNet.Game.STriggerChatMessageEvent'

CHANNELS = {0: 'all', 1: 'team', 4: 'observers'}

# Hue family per team id, so team members cluster visually.
TEAM_HUES = {0: 205, 1: 18, 2: 120, 3: 48}


def _hsl_to_hex(hue, saturation, lightness):
    red, green, blue = colorsys.hls_to_rgb((hue % 360) / 360.0, lightness,
                                           saturation)
    return '#%02x%02x%02x' % (round(red * 255), round(green * 255),
                              round(blue * 255))


def member_color(team, index):
    """A distinct color for one member of a team."""
    hue = TEAM_HUES.get(team, (team or 0) * 67 % 360) + index * 12 - 24
    return _hsl_to_hex(hue, 0.65, 0.68)


def channel_name(value):
    """Name a chat channel. Unmapped protocol values keep their number."""
    name = CHANNELS.get(value)
    if name is not None:
        return name
    return 'unknown-%s' % value

# 100-nanosecond ticks between 1601-01-01 and 1970-01-01.
TICKS_1601_TO_1970 = 11644473600 * 10**7

RESULTS = {1: 'Win', 2: 'Loss', 3: 'Tie'}


def decode_blob(value):
    """Decode a replay string (bytes) to text."""
    if value is None:
        return ''
    if isinstance(value, str):
        return value
    return value.decode('utf-8', errors='replace')


def replay_skin(slot):
    """Return the stored skin identifier, or None for random/empty slots."""
    value = decode_blob((slot or {}).get('m_skin'))
    return value if value and value != 'Random' else None


def ticks_to_datetime(ticks):
    """Convert 100ns ticks since 1601-01-01 (UTC) to a datetime."""
    if not ticks:
        return None
    seconds = (ticks - TICKS_1601_TO_1970) / 10**7
    return datetime(1970, 1, 1) + timedelta(seconds=seconds)


def find_protocol(base_build):
    """Return the protocol module for a build, falling back to the closest older one."""
    try:
        return build(base_build), base_build
    except (ImportError, FileNotFoundError):
        pass
    versions_dir = os.path.dirname(os.path.abspath(_hv.__file__))
    builds = sorted(
        int(f[len('protocol'):-3])
        for f in os.listdir(versions_dir)
        if f.startswith('protocol') and f.endswith('.py')
    )
    older = [b for b in builds if b <= base_build]
    if not older:
        raise KeyError(base_build)
    return build(older[-1]), older[-1]


def load_replay(path):
    """Parse one replay file and return (metadata, chat_messages)."""
    archive = mpyq.MPQArchive(path)
    header = latest().decode_replay_header(
        archive.header['user_data_header']['content'])
    protocol, used_build = find_protocol(header['m_version']['m_baseBuild'])

    details = protocol.decode_replay_details(archive.read_file('replay.details'))
    initdata = protocol.decode_replay_initdata(archive.read_file('replay.initData'))

    lobby = initdata.get('m_syncLobbyState', {})
    user_initial = lobby.get('m_userInitialData', [])
    slots = lobby.get('m_lobbyState', {}).get('m_slots', [])
    player_list = details.get('m_playerList', []) or []

    # userId -> (lobby slot info), workingSetSlotId -> details entry.
    slot_by_user_id = {}
    for slot in slots:
        uid = slot.get('m_userId')
        if uid is not None:
            slot_by_user_id[uid] = slot
    details_by_slot = {}
    for player in player_list:
        wsid = player.get('m_workingSetSlotId')
        if wsid is not None:
            details_by_slot[wsid] = player

    member_counts = {}
    for player in player_list:
        team = player.get('m_teamId')
        index = member_counts.get(team, 0)
        member_counts[team] = index + 1
        player['color'] = member_color(team, index)

    # replay.attributes.events holds per-player values keyed by a 1-based
    # working set slot id: 4002 hero attribute code, 4008 hero level.
    try:
        attributes = protocol.decode_replay_attributes_events(
            archive.read_file('replay.attributes.events'))['scopes']
    except (KeyError, OSError):
        attributes = {}
    by_slot = {}
    for slot in slots:
        wsid = slot.get('m_workingSetSlotId')
        if wsid is not None:
            by_slot[wsid] = slot

    def slot_stats(user_id):
        """Hero level and mastery tier for one player, or Nones."""
        level = tier = None
        if user_id is None or user_id >= len(user_initial):
            return level, tier
        slot = slot_by_user_id.get(user_id)
        if slot is None:
            return level, tier
        scope = attributes.get((slot.get('m_workingSetSlotId') or 0) + 1) or {}
        raw_level = (scope.get(4008) or [{}])[0].get('value')
        try:
            level = int(raw_level)
        except (TypeError, ValueError):
            level = None
        hero_code = (scope.get(4002) or [{}])[0].get('value')
        for entry in slot.get('m_heroMasteryTiers') or []:
            if entry.get('m_hero') == hero_code:
                tier = entry.get('m_tier')
                break
        return level, tier

    def sender_info(user_id):
        info = {'name': None, 'hero': None, 'skin': None, 'team': None,
                'result': None, 'bnet_id': None, 'color': None,
                'hero_level': None, 'mastery_tier': None}
        if user_id is None or user_id >= len(user_initial):
            return info
        info['name'] = decode_blob(user_initial[user_id].get('m_name')) or None
        info['hero_level'], info['mastery_tier'] = slot_stats(user_id)
        slot = slot_by_user_id.get(user_id)
        if slot is None:
            return info
        info['team'] = slot.get('m_teamId')
        info['hero'] = decode_blob(slot.get('m_hero')) or None
        info['skin'] = replay_skin(slot)
        player = details_by_slot.get(slot.get('m_workingSetSlotId'))
        if player is not None:
            info['hero'] = decode_blob(player.get('m_hero')) or info['hero']
            info['team'] = player.get('m_teamId', info['team'])
            result = player.get('m_result')
            info['result'] = RESULTS.get(result, result)
            toon = player.get('m_toon') or {}
            info['bnet_id'] = toon.get('m_id')
            info['color'] = player.get('color')
        return info

    match_time_utc = ticks_to_datetime(details.get('m_timeUTC'))
    offset = details.get('m_timeLocalOffset') or 0
    match_time_local = None
    if match_time_utc is not None:
        match_time_local = match_time_utc + timedelta(microseconds=offset / 10)
    match_seconds = (header.get('m_elapsedGameLoops') or 0) / 16.0

    players = []
    for player in player_list:
        toon = player.get('m_toon') or {}
        wsid = player.get('m_workingSetSlotId')
        uid = next((uid for uid, slot in slot_by_user_id.items()
                    if slot.get('m_workingSetSlotId') == wsid), None)
        level, tier = slot_stats(uid)
        players.append({
            'name': decode_blob(player.get('m_name')),
            'hero': decode_blob(player.get('m_hero')),
            'skin': replay_skin(by_slot.get(wsid)),
            'team': player.get('m_teamId'),
            'result': RESULTS.get(player.get('m_result'), player.get('m_result')),
            'bnet_id': toon.get('m_id'),
            'region': toon.get('m_region'),
            'color': player.get('color'),
            'hero_level': level,
            'mastery_tier': tier,
            'user_id': uid,
            'slot_id': wsid,
            'tandem': (by_slot.get(wsid) or {}).get('m_tandemLeaderUserId'),
        })

    game_chat = []
    msg_chat = []
    try:
        contents = archive.read_file('replay.game.events')
    except (KeyError, OSError):
        contents = None
    if contents is not None:
        for event in protocol.decode_replay_game_events(contents):
            if event.get('_event') == CHAT_GAME_EVENT:
                game_chat.append(event)
    try:
        contents = archive.read_file('replay.message.events')
    except (KeyError, OSError):
        contents = None
    if contents is not None:
        for event in protocol.decode_replay_message_events(contents):
            if event.get('_event') == CHAT_EVENT:
                msg_chat.append(event)

    messages = []
    for source, channel in merge_chat(game_chat, msg_chat):
        user_id = event_user(source)
        elapsed = (source.get('_gameloop') or 0) / 16.0
        message = {
            'elapsed_seconds': round(elapsed, 2),
            'channel': channel,
            'user_id': user_id,
            'text': event_text(source),
        }
        if match_time_local is not None:
            message['time'] = (
                match_time_local + timedelta(seconds=elapsed)
            ).isoformat(sep=' ', timespec='seconds')
        message.update({'sender_' + k: v for k, v in sender_info(user_id).items()})
        messages.append(message)

    metadata = {
        'file': os.path.basename(path),
        'path': os.path.abspath(path),
        'map': decode_blob(details.get('m_title')),
        'build': header['m_version']['m_baseBuild'],
        'protocol_build': used_build,
        'match_time_utc': match_time_utc.isoformat(sep=' ', timespec='seconds')
        if match_time_utc else None,
        'match_time_local': match_time_local.isoformat(sep=' ', timespec='seconds')
        if match_time_local else None,
        'match_seconds': match_seconds,
        'players': players,
    }
    return metadata, messages


def clean_text(value):
    """Drop control characters. The message stream wraps formatted
    segments in bytes like 0x0e and 0x0f; the game stream does not, and
    neither carries meaning for plain text."""
    text = decode_blob(value)
    return text.translate({code: None for code in range(0x20)} | {0x7f: None})


def event_text(event):
    return clean_text(event.get('m_string', event.get('m_chatMessage')))


def event_user(event):
    return (event.get('_userid') or {}).get('m_userId')


def merge_chat(game_chat, msg_chat):
    """Combine the two chat streams into one ordered list.

    replay.game.events carries STriggerChatMessageEvent for both teams but
    has no channel field. replay.message.events carries only the recording
    player's team chat but records the channel. Messages present in both
    streams are matched by sender, text, and near-equal timestamp; the
    message stream's channel and timestamp win for those. Messages only in
    the game stream (enemy team chat) are labeled 'team'.
    """
    index = collections.defaultdict(list)
    for position, event in enumerate(msg_chat):
        index[(event_user(event), event_text(event))].append(position)
    consumed = set()
    merged = []
    for event in game_chat:
        source = event
        channel = 'team'
        for position in index.get((event_user(event), event_text(event)), []):
            if position in consumed:
                continue
            if abs(msg_chat[position]['_gameloop'] - event['_gameloop']) <= 8:
                consumed.add(position)
                source = msg_chat[position]
                channel = channel_name(source.get('m_recipient'))
                break
        merged.append((source, channel))
    for position, event in enumerate(msg_chat):
        if position not in consumed:
            merged.append((event, channel_name(event.get('m_recipient'))))
    merged.sort(key=lambda pair: pair[0].get('_gameloop') or 0)
    return merged


TAG_HELPER = bundle_path('tools', 'TagDump', 'bin', 'Release', 'net10.0',
                         'hotspy-tags.exe')


def read_battletags(path):
    """BattleTag and party rows for one replay via the .NET helper.

    The replays store display names only; the full BattleTag and PartyValue
    live in the replay.server.battlelobby stream, which the helper reads.
    """
    if not os.path.exists(TAG_HELPER):
        return []
    try:
        proc = subprocess.run([TAG_HELPER, path], capture_output=True,
                              text=True, timeout=120,
                              creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    try:
        return json.loads(proc.stdout).get('players', [])
    except ValueError:
        return []




def format_elapsed(seconds):
    minutes, rest = divmod(int(seconds), 60)
    return '%02d:%02d' % (minutes, rest)


def find_newest_replay(folder):
    """Return (path, mtime, size) of the most recently modified replay."""
    newest = None
    for dirpath, _dirs, files in os.walk(folder):
        for name in files:
            if not name.lower().endswith('.stormreplay'):
                continue
            path = os.path.join(dirpath, name)
            try:
                stat = os.stat(path)
            except OSError:
                continue
            key = (stat.st_mtime, stat.st_size, path)
            if newest is None or key > newest[0]:
                newest = (key, path, stat.st_mtime, stat.st_size)
    if newest is None:
        return None
    _key, path, mtime, size = newest
    return (path, mtime, size)


SCORE_STATUSES = [
    ('kills', 'SoloKill'),
    ('highest_kill_streak', 'HighestKillStreak'),
    ('takedowns', 'Takedowns'),
    ('deaths', 'Deaths'),
    ('hero_damage', 'HeroDamage'),
    ('siege_damage', 'SiegeDamage'),
    ('damage_taken', 'DamageTaken'),
    ('healing', 'Healing'),
    # SelfHealing is the game's self-healing/self-shielding score. Allied
    # protection stays separate and must not be summed into this value.
    ('self_healing', 'SelfHealing'),
    ('shielding', 'ProtectionGivenToAllies'),
    ('time_dead', 'TimeSpentDead'),
    ('on_fire', 'OnFireTimeOnFire'),
    ('cc_applied', 'TimeCCdEnemyHeroes'),
    ('cc_stun', 'TimeStunningEnemyHeroes'),
    ('cc_root', 'TimeRootingEnemyHeroes'),
    ('cc_silence', 'TimeSilencingEnemyHeroes'),
    ('xp', 'ExperienceContribution'),
    ('team_takedowns', 'TeamTakedowns'),
    ('team_level', 'TeamLevel'),
    ('mercs', 'MercCampCaptures'),
]

# End-of-match award tracks (Boolean) mapped to their in-game award names.
AWARD_TRACKS = [
    ('MVP', 'EndOfMatchAwardMVPBoolean'),
    ('Dominator', 'EndOfMatchAwardHighestKillStreakBoolean'),
    ('Avenger', 'EndOfMatchAwardMostVengeancesPerformedBoolean'),
    ('Daredevil', 'EndOfMatchAwardMostDaredevilEscapesBoolean'),
    ('Escape Artist', 'EndOfMatchAwardMostEscapesPerformedBoolean'),
    ('Experienced', 'EndOfMatchAwardMostXPContributionBoolean'),
    ('Painbringer', 'EndOfMatchAwardMostHeroDamageDoneBoolean'),
    ('Finisher', 'EndOfMatchAwardMostKillsBoolean'),
    ('Hat Trick', 'EndOfMatchAwardHatTrickBoolean'),
    ('Clutch Healer', 'EndOfMatchAwardClutchHealerBoolean'),
    ('Protector', 'EndOfMatchAwardMostProtectionBoolean'),
    ('Sole Survivor', 'EndOfMatchAward0DeathsBoolean'),
    ('Siege Master', 'EndOfMatchAwardMostSiegeDamageDoneBoolean'),
    ('Bulwark', 'EndOfMatchAwardMostDamageTakenBoolean'),
    ('Team Player', 'EndOfMatchAward0OutnumberedDeathsBoolean'),
    ('Main Healer', 'EndOfMatchAwardMostHealingBoolean'),
    ('Stunner', 'EndOfMatchAwardMostStunsBoolean'),
    ('Trapper', 'EndOfMatchAwardMostRootsBoolean'),
    ('Silencer', 'EndOfMatchAwardMostSilencesBoolean'),
    ('Headhunter', 'EndOfMatchAwardMostMercCampsCapturedBoolean'),
    ('Moneybags', 'EndOfMatchAwardMostCoinsPaidBoolean'),
    ('Immortal Slayer', 'EndOfMatchAwardMostImmortalDamageBoolean'),
    ('Zerg Crusher', 'EndOfMatchAwardMostDamageDoneToZergBoolean'),
    ('Garden Terror', 'EndOfMatchAwardMostDamageToPlantsBoolean'),
    ('Guardian Slayer', 'EndOfMatchAwardMostDamageToMinionsBoolean'),
    ('Cannoneer', 'EndOfMatchAwardMostAltarDamageDone'),
    ('Da Bomb', 'EndOfMatchAwardMostNukeDamageDoneBoolean'),
    ('Guardian', 'EndOfMatchAwardMostTeamfightDamageTakenBoolean'),
    ('Combat Medic', 'EndOfMatchAwardMostTeamfightHealingDoneBoolean'),
    ('Scrapper', 'EndOfMatchAwardMostTeamfightHeroDamageDoneBoolean'),
    ('Temple Master', 'EndOfMatchAwardMostTimeInTempleBoolean'),
]

# TalentChosen events arrive one per talent tier, in level order. The tier
# index maps to the level at which the talent is taken.
TIER_LEVELS = [1, 4, 7, 10, 13, 16, 20]

# Some heroes' talent ids start with an internal hero name that differs from
# the display name (Nazeebo is WitchDoctor, Li-Ming is Wizard). The alias
# lets _humanize_talent strip the redundant leading token.
HERO_ID_ALIASES = {
    'nazeebo': ('WitchDoctor', 'Necromancer'),
    'liming': ('Wizard',),
    'dva': ('DVa',),
}
# Shared prefix used for talents that are not hero-specific.
GENERIC_TALENT_PREFIXES = ('GenericTalents', 'GenericTalent')

# EndOfGameXPBreakdown stores fixed-point values; 4096 is the scale.
XP_FIXED_SCALE = 4096
XP_BREAKDOWN_KEYS = ['MinionXP', 'CreepXP', 'StructureXP', 'HeroXP',
                     'TrickleXP']

SCORESTATS_CACHE_PATH = os.path.join(user_data_dir(), 'scorestats.json')
SCORESTATS_CACHE_VERSION = 13


TALENT_NAMES_PATH = bundle_path('assets', 'talent_names.json')
_talent_names = None


def _load_talent_names():
    """Load the built talent id -> real name table, once."""
    global _talent_names
    if _talent_names is None:
        try:
            with open(TALENT_NAMES_PATH, encoding='utf-8') as handle:
                _talent_names = json.load(handle)
        except (ValueError, OSError):
            _talent_names = {}
    return _talent_names


TALENT_ICONS_PATH = bundle_path('assets', 'talent_icons.json')
_talent_icons = None


def _load_talent_icons():
    """Load the built talent id -> icon filename table, once."""
    global _talent_icons
    if _talent_icons is None:
        try:
            with open(TALENT_ICONS_PATH, encoding='utf-8') as handle:
                _talent_icons = json.load(handle)
        except (ValueError, OSError):
            _talent_icons = {}
    return _talent_icons


def talent_icon(talent_id):
    """Return the local WebP icon filename for a talent id, or None."""
    return _load_talent_icons().get(talent_id)


TALENT_DESC_PATH = bundle_path('assets', 'talent_desc.json')
_talent_desc = None
TALENT_BUILDS_PATH = bundle_path('assets', 'talent_builds.json')
_talent_build_data = None


def _load_talent_desc():
    """Load the built talent id -> description table, once."""
    global _talent_desc
    if _talent_desc is None:
        try:
            with open(TALENT_DESC_PATH, encoding='utf-8') as handle:
                _talent_desc = json.load(handle)
        except (ValueError, OSError):
            _talent_desc = {}
    return _talent_desc


def talent_desc(talent_id):
    """Return the description for a talent id, or None."""
    return _load_talent_desc().get(talent_id)


def _load_talent_build_data():
    """Load the offline hero tier lists used by build-code import strings."""
    global _talent_build_data
    if _talent_build_data is None:
        try:
            with open(TALENT_BUILDS_PATH, encoding='utf-8') as handle:
                data = json.load(handle)
        except (ValueError, OSError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        if not isinstance(data.get('heroes'), dict):
            data['heroes'] = {}
        if not isinstance(data.get('aliases'), dict):
            data['aliases'] = {}
        _talent_build_data = data
    return _talent_build_data


def _talent_build_key(value):
    return re.sub(r'[^a-z0-9]', '', (value or '').lower())


def _talent_build_digits(hero_id, talent_ids):
    tiers = _load_talent_build_data()['heroes'].get(hero_id)
    if (not isinstance(tiers, list) or len(tiers) != 7 or
            len(talent_ids) != 7):
        return None
    digits = []
    for tier, talent_id in zip(tiers, talent_ids):
        if not isinstance(tier, list):
            return None
        try:
            choice = tier.index(talent_id) + 1
        except ValueError:
            return None
        if choice > 9:
            return None
        digits.append(str(choice))
    return ''.join(digits)


def talent_build_code(hero_name, talent_ids):
    """Return an in-game [T...,Hero] code for seven ordered talent picks."""
    if not talent_ids or len(talent_ids) != 7:
        return None
    data = _load_talent_build_data()
    key = _talent_build_key(hero_name)
    aliases = [key]
    if key.startswith('the'):
        aliases.append(key[3:])
    for alias in aliases:
        hero_id = data['aliases'].get(alias)
        if hero_id:
            digits = _talent_build_digits(hero_id, talent_ids)
            if digits:
                return '[T%s,%s]' % (digits, hero_id)
            return None
    # Replay hero names can differ from the catalog's display names. The
    # tier lists also provide a safe fallback for those names.
    for hero_id in data['heroes']:
        digits = _talent_build_digits(hero_id, talent_ids)
        if digits:
            return '[T%s,%s]' % (digits, hero_id)
    return None


def _humanize_talent(talent_id, hero_name):
    """Turn an internal talent id into a readable name.

    Prefers the real display name from talent_names.json (built by
    fetch_talent_names.py); falls back to splitting the internal id.
    """
    real = _load_talent_names().get(talent_id)
    if real:
        return real
    text = talent_id
    key = re.sub(r'[^a-z0-9]', '', (hero_name or '').lower())
    prefixes = list(HERO_ID_ALIASES.get(key, ()))
    if hero_name:
        prefixes.append(hero_name)
    for pre in prefixes:
        if text.startswith(pre):
            text = text[len(pre):]
            break
    else:
        for pre in GENERIC_TALENT_PREFIXES:
            if text.startswith(pre):
                text = text[len(pre):]
                break
    spaced = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', text)
    return spaced


def read_match_stats(path):
    """Final scoreboard numbers and talent picks per player.

    The replay tracker events carry the same numbers the in-game Tab
    screen shows, as named per-player tracks in SScoreResultEvent, and the
    exact talent choices in TalentChosen stat events. Player order follows
    the SPlayerSetupEvent list, which maps tracker player ids to users and
    slots. Results are cached per replay file signature.
    """
    stat = os.stat(path)
    sig = '%d:%d' % (stat.st_mtime, stat.st_size)
    cache = {}
    if os.path.exists(SCORESTATS_CACHE_PATH):
        try:
            with open(SCORESTATS_CACHE_PATH, encoding='utf-8') as handle:
                cache = json.load(handle)
        except (ValueError, OSError):
            cache = {}
    entry = cache.get(path) or {}
    if (entry.get('sig') == sig and
            entry.get('v') == SCORESTATS_CACHE_VERSION):
        return entry['stats']

    archive = mpyq.MPQArchive(path)
    header = latest().decode_replay_header(
        archive.header['user_data_header']['content'])
    protocol, _used = find_protocol(header['m_version']['m_baseBuild'])
    details = protocol.decode_replay_details(archive.read_file('replay.details'))
    team_by_slot = {
        player.get('m_workingSetSlotId'): player.get('m_teamId')
        for player in details.get('m_playerList', []) or []
    }
    setups = []
    talents = collections.defaultdict(list)
    xp_breakdown = {}
    level_times = {}
    score = None
    for event in protocol.decode_replay_tracker_events(
            archive.read_file('replay.tracker.events')):
        name = event.get('_event')
        if name == 'NNet.Replay.Tracker.SPlayerSetupEvent':
            setups.append((event.get('m_playerId'), event.get('m_userId'),
                           event.get('m_slotId')))
        elif (name == 'NNet.Replay.Tracker.SStatGameEvent'
                and event.get('m_eventName') == b'LevelUp'):
            # One event per player per team level-up; the team level time
            # is the earliest of its players' events.
            player_id = None
            level = None
            for entry in event.get('m_intData') or []:
                if entry.get('m_key') == b'PlayerID':
                    player_id = entry.get('m_value')
                elif entry.get('m_key') == b'Level':
                    level = entry.get('m_value')
            if player_id is not None and level in (10, 20):
                existing = level_times.setdefault(player_id, {})
                if level not in existing:
                    existing[level] = event.get('_gameloop') or 0
        elif (name == 'NNet.Replay.Tracker.SStatGameEvent'
                and event.get('m_eventName') == b'EndOfGameXPBreakdown'):
            player_id = None
            components = {}
            for entry in event.get('m_intData') or []:
                if entry.get('m_key') == b'PlayerID':
                    player_id = entry.get('m_value')
            for entry in event.get('m_fixedData') or []:
                key = decode_blob(entry.get('m_key'))
                if key in XP_BREAKDOWN_KEYS:
                    components[key] = (entry.get('m_value') or 0) // XP_FIXED_SCALE
            if player_id is not None and components:
                xp_breakdown[player_id] = components
        elif (name == 'NNet.Replay.Tracker.SStatGameEvent'
                and event.get('m_eventName') == b'TalentChosen'):
            player_id = None
            talent_id = None
            for entry in event.get('m_intData') or []:
                if entry.get('m_key') == b'PlayerID':
                    player_id = entry.get('m_value')
            for entry in event.get('m_stringData') or []:
                if entry.get('m_key') == b'PurchaseName':
                    talent_id = decode_blob(entry.get('m_value'))
            if player_id is not None and talent_id:
                talents[player_id].append(talent_id)
        elif name == 'NNet.Replay.Tracker.SScoreResultEvent':
            score = event
    stats = []
    if score is not None:
        tracks = {}
        for instance in score.get('m_instanceList') or []:
            values = [entry[0]['m_value'] if entry else None
                      for entry in instance.get('m_values') or []]
            tracks[decode_blob(instance.get('m_name'))] = values
        team_level_times = {}
        for player_id, levels in level_times.items():
            slot = next((s for s in setups if s[0] == player_id), None)
            team = team_by_slot.get(slot[2]) if slot else None
            if team is None:
                continue
            agg = team_level_times.setdefault(team, {})
            for level, loop in levels.items():
                seconds = loop / 16.0
                if level not in agg or seconds < agg[level]:
                    agg[level] = seconds
        for position, (player_id, user_id, slot_id) in enumerate(
                sorted(setups)):
            team = team_by_slot.get(slot_id)
            breakdown = xp_breakdown.get(player_id)
            times = team_level_times.get(team, {})
            row_times = {'level10_at': times.get(10),
                         'level20_at': times.get(20)}
            row = {'position': position, 'player_id': player_id,
                   'user_id': user_id, 'slot_id': slot_id, 'team': team,
                   'xp_breakdown': breakdown,
                   'talent_ids': talents.get(player_id, []),
                   'talent_levels': TIER_LEVELS[:len(talents.get(
                       player_id, []))],
                   'level10_at': row_times['level10_at'],
                   'level20_at': row_times['level20_at']}
            for key, track_name in SCORE_STATUSES:
                values = tracks.get(track_name) or []
                row[key] = values[position] if position < len(values) else None
            awards = []
            for award_name, track in AWARD_TRACKS:
                values = tracks.get(track) or []
                if position < len(values) and values[position]:
                    awards.append(award_name)
            row['awards'] = awards
            stats.append(row)
    cache[path] = {'sig': sig, 'v': SCORESTATS_CACHE_VERSION,
                   'stats': stats}
    with open(SCORESTATS_CACHE_PATH, 'w', encoding='utf-8') as handle:
        json.dump(cache, handle)
    return stats


def default_watch_folder():
    """The default Heroes of the Storm documents folder, if it exists."""
    candidate = os.path.join(os.path.expanduser('~'), 'Documents',
                             'Heroes of the Storm')
    return candidate if os.path.isdir(candidate) else None


def _has_replays(folder):
    """Return whether a folder contains at least one replay file."""
    if not folder or not os.path.isdir(folder):
        return False
    for _dirpath, _dirs, files in os.walk(folder):
        if any(name.lower().endswith('.stormreplay') for name in files):
            return True
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='StormPeek: watch Heroes of the Storm replays in a '
                    'dashboard window.')
    parser.add_argument('paths', nargs='*',
                        help='.StormReplay files or directories to watch; '
                             'the documents folder is used when absent')
    args = parser.parse_args(argv)
    folder = None
    for path in args.paths or []:
        if os.path.isdir(path):
            folder = path
            break
        if os.path.isfile(path):
            folder = os.path.dirname(path)
            break
    if folder is None:
        folder = default_watch_folder()
        if folder is None or not _has_replays(folder):
            folder = _prompt_for_replay_folder()
            if folder is None:
                return 0
    if _frozen() or os.environ.get('STORMPEEK_CHECK_PREREQS') == '1':
        if not prereqs.ensure_prerequisites(
                user_data_dir(), windowed=not _console_available()):
            return 0
    from webui import run as run_web
    return run_web(folder)


STARTUP_ERROR_LOG = os.path.join(user_data_dir(), 'startup_errors.log')


def _console_available():
    """False under pythonw and the windowed release build, where anything
    printed goes to a console handle no one can see."""
    if _frozen():
        return False
    return not os.path.basename(sys.executable or '').lower().startswith(
        'pythonw')


def _prompt_for_replay_folder():
    """Ask for a replay folder when the default location has none."""
    if _console_available():
        print('No Heroes of the Storm replays were found.')
        try:
            answer = input('Choose a specific folder? [y/N] ').strip().lower()
            if answer not in ('y', 'yes'):
                return None
            return input('Replay folder: ').strip().strip('"') or None
        except (EOFError, KeyboardInterrupt):
            return None

    import tkinter as tk
    from tkinter import filedialog, messagebox
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        choose = messagebox.askyesno(
            'No replays found',
            'No Heroes of the Storm replays were found.\n\n'
            'Would you like to choose a specific folder?\n\n'
            'Yes: choose a folder\nNo: quit StormPeek',
            icon='warning', parent=root)
        if not choose:
            return None
        return filedialog.askdirectory(
            parent=root, title='Choose a replay folder',
            initialdir=default_watch_folder() or os.path.expanduser('~'))
    finally:
        root.destroy()


def _log_failure():
    """Append the current exception to the startup error log."""
    try:
        with open(STARTUP_ERROR_LOG, 'a', encoding='utf-8') as handle:
            handle.write('----\n')
            handle.write(datetime.now().isoformat(timespec='seconds') + '\n')
            traceback.print_exception(*sys.exc_info(), file=handle)
    except Exception:
        pass


def _show_failure():
    """Show the failure in a message box when there is no console."""
    if _console_available():
        return
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            'StormPeek',
            'StormPeek failed.\n\nThe details were written to:\n'
            + STARTUP_ERROR_LOG)
        root.destroy()
    except Exception:
        pass


def _report_failure():
    _log_failure()
    _show_failure()


def _run_guarded():
    """Run main with a last-resort failure report.

    pythonw has no console, so a startup failure is otherwise invisible.
    The traceback goes to the startup error log either way; without a
    console it is also shown in a message box. With a console the
    exception is re-raised so the traceback prints as before.
    """
    try:
        return main()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise
    except Exception:
        _report_failure()
        if _console_available():
            raise
        return 1


if __name__ == '__main__':
    sys.exit(_run_guarded())