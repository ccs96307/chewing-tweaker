# Phase 0 research

Target and tested host: Ubuntu 26.04 amd64, libchewing and chewing-cli
0.11.0-1, IBus Chewing 2.1.7-1. All engine experiments used temporary
copies. The desktop engine and its environment were left untouched.

## Upstream references

- [libchewing 0.11.0 release](https://chewing.im/posts/2026-01-10-libchewing-0_11_0.html)
- [C ABI implementation](https://github.com/chewing/libchewing/blob/v0.11.0/capi/src/io.rs)
- [Path resolution](https://github.com/chewing/libchewing/blob/v0.11.0/src/path.rs) and [dictionary loader](https://github.com/chewing/libchewing/blob/v0.11.0/src/dictionary/loader.rs)
- [Layered lookup](https://github.com/chewing/libchewing/blob/v0.11.0/src/dictionary/layered.rs), [menu selector](https://github.com/chewing/libchewing/blob/v0.11.0/src/editor/selection/phrase.rs) and [conversion engine](https://github.com/chewing/libchewing/blob/v0.11.0/src/conversion/chewing.rs)
- [Trie format and writer](https://github.com/chewing/libchewing/blob/v0.11.0/src/dictionary/trie.rs), [writable trie](https://github.com/chewing/libchewing/blob/v0.11.0/src/dictionary/trie_buf.rs) and [official export](https://github.com/chewing/libchewing/blob/v0.11.0/tools/src/dump.rs)
- [IBus Chewing 2.1.7 source](https://github.com/chewing/ibus-chewing/tree/v2.1.7/src)
- [Chewing Editor](https://github.com/chewing/chewing-editor), the upstream Qt user-phrase editor, and the first-party chewing-cli export/build tools cover phrase editing and interchange. Their documented workflows do not provide independent preedit, commit and menu verification or handle default menu priority through an override.

## Mechanism

- IBus creates a context with `chewing_new()`. Its settings and engine code
  do not set `chewing.sort_candidates_by_frequency`. In libchewing this
  boolean is context-local and defaults to zero. It controls the candidate
  menu. IBus lists libchewing's candidates in the order returned.
- The default lookup loads `word.dat`, then `tsi.dat`, then the user trie.
  For each matching pronunciation, the same phrase across layers gets the
  sum of those frequencies and retains its first position. Menu sorting,
  if enabled, is stable on equal raw combined frequencies. With sorting
  off, the first dictionary containing the phrase establishes its position.
- Automatic conversion uses phrase probabilities and segmentation. It clamps
  the combined frequency to 1–9,999,999 before scoring. For this
  one-syllable case at the ceiling, equal scores follow lookup order.
  Longer compositions can have competing segmentations. The learning
  estimator separately caps user frequency at 9,999,999. The binary field
  and CLI builder accept an unsigned 32-bit frequency, but the layer sum
  also uses u32 and can overflow, so the editor uses the learning ceiling.
- The exposed userphrase add API takes context, UTF-8 phrase and UTF-8
  Bopomofo and learns a phrase. It does not accept an explicit frequency.
  The export contains four descriptive metadata fields. Rebuilding from it
  drops per-record last-used timestamps and changes the software field.
  The builder can also reorder multi-character leaf records.
- The default search path tries the effective user data directory's
  `dictionary.d` and then the directory itself ahead of the packaged
  dictionaries. `CHEWING_PATH` replaces that ordering. The user directory
  comes from `CHEWING_USER_PATH`, legacy `~/.chewing`, or XDG.
  The first successfully loaded file per name wins. `word.dat` and
  `tsi.dat` can come from different directories. Loaded system tries are
  held by the context, so an affected engine must start with a fresh
  context. The writable user trie can reopen while learning and can flush
  asynchronously, making external edits unsafe while the engine is running.

## Isolated result for ㄇㄚ˙

The fixture had system phrase frequencies 26,437 for 嗎 and 26,436 for 嘛,
word frequencies zero, and both learned frequencies at 9,999,999. With
the standard keyboard, the key sequence is `a87`. We used separate
contexts for Enter and opening the candidate menu, disabled auto-learning
in both, and compared preedit, committed text and the menu's first two
entries via libchewing.

| Trial | Preedit and Enter, sorting off / on | Menu, sorting off | Menu, sorting on |
| --- | --- | --- | --- |
| Original | 嘛 / 嘛 | 嘛, 嗎 | 嗎, 嘛 |
| Reduce user 嘛 to 9,973,562 | 嗎 / 嗎 | 嘛, 嗎 | 嗎, 嘛 |
| Promote 嗎 in local word.dat, original user trie | 嗎 / 嗎 | 嗎, 嘛 | 嗎, 嘛 |

The override alone was sufficient on the target fixture. No user phrase
frequencies need to change for this case. Default candidate ordering
and composition were also confirmed with the option left unset. A full
CLI acceptance run installed the override in a temporary directory,
verified the new preedit, Enter result and menu, restored its initial
absence, and observed the original output again. SHA-256 verified that
the user trie copy, its source and the live dictionary retained their
initial contents.

The test verifies a real libchewing context using the same default
dictionary selection as IBus. It does not drive the live IBus desktop UI.
Installation, reload, custom settings, and other front ends can differ.
