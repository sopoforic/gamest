# pylint: disable=too-many-ancestors
"""Track time playing games."""
import datetime
import importlib
import logging
import os
import pkgutil
import platform
import sys
import traceback
import webbrowser
from collections import OrderedDict
from importlib import resources
from typing import Tuple, Union, Dict

import requests
from tkinter import (Tk, Frame, Toplevel, Label, Entry, Button, Checkbutton,
                     Text, StringVar, IntVar, E, W, DISABLED, NORMAL, END,
                     ttk, messagebox, filedialog, scrolledtext, PhotoImage)
from sqlalchemy import select, delete, func
from sqlalchemy.sql import or_

import gamest_plugins
from .__about__ import __version__
from .db import App, UserApp, PlaySession, Session, DBConfig, REMOTE_BASE_URL
from .util import format_time
from . import plugins, DATA_DIR, db

if platform.system() == 'Windows':
    import ctypes

logger = logging.getLogger(__name__)


def excepthook(etype=None, value=None, tracebackobj=None):
    logger.critical(''.join(traceback.format_exception(
        etype,
        value,
        tracebackobj,
    )).strip())


sys.excepthook = excepthook


class FakeProcess:
    def __init__(self):
        self.running = True

    def is_running(self):
        return self.running


def generate_report():
    """Generate an HTML game report and return it as a string."""
    apps = Session.scalars(
        select(App)
        .where(App.user_apps.any(or_(
            UserApp.play_sessions.any(),
            UserApp.initial_runtime > 0)))
        .order_by(App.name)).all()
    html = """
<!DOCTYPE html>
<head>
  <title>Gamest Report</title>
  <style type="text/css">
    td {{
      padding: 0 15px 0 15px;
      vertical-align: top;
    }}
    td pre {{
      margin: 0;
    }}
    table.details > tbody > tr:nth-child(even) {{
      background: #FFF;
    }}
    table.details > tbody > tr:nth-child(odd) {{
      background: #FAFAFF;
    }}
  </style>
</head>
<body>
  <section name="summaryTable">
    <h1>Summary</h1>
    {}
  </section>
  <section name="details">
    <h1>Details</h1>
    {}
  </section>
</body>
</html>
"""

    summary = """
<table>
  <thead>
    <tr>
      <th>Game</th>
      <th>Time played</th>
    </tr>
  </thead>
  <tbody>
"""
    for app in apps:
        summary += """\
    <tr>
      <td><a href=\"#{}\">{}</a></td>
      <td>{}</td>
    </tr>""".format(app.id, app.name, format_time(app.runtime))

    summary += "  </tbody>\n</table>\n"

    details = ""
    for app in apps:
        details += "<h2 id=\"{}\">{}</h2>\n".format(app.id, app.name)
        details += "<table class=\"details\">\n"
        details += "  <thead>\n"
        details += "    <tr>\n"
        details += "      <th>Started</th>\n"
        details += "      <th>Duration</th>\n"
        details += "      <th>Note</th>\n"
        details += "    </tr>\n"
        details += "  </thead>\n"
        details += "  <tbody>\n"
        for uapp in app.user_apps:
            if uapp.initial_runtime:
                details += "    <tr>\n"
                details += "      <td>Initial runtime</td>\n"
                details += "      <td>{}</td>\n".format(format_time(uapp.initial_runtime))
                details += "      <td></td>\n"
                details += "    </tr>\n"
            for session in uapp.play_sessions:
                details += "    <tr>\n"
                details += "      <td>{}</td>\n".format(
                    session.started.strftime('%Y-%m-%d %H:%M:%S'))
                details += "      <td>{}</td>\n".format(format_time(session.duration))
                note = session.note if session.note else ''
                if note and session.status_updates:
                    note += '<br><br>'
                if session.status_updates:
                    note += "        <table>\n"
                    note += "          <thead><tr><th>Timestamp</th><th>Update</th></tr></thead>\n"
                    note += "          <tbody>\n"
                    for update in session.status_updates:
                        note += "            <tr><td>{}</td><td><pre>{}</pre></td></tr>\n".format(
                            update.timestamp.strftime('%Y-%m-%d %H:%M:%S'), update.note)
                    note += "          </tbody></table>\n"
                details += "      <td>{}</td>\n".format(note)
                details += "    </tr>\n"
        details += "  </tbody>\n"
        details += "</table>\n"

    return html.format(summary, details)


class SearchableCombobox(ttk.Combobox):
    def __init__(self, parent, values):
        super().__init__(parent, values=values, state="readonly")
        self.values = values
        self.bind("<Key>", self.handle_keypress)
        self.focus_set()

    def handle_keypress(self, event):
        if event.char.isprintable():
            start = self.current() + 1 if self.current() != -1 else 0
            for index, game in enumerate(self.values[start:]):
                if game.upper().startswith(event.char.upper()):
                    self.current(index+start)
                    break
            else:
                for index, game in enumerate(self.values):
                    if game.upper().startswith(event.char.upper()):
                        self.current(index)


class AddBox(Frame):
    """Form for adding a new UserApp."""

    def __init__(self, parent, game='', identifier_plugin='', identifier_data='', title='', seconds='', notes=''):
        Frame.__init__(self, parent)
        self.parent = parent
        self.config = DBConfig(self.__class__.__name__)

        self.game = game

        self.plugin_entry = StringVar()
        self.plugin_entry.set(identifier_plugin)
        self.data_entry = StringVar()
        self.data_entry.set(identifier_data)
        self.title_entry = StringVar()
        self.title_entry.set(title)
        self.seconds_entry = StringVar()
        self.seconds_entry.set(seconds)
        self.notes_entry = StringVar()
        self.notes_entry.set(notes)

        self.createWidgets()

    def createWidgets(self):
        win = Toplevel(self)
        self.win = win
        geometry = self.config.get('geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback='400x160')
        win.geometry(geometry)
        win.grid_columnconfigure(0, weight=0)
        win.grid_columnconfigure(1, weight=1)
        win.title("Add Game")

        self.games = [(g.id, g.name) for g in Session.scalars(select(App).order_by(App.name))]
        self.gamecombo = ttk.Combobox(win, values=[g[1] for g in self.games])
        if self.game:
            self.gamecombo.set(self.game)

        Label(win, text="Game: ").grid()
        self.gamecombo.grid(row=0, column=1, sticky=E+W)

        Label(win, text="Plugin: ").grid()
        Entry(win, textvariable=self.plugin_entry).grid(row=1, column=1, sticky=E+W)

        Label(win, text="Plugin Data: ").grid()
        Entry(win, textvariable=self.data_entry).grid(row=2, column=1, sticky=E+W)

        Label(win, text="Window Title: ").grid()
        Entry(win, textvariable=self.title_entry).grid(row=3, column=1, sticky=E+W)

        Label(win, text="Initial seconds: ").grid()
        Entry(win, textvariable=self.seconds_entry).grid(row=4, column=1, sticky=E+W)

        Label(win, text="Notes: ").grid()
        Entry(win, textvariable=self.notes_entry).grid(row=5, column=1, sticky=E+W)

        Button(win, text="Add Game", command=self.add_game).grid(row=6, columnspan=2)

        win.protocol("WM_DELETE_WINDOW", self.on_closing)

    def on_closing(self):
        self.config.set('geometry', self.win.winfo_geometry())
        self.destroy()

    def add_game(self):
        try:
            index = self.gamecombo.current()
            if index != -1:
                app = Session.get(db.App, self.games[index][0])
            else:
                app = create_app(name=self.gamecombo.get())
            user_app = create_user_app(
                app,
                identifier_plugin=self.plugin_entry.get(),
                identifier_data=self.data_entry.get(),
                note=self.notes_entry.get() or None,
                initial_runtime=(int(self.seconds_entry.get()) if self.seconds_entry.get() else 0),
                window_text=self.title_entry.get() or None)
            Session.commit()
            logger.info("Added new userapp: %s", repr(user_app))

            for p in appli.persistent_plugins:
                if isinstance(p, plugins.IdentifierPlugin):
                    p.clear_cache()
        except Exception:
            logger.exception("Failed to add game.")
            Session.rollback()
        finally:
            self.on_closing()


class AddTimeBox(Frame):
    """Form for adding manual time to a game."""

    def __init__(self, parent):
        Frame.__init__(self, parent)
        self.parent = parent
        self.config = DBConfig(self.__class__.__name__)

        self.seconds_entry = StringVar()

        self.createWidgets()

    def createWidgets(self):
        win = Toplevel(self)
        self.win = win
        geometry = self.config.get('geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback='400x120')
        win.geometry(geometry)
        win.protocol("WM_DELETE_WINDOW", self.on_closing)
        win.grid_columnconfigure(0, weight=0)
        win.grid_columnconfigure(1, weight=1)
        win.title("Add Time")

        self.games = [(g.id, g.name) for g in Session.scalars(select(App).order_by(App.name))]
        self.gamecombo = SearchableCombobox(win, values=[g[1] for g in self.games])

        Label(win, text="Game: ").grid()
        self.gamecombo.grid(row=0, column=1, sticky=E+W)

        Label(win, text="Added seconds: ").grid()
        Entry(win, textvariable=self.seconds_entry).grid(row=1, column=1, sticky=E+W)

        Button(win, text="Add Time", command=self.add_time).grid(row=2, columnspan=2)

    def on_closing(self):
        self.config.set('geometry', self.win.winfo_geometry())
        self.destroy()

    def add_time(self):
        try:
            user_app = None
            index = self.gamecombo.current()
            if index == -1:
                messagebox.showerror(
                    "No game selected",
                    "A game must be selected.")
            else:
                app = Session.get(App, self.games[index][0])

                user_app = Session.scalars(
                    select(UserApp).where(
                        UserApp.app == app,
                        UserApp.identifier_plugin == 'manual_time')).first()
                if not user_app:
                    user_app = UserApp(
                        app=app,
                        identifier_plugin='manual_time',
                        initial_runtime=0)

                seconds = self.seconds_entry.get()
                user_app.initial_runtime += int(seconds) if seconds else 0

                Session.add(user_app)
                Session.commit()
                logger.info("Added manual time for userapp: %s", repr(user_app))
        except Exception:
            logger.exception("Failed to add manual time. UserApp: %r", user_app)
            Session.rollback()
        finally:
            self.on_closing()


class ManualSessionSelector(Frame):
    """Window to choose a game for a manual session."""

    def __init__(self, parent):
        Frame.__init__(self, parent)
        self.parent = parent
        self.config = DBConfig(self.__class__.__name__)

        self.createWidgets()

    def createWidgets(self):
        win = Toplevel(self)
        self.win = win
        geometry = self.config.get('geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback='400x80')
        win.geometry(geometry)
        win.protocol("WM_DELETE_WINDOW", self.on_closing)
        win.grid_columnconfigure(0, weight=0)
        win.grid_columnconfigure(1, weight=1)
        win.title("Start Manual Session")

        self.games = [(g.id, g.name) for g in Session.scalars(select(App).order_by(App.name))]
        self.gamecombo = SearchableCombobox(win, values=[g[1] for g in self.games])

        Label(win, text="Game: ").grid()
        self.gamecombo.grid(row=0, column=1, sticky=E+W)

        Button(win, text="Begin Session", command=self.begin_session).grid(row=5, columnspan=2)

    def on_closing(self):
        self.config.set('geometry', self.win.winfo_geometry())
        self.destroy()

    def begin_session(self):
        try:
            if not self.parent.RUNNING:
                index = self.gamecombo.current()
                if index == -1:
                    messagebox.showerror(
                        "No game selected",
                        "A game must be selected.")
                else:
                    app = Session.get(App, self.games[index][0])
                    uapp = begin_manual_session(app)
                    ManualSession(self.parent, uapp)
            else:
                messagebox.showerror(
                    "Gaming session in progress",
                    "Another game is already running. Quit that game first.")
        except Exception:
            logger.exception("Exception in begin_session.")
            Session.rollback()
        finally:
            self.on_closing()


def begin_manual_session(app):
    uapp = Session.scalars(
        select(UserApp).where(
            UserApp.app == app,
            UserApp.identifier_plugin == 'manual_time')).first()
    if not uapp:
        uapp = create_user_app(app, identifier_plugin='manual_time')
    return uapp


class ManualSession(Frame):
    """Window to indicate a running manual session."""

    def __init__(self, parent, user_app):
        Frame.__init__(self, parent)
        self.parent = parent
        self.config = DBConfig(self.__class__.__name__)
        self.user_app = user_app
        self.proc = FakeProcess()
        appli.RUNNING = (self.proc, self.user_app)
        self.createWidgets()

        self.win.protocol("WM_DELETE_WINDOW", self.end_session)

    def createWidgets(self):
        win = Toplevel(self)
        self.win = win
        geometry = self.config.get('geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback='400x80')
        win.geometry(geometry)
        win.title("Manual Session")

        Label(win, text="A session of {} is in progress.".format(self.user_app.app)).grid()
        Button(win, text="End Session", command=self.end_session).grid(row=1)

    def end_session(self):
        self.config.set('geometry', self.win.winfo_geometry())
        self.proc.running = False
        self.destroy()


class PickGame(Frame):
    """Window listing running processes to add to gamest."""

    def __init__(self, parent):
        Frame.__init__(self, parent)
        self.parent = parent
        self.config = DBConfig(self.__class__.__name__)

        self.pick_games_list = []
        for p in appli.persistent_plugins:
            if isinstance(p, plugins.IdentifierPlugin):
                logger.debug("Adding candidates from %r", p)
                self.pick_games_list.extend(p.candidates())
                logger.debug("Added candidates from %r", p)

        self.createWidgets()

    def createWidgets(self):
        win = Toplevel(self)
        self.win = win
        geometry = self.config.get('geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback='400x80')
        win.geometry(geometry)
        win.protocol("WM_DELETE_WINDOW", self.on_closing)
        win.grid_columnconfigure(0, weight=0)
        win.grid_columnconfigure(1, weight=1)
        win.title("Pick a Game")
        Label(win, text="Game: ").grid()
        try:
            self.pickgamecombo = ttk.Combobox(
                win,
                values=["{} ({}: {})".format(
                    g.note.replace('"', ''),
                    g.identifier_plugin,
                    g.identifier_data)
                        for g in self.pick_games_list])
            self.pickgamecombo.grid(row=0, column=1, sticky=E+W)
        except Exception:
            import pprint
            logger.exception("Failed to create pickgamecombo. Games:\n%s",
                             pprint.pformat(self.pick_games_list))
            Label(win, text="Failed to create pickgamecombo.").\
                grid(row=0, column=1, sticky=E+W)

        Button(win, text="Add Game", command=self.do_pickgame).grid(row=1, columnspan=2)
        Label(win, text="To add a game manually, leave the box empty.").grid(row=2, columnspan=2)

    def on_closing(self):
        self.config.set('geometry', self.win.winfo_geometry())
        self.destroy()

    def do_pickgame(self):
        """Create an AddBox for the selected process."""
        index = self.pickgamecombo.current()
        if index != -1:
            game = self.pick_games_list[index]
            AddBox(
                self.parent,
                game=getattr(game, 'suggested_name', ''),
                identifier_plugin=game.identifier_plugin,
                identifier_data=game.identifier_data,
                title=game.note)
        else:
            AddBox(self.parent)
        self.on_closing()


class NewGameBox(Frame):
    """Non-modal prompt to add or ignore a discovered game."""

    def __init__(self, parent, game):
        Frame.__init__(self, parent)
        self.parent = parent
        self.game = game
        self.config = DBConfig(self.__class__.__name__)

        self.title_entry = StringVar()
        self.title_entry.set(game.title)

        self.createWidgets()

    def createWidgets(self):
        win = Toplevel(self)
        self.win = win
        geometry = self.config.get('geometry', fallback=None)
        if geometry:
            win.geometry(geometry)
        win.protocol("WM_DELETE_WINDOW", self.on_closing)
        win.grid_columnconfigure(1, weight=1)
        win.title("New Game Detected")

        Label(win, text="New game: ").grid(row=0, column=0)
        title_entry = Entry(win, textvariable=self.title_entry, width=40)
        title_entry.grid(row=0, column=1, sticky=E+W)
        add_button = Button(win, text="Add", command=self.add_new)
        add_button.grid(row=0, column=2, sticky=E+W)

        games = Session.scalars(select(App).order_by(App.name)).all()
        self.app_ids = [g.id for g in games]
        Label(win, text="Existing game: ").grid(row=1, column=0)
        self.gamecombo = SearchableCombobox(
            win,
            values=["{} ({})".format(g.name, g.disambiguation) if g.disambiguation else g.name
                    for g in games])
        self.gamecombo.grid(row=1, column=1, sticky=E+W)
        existing_button = Button(win, text="Add to Existing", command=self.add_existing)
        existing_button.grid(row=1, column=2, sticky=E+W)

        Button(win, text="Always Ignore", command=self.ignore).grid(row=2, column=0)
        Button(win, text="Not Now", command=self.on_closing).grid(row=2, column=2, sticky=E+W)

        if self.game.app_ids:
            self.gamecombo.current(self.app_ids.index(self.game.app_ids[0]))
            default, action = existing_button, self.add_existing
        else:
            default, action = add_button, self.add_new
        default.config(default='active')
        default.focus_set()
        default.bind('<Return>', lambda e: action())
        title_entry.bind('<Return>', lambda e: self.add_new())

    def on_closing(self):
        self.config.set('geometry', '+' + self.win.winfo_geometry().split('+', maxsplit=1)[1])
        self.destroy()

    def add_new(self):
        name = self.title_entry.get().strip()
        if name:
            self.finish(lambda: self.parent.confirm_game(self.game, name=name))

    def add_existing(self):
        index = self.gamecombo.current()
        if index != -1:
            self.finish(lambda: self.parent.confirm_game(self.game, app_id=self.app_ids[index]))

    def ignore(self):
        def do_ignore():
            self.game.plugin.ignore_game(self.game)
            push_remote_settings()
            Session.commit()
        self.finish(do_ignore)

    def finish(self, action):
        """Perform action and close, or show an error and stay open."""
        try:
            action()
        except Exception as exc:
            logger.exception("Failed to handle new game.")
            Session.rollback()
            messagebox.showerror("Failed to save", str(exc), parent=self.win)
        else:
            self.on_closing()


class SessionNote(Frame):
    """Window for editing the session note."""

    def __init__(self, parent, session):
        Frame.__init__(self, parent)
        self.parent = parent
        self.session = session
        self.config = DBConfig(self.__class__.__name__)

        self.createWidgets()

    def createWidgets(self):
        win = Toplevel(self)
        self.win = win
        geometry = self.config.get('geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback='600x400')
        win.geometry(geometry)
        win.protocol("WM_DELETE_WINDOW", self.on_closing)
        win.title("Add note to play session")

        Label(win, text="{}, {}".format(
            self.session.user_app,
            self.session.started.strftime('%Y-%m-%d %H:%M:%S'))).pack()

        self.note_text = Text(win, width=72, height=22)
        if self.session.note:
            self.note_text.insert(END, self.session.note)
        self.note_text.pack()

        Button(win, text="Edit Note", command=self.edit_note).pack()

    def on_closing(self):
        self.config.set('geometry', self.win.winfo_geometry())
        self.destroy()

    def edit_note(self):
        try:
            Session.add(self.session)
            update_session_note(self.session, self.note_text.get(1.0, END))
            Session.commit()
        except Exception:
            logger.exception("Exception in edit_note")
        finally:
            self.on_closing()


def update_session_note(play_session, note):
    if db.IS_REMOTE:
        if not play_session.id:
            raise ValueError("Attempted to edit the note for a non-persisted session.")
        r = requests.post(
            REMOTE_BASE_URL + '/update-session-note',
            json={'play_session_id': play_session.id,
                  'note': note})
        r.raise_for_status()
    play_session.note = note


def push_remote_settings():
    """Send all settings to the remote server, if there is one."""
    if db.IS_REMOTE:
        settings = Session.scalars(select(db.Settings)).all()
        r = requests.post(
            REMOTE_BASE_URL + '/update-settings',
            json=[{'owner': s.owner, 'key': s.key, 'value': s.value}
                  for s in settings])
        r.raise_for_status()


class SettingsTab(Frame):
    """A tab grouping related settings."""

    def __init__(self, parent, settings_template):
        super().__init__(parent)
        self.parent = parent
        self.settings_template = settings_template
        self.new_values = {}

        self.createWidgets()

    def createWidgets(self):
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_columnconfigure(2, weight=0)
        for index, (key, template) in enumerate(self.settings_template.items()):
            Label(self, text=template['name']).grid(row=index, column=0)
            if template['type'] == 'list':
                text = scrolledtext.ScrolledText(self, width=60, height=template.get('lines', 3), undo=True)
                if DBConfig.getlist(*key):
                    text.insert(END, "\n".join(DBConfig.getlist(*key)))
                elif template.get('default') is not None:
                    text.insert(END, "\n".join(template.get('default')))
                self.new_values[key] = lambda text=text: list(text.get(1.0, END).splitlines())
                text.grid(row=index, column=1)
            elif template['type'] == 'bool':
                var = IntVar()
                var.set(DBConfig.get(*key, type=int, fallback=template.get('default')) or False)
                checkbutton = Checkbutton(self, variable=var)
                self.new_values[key] = lambda var=var: str(var.get())
                checkbutton.grid(row=index, column=1, sticky=W)
            else:
                var = StringVar()
                var.set(DBConfig.get(*key, fallback=template.get('default')) or '')
                entry = Entry(self, textvariable=var)
                self.new_values[key] = var.get
                entry.grid(row=index, column=1, sticky=E+W)

            if template.get('hint'):
                Button(
                    self,
                    text="?",
                    command=lambda key=key, template=template, index=index: messagebox.showinfo(
                        "Help for '{}'".format(template['name']),
                        template['hint'])).grid(row=index, column=2, sticky=E)

    def validate_settings(self):
        """Validate settings and show errors if invalid."""
        valid = True
        for key in self.new_values:
            if self.settings_template[key].get('validate'):
                try:
                    if self.settings_template[key].get('validate')(self.new_values[key]()) is False:
                        valid = False
                        messagebox.showerror(
                            "Error in {}".format(self.settings_template[key]['name']),
                            "Invalid value for {}".format(self.settings_template[key]['name']))
                except ValueError as exc:
                    valid = False
                    messagebox.showerror(
                        "Error in {}".format(self.settings_template[key]['name']),
                        "Error in {}: {}".format(key[0], str(exc)))
        return valid

    def save_settings(self):
        """Validate settings and save to DB."""
        if self.validate_settings():
            for key in self.new_values:
                if self.settings_template[key]['type'] == 'list':
                    DBConfig.delete(*key)
                    for value in self.new_values[key]():
                        DBConfig.set(*key, value, append=True)
                else:
                    DBConfig.set(*key, self.new_values[key]())


class SettingsBox(Frame):
    """Settings box containing settings tabs."""

    def __init__(self, parent):
        try:
            super().__init__(parent)
            self.parent = parent
            self.config = DBConfig(self.__class__.__name__)

            self.win = Toplevel(self)
            self.win.title("Gamest Settings")
            geometry = self.config.get('geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback=None)
            if geometry:
                self.win.geometry(geometry)

            self.notebook = ttk.Notebook(self.win)

            try:
                tab = SettingsTab(self.win, parent.settings_template)
            except Exception:
                logger.exception("Failed to build Application settings tab.")

            self.notebook.add(tab, text='Application')

            for plugin in parent.installed_plugins.values():
                if plugin.plugin.get_settings_template():
                    try:
                        tab = SettingsTab(self.win, plugin.plugin.get_settings_template())
                        self.notebook.add(tab, text=plugin.plugin.SETTINGS_TAB_NAME)
                    except Exception:
                        logger.exception("Failed to add tab for plugin %r", plugin)

            self.notebook.grid()
            Button(self.win, text="Save", command=self.save_settings).grid(sticky=E+W)
            Button(self.win, text="Cancel", command=self.on_closing).grid(sticky=E+W)

            self.win.protocol("WM_DELETE_WINDOW", self.on_closing)

        except Exception:
            logger.exception("Failed to build settings box.")
            raise

    def on_closing(self):
        self.config.set('geometry', '+' + self.win.winfo_geometry().split('+', maxsplit=1)[1])
        self.destroy()

    def save_settings(self):
        try:
            valid = True
            for tab in self.notebook.tabs():
                if not self.nametowidget(tab).validate_settings():
                    valid = False
            if valid:
                for tab in self.notebook.tabs():
                    self.nametowidget(tab).save_settings()
                push_remote_settings()
                Session.commit()
                self.parent.event_generate("<<SettingsUpdated>>")
                self.on_closing()
        except Exception as exc:
            logger.exception("Failed to save settings.")
            messagebox.showerror(
                "Failed to save settings",
                ("Failed to save settings: {}\n"
                 "\n"
                 "More information may be available in the log.").format(str(exc)))
            self.on_closing()


class Application(Frame):
    """The main application which holds all state."""

    def __init__(self, master=None, installed_plugins=None):
        Frame.__init__(self, master)
        self.RUNNING = None
        self.play_session = None
        self.started = None
        self.confirmed = None
        self.last_session_end = None
        self.new_game_boxes = {}
        self.config = DBConfig(owner='Application')

        self.installed_plugins = installed_plugins
        self.active_plugins = []
        self.session_plugins = [
            p.plugin
            for p in installed_plugins.values()
            if hasattr(p, 'plugin') and issubclass(p.plugin, plugins.GamestSessionPlugin)
        ]
        persistent_plugins = [
            p.plugin
            for p in installed_plugins.values()
            if hasattr(p, 'plugin') and issubclass(p.plugin, plugins.GamestPersistentPlugin)
        ]

        self.persistent_plugins = []
        for plugin in persistent_plugins:
            try:
                self.persistent_plugins.append(plugin(self))
                logger.debug("Plugin activated: %s", plugin.__name__)
            except Exception:
                logger.exception("Could not initialize plugin %r.", plugin)

        master.grid_columnconfigure(0, weight=1)

        self.createWidgets()

        def update_log_level(event):
            del event
            if self.config.getboolean('debug', fallback=False):
                logging.getLogger().setLevel(logging.DEBUG)
                logger.info("Log level set to DEBUG")
            else:
                logging.getLogger().setLevel(logging.INFO)
                logger.info("Log level set to INFO")

        self.bind("<<SettingsUpdated>>", update_log_level, "+")

    settings_template: Dict[Tuple[str, str], Dict[str, Union[str, bool]]] = OrderedDict()
    settings_template[('Application', 'confirm_exit')] = {
        'name': 'Confirm exit',
        'type': 'bool',
        'default': True,
        'hint': "If checked, gamest will ask for confirmation before exiting.",
    }
    settings_template[('Application', 'debug')] = {
        'name': 'Debug',
        'type': 'bool',
        'default': False,
        'hint': "Write additional debug messages to the log file.",
    }

    @staticmethod
    def do_report():
        """Create and save a playtime report."""
        filename = filedialog.asksaveasfilename(
            initialdir=DATA_DIR,
            initialfile='report.html',
            title="Save report as...",
            filetypes=(("HTML files", "*.html"),),
        )
        if filename:
            html = generate_report()
            with open(filename, 'wb') as outfile:
                outfile.write(html.encode('utf_8'))
            path = 'file://' + os.path.abspath(filename)
            webbrowser.open(path, new=2)

    def createWidgets(self):
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.running_text = StringVar()
        self.running_text.set("Now running: ")
        self.rtlabel = Label(self, textvariable=self.running_text)
        self.rtlabel.grid(row=0, column=0)
        Label(self, text="Total runtime: ").grid(row=1, column=0)
        Label(self, text="This session: ").grid(row=2, column=0)

        self.running_app = StringVar()
        self.running_app.set("Nothing")
        self.running = Label(self, textvariable=self.running_app)
        self.running.grid(row=0, column=1)

        self.time_text = StringVar()
        self.time_text.set("N/A")
        Label(self, textvariable=self.time_text).grid(row=1, column=1)

        self.elapsed_text = StringVar()
        self.elapsed_text.set("N/A")
        Label(self, textvariable=self.elapsed_text).grid(row=2, column=1)

        Button(self, text="Add Game", command=lambda: PickGame(self)).grid(row=3, column=0)
        Button(self, text="Settings", command=lambda: SettingsBox(self)).grid(row=3, column=1)
        Button(self, text="Save report", command=self.do_report).grid(row=4, column=0)
        self.note_button = Button(
            self,
            text="Edit Note",
            command=lambda: SessionNote(self, self.play_session),
            state=DISABLED)
        self.note_button.grid(row=4, column=1)
        Button(
            self,
            text="Add Time",
            command=lambda: AddTimeBox(self)).grid(row=5, column=0)
        self.manual_session_button = Button(
            self,
            text="Begin Manual Session",
            command=lambda: ManualSessionSelector(self),
            state=NORMAL)
        self.manual_session_button.grid(row=5, column=1)

        self.grid(stick=E+W)

    def discover_game(self):
        """Look for games not in the DB, and add them or prompt to add them.

        Returns a (process, UserApp) tuple if a game was added automatically.
        """
        for p in self.persistent_plugins:
            if not isinstance(p, plugins.IdentifierPlugin):
                continue
            game = p.discover_game()
            if game is None:
                continue
            if p.auto_add and len(game.app_ids) <= 1:
                try:
                    app_id = game.app_ids[0] if game.app_ids else None
                    return (game.process, self.add_discovered(game, app_id=app_id, name=game.title))
                except Exception:
                    logger.exception("Failed to add game automatically.")
                    Session.rollback()
            self.prompt_new_game(game)
        return None

    def prompt_new_game(self, game):
        key = (game.plugin.__class__.__name__, game.identifier_data)
        box = self.new_game_boxes.get(key)
        if box is not None and box.winfo_exists():
            # Relaunched while the prompt was open.
            box.game = game
        else:
            self.new_game_boxes[key] = NewGameBox(self, game)

    def add_discovered(self, game, app_id=None, name=None):
        """Create a UserApp for game, under an existing App if app_id is given."""
        plugin_name = game.plugin.__class__.__name__
        user_app = Session.scalars(
            select(UserApp).where(
                UserApp.identifier_plugin == plugin_name,
                UserApp.identifier_data == game.identifier_data)).first()
        if user_app is None:
            app = create_app(name) if app_id is None else Session.get(App, app_id)
            user_app = create_user_app(
                app,
                path=game.path,
                identifier_plugin=plugin_name,
                identifier_data=game.identifier_data)
            Session.commit()
            logger.info("Added new userapp: %r", user_app)
        game.plugin.clear_cache()
        return user_app

    def confirm_game(self, game, app_id=None, name=None):
        """Add a game the user has confirmed, and track it if it's still running."""
        user_app = self.add_discovered(game, app_id=app_id, name=name)
        if self.RUNNING is None and game.process.is_running():
            started = datetime.datetime.fromtimestamp(game.started, tz=datetime.UTC)
            if self.last_session_end:
                # Don't count time already attributed to another game.
                started = max(started, self.last_session_end)
            self.confirmed = (game.process, user_app, started)

    def run(self):
        """Check for a new game every five seconds.

        This method runs when no game is currently being tracked.
        """
        try:
            started = None
            if self.RUNNING is None and self.confirmed is not None:
                process, user_app, confirmed_start = self.confirmed
                if process.is_running():
                    self.RUNNING = (process, user_app)
                    started = confirmed_start
            self.confirmed = None
            if self.RUNNING is None:
                for p in appli.persistent_plugins:
                    if isinstance(p, plugins.IdentifierPlugin):
                        self.RUNNING = p.identify_game()
                        if self.RUNNING is not None:
                            break
            if self.RUNNING is None:
                self.RUNNING = self.discover_game()
            if self.RUNNING is not None:
                logger.debug("self.RUNNING is not None")
                self.manual_session_button.config(state=DISABLED)
                self.rtlabel.config(fg='green')
                self.RUNNING = (self.RUNNING[0], Session.merge(self.RUNNING[1]))
                self.play_session = begin_session(self.RUNNING[1].app_id, self.RUNNING[1].id, started)
                self.started = self.play_session.started
                for plugin in self.session_plugins:
                    try:
                        self.active_plugins.append(plugin(self))
                        logger.debug("Plugin activated: %s", plugin.__name__)
                    except plugins.UnsupportedAppError:
                        pass
                    except Exception:
                        logger.exception("Failed to initialize session plugin %r.", plugin)
                self.event_generate("<<GameStart{}>>".format(self.play_session.id))
                logger.debug("Now running %s", self.RUNNING[1].app.name)
                self.running_text.set("Now running: ")
                self.running_app.set(
                    "{} (#{})".format(
                        self.RUNNING[1].app.name,
                        self.RUNNING[1].id))
                self.time_text.set(
                    "{}".format(
                        format_time(self.RUNNING[1].app.runtime)))
                self.elapsed_text.set(format_time(0))
            if self.RUNNING is None:
                root.after(5000, self.run)
                self.manual_session_button.config(state=NORMAL)
            else:
                root.after(5000, self.wait)
        except Exception:
            logger.exception("Mysterious error")
            root.after(5000, self.run)
        finally:
            root.update()
            Session.commit()

    def wait(self):
        """Update running game state every 5 seconds.

        This method runs when a game is currently being tracked.
        """
        try:
            if self.RUNNING[0].is_running():
                try:
                    elapsed = int((datetime.datetime.now(tz=datetime.UTC) - self.started.replace(tzinfo=datetime.UTC)).total_seconds())
                    update_session(self.play_session, elapsed)
                    self.note_button.config(state=NORMAL)
                    self.time_text.set(format_time(self.RUNNING[1].app.runtime))
                    self.elapsed_text.set(format_time(elapsed))
                except Exception:
                    logger.exception("Failure in running branch")
            else:
                self.RUNNING = None
                self.last_session_end = datetime.datetime.now(tz=datetime.UTC)
                try:
                    self.rtlabel.config(fg='black')
                    elapsed = int((datetime.datetime.now(tz=datetime.UTC) - self.started.replace(tzinfo=datetime.UTC)).total_seconds())
                    self.running_text.set("Last running: ")
                    end_session(self.play_session, elapsed)
                except Exception:
                    logger.exception("Failure in not running branch")
                finally:
                    self.manual_session_button.config(state=NORMAL)
                    self.event_generate("<<GameEnd{}>>".format(self.play_session.id))
                    self.active_plugins = []
                    self.unbind("<<GameStart{}>>".format(self.play_session.id))
                    self.unbind("<<GameEnd{}>>".format(self.play_session.id))
        except Exception:
            self.RUNNING = None
            logger.exception("Failure with is_running(), probably")
        finally:
            root.update()
            if self.RUNNING:
                root.after(5000, self.wait)
            else:
                root.after(5000, self.run)
            Session.commit()


def begin_session(app_id, user_app_id, started=None):
    """Begin a session, backdated to started if given.

    The remote server sets its own start time, so started is ignored there.
    """
    if db.IS_REMOTE:
        r = requests.post(
            REMOTE_BASE_URL + '/start',
            json={'app_id': app_id,
                  'user_app_id': user_app_id})
        r.raise_for_status()
        d = r.json()
        play_session = PlaySession(
            id=d['play_session_id'],
            user_app_id=user_app_id,
            started=datetime.datetime.fromtimestamp(d['started']).astimezone(datetime.UTC))
    else:
        play_session = PlaySession(
            user_app_id=user_app_id,
            started=started or datetime.datetime.now(tz=datetime.UTC))
    Session.add(play_session)
    Session.flush()
    return play_session


def update_session(play_session, elapsed):
    play_session.duration = elapsed


def end_session(play_session, elapsed):
    if db.IS_REMOTE:
        r = requests.post(
            REMOTE_BASE_URL + '/stop',
            json={'play_session_id': play_session.id})
        r.raise_for_status()
        d = r.json()
        play_session.duration = d['duration']
    else:
        play_session.duration = elapsed


def create_app(name, disambiguation=None):
    if db.IS_REMOTE:
        r = requests.post(
            REMOTE_BASE_URL + '/create-app',
            json={
                'name': name,
                'disambiguation': disambiguation,
            })
        r.raise_for_status()
        d = r.json()
        app = db.App(
            id=d['app_id'],
            name=name,
            disambiguation=disambiguation)
    else:
        app = db.App(
            name=name,
            disambiguation=disambiguation)
    Session.add(app)
    Session.flush()
    return app


def create_user_app(app, note=None, path=None, identifier_plugin=None, identifier_data=None, initial_runtime=0, window_text=None):
    if db.IS_REMOTE:
        r = requests.post(
            REMOTE_BASE_URL + '/create-user-app',
            json={
                'app_id': app.id,
                'note': note,
                'path': path,
                'identifier_plugin': identifier_plugin,
                'identifier_data': identifier_data,
                'initial_runtime': initial_runtime,
                'window_text': window_text,
            })
        r.raise_for_status()
        d = r.json()
        uapp = db.UserApp(
            id=d['user_app_id'],
            app=app,
            note=note,
            path=path,
            identifier_plugin=identifier_plugin,
            identifier_data=identifier_data,
            initial_runtime=initial_runtime,
            window_text=window_text)
    else:
        uapp = db.UserApp(
            app=app,
            note=note,
            path=path,
            identifier_plugin=identifier_plugin,
            identifier_data=identifier_data,
            initial_runtime=initial_runtime,
            window_text=window_text)
    Session.add(uapp)
    Session.flush()
    return uapp

def load_remote_db(base_url):
    session = db.Session()
    if session.scalar(select(func.count()).select_from(db.App)):
        logger.error("Data exists in DB! No!")
        raise ValueError("Tried to load data to non-empty DB.")
    logger.error("Loading remote DB: %r.", base_url)
    r = requests.get(base_url + '/fetch-remote-db', timeout=5)
    r.raise_for_status()
    d = r.json()
    for a in d['apps']:
        session.add(db.App(
            id=a['id'],
            name=a['name'],
            disambiguation=a['disambiguation']))
    for ua in d['user_apps']:
        session.add(db.UserApp(
            id=ua['id'],
            app_id=ua['app_id'],
            note=ua['note'],
            path=ua['path'],
            identifier_plugin=ua['identifier_plugin'],
            identifier_data=ua['identifier_data'],
            initial_runtime=ua['initial_runtime'],
            window_text=ua['window_text']))
    for s in d['play_sessions']:
        session.add(db.PlaySession(
            id=s['id'],
            user_app_id=s['user_app_id'],
            started=datetime.datetime.fromtimestamp(s['started']),
            duration=s['duration'],
            note=s['note']))
    session.execute(delete(db.Settings))
    for s in d['settings']:
        session.add(db.Settings(
            id=s['id'],
            owner=s['owner'],
            key=s['key'],
            value=s['value']))
    session.flush()
    logger.error('Done. DB now contains %r Apps, %r UserApps, and %r PlaySessions.',
                 session.scalar(select(func.count()).select_from(db.App)),
                 session.scalar(select(func.count()).select_from(db.UserApp)),
                 session.scalar(select(func.count()).select_from(db.PlaySession)))
    session.commit()



def main():
    if DBConfig.getboolean('Application', 'debug', fallback=False):
        logging.getLogger().setLevel(logging.DEBUG)
    if platform.system() == 'Windows' and not ctypes.windll.shell32.IsUserAnAdmin():
        # restart as administrator
        sys.exit(
            ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                sys.argv[0],
                ' '.join(sys.argv[1:]), None, 1))

    logger.info("Starting gamest %s", __version__)

    if db.IS_REMOTE:
        logger.info("Starting in remote mode.")
        load_remote_db(REMOTE_BASE_URL)

    global root
    global appli
    root = Tk()
    root.wm_title("Gamest")
    geometry = DBConfig.get('Application', 'geometry'+('-REMOTE' if db.IS_REMOTE else ''), fallback='400x150')
    root.geometry(geometry)

    installed_plugins = {
        name: importlib.import_module(name)
        for finder, name, ispkg
        in pkgutil.iter_modules(gamest_plugins.__path__, gamest_plugins.__name__ + ".")
    }

    logger.debug("Plugins found: %s", list(installed_plugins.keys()))

    appli = Application(master=root, installed_plugins=installed_plugins)
    icon = PhotoImage("icon", data=resources.files('gamest').joinpath('icon.png').read_bytes())
    appli.tk.call('wm', 'iconphoto', root._w, icon)
    root.after(1000, appli.run)

    def on_closing():
        if (DBConfig.getboolean('Application', 'confirm_exit', fallback=True) is False or
                messagebox.askokcancel("Quit", "Do you want to quit?")):
            if appli.RUNNING is not None:
                logger.debug("appli.RUNNING is not None")
                try:
                    if appli.RUNNING[0].is_running():
                        elapsed = int((datetime.datetime.now(tz=datetime.UTC) - appli.started.replace(tzinfo=datetime.UTC)).total_seconds())
                        appli.play_session.duration = elapsed
                        Session.commit()
                except Exception:
                    logger.exception("Failed is_running check on shutdown")
            for plugin in set().union(appli.persistent_plugins, appli.active_plugins):
                if hasattr(plugin, 'cleanup'):
                    try:
                        plugin.cleanup()
                    except NotImplementedError:
                        continue
                    except Exception:
                        logger.exception("Exception cleaning up %s", plugin.__class__.__name__)
            DBConfig.set('Application', 'geometry', root.winfo_geometry())
            logger.debug("Committing and quitting.")
            Session.commit()
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)
    appli.mainloop()


if __name__ == '__main__':
    main()
