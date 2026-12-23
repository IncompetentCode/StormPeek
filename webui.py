"""Web dashboard for StormPeek.

Serves a single column dark themed page on localhost: the most recent
replay, as team cards with clickable portraits (Heroes Profile), a chip row
of final scoreboard numbers and an expandable drill-down per player with
talent choices. The replay chat sits below.
"""

import json
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from hots import (NO_WINDOW, _humanize_talent, bundle_path,
                  find_newest_replay, format_elapsed,
                  load_replay, read_match_stats,
                  talent_desc, talent_icon, user_data_dir)
import heroassets

TAG_CACHE_PATH = os.path.join(user_data_dir(), 'battletags.json')
FONTS_DIR = bundle_path('assets', 'fonts')
EMOJI_DIR = bundle_path('assets', 'emoji')
TALENT_ICON_DIR = os.path.join(user_data_dir(), 'talent_icons')
TALENT_ICON_URL = ('https://raw.githubusercontent.com/heroespatchnotes/'
                   'heroes-talents/master/images/talents/')

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StormPeek</title>
<style>
  :root {
    --bg: #10131a; --panel: #171b25; --panel2: #1e2430; --line: #2a3140;
    --text: #e4e8f0; --dim: #8d96a8; --ally: #4da3ff; --enemy: #ff5d6c;
    --ally-bg: rgba(77, 163, 255, 0.10); --enemy-bg: rgba(255, 93, 108, 0.10);
    --win: #63d97e; --loss: #ff7a86;
  }
  @font-face {
      font-family: 'MetronicForBlizzard';
      src: url('/fonts/metronic-for-blizzard-bold.otf') format('opentype');
      font-weight: 700;
  }
  @font-face {
      font-family: 'MyriadPro';
      src: url('/fonts/MyriadPro-Regular.ttf') format('truetype');
      font-weight: 400;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body { margin: 0; background: #000; color: var(--text);
         font: 14px/1.45 'MyriadPro', "Segoe UI", system-ui, sans-serif;
         display: flex; align-items: center; justify-content: center; }
  h1, h2, h3, .team h3, .side, header h1 {
      font-family: 'MetronicForBlizzard', "Segoe UI", system-ui, sans-serif;
  }
  /* Fill the whole viewport; letterboxing to 16:9 left black side bars
     whenever the window is wider than 16:9. */
  .stage { position: relative; width: 100vw; height: 100vh;
           background: var(--bg); display: flex; flex-direction: column;
           overflow: hidden; }
  .phasebar { display: none; align-items: center; gap: 8px;
      position: absolute; top: 8px; right: 12px; z-index: 6;
      padding: 4px 10px; background: var(--panel);
      border: 1px solid var(--line); border-radius: 6px;
      color: var(--dim); font-size: 12px; }
  /* While loading, the status chip sits under the centred ghost emoji
     instead of the top-right corner. The emoji is 29x32 scaled to 200px
     wide, so roughly 220px tall around the centre. */
  .phasebar.centered { left: 50%; right: auto;
      top: calc(50% + 124px); transform: translateX(-50%); }
  .spinner { width: 12px; height: 12px; border: 2px solid var(--line);
      border-top-color: var(--ally); border-radius: 50%; flex: 0 0 12px;
      animation: spin 0.8s linear infinite; }
  .dimmer { position: absolute; inset: 0; z-index: 3;
      background: rgba(5, 7, 10, 0.55); opacity: 0;
      transition: opacity 0.6s ease; pointer-events: none; }
  .dimmer.show { opacity: 1; }
  .loademoji { position: absolute; inset: 0; display: flex;
      align-items: center; justify-content: center; z-index: 4;
      pointer-events: none; opacity: 0; transition: opacity 0.6s ease; }
  .loademoji.show { opacity: 1; }
  @keyframes contentfade { from { opacity: 0; } to { opacity: 1; } }
  main.fadein { animation: contentfade 0.45s ease; }
  .loademoji img { width: 200px; height: auto; image-rendering: pixelated; }
  @keyframes spin { to { transform: rotate(360deg); } }
  /* A two-keyframe pulse run with alternate so each direction eases in and
     out and the loop boundary is seamless. */
  @keyframes ownerglow {
      from { box-shadow: 0 0 0 0 rgba(140, 190, 255, 0); }
      to { box-shadow: 0 0 5px 1px rgba(140, 190, 255, 0.55); }
  }
  #vignette { position: absolute; inset: 0; display: none; z-index: 5;
              background: rgba(5, 7, 10, 0.62); }
  #vignette.open { display: flex; align-items: center;
                   justify-content: center; }
  #vignette .panel { background: var(--panel); border: 1px solid var(--line);
      border-radius: 10px; padding: 18px 22px; max-width: 920px; width: 92%; }
  #vignette h3 { margin: 0 0 10px; font-size: 16px; }
  #vignette .t { font-size: 12px; color: var(--dim); margin: 2px 0; }
  #vignette .t a { color: #9ecbff; text-decoration: none; }
  #vignette .t a:hover { text-decoration: underline; }
  #vignette .panel.credits { max-width: 620px; width: 92%;
      display: flex; flex-direction: column; justify-content: center;
      align-items: center; text-align: center; gap: 20px;
      min-height: 48vh; }
  #vignette .cicon { width: 64px; height: 64px; }
  #vignette .clabel { font-size: 11px; letter-spacing: .1em;
      text-transform: uppercase; color: var(--dim); margin-bottom: 8px; }
  #vignette .cbig { font-size: 26px; font-weight: 700; color: #9ecbff;
      text-decoration: none; }
  #vignette .cbig:hover { text-decoration: underline; }
  #vignette .cnames { display: flex; gap: 12px; flex-wrap: wrap;
      justify-content: center; }
  #vignette .cnames span { background: var(--panel2);
      border: 1px solid var(--line); border-radius: 8px;
      padding: 8px 16px; font-size: 15px; }
  #vignette .ctools { display: flex; flex-wrap: wrap; gap: 8px;
      justify-content: center; }
  #vignette .ctools a { background: var(--panel2);
      border: 1px solid var(--line); border-radius: 999px;
      padding: 4px 12px; font-size: 12px; color: var(--dim);
      text-decoration: none; }
  #vignette .ctools a:hover { color: #9ecbff; border-color: var(--ally); }
  .talentgrid { display: grid; grid-template-columns: 48px 44px 200px 1fr;
      grid-auto-rows: 56px; }
  .talentgrid .tcell { border-bottom: 1px solid var(--line); padding: 8px;
      display: flex; align-items: flex-start; box-sizing: border-box;
      font-size: 14px; color: #c7cdd8; overflow: hidden; min-width: 0; }
  .talentgrid .thead { font-size: 11px; color: var(--dim);
      letter-spacing: .04em; align-items: center; }
  .talentgrid .lvl { color: var(--dim); }
  .talentgrid .ico img { width: 32px; height: 32px; display: block; }
  .talentgrid .nm { white-space: nowrap; text-overflow: ellipsis;
      line-height: 18px; }
  .talentgrid .desc { font-size: 12px; color: var(--dim); min-width: 0; }
  .talentgrid .desctxt { line-height: 18px; display: -webkit-box;
      -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .talentgrid .none { color: var(--dim); grid-column: 1 / -1; }
  #vignette .close { cursor: pointer; margin-top: 8px;
      border-top: 1px solid var(--line); padding-top: 6px; }
  #vignette .close:hover { color: var(--text); }
  #xphost { flex: 0 0 auto; background: var(--panel);
      border: 1px solid var(--line); border-radius: 8px;
      padding: 8px 10px; margin-bottom: 10px; }
  table.xptab { width: 100%; border-collapse: collapse; font-size: 12px; }
  table.xptab th { font-weight: 600; text-align: right; padding: 3px 6px;
      letter-spacing: .04em; }
  table.xptab th:first-child { text-align: left; color: var(--dim); }
  table.xptab th.ally { color: var(--ally); }
  table.xptab th.enemy { color: var(--enemy); }
  table.xptab td { color: #c7cdd8; text-align: right; padding: 3px 6px;
      font-variant-numeric: tabular-nums;
      border-top: 1px solid var(--line); }
  table.xptab td:first-child { text-align: left; color: var(--dim); }
  table.xptab td.win { color: #ffffff; font-weight: 700; }
  table.xptab th.diff { color: var(--dim); }
  table.xptab td.diff { color: var(--dim); }
  table.xptab td.diff.good { color: var(--win); }
  table.xptab td.diff.bad { color: var(--loss); }
  header { padding: 8px 16px; background: var(--panel);
           border-bottom: 1px solid var(--line);
           display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap;
           flex: 0 0 auto; }
  header h1 { font-size: 15px; margin: 0; font-weight: 700;
              letter-spacing: .04em; }
  header .appicon { width: 22px; height: 22px; align-self: center;
      pointer-events: none; }
  header .meta { color: var(--dim); font-size: 12px; }
  header .meta .sep { display: inline-block; width: 1px; height: 12px;
      background: var(--line); margin: 0 10px; vertical-align: middle; }
  main { flex: 1 1 auto; min-height: 0; display: grid;
         grid-template-columns: 2fr 1fr; gap: 12px; padding: 12px; }
  .col { min-height: 0; display: flex; flex-direction: column; }
  .col .scroll { flex: 1 1 auto; min-height: 0; overflow-y: auto;
                 padding-right: 4px; }
  h2 { font-size: 11px; letter-spacing: .1em; text-transform: uppercase;
       color: var(--dim); margin: 0 0 6px; flex: 0 0 auto; }
  table.score { width: 100%; border-collapse: separate;
                border-spacing: 0;
                font-variant-numeric: tabular-nums; }
  table.score th { font-size: 10px; font-weight: 600; color: var(--dim);
                   padding: 3px 6px; text-align: center;
                   letter-spacing: .06em; }
  table.score th.sortable { cursor: pointer; user-select: none; }
  table.score th.sortable:hover { color: var(--text); }
  .colorbtn { background: var(--panel2);
      border: 1px solid var(--line); color: var(--text);
      border-radius: 6px; font-size: 11px; padding: 4px 12px;
      cursor: pointer; letter-spacing: .02em; }
  .colorbtn.on { background: var(--ally-bg); border-color: var(--ally); }
  .colorbtn.push { margin-left: auto; }
  .hdrsep { align-self: center; width: 1px; height: 16px;
      background: var(--line); }
  .winbtn { background: none; border: none; color: var(--dim);
      font-size: 13px; width: 26px; height: 22px; border-radius: 4px;
      cursor: pointer; }
  .winbtn:hover { background: var(--panel2); color: var(--text); }
  table.score th.namecol { text-align: left; }
  table.score th.talentscol, table.score td.talentscol {
      text-align: center; width: 1%; white-space: nowrap; }
  table.score td { padding: var(--rowpad, 4px) 6px; border-top: 1px solid var(--line);
                   border-left: 1px solid var(--line); text-align: center;
                   font-size: 14px; color: #c7cdd8; }
  /* A single outline around the whole owner row, not per cell. */
  table.score tr.owner {
      outline: 1px solid rgba(255, 255, 255, 0.6);
      animation: ownerglow 1.4s ease-in-out infinite alternate;
  }
  .scorewrap { border: 1px solid var(--line); border-radius: 8px;
      overflow: hidden; background: var(--panel); }
  table.score tr.split td { border-top: 2px solid #5b6577; }
  table.score td.namecell { text-align: left; display: flex; gap: 8px;
                            align-items: center; }
  table.score tr.ally td { background: var(--ally-bg); }
  table.score tr.enemy td { background: var(--enemy-bg); }
  table.score td.best { color: #ffffff; font-weight: 700; }
  .pic { width: 44px; height: 44px; border-radius: 4px; flex: 0 0 44px;
         background: var(--panel2); overflow: hidden; display: block; }
  .pic img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .nm { min-width: 0; display: flex; flex-direction: column; }
  .hero { font-weight: 700; font-size: 15px; }
  .herorow { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
  .award { font-size: 9px; line-height: 1.5; padding: 0 6px;
      border-radius: 8px; background: rgba(255, 215, 106, 0.12);
      color: #ffd76a; border: 1px solid rgba(255, 215, 106, 0.4);
      white-space: nowrap; cursor: default; }
  .award.mvp { color: var(--win); background: rgba(99, 217, 126, 0.12);
      border-color: rgba(99, 217, 126, 0.5); }
  .groupbadge { font-size: 9px; line-height: 1.5; padding: 0 5px;
      border-radius: 8px; background: var(--panel2);
      border: 1px solid var(--line); white-space: nowrap;
      cursor: default; }
  .groupbadge.ally { color: #9ecbff; }
  .groupbadge.enemy { color: #ff9aa6; }
  tr.ally .hero { color: #9ecbff; }
  tr.enemy .hero { color: #ff9aa6; }
  .pl { color: var(--dim); font-size: 12px; display: flex; gap: 5px;
        align-items: center; }
  .tagcopy { cursor: pointer; border-bottom: 1px dotted var(--dim); }
  .tagcopy:hover { color: var(--text); }
  .xpline { font-size: 10px; color: var(--dim); padding: 1px 6px 0; }
  .chip { font-size: 10px; padding: 0 5px; border-radius: 8px;
          background: var(--panel2); color: var(--dim); white-space: nowrap; }
  .chip.win { color: var(--win); }
  .chip.loss { color: var(--loss); }
  .toggle { background: var(--panel2); border: 1px solid var(--line);
            color: var(--text); border-radius: 6px; font-size: 11px;
            padding: 4px 12px; cursor: pointer; letter-spacing: .02em; }
  .toggle:hover { background: var(--ally-bg); border-color: var(--ally);
            color: #ffffff; }
  .awardsbtn { margin-left: auto; background: var(--panel2);
      border: 1px solid var(--line); color: var(--text);
      border-radius: 6px; font-size: 11px; padding: 4px 12px;
      cursor: pointer; letter-spacing: .02em; }
  .awardsbtn:hover { background: var(--ally-bg); border-color: var(--ally); }
  #vignette .panel.awards { max-height: 82%; overflow-y: auto; }
  #vignette .awardrow { margin: 6px 0; }
  #vignette .awardrow h3 { margin: 0 0 4px; font-size: 13px; }

  .scorefoot { display: flex; justify-content: space-between;
               align-items: center; padding: 8px 6px 2px; }
  .scorefoot .side { font-size: 13px; font-weight: 700; }
  .scorefoot .ally { color: var(--ally); }
  .scorefoot .enemy { color: var(--enemy); }
  .scorefoot .lv { display: block; font-size: 10px; color: var(--dim);
                   font-weight: 400; }
  .scorefoot .vs { color: var(--dim); font-size: 18px;
      font-family: 'MetronicForBlizzard', "Segoe UI", system-ui, sans-serif; }
  .chat { flex: 1 1 auto; min-height: 0; overflow-y: auto;
          background: var(--panel); border: 1px solid var(--line);
          border-radius: 8px; padding: 8px 10px;
          font: 12.5px/1.55 Consolas, "Cascadia Mono", monospace; }
  .chat .msg { margin: 2px 0; }
  .chat .t { color: var(--dim); }
  .chat .s { font-weight: 700; }
  .empty { color: var(--dim); padding: 6px; }
  a { color: inherit; text-decoration: none; }
</style>
</head>
<body>
<div class="stage">
  <header onmousedown="winDrag(event)">
    <img class="appicon" src="/appicon.png" alt="">
    <h1>StormPeek</h1>
    <span class="meta" id="matchline"></span>
    <button class="colorbtn push" id="btn-last" onclick="setModeLast()"
      title="follow the newest replay">Last</button>
    <button class="colorbtn" id="btn-open" onclick="pickReplay()"
      title="pick a specific replay">Open</button>
    <span class="hdrsep"></span>
    <button class="colorbtn" onclick="openVignette('credits')"
      title="credits">credits</button>
    <button class="colorbtn" id="colorbtn" onclick="toggleColor()"
      title="grade numbers red to green">color</button>
    <button class="winbtn" onclick="winMin()" title="minimize">&#8211;</button>
    <button class="winbtn" onclick="winClose()" title="close">&#10005;</button>
  </header>
  <div class="phasebar" id="phasebar"></div>
  <main>
    <div class="col">
      <h2>Most recent game</h2>
      <div class="scroll" id="teams"></div>
    </div>
    <div class="col">
      <h2>Experience</h2>
      <div id="xphost"></div>
      <h2>Replay chat</h2>
      <div class="chat" id="chat"></div>
    </div>
  </main>
  <div class="dimmer" id="dimmer"></div>
  <div class="loademoji" id="loademoji">
    <img src="/emoji/ghost_boogie.apng" alt="">
  </div>
  <div id="vignette"></div>
</div>
<script>
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
}
function hpUrl(player) {
  // Heroes Profile's route is Player/{battletag}/{blizz_id}/{region},
  // taken from the site's own route table. The replay stores all three:
  // the tag, the toon id as blizz_id, and the toon region.
  if (!player.tag || player.bnet_id == null) return '';
  var region = player.region != null ? player.region : 1;
  return 'https://www.heroesprofile.com/Player/' +
    encodeURIComponent(player.tag) + '/' + player.bnet_id + '/' + region;
}
function fmt(n) {
  if (n == null) return '—';
  return Number(n).toLocaleString('en-US');
}
function fmtShort(n) {
  if (n == null) return '—';
  var v = Number(n);
  if (Math.abs(v) >= 100000) return Math.round(v / 1000) + 'k';
  if (Math.abs(v) >= 10000) return (v / 1000).toFixed(1) + 'k';
  return String(v);
}
const AWARD_DESC = {
  'MVP': 'Most valuable player: the best overall performance.',
  'Dominator': 'Highest kill streak in the match.',
  'Avenger': 'Most revenge kills.',
  'Daredevil': 'Most daredevil escapes.',
  'Escape Artist': 'Most takedowns taken while escaping.',
  'Experienced': 'Highest experience contribution.',
  'Painbringer': 'Most hero damage dealt.',
  'Finisher': 'Most kills.',
  'Hat Trick': 'Scored the first three kills of the match.',
  'Clutch Healer': 'Most clutch healing performed.',
  'Protector': 'Most protection (shielding) given to allies.',
  'Sole Survivor': 'Finished the match with no deaths.',
  'Siege Master': 'Most siege damage dealt.',
  'Bulwark': 'Most damage taken.',
  'Team Player': 'Most deaths while outnumbered.',
  'Main Healer': 'Most healing done to allies.',
  'Stunner': 'Most stuns landed.',
  'Trapper': 'Most roots landed.',
  'Silencer': 'Most silences landed.',
  'Headhunter': 'Most mercenary camps captured.',
  'Moneybags': 'Most coins paid (blacksmith / map gold).',
  'Immortal Slayer': 'Most damage to immortal targets.',
  'Zerg Crusher': 'Most damage to Zerg units.',
  'Garden Terror': 'Most damage to plants (Garden of Terror).',
  'Guardian Slayer': 'Most damage to shrine minions.',
  'Cannoneer': 'Most damage to altars (Towers of Doom).',
  'Da Bomb': 'Most nuke damage dealt.',
  'Guardian': 'Most teamfight damage taken.',
  'Combat Medic': 'Most teamfight healing done.',
  'Scrapper': 'Most teamfight hero damage done.',
  'Temple Master': 'Most time spent on the temple point.'
};
const COLS = [
  ['kp', 'K%', 'max'],
  ['kills', 'K', 'max'], ['takedowns', 'T', 'max'], ['deaths', 'D', 'max'],
  ['hero_damage', 'HERO', 'max'], ['siege_damage', 'SIEGE', 'max'],
  ['healing', 'HEAL', 'max'], ['self_healing', 'SELF', 'max'],
  ['xp', 'XP', 'max'], ['time_dead', 'DEAD', 'min'],
  ['mercs', 'MERC', 'max']
];
function rowHtml(player, leaders, index, split) {
  var side = player._ally ? 'ally' : 'enemy';
  var slug = (player.hero || '').toLowerCase().replace(/['.]/g, '')
    .replace(/[^a-z0-9-]+/g, '-').replace(/-{2,}/g, '-').replace(/^-|-$/g, '');
  var tag = player.tag
    ? '<span class="tagcopy" data-tag="' + esc(player.tag) +
      '" title="copy battle tag" onclick="copyTag(this)">' +
      esc(player.tag.indexOf('#') >= 0 ?
          player.tag.slice(player.tag.indexOf('#')) : player.tag) +
      '</span>'
    : '';
  var pic = player.portrait
    ? '<a class="pic" href="' + esc(hpUrl(player)) + '" target="_blank" ' +
      'rel="noreferrer"><img src="/portrait/hero/' + encodeURIComponent(slug) +
      '.png" onerror="this.remove()"></a>'
    : '<span class="pic"></span>';
  var ownerClass = player.owner ? ' owner' : '';
  var cells = COLS.map(function (col) {
    var stats = player.stats || {};
    var value = stats[col[0]];
    var best = leaders[index] && leaders[index][col[0]];
    var colr = (player._cellcolor || {})[col[0]];
    return '<td class="' + (best ? 'best' : '') + '"' +
      (colr ? ' style="color:' + colr + '"' : '') +
      ' title="' + col[1] + '">' + fmtShort(value) + '</td>';
  }).join('');
  var awards = (player.stats && player.stats.awards) || [];
  var badges = awards.map(function (a) {
    return '<span class="award' + (a === 'MVP' ? ' mvp' : '') +
      '" title="' + esc(AWARD_DESC[a] || a) + '">' + esc(a) + '</span>';
  }).join('');
  var groupBadge = player._group
    ? '<span class="groupbadge ' + (player._ally ? 'ally' : 'enemy') +
      '" title="Team ' + (player._ally ? 'one' : 'two') + ', Group ' +
      player._group + '">G' + player._group + '</span>'
    : '';
  return '<tr class="' + side + ownerClass + (split ? ' split' : '') +
    '">' +
    '<td class="namecell">' + pic +
    '<span class="nm"><span class="herorow"><span class="hero">' +
    esc(player.hero || '?') + '</span>' + groupBadge + badges + '</span>' +
    '<span class="pl">' + esc(player.name) + ' ' + tag +
    '</span>' +
    '</span></td>' + cells +
    '<td class="talentscol"><button class="toggle" ' +
    'onclick="openVignette(\\'talents\\', ' + index +
    ')">talents</button></td></tr>';
}
function clockText(seconds) {
  if (seconds == null) return '—';
  var minutes = Math.floor(seconds / 60);
  var rest = Math.round(seconds % 60);
  return minutes + ':' + (rest < 10 ? '0' + rest : rest);
}
function fitScoreTable() {
  // Grow or shrink row padding so the score table fills the left column
  // exactly, without a scrollbar, at any window height.
  var host = document.getElementById('teams');
  var t = host && host.querySelector('table.score');
  if (!t || !t.tBodies[0] || !t.tBodies[0].rows.length) return;
  var foot = host.querySelector('.scorefoot');
  var head = t.tHead ? t.tHead.offsetHeight : 0;
  var rows = t.tBodies[0].rows.length;
  var avail = host.clientHeight - (foot ? foot.offsetHeight : 0) - head - 2;
  if (avail <= 0) return;
  // The row's fixed content height is the 44px portrait plus a border; the
  // text column is shorter. Using a constant (instead of re-measuring the
  // current row) avoids a feedback loop where each pass re-grows the row.
  var content = 45;
  var pad = (avail / rows - content) / 2;
  pad = Math.max(1, Math.min(9, pad));
  document.documentElement.style.setProperty('--rowpad', pad + 'px');
}
function pctOf(delta, base) {
  if (!base) return '';
  var p = Math.round(delta / base * 100);
  return ' (' + (p > 0 ? '+' : '') + p + '%)';
}
function fmtDelta(n) {
  if (n == null) return '—';
  var sign = n > 0 ? '+' : (n < 0 ? '-' : '');
  return sign + fmt(Math.abs(n));
}
function fmtDeltaClock(seconds) {
  if (seconds == null) return '—';
  var sign = seconds > 0 ? '+' : (seconds < 0 ? '-' : '');
  var abs = Math.abs(seconds);
  var minutes = Math.floor(abs / 60);
  var rest = Math.round(abs % 60);
  return sign + minutes + ':' + (rest < 10 ? '0' + rest : rest);
}
function diffClass(delta, invert) {
  if (delta == null || delta === 0) return 'diff';
  var good = invert ? delta < 0 : delta > 0;
  return 'diff ' + (good ? 'good' : 'bad');
}
function xpTableHtml(ally, enemy) {
  var a = (ally && ally.stats) || {};
  var e = (enemy && enemy.stats) || {};
  var sections = [['Minions', 'MinionXP'], ['Creeps', 'CreepXP'],
                  ['Structures', 'StructureXP'], ['Heroes', 'HeroXP'],
                  ['Trickle', 'TrickleXP']];
  var body = sections.map(function (pair) {
    var av = ((a.xp_breakdown || {})[pair[1]]) || 0;
    var ev = ((e.xp_breakdown || {})[pair[1]]) || 0;
    var aw = av > ev, ew = ev > av;
    return '<tr><td>' + pair[0] + '</td>' +
      '<td class="' + (aw ? 'win' : '') + '">' + fmt(av) + '</td>' +
      '<td class="' + (ew ? 'win' : '') + '">' + fmt(ev) + '</td>' +
      '<td class="' + diffClass(av - ev, false) + '">' +
      fmtDelta(av - ev) + pctOf(av - ev, ev) + '</td></tr>';
  }).join('');
  var at = a.xp_breakdown || {}, et = e.xp_breakdown || {};
  var keys = ['MinionXP', 'CreepXP', 'StructureXP', 'HeroXP', 'TrickleXP'];
  var atTotal = keys.reduce(function (sum, key) {
    return sum + ((at[key]) || 0);
  }, 0);
  var etTotal = keys.reduce(function (sum, key) {
    return sum + ((et[key]) || 0);
  }, 0);
  body += '<tr><td>Team XP</td>' +
    '<td class="' + (atTotal > etTotal ? 'win' : '') + '">' +
    fmt(atTotal) + '</td><td class="' + (etTotal > atTotal ? 'win' :
    '') + '">' + fmt(etTotal) + '</td>' +
    '<td class="' + diffClass(atTotal - etTotal, false) + '">' +
    fmtDelta(atTotal - etTotal) + pctOf(atTotal - etTotal, etTotal) +
    '</td></tr>';
  [['Level 10 at', a.level10_at, e.level10_at],
   ['Level 20 at', a.level20_at, e.level20_at]].forEach(function (row) {
    var av = row[1], ev = row[2];
    var aw = av != null && (ev == null || av < ev);
    var ew = ev != null && (av == null || ev < av);
    var d = (av == null || ev == null) ? null : av - ev;
    body += '<tr><td>' + row[0] + '</td>' +
      '<td class="' + (aw ? 'win' : '') + '">' + clockText(av) + '</td>' +
      '<td class="' + (ew ? 'win' : '') + '">' + clockText(ev) +
      '</td><td class="' + diffClass(d, true) + '">' + fmtDeltaClock(d) +
      pctOf(d, ev) + '</td></tr>';
  });
  return '<table class="xptab"><tr><th>Experience</th>' +
    '<th class="ally">Your team</th><th class="enemy">Enemy team</th>' +
    '<th class="diff">Diff</th></tr>' + body + '</table>';
}
function copyTag(el) {
  var text = el.getAttribute('data-tag');
  var restore = function () {
    var old = el.textContent;
    el.textContent = 'copied';
    setTimeout(function () { el.textContent = old; }, 1200);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(restore, function () {
      fallbackCopy(text, restore);
    });
  } else {
    fallbackCopy(text, restore);
  }
}
function fallbackCopy(text, restore) {
  var area = document.createElement('textarea');
  area.value = text;
  document.body.appendChild(area);
  area.select();
  try {
    document.execCommand('copy');
    restore();
  } finally {
    area.remove();
  }
}
var lastState = null;
var orderedPlayers = [];
// Vignette state lives here and nowhere else. Every vignette opens
// through openVignette and closes through closeVignette, so a new
// vignette cannot leave stale state behind: add a draw branch in
// drawVignette and open with openVignette('mode', index).
var vigMode = null;
var vigIndex = -1;
var sortCol = null;
var sortDir = 'desc';
var colorMode = false;
function toggleColor() {
  colorMode = !colorMode;
  var b = document.getElementById('colorbtn');
  if (b) b.className = 'colorbtn' + (colorMode ? ' on' : '');
  if (lastState) render(lastState);
}
function pyapi() { return (window.pywebview && window.pywebview.api) || null; }
var pollTimer = null;
// Pull the state now instead of waiting out the poll interval, after a
// mode switch has already happened server side.
function pollNow() {
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  poll();
}
function setModeLast() {
  var a = pyapi();
  if (a) a.set_replay_mode('last').then(function () { pollNow(); });
}
function pickReplay() {
  var a = pyapi();
  if (a) a.open_replay().then(function () { pollNow(); });
}
function winMin() { var a = pyapi(); if (a) a.minimize(); }
function winClose() { var a = pyapi(); if (a) a.close(); }
function winDrag(ev) {
  if (ev.target.closest('button')) return;
  var a = pyapi(); if (a) a.start_drag();
}
function clickSort(col) {
  // First click descending, second ascending, third clears the sort.
  if (sortCol === col) {
    if (sortDir === 'desc') {
      sortDir = 'asc';
    } else {
      sortCol = null;
      sortDir = 'desc';
    }
  } else {
    sortCol = col;
    sortDir = 'desc';
  }
  if (lastState) render(lastState);
}
function openVignette(mode, index) {
  vigMode = mode;
  vigIndex = (index == null) ? -1 : index;
  drawVignette();
}
function closeVignette() {
  vigMode = null;
  vigIndex = -1;
  drawVignette();
}
function drawVignette() {
  var host = document.getElementById('vignette');
  if (vigMode === 'credits') {
    host.className = 'open';
    var tools = [
      ['Python', 'https://www.python.org/'],
      ['pywebview', 'https://pywebview.flowrl.com/'],
      ['Blizzard heroprotocol', 'https://github.com/Blizzard/heroprotocol'],
      ['mpyq', 'https://github.com/ladisp/mpyq'],
      ['Heroes.StormReplayParser',
        'https://www.nuget.org/packages/Heroes.StormReplayParser'],
      ['heroes-talents catalog',
        'https://github.com/heroespatchnotes/heroes-talents'],
      ['Heroes Profile', 'https://www.heroesprofile.com/'],
      ['PyInstaller', 'https://pyinstaller.org/']
    ];
    host.innerHTML = '<div class="panel credits">' +
      '<img class="cicon" src="/appicon.png" alt="">' +
      '<h3>Credits</h3>' +
      '<div class="csection"><div class="clabel">Built by</div>' +
      '<a class="cbig" href="https://www.heroesprofile.com/Player/Sheena%2311943/7867359/1" target="_blank" rel="noreferrer">Sheena</a></div>' +
      '<div class="csection"><div class="clabel">Shout out to</div>' +
      '<div class="cnames"><span>MEDICARE4ALL</span><span>DinoWitLaser</span></div></div>' +
      '<div class="csection"><div class="clabel">Built with</div>' +
      '<div class="ctools">' +
      tools.map(function (t) {
        return '<a href="' + t[1] + '" target="_blank" rel="noreferrer">' +
          esc(t[0]) + '</a>';
      }).join('') +
      '</div></div>' +
      '<div class="t close" onclick="closeVignette()">close</div></div>';
    return;
  }
  if (vigIndex < 0 || !lastState || !lastState.match) {
    host.className = '';
    host.innerHTML = '';
    return;
  }
  var player = (orderedPlayers || [])[vigIndex];
  if (!player) {
    // The index went stale, for example when the player list changed.
    closeVignette();
    return;
  }
  var talents = (player.stats && player.stats.talents) || [];
  var cells = '';
  if (!talents.length) {
    cells = '<div class="tcell none">none recorded</div>';
  } else {
    talents.forEach(function (t) {
      var lvl = t && t.level != null ? String(t.level) : '';
      var name = t && t.name != null ? t.name : String(t);
      var icon = t && t.icon
        ? '<img src="/talenticon/' + encodeURIComponent(t.icon) +
          '" onerror="this.remove()">'
        : '';
      var desc = t && t.description ? t.description : '';
      cells += '<div class="tcell lvl">' + esc(lvl) + '</div>' +
        '<div class="tcell ico">' + icon + '</div>' +
        '<div class="tcell nm">' + esc(name) + '</div>' +
        '<div class="tcell desc" title="' + esc(desc) + '">' +
        '<div class="desctxt">' + esc(desc) + '</div></div>';
    });
  }
  host.className = 'open';
  host.innerHTML = '<div class="panel">' +
    '<h3>' + esc(player.hero || '?') + ' — ' + esc(player.name) + '</h3>' +
    '<div class="talentgrid">' +
    '<div class="tcell thead">Lvl</div><div class="tcell thead"></div>' +
    '<div class="tcell thead">Talent</div>' +
    '<div class="tcell thead">Description</div>' +
    cells + '</div>' +
    '<div class="t close" onclick="closeVignette()">close</div></div>';
}
function fmtDur(seconds) {
  if (seconds == null) return '';
  var s = Math.round(seconds);
  var h = Math.floor(s / 3600);
  var mnt = Math.floor((s % 3600) / 60);
  var sec = s % 60;
  var pad = function (n) { return (n < 10 ? '0' : '') + n; };
  if (h > 0) return h + ':' + pad(mnt) + ':' + pad(sec);
  return pad(mnt) + ':' + pad(sec);
}
function humanTime(iso) {
  var t = new Date(iso.replace(' ', 'T'));
  if (isNaN(t.getTime())) return iso;
  var opts = { month: 'short', day: 'numeric', hour: 'numeric',
               minute: '2-digit', hour12: true };
  if (t.getFullYear() !== new Date().getFullYear()) opts.year = 'numeric';
  return t.toLocaleString(undefined, opts);
}
function agoText(iso) {
  if (!iso) return '';
  var t = new Date(iso.replace(' ', 'T'));
  if (isNaN(t.getTime())) return '';
  var diff = (Date.now() - t.getTime()) / 1000;
  if (diff < 90) return 'just now';
  var mins = Math.round(diff / 60);
  if (mins < 90) return mins + ' min ago';
  var hours = Math.round(mins / 60);
  if (hours < 36) return hours + ' h ago';
  return Math.round(hours / 24) + ' d ago';
}
function dummyPlayers() {
  // Placeholder rows shown while loading so the table layout does not jump
  // when the real data arrives. Ten rows, same shape as a real match.
  var out = [];
  for (var i = 0; i < 10; i++) {
    out.push({
      name: '', hero: '', team: i % 2, owner: i === 1, result: null,
      portrait: false, tag: null, color: '#e4e8f0',
      stats: { kills: null, takedowns: null, deaths: null,
               hero_damage: null, siege_damage: null, healing: null,
               self_healing: null, xp: null, time_dead: null,
               team_takedowns: null, team_level: null,
               xp_breakdown: null, talents: [] }
    });
  }
  return out;
}
var lastMatchKey = null;
function render(state) {
  // Reload the page when the server restarts so an open window never shows
  // a stale layout even if the user cannot trigger a manual refresh.
  if (window.__hotsSid && window.__hotsSid !== state.server_id) {
    location.reload();
    return;
  }
  window.__hotsSid = state.server_id;
  lastState = state;
  var phase = state.phase || 'ready';
  var pb = document.getElementById('phasebar');
  var labels = { starting: 'starting up', loading: 'loading replay data',
                 empty: 'waiting for replays',
                 error: 'problem reading data' };
  pb.className = 'phasebar' + (phase === 'starting' || phase === 'loading'
                               ? ' centered' : '');
  if (phase === 'ready') {
    pb.style.display = 'none';
  } else {
    pb.style.display = 'flex';
    var spin = (phase === 'starting' || phase === 'loading')
      ? '<span class="spinner"></span>' : '';
    // Prefer the live step description from the watcher over a generic label.
    var text = state.status || labels[phase] || phase;
    pb.innerHTML = spin + '<span>' + esc(text) + '</span>';
  }
  // The mode buttons show which source the table follows: the newest
  // replay or a pinned file picked with Open.
  var lb = document.getElementById('btn-last');
  var ob = document.getElementById('btn-open');
  if (lb) lb.className = 'colorbtn push' +
    (state.mode === 'last' ? ' on' : '');
  if (ob) ob.className = 'colorbtn' + (state.mode === 'open' ? ' on' : '');
  var loading = (phase === 'starting' || phase === 'loading');
  document.getElementById('dimmer').className =
    'dimmer' + (loading ? ' show' : '');
  document.getElementById('loademoji').className =
    'loademoji' + (loading ? ' show' : '');
  var m = state.match;
  if (!m) {
    // Lightweight loading screen: keep the DOM small so the window stays
    // responsive while the replay is decoded.
    document.getElementById('matchline').innerHTML = '';
    document.getElementById('teams').innerHTML =
      '<div class="empty">' +
      (phase === 'empty' ? 'No replay yet.' : 'Loading replay data...') +
      '</div>';
    document.getElementById('xphost').innerHTML = '';
    document.getElementById('chat').innerHTML = '';
    return;
  }
  var mid = m.file || ((m.map || '') + '|' + (m.match_time_local || ''));
  var metaParts = [];
  if (m) {
    if (m.map) metaParts.push('<span>' + esc(m.map) + '</span>');
    if (m.match_seconds != null) {
      metaParts.push('<span>' + fmtDur(m.match_seconds) + '</span>');
    }
    var played = m.match_time_local || '';
    if (played) {
      metaParts.push('<span>Played ' + esc(humanTime(played)) + '</span>');
      var ago = agoText(played);
      if (ago) metaParts.push('<span>' + esc(ago) + '</span>');
    }
  }
  document.getElementById('matchline').innerHTML =
    metaParts.join('<span class="sep"></span>');
  var teamsHost = document.getElementById('teams');
  var chatHost = document.getElementById('chat');
  if (!m) {
    teamsHost.innerHTML = '<div class="empty">No replay yet.</div>';
    chatHost.innerHTML = '';
    return;
  }
  var players = m.players || [];
  // The recording player's team is "your team" and the other side is the
  // enemy, whatever the team ids are. Falls back to team parity when no
  // owner is recorded.
  var ownerTeam = null;
  players.forEach(function (p) {
    if (p.owner) ownerTeam = p.team;
  });
  players.forEach(function (p) {
    p._ally = ownerTeam == null ? p.team % 2 === 0 : p.team === ownerTeam;
  });
  // Label pre-made groups within each team; a team has at most two.
  var groupSeq = {};
  players.forEach(function (p) {
    p._group = null;
    if (p.tandem == null) return;
    var seq = groupSeq[p.team] || (groupSeq[p.team] = {});
    if (!(p.tandem in seq)) seq[p.tandem] = Object.keys(seq).length + 1;
    p._group = seq[p.tandem];
  });
  // Show your team first so the table order matches the "your team" label
  // used by the footer and the experience table.
  players = players.slice().sort(function (a, b) {
    if (a._ally === b._ally) return 0;
    return a._ally ? -1 : 1;
  });
  orderedPlayers = players;
  // Kill participation: a player's takedowns against the team's total kill
  // count.
  var teamTotals = {};
  players.forEach(function (p) {
    teamTotals[p.team] = (teamTotals[p.team] || 0) +
      (((p.stats || {}).kills) || 0);
  });
  players.forEach(function (p) {
    var st = p.stats || (p.stats = {});
    var tot = teamTotals[p.team] || 0;
    st.kp = tot ? Math.round(((st.takedowns || 0) / tot) * 100) : null;
  });
  // Column leaders: highest value, except time spent dead where less is
  // better. Mirrors the bright values on the in-game score screen.
  var columnBest = {};
  COLS.forEach(function (col) {
    var others = players.map(function (q) {
      return (q.stats || {})[col[0]];
    }).filter(function (v) { return v != null; });
    if (others.length < 2) return;
    var distinct = {};
    others.forEach(function (v) { distinct[v] = true; });
    if (Object.keys(distinct).length < 2) return;
    columnBest[col[0]] = col[2] === 'min' ? Math.min.apply(null, others)
                                          : Math.max.apply(null, others);
  });
  var leaders = players.map(function (p) {
    var out = {};
    COLS.forEach(function (col) {
      var value = (p.stats || {})[col[0]];
      out[col[0]] = value != null && columnBest[col[0]] === value;
    });
    return out;
  });
  // Optional red-to-green grading per column; deaths and time spent dead are
  // inverted because lower is better.
  if (colorMode) {
    var ranges = {};
    COLS.forEach(function (col) {
      var vals = players.map(function (q) {
        return (q.stats || {})[col[0]];
      }).filter(function (v) { return v != null; });
      ranges[col[0]] = vals.length < 2 ? null
        : [Math.min.apply(null, vals), Math.max.apply(null, vals)];
    });
    players.forEach(function (p) {
      var cc = {};
      COLS.forEach(function (col) {
        var r = ranges[col[0]];
        var v = (p.stats || {})[col[0]];
        if (!r || v == null) { cc[col[0]] = null; return; }
        var t = r[1] === r[0] ? 0.5 : (v - r[0]) / (r[1] - r[0]);
        if (col[0] === 'deaths' || col[0] === 'time_dead') t = 1 - t;
        cc[col[0]] = 'hsl(' + Math.round(t * 120) + ', 70%, 62%)';
      });
      p._cellcolor = cc;
    });
  } else {
    players.forEach(function (p) { p._cellcolor = null; });
  }
  var display = players;
  if (sortCol) {
    display = players.slice().sort(function (a, b) {
      var av = (a.stats || {})[sortCol];
      var bv = (b.stats || {})[sortCol];
      var an = av == null, bn = bv == null;
      if (an && bn) return 0;
      if (an) return 1;
      if (bn) return -1;
      return sortDir === 'desc' ? bv - av : av - bv;
    });
  }
  orderedPlayers = display;
  var header = '<tr><th class="namecol"></th>' + COLS.map(function (col) {
    var mark = sortCol === col[0]
      ? (sortDir === 'desc' ? ' \u25bc' : ' \u25b2') : '';
    return '<th class="sortable" title="sort" onclick="clickSort(\\'' +
      col[0] + '\\')">' + col[1] + mark + '</th>';
  }).join('') + '<th class="talentscol"></th></tr>';
  // The team divider only makes sense in the default team-grouped order;
  // a sort interleaves the two teams, so hide the divider while sorting.
  var firstEnemy = sortCol ? -1
    : display.findIndex(function (p) { return !p._ally; });
  var rows = display.map(function (p, i) {
    return rowHtml(p, leaders, i, i === firstEnemy);
  }).join('');
  var footAlly = players.filter(function (p) {
    return p._ally;
  })[0];
  var footEnemy = players.filter(function (p) {
    return !p._ally;
  })[0];
  function teamKills(teamPlayers) {
    return teamPlayers.reduce(function (sum, p) {
      return sum + (((p.stats || {}).kills) || 0);
    }, 0);
  }
  function resultChip(p) {
    if (!p || !p.result) return '';
    return ' <span class="chip ' + (p.result === 'Win' ? 'win' :
      'loss') + '">' + esc(p.result) + '</span>';
  }
  var allyPlayers = players.filter(function (p) {
    return p._ally;
  });
  var enemyPlayers = players.filter(function (p) {
    return !p._ally;
  });
  var foot = '<div class="scorefoot">' +
    '<span class="side ally">Your team ' +
    resultChip(footAlly) +
    '<span class="lv">Level ' +
    fmtShort(footAlly && (footAlly.stats || {}).team_level) +
    ' · ' + teamKills(allyPlayers) + ' kills</span></span>' +
    '<span class="vs">VS</span>' +
    '<span class="side enemy">Enemy team ' +
    resultChip(footEnemy) +
    '<span class="lv">Level ' +
    fmtShort(footEnemy && (footEnemy.stats || {}).team_level) +
    ' · ' + teamKills(enemyPlayers) + ' kills</span></span></div>';
  teamsHost.innerHTML = '<div class="scorewrap"><table class="score">' +
    '<thead>' + header + '</thead><tbody>' + rows + '</tbody></table>' +
    '</div>' + foot;
  document.getElementById('xphost').innerHTML =
    xpTableHtml(footAlly, footEnemy);
  var colors = {};
  players.forEach(function (p) { colors[p.name] = p.color; });
  fitScoreTable();
  chatHost.innerHTML = (state.messages || []).map(function (msg) {
    return '<div class="msg"><span class="t">[' + esc(msg.t) + ']</span> ' +
      '<span class="s" style="color:' + esc(colors[msg.sender] ||
      '#e4e8f0') + '">' + esc(msg.sender) + ':</span> ' + esc(msg.text) +
      '</div>';
  }).join('') || '<div class="empty">No chat.</div>';
  if (mid !== lastMatchKey) {
    lastMatchKey = mid;
    var mainEl = document.querySelector('main');
    mainEl.classList.remove('fadein');
    void mainEl.offsetWidth;
    mainEl.classList.add('fadein');
  }
  drawVignette();
}
document.getElementById('vignette').addEventListener('click',
  function (e) { if (e.target === this) closeVignette(); });
window.addEventListener('resize', fitScoreTable);
var pollFails = 0;
function poll() {
  fetch('/api/state').then(function (r) { return r.json(); })
    .then(function (s) { pollFails = 0; render(s); })
    .catch(function () {
      // If the server backing this window is gone, reload so an orphaned
      // window reconnects to whichever instance owns the port.
      if (++pollFails >= 4) { pollFails = 0; location.reload(); }
    })
    .then(function () { pollTimer = setTimeout(poll, 3000); });
}
poll();
</script>
</body>
</html>
"""


class Watcher:
    """Tracks the newest replay and keeps a JSON state for the web page."""

    def __init__(self, folder, poll_seconds=1.0):
        self.folder = folder
        self.poll_seconds = poll_seconds
        self.lock = threading.Lock()
        self.state = {'status': 'watching %s' % folder, 'phase': 'starting',
                      'server_id': '%f' % time.time(),
                      'match': None, 'messages': [],
                      'mode': 'last', 'pinned_name': None}
        # 'last' follows the newest replay; 'open' shows a pinned file and
        # leaves the newest alone until Last is clicked again.
        self.mode = 'last'
        self.pinned = None
        self.last_sig = None
        self.pending_sig = None
        # Set when the mode changes so the loop parses at once instead of
        # waiting out the poll interval.
        self.wake = threading.Event()
        self.match_cache = {}
        self.stop = threading.Event()

    @staticmethod
    def _load_json(path, fallback):
        if os.path.exists(path):
            try:
                with open(path, encoding='utf-8') as handle:
                    data = json.load(handle)
                if isinstance(data, type(fallback)):
                    return data
            except (ValueError, OSError):
                pass
        return fallback

    def _save_json(self, path, data):
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)

    def refresh_tags(self, path, players):
        """BattleTags per replay, cached and read through the .NET helper."""
        entry = self._load_json(TAG_CACHE_PATH, {}).get(path)
        if entry is None:
            try:
                from hots import read_battletags
                entry = read_battletags(path)
            except Exception:
                entry = {}
            cache = self._load_json(TAG_CACHE_PATH, {})
            cache[path] = entry
            self._save_json(TAG_CACHE_PATH, cache)
        by_name = {row.get('name'): row for row in entry}
        for player in players:
            row = by_name.get(player['name'])
            player['tag'] = row.get('battle_tag') if row else None
            player['owner'] = bool(row.get('owner')) if row else False

    def attach_stats(self, path, players):
        """Final scoreboard numbers and talent choices per player."""
        try:
            rows = read_match_stats(path)
        except Exception:
            rows = []
        by_user = {row.get('user_id'): row for row in rows}
        by_slot = {row.get('slot_id'): row for row in rows}
        for player in players:
            row = by_user.get(player.get('user_id'))
            if row is None:
                row = by_slot.get(player.get('slot_id'))
            if row is not None:
                levels = row.get('talent_levels') or []
                row['talents'] = [
                    {'level': levels[i] if i < len(levels) else None,
                     'name': _humanize_talent(t, player.get('hero')),
                     'icon': talent_icon(t),
                     'description': talent_desc(t)}
                    for i, t in enumerate(row.get('talent_ids') or [])
                ]
            player['stats'] = row
            player['portrait'] = bool(row)

    def _set_status(self, message):
        with self.lock:
            self.state['status'] = message

    @staticmethod
    def _load_match_cache():
        try:
            with open(MATCH_CACHE_PATH, encoding='utf-8') as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    @staticmethod
    def _save_match_cache(data):
        try:
            with open(MATCH_CACHE_PATH, 'w', encoding='utf-8') as handle:
                json.dump(data, handle)
        except OSError:
            pass

    def set_mode(self, mode, path=None):
        """Follow the newest replay again, or pin one specific file."""
        with self.lock:
            self.mode = mode
            if mode == 'last':
                self.pinned = None
            elif path is not None:
                self.pinned = path
            self.state['mode'] = mode
            self.state['pinned_name'] = (os.path.basename(self.pinned)
                                         if self.pinned else None)
            if mode == 'open' and self.pinned:
                # Show the loading indicator the moment the pin lands; the
                # decode starts on the next wake and clears it. The page
                # re-polls as soon as the switch call returns, so the
                # indicator cannot miss the window before the decode.
                self.state['status'] = 'parsing %s' % self.state['pinned_name']
                self.state['phase'] = 'loading'
            # Force the next poll to parse whatever the new mode points at,
            # even when the signature matches what is already on screen.
            self.last_sig = None
            self.pending_sig = None
            self.wake.set()

    def parse_newest(self):
        if self.mode == 'last':
            newest = find_newest_replay(self.folder)
            if newest is None:
                with self.lock:
                    self.state['status'] = 'waiting for replays in %s' % self.folder
                    self.state['phase'] = 'empty'
                    self.state['match'] = None
                    self.state['messages'] = []
                return
            path, mtime, size = newest
        else:
            # Open mode: the newest replay is ignored until Last is clicked.
            if self.pinned is None:
                return
            try:
                st = os.stat(self.pinned)
            except OSError:
                with self.lock:
                    self.state['phase'] = 'ready'
                return
            path, mtime, size = self.pinned, st.st_mtime, st.st_size
        sig = (path, mtime, size)
        if sig == self.last_sig:
            return
        # Parse on this poll once the file has been stable briefly. The old
        # two-poll debounce could leave the dashboard stuck at "waiting".
        # A file that stopped changing a while ago, such as a pinned replay
        # picked from the dialog, does not need the wait.
        if time.time() - mtime < 1.0:
            time.sleep(0.4)
        try:
            st2 = os.stat(path)
        except OSError:
            return
        if '%d:%d' % (st2.st_mtime, st2.st_size) != '%d:%d' % (mtime, size):
            with self.lock:
                self.state['status'] = 'file changed, waiting to parse'
                self.state['phase'] = 'loading'
            return
        self.pending_sig = None
        key = '%s|%d:%d' % (path, mtime, size)
        disk = self._load_match_cache()
        cached = self.match_cache.get(sig)
        if cached is None and key in disk:
            # Reuse the decoded match from a previous run; the replay file
            # is immutable once written.
            cached = (disk[key][0], disk[key][1])
        if cached is None:
            # Show the loading dimmer and the ghost emoji for the whole
            # decode, in Last and Open modes alike; a pinned replay is
            # already complete, so the file-changed branch never runs.
            with self.lock:
                self.state['status'] = 'parsing %s' % os.path.basename(path)
                self.state['phase'] = 'loading'
            metadata, messages = load_replay(path)
            self._set_status('reading battle tags')
            self.refresh_tags(path, metadata['players'])
            self._set_status('building the scoreboard')
            self.attach_stats(path, metadata['players'])
            cached = (metadata, messages)
            disk[key] = [metadata, messages]
            self._save_match_cache(disk)
            if len(self.match_cache) > 4:
                self.match_cache.clear()
            self.match_cache[sig] = cached
        metadata, messages = cached
        colored = []
        color_by_name = {p['name']: p['color'] for p in metadata['players']}
        for message in messages:
            colored.append({
                't': format_elapsed(message['elapsed_seconds']),
                'sender': message.get('sender_name') or 'user?',
                'text': message['text'],
            })
        with self.lock:
            self.state['status'] = '%d messages' % len(messages)
            self.state['phase'] = 'ready'
            self.state['match'] = metadata
            self.state['messages'] = colored
        self.last_sig = sig

    def run(self):
        while not self.stop.is_set():
            try:
                self.parse_newest()
            except Exception as error:
                tb = traceback.format_exc()
                with self.lock:
                    self.state['status'] = 'parse failed: %s' % error
                    self.state['phase'] = 'error'
                try:
                    with open(os.path.join(user_data_dir(),
                                           'watch_errors.log'),
                              'a', encoding='utf-8') as handle:
                        handle.write(tb + '\n')
                except OSError:
                    pass
            self.wake.wait(self.poll_seconds)
            self.wake.clear()


class Handler(BaseHTTPRequestHandler):
    watcher = None

    def log_message(self, *args):
        pass

    def _send(self, body, content_type):
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        target = urlparse(self.path).path
        if target == '/api/state':
            with self.watcher.lock:
                body = json.dumps(self.watcher.state).encode('utf-8')
            self._send(body, 'application/json')
        elif target == '/api/mode':
            # Same switch the header buttons make through the js api; the
            # automated test drives it from a plain browser page.
            query = parse_qs(urlparse(self.path).query)
            mode = (query.get('mode') or ['last'])[0]
            path = (query.get('path') or [None])[0]
            dialog = (query.get('dialog') or ['0'])[0] == '1'
            apply_replay_mode(self.watcher, mode, path=path, dialog=dialog)
            self._send(b'ok', 'text/plain')
        elif target.startswith('/fonts/'):
            name = os.path.basename(target)
            path = os.path.join(FONTS_DIR, name)
            if os.path.exists(path):
                with open(path, 'rb') as handle:
                    body = handle.read()
                ctype = ('font/otf' if name.endswith('.otf')
                         else 'font/ttf')
                self.send_response(200)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()
        elif target.startswith('/emoji/'):
            name = os.path.basename(target)
            path = os.path.join(EMOJI_DIR, name)
            if os.path.exists(path):
                with open(path, 'rb') as handle:
                    body = handle.read()
                self.send_response(200)
                self.send_header('Content-Type', 'image/apng')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()
        elif target.startswith('/talenticon/'):
            name = os.path.basename(target)
            path = os.path.join(TALENT_ICON_DIR, name)
            if not os.path.exists(path):
                try:
                    req = urllib.request.Request(
                        TALENT_ICON_URL + urllib.request.quote(name),
                        headers={'User-Agent': 'HotsSpy'})
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        data = resp.read()
                    os.makedirs(TALENT_ICON_DIR, exist_ok=True)
                    with open(path, 'wb') as handle:
                        handle.write(data)
                except Exception:
                    self.send_response(404)
                    self.end_headers()
                    return
            with open(path, 'rb') as handle:
                body = handle.read()
            self.send_response(200)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif target.startswith('/portrait/hero/'):
            name = target[len('/portrait/hero/'):-4]
            body = heroassets.load(name)
            if body:
                self._send(body, 'image/png')
            else:
                self.send_response(404)
                self.end_headers()
        elif target == '/appicon.png':
            path = bundle_path('assets', 'app_icon.png')
            if os.path.exists(path):
                with open(path, 'rb') as handle:
                    body = handle.read()
                self._send(body, 'image/png')
            else:
                self.send_response(404)
                self.end_headers()
        elif target in ('/', '/index.html'):
            body = PAGE.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


PORT_FILE = os.path.join(user_data_dir(), 'dashboard_port.txt')


def bind_server(port):
    """Listen on port, or the next free one; the default is kept clear of
    other local services (ComfyUI, the TTS server, a FastAPI app)."""
    for candidate in range(port, port + 10):
        try:
            server = ThreadingHTTPServer(('127.0.0.1', candidate), Handler)
        except OSError:
            continue
        with open(PORT_FILE, 'w', encoding='utf-8') as handle:
            handle.write(str(candidate))
        return server, candidate
    raise OSError('no free port in %d..%d' % (port, port + 9))


LOCK_FILE = os.path.join(user_data_dir(), 'instance.lock')
MATCH_CACHE_PATH = os.path.join(user_data_dir(), 'match_cache.json')


def _process_command_line(pid):
    """Command line of a process, or None when it cannot be read.

    Same CIM query as dev/launch_windowed.ps1; wmic is gone from recent
    Windows builds.
    """
    try:
        result = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-Command',
             "(Get-CimInstance Win32_Process -Filter 'ProcessId=%d').CommandLine"
             % pid],
            capture_output=True, timeout=10, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    text = result.stdout.decode('utf-8', 'replace').strip()
    return text or None


def _looks_like_stormpeek(command):
    lowered = command.lower()
    return 'hots.py' in lowered or 'stormpeek' in lowered


WINDOW_TITLE = 'StormPeek'


def _stormpeek_windows(pid):
    """Handles of the visible StormPeek windows owned by pid."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND,
                                   wintypes.LPARAM)
    found = []

    def callback(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value != pid:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value == WINDOW_TITLE:
            found.append(int(hwnd))
        return True

    user32.EnumWindows(proc_type(callback), 0)
    return found


def _set_foreground(hwnd):
    """SetForegroundWindow with the standard workaround for the
    foreground lock, which can refuse a raise from a process that did
    not receive the last input."""
    import ctypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    if user32.SetForegroundWindow(hwnd):
        return
    foreground = user32.GetForegroundWindow()
    if not foreground:
        return
    fg_thread = user32.GetWindowThreadProcessId(foreground, None)
    my_thread = kernel32.GetCurrentThreadId()
    if not fg_thread or not my_thread:
        return
    user32.AttachThreadInput(my_thread, fg_thread, True)
    try:
        user32.SetForegroundWindow(hwnd)
    finally:
        user32.AttachThreadInput(my_thread, fg_thread, False)


def _previous_stormpeek():
    """Return (pid, command) when the locked pid is an earlier StormPeek.

    The lock stores a pid, but pids get recycled, so the command line is
    checked before the pid is acted on. None when there is no lock, the pid
    is this process, the pid is gone, or the command line is not ours. The
    lock is per installation, so a dev copy and the release build only ever
    see their own earlier instance.
    """
    try:
        if not os.path.exists(LOCK_FILE):
            return None
        with open(LOCK_FILE, encoding='utf-8') as handle:
            data = json.load(handle)
        pid = int(data.get('pid') or 0)
        if not pid or pid == os.getpid():
            return None
        command = _process_command_line(pid)
        if not command or not _looks_like_stormpeek(command):
            return None
        return pid, command
    except Exception:
        return None


def _raise_window(hwnd):
    """Restore a minimized window and raise it to the foreground."""
    import ctypes
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        # SW_RESTORE undoes a minimize before the raise.
        user32.ShowWindow(hwnd, 9)
    _set_foreground(hwnd)


def _kill_previous(pid):
    subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)],
                   capture_output=True, creationflags=NO_WINDOW)


def _raise_previous():
    """Raise the window of a live earlier instance. True when raised.

    A live process with no StormPeek window, such as a crashed window with
    a surviving server, is not raised; _handle_previous replaces it.
    """
    try:
        prev = _previous_stormpeek()
        if not prev:
            return False
        windows = _stormpeek_windows(prev[0])
        if not windows:
            return False
        _raise_window(windows[0])
        return True
    except Exception:
        return False


def _terminate_previous():
    """Replace an earlier instance so a stale window can never linger.

    When the command line cannot be read nothing is killed: a duplicate
    window is recoverable, an unrelated process is not.
    """
    try:
        prev = _previous_stormpeek()
        if prev:
            _kill_previous(prev[0])
    except Exception:
        pass


def _handle_previous():
    """Deal with an earlier instance of this installation.

    This is the launch path. It reads the lock and queries the pid's
    command line once, then raises the earlier instance when it has a
    window (True, so the caller exits without starting a second one) or
    replaces it when the window is gone (False, so the caller starts a new
    instance).
    """
    try:
        prev = _previous_stormpeek()
        if not prev:
            return False
        pid = prev[0]
        windows = _stormpeek_windows(pid)
        if windows:
            _raise_window(windows[0])
            return True
        _kill_previous(pid)
        return False
    except Exception:
        return False


def _write_lock(port):
    try:
        with open(LOCK_FILE, 'w', encoding='utf-8') as handle:
            json.dump({'pid': os.getpid(), 'port': port}, handle)
    except OSError:
        pass


def apply_replay_mode(watcher, mode, path=None, dialog=False):
    """Switch the watcher mode, optionally through the file dialog.

    dialog=True opens the native picker and pins whatever it returns; a
    cancelled picker leaves the watcher in open mode on its frozen view.
    """
    watcher.set_mode(mode, path=path)
    if mode == 'open' and dialog and path is None:
        chosen = _pick_replay_file(watcher)
        if chosen:
            watcher.set_mode('open', path=chosen)


def _pick_replay_file(watcher):
    """Native file dialog rooted where the replays live.

    Opens at the folder holding the newest replay, because the watched
    folder is the whole documents tree and replays sit several levels
    below it. Returns the picked path, or None when cancelled.
    """
    import tkinter as tk
    from tkinter import filedialog
    newest = None
    try:
        newest = find_newest_replay(watcher.folder)
    except Exception:
        newest = None
    start = os.path.dirname(newest[0]) if newest else watcher.folder
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        path = filedialog.askopenfilename(
            parent=root, title='Open a replay', initialdir=start,
            filetypes=[('Heroes of the Storm replay', '*.StormReplay'),
                       ('All files', '*.*')])
    finally:
        root.destroy()
    return path or None


class WindowAPI:
    """Window controls exposed to the page for a frameless window."""
    def __init__(self):
        # Underscored on purpose: webview.util reflects over the js_api and
        # recurses into public non-callable attributes. A public window
        # attribute made it poke the winforms form from a background thread,
        # deadlocking against the UI thread. An underscored name is skipped.
        self._window = None
        self._watcher = None

    def set_replay_mode(self, mode):
        if self._watcher:
            apply_replay_mode(self._watcher, mode)

    def open_replay(self):
        """Stop following the newest replay and ask for a specific file.

        Cancelling leaves the view frozen on whatever was on screen; the
        watch loop for the newest replay stays off until Last is clicked.
        """
        if self._watcher:
            apply_replay_mode(self._watcher, 'open', dialog=True)

    def minimize(self):
        if self._window:
            self._window.minimize()

    def close(self):
        if self._window:
            self._window.destroy()

    def start_drag(self):
        if self._window:
            try:
                self._window.start_dragging()
            except Exception:
                pass


def run(folder, port=8899):
    # HOTS_PORT lets a second instance, such as an automated test, run
    # beside a live one without fighting over the default port.
    port = int(os.environ.get('HOTS_PORT', port))
    if _handle_previous():
        return 0
    watcher = Watcher(folder)
    Handler.watcher = watcher
    threading.Thread(target=watcher.run, daemon=True).start()
    server, port = bind_server(port)
    _write_lock(port)
    url = 'http://127.0.0.1:%d/' % port
    try:
        print('StormPeek dashboard at ' + url)
    except Exception:
        # pythonw may hand out a dead stdout; the window is the output.
        pass
    threading.Thread(target=server.serve_forever, daemon=True).start()
    import webview
    api = WindowAPI()
    api._watcher = watcher
    win = webview.create_window(WINDOW_TITLE, url, width=1280, height=720,
                                resizable=False,
                                frameless=os.environ.get('HOTS_FRAMELESS',
                                                         '1') != '0',
                                js_api=api)
    api._window = win
    # The server and watcher are threads of this (window) process and the tag
    # helper is a short-lived child, so tearing down on window close cleans
    # up everything; the finally guarantees it even on an error path.
    # The icon is passed to start() so the winforms backend applies it on the
    # UI thread during window construction; setting native.Icon from a
    # background thread instead raced form creation and deadlocked.
    try:
        webview.start(debug=bool(os.environ.get('HOTS_WEBVIEW_DEBUG')),
                      icon=bundle_path('assets', 'app_icon.ico'))
    finally:
        watcher.stop.set()
        server.shutdown()
        server.server_close()
    return 0