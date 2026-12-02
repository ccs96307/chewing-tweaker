import pytest

from chewing_tweaker.dictionary import Entry, TweakerError, parse, pronunciation


def test_unicode_and_metadata_round_trip():
    source = "# dc:title 命名 📚\n# dc:rights 作者\n# dc:license MIT\n# dc:identifier 1.0\n𠮷 0 ㄐㄧˊ\n嗎 5 ˙ㄇㄚ\n"
    document = parse(source, require_metadata=True)
    assert document.entries == [Entry("𠮷", 0, ("ㄐㄧˊ",)), Entry("嗎", 5, ("ㄇㄚ˙",))]
    assert parse(document.source()) == document


@pytest.mark.parametrize("text", [
    "嗎 x ㄇㄚ˙", "嗎 -1 ㄇㄚ˙", "媽媽 8 ㄇㄚ", "嗎 1 ma", "嗎 4294967296 ㄇㄚ˙",
    "嗎 0 ㄇㄇㄚ", "# arbitrary metadata", "嗎 2 ㄇㄚ˙\n嗎 9 ˙ㄇㄚ",
    "# dc:title a\n# dc:title b",
])
def test_invalid_entries_duplicates_and_unknown_metadata(text):
    with pytest.raises(TweakerError):
        parse(text)


def test_distinct_pronunciations():
    rows = parse("嗎 1 ㄇㄚ\n嗎 2 ㄇㄚ˙").by_key()
    assert len(rows) == 2
    assert pronunciation("˙ㄇㄚ　ㄨㄛˇ") == ("ㄇㄚ˙", "ㄨㄛˇ")
