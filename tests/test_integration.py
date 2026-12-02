
import pytest

from chewing_tweaker.cli import main
from chewing_tweaker.dictionary import Entry, TweakerError, dump, parse, pronunciation
from chewing_tweaker.environment import Environment
from chewing_tweaker.service import Service
from chewing_tweaker.trie import Record, Trie, tlv

from conftest import HELPER, MA, METADATA


def test_search_and_official_export(lab):
    results = lab.search(None, pronunciation("˙ㄇㄚ"))
    assert results[("嗎", MA)] == {"word": 0, "tsi": 26437, "user": 9999999}
    assert lab.search("木木", None)[("木木", HELPER * 2)] == {"user": 9}
    assert parse(lab.export("user")).metadata == METADATA


def test_lossless_frequency_edit_insert_and_restore(lab):
    user = lab.env.user
    document = dump(user)
    trie = Trie(user.read_bytes(), document)
    key = ("嗎", MA)
    record = trie.records[key]
    learned = Record(record.text, record.frequency, tlv(0x80, b"\x02\x12"))
    user.write_bytes(trie.render(trie.records | {key: learned}, document.by_key()))
    original = user.read_bytes()

    plan = lab.set_frequency(*key, 127)
    assert user.read_bytes() == original
    backup = lab.apply(plan)
    edited = dump(user)
    assert edited.by_key() == document.by_key() | {key: Entry(key[0], 127, key[1])}
    rebuilt = Trie(user.read_bytes(), edited)
    assert rebuilt.header == trie.header
    assert rebuilt.records[key].tail == learned.tail
    assert all(rebuilt.records[k] == value for k, value in trie.records.items() if k != key)

    # The official builder normally sorts multi-character leaves by frequency.
    # A later insertion must preserve the existing order even after an edit.
    lab.apply(lab.set_frequency("木木", HELPER * 2, 200))
    previous = [entry.phrase for entry in dump(user).entries if entry.phonetic == HELPER * 2]
    lab.apply(lab.set_frequency("慕慕", HELPER * 2, 500))
    added = dump(user)
    last = [entry.phrase for entry in added.entries if entry.phonetic == HELPER * 2]
    assert last == [*previous, "慕慕"]
    assert Trie(user.read_bytes(), added).records[key].tail == learned.tail
    assert added.by_key()[("慕慕", HELPER * 2)].frequency == 500
    lab.apply(lab.restore("user", backup))
    assert user.read_bytes() == original
    assert user.stat().st_mode & 0o777 == 0o640


def test_real_prioritization_is_reversible(lab):
    original = lab.env.user.read_bytes()
    before = lab.candidates(MA, False)
    sorted_result = lab.candidates(MA, True)
    assert before.menu[:2] == ("嘛", "嗎")
    assert sorted_result.menu[:2] == ("嗎", "嘛")
    assert before.preedit == before.committed == sorted_result.preedit == sorted_result.committed == "嘛"

    plan = lab.prioritize("嗎", MA)
    assert not lab.env.override.exists()
    assert plan.before == before
    assert plan.after.preedit == plan.after.committed == plan.after.menu[0] == "嗎"
    backup = lab.apply(plan)
    assert lab.candidates(MA) == plan.after
    assert lab.env.user.read_bytes() == original
    lab.apply(lab.restore("word", backup))
    assert not lab.env.override.exists()
    assert lab.candidates(MA) == before


def test_frequency_edit_does_not_reorder_default_menu(lab):
    lab.apply(lab.set_frequency("嘛", MA, 9_973_562))
    result = lab.candidates(MA)
    assert result.preedit == result.committed == "嗎"
    assert result.menu[:2] == ("嘛", "嗎")


def test_invalid_dictionary_is_refused(lab):
    lab.env.user.write_bytes(b"no dictionary here")
    with pytest.raises(TweakerError, match="rejected the dictionary"):
        lab.set_frequency("嗎", MA, 100)
    assert lab.env.user.read_bytes() == b"no dictionary here"
    assert not lab.history("user").list()


def test_stale_priority_if_user_dictionary_changes(lab):
    priority = lab.prioritize("嗎", MA)
    lab.apply(lab.set_frequency("嗎", MA, 10))
    with pytest.raises(TweakerError, match="dependent dictionary changed"):
        lab.apply(priority)
    assert not lab.env.override.exists()


def test_priority_refuses_if_frequencies_prevent_verified_result(lab):
    lab.apply(lab.set_frequency("嗎", MA, 1))
    with pytest.raises(TweakerError, match="did not lead both"):
        lab.prioritize("嗎", MA)
    assert not lab.env.override.exists()


def test_refuses_active_live_engine(lab, monkeypatch):
    monkeypatch.setenv("CHEWING_USER_PATH", str(lab.env.user.parent))
    monkeypatch.setattr("chewing_tweaker.service.engine_processes", lambda: ["ibus-engine-che (PID 1)"])
    service = Service(Environment.detect())
    plan = service.set_frequency("嗎", MA, 10)
    with pytest.raises(TweakerError, match="Close the input method"):
        service.apply(plan)
    assert not service.history("user").list()


def test_cli_preview_and_explicit_confirmation(lab, capsys):
    args = ["--lang", "zh-TW", "--user-dict", str(lab.env.user),
            "--system-dir", str(lab.env.paths[-1]), "prioritize", "--phonetic", "˙ㄇㄚ", "--phrase", "嗎"]
    assert main(args) == 0
    assert "僅預覽" in capsys.readouterr().out
    assert not lab.env.override.exists()
    assert main([*args, "--apply"]) == 2
    assert not lab.env.override.exists()
    assert main([*args, "--apply", "--yes"]) == 0
    assert lab.env.override.exists()


def test_new_user_file_and_restore_to_absence(lab):
    lab.env.user.unlink()
    plan = lab.set_frequency("嗎", MA, 40)
    assert not lab.env.user.exists()
    backup = lab.apply(plan)
    assert lab.env.user.stat().st_mode & 0o777 == 0o600
    assert dump(lab.env.user).entries == [Entry("嗎", 40, MA)]
    lab.apply(lab.restore("user", backup))
    assert not lab.env.user.exists()


def test_doctor_reports_format_and_capabilities(lab, capsys):
    arguments = ["--lang", "en", "--user-dict", str(lab.env.user),
                 "--system-dir", str(lab.env.paths[-1]), "doctor"]
    assert main(arguments) == 0
    output = capsys.readouterr().out
    assert "Detected user format CHEW v0" in output
    assert "Engine verification available" in output
    lab.env.user.write_bytes(b"SQLite format 3\x00")
    assert main(arguments) == 1
    assert "Detected user format unsupported" in capsys.readouterr().out


def test_empty_phonetic_search_rejects_input(lab, capsys):
    assert main(["--lang", "en", "--user-dict", str(lab.env.user), "search", "--phonetic", ""]) == 1
    assert "Enter Bopomofo" in capsys.readouterr().err
