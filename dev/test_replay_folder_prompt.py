"""Regression checks for the missing-replay-folder startup prompt."""

import os
import sys
import tempfile
import types
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import hots

failures = []
total_checks = [0]


def check(name, ok, detail=''):
    total_checks[0] += 1
    line = ('PASS  ' if ok else 'FAIL  ') + name
    if detail:
        line += '   [' + detail + ']'
    print(line)
    if not ok:
        failures.append(name)


def invoke_main(default, has_replays, prompt_result, paths=None):
    calls = []
    prompt = patch.object(hots, '_prompt_for_replay_folder',
                          return_value=prompt_result)
    fake_webui = types.SimpleNamespace(
        run=lambda folder: calls.append(folder) or 0)
    with patch.object(hots, 'default_watch_folder', return_value=default), \
            patch.object(hots, '_has_replays', return_value=has_replays), \
            prompt as prompt_mock, \
            patch.dict(sys.modules, {'webui': fake_webui}):
        code = hots.main(paths or [])
    return code, calls, prompt_mock


def test_main_paths():
    code, calls, prompt = invoke_main(None, False, None)
    check('missing default folder and quit exits cleanly',
          code == 0 and not calls and prompt.called)

    code, calls, prompt = invoke_main(None, False, '/chosen')
    check('choosing a folder uses the selected path',
          code == 0 and calls == ['/chosen'] and prompt.called)

    code, calls, prompt = invoke_main('/default', False, '/chosen')
    check('empty default folder also prompts',
          code == 0 and calls == ['/chosen'] and prompt.called)

    code, calls, prompt = invoke_main('/default', True, None)
    check('default folder with replays skips the prompt',
          code == 0 and calls == ['/default'] and not prompt.called)

    with tempfile.TemporaryDirectory() as folder:
        code, calls, prompt = invoke_main(None, False, None, [folder])
        check('explicit empty folder bypasses the prompt',
              code == 0 and calls == [folder] and not prompt.called)


def test_replay_detection():
    with tempfile.TemporaryDirectory() as folder:
        check('empty folder has no replays', not hots._has_replays(folder))
        nested = os.path.join(folder, 'nested')
        os.makedirs(nested)
        replay = os.path.join(nested, 'match.STORMREPLAY')
        with open(replay, 'wb') as handle:
            handle.write(b'replay')
        check('nested replay detection is case-insensitive',
              hots._has_replays(folder))


def test_console_prompt():
    with patch.object(hots, '_console_available', return_value=True), \
            patch('builtins.input', side_effect=['n']):
        check('console quit returns no folder',
              hots._prompt_for_replay_folder() is None)
    with patch.object(hots, '_console_available', return_value=True), \
            patch('builtins.input', side_effect=['yes', '/chosen']):
        check('console folder choice returns the selected path',
              hots._prompt_for_replay_folder() == '/chosen')


def test_windowed_prompt():
    with patch.object(hots, '_console_available', return_value=False), \
            patch('tkinter.Tk') as root_type, \
            patch('tkinter.messagebox.askyesno', return_value=False):
        root = root_type.return_value
        check('windowed quit returns no folder',
              hots._prompt_for_replay_folder() is None)
        check('windowed quit destroys the dialog root', root.destroy.called)

    with patch.object(hots, '_console_available', return_value=False), \
            patch('tkinter.Tk'), \
            patch('tkinter.messagebox.askyesno', return_value=True), \
            patch('tkinter.filedialog.askdirectory', return_value='/chosen'):
        check('windowed folder choice returns the selected path',
              hots._prompt_for_replay_folder() == '/chosen')


def main():
    test_main_paths()
    test_replay_detection()
    test_console_prompt()
    test_windowed_prompt()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
