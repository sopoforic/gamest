# Gamest

Gamest is a tool for keeping a record of time spent playing video games.

## Installation

Use pip to install gamest:

```
pip install gamest
```

Gamest may be launched by calling `gamest` from the command line. The executable
`gamest.exe` is located in python's `Scripts` folder, so a shortcut may be
placed wherever is convenient.

## Configuration

Out of the box, gamest will track runtime of desired apps. To add an app to be
tracked, start the app, then click 'Add Game', choose the app from the list,
and click 'Add Game' to select it. In most cases, no advanced settings will be
required, so click 'Add Game' to finish adding the app to the database. In the
future, the app will be automatically detected whenever it is running.

Installed Steam games are detected when they are run. Gamest will offer to add
each new game, add it to an existing game, or always ignore it. To add new games
without being asked, enable 'Add games automatically' in the Steam settings.

Gamest may be configured by clicking the 'Settings' button on the program
window. Any installed plugins may be configured in the same way.

## Web server (experimental)

The `web` extra includes a small web server that keeps the database in one
place for several machines, and has a page for starting and stopping sessions
by hand. It is an experimental extra and not ready for production use.

**Don't expose it to the internet.** It has no authentication: anyone who can
reach it can read and change the whole database, including plugin settings.
Run it only on a network you trust.

```
pip install 'gamest[web]'
gunicorn -b 0.0.0.0:8000 gamest_web.app:app
```

Or build the image with `make web` and run it with a volume mounted at
`/root/.local/share/gamest`, where the database is kept.

To point gamest at the server, set these environment variables before
starting it:

```
export GAMEST_REMOTE=true
export GAMEST_REMOTE_BASE_URL=http://server:8000
```

## License

Copyright (C) 2018  Tracy Poff

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

## Credits

* Icon: clipboard by Naveen from the Noun Project
