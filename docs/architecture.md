# Architecture and verification

- `environment.py` discovers the expected default lookup order and reports
  package versions and processes. Invalid higher-priority dictionaries are
  rejected during validation. Upstream can fall back to a later dictionary
  in that situation.
- `dictionary.py` calls the official export and builder with strict failure
  handling. Parsing rejects invalid rows, duplicate phrase/pronunciation
  keys and unknown metadata. Searches report each dictionary's own frequency.
- `trie.py` reads the tagged fields of CHEW version 0. It validates tree
  bounds, indexed records and each phrase's key and frequency against the
  official export before rendering. Editing an existing frequency
  preserves the leaf order. Adding an entry uses the official builder
  for the new index, then carries forward existing raw metadata and
  candidate order within each pronunciation. The descriptive header and
  opaque timestamp bytes are compared in a separate validation pass.
- `libchewing.py` binds the reviewed 0.11.0 API and passes explicit
  paths to fresh contexts. Both system and user dictionaries are
  staged locally for tests. Learning is disabled. Preedit and Enter
  are captured before opening any candidate menu, which is checked
  in an independently initialized context.
- `service.py` prepares mutations in private temporary directories.
  A priority plan uses a single-file override so it can be installed
  atomically alongside the original user dictionary. The effective
  source set and file contents are rechecked before installation.
- `backup.py` uses a per-target flock to serialize Chewing Tweaker
  operations. It saves a private, SHA-256-checked backup and fsyncs the
  backup and replacement files and directories. The new file is placed
  with same-directory atomic rename. A restore to prior absence uses
  unlink. Identity, content and mode checks reject stale plans.
- `ibus.py` matches the affected Chewing process parent to the main PID
  of its systemd user IBus unit. The shared session lock serializes live
  edits across dictionary files. The tool waits for the stop command and
  allows a short grace period for Chewing to exit. Exited processes waiting
  to be reaped are ignored. When shutdown writes a final learned dictionary,
  a frequency edit preserves unrelated learning and a priority edit is
  verified again against the final dictionary. Other source changes still
  invalidate the preview. The tool starts the unit and
  restores the previously selected engine even if installation fails.
  Failed restarts report any saved backup ID separately from the failure.
- Both interfaces require explicit confirmation when applying a plan.
  The GUI stores font size in per-user Qt settings independently of dictionaries.
- The search field starts direct phonetic entry only after an IBus Chewing
  preedit supplies Bopomofo. On Wayland sessions listing `wayland;ibus`, the
  launcher prefers Qt's IBus plugin for this process so the field can receive
  the tone key when it takes over the syllable.

## Development

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[test,gui]'
pytest
```

Integration tests use the installed libchewing and chewing-cli 0.11.0
and small generated fixtures. The CI job requires the integration
dependencies. Local tests skip unavailable integration dependencies.
The disabled learning, restore, process guard and concurrent-write tests
never edit a desktop dictionary. No personal data is required.

The package exposes a pipx-compatible wheel and a separately installable
Qt extra. A Debian package is a future packaging milestone.
