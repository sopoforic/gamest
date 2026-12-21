# Changelog

## [Unreleased]

## [4.3.0] - 2026-12-20

### Added

* An experimental web server for remote mode, installed with the `web` extra (`pip install 'gamest[web]'`). It has no authentication, so run it only on a trusted network.

### Fixed

* In remote mode, sessions for detected Steam games now begin when the game started, rather than when the game was confirmed.
* In remote mode, past sessions loaded from the server no longer have their start times shifted by the local UTC offset.

## [4.2.0] - 2026-12-16

### Added

* Running Steam games are detected automatically, using their titles from Steam. By default, gamest asks whether to add a new game, add it to an existing game, or always ignore it. Games can instead be added without asking by enabling 'Add games automatically' in the Steam settings.

### Changed

* Python 3.11 or later is now declared as required (4.1.12 already needed it, but didn't say so).

### Fixed

* Gamest no longer depends on `pkg_resources`, which newer versions of setuptools have removed, so it starts on current Python installations.
* Uncaught exceptions are written to the log again. On Python 3.10 and later, the handler itself failed, so nothing was logged.

## [4.1.12] - 2026-05-21

### Changed

* Upgraded from SQLAlchemy 1.4 to 2.x.
* Added more default ignored process names.

## [4.1.11] - 2026-05-20

### Changed

* Slow operations in `identify_game` and candidate listing are now deferred, reducing unnecessary work when no match is found early.
* Already-checked processes are cached so they are not re-examined unless the process list changes.

### Fixed

* Guard against null fields returned by psutil when iterating processes.
* Username comparison now strips any Windows domain prefix and uses exact equality, preventing false matches against users whose names are a suffix of another's.

## [4.1.10] - 2026-05-20

### Fixed

* Plugin subpackages were missing from the PyPI distribution due to a packaging oversight. Switched to `find_namespace_packages` so they are correctly included.

## [4.1.9] - 2026-05-20

### Added

* Basic test suite.
* DB path can now be overridden via the `GAMEST_DB` environment variable.

### Changed

* Updated dependencies (pinned SQLAlchemy ~=1.4, psutil ~=7.2). On Windows 11, the previous version of psutil caused gamest to freeze for an extended period every few seconds while listing processes; this update resolves that.

## [4.0.1] - 2022-03-07

### Changed

* Added some logging.

## [4.0.0] - 2022-03-04

### Changed

* Removed unused DB columns.
* Now the report shows games with only initial_runtime.

## [3.0.4] - 2021-05-13

### Changed

* Fixed icon.

## [3.0.3] - 2021-05-13

### Changed

* Added icon.

## [3.0.2] - 2021-05-12

### Fixed

* Candidate listing and identification treated usernames differently, causing detection failure on Windows.

## [3.0.1] - 2021-05-12

### Changed

* Updated dependencies.

## [3.0.0] - 2021-05-12

### Changed

* Now game detection is done using plugins.
* Window titles are no longer supported for identification.

## [2.0.6] - 2020-02-24

### Fixed

* Attempt to avoid emitting SQL during commits.

## [2.0.5] - 2020-02-24

### Fixed

* Fix error in setup.py.

## [2.0.4] - 2020-02-24

### Changed

* Updated dependencies.

### Fixed

* No longer die when a process vanishes while it's being identified.

## [2.0.3] - 2019-05-06

### Changed

* Updated dependencies.

## [2.0.2] - 2018-08-07

### Fixed

* GameReporterPlugins now report during gameplay even if send_begin is off.

## [2.0.1] - 2018-08-07

### Fixed

* The add game list now populates correctly.

## [2.0.0] - 2018-07-30

### Added

* Plugins settings may now be configured in-app by clicking the 'Settings'
    button.

## [1.2.4] - 2018-07-28

### Fixed

* Beginning manual sessions of games that have previous manual sessions now
    works as expected.

## [1.2.3] - 2018-07-28

### Changed

* Now a game can be selected in the "Add Time" and "Begin Manual Session"
    windows using the keyboard.

## [1.2.2] - 2018-07-25

### Added

* Now settings can be stored in the database.
* Now the windows will remember their positions.

### Fixed

* The default interval for GameReporter plugins has been corrected to one hour
    from thirty minutes.
* Closing the manual session window now correctly ends the session.

### Changed

* Commit sessions no matter how long they are.

## [1.2.1] - 2018-07-24

### Added

* GameReporter plugins now accept `send_begin` and `send_end` options to decide
    whether to send a report when the game begins or ends.
* The main window now displays the running UserApp ID, which may be used in
    plugin configuration.
* GameReporter plugins can now accept multiple UserApp IDs.

### Fixed

* Saving an HTML report now prompts the user for a location, rather than placing
    the report in the working directory.

## [1.2.0] - 2018-07-24

### Added

* Added session status updates. By default, game reporter plugins will add their
    periodic updates to the database, and HTML reports will include them with
    the session notes.

## [1.1.0] - 2018-07-24

### Changed

* Sample configs are now written when the plugin is first detected, rather than
    when it is first activated.

## [1.0.11] - 2018-07-23

### Fixed

* Fixed missing imports that caused breakage when configs did not exist.

## [1.0.10] - 2018-07-23 [YANKED]

## [1.0.9] - 2018-07-23 [YANKED]

### Fixed

* Plugins no longer bind to events when they are not fully initialized.

## [1.0.8] - 2018-07-23 [YANKED]

### Fixed

* Events no longer get ignored when multiple plugins are installed. This was due
    to confusing documentation on Tk's unbind method. The relevant python bug is
    <https://bugs.python.org/issue31485>.

## [1.0.7] - 2018-07-22 [YANKED]

### Changed

* Improvements to logging and configuration handling.

## [1.0.6] - 2018-07-22

### Changed

* Now plugins each have their own config files. If available, a sample config
    file will be written for each plugin.
* The session notifier now accepts a `send_end` option to control when to send
    a notification when a game session ends.

## [1.0.5] - 2018-07-22

### Added

* Usage instructions added to readme.

### Changed

* Log to a subdirectory, rather than the main data directory.

## [1.0.4] - 2018-07-22

### Fixed

* The gamest_plugins namespace package should work properly, now.
* Restarting as administrator should work correctly, now.

[Unreleased]: https://github.com/sopoforic/gamest/compare/v4.3.0...HEAD
[4.3.0]: https://github.com/sopoforic/gamest/compare/v4.2.0...v4.3.0
[4.2.0]: https://github.com/sopoforic/gamest/compare/v4.1.12...v4.2.0
[4.1.12]: https://github.com/sopoforic/gamest/compare/v4.1.11...v4.1.12
[4.1.11]: https://github.com/sopoforic/gamest/compare/v4.1.10...v4.1.11
[4.1.10]: https://github.com/sopoforic/gamest/compare/v4.1.9...v4.1.10
[4.1.9]: https://github.com/sopoforic/gamest/compare/v4.0.1...v4.1.9
[4.0.1]: https://github.com/sopoforic/gamest/compare/v4.0.0...v4.0.1
[4.0.0]: https://github.com/sopoforic/gamest/compare/v3.0.4...v4.0.0
[3.0.4]: https://github.com/sopoforic/gamest/compare/v3.0.3...v3.0.4
[3.0.3]: https://github.com/sopoforic/gamest/compare/v3.0.2...v3.0.3
[3.0.2]: https://github.com/sopoforic/gamest/compare/v3.0.1...v3.0.2
[3.0.1]: https://github.com/sopoforic/gamest/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/sopoforic/gamest/compare/v2.0.6...v3.0.0
[2.0.6]: https://github.com/sopoforic/gamest/compare/v2.0.5...v2.0.6
[2.0.5]: https://github.com/sopoforic/gamest/compare/v2.0.4...v2.0.5
[2.0.4]: https://github.com/sopoforic/gamest/compare/v2.0.3...v2.0.4
[2.0.3]: https://github.com/sopoforic/gamest/compare/v2.0.2...v2.0.3
[2.0.2]: https://github.com/sopoforic/gamest/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/sopoforic/gamest/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/sopoforic/gamest/compare/v1.2.4...v2.0.0
[1.2.4]: https://github.com/sopoforic/gamest/compare/v1.2.3...v1.2.4
[1.2.3]: https://github.com/sopoforic/gamest/compare/v1.2.2...v1.2.3
[1.2.2]: https://github.com/sopoforic/gamest/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/sopoforic/gamest/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/sopoforic/gamest/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/sopoforic/gamest/compare/v1.0.11...v1.1.0
[1.0.11]: https://github.com/sopoforic/gamest/compare/v1.0.10...v1.0.11
[1.0.10]: https://github.com/sopoforic/gamest/compare/v1.0.9...v1.0.10
[1.0.9]: https://github.com/sopoforic/gamest/compare/v1.0.8...v1.0.9
[1.0.8]: https://github.com/sopoforic/gamest/compare/v1.0.7...v1.0.8
[1.0.7]: https://github.com/sopoforic/gamest/compare/v1.0.6...v1.0.7
[1.0.6]: https://github.com/sopoforic/gamest/compare/v1.0.5...v1.0.6
[1.0.5]: https://github.com/sopoforic/gamest/compare/v1.0.4...v1.0.5
[1.0.4]: https://github.com/sopoforic/gamest/compare/v1.0.3...v1.0.4
