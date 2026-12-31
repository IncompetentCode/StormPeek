"""Regression checks for runtime detection and optional setup."""

import io
import os
import sys
import tempfile
import types
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import hots
import prereqs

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


def make_runtime(key='webview2', installed=False):
    return prereqs.Runtime(
        key, key, installed, '1.0' if installed else None,
        'https://example.com/' + key,
        'https://example.com/' + key + '.exe', ('/quiet',))


def test_webview2_detection():
    with patch.object(prereqs, '_registry_webview2_versions',
                      return_value={'159.0.1'}), \
            patch.object(prereqs, '_program_files_roots', return_value=[]), \
            patch.object(prereqs, '_arch', return_value='x64'):
        status = prereqs._webview2_status()
    check('WebView2 registry detection',
          status.installed and status.version == '159.0.1' and
          status.installer_url == prereqs.WEBVIEW2_INSTALLER_X64)

    with tempfile.TemporaryDirectory() as root:
        application = os.path.join(root, 'Microsoft', 'EdgeWebView', 'Application')
        version_dir = os.path.join(application, '159.0.2')
        os.makedirs(version_dir)
        with open(os.path.join(version_dir, 'msedgewebview2.exe'), 'wb') as handle:
            handle.write(b'exe')
        with patch.object(prereqs, '_registry_webview2_versions',
                          return_value=set()), \
                patch.object(prereqs, '_program_files_roots', return_value=[root]), \
                patch.object(prereqs, '_arch', return_value='x64'):
            status = prereqs._webview2_status()
        check('WebView2 filesystem detection',
              status.installed and status.version == '159.0.2')


def test_dotnet_detection():
    output = types.SimpleNamespace(stdout=(
        'Microsoft.NETCore.App 10.0.16 [C:\\Program Files\\dotnet]\n'
        'Microsoft.WindowsDesktop.App 10.0.16 [C:\\Program Files\\dotnet]\n'
        'Microsoft.NETCore.App 8.0.0 [C:\\Program Files\\dotnet]\n'))
    with patch.object(prereqs.subprocess, 'run', return_value=output), \
            patch.object(prereqs, '_dotnet_roots', return_value=[]), \
            patch.object(prereqs, '_registry_dotnet_versions', return_value=set()):
        status = prereqs._dotnet_status()
    check('.NET CLI detection requires desktop and core runtimes',
          status.installed and status.version == '10.0.16')

    output.stdout = 'Microsoft.NETCore.App 10.0.16 [C:\\Program Files\\dotnet]\n'
    with patch.object(prereqs.subprocess, 'run', return_value=output), \
            patch.object(prereqs, '_dotnet_roots', return_value=[]), \
            patch.object(prereqs, '_registry_dotnet_versions', return_value=set()):
        status = prereqs._dotnet_status()
    check('.NET core without desktop runtime is incomplete',
          not status.installed)

    with tempfile.TemporaryDirectory() as root:
        for name in prereqs.DOTNET_RUNTIME_NAMES:
            os.makedirs(os.path.join(root, 'shared', name, '10.0.15'))
        with patch.object(prereqs.subprocess, 'run',
                          side_effect=FileNotFoundError()), \
                patch.object(prereqs, '_dotnet_roots', return_value=[root]), \
                patch.object(prereqs, '_registry_dotnet_versions',
                             return_value=set()):
            status = prereqs._dotnet_status()
        check('.NET filesystem detection', status.installed and
              status.version == '10.0.15')


def test_installer_resolution_and_download():
    main_page = (
        '<a href="/en-us/download/dotnet/thank-you/runtime-desktop-10.0.15-windows-x64-installer">x64</a>'
        '<a href="/en-us/download/dotnet/thank-you/runtime-desktop-10.0.16-windows-x64-installer">x64</a>')
    detail_page = (
        'https://builds.dotnet.microsoft.com/dotnet/WindowsDesktop/10.0.16/'
        'windowsdesktop-runtime-10.0.16-win-x64.exe')
    with patch.object(prereqs, '_fetch_text', side_effect=[main_page, detail_page]):
        url = prereqs._resolve_dotnet_installer('x64')
    check('.NET resolver selects latest official installer', url == detail_page)

    runtime = make_runtime()
    with tempfile.TemporaryDirectory() as data_dir, \
            patch.object(prereqs.urllib.request, 'urlopen',
                         return_value=io.BytesIO(b'MZ' + b'0' * 2048)):
        path = prereqs._download_installer(runtime, data_dir)
        with open(path, 'rb') as handle:
            prefix = handle.read(2)
        check('installer download validates MZ content', prefix == b'MZ' and
              os.path.getsize(path) > 1024)

    with tempfile.TemporaryDirectory() as data_dir, \
            patch.object(prereqs.urllib.request, 'urlopen',
                         return_value=io.BytesIO(b'<html>not an installer')):
        try:
            prereqs._download_installer(runtime, data_dir)
            check('invalid installer content is rejected', False)
        except RuntimeError:
            check('invalid installer content is rejected', True)


def test_installer_execution():
    result = types.SimpleNamespace(returncode=0, stdout='', stderr='')
    with patch.object(prereqs.subprocess, 'run', return_value=result):
        ok, _ = prereqs._run_installer('installer.exe', ('/quiet',))
    check('successful installer exit code', ok)

    result.returncode = 5
    elevated = types.SimpleNamespace(returncode=0, stdout='', stderr='')
    with patch.object(prereqs.subprocess, 'run', return_value=result), \
            patch.object(prereqs, '_run_elevated', return_value=elevated):
        ok, _ = prereqs._run_installer('installer.exe', ('/quiet',))
    check('access-denied installer retries elevated', ok)

    result.returncode = 1
    result.stderr = 'install failed'
    with patch.object(prereqs.subprocess, 'run', return_value=result):
        ok, detail = prereqs._run_installer('installer.exe', ('/quiet',))
    check('failed installer returns useful detail', not ok and 'install failed' in detail)


def test_ensure_flow():
    runtime = make_runtime()
    with patch.object(prereqs, '_is_windows', return_value=True), \
            patch.object(prereqs, 'missing_runtimes', return_value=[]):
        check('installed runtimes allow launch', prereqs.ensure_prerequisites())

    with patch.object(prereqs, '_is_windows', return_value=False), \
            patch.object(prereqs, 'missing_runtimes',
                         side_effect=AssertionError('should not detect')):
        check('non-Windows skips runtime setup', prereqs.ensure_prerequisites())

    with patch.object(prereqs, '_is_windows', return_value=True), \
            patch.object(prereqs, 'missing_runtimes', return_value=[runtime]), \
            patch.object(prereqs, '_show_choice', return_value=('quit', None)):
        check('setup quit stops launch', not prereqs.ensure_prerequisites())

    with patch.object(prereqs, '_is_windows', return_value=True), \
            patch.object(prereqs, 'missing_runtimes', return_value=[runtime]), \
            patch.object(prereqs, '_show_choice',
                         return_value=('download', runtime)), \
            patch.object(prereqs, '_open_download') as open_download, \
            patch.object(prereqs, '_show_message') as show_message:
        result = prereqs.ensure_prerequisites()
        check('download choice opens link and asks for rerun',
              not result and open_download.called and
              'rerun StormPeek' in show_message.call_args.args[0])

    with patch.object(prereqs, '_is_windows', return_value=True), \
            patch.object(prereqs, 'missing_runtimes', side_effect=[[runtime], []]), \
            patch.object(prereqs, '_show_choice',
                         return_value=('install', runtime)), \
            patch.object(prereqs, '_install_runtime', return_value=(True, '')), \
            patch.object(prereqs, '_show_message') as show_message:
        result = prereqs.ensure_prerequisites()
        check('successful install asks for rerun',
              not result and 'rerun StormPeek' in show_message.call_args.args[0])

    with patch.object(prereqs, '_is_windows', return_value=True), \
            patch.object(prereqs, 'missing_runtimes',
                         side_effect=[[runtime], [runtime]]), \
            patch.object(prereqs, '_show_choice',
                         side_effect=[('install', runtime), ('quit', None)]), \
            patch.object(prereqs, '_install_runtime',
                         return_value=(False, 'failed')), \
            patch.object(prereqs, '_show_message') as show_message:
        result = prereqs.ensure_prerequisites()
        check('failed install offers another choice',
              not result and show_message.call_args.kwargs.get('error') is True)


def test_startup_integration():
    with tempfile.TemporaryDirectory() as folder, \
            patch.object(hots, '_frozen', return_value=True), \
            patch.object(hots, 'default_watch_folder', return_value=folder), \
            patch.object(hots, '_has_replays', return_value=True), \
            patch.object(hots, 'user_data_dir', return_value=folder), \
            patch.object(hots, '_console_available', return_value=False), \
            patch.object(hots.prereqs, 'ensure_prerequisites',
                         return_value=False) as ensure:
        code = hots.main([])
    check('packaged startup stops when setup is declined',
          code == 0 and ensure.called and
          ensure.call_args.kwargs['windowed'] is True)

    calls = []
    fake_webui = types.SimpleNamespace(run=lambda folder: calls.append(folder) or 0)
    with tempfile.TemporaryDirectory() as folder, \
            patch.object(hots, '_frozen', return_value=True), \
            patch.object(hots, 'default_watch_folder', return_value=folder), \
            patch.object(hots, '_has_replays', return_value=True), \
            patch.object(hots, 'user_data_dir', return_value=folder), \
            patch.object(hots, '_console_available', return_value=True), \
            patch.object(hots.prereqs, 'ensure_prerequisites', return_value=True), \
            patch.dict(sys.modules, {'webui': fake_webui}):
        code = hots.main([])
    check('packaged startup continues after setup succeeds',
          code == 0 and calls == [folder])


def main():
    test_webview2_detection()
    test_dotnet_detection()
    test_installer_resolution_and_download()
    test_installer_execution()
    test_ensure_flow()
    test_startup_integration()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
