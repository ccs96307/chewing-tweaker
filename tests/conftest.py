import os
from pathlib import Path

import pytest

from chewing_tweaker.dictionary import Dictionary, Entry, TweakerError, build, official
from chewing_tweaker.environment import Environment, SYSTEM
from chewing_tweaker.libchewing import Engine
from chewing_tweaker.service import Service

MA = ("ㄇㄚ˙",)
HELPER = ("ㄇㄨˋ",)
METADATA = {
    "dc:title": "Synthetic test dictionary",
    "dc:rights": "Test fixture",
    "dc:license": "MIT",
    "dc:identifier": "1.2.3",
}


@pytest.fixture(autouse=True)
def private_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("CHEWING_USER_PATH", str(tmp_path / "unused-live"))
    monkeypatch.delenv("CHEWING_PATH", raising=False)


@pytest.fixture
def upstream():
    try:
        assert official("--version").strip() == "chewing-cli 0.11.0"
        assert Engine().version() == b"0.11.0"
        assert all((SYSTEM / name).is_file() for name in ("swkb.dat", "symbols.dat"))
    except (TweakerError, AssertionError) as error:
        if os.environ.get("CHEWING_TWEAKER_REQUIRE_INTEGRATION"):
            pytest.fail(f"Integration dependencies unavailable: {error}")
        pytest.skip(f"Integration dependencies unavailable: {error}")


def make_dict(destination: Path, directory: Path, entries: list[Entry]):
    directory.mkdir()
    destination.parent.mkdir(parents=True, exist_ok=True)
    build(Dictionary(METADATA, entries), directory).replace(destination)


@pytest.fixture
def lab(tmp_path, upstream):
    system = tmp_path / "system"
    user = tmp_path / "user" / "chewing.dat"
    make_dict(system / "word.dat", tmp_path / "word",
              [Entry("嘛", 0, MA), Entry("嗎", 0, MA), Entry("木", 1, HELPER)])
    make_dict(system / "tsi.dat", tmp_path / "tsi",
              [Entry("嗎", 26437, MA), Entry("嘛", 26436, MA), Entry("木", 2, HELPER)])
    for name in ("swkb.dat", "symbols.dat"):
        (system / name).write_bytes((SYSTEM / name).read_bytes())
    make_dict(user, tmp_path / "user-source",
              [Entry("嗎", 9999999, MA), Entry("嘛", 9999999, MA),
               Entry("木", 200, HELPER), Entry("木木", 9, HELPER * 2), Entry("目目", 10, HELPER * 2)])
    user.chmod(0o640)
    return Service(Environment.detect(user, system))
