import datetime
import time
from unittest.mock import MagicMock, patch

import pytest

from gamest import app as gamest_app
from gamest import db
from gamest_web import app as web


@pytest.fixture
def client():
    web.app.config['TESTING'] = True
    return web.app.test_client()


@pytest.fixture
def game():
    a = db.App(name='Game')
    db.Session.add(a)
    db.Session.commit()
    return a.id


def now():
    return datetime.datetime.now(tz=datetime.UTC)


def test_start_without_started_uses_now(client, game):
    before = int(now().timestamp())
    r = client.post('/start', json={'app_id': game})
    assert r.status_code == 200
    assert before <= r.json['started'] <= int(now().timestamp())


def test_start_backdated(client, game):
    started = int((now() - datetime.timedelta(minutes=10)).timestamp())
    r = client.post('/start', json={'app_id': game, 'started': started})
    assert r.status_code == 200
    assert r.json['started'] == started
    ps = db.Session.get(db.PlaySession, r.json['play_session_id'])
    assert int(ps.started.replace(tzinfo=datetime.UTC).timestamp()) == started


def test_start_in_future_uses_now(client, game):
    future = (now() + datetime.timedelta(hours=1)).timestamp()
    r = client.post('/start', json={'app_id': game, 'started': future})
    assert r.status_code == 200
    assert r.json['started'] <= int(now().timestamp())


@pytest.mark.parametrize('started', ['too old', 'yesterday', [1]])
def test_start_rejects_bad_started(client, game, started):
    if started == 'too old':
        started = (now() - datetime.timedelta(days=2)).timestamp()
    r = client.post('/start', json={'app_id': game, 'started': started})
    assert r.status_code == 400


def test_start_unknown_user_app(client, game):
    r = client.post('/start', json={'app_id': game, 'user_app_id': 999})
    assert r.status_code == 404


def test_start_rejects_user_app_of_other_app(client, game):
    other = db.App(name='Other')
    db.Session.add(other)
    db.Session.flush()
    ua = db.UserApp(app_id=other.id, initial_runtime=0)
    db.Session.add(ua)
    db.Session.commit()
    r = client.post('/start', json={'app_id': game, 'user_app_id': ua.id})
    assert r.status_code == 400


def test_start_ends_open_sessions_of_app(client, game):
    started = int((now() - datetime.timedelta(minutes=10)).timestamp())
    ua = db.UserApp(app_id=game, identifier_plugin='other', initial_runtime=0)
    db.Session.add(ua)
    db.Session.commit()
    ua_id = ua.id
    old_web = client.post('/start', json={'app_id': game, 'started': started}).json['play_session_id']
    old_other = client.post('/start', json={'app_id': game, 'user_app_id': ua_id, 'started': started + 60}).json[
        'play_session_id'
    ]
    r = client.post('/start', json={'app_id': game, 'started': started + 300})
    assert r.status_code == 200
    durations = {psid: db.Session.get(db.PlaySession, psid).duration for psid in (old_web, old_other)}
    assert durations == {old_web: 60, old_other: 240}


def test_start_leaves_abandoned_sessions(client, game):
    a = db.Session.get(db.App, game)
    ps = db.PlaySession(
        user_app=db.UserApp(app=a, identifier_plugin='gamest_web', initial_runtime=0),
        started=now() - datetime.timedelta(days=2),
    )
    db.Session.add(ps)
    db.Session.commit()
    psid = ps.id
    assert client.post('/start', json={'app_id': game}).status_code == 200
    assert db.Session.get(db.PlaySession, psid).duration == 0


def test_start_rejects_start_not_after_open_session(client, game):
    started = int((now() - datetime.timedelta(minutes=10)).timestamp())
    psid = client.post('/start', json={'app_id': game, 'started': started}).json['play_session_id']
    r = client.post('/start', json={'app_id': game, 'started': started})
    assert r.status_code == 409
    ps = db.Session.get(db.PlaySession, psid)
    db.Session.refresh(ps)
    assert ps.duration == 0


def test_stop_immediately_is_not_running(client, game):
    psid = client.post('/start', json={'app_id': game}).json['play_session_id']
    r = client.post('/stop', json={'play_session_id': psid})
    assert r.json['duration'] >= 1


def test_stop_twice_keeps_duration(client, game):
    started = int((now() - datetime.timedelta(minutes=10)).timestamp())
    psid = client.post('/start', json={'app_id': game, 'started': started}).json['play_session_id']
    first = client.post('/stop', json={'play_session_id': psid}).json['duration']
    with patch.object(web, 'now', return_value=now() + datetime.timedelta(hours=1)):
        r = client.post('/stop', json={'play_session_id': psid})
    assert r.status_code == 200
    assert r.json['duration'] == first


def test_update_session_note_accepts_empty(client, game):
    psid = client.post('/start', json={'app_id': game}).json['play_session_id']
    client.post('/update-session-note', json={'play_session_id': psid, 'note': 'hi'})
    r = client.post('/update-session-note', json={'play_session_id': psid, 'note': '\n'})
    assert r.status_code == 200
    ps = db.Session.get(db.PlaySession, psid)
    db.Session.refresh(ps)
    assert ps.note == ''


def test_stop_counts_from_backdated_start(client, game):
    started = int((now() - datetime.timedelta(minutes=10)).timestamp())
    psid = client.post('/start', json={'app_id': game, 'started': started}).json['play_session_id']
    r = client.post('/stop', json={'play_session_id': psid})
    assert r.status_code == 200
    assert 600 <= r.json['duration'] <= 610


def test_index_shows_running_session(client, game):
    psid = client.post('/start', json={'app_id': game}).json['play_session_id']
    r = client.get('/')
    assert r.status_code == 200
    page = r.get_data(as_text=True)
    assert f'"play_session_id": {psid}' in page
    assert '"/start"' in page


def test_fetch_remote_db(client, game):
    started = int((now() - datetime.timedelta(minutes=5)).timestamp())
    client.post('/start', json={'app_id': game, 'started': started})
    d = client.get('/fetch-remote-db').json
    assert [a['name'] for a in d['apps']] == ['Game']
    assert d['play_sessions'][0]['started'] == started


def test_client_sends_started_in_remote_mode(game):
    started = datetime.datetime.fromtimestamp(1000, tz=datetime.UTC)
    response = MagicMock()
    response.json.return_value = {'play_session_id': 1, 'started': 1000, 'runtime': 0}
    ua = db.UserApp(app_id=game, initial_runtime=0)
    db.Session.add(ua)
    db.Session.flush()
    with (
        patch.object(gamest_app.db, 'IS_REMOTE', True),
        patch.object(gamest_app, 'REMOTE_BASE_URL', 'http://server'),
        patch.object(gamest_app.requests, 'post', return_value=response) as post,
    ):
        session = gamest_app.begin_session(game, ua.id, started)
    assert post.call_args.kwargs['json'] == {'app_id': game, 'user_app_id': ua.id, 'started': 1000.0}
    assert session.started == started


@pytest.mark.skipif(not hasattr(time, 'tzset'), reason='time.tzset is Unix-only')
def test_load_remote_db_reads_started_as_utc(monkeypatch):
    monkeypatch.setenv('TZ', 'America/New_York')
    time.tzset()
    try:
        response = MagicMock()
        response.json.return_value = {
            'apps': [{'id': 1, 'name': 'Game', 'disambiguation': None}],
            'user_apps': [
                {
                    'id': 1,
                    'app_id': 1,
                    'note': None,
                    'path': None,
                    'identifier_plugin': None,
                    'identifier_data': None,
                    'initial_runtime': 0,
                    'window_text': None,
                }
            ],
            'play_sessions': [{'id': 1, 'user_app_id': 1, 'started': 1000.0, 'duration': 60, 'note': None}],
            'settings': [],
        }
        with patch.object(gamest_app.requests, 'get', return_value=response):
            gamest_app.load_remote_db('http://server')
        ps = db.Session.get(db.PlaySession, 1)
        db.Session.refresh(ps)
        assert ps.started.replace(tzinfo=datetime.UTC).timestamp() == 1000.0
    finally:
        monkeypatch.undo()
        time.tzset()
