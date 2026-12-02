import stat

import pytest

from chewing_tweaker.backup import History, Snapshot, snapshot
from chewing_tweaker.dictionary import TweakerError


def test_atomic_put_and_preserved_mode(tmp_path):
    target = tmp_path / "dict.dat"
    target.write_bytes(b"old")
    target.chmod(0o640)
    original = snapshot(target, editable=True)
    history = History(target)
    with target.open("rb") as old_handle:
        backup = history.install(original, Snapshot(b"new", None, original.mode), lambda: None)
        assert old_handle.read() == b"old"
    assert target.read_bytes() == b"new"
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert history.list() == [backup]
    assert history.load(backup).data == b"old"
    assert not list(tmp_path.glob(".chewing-tweaker-*"))


def test_detects_update_after_backup(tmp_path):
    target = tmp_path / "dict.dat"
    target.write_bytes(b"old")
    history = History(target)
    original = snapshot(target)
    checks = []

    def guard():
        checks.append(None)
        if len(checks) == 2:
            target.write_bytes(b"concurrent update")

    with pytest.raises(TweakerError, match="before replacement"):
        history.install(original, Snapshot(b"new", None), guard)
    assert target.read_bytes() == b"concurrent update"
    assert history.load(history.list()[0]).data == b"old"


def test_failed_replacement_leaves_original_and_backup(tmp_path, monkeypatch):
    target = tmp_path / "dict.dat"
    target.write_bytes(b"old")
    history = History(target)

    def fail(*_):
        raise OSError("injected write failure")

    monkeypatch.setattr("chewing_tweaker.backup.os.replace", fail)
    with pytest.raises(OSError, match="injected"):
        history.install(snapshot(target), Snapshot(b"new", None), lambda: None)
    assert target.read_bytes() == b"old"
    assert history.load(history.list()[0]).data == b"old"
    assert not list(tmp_path.glob(".chewing-tweaker-*"))


def test_rejects_backup_corruption(tmp_path):
    target = tmp_path / "dict.dat"
    target.write_bytes(b"original")
    history = History(target)
    with history.locked():
        version = history.save(snapshot(target))
    (history.folder / version / "dictionary.dat").write_bytes(b"tampered")
    with pytest.raises(TweakerError, match="integrity"):
        history.load(version)
    with pytest.raises(TweakerError, match="Invalid backup ID"):
        history.load("../evil")
