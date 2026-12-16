import datetime
import json
from unittest.mock import MagicMock, patch

import pytest

from gamest import app as gamest_app
from gamest import db
from gamest.plugins import DiscoveredGame
from gamest_plugins.steam_identifier import steam
from gamest_plugins.steam_identifier.module import InstallDirProcess, SteamIdentifierPlugin

MODULE = 'gamest_plugins.steam_identifier.module'


def make_proc(pid, name, exe='', cmdline=(), create_time=100.0, username='testuser'):
    p = MagicMock()
    p.pid = pid
    p.info = {'name': name, 'create_time': create_time}
    p.username.return_value = username
    p.exe.return_value = exe
    p.cmdline.return_value = list(cmdline)
    p.is_running.return_value = True
    return p


def make_reaper(pid, appid, path='/lib/steamapps/common/Stardew Valley/game', **kwargs):
    return make_proc(pid, 'reaper', cmdline=['/steam/reaper', 'SteamLaunch', f'AppId={appid}', '--', path], **kwargs)


def write_manifest(steamapps, appid, name, installdir):
    steamapps.mkdir(parents=True, exist_ok=True)
    (steamapps / f'appmanifest_{appid}.acf').write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n'
        f'\t"installdir"\t\t"{installdir}"\n\t"UserConfig"\n\t{{\n\t}}\n}}\n',
        encoding='utf-8',
    )


def add_user_app(name, plugin, data, path=None):
    app = db.App(name=name)
    ua = db.UserApp(app=app, identifier_plugin=plugin, identifier_data=json.dumps(data), path=path)
    db.Session.add(ua)
    db.Session.commit()
    return ua


@pytest.fixture
def plugin(mock_application):
    with patch('getpass.getuser', return_value='testuser'):
        return SteamIdentifierPlugin(mock_application)


@pytest.fixture
def linux(tmp_path, monkeypatch):
    steamapps = tmp_path / 'Steam' / 'steamapps'
    write_manifest(steamapps, 413150, 'Stardew Valley', 'Stardew Valley')
    monkeypatch.setattr(steam, 'LINUX_ROOTS', [str(tmp_path / 'Steam')])
    monkeypatch.setattr(f'{MODULE}.platform.system', lambda: 'Linux')
    return steamapps


@pytest.fixture
def windows(tmp_path, monkeypatch):
    monkeypatch.setattr(f'{MODULE}.platform.system', lambda: 'Windows')
    steamapps = tmp_path / 'SteamApps'
    write_manifest(steamapps, 70, 'Half-Life', 'Half-Life')
    return steamapps


@pytest.fixture
def procs(monkeypatch):
    procs = []
    monkeypatch.setattr(f'{MODULE}.psutil.process_iter', lambda attrs: iter(procs))
    return procs


# steam.py


def test_parse_vdf():
    text = '// comment\n"Root" { "Path" "C:\\\\Steam" "q" "a \\"b\\" {c}" "Sub" { "x" "1" } }'
    assert steam.parse_vdf(text) == {'root': {'path': 'C:\\Steam', 'q': 'a "b" {c}', 'sub': {'x': '1'}}}


@pytest.mark.parametrize('text', ['"a" {', '}', '{ }'])
def test_parse_vdf_malformed(text):
    with pytest.raises(ValueError):
        steam.parse_vdf(text)


def test_load_manifest_malformed(tmp_path):
    path = tmp_path / 'appmanifest_1.acf'
    assert steam.load_manifest(path) is None
    path.write_text('"AppState" "oops"')
    assert steam.load_manifest(path) is None


def test_steamapps_dirs_finds_other_libraries(tmp_path):
    root = tmp_path / 'root'
    other, old = tmp_path / 'other', tmp_path / 'old'
    for d in (root, other, old):
        (d / 'steamapps').mkdir(parents=True)
    (root / 'steamapps' / 'libraryfolders.vdf').write_text(
        f'"libraryfolders" {{ "0" {{ "path" "{root}" }} "1" {{ "path" "{other}" }} "2" "{old}" '
        '"3" { "path" "/missing" } }'
    )
    assert steam.steamapps_dirs([str(root)]) == [str(d / 'steamapps') for d in (root, other, old)]


# Linux detection


def test_discover_linux(plugin, linux, procs):
    procs += [make_proc(1, 'steam'), make_reaper(2, 413150)]
    game = plugin.discover_game()
    assert game.title == 'Stardew Valley'
    assert game.process is procs[1]
    assert game.started == 100.0
    assert json.loads(game.identifier_data) == {'appid': 413150}
    assert game.path == '/lib/steamapps/common/Stardew Valley/game'
    assert game.app_ids == []


def test_discover_skips_other_users(plugin, linux, procs):
    procs.append(make_reaper(2, 413150, username='other'))
    assert plugin.discover_game() is None


def test_discover_skips_non_steam_shortcuts(plugin, linux, procs):
    procs.append(make_reaper(2, 3000000000))
    assert plugin.discover_game() is None


@pytest.mark.parametrize(
    'title,found',
    [
        ('Proton 9.0', False),
        ('Proton Experimental', False),
        ('Steam Linux Runtime 3.0 (sniper)', False),
        ('Proton Pulse', True),
    ],
)
def test_discover_skips_tools(plugin, linux, procs, title, found):
    write_manifest(linux, 5, title, title)
    procs.append(make_reaper(2, 5))
    assert (plugin.discover_game() is not None) is found


def test_offered_once_per_launch(plugin, linux, procs):
    procs.append(make_reaper(2, 413150))
    assert plugin.discover_game()
    assert plugin.discover_game() is None
    procs[0].is_running.return_value = False
    procs[0] = make_reaper(3, 413150, create_time=200.0)
    assert plugin.discover_game().process is procs[0]


def test_ignore_is_permanent(plugin, linux, procs, mock_application):
    procs.append(make_reaper(2, 413150))
    plugin.ignore_game(plugin.discover_game())
    assert list(plugin.config.getlist('ignored_appids')) == ['413150 Stardew Valley']
    fresh = SteamIdentifierPlugin(mock_application)
    fresh.username = 'testuser'
    assert fresh.discover_game() is None
    assert fresh.candidates() == []


def test_identify_known_game(plugin, linux, procs):
    ua = add_user_app('Stardew', 'SteamIdentifierPlugin', {'appid': 413150})
    procs.append(make_reaper(2, 413150))
    assert plugin.identify_game() == (procs[0], ua)
    assert plugin.discover_game() is None


def test_candidates(plugin, linux, procs):
    procs.append(make_reaper(2, 413150))
    [ua] = plugin.candidates()
    assert ua.note == ua.suggested_name == 'Stardew Valley'


# Matching existing games


@pytest.mark.parametrize(
    'name,data',
    [
        ('Other Name', {'exe': '/x/steamapps/common/Stardew Valley/bin/game', 'cmdline': ''}),
        ('Other Name', {'exe': '/proton/wine', 'cmdline': 'Z:\\x\\steamapps\\common\\Stardew Valley\\game.exe'}),
        ('STARDEW  Valley™', {'exe': '/elsewhere', 'cmdline': ''}),
    ],
)
def test_matches_existing(plugin, linux, procs, name, data):
    ua = add_user_app(name, 'ProcessIdentifierPlugin', data)
    add_user_app(
        'Unrelated', 'ProcessIdentifierPlugin', {'exe': '/x/steamapps/common/Stardew Valley 2/game', 'cmdline': ''}
    )
    procs.append(make_reaper(2, 413150))
    assert plugin.discover_game().app_ids == [ua.app_id]


# Windows detection


def test_discover_windows(plugin, windows, procs):
    folder = f'{windows}/common/Half-Life'
    procs += [
        make_proc(1, 'explorer.exe', exe='C:\\Windows\\explorer.exe'),
        make_proc(2, 'UnityCrashHandler64.exe', exe=f'{folder}/UnityCrashHandler64.exe'),
        make_proc(3, 'hl.exe', exe=f'{folder}/bin/hl.exe'),
    ]
    game = plugin.discover_game()
    assert game.title == 'Half-Life'
    assert game.path == f'{folder}/bin/hl.exe'
    assert game.process.pid == 3


def test_windows_shared_folder_uses_running_appid(plugin, windows, procs):
    write_manifest(windows, 50, 'Opposing Force', 'Half-Life')
    procs.append(make_proc(3, 'hl.exe', exe=f'{windows}/common/Half-Life/hl.exe'))
    with patch.object(steam, 'running_appid', return_value=None):
        assert plugin.discover_game() is None
    with patch.object(steam, 'running_appid', return_value=50):
        assert plugin.discover_game().title == 'Opposing Force'


def test_windows_follows_launcher_to_game(plugin, windows, procs):
    folder = f'{windows}/common/Half-Life'
    launcher = make_proc(3, 'launcher.exe', exe=f'{folder}/launcher.exe')
    procs.append(launcher)
    process = plugin.discover_game().process
    launcher.is_running.return_value = False
    procs[0] = make_proc(4, 'hl.exe', exe=f'{folder}/hl.exe')
    assert process.is_running()
    assert process.pid == 4
    procs[0].is_running.return_value = False
    procs.clear()
    assert not process.is_running()


# Application


class FakeApplication(gamest_app.Application):
    """Application without any Tk initialization."""

    def __init__(self, plugin):  # pylint: disable=super-init-not-called
        self.persistent_plugins = [plugin]
        self.RUNNING = None
        self.confirmed = None
        self.last_session_end = None
        self.prompted = []

    def prompt_new_game(self, game):
        self.prompted.append(game)


@pytest.fixture
def application(plugin):
    return FakeApplication(plugin)


def set_auto_add():
    db.DBConfig.set('SteamIdentifierPlugin', 'auto_add', '1')


def test_prompts_by_default(application, linux, procs):
    procs.append(make_reaper(2, 413150))
    assert application.discover_game() is None
    assert [g.title for g in application.prompted] == ['Stardew Valley']
    assert db.Session.query(db.App).count() == 0


def test_auto_add_creates(application, linux, procs):
    set_auto_add()
    procs.append(make_reaper(2, 413150))
    process, ua = application.discover_game()
    assert process is procs[0]
    assert ua.app.name == 'Stardew Valley'
    assert application.persistent_plugins[0].identify_game() == (process, ua)


def test_auto_add_links_single_match(application, linux, procs):
    set_auto_add()
    existing = add_user_app('stardew valley', 'manual_time', {})
    procs.append(make_reaper(2, 413150))
    _, ua = application.discover_game()
    assert ua.app_id == existing.app_id


def test_auto_add_prompts_if_ambiguous(application, linux, procs):
    set_auto_add()
    add_user_app('Stardew Valley', 'manual_time', {})
    add_user_app('Stardew Valley', 'manual_time', {})
    procs.append(make_reaper(2, 413150))
    assert application.discover_game() is None
    assert len(application.prompted) == 1


def test_auto_add_prompts_on_failure(application, linux, procs):
    set_auto_add()
    procs.append(make_reaper(2, 413150))
    with patch.object(gamest_app, 'create_app', side_effect=OSError):
        assert application.discover_game() is None
    assert len(application.prompted) == 1


def make_game(application, running=True):
    process = MagicMock()
    process.is_running.return_value = running
    return DiscoveredGame(
        plugin=application.persistent_plugins[0],
        title='Game',
        process=process,
        started=1000.0,
        identifier_data='{"appid": 1}',
    )


def test_confirm_backdates(application):
    game = make_game(application)
    application.confirm_game(game, name='Edited')
    process, ua, started = application.confirmed
    assert process is game.process
    assert ua.app.name == 'Edited'
    assert started.timestamp() == 1000.0
    session = gamest_app.begin_session(ua.app_id, ua.id, started)
    assert session.started == started


def test_confirm_does_not_overlap_previous_session(application):
    end = datetime.datetime.fromtimestamp(2000, tz=datetime.UTC)
    application.last_session_end = end
    application.confirm_game(make_game(application), name='Game')
    assert application.confirmed[2] == end


def test_confirm_after_exit_adds_without_session(application):
    application.confirm_game(make_game(application, running=False), name='Game')
    assert application.confirmed is None
    assert db.Session.query(db.UserApp).count() == 1


def test_confirm_twice_does_not_duplicate(application):
    application.confirm_game(make_game(application), name='Game')
    application.confirm_game(make_game(application), name='Game')
    assert db.Session.query(db.UserApp).count() == 1


def test_install_dir_process_delegates():
    process = MagicMock(pid=12)
    assert InstallDirProcess(process, lambda: None).pid == 12
