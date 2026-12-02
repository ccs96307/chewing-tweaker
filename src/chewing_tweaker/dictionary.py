"""Strict parsing and round-trip validation using the official Chewing CLI."""

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess

MAX_FREQUENCY = 9_999_999
METADATA = ("dc:title", "dc:rights", "dc:license", "dc:identifier")
HEADING = "# 詞(phrase) 詞頻(freq) 注音(bopomofo)"
BOPOMOFO = "ㄅㄆㄇㄈㄉㄊㄋㄌㄍㄎㄏㄐㄑㄒㄓㄔㄕㄖㄗㄘㄙㄧㄨㄩㄚㄛㄜㄝㄞㄟㄠㄡㄢㄣㄤㄥㄦ"
TONES = "ˊˇˋ˙"
SYLLABLE = re.compile(
    f"[{BOPOMOFO[:21]}]?[{BOPOMOFO[21:24]}]?[{BOPOMOFO[24:]}]?[{TONES}]?"
)


class TweakerError(Exception):
    pass


def pronunciation(text: str) -> tuple[str, ...]:
    syllables = tuple(
        syllable[1:] + "˙" if syllable.startswith("˙") and len(syllable) > 1 else syllable
        for syllable in text.split()
    )
    if not syllables or any(
        not SYLLABLE.fullmatch(syl) for syl in syllables
    ):
        raise TweakerError("Enter Bopomofo syllables separated by spaces.")
    return syllables


@dataclass(frozen=True)
class Entry:
    phrase: str
    frequency: int
    phonetic: tuple[str, ...]

    @property
    def key(self):
        return self.phrase, self.phonetic


@dataclass
class Dictionary:
    metadata: dict[str, str]
    entries: list[Entry]

    def by_key(self) -> dict:
        return {entry.key: entry for entry in self.entries}

    def source(self) -> str:
        header = [f"# {key} {value}" for key, value in self.metadata.items()]
        rows = [f"{row.phrase} {row.frequency} {' '.join(row.phonetic)}" for row in self.entries]
        return "\n".join([*header, HEADING, *rows, ""])


def parse(source: str, *, require_metadata: bool = False) -> Dictionary:
    metadata = {}
    entries = []
    seen = set()
    for number, line in enumerate(source.splitlines(), 1):
        if not line.strip() or line == HEADING:
            continue
        if line.startswith("#"):
            key, separator, value = line[2:].partition(" ")
            if not separator or key not in METADATA or key in metadata or entries:
                raise TweakerError(f"Unsupported or duplicate metadata on line {number}.")
            metadata[key] = value
            continue
        fields = line.split()
        try:
            phrase, freq, *phonetic = fields
            if not re.fullmatch(r"[0-9]+", freq):
                raise ValueError
            entry = Entry(phrase, int(freq), pronunciation(" ".join(phonetic)))
            if entry.frequency > 2**32 - 1 or len(entry.phrase) != len(entry.phonetic):
                raise ValueError
        except (ValueError, TweakerError):
            raise TweakerError(f"Invalid dictionary entry on line {number}.") from None
        if entry.key in seen:
            raise TweakerError(f"Duplicate phrase and pronunciation on line {number}.")
        entries.append(entry)
        seen.add(entry.key)
    if require_metadata and set(metadata) != set(METADATA):
        raise TweakerError("The dictionary export is missing required metadata.")
    return Dictionary(metadata, entries)


def official(*args) -> str:
    try:
        result = subprocess.run(
            ["chewing-cli", *map(str, args)], capture_output=True, text=True,
            encoding="utf-8", timeout=60, check=False,
        )
    except FileNotFoundError:
        raise TweakerError("Install chewing-tools to use chewing-cli.") from None
    except (subprocess.TimeoutExpired, UnicodeError) as error:
        raise TweakerError("Could not read the chewing-cli result.") from error
    if result.returncode:
        # The builder can include private vocabulary in stderr.
        raise TweakerError(f"chewing-cli {args[0]} rejected the dictionary (exit {result.returncode}).")
    return result.stdout


def dump(path: Path) -> Dictionary:
    return parse(official("dump", path), require_metadata=True)


def build(document: Dictionary, directory: Path) -> Path:
    source = directory / "source.txt"
    output = directory / "built.dat"
    source.write_text(document.source(), encoding="utf-8")
    official("init-database", source, output)
    validate(output, document)
    return output


def validate(path: Path, expected: Dictionary, *, order: bool = False) -> Dictionary:
    actual = dump(path)
    if actual.metadata != expected.metadata or actual.by_key() != expected.by_key():
        raise TweakerError("Round-trip validation found changed entries or metadata.")
    if order and actual.entries != expected.entries:
        raise TweakerError("Round-trip validation found an unexpected entry order.")
    return actual
