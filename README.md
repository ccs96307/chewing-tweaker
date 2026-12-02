# Chewing Tweaker

[繁體中文](README.zh-TW.md)

Chewing Tweaker searches Linux Chewing dictionaries, edits user frequencies,
and previews candidate priority changes in an isolated libchewing context.
The command line and optional Qt interface use the same editing and backup code.

## Install

Tested with Ubuntu 26.04 amd64, libchewing and chewing-cli 0.11.0, IBus
Chewing 2.1.7, and Python 3.12 and 3.14. The current editing and engine
verification target is the CHEW v0 trie in Chewing 0.11.0.

```sh
sudo apt install chewing-tools ibus-chewing pipx
cd ~/Projects/chewing-tweaker
pipx install .
```

For the graphical interface, use `pipx install '.[gui]'` and run
`chewing-tweaker-gui`. On Ubuntu X11 sessions, install `libxcb-cursor0`
if Qt's xcb platform dependency is missing. Use `--lang en` or `--lang zh-TW` before the
subcommand to override locale detection.

The GUI **Font size** control applies changes immediately and remembers the setting.

![Chewing Tweaker showing a verified single-character promotion](docs/screenshot.png)

## Inspect the dictionaries

```sh
chewing-tweaker doctor
chewing-tweaker search '嗎'
chewing-tweaker search --phonetic 'ㄇㄚ˙'
chewing-tweaker export user > user.txt
chewing-tweaker candidates --phonetic 'ㄇㄚ˙' --sort both
```

`word.dat` and `tsi.dat` frequencies are shown separately from the user
frequency. Use spaces between syllables. For a neutral tone, both `ㄇㄚ˙`
and `˙ㄇㄚ` are accepted. Exported text can contain private vocabulary.

With IBus Chewing's standard keyboard, the GUI search field keeps typed
Bopomofo directly. Finish a syllable with its tone key, or use Space for
first tone, then press Enter to search. English-mode keys continue to
enter Latin text.

## Preview, apply and restore

```sh
chewing-tweaker set-frequency --phrase '嗎' --phonetic 'ㄇㄚ˙' --frequency 9999999
chewing-tweaker prioritize --phrase '嗎' --phonetic 'ㄇㄚ˙'
```

The preview shows preedit, the result of pressing Enter, and the candidate
menu in independent libchewing 0.11.0 contexts. By default, no dictionary
is changed. To apply, run the same command with `--apply` and enter
`APPLY`, or use `--apply --yes` for explicit noninteractive confirmation.
The GUI asks for confirmation when you choose **Apply verified changes**.
If Chewing is running in a supported systemd-managed IBus session,
the tool stops the user's IBus service, checks that the engine exited,
installs the dictionary with a backup, and restarts IBus with the previous
engine selection. It also attempts to restore IBus after a failed save.
Expect a brief interruption to IBus input methods during the save.
For unmanaged IBus or Fcitx engines, close the engine before applying.
Editing an offline copy does not restart IBus.

`prioritize` promotes a single character already in `word.dat`. It installs
a user-level `dictionary.d/word.dat` only if the default candidate menu,
preedit and Enter all put the character first in the isolated test. If
frequency differences or a custom search path prevent that result, the
command refuses the change. The override contains a full copy of the
active word dictionary and continues to take precedence after system package
updates. Restore the first override backup to resume using the packaged
word dictionary and re-preview against the new data.

```sh
chewing-tweaker backup
chewing-tweaker restore --list
chewing-tweaker restore --target word --list
chewing-tweaker restore --target word BACKUP_ID --apply
```

Backups live under `${XDG_STATE_HOME:-~/.local/state}/chewing-tweaker`.
They include the original file bytes and permissions. The first override
backup records that the file was absent, so restoring it removes the
override. Restoration also creates a reversal backup. Each backup belongs
to a specific path. Keep the state directory private.

Use `--user-dict /path/to/copy/chewing.dat` for isolated work. It also
sets the directory where the user word override would be installed.
`--system-dir /path/to/system-data` supplies an isolated system directory.

## Limits and licenses

- Priority verification uses the standard keyboard, a fresh libchewing
  context, and a single character. Segmentation, other IBus preferences
  and front ends may produce different results in continuous typing.
- The GUI provides a verified **Move to first** operation. Arbitrary
  drag-and-drop ordering is outside the verified scope.
- The supported edit and restore format is CHEW v0. Files with legacy
  formats should first be migrated by Chewing. The packaged system
  dictionaries are read-only to this tool.
- The original application code is MIT. Upstream libchewing and dictionaries
  carry their own licenses. This project ships no upstream dictionary
  files or personal dictionary contents. User overrides retain the source
  dictionary's metadata. PySide6 distributions carry their own terms.

See [research findings](docs/research.md) and [architecture and tests](docs/architecture.md).
