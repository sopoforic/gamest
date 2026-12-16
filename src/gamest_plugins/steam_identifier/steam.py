"""Read information about installed games from Steam's local files."""

import os
import platform
import re
from dataclasses import dataclass

if platform.system() == 'Windows':
    import winreg

LINUX_ROOTS = [
    '~/.steam/steam',
    '~/.steam/root',
    '~/.local/share/Steam',
    '~/.var/app/com.valvesoftware.Steam/.local/share/Steam',
    '~/snap/steam/common/.local/share/Steam',
]

_vdf_token = re.compile(r'"((?:\\.|[^"\\])*)"|([{}])|//[^\n]*', re.DOTALL)


@dataclass(frozen=True)
class Manifest:
    appid: int
    name: str
    installdir: str


def parse_vdf(text):
    """Parse text VDF into nested dicts, with lowercased keys."""
    root = {}
    stack = [root]
    key = None
    for m in _vdf_token.finditer(text):
        string, brace = m.groups()
        if brace == '{':
            if key is None:
                raise ValueError("Unexpected '{' in VDF.")
            child = {}
            stack[-1][key] = child
            stack.append(child)
            key = None
        elif brace == '}':
            if len(stack) == 1:
                raise ValueError("Unexpected '}' in VDF.")
            stack.pop()
            key = None
        elif string is not None:
            string = re.sub(r'\\(.)', r'\1', string)
            if key is None:
                key = string.lower()
            else:
                stack[-1][key] = string
                key = None
    if len(stack) != 1:
        raise ValueError("Unexpected end of VDF.")
    return root


def _load_vdf(path):
    with open(path, encoding='utf-8', errors='replace') as f:
        return parse_vdf(f.read())


def load_manifest(path):
    """Return the Manifest at path, or None if it's missing or malformed."""
    try:
        state = _load_vdf(path)['appstate']
        return Manifest(int(state['appid']), state['name'], state['installdir'])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def steamapps_dirs(roots=None):
    """Return the steamapps folder of every Steam library (Linux only)."""
    dirs = {}
    for root in (LINUX_ROOTS if roots is None else roots):
        steamapps = os.path.join(os.path.expanduser(root), 'steamapps')
        if not os.path.isdir(steamapps):
            continue
        dirs[os.path.realpath(steamapps)] = None
        try:
            folders = _load_vdf(os.path.join(steamapps, 'libraryfolders.vdf'))['libraryfolders']
            for folder in folders.values():
                # Older versions of Steam give the path directly.
                path = folder.get('path') if isinstance(folder, dict) else folder
                if path and os.path.isdir(os.path.join(path, 'steamapps')):
                    dirs[os.path.realpath(os.path.join(path, 'steamapps'))] = None
        except (OSError, ValueError, KeyError, AttributeError):
            continue
    return list(dirs)


def find_manifest(appid):
    """Return the Manifest for appid, or None (Linux only)."""
    for steamapps in steamapps_dirs():
        if manifest := load_manifest(os.path.join(steamapps, f'appmanifest_{appid}.acf')):
            return manifest
    return None


def manifests_in(steamapps):
    """Return every Manifest in a steamapps folder."""
    try:
        names = os.listdir(steamapps)
    except OSError:
        return []
    manifests = (
        load_manifest(os.path.join(steamapps, name)) for name in names if re.fullmatch(r'appmanifest_\d+\.acf', name)
    )
    return [m for m in manifests if m]


def running_appid():
    """Return the appid Steam says is running, or None (Windows only)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
            return winreg.QueryValueEx(key, 'RunningAppID')[0] or None
    except OSError:
        return None
