# Changelog

All notable changes to this project will be documented in this file following
the [Keep a Changelog](https://keepachangelog.com/) format.


## [Unreleased]

### Changed

- Runtime floor raised: `lib_layered_config>=9.2.0`.

## [1.13.1] - 2026-12-13

### Changed

- JSON is read and written with pydantic-core (through the existing `pydantic` dependency) on
  every interpreter, free-threaded 3.14t and 3.15t included: `--set` values, JSON registry files
  (import, export, `JsonBackend`) and the values the SQLite backend stores. orjson is no longer a
  dependency: it ships no free-threaded build and carries four unpatched advisories
  (PYSEC-2026-4403 to 4406). The files keep their layout (two-space indent). A registry nested
  deeper than pydantic-core's own limits (about 200 levels to read; 98 to write on Windows, 254 on
  Linux) is read or written with the standard library instead, in the same layout.
- Runtime floors raised: `lib_layered_config>=9.1.0` and `lib_log_rich>=8.3.1`, the releases
  that dropped orjson too.
- A `--set` value holding a byte that is not valid UTF-8 (on POSIX it reaches Python as a lone
  surrogate) is kept as the text given, as with orjson; pydantic-core alone raised `TypeError` for
  it and the command failed.

## [1.13.0] - 2026-12-11

### Changed

- Brought back the `orjson` dependency and removed the stdlib JSON codec 1.12.0 added. The orjson
  3.13.0 advisories (PYSEC-2026-4403 to 4406) are listed in `[tool.pip-audit] ignore-vulns` until a
  fixed orjson ships, and `orjson` is exempt from the dependency cooldown so the fix is picked up at
  once.

## [1.12.0] - 2026-12-11

### Changed

- Dropped the `orjson` dependency (its 3.13.0 release has open advisories with no fixed version).
  JSON is now written and read by a small stdlib codec, `fake_winreg.adapters.json_codec`, that
  keeps orjson's output byte for byte: snapshot files from `JsonBackend.save` and `export_json`
  (two-space indent, UTF-8 text), the SQLite value column (compact JSON), and the same refusals,
  still as `TypeError` (an integer outside the 64-bit range, text with a lone surrogate). Snapshot
  files, the SQLite value column and `--set` values are read with orjson's rules too: a byte order
  mark, invalid UTF-8, `NaN` / `Infinity` and `1e400` are refused, an integer past 64 bits becomes
  a float. Only the wording of a read refusal differs; it is still a `json.JSONDecodeError`.
- Raised the minimum versions of `lib_layered_config` to 9.0.4 and `pydantic` to 2.14.4.

## [1.11.0] - 2026-11-24

### Added

- `SqliteBackend.bulk()`: a context manager that commits every write inside it once at the end and
  rolls back if the block raises. Nested blocks are savepoints, so a failure caught by the outer
  block undoes only the inner block's writes. Writes outside a block still commit one by one.
  When SQLite itself rolls back the whole transaction (for example SQLITE_FULL on a key insert),
  the original error propagates, and every later write, new inner block and the end of the
  outermost block raise `sqlite3.OperationalError` instead of committing what is left.
- `copy_backend(source, target)` in `fake_winreg.adapters.persistence`: copies every key and value
  from one backend into another and returns the key count.
- `get_backend()`: returns the active backend, the counterpart of `use_backend()`.
- `RegistryBackend.subkey_name_at(key, index)` and `value_at(key, index)`: one subkey name or value
  by position, with list indexing rules (a negative index counts from the end, `IndexError` past
  either end).
- `RegistryFormat` enum and the `ValueEntry` / `KeyInfo` records (`domain.types`).
- `ChildMap.get_or_add(name, child)`: an atomic insert-if-absent on a key's `subkeys` / `values`.

### Changed

- Runtime dependency floor raised: `lib_layered_config>=8.1.0` -> `>=9.0.3`.
- A backend of your own passed to `use_backend()` must now implement `subkey_name_at` and
  `value_at`; `EnumKey` and `EnumValue` call them instead of listing every subkey or value on each
  call. The three shipped backends implement them.
- `RegistryBackend.enum_values()` returns `ValueEntry` records and `query_info()` a `KeyInfo`
  record. Both are named tuples, so code that unpacks them positionally keeps working.
  `EnumValue` and `QueryInfoKey` still return plain tuples, as `winreg` does.
- `hive_name_hashed_by_int` is read-only (a mapping proxy); writing to it raises `TypeError`.
  Before, a write silently changed the hives of every backend. The reverse table is
  `hive_int_by_name`.
- `FakeRegistryKey.subkeys` and `.values` are read-only properties holding a `ChildMap` (a
  `MutableMapping`, not a `dict`). Their contents can still be changed; the attributes cannot be
  rebound.
- `domain.serialization`: `populate_key_from_dict(key, data, full_key, parent)` is replaced by
  `parse_key_document(document)` plus `populate_key(key, record, *, full_key, parent)`, and
  `_encode_value` is public as `encode_value`. One lenient parser now reads every JSON registry
  document (`JsonBackend`, `import_json`, `LoadKey`) and accepts the same malformed shapes as
  before. A top-level document that is not an object raises `AttributeError` with the message
  "a registry document must be a JSON object, got list" instead of Python's attribute message.
- `fake_winreg.adapters.cli.CLICK_CONTEXT_SETTINGS` is replaced by `click_context_settings()`,
  which returns a new dict per command, because rich-click updates a command's settings dict in
  place. `nest_overrides()` returns only the nested tree.
- Value type checks compare exact types instead of type names, so a user class that happens to be
  named `str`, `int`, `list`, `bytes` or `NoneType` is refused. `bool` is still refused for
  `REG_DWORD` and `REG_QWORD`.
- `reg` CLI, two faults at once: `create-key HKEY_BOGUS` and `delete-key HKEY_BOGUS` report
  "Unknown hive" instead of "Cannot create a root hive key", and `set` with an unknown `--type`
  and missing DATA reports the type. Single-fault messages are unchanged.
- `.reg` decoding errors report the position within the block being decoded (the file is decoded
  about 8 KiB at a time) instead of within the whole file. As before, nothing is imported from a
  file that does not decode.
- `convert_registry` with an unknown extension lists `.sqlite3` among the supported extensions
  ("Supported extensions: .db, .sqlite, .sqlite3, .json, .reg"); it was accepted but not listed.
- `convert_registry` with a directory as source raises `IsADirectoryError` for every format (exit 21
  through the CLI on Linux and macOS). A `.db`, `.sqlite` or `.sqlite3` directory used to raise
  `sqlite3.OperationalError: unable to open database file` (exit 1).
- `export_reg` over an existing file whose write fails partway (a full disk) raises an `OSError`
  with the original errno whose message names a temp file holding the complete export; the file
  is kept. Before, the export was lost and the error was the bare OS message.
- `export-demo-registries --help` names Windows 11 too.

### Performance

- SQLite: an index on `parent_path` is created on open, also for existing databases. Walking a
  2058-key tree went from 0.16-0.46 s to 0.006 s. `convert_registry` imports into SQLite inside one
  transaction: `.reg` to SQLite went from 2.3 s to 0.03-0.06 s, SQLite to SQLite from 2.3 s to
  0.03 s (2000 keys and 2000 values, three interleaved runs each).
- `EnumKey` / `EnumValue` over every index of a key take linear instead of quadratic time:
  16000 subkeys and values take 0.011 s instead of 78.7 s.
- `.reg` import and export stream line by line. Peak memory for an 80000-key, 46 MB file fell from
  146 MiB to about 6 MiB for export and from 87 MiB to 0 for import; the output bytes are unchanged.
  The import reads the file twice, once to check that it decodes and once to import it.
- `.reg` encoding detection reads 2 bytes instead of the whole file.

### Fixed

- `.reg` round trip of a `REG_SZ` value containing `\x0b`, `\x0c`, `\x1c`-`\x1e`, `\x85`, U+2028 or
  U+2029: the import split the line there and truncated the value.
- `convert_registry` with a missing `.db`, `.sqlite` or `.json` source created an empty database
  (or read an empty registry), reported success with 7 keys and exited 0. It now raises
  `FileNotFoundError` (exit 2 through the CLI) and creates no file, as a missing `.reg` source
  already did.
- A `convert_registry` into an existing `.db` that fails partway (bad hex, undecodable bytes) left
  the keys before the failure committed; the target is now unchanged.
- An `import_json` or `LoadKey` with a bad `_base64` payload no longer leaves a partial import:
  the document is checked before anything is written.
- SQLite connections opened by `convert_registry`, `export-demo-registries` and the `reg` CLI are
  closed when an error occurs.
- `export_reg(encoding="utf_16_le")` (and other spellings with an underscore, such as `UTF_16_LE`)
  writes UTF-16 LE with a BOM, as `"utf-16-le"` does. It wrote no BOM, which regedit cannot read.
  The codec aliases `utf_16` and `u16` now also always write little-endian with a BOM; on a
  big-endian host they used to write that host's byte order.
- A registry shared between threads: a value or key being created is no longer visible to a
  concurrent `EnumValue` / `EnumKey` before it is filled in (it showed as a value named `''`
  holding `None`), and `EnumValue` reports WinError 259 instead of raising `KeyError` when a value
  is deleted during the lookup. Writes take a lock, which costs about 10% on write-heavy loops.

### Removed

- Doctest stubs in six click command docstrings, which pytest never collected and which could not
  have passed. The checks they described are real tests.

## [1.10.5] - 2026-11-18

### Changed

- `lib_layered_config>=8.1.0`: `DeployAction` (and `DeployResult`) are imported from the package
  root instead of the `lib_layered_config.examples` shim, which lib_layered_config 9.0.0 removes.

## [1.10.4] - 2026-11-12

### Changed

- lib_log_rich floor raised to 8.2.0, which backs off from an unreachable Graylog instead of
  stalling the logging queue.

### Fixed

- A failure while shutting down logging no longer replaces the command's result: `main()` used to
  end in a `RuntimeError` traceback ("Queue worker failed to stop within the allotted timeout") when a
  log sink such as an unreachable Graylog stalled lib_log_rich's queue, losing the exit code of a
  finished command. It now prints one warning on stderr and keeps the exit code.
- `display_config` takes its `output_format` as the plain value too (`"json"`), as an untyped caller passes it, instead of failing with `AttributeError: 'str' object has no attribute 'value'`.
- `notebooks/Quickstart.ipynb` installs the checkout it runs in, so CI's "Execute notebooks" job
  tests the commit under test. It used to install `git+https://github.com/...` every time, which is
  the pushed default branch, so a pull request's notebook run tested the code already there.
  Outside a checkout (a downloaded notebook) it still installs from GitHub.

- `logdemo` refuses a `LOG_*` variable lib_log_rich refuses (`LOG_CONSOLE_LEVEL=bogus`) with exit 78
  and lib_log_rich's own line, as `config` does. The demo reads the variables itself, so its
  `ValueError` reached `main()` and exited with the OS errno (22 on POSIX, 87 on Windows).
- The test suite no longer reads the app and host configuration layers of the machine it runs on.
  An autouse fixture points lib_layered_config's three app-root variables (`LIB_LAYERED_CONFIG_ETC`,
  `_MAC_APP_ROOT`, `_PROGRAMDATA`) at an empty directory under `tmp_path`, so a system-wide deploy
  (for example a `/etc/xdg/<slug>/config.d/99-*.toml`) can no longer fail tests locally while CI stays
  green. The subprocess tests in `test_logging_dotenv_isolation.py` dropped every
  `LIB_LAYERED_CONFIG*` variable and so read the real system layers; they now keep the redirect.
- `logdemo` works with lib_log_rich 7.0, which takes a `ConsoleTheme` member rather than a string
  (it failed with `AttributeError: 'str' object has no attribute 'value'`). `--theme` offers
  lib_log_rich's own theme list, so an unknown name is a usage error (exit 2) instead of the
  library's `ValueError` reaching `main()`, whose exit code was the OS errno (22 on POSIX, 87 on
  Windows).
- The test suite no longer reads the developer's own user configuration layer. A new autouse fixture,
  `user_layer_in_tmp_path`, points the user layer (`XDG_CONFIG_HOME`, `LIB_LAYERED_CONFIG_MAC_HOME_ROOT`,
  `_APPDATA`, `_LOCALAPPDATA`) at an empty directory under `tmp_path`; it leaves `HOME` alone, because
  git and uv read it.
- The doctests under `src/` no longer run against the machine's configuration layers: a fixture in
  `tests/conftest.py` never reaches them. The two layer redirects now live in a rootdir `conftest.py`,
  their variable lists in `tests/layer_roots.py`; pyproject sets `testpaths` to include `src` and
  `tests` (which keeps the root `conftest.py` out of doctest collection), adds `tests` to `pythonpath`
  and pyright's `extraPaths`, and gives pyright an execution environment rooted at `tests/`. A test
  checks that every doctest collected from `src/` gets both redirects.
- Three `config` display tests in `tests/test_cli_config.py` compare the shown SMTP hosts exactly
  (the parsed JSON value, or the whole `smtp_hosts = [...]` line) instead of searching the output for
  a host substring, which also matched `xsmtp.test.com:5870`. The substring form was what CodeQL
  flagged as `py/incomplete-url-substring-sanitization`.

## [1.10.3] - 2026-10-15

### Fixed

- The source distribution ships only the package, its tests, its docs, `README.md`, `LICENSE`,
  `CHANGELOG.md` and `pyproject.toml` (an include list). Earlier sdists also carried every other
  root file and, in a local build, anything hidden only through `.git/info/exclude` or a nested
  `.gitignore`. `tests/test_packaging.py` builds the sdist and wheel and checks both; `hatchling`
  joins the dev extra for it.

### Changed

- Ruff selects `C90` (mccabe), so a function over cyclomatic complexity 10, the house hard limit,
  now fails `make test`; before, nothing enforced it.

### Tests

- The `os_windows`, `os_macos`, `os_linux` and `os_posix` markers now skip a test off its platform
  (`pytest_runtest_setup` in `tests/conftest.py`); registered in `pyproject.toml` alone they skipped
  nothing, so a test trusting its marker ran everywhere. `tests/test_platform_markers.py` pins it.

## [1.10.2] - 2026-10-12

### Added
- Python 3.15 is a supported version: declared in the classifiers, so CI and `make test-all` run it.
- `uv.lock` is committed, and `[tool.uv] exclude-newer` sets a cooldown that keeps releases younger
  than it out of the lock. CI installs exactly the locked tree on push and pull request; the nightly
  scheduled run still resolves afresh to catch upstream breakage early.

### Changed
- The install section explains why installing with uv protects against supply-chain attacks and why
  a plain `pip install` from PyPI does not.

## [1.10.1] - 2026-10-12

### Fixed
- **A digit-only `.env` value no longer stops logging setup.** lib_layered_config 7.1 reads an
  unquoted `.env` or environment value that spells a number losslessly as an int, so
  `LIB_LOG_RICH__SERVICE=4711` reached `LoggingConfigModel` as `4711` and was refused with
  `Input should be a valid string`. The model now turns such a number back into the text the
  operator wrote; a value that is not a scalar is still refused.

## [1.10.0] - 2026-10-08

### Changed
- **Requires lib_layered_config 7.0.1.** An unquoted `.env` value now converts like the
  environment layer, so `ENABLED=false` arrives as the boolean `false` rather than the string
  `"false"`, a `.env` or TOML file that is not UTF-8 is reported as a configuration error naming
  the file, and `deploy_config` reads the permission settings itself; the fixes below rely on
  all three.
- **`click` is a declared dependency.** The package imports it directly (`adapters/cli/main.py`,
  `commands/config.py`) but only had it through rich-click. A new test fails when a runtime import
  is missing from `[project].dependencies`.

### Fixed
- **`build_testing()` can run a command.** The in-memory logging initializer was a no-op while
  `info`, `config`, `config-deploy`, `convert` and `export-demo-registries` bind job context onto
  the lib_log_rich runtime, so any of them under the testing composition raised
  `RuntimeError('lib_log_rich.init() must be called before using the logging API')`. It now
  starts a quiet runtime (no journald, event log, Graylog or queue; console at ERROR; no `.env`
  loading).
- **Tests no longer pass or fail by order.** An autouse fixture shuts the lib_log_rich runtime
  down and restores the root logger's handlers, level and propagate flag after every test;
  `test_cli_convert_command` had passed only because an earlier test left a runtime running, and
  now runs `convert` through the root group. The conftest fixtures that build services use the
  quiet runtime too, and another autouse fixture pins rich-click's colour and width, so a
  plain-text assertion reads the same on a developer machine, on a 79-column Windows runner and
  under GitHub's `GITHUB_ACTIONS`. For tests: under `build_testing()` a command's `logger.error`
  line now reaches CliRunner's stderr ahead of its `Error:` line.
- **No more `SystemExit: N` on stderr.** `config`, `config-deploy` and `config-generate-examples`
  raised a bare `SystemExit` on failure, which `main()`'s catch-all branch printed as
  `SystemExit: 22` (or 13, or 1) after the real error message. They now exit through click's
  context (`ctx.exit`), and `main()` returns the exit code rich_click's `main()` hands back
  instead of discarding it and returning 0. `typed_click` gains a typed `get_current_context`
  wrapper for the helpers that have no `ctx` parameter.
- **A deliberate exit inside `config-deploy` keeps its own code.** click's `Exit` subclasses
  `RuntimeError`, so the deploy's catch-all relabelled it "Failed to deploy configuration" with
  exit 1; it is now re-raised unchanged.
- **A non-UTF-8 path no longer crashes output, and the console fallback degrades only what it
  must.** `safe_console.encode_safe` skipped its check for utf-8/16/32, but a lone surrogate (a
  filesystem byte decoded with `surrogateescape`) encodes in none of them, so
  `config-generate-examples` into such a directory wrote its files and then exited 1 on the path
  echo. Once any character failed, the fallback also rewrote every known glyph in the text,
  including ones the stream could print. The fallback is now a registered codec error handler: the
  codec calls it for exactly the characters it rejects, which become their ASCII form or, when
  the table has none, whatever the stream's own error handler writes: under Python's UTF-8 mode
  or a C/POSIX locale stdout uses `surrogateescape`, so a non-UTF-8 path prints byte-exact and
  still names the directory on disk, and stderr (`backslashreplace`) spells such a character
  out. Only a `strict` stream gets `?`.
- **`reg` reads `registry.db_path` from the configuration again.** Run under the root group, the
  `reg` group put its own dict into the click context, which hid the root's configuration, and
  the lookup read `Config.data`, which does not exist; both failures were swallowed, so
  `fake-winreg --set registry.db_path=my.db reg list-keys ...` and a configured `db_path` always
  ended in "No registry database specified" (exit 2). The configuration is now found up the
  context chain and read with `Config.get`; `--db` still wins.
- **A broken configuration file no longer disables every command (exit codes change).** The
  root group loaded the configuration before any subcommand option was parsed and let a load
  error escape, so a malformed `config.toml`, a `.env` that is not UTF-8 or an unreadable file
  made every command, `--help` and `config-deploy` (the command that replaces the file) exit 1
  with empty stdout. The root now records the failure (`adapters/cli/config_load.py`): `config`,
  and `reg` without `--db`, refuse with **exit 78** and one line naming the file, after the
  loader's traceback with `--traceback`; `config-deploy` (which does not read it, see below),
  `info`, `convert`, `export-demo-registries`, `config-generate-examples`, `logdemo` and help
  still run. Any other exception from the loader is a bug and propagates as
  one. `config --profile X` reloads with the root's `--env-file` instead of searching for
  another `.env`, and a broken profile file there exits 78 instead of 1.
- **What the command line gets wrong is a usage error (exit 2), checked before loading.** A
  malformed `--set` or an invalid `--profile` name used to be hidden by a broken file or to exit
  22; `--set a.b=1 --set a.b.c=2` escaped as a `TypeError` (exit 22) and the other order silently
  dropped the earlier override; `config-deploy --profile ../x` failed inside the deploy with exit
  1. All of them now exit 2 with click's usage message, for every command. The same key given
  twice still takes the last value.
- **`config-deploy` lets lib_layered_config decide the permissions (exit codes change).** The
  command computed every mode itself from the application's own configuration read, which took
  a `.env` found upward from the working directory and every deployed destination into account:
  a `.env` line or a broken destination decided or blocked the deploy that was meant to replace
  it, and the configured per-layer modes in `[lib_layered_config.default_permissions]` were read
  but never applied. Now `config-deploy` hands its command line to lib_layered_config's
  `deploy_config`, which reads the section itself from the bundled defaults, the files the deploy
  does not write and the environment, never from `.env`, with any `--set` of the section laid
  over it. A setting the library refuses (a bare integer mode, an unsafe mode, a non-boolean
  `enabled`, an unknown key) stops the deploy with **exit 78**, one `Error:` line per problem and,
  where an option gets past it, a hint naming `--dir-mode`/`--file-mode`; nothing is written.
  `--dir-mode`/`--file-mode` are parsed by lib_layered_config's `DeployMode`, so `-1`, `0o7777`,
  setuid/setgid/sticky, group or world write, an execute bit on a file or a mode that takes the
  owner's access away are refused as usage errors (**exit 2**) instead of reaching `chmod`, and
  `--no-permissions` together with a mode option is a usage error too. "Deployed configuration"
  is logged after the deploy, and the report says "(permissions not set)" only for an explicit
  `--no-permissions`. `adapters/config/permissions.py` is removed.
- **The documented `.env` and environment syntax for tables works.** `.env.example` and
  `defaultconfig.d/90-logging.toml` showed comma-separated `LEVEL=style` and `field=regex` pairs
  for `console_styles` and `scrub_patterns`. Such a value arrives as ONE string, which lib_log_rich refuses, so the
  documented example stopped every command. They now show a JSON object written unquoted in a
  `.env` (shell-quoted in the environment) or one key per entry
  (`LIB_LOG_RICH__SCRUB_PATTERNS__API_KEY=.+`), and say that an unquoted value is converted in a
  `.env` as in the environment.
- **Logging takes only `LOG_*` lines from a `.env`.** `init_logging` called lib_log_rich's
  `enable_dotenv()`, which copied every line of the nearest `.env` into the process environment,
  so a later configuration load (`config --profile`, the deploy's permission read) took an
  app-prefixed `.env` line for the environment layer: a prefixed `default_permissions` line
  refused `config-deploy`, and a prefixed value showed up in `config --profile X`, even under
  `--env-file`. Logging now copies only `LOG_*` lines, never over a variable that is already set,
  from the `--env-file` when given, otherwise from the nearest `.env` up to the project root,
  without changing directory; a `.env` that is not UTF-8 no longer stops logging. `python-dotenv`
  is declared, and the `InitLogging` port takes `dotenv_path`.
- **A refused `[lib_log_rich]` setting is a configuration failure (exit code changes).** A value
  lib_log_rich refuses (a wrong type such as `rate_limit = "100:60"`, or its own range checks such
  as `queue_maxsize = 0`) made every command exit 22 with pydantic's multi-line report. It is now
  `InvalidLoggingConfigError`, recorded like a load failure: logging starts with its defaults,
  `config` and `reg` without `--db` exit **78** with one `Error:` line per problem naming the key,
  never the value, and the other commands run. The root types its services factory instead of
  silencing the checker. CONFIG.md's examples used a `hello` command this CLI does not have; they
  use `info`.
- **A refused `LOG_*` variable no longer disables every command (exit code change).** A value
  lib_log_rich refuses in a `LOG_*` variable, set in the environment or in the `.env` logging
  reads (`LOG_CONSOLE_LEVEL=bogus` in the `--env-file`), made every command, `info` and
  `config-deploy` included, exit 1 with `InvalidLoggingConfigError: lib_log_rich: Unknown log
  level: 'bogus'`: the fallback restarted logging with an empty configuration, but lib_log_rich
  reads the `LOG_*` variables on every start and refused the same variable again. Logging now
  falls back to its defaults with every `LOG_*` variable hidden for that start (and put back
  afterwards), so only the commands that read the configuration (`config`, and `reg` without
  `--db`) exit **78**, and the others run with exit 0. The 78 carries lib_log_rich's own message,
  `Error: lib_log_rich: Unknown log level: 'bogus'`, which may name neither the variable nor
  where it was set. A refused `[lib_log_rich]` value still leaves every valid `LOG_*` variable in
  force for the fallback: only a refused variable hides them.
- **`config-deploy --force` with nothing to write no longer tells you to use `--force`.** Since
  lib_layered_config 7, a forced deploy leaves a file whose content is already identical alone, so
  a second `--force` run wrote nothing and then printed "Use --force to overwrite existing
  configuration files." It now says every target file is already identical. The `--force` help,
  the command help and CONFIG.md say that a replaced file is kept as `<name>.bak` and list the
  files each target receives.
- **Command help no longer shows source-code examples.** `info`, `config`, `config-deploy`,
  `config-generate-examples` and `export-demo-registries` printed their docstring's doctest
  lines (`>>> from click.testing import CliRunner`) in `--help`, and `config-deploy` a literal
  `\b`. The help now ends before the example, and a test checks every command's help.
- **`config` names the command line as the source of a `--set` value.** Since lib_layered_config
  7, a `--set` value was shown with the library's generic `layer:override`; it is now
  `layer:cli`, as in the template, for every key the `--set` supplied (each leaf of a table
  value too), while every other key keeps its own layer.

## [1.9.3] - 2026-08-01
### Fixed
- **Console output no longer crashes on a legacy codepage.** A Windows console at codepage 1252
  hands Python an `errors="strict"` stream, so writing a non-ASCII character such as a check mark
  raised `UnicodeEncodeError: 'charmap' codec can't encode character` and the command exited
  non-zero *after* its work had already succeeded. Click does not protect against this, and Rich
  raises the same way through its own writer. The new `safe_console` module degrades at the sink:
  a UTF-8 terminal still receives the character, and only a stream that cannot encode it sees
  `[OK]` / `[X]` / `[!]`. Every `click.echo` call site routes through it, and a test fails if a
  module reaches for `click.echo` or builds an unwrapped `Console(file=sys.stdout)` again.


## [1.9.2] - 2026-07-24

### Fixed
- Latest-ruff regression (PLR0917, RUF036, RUF002, PLC0415, TC001-3, TC006, RUF022): fixed all
  violations at the root instead of widening the lint ignore list.

### Changed
- Removed the blanket `[tool.ruff.lint].ignore` list (RUF002, RUF022, PLC0415, TC001-3, TC006);
  each of those rule categories is now either fixed at the root or scoped to a specific
  per-file-ignore with a stated reason.
- `set_fake_reg_value` (`domain/registry.py`) and the CLI's `cli_config_deploy` /
  `_execute_deploy` (`adapters/cli/commands/config.py`) now take their non-first parameters
  keyword-only (PLR0917); all call sites updated to pass by keyword.
- Hoisted trivial deferred imports (stdlib `base64`/`json`, and lightweight first-party modules
  with no heavy or 3rd-party deps) to module top-level in `domain/api.py`,
  `domain/test_registries.py`, `adapters/cli/commands/{reg,demo_registries,logging}.py`,
  `adapters/persistence/{convert,json_io}.py`. Left genuinely heavy or circular-import-avoiding
  deferred imports in place with an inline `# noqa: PLC0415` reason (orjson/sqlite3-backed
  persistence adapters loaded only when their CLI subcommand runs; `adapters/cli/root.py`'s
  `_register_commands()` circular-import break).
- Added `[tool.ruff.lint.flake8-type-checking].runtime-evaluated-base-classes` for
  `pydantic.BaseModel` so TC00x never moves a Pydantic model's field imports into a
  type-checking-only block.
- Added `PLC0415` to the `tests/*.py` per-file-ignore (deferred imports inside a test body are a
  deliberate idiom for exercising import/cache behavior).
- Replaced remaining en-dash/em-dash characters (RUF002 and adjacent AI-writing tells) with ASCII
  hyphens in docstrings/comments touched by this change.

## [1.9.1] - 2026-06-14

### Changed
- Added a `typed_click.py` facade wrapping rich-click's `option` / `version_option` / `argument` decorators behind explicit, fully-known signatures, keeping the CLI strict-clean under pyright 1.1.410 (`reportUnknownMemberType`) without disabling the rule (ignore isolated to the facade).
- Bumped internal dependency floors: `lib_cli_exit_tools>=2.3.2`, `lib_log_rich>=6.3.5`, `lib_layered_config>=5.5.2`.

## [1.9.0] - 2026-04-02

### Added
- `SaveKey(key, file_name)` - serialise a registry subtree to a JSON file
- `LoadKey(key, sub_key, file_name)` - restore a subtree from a JSON file produced by `SaveKey`
- Public helpers `key_to_dict` and `populate_key_from_dict` in `domain.serialization`

### Changed
- Updated documentation (README, CLAUDE.md, module reference) to reflect the new API functions
- Updated CVE exclusion list with 11 new aiohttp 3.13.3 vulnerabilities (fix in 3.13.4)

## [1.8.2] - 2026-04-01

### Changed
- README: clarified that fake_winreg also supports testing without hitting a real registry on Windows

## [1.8.1] - 2026-03-31

### Changed
- README: added "Why fake_winreg?" section, real-world .reg import workflow,
  updated feature list with REGEDIT4, Windows 11, reg CLI, current coverage

## [1.8.0] - 2026-03-31

### Added
- `reg` CLI command group with 8 subcommands for persistent SQLite registry operations:
  list-keys, list-values, get, set, create-key, delete-key, delete-value, info
- `export-demo-registries` CLI command generating Windows 10, 11, and Wine fixtures
- Windows 11 23H2 Pro test registry (`get_minimal_windows11_testregistry`)
- REGEDIT4 (version 4) .reg export support via `export_reg(path, version=4)`
- UTF-16 LE with BOM as default .reg export encoding (matching Windows regedit.exe)
- Auto-detection of .reg file encoding on import (UTF-16 LE BOM or UTF-8)
- `registry.db_path` configuration via TOML config, .env, or environment variables
- 25 end-to-end format tests with full 9-pair conversion matrix
- `docs/registry_values.md` - Windows registry values reference with version detection guide

### Fixed
- `EnumKey`/`EnumValue` now return insertion order (matching real winreg), sorted only in exports
- .reg export escapes `\n` and `\r` in string values
- .reg hex line continuation uses `\r\n` consistently with file encoding
- `.reg → .json` conversion uses InMemoryBackend instead of unnecessary temp SQLite
- `FakeRegistryValue.value` defaults to `None` instead of `""`
- `HKEYType` implements `__bool__`, `__eq__`, `__hash__` for handle comparison and dict usage
- Windows 11 test registry UBR corrected to real value 4317 (KB5044285)
- .reg export writes bytes directly to avoid Windows text-mode `\r\n` double-escaping

### Changed
- Removed email subsystem (adapters, CLI commands, tests, config)
- README: added Configuration section, CLI quick start, REGEDIT4 docs, charset table

## [1.7.0] - 2026-03-31

### Added
- Integrated the full fake Windows registry implementation into clean architecture scaffold
- All 20 winreg-compatible API functions: ConnectRegistry, OpenKey, CreateKey, SetValueEx, EnumKey, QueryInfoKey, etc.
- 6 additional winreg functions: FlushKey, ExpandEnvironmentStrings, DisableReflectionKey, EnableReflectionKey, QueryReflectionKey, error
- RegistryBackend Protocol with three implementations:
  - InMemoryBackend (default, backward-compatible)
  - SqliteBackend (live DB for large registries)
  - JsonBackend (load-into-memory on open)
- Import/export for JSON and Windows .reg file formats (import_json, export_json, import_reg, export_reg)
- Streaming format conversion: convert_registry() Python API and `fake-winreg convert if=... of=...` CLI command
- Pre-built test registries: get_minimal_windows_testregistry(), get_minimal_wine_testregistry()
- TypedDicts for serialization format (RegistryDict, KeyDict, ValueDict, Base64Marker)
- Domain layer: registry data structures, handles, constants, types, validation, helpers, serialization
- Network adapter for DNS-based computer reachability (injected via composition)
- CLI convert command with dd-style syntax

### Changed
- Replaced wrapt dependency with Python 3.10+ positional-only parameter syntax (/)
- Replaced inspect.stack() with sys._getframe() in validators (47% faster test suite)
- Compiled regex pattern at module level in ExpandEnvironmentStrings
- All exports produce deterministic, alphabetically sorted output across all backends
- Updated all documentation: README with full API reference and TOC, pyproject.toml keywords, CONFIG.md, notebooks
- Project description updated to "A fake Windows registry for testing registry-related code on non-Windows platforms"

### Removed
- Placeholder greeting code (build_greeting, cli_hello, cli_fail, behaviors.py)
- wrapt dependency

## [1.5.3] - 2026-03-30

### Changed
- Bumped Codecov GitHub Action to V6
- Updated CVE exclusion list: removed stale entries, added inline documentation for remaining exclusions
- pip-audit set to warning-only to reduce CI noise

### Fixed
- Email transport: minor improvements to SMTP handling

## [1.5.2] - 2026-03-05

### Fixed
- Re-release as 1.5.2: PyPI rejected 1.5.1 due to filename reuse after prior upload deletion

### Changed
- `get_permission_defaults()` now returns a `PermissionDefaults` Pydantic model instead of a raw dict, with typed field access and `dir_mode_for()`/`file_mode_for()` methods
- `EmailSpy` now stores captured calls as `CapturedEmail` and `CapturedNotification` frozen dataclasses instead of `list[dict[str, Any]]`

### Added
- Tests for `--env-file` CLI option (argument passing, validation, end-to-end integration)

## [1.5.1] - 2026-03-05 [YANKED]

### Changed
- `get_permission_defaults()` now returns a `PermissionDefaults` Pydantic model instead of a raw dict, with typed field access and `dir_mode_for()`/`file_mode_for()` methods
- `EmailSpy` now stores captured calls as `CapturedEmail` and `CapturedNotification` frozen dataclasses instead of `list[dict[str, Any]]`

### Added
- Tests for `--env-file` CLI option (argument passing, validation, end-to-end integration)

## [1.5.0] - 2026-03-02

### Added
- `--env-file PATH` global CLI option to load an explicit `.env` file instead of searching upward from the working directory
- `dotenv_path` parameter added to `GetConfig` protocol, config loader, and in-memory adapter
- `__all__` to `__init__conf__.py` listing all public symbols
- `@pytest.mark.integration` marker on email integration tests

### Fixed
- Subprocess tests (`test_module_entry_subprocess_help`, `test_module_entry_subprocess_version`) now pass without editable install by setting `PYTHONPATH` to `src/`
- pip-audit CVE-2025-8869 ignore (pip is environment-level, not a project dependency)

### Changed
- CI workflow: dynamic Python version matrix extracted from `pyproject.toml` classifiers
- CI workflow: ruff cache restricted to GitHub-hosted runners
- CI workflow: bandit reads configuration from `pyproject.toml` (`-c pyproject.toml`)
- CI workflow: Codecov upload uses dynamically resolved latest Python version
- Release workflow: `actions/upload-artifact` upgraded to v7
- Added `[tool.hatch.metadata]` and `[tool.bashate]` sections to `pyproject.toml`
- Documentation updates: CONFIG.md, README.md, DEVELOPMENT.md for `--env-file` option

## [1.4.1] - 2026-02-13

### Fixed
- `reset_git_history.sh`: fixed shellcheck SC1083 warning by quoting `HEAD^{tree}` and normalized indentation to 4 spaces (shfmt)

### Changed
- Updated Makefile from v2.2.1 to v2.3.3
- Bumped dependency minimums: `lib_cli_exit_tools` >=2.3.0, `lib_log_rich` >=6.3.3, `lib_layered_config` >=5.4.1
- Added CVE ignore entries for CVE-2026-26007 and CVE-2026-25990
- Updated CI/CD workflows and added Bash 4+ requirement for macOS

## [1.4.0] - 2026-02-13

### Changed
- **Build automation**: replaced `scripts/` directory with `bmk`-based Makefile (`uvx bmk@latest`); all build, test, bump, push, and release tasks now delegated to `bmk`
- Makefile updated to v2.2.1 with alias targets, trailing argument forwarding, and new commands (config, email, info, logdemo)

## [1.3.1] - 2026-02-13

### Fixed
- `tests/test_metadata_sync.py`: replaced `importlib.metadata` lookups with direct `pyproject.toml` reads - tests no longer fail when the package is not installed in the test environment (uvx)
- Makefile `dev` target now correctly installs dev extras (`uv pip install -e ".[dev]"`)

### Changed
- CLAUDE.md: updated project structure trees to reflect actual codebase (added `entry.py`, `domain/errors.py`, `adapters/memory/`, `adapters/config/permissions.py`, `adapters/email/validation.py`; removed deleted `traceback.py`)
- CLAUDE.md: rewrote Make targets table to match new `bmk`-based Makefile (added aliases, new targets; removed obsolete `menu`, `test-slow`)
- CLAUDE.md: corrected versioning documentation - runtime metadata is served from `__init__conf__.py` constants, not `importlib.metadata`
- CLAUDE.md: replaced stale `scripts/` instrumentation section with `bmk` delegation note
- CLAUDE.md: updated `make test-slow` references to `make testintegration`

## [1.3.0] - 2026-02-01

### Added
- **File permission options for `config-deploy`**: `--permissions/--no-permissions`, `--dir-mode`, `--file-mode`
- **Configurable permission defaults** in `[lib_layered_config.default_permissions]` (app/host: 755/644, user: 700/600)
- **Octal string support** in config files (`"0o755"`, `"755"`, or decimal `493`)

### Changed
- `deploy_configuration()` accepts `set_permissions`, `dir_mode`, `file_mode` parameters
- CONFIG.md: comprehensive CLI options reference, `sudo -u` deployment examples

## [1.2.1] - 2026-02-01

### Changed
- **Profile validation** now delegates to `lib_layered_config.validate_profile_name()` with comprehensive security checks:
  - Maximum length enforcement (64 characters)
  - Empty string rejection
  - Windows reserved name rejection (CON, PRN, AUX, NUL, COM1-9, LPT1-9)
  - Leading character validation (must start with alphanumeric)
  - Path traversal prevention (/, \, ..)
- `validate_profile()` now accepts optional `max_length` parameter for customization

### Added
- `40-layered-config.toml` in `defaultconfig.d/` documenting lib_layered_config integration settings
- Profile validation tests for length limits, empty strings, Windows reserved names, and leading character rules
- Profile name requirements documentation in CONFIG.md and README.md

### Removed
- Custom `_PROFILE_PATTERN` regex - replaced by lib_layered_config's built-in validation

## [1.2.0] - 2026-01-30

### Added
- **Attachment security settings** for email configuration (`[email.attachments]` section in `50-mail.toml`)
  - `allowed_extensions` / `blocked_extensions` - whitelist/blacklist file extensions
  - `allowed_directories` / `blocked_directories` - whitelist/blacklist attachment source directories
  - `max_size_bytes` - maximum attachment file size (default 25 MiB, 0 to disable)
  - `allow_symlinks` - whether symbolic links are permitted (default false)
  - `raise_on_security_violation` - raise or skip on violations (default true)
- New `EmailConfig` fields for attachment security with Pydantic validators
- `load_email_config_from_dict()` now flattens nested `[email.attachments]` section

### Changed
- Bumped `btx_lib_mail` dependency from `>=1.2.1` to `>=1.3.0` for attachment security features

## [1.1.2] - 2026-01-28

### Fixed
- Coverage SQLite "database is locked" errors on Python 3.14 free-threaded builds and network mounts (SMB/NFS)
- Removed bogus `COVERAGE_NO_SQL=1` environment variable from `scripts/test.py` (not a real coverage.py setting)
- CI workflow now sets `COVERAGE_FILE` to `runner.temp` so coverage always writes to local disk
- **Import-linter was a silent no-op** in `make test` / `make push` - `python -m importlinter.cli lint` silently exits 0 without checking; replaced with `lint-imports` (the working console entry point)
- CI/local parameter mismatches: ruff now targets `.` (not hardcoded `src tests notebooks`), pytest uses `python -m pytest` with `--cov=src/$PACKAGE_MODULE`, `--cov-fail-under=90`, and `-vv` matching local runs
- `scripts/test.py` bandit source path now reads `src-path` from `[tool.scripts.test]` instead of hardcoding `Path("src")`
- `scripts/test.py` module-level `_default_env` now rebuilt with configured `src_path` before running checks
- `run_slow_tests()` now reads pytest verbosity from `[tool.scripts.test].pytest-verbosity` instead of hardcoding `"-vv"`

### Changed
- **pyproject.toml as single source of truth**: CI workflow extracts all tool configuration (src-path, pytest-verbosity, coverage-report-file, fail_under, bandit skips) from `pyproject.toml` via metadata step - workflow is portable across projects without editing
- `scripts/test.py` removed module-level `PACKAGE_SRC` constant; bandit source path computed from `config.src_path` inside the functions that need it
- `make push` now accepts an unquoted message as trailing words (e.g. `make push fix typo in readme`); commit message format is `<version> - <message>`, defaulting to `<version> - chores` when no message is given
- Removed interactive commit-message prompt from `push.py` - message is either provided via CLI args / `COMMIT_MESSAGE` env var, or defaults to `"chores"`

### Added
- `pytest_configure` hook in `tests/conftest.py` that redirects coverage data to `tempfile.gettempdir()` and purges stale SQLite journal files before each run

## [1.1.1] - 2026-01-28

### Fixed
- CLAUDE.md: replaced stale package name `bitranox_template_cli_app_config_log_mail` with `fake_winreg` throughout
- Brittle SMTP mock assertions in `test_cli.py` now use structured `call_args` attributes instead of `str()` coercion
- Stale docstring in `__init__conf__.py` claiming "adapters/platform layer" - corrected to "Package-level metadata module"
- Weak OR assertion in `test_cli.py` for SMTP host display - replaced with two independent assertions
- Removed stale `# type: ignore[reportUnknownVariableType]` from `sender.py` (`btx_lib_mail.ConfMail` now has proper type annotations)
- Late function-body imports in `adapters/cli/commands/config.py` moved to module-level for consistency

### Removed
- Dead code: unused `_format_value()` and `_format_source()` wrappers in `adapters/config/display.py`

### Added
- `__all__` to `__init__conf__.py` listing all public symbols
- `tests/test_enums.py` with parametrized tests for `OutputFormat` and `DeployTarget`
- Expanded `tests/test_behaviors.py` with return type, constant value, and constant-usage checks
- Python 3.14 classifier in `pyproject.toml`
- Codecov upload step in CI workflow (gated to `ubuntu-latest` + `3.13`)
- Edge-case tests for `parse_override`: bare `=value`, bare `=`, and CLI `--set ""` empty string
- Duplication-tracking comments for CI metadata extraction scripts

### Changed
- `tests/test_display.py` rewritten to test `_format_raw_value` and `_format_source_line` directly (replacing dead wrapper tests)

## [1.1.0] - 2026-01-27

### Changed
- Replaced `MockConfig` in-memory adapter with real `Config` objects in all tests (`config_factory` / `inject_config` fixtures)
- Replaced `MagicMock` Config objects in CLI email tests with real `Config` instances
- Unified test names to BDD-style `test_when_<condition>_<behavior>` pattern in `test_cli.py`
- Email integration tests now load configuration via `lib_layered_config` instead of dedicated `TEST_SMTP_SERVER` / `TEST_EMAIL_ADDRESS` environment variables

### Added
- Cache effectiveness tests for `get_config()` and `get_default_config_path()` LRU caches (`tests/test_cache_effectiveness.py`)
- Callable Protocol definitions in `application/ports.py` for all adapter functions, with static conformance assertions and `tests/test_ports.py`
- `ExitCode` IntEnum (`adapters/cli/exit_codes.py`) with POSIX-conventional exit codes for all CLI error paths
- `logdemo` and `config-generate-examples` CLI commands
- `--set SECTION.KEY=VALUE` repeatable CLI option for runtime configuration overrides (`adapters.config.overrides` module)
- Unit tests for config overrides and display module (sensitive key matching, redaction, nested rendering)

### Removed
- Dead code: `raise_intentional_failure()`, `noop_main()`, `cli_main()`, duplicate `cli_session` orchestration, catch-log-reraise in `send_email()`
- Replaced dead `ConfigPort`/`EmailPort` protocol classes with callable Protocol definitions

### Fixed
- POSIX-conventional exit codes across all CLI error paths (replacing hardcoded `SystemExit(1)`)
- Sensitive value redaction: word-boundary matching to avoid false positives, nested dict/list redaction, TOML sub-section rendering
- Email validation: reject bogus addresses (`@`, `user@`, `@domain`); IPv6 SMTP host support; credential construction
- Profile name validation against path traversal
- Security: list-based subprocess calls in scripts, sensitive env-var redaction in test output, stale CVE exclusion cleanup
- Documentation: wrong project name references, truncated CLI command names, stale import paths, wrong layer descriptions
- CI: `actions/download-artifact` version mismatch, stale `codecov.yml` ignore patterns
- Unified `__main__.py` and `adapters/cli/main.py` error handling via delegation

### Changed
- Precompile all regex patterns in `scripts/` as module-level constants for consistent compilation
- **LIBRARIES**: Replace custom redaction/validation with `lib_layered_config` redaction API and `btx_lib_mail` validators; bump both libraries
- **LIBRARIES**: Replace stdlib `json` with `orjson`; replace `urllib` with `httpx` in scripts
- **ARCHITECTURE**: Purified domain layer - `emit_greeting()` renamed to `build_greeting()` (returns `str`, no I/O); decoupled `display.py` from Click
- **DATA ARCHITECTURE**: Consolidated `EmailConfig` into single Pydantic `BaseModel` (eliminated dataclass conversion chain)

## [1.0.0] - 2026-01-15

### Added
- Slow integration test infrastructure (`make test-slow`, `@pytest.mark.slow` marker)
- `pydantic>=2.0.0` dependency for boundary validation
- `CLIContext` dataclass replacing untyped `ctx.obj` dict
- Pydantic models: `EmailSectionModel`, `LoggingConfigModel`
- `application/ports.py` with Protocol definitions; `composition/__init__.py` wiring layer

### Changed
- **BREAKING**: Full Clean Architecture refactoring into explicit layer directories (`domain/`, `application/`, `adapters/`, `composition/`)
- CLI restructured from monolithic `cli.py` into focused `cli/` package with single-responsibility modules
- Type hints modernized to Python 3.10+ style
- Removed backward compatibility re-exports; tests import from canonical module paths
- `import-linter` contracts enforce layer dependency direction
- `make test` excludes slow tests by default

## [0.2.5] - 2026-01-01

### Changed
- Bumped `lib_log_rich` to >=6.1.0 and `lib_layered_config` to >=5.2.0

## [0.2.4] - 2025-12-27

### Fixed
- Intermittent test failures on Windows when parsing JSON config output (switched to `result.stdout`)

## [0.2.3] - 2025-12-15

### Changed
- Lowered minimum Python version from 3.13 to 3.10; expanded CI matrix accordingly

## [0.2.2] - 2025-12-15

### Added
- Global `--profile` option for profile-specific configuration across all commands

### Changed
- **BREAKING**: Configuration loaded once in root CLI command and stored in Click context for subcommands
- Subcommand `--profile` options act as overrides that reload config when specified

## [0.2.0] - 2025-12-07

### Added
- `--profile` option for `config` and `config-deploy` commands
- `OutputFormat` and `DeployTarget` enums for type-safe CLI options
- LRU caching for `get_config()` (maxsize=4) and `get_default_config_path()`

### Fixed
- UTF-8 encoding issues in subprocess calls across different locales

## [0.1.0] - 2025-12-07

### Added
- Email sending via `btx-lib-mail` integration: `send-email` and `send-notification` CLI commands
- Email configuration support with `EmailConfig` dataclass and validation
- Real SMTP integration tests using `.env` configuration

## [0.0.1] - 2025-11-11
- Bootstrap
