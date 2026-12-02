"""Dictionary operations shared by the command line and Qt interfaces."""

from dataclasses import dataclass, replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from .backup import History, Snapshot, snapshot, writable_target
from .dictionary import (
    MAX_FREQUENCY, Dictionary, Entry, TweakerError, build, dump, validate,
)
from .environment import Environment, data_dir, engine_processes, require_tools
from .ibus import ManagedSession
from .libchewing import Engine, Result
from .trie import Trie


@dataclass(frozen=True)
class Plan:
    target: Path
    current: Snapshot
    replacement: Snapshot
    dependencies: dict[Path, Snapshot]
    sources: dict[str, Path] | None = None
    before: Result | None = None
    after: Result | None = None
    phonetic: tuple[str, ...] | None = None
    frequency: Entry | None = None

    @property
    def changes_file(self) -> bool:
        return (self.current.data, self.current.mode) != (self.replacement.data, self.replacement.mode)


class Service:
    def __init__(self, environment: Environment):
        self.env = environment

    def target(self, name: str) -> Path:
        return self.env.user if name == "user" else self.env.override

    def _in_live_directory(self, path: Path) -> bool:
        live_dirs = (self.env.live_dir, Path.home() / ".chewing", Path.home() / ".local/share/chewing")
        return any(path.is_relative_to(root.resolve()) for root in live_dirs)

    def _blocking_processes(self, path: Path) -> list[str]:
        processes = engine_processes()
        if self._in_live_directory(path):
            return processes
        return [process for process in processes if path in active_paths([process])]

    def may_restart_ibus(self, path: Path) -> bool:
        return self._in_live_directory(path) or bool(self._blocking_processes(path))

    def _guard(self, path: Path):
        if self._blocking_processes(path):
            raise TweakerError("The input method engine is still running. The dictionary was not replaced.")

    def _wait_for_engine_exit(self, path: Path):
        deadline = time.monotonic() + 2
        while self._blocking_processes(path):
            if time.monotonic() >= deadline:
                self._guard(path)
                return
            time.sleep(0.05)

    def history(self, name: str) -> History:
        return History(self.target(name))

    def backup(self, name: str) -> str:
        history = self.history(name)
        writable_target(history.path)
        with history.locked():
            current = snapshot(history.path, editable=True)
            if current.data is None:
                raise TweakerError("There is no dictionary to back up.")
            return history.save(current)

    def apply(self, plan: Plan) -> str | None:
        if not plan.changes_file:
            return None

        history = History(plan.target)

        def install(current: Plan):
            def guard():
                self._guard(current.target)
                self._verify_sources(current)

            if not current.changes_file:
                guard()
                return None
            return history.install(current.current, current.replacement, guard)

        def install_after_shutdown():
            self._wait_for_engine_exit(plan.target)
            return install(self._refresh_after_shutdown(plan))

        if self.may_restart_ibus(plan.target):
            with history.session_locked():
                processes = self._blocking_processes(plan.target)
                if processes:
                    writable_target(plan.target)
                    self._verify_sources(plan)
                    if snapshot(plan.target, editable=True) != plan.current:
                        raise TweakerError("The dictionary changed since preview. Run the command again.")
                    return ManagedSession.for_processes(processes).save(install_after_shutdown)
                return install(plan)
        return install(plan)

    def _verify_sources(self, plan: Plan, *, exclude_user: bool = False):
        if plan.sources is not None and self.env.files() != plan.sources:
            raise TweakerError("Dictionary discovery changed since preview. Run the command again.")
        for path, expected in plan.dependencies.items():
            if exclude_user and path == self.env.user:
                continue
            if snapshot(path) != expected:
                raise TweakerError("A dependent dictionary changed since preview. Run the command again.")

    def _refresh_after_shutdown(self, plan: Plan) -> Plan:
        # A final checkpoint may replace the learned trie while the engine exits.
        # Refresh only the approved edit against that trie, never a full restore.
        current = snapshot(plan.target, editable=True)
        if plan.frequency is not None and current != plan.current:
            if current.data is None:
                raise TweakerError("The dictionary changed since preview. Run the command again.")
            word = plan.frequency
            try:
                refreshed = self.set_frequency(word.phrase, word.phonetic, word.frequency)
            except TweakerError as error:
                raise TweakerError("The dictionary changed since preview. Run the command again.") from error
            if refreshed.current == current:
                return refreshed
            raise TweakerError("The dictionary changed since preview. Run the command again.")
        if plan.phonetic is not None and current == plan.current:
            previous_user = plan.dependencies[self.env.user]
            active_user = snapshot(self.env.user)
            if active_user != previous_user:
                self._verify_sources(plan, exclude_user=True)
                refreshed = self.prioritize(plan.after.preedit, plan.phonetic)
                expected = plan.dependencies | {self.env.user: active_user}
                if (refreshed.after != plan.after or refreshed.current != current
                        or refreshed.sources != plan.sources
                        or refreshed.dependencies != expected):
                    raise TweakerError("Candidate order changed during shutdown. Preview the change again.")
                return refreshed
        return plan

    def restore(self, name: str, backup_id: str) -> Plan:
        require_tools()
        history = self.history(name)
        writable_target(history.path)
        current = snapshot(history.path, editable=True)
        previous = history.load(backup_id)
        if previous.data is not None:
            with TemporaryDirectory(prefix="chewing-tweaker-") as directory:
                path = Path(directory) / "restore.dat"
                path.write_bytes(previous.data)
                Trie(previous.data, dump(path))
        return Plan(history.path, current, previous, {})

    def _documents(self, names: tuple[str, ...]) -> dict[str, Dictionary]:
        require_tools()
        files = self.env.files() if any(name != "user" for name in names) else {}
        with TemporaryDirectory(prefix="chewing-tweaker-") as directory:
            documents = {}
            for name in names:
                path = self.env.user if name == "user" else files[name + ".dat"]
                current = snapshot(path)
                if current.data is None:
                    if name != "user":
                        raise TweakerError(f"Dictionary disappeared during discovery: {path.name}.")
                    continue
                copy = Path(directory) / (name + ".dat")
                copy.write_bytes(current.data)
                documents[name] = dump(copy)
        return documents

    def export(self, name: str) -> str:
        documents = self._documents((name,))
        if name not in documents:
            raise TweakerError("The requested dictionary does not exist.")
        return documents[name].source()

    def search(self, phrase: str | None, phonetic: tuple[str, ...] | None):
        results = {}
        for name, document in self._documents(("word", "tsi", "user")).items():
            for row in document.entries:
                if phrase is not None and phrase not in row.phrase:
                    continue
                if phonetic is not None and phonetic != row.phonetic:
                    continue
                results.setdefault(row.key, {})[name] = row.frequency
        return results

    def set_frequency(self, phrase: str, phonetic: tuple[str, ...], frequency: int) -> Plan:
        require_tools()
        target = self.env.user
        writable_target(target)
        current = snapshot(target, editable=True)
        word = Entry(phrase, frequency, phonetic)
        if (not phrase or any(ch.isspace() or ord(ch) < 32 for ch in phrase)
                or phrase.startswith("#") or len(phrase) != len(phonetic)
                or not 1 <= len(phonetic) <= 11):
            raise TweakerError("Use one written character per syllable, up to 11 syllables.")
        if not 0 <= frequency <= MAX_FREQUENCY:
            raise TweakerError("Frequency must be between 0 and 9,999,999.")

        with TemporaryDirectory(prefix="chewing-tweaker-") as directory:
            root = Path(directory)
            if current.data is None:
                if any((target.parent / name).exists() for name in ("uhash.dat", "chewing.sqlite3")):
                    raise TweakerError("Open Chewing once to migrate the legacy dictionary before editing.")
                document = Dictionary({
                    "dc:title": "我的詞庫", "dc:rights": "Unknown",
                    "dc:license": "Unknown", "dc:identifier": "0.0.0",
                }, [word])
                return Plan(target, current, Snapshot(build(document, root).read_bytes(), None), {}, frequency=word)
            source = root / "original.dat"
            source.write_bytes(current.data)
            document = dump(source)
            original = Trie(current.data, document)
            records = document.by_key()
            if records.get(word.key) == word:
                return Plan(target, current, current, {})
            records[word.key] = word
            expected = Dictionary(document.metadata, list(records.values()))

            if word.key in original.records:
                layout = original
                raw = original.records
            else:
                built = build(expected, root)
                layout = Trie(built.read_bytes(), dump(built))
                layout.header = original.header
                raw = layout.records | original.records
                old_groups = {rows[0].phonetic: rows for rows in original.groups.values()}
                for leaf, rows in layout.groups.items():
                    existing = old_groups.get(rows[0].phonetic, [])
                    layout.groups[leaf] = [*existing, *(row for row in rows if row.key not in original.records)]

            output = root / "edited.dat"
            output.write_bytes(layout.render(raw, records))
            installed = validate(output, expected, order=word.key in original.records)
            rebuilt = Trie(output.read_bytes(), installed)
            if rebuilt.header != original.header or any(
                rebuilt.records[key].tail != record.tail for key, record in original.records.items()
            ):
                raise TweakerError("Round-trip validation found changed binary metadata.")
            return Plan(target, current, Snapshot(output.read_bytes(), None, current.mode), {}, frequency=word)

    def _stage(self, root: Path):
        files = self.env.files()
        dependencies = {path: snapshot(path) for path in (*files.values(), self.env.user)}
        system = root / "system"
        system.mkdir()
        for name, path in files.items():
            data = dependencies[path].data
            if data is None:
                raise TweakerError("A system dictionary disappeared during discovery.")
            staged = system / name
            staged.write_bytes(data)
            if name in ("word.dat", "tsi.dat"):
                Trie(data, dump(staged))
        user = root / "chewing.dat"
        user_copy = dependencies[self.env.user].data
        if user_copy is not None:
            user.write_bytes(user_copy)
            Trie(user_copy, dump(user))
        elif any((self.env.user.parent / name).exists() for name in ("uhash.dat", "chewing.sqlite3")):
            raise TweakerError("Open Chewing once to migrate the legacy dictionary before verification.")
        return system, user, dependencies, files

    def candidates(self, phonetic: tuple[str, ...], sort: bool | None = None) -> Result:
        require_tools()
        with TemporaryDirectory(prefix="chewing-tweaker-") as directory:
            system, user, _, _ = self._stage(Path(directory))
            return Engine().verify(system, user, phonetic, sort)

    def prioritize(self, phrase: str, phonetic: tuple[str, ...]) -> Plan:
        if len(phrase) != 1 or len(phonetic) != 1:
            raise TweakerError("Verified priority changes support one character and one syllable.")
        require_tools()
        self.env.can_override()
        target = self.env.override
        writable_target(target)
        current = snapshot(target, editable=True)
        with TemporaryDirectory(prefix="chewing-tweaker-") as directory:
            system, user, dependencies, sources = self._stage(Path(directory))
            if current.data is not None and current != dependencies.get(target):
                raise TweakerError("The active word dictionary changed while preparing the preview.")
            engine = Engine()
            before = engine.verify(system, user, phonetic)
            if first(before, phrase):
                return Plan(target, current, current, {}, before=before, after=before)

            word_file = system / "word.dat"
            document = dump(word_file)
            trie = Trie(word_file.read_bytes(), document)
            key = phrase, phonetic
            if key not in trie.records:
                raise TweakerError("The requested character does not occur in word.dat with that pronunciation.")
            index, group = next((node, rows) for node, rows in trie.groups.items()
                                if rows[0].phonetic == phonetic)
            row = document.by_key()[key]
            trie.groups[index] = [row, *(entry for entry in group if entry.key != key)]
            start = document.entries.index(group[0])
            expected = replace(document, entries=[
                *document.entries[:start], *trie.groups[index], *document.entries[start + len(group):],
            ])
            word_file.write_bytes(trie.render(trie.records, document.by_key()))
            verified = Trie(word_file.read_bytes(), validate(word_file, expected, order=True))
            if verified.records != trie.records or verified.header != trie.header:
                raise TweakerError("The override changed phrase records or binary metadata.")
            after = engine.verify(system, user, phonetic)
            if not first(after, phrase):
                raise TweakerError("The override did not lead both composition and the default candidate menu.")
            dependencies.pop(target, None)
            return Plan(target, current, Snapshot(word_file.read_bytes(), None, current.mode),
                        dependencies, sources, before, after, phonetic=phonetic)


def first(result: Result, phrase: str) -> bool:
    return result.preedit == result.committed == result.menu[0] == phrase


def active_paths(processes: list[str]) -> set[Path]:
    paths = set()
    for process in processes:
        pid = process.split()[-1].rstrip(")")
        try:
            values = (Path("/proc") / pid / "environ").read_bytes().split(b"\0")
            env = dict(value.split(b"=", 1) for value in values if b"=" in value)
        except (OSError, ValueError):
            continue
        home = Path(os.fsdecode(env.get(b"HOME", os.fsencode(Path.home()))))
        if b"CHEWING_USER_PATH" in env:
            user = Path(os.fsdecode(env[b"CHEWING_USER_PATH"]))
        elif (home / ".chewing").is_dir():
            user = home / ".chewing"
        else:
            data = Path(os.fsdecode(env.get(b"XDG_DATA_HOME", os.fsencode(home / ".local/share"))))
            user = data / "chewing"
        try:
            cwd = (Path("/proc") / pid / "cwd").resolve(strict=True)
        except OSError:
            cwd = user if user.is_absolute() else data_dir()
        root = (cwd / user).resolve()
        paths |= {root / "chewing.dat", root / "word.dat", root / "dictionary.d/word.dat"}
        for item in os.fsdecode(env.get(b"CHEWING_PATH", b"")).split(":"):
            if item or b"CHEWING_PATH" in env:
                paths |= {(cwd / item / name).resolve() for name in ("word.dat", "tsi.dat")}
    return paths
