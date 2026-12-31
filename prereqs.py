"""Runtime detection and optional setup for StormPeek on Windows."""

import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
WEBVIEW2_DOWNLOAD_PAGE = 'https://developer.microsoft.com/en-us/microsoft-edge/webview2/'
WEBVIEW2_INSTALLER_X64 = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703'
DOTNET_DOWNLOAD_PAGE = 'https://dotnet.microsoft.com/en-us/download/dotnet/10.0'
DOTNET_RUNTIME_NAMES = ('Microsoft.NETCore.App', 'Microsoft.WindowsDesktop.App')
WEBVIEW2_CLIENT_KEY = r'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'


@dataclass
class Runtime:
    key: str
    name: str
    installed: bool
    version: str | None
    download_url: str
    installer_url: str | None = None
    install_args: tuple = ()


def _is_windows():
    return os.name == 'nt'


def _is_x64():
    return sys.maxsize > 2 ** 32 or platform.machine().lower() in ('amd64', 'x86_64')


def _arch():
    if _is_x64():
        return 'x64'
    if platform.machine().lower() in ('x86', 'i386', 'i686'):
        return 'x86'
    return None


def _version_key(version):
    return tuple(int(part) for part in re.findall(r'\d+', version or '')) or (0,)


def _newest(versions):
    return max(versions, key=_version_key) if versions else None


def _program_files_roots():
    roots = []
    for name in ('ProgramFiles', 'ProgramFiles(x86)'):
        value = os.environ.get(name)
        if value:
            roots.append(value)
    local = os.environ.get('LOCALAPPDATA')
    if local:
        roots.append(local)
    return roots


def _dotnet_roots():
    roots = _program_files_roots()
    for name in ('DOTNET_ROOT', 'DOTNET_ROOT_X64'):
        value = os.environ.get(name)
        if value:
            roots.append(value)
    local = os.environ.get('LOCALAPPDATA')
    if local:
        roots.append(os.path.join(local, 'Microsoft', 'dotnet'))
    user = os.environ.get('USERPROFILE')
    if user:
        roots.append(os.path.join(user, '.dotnet'))
    return roots


def _registry_webview2_versions():
    if not _is_windows():
        return set()
    import winreg
    versions = set()
    locations = []
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for prefix in ('SOFTWARE\\', 'SOFTWARE\\WOW6432Node\\'):
            locations.append((root, prefix + WEBVIEW2_CLIENT_KEY))
    for root, path in locations:
        try:
            with winreg.OpenKey(root, path) as key:
                value, _ = winreg.QueryValueEx(key, 'pv')
                if value:
                    versions.add(str(value))
        except Exception:
            pass
    return versions


def _webview2_version():
    versions = _registry_webview2_versions()
    for root in _program_files_roots():
        application = os.path.join(root, 'Microsoft', 'EdgeWebView', 'Application')
        try:
            names = os.listdir(application)
        except OSError:
            continue
        for name in names:
            executable = os.path.join(application, name, 'msedgewebview2.exe')
            if os.path.isfile(executable):
                versions.add(name)
    return _newest(versions)


def _registry_dotnet_versions(runtime_name):
    if not _is_windows():
        return set()
    import winreg
    versions = set()
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for arch in ('x64', 'x86'):
            for prefix in ('SOFTWARE\\', 'SOFTWARE\\WOW6432Node\\'):
                path = (prefix + 'dotnet\\Setup\\InstalledVersions\\' + arch +
                        '\\shared\\' + runtime_name)
                try:
                    with winreg.OpenKey(root, path) as key:
                        count = winreg.QueryInfoKey(key)[0]
                        for index in range(count):
                            name = winreg.EnumValue(key, index)[0]
                            if name.startswith('10.'):
                                versions.add(name)
                except Exception:
                    pass
    return versions


def _dotnet_versions():
    components = {name: set() for name in DOTNET_RUNTIME_NAMES}
    try:
        result = subprocess.run(
            ['dotnet', '--list-runtimes'], capture_output=True,
            encoding='utf-8', errors='replace', timeout=10,
            creationflags=NO_WINDOW)
        for line in result.stdout.splitlines():
            parts = line.strip().split()
            if (len(parts) >= 2 and parts[0] in components and
                    parts[1].startswith('10.')):
                components[parts[0]].add(parts[1])
    except (OSError, subprocess.SubprocessError):
        pass

    for root in _dotnet_roots():
        for name in components:
            shared = os.path.join(root, 'shared', name)
            try:
                versions = os.listdir(shared)
            except OSError:
                continue
            for version in versions:
                if version.startswith('10.') and os.path.isdir(
                        os.path.join(shared, version)):
                    components[name].add(version)
    for name in components:
        components[name].update(_registry_dotnet_versions(name))

    installed = all(components[name] for name in components)
    if not installed:
        return False, None
    common = set.intersection(*(components[name] for name in components))
    return True, _newest(common or set.union(*components.values()))


def _webview2_status():
    version = _webview2_version()
    installer = WEBVIEW2_INSTALLER_X64 if _arch() == 'x64' else None
    return Runtime('webview2', 'Edge WebView2 Runtime', version is not None,
                   version, WEBVIEW2_DOWNLOAD_PAGE, installer,
                   ('/silent', '/install'))


def _dotnet_status():
    installed, version = _dotnet_versions()
    return Runtime('dotnet', '.NET 10 Desktop Runtime', installed, version,
                   DOTNET_DOWNLOAD_PAGE, install_args=(
                       '/install', '/quiet', '/norestart'))


def missing_runtimes():
    return [runtime for runtime in (_webview2_status(), _dotnet_status())
            if not runtime.installed]


def _fetch_text(url):
    request = urllib.request.Request(
        url, headers={'User-Agent': 'StormPeek-runtime-setup'})
    with urllib.request.urlopen(request, timeout=45) as response:
        return response.read().decode('utf-8', 'replace')


def _resolve_dotnet_installer(arch):
    page = _fetch_text(DOTNET_DOWNLOAD_PAGE)
    link_pattern = re.compile(
        r'(?:https://dotnet\.microsoft\.com)?/en-us/download/dotnet/thank-you/'
        r'runtime-desktop-(10\.0\.\d+)-windows-' + re.escape(arch) +
        r'-installer')
    versions = link_pattern.findall(page)
    if not versions:
        raise RuntimeError('Could not find the .NET 10 Desktop Runtime download.')
    version = _newest(versions)
    thank_you = ('https://dotnet.microsoft.com/en-us/download/dotnet/thank-you/'
                 'runtime-desktop-' + version + '-windows-' + arch + '-installer')
    detail = _fetch_text(thank_you)
    direct_pattern = re.compile(
        r'https://builds\.dotnet\.microsoft\.com/dotnet/WindowsDesktop/' +
        re.escape(version) + r'/windowsdesktop-runtime-' + re.escape(version) +
        r'-win-' + re.escape(arch) + r'\.exe')
    match = direct_pattern.search(detail)
    if not match:
        match = re.search(
            r'https://builds\.dotnet\.microsoft\.com/dotnet/WindowsDesktop/'
            r'[^\"\'<> ]+\.exe', detail)
    if not match:
        raise RuntimeError('Could not resolve the .NET installer download.')
    return match.group(0)


def _download_installer(runtime, data_dir):
    url = runtime.installer_url
    if runtime.key == 'dotnet':
        arch = _arch()
        if not arch:
            raise RuntimeError('Automatic .NET installation is unavailable on this '
                               'processor. Use Download instead.')
        url = _resolve_dotnet_installer(arch)
    if not url:
        raise RuntimeError('Automatic installation is unavailable for this runtime. '
                           'Use Download instead.')
    directory = os.path.join(data_dir or tempfile.gettempdir(), 'installers')
    os.makedirs(directory, exist_ok=True)
    filename = os.path.basename(urllib.parse.urlparse(url).path) or (
        runtime.key + '.exe')
    target = os.path.join(directory, filename)
    request = urllib.request.Request(
        url, headers={'User-Agent': 'StormPeek-runtime-setup'})
    with urllib.request.urlopen(request, timeout=180) as response, \
            open(target, 'wb') as handle:
        shutil.copyfileobj(response, handle)
    if os.path.getsize(target) < 1024:
        raise RuntimeError('The downloaded installer is empty or incomplete.')
    with open(target, 'rb') as handle:
        if handle.read(2) != b'MZ':
            raise RuntimeError('The download did not contain a Windows installer.')
    return target


def _result_text(result):
    text = '\n'.join(part for part in (result.stdout, result.stderr) if part)
    return text.strip()[-1200:] or 'The installer returned an error.'


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def _run_elevated(path, args):
    arguments = ','.join(_ps_quote(arg) for arg in args)
    command = ('$p = Start-Process -FilePath ' + _ps_quote(path) +
               ' -ArgumentList @(' + arguments + ')'
               ' -Verb RunAs -Wait -PassThru; exit $p.ExitCode')
    return subprocess.run(
        ['powershell', '-NoProfile', '-NonInteractive', '-Command', command],
        capture_output=True, encoding='utf-8', errors='replace', timeout=900,
        creationflags=NO_WINDOW)


def _run_installer(path, args):
    try:
        result = subprocess.run(
            [path] + list(args), capture_output=True, encoding='utf-8',
            errors='replace', timeout=900, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    if result.returncode in (0, 3010):
        return True, 'Installed successfully.'
    if result.returncode in (5, 740, 1603):
        try:
            elevated = _run_elevated(path, args)
        except (OSError, subprocess.SubprocessError) as error:
            return False, str(error)
        if elevated.returncode in (0, 3010):
            return True, 'Installed successfully.'
        return False, _result_text(elevated)
    return False, _result_text(result)


def _install_runtime(runtime, data_dir):
    try:
        installer = _download_installer(runtime, data_dir)
        return _run_installer(installer, runtime.install_args)
    except Exception as error:
        return False, str(error)


def _open_download(runtime):
    try:
        webbrowser.open(runtime.download_url)
    except Exception:
        pass


def _console_choice(missing):
    for index, runtime in enumerate(missing, 1):
        print('%d. %s' % (index, runtime.name))
    try:
        choice = input('Enter a runtime number, [d] for download links, or [q] to quit: '
                       ).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return 'quit', None
    if choice in ('q', ''):
        return 'quit', None
    if choice == 'd':
        return 'download', None
    try:
        runtime = missing[int(choice) - 1]
    except (ValueError, IndexError):
        return 'quit', None
    try:
        action = input('Install [i] or download [d]? ').strip().lower()
    except (EOFError, KeyboardInterrupt):
        return 'quit', None
    if action == 'i':
        return 'install', runtime
    if action == 'd':
        return 'download', runtime
    return 'quit', None


def _windowed_choice(missing):
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    result = {'action': 'quit', 'runtime': None}
    dialog = tk.Toplevel(root)
    dialog.title('StormPeek runtime setup')
    dialog.resizable(False, False)
    frame = tk.Frame(dialog, padx=20, pady=20)
    frame.pack()
    tk.Label(frame, text='StormPeek needs these runtime components:').pack(
        anchor='w')

    def choose(action, runtime):
        result['action'] = action
        result['runtime'] = runtime
        dialog.destroy()

    for runtime in missing:
        row = tk.Frame(frame)
        row.pack(fill='x', pady=8)
        detail = runtime.name
        if runtime.version:
            detail += ' (detected version ' + runtime.version + ')'
        tk.Label(row, text=detail, anchor='w').pack(side='left')
        tk.Button(row, text='Install', width=10,
                  command=lambda r=runtime: choose('install', r)).pack(
                      side='left', padx=4)
        tk.Button(row, text='Download', width=10,
                  command=lambda r=runtime: choose('download', r)).pack(
                      side='left')
    tk.Button(frame, text='Quit', width=10,
              command=lambda: choose('quit', None)).pack(pady=(12, 0))
    dialog.protocol('WM_DELETE_WINDOW', lambda: choose('quit', None))
    dialog.update_idletasks()
    x = (dialog.winfo_screenwidth() - dialog.winfo_reqwidth()) // 2
    y = (dialog.winfo_screenheight() - dialog.winfo_reqheight()) // 2
    dialog.geometry('+%d+%d' % (x, y))
    dialog.focus_set()
    try:
        dialog.wait_window()
    finally:
        root.destroy()
    return result['action'], result['runtime']


def _show_choice(missing, windowed):
    if windowed:
        return _windowed_choice(missing)
    return _console_choice(missing)


def _show_message(message, windowed, error=False):
    if not windowed:
        print(message, file=sys.stderr if error else sys.stdout)
        return
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        if error:
            messagebox.showerror('StormPeek runtime setup', message, parent=root)
        else:
            messagebox.showinfo('StormPeek runtime setup', message, parent=root)
    finally:
        root.destroy()


def ensure_prerequisites(data_dir=None, windowed=False):
    """Return True to launch, or False when setup is complete or declined."""
    if not _is_windows():
        return True
    while True:
        try:
            missing = missing_runtimes()
        except Exception as error:
            _show_message('StormPeek could not check its runtime requirements:\n'
                          + str(error) + '\n\nYou can download the runtimes from:\n'
                          + WEBVIEW2_DOWNLOAD_PAGE + '\n' + DOTNET_DOWNLOAD_PAGE,
                          windowed, error=True)
            return False
        if not missing:
            return True
        action, runtime = _show_choice(missing, windowed)
        if action == 'quit':
            return False
        if action == 'download':
            targets = missing if runtime is None else [runtime]
            for target in targets:
                _open_download(target)
            links = '\n'.join(target.download_url for target in targets)
            _show_message('Download and install the selected runtime(s) from:\n'
                          + links + '\n\nThen rerun StormPeek.', windowed)
            return False
        if action != 'install' or runtime is None:
            return False
        success, detail = _install_runtime(runtime, data_dir)
        if not success:
            _show_message('Could not install ' + runtime.name + ':\n' + detail +
                          '\n\nChoose Download to get the installer yourself, or Quit.',
                          windowed, error=True)
            continue
        remaining = missing_runtimes()
        if any(item.key == runtime.key for item in remaining):
            _show_message('Installation finished. Please rerun StormPeek.',
                          windowed)
            return False
        if remaining:
            _show_message(runtime.name + ' was installed. Continue with the '
                          'remaining runtime setup.', windowed)
            continue
        _show_message('All required runtimes are installed. Please rerun StormPeek.',
                      windowed)
        return False
