import getpass
import json
import os
import platform
import re
from dataclasses import dataclass
from typing import Any

import psutil
from sqlalchemy import select

from gamest import db
from gamest.plugins import DiscoveredGame, IdentifierPlugin

from . import steam

# Things Steam runs which aren't games.
IGNORED_APPIDS = {
    228980,  # Steamworks Common Redistributables
    250820,  # SteamVR
    431960,  # Wallpaper Engine
}
IGNORED_TITLES = re.compile(r'Proton (\d|Experimental|Hotfix|Next|EasyAntiCheat|BattlEye)|Steam Linux Runtime')

# Helpers which may outlive or precede the game itself.
HELPER_EXES = re.compile(r'UnityCrashHandler(32|64)?|CrashReportClient.*|crashpad_handler|CrashSender.*', re.IGNORECASE)

# Not os.path, since this must match regardless of separator.
INSTALLED_EXE = re.compile(r'(.*[\\/]steamapps)[\\/]common[\\/]([^\\/]+)[\\/].*?([^\\/]+)', re.IGNORECASE)


@dataclass
class RunningGame:
    appid: int
    process: Any
    started: float
    manifest: steam.Manifest | None = None
    exe: str | None = None


class InstallDirProcess:
    """Stands in for whichever process is running from a game's folder.

    Launchers often exit after starting the real game, so when the current
    process ends, switch to another one of the same game if possible.
    """

    def __init__(self, process, find_replacement):
        self._process = process
        self._find_replacement = find_replacement

    def is_running(self):
        if self._process.is_running():
            return True
        replacement = self._find_replacement()
        if replacement is None:
            return False
        self._process = replacement
        return True

    def __getattr__(self, name):
        return getattr(self._process, name)


def normalize_title(title):
    return ' '.join(re.sub('[™®©]', '', title).split()).casefold()


def parse_ignored(line):
    """Get the appid from a line like '413150 Stardew Valley'."""
    return int(line.split()[0])


class SteamIdentifierPlugin(IdentifierPlugin):
    SETTINGS_TAB_NAME = "Steam"

    def __init__(self, application):
        super().__init__(application)

        self.username = getpass.getuser().split('\\')[-1]
        self._uas = None
        # appid -> process, for games already proposed during this launch.
        self._offered = {}
        # (pid, create_time) -> exe, or None if it isn't a Steam game.
        self._exes = {}
        # steamapps folder -> (mtime, manifests)
        self._manifests = {}

        self.logger.debug("SteamIdentifierPlugin initialized.")

    @classmethod
    def get_settings_template(cls):
        d = super().get_settings_template()

        d[(cls.__name__, 'auto_add')] = {
            'name': 'Add games automatically',
            'type': 'bool',
            'default': False,
            'hint': (
                "If checked, new Steam games are added as soon as they are detected. "
                "Otherwise, gamest will ask first. It will still ask if a game matches "
                "more than one existing game."
            ),
        }
        d[(cls.__name__, 'ignored_appids')] = {
            'name': 'Ignore',
            'type': 'list',
            'lines': 8,
            'hint': ("Steam app IDs to ignore. Put one ID per line. Anything after the ID is " "treated as a comment."),
        }

        return d

    @property
    def auto_add(self):
        return self.config.getboolean('auto_add', fallback=False)

    @property
    def ignored_appids(self):
        return IGNORED_APPIDS.union(self.config.getlist('ignored_appids', type=parse_ignored))

    @property
    def uas(self):
        if self._uas is None:
            q = select(db.UserApp).where(db.UserApp.identifier_plugin == self.__class__.__name__)
            uas = {}
            for ua in db.Session.scalars(q):
                try:
                    uas[int(json.loads(ua.identifier_data)['appid'])] = ua.id
                except (ValueError, KeyError, TypeError):
                    self.logger.warning("Invalid identifier data for %r", ua)
            self._uas = uas
        return self._uas

    def _is_own(self, process):
        return process.username().split('\\')[-1] == self.username

    def _linux_games(self):
        """Find the 'reaper' process which Steam wraps around each game."""
        for p in psutil.process_iter(['name', 'create_time']):
            if p.info.get('name') != 'reaper':
                continue
            try:
                if not self._is_own(p):
                    continue
                cmdline = p.cmdline()
            except psutil.Error:
                continue
            # reaper SteamLaunch AppId=N -- command...
            args = cmdline[: cmdline.index('--')] if '--' in cmdline else cmdline
            if 'SteamLaunch' not in args:
                continue
            for arg in args:
                if m := re.fullmatch(r'AppId=(\d+)', arg):
                    yield RunningGame(int(m[1]), p, p.info['create_time'] or 0)
                    break

    def _installed_processes(self):
        """Yield (process, exe) for processes running from Steam libraries."""
        exes = {}
        found = []
        for p in psutil.process_iter(['name', 'create_time']):
            key = (p.pid, p.info['create_time'])
            if key in self._exes:
                exe = self._exes[key]
            else:
                try:
                    exe = p.exe() if self._is_own(p) else None
                except psutil.NoSuchProcess:
                    continue
                except Exception:
                    exe = None
                m = INSTALLED_EXE.fullmatch(exe or '')
                if not m or HELPER_EXES.fullmatch(re.sub(r'\.exe$', '', m[3], flags=re.IGNORECASE)):
                    exe = None
            exes[key] = exe
            if exe:
                found.append((p, exe))
        self._exes = exes
        return found

    def _manifest_for_exe(self, exe):
        steamapps, installdir, _ = INSTALLED_EXE.fullmatch(exe).groups()
        try:
            mtime = os.stat(steamapps).st_mtime_ns
        except OSError:
            return None
        if self._manifests.get(steamapps, (None,))[0] != mtime:
            self._manifests[steamapps] = (mtime, steam.manifests_in(steamapps))
        matches = [m for m in self._manifests[steamapps][1] if m.installdir.casefold() == installdir.casefold()]
        if len(matches) > 1:
            # Some games share a folder, so only Steam knows which is running.
            appid = steam.running_appid()
            matches = [m for m in matches if m.appid == appid]
        return matches[0] if matches else None

    def _windows_games(self):
        for p, exe in self._installed_processes():
            if manifest := self._manifest_for_exe(exe):
                process = InstallDirProcess(p, lambda appid=manifest.appid: self._find_windows_process(appid))
                yield RunningGame(manifest.appid, process, p.info['create_time'] or 0, manifest, exe)

    def _find_windows_process(self, appid):
        for p, exe in self._installed_processes():
            manifest = self._manifest_for_exe(exe)
            if manifest and manifest.appid == appid:
                return p
        return None

    def _running_games(self):
        """Return running games which aren't ignored, oldest first."""
        games = self._windows_games() if platform.system() == 'Windows' else self._linux_games()
        games = sorted(games, key=lambda g: g.started)
        if games:
            ignored = self.ignored_appids
            games = [g for g in games if g.appid not in ignored]
        return games

    def _load_details(self, game):
        """Fill in the manifest and exe. Returns False if this isn't a known game."""
        if game.manifest is None:
            # Non-Steam shortcuts have no manifest.
            game.manifest = steam.find_manifest(game.appid)
        if game.manifest is None or IGNORED_TITLES.match(game.manifest.name):
            return False
        if game.exe is None:
            folder = f'/steamapps/common/{game.manifest.installdir}/'.casefold()
            try:
                game.exe = next((arg for arg in game.process.cmdline() if folder in arg.casefold()), None)
            except psutil.Error:
                pass
        return True

    def _matching_app_ids(self, manifest):
        """Find Apps which seem to be this game, best matches first."""
        folder = f'/steamapps/common/{manifest.installdir}/'.casefold()
        app_ids = {}
        for ua in db.Session.scalars(select(db.UserApp)):
            paths = [ua.path]
            if ua.identifier_plugin == 'ProcessIdentifierPlugin':
                try:
                    data = json.loads(ua.identifier_data)
                    # With Proton, the game's path is only in the cmdline.
                    paths += [data.get('exe'), data.get('cmdline')]
                except (ValueError, TypeError, AttributeError):
                    pass
            if any(folder in p.replace('\\', '/').casefold() for p in paths if p):
                app_ids[ua.app_id] = None
        title = normalize_title(manifest.name)
        for app in db.Session.scalars(select(db.App)):
            if normalize_title(app.name) == title:
                app_ids[app.id] = None
        return list(app_ids)

    def candidates(self):
        candidates = {}
        for game in self._running_games():
            if game.appid not in candidates and self._load_details(game):
                ua = db.UserApp(
                    note=game.manifest.name,
                    identifier_plugin=self.__class__.__name__,
                    identifier_data=json.dumps({'appid': game.appid}),
                )
                ua.suggested_name = game.manifest.name
                candidates[game.appid] = ua
        return list(candidates.values())

    def identify_game(self):
        for game in self._running_games():
            if ua_id := self.uas.get(game.appid):
                return (game.process, db.Session.get(db.UserApp, ua_id))
        return None

    def discover_game(self):
        self._offered = {appid: p for appid, p in self._offered.items() if p.is_running()}
        for game in self._running_games():
            if game.appid in self._offered or game.appid in self.uas:
                continue
            if not self._load_details(game):
                continue
            self._offered[game.appid] = game.process
            return DiscoveredGame(
                plugin=self,
                title=game.manifest.name,
                process=game.process,
                started=game.started,
                identifier_data=json.dumps({'appid': game.appid}),
                path=game.exe,
                app_ids=self._matching_app_ids(game.manifest),
            )
        return None

    def ignore_game(self, game):
        appid = json.loads(game.identifier_data)['appid']
        self.config.set('ignored_appids', f'{appid} {game.title}', append=True)

    def clear_cache(self):
        self._uas = None
