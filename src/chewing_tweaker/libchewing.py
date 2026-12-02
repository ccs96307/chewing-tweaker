"""Small, version-checked C ABI binding for isolated engine verification."""

import ctypes as c
from ctypes.util import find_library
from dataclasses import dataclass
import os
from pathlib import Path

from .dictionary import BOPOMOFO, TONES, TweakerError
from .environment import PACKAGE

SORT = b"chewing.sort_candidates_by_frequency"
KEYS = dict(zip(BOPOMOFO + TONES, "1qaz2wsxedcrfv5tgbyhnujm8ik,9ol.0p;/-6347"))


@dataclass(frozen=True)
class Result:
    preedit: str
    committed: str
    menu: tuple[str, ...]
    sorted_by_frequency: bool


class Engine:
    def __init__(self):
        try:
            self._library = c.CDLL(find_library("chewing") or "libchewing.so.3")
            integer, string, pointer = c.c_int, c.c_char_p, c.c_void_p
            signatures = {
                "version": (string,),
                "new2": (pointer, string, string, pointer, pointer),
                "delete": (None, pointer),
                "config_get_int": (integer, pointer, string),
                "config_set_int": (integer, pointer, string, integer),
                "handle_Default": (integer, pointer, integer),
                "handle_Space": (integer, pointer),
                "handle_Enter": (integer, pointer),
                "buffer_String_static": (string, pointer),
                "commit_String_static": (string, pointer),
                "cand_open": (integer, pointer),
                "cand_TotalChoice": (integer, pointer),
                "cand_string_by_index_static": (string, pointer, integer),
            }
            for name, (result, *arguments) in signatures.items():
                fn = getattr(self._library, "chewing_" + name)
                fn.restype, fn.argtypes = result, arguments
                setattr(self, name, fn)
        except (OSError, AttributeError):
            raise TweakerError("The required libchewing C API could not be loaded.") from None

    def verify(self, system: Path, user: Path, phonetic: tuple[str, ...],
               sort: bool | None = None) -> Result:
        if self.version().decode() != PACKAGE:
            raise TweakerError(f"Engine verification requires libchewing {PACKAGE}.")
        if len(phonetic) > 11 or any(len(syl) == 1 and syl in TONES for syl in phonetic):
            raise TweakerError("Engine verification requires 1–11 standard keyboard syllables.")
        if ":" in str(system):
            raise TweakerError("The isolated system directory contains a path separator.")

        def run(menu: bool):
            ctx = self.new2(os.fsencode(system), os.fsencode(user), None, None)
            if not ctx:
                raise TweakerError("libchewing could not create an isolated context.")
            try:
                if self.config_set_int(ctx, b"chewing.disable_auto_learn_phrase", 1) != 0:
                    raise TweakerError("Could not disable learning in the isolated context.")
                if sort is not None and self.config_set_int(ctx, SORT, int(sort)) != 0:
                    raise TweakerError("Could not set candidate frequency sorting.")
                setting = self.config_get_int(ctx, SORT)
                if setting not in (0, 1):
                    raise TweakerError("Could not read candidate frequency sorting.")
                for syl in phonetic:
                    for symbol in syl:
                        if self.handle_Default(ctx, ord(KEYS[symbol])) != 0:
                            raise TweakerError("libchewing rejected a standard keyboard key.")
                    if syl[-1] not in TONES and self.handle_Space(ctx) != 0:
                        raise TweakerError("libchewing rejected the first-tone key.")
                preedit = self.buffer_String_static(ctx).decode()
                if len(preedit) != len(phonetic):
                    raise TweakerError("libchewing could not compose the requested pronunciation.")
                if menu:
                    if self.cand_open(ctx) != 0:
                        raise TweakerError("libchewing could not open the candidate menu.")
                    count = self.cand_TotalChoice(ctx)
                    choices = tuple(self.cand_string_by_index_static(ctx, idx).decode()
                                    for idx in range(count))
                    if not choices or not all(choices):
                        raise TweakerError("libchewing returned an incomplete candidate menu.")
                    return setting, choices
                if self.handle_Enter(ctx) != 0:
                    raise TweakerError("libchewing rejected the Enter key.")
                return preedit, self.commit_String_static(ctx).decode()
            finally:
                self.delete(ctx)

        preedit, committed = run(False)
        setting, choices = run(True)
        return Result(preedit, committed, choices, bool(setting))
