"""Experimental web server for gamest's remote mode.

This server has no authentication: anyone who can reach it can read and change
the whole database. Run it only on a trusted network.
"""

import datetime
import logging
from contextlib import contextmanager

from flask import Flask, abort, jsonify, render_template, request
from sqlalchemy import delete
from sqlalchemy.sql import and_

from gamest import db

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
logging.getLogger("werkzeug").setLevel(logging.WARNING)

# Sessions older than this are treated as abandoned, and can't be stopped.
MAX_SESSION_AGE = datetime.timedelta(days=1)


def now():
    return datetime.datetime.now(tz=datetime.UTC)


@contextmanager
def session_scope(writable=False):
    """Provide a transactional scope around a series of operations."""
    session = db.Session()
    try:
        yield session
        if writable:
            session.commit()
        else:
            session.rollback()
    except Exception:
        logger.exception('Unhandled exception.')
        session.rollback()
        raise
    finally:
        session.close()


def running_session(app):
    return (
        db.Session.query(db.PlaySession.id)
        .filter(
            db.PlaySession.user_app.has(and_(db.UserApp.identifier_plugin == 'gamest_web', db.UserApp.app == app)),
            db.PlaySession.duration == 0,
            db.PlaySession.started > now() - MAX_SESSION_AGE,
        )
        .order_by(db.PlaySession.started.desc())
        .limit(1)
        .scalar()
    )


@app.route('/fetch-remote-db')
def fetch_remote_db():
    with session_scope(writable=False) as session:
        d = {}
        d['apps'] = [
            {
                'id': a.id,
                'name': a.name,
                'disambiguation': a.disambiguation,
            }
            for a in session.query(db.App).order_by(db.App.id.asc())
        ]

        d['user_apps'] = [
            {
                'id': ua.id,
                'app_id': ua.app_id,
                'note': ua.note,
                'path': ua.path,
                'identifier_plugin': ua.identifier_plugin,
                'identifier_data': ua.identifier_data,
                'initial_runtime': ua.initial_runtime,
                'window_text': ua.window_text,
            }
            for ua in session.query(db.UserApp).order_by(db.UserApp.id.asc())
        ]

        d['play_sessions'] = [
            {
                'id': s.id,
                'user_app_id': s.user_app_id,
                'started': s.started.replace(tzinfo=datetime.UTC).timestamp(),
                'duration': s.duration,
                'note': s.note,
            }
            for s in session.query(db.PlaySession).order_by(db.PlaySession.id.asc())
        ]

        d['settings'] = [
            {
                'id': s.id,
                'owner': s.owner,
                'key': s.key,
                'value': s.value,
            }
            for s in session.query(db.Settings)
        ]

        return jsonify(d)


def last_played(app):
    return max(
        [int(ps.started.replace(tzinfo=datetime.UTC).timestamp()) for ua in app.user_apps for ps in ua.play_sessions]
        or [0]
    )


@app.route('/')
def index():
    with session_scope() as session:
        return render_template(
            'index.html',
            apps=sorted(
                [
                    {
                        'name': app.name,
                        'id': app.id,
                        'last_played': last_played(app),
                    }
                    for app in session.query(db.App)
                ],
                key=(lambda a: a['last_played']),
                reverse=True,
            ),
            running=sorted(
                [
                    {
                        'name': app.name,
                        'id': app.id,
                        'last_played': last_played(app),
                        'play_session_id': running_session(app),
                        'runtime': app.runtime,
                    }
                    for app in session.query(db.App).filter(
                        db.App.user_apps.any(
                            and_(
                                db.UserApp.identifier_plugin == 'gamest_web',
                                db.UserApp.play_sessions.any(
                                    and_(db.PlaySession.duration == 0, db.PlaySession.started > now() - MAX_SESSION_AGE)
                                ),
                            )
                        )
                    )
                ],
                key=(lambda a: a['last_played']),
                reverse=True,
            ),
        )


@app.route('/create-app', methods=['POST'])
def create_app():
    with session_scope(writable=True) as session:
        data = request.get_json()
        if not data:
            abort(400)
        name = data.get('name')
        disambiguation = data.get('disambiguation')

        if not name:
            abort(400)

        dbapp = db.App(name=name, disambiguation=disambiguation)
        session.add(dbapp)
        session.flush()
        return jsonify({'app_id': dbapp.id})


def parse_started(value):
    """Return the start time for a new session.

    value is an optional Unix timestamp, for a session that began before it was
    reported. A time in the future is taken as now. A time too old for the
    session ever to be stopped is rejected.
    """
    current = now()
    if value is None:
        return current
    try:
        started = datetime.datetime.fromtimestamp(float(value), tz=datetime.UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        abort(400)
    if started > current:
        return current
    if started < current - MAX_SESSION_AGE:
        abort(400)
    return started


@app.route('/start', methods=['POST'])
def start_app():
    with session_scope(writable=True) as session:
        data = request.get_json()
        if not data:
            abort(400)
        app_id = data.get('app_id')
        if not app_id:
            abort(400)

        app = session.get(db.App, app_id)
        if not app:
            abort(404)

        started = parse_started(data.get('started'))

        # The same game can't be played twice at once: end any session of this
        # app still running, from any client, when the new one starts.
        open_sessions = (
            session.query(db.PlaySession)
            .filter(
                db.PlaySession.user_app.has(db.UserApp.app == app),
                db.PlaySession.duration == 0,
                db.PlaySession.started > now() - MAX_SESSION_AGE,
            )
            .all()
        )
        start_ts = int(started.timestamp())
        for ps in open_sessions:
            duration = start_ts - int(ps.started.replace(tzinfo=datetime.UTC).timestamp())
            if duration <= 0:
                logger.error("Play session %r starts at or after the new start", ps)
                abort(409)
            logger.info("Ending play session %r at the start of a new one", ps)
            ps.duration = duration

        user_app_id = data.get('user_app_id')
        if user_app_id:
            ua = session.get(db.UserApp, user_app_id)
            if not ua:
                abort(404)
            if ua.app_id != app.id:
                abort(400)
        else:
            ua = (
                session.query(db.UserApp)
                .filter(db.UserApp.app == app, db.UserApp.identifier_plugin == 'gamest_web')
                .first()
            )
            if not ua:
                ua = db.UserApp(app=app, identifier_plugin='gamest_web', initial_runtime=0)

        play_session = db.PlaySession(user_app=ua, started=started)
        logger.info("Creating play session for app %r", app)
        session.add(play_session)
        session.flush()
        return jsonify(
            {
                'play_session_id': play_session.id,
                'started': int(started.timestamp()),
                'runtime': app.runtime,
            }
        )


@app.route('/stop', methods=['POST'])
def stop_app():
    with session_scope(writable=True) as session:
        data = request.get_json()
        if not data:
            logger.error("no data")
            abort(400)

        play_session = session.get(db.PlaySession, data.get('play_session_id'))
        if not play_session:
            logger.error("play session %r not found", data.get('play_session_id'))
            abort(404)
        if play_session.duration:
            # Already stopped: a retry or a stale tab. Keep the recorded duration.
            return jsonify({'duration': play_session.duration})
        started = play_session.started.replace(tzinfo=datetime.UTC)
        if started < now() - MAX_SESSION_AGE:
            logger.error("Play session duration was too long for %r", play_session)
            abort(400)

        # A duration of 0 means the session is still running, so a stopped
        # session counts at least one second.
        play_session.duration = max(1, int(now().timestamp()) - int(started.timestamp()))

        logger.info("Stopping play session: %r", play_session)

        return jsonify(
            {
                'duration': play_session.duration,
            }
        )


@app.route('/update-session-note', methods=['POST'])
def update_session_note():
    with session_scope(writable=True) as session:
        data = request.get_json()
        if not data:
            logger.error("no data")
            abort(400)

        psid = data.get('play_session_id')
        note = (data.get('note') or '').strip()
        if not psid:
            abort(400)

        play_session = session.get(db.PlaySession, psid)
        if not play_session:
            logger.error("play session %r not found", psid)
            abort(404)

        play_session.note = note

        return jsonify({'play_session_id': psid})


@app.route('/update-settings', methods=['POST'])
def update_settings():
    with session_scope(writable=True) as session:
        data = request.get_json()
        if not isinstance(data, list):
            abort(400)

        # Group by (owner, key): list settings have multiple rows per pair.
        seen = set()
        for s in data:
            pair = (s['owner'], s['key'])
            if pair not in seen:
                seen.add(pair)
                session.execute(delete(db.Settings).where(db.Settings.owner == s['owner'], db.Settings.key == s['key']))
            session.add(db.Settings(owner=s['owner'], key=s['key'], value=s['value']))

        return jsonify({'count': len(data)})


@app.route('/create-user-app', methods=['POST'])
def create_user_app():
    with session_scope(writable=True) as session:
        data = request.get_json()
        if not data:
            logger.error("no data")
            abort(400)

        app_id = data.get('app_id')
        if not app_id:
            abort(400)

        app = session.get(db.App, int(app_id))
        if not app:
            logger.error('app %r not found', app_id)
            abort(404)

        uapp = db.UserApp(
            app=app,
            note=data.get('note'),
            path=data.get('path'),
            identifier_plugin=data.get('identifier_plugin'),
            identifier_data=data.get('identifier_data'),
            initial_runtime=data.get('initial_runtime'),
            window_text=data.get('window_text'),
        )

        session.add(uapp)
        session.flush()

        return jsonify({'user_app_id': uapp.id})
