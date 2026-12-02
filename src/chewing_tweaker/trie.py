"""Preserve raw CHEW v0 metadata while editing only verified trie records."""

from dataclasses import dataclass
import struct

from .dictionary import BOPOMOFO, Dictionary, Entry, TweakerError


def invalid():
    return TweakerError("Unsupported or inconsistent CHEW v0 dictionary structure.")


def tlv(tag: int, payload: bytes) -> bytes:
    size = len(payload)
    if size < 128:
        return bytes([tag, size]) + payload
    length = size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes([tag, 128 + len(length)]) + length + payload


def read(data: bytes, start: int, tag: int) -> tuple[bytes, int]:
    if start + 2 > len(data) or data[start] != tag:
        raise invalid()
    size = data[start + 1]
    start += 2
    if size >= 128:
        width = size - 128
        if not 1 <= width <= 4 or start + width > len(data) or not data[start]:
            raise invalid()
        size = int.from_bytes(data[start:start + width], "big")
        if size < 128:
            raise invalid()
        start += width
    end = start + size
    if end > len(data):
        raise invalid()
    return data[start:end], end


def syllable(code: int) -> str:
    indices = ((code >> 9) & 63, (code >> 7) & 3, (code >> 3) & 15, code & 7)
    groups = (BOPOMOFO[:21], BOPOMOFO[21:24], BOPOMOFO[24:], "˙ˊˇˋ")
    try:
        if code & 0x8000:
            raise IndexError
        return "".join(group[index - 1] for group, index in zip(groups, indices) if index)
    except IndexError:
        raise invalid() from None


@dataclass(frozen=True)
class Record:
    text: bytes
    frequency: int
    tail: bytes

    def encode(self, frequency: int) -> bytes:
        integer = frequency.to_bytes((frequency.bit_length() + 8) // 8, "big")
        return tlv(0x30, self.text + tlv(2, integer) + self.tail)


class Trie:
    def __init__(self, data: bytes, document: Dictionary):
        outer, end = read(data, 0, 0x30)
        magic, pos = read(outer, 0, 12)
        version, pos = read(outer, pos, 2)
        _, pos = read(outer, pos, 0x30)
        self.header = outer[:pos]
        self.index, pos = read(outer, pos, 4)
        records, pos = read(outer, pos, 0x30)
        if (end != len(data) or magic != b"CHEW" or version != b"\0"
                or pos != len(outer) or len(self.index) % 8 or not self.index):
            raise invalid()

        nodes = list(struct.iter_unpack(">IHH", self.index))
        if nodes[0][2] != 0:
            raise invalid()
        visited = set()
        leaves = []

        def visit(node: int, phonetic: tuple[str, ...]):
            if node in visited or node >= len(nodes) or len(phonetic) > 64:
                raise invalid()
            visited.add(node)
            start, size, _ = nodes[node]
            if size == 0 and node == 0:
                return
            if start <= node or not size or start + size > len(nodes):
                raise invalid()
            for child in range(start, start + size):
                offset, length, symbol = nodes[child]
                if symbol:
                    visit(child, (*phonetic, syllable(symbol)))
                else:
                    if child != start or not phonetic or not length or offset + length > len(records):
                        raise invalid()
                    if child in visited:
                        raise invalid()
                    visited.add(child)
                    leaves.append((child, offset, length, phonetic))

        visit(0, ())
        if len(visited) != len(nodes):
            raise invalid()

        cursor = 0
        for _, start, length, _ in sorted(leaves, key=lambda leaf: leaf[1]):
            if start != cursor:
                raise invalid()
            cursor += length
        if cursor != len(records):
            raise invalid()

        self.groups: dict[int, list[Entry]] = {}
        self.records: dict[tuple, Record] = {}
        self.leaves = sorted(leaves, key=lambda leaf: leaf[1])
        entries = document.by_key()
        pronunciations = set()
        for node, offset, length, phonetic in leaves:
            payload = records[offset:offset + length]
            rows = []
            position = 0
            while position < len(payload):
                body, position = read(payload, position, 0x30)
                phrase, stop = read(body, 0, 12)
                freq, freq_end = read(body, stop, 2)
                tail = body[freq_end:]
                if tail:
                    timestamp, tail_end = read(tail, 0, 0x80)
                    if not timestamp or tail_end != len(tail):
                        raise invalid()
                value = int.from_bytes(freq, "big", signed=True)
                row = entries.pop((phrase.decode(), phonetic), None)
                if row is None or row.frequency != value:
                    raise invalid()
                self.records[row.key] = Record(body[:stop], value, tail)
                rows.append(row)
            if phonetic in pronunciations:
                raise invalid()
            pronunciations.add(phonetic)
            self.groups[node] = rows
        if entries:
            raise invalid()

    def render(self, records: dict[tuple, Record], frequencies: dict[tuple, Entry]) -> bytes:
        index = bytearray(self.index)
        data = bytearray()
        for node, _, _, _ in self.leaves:
            payload = b"".join(
                records[row.key].encode(frequencies[row.key].frequency)
                for row in self.groups[node]
            )
            if len(payload) >= 2**16 or len(data) >= 2**32:
                raise TweakerError("The edited dictionary exceeds the CHEW trie size limit.")
            struct.pack_into(">IH", index, node * 8, len(data), len(payload))
            data.extend(payload)
        return tlv(0x30, self.header + tlv(4, index) + tlv(0x30, data))
