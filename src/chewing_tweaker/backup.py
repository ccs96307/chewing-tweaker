"""Private snapshots, optimistic concurrency checks and atomic installation."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from uuid import uuid4

from .dictionary import TweakerError

BACKUP_ID = re.compile(r"[0-9]{8}T[0-9]{6}\.[0-9]{6}Z-[a-f0-9]{8}")
SYSTEM_ROOTS = tuple(Path(part) for part in ("/usr", "/etc", "/lib", "/lib64", "/bin", "/sbin",
                                            "/opt", "/var/lib", "/proc", "/sys", "/dev"))


@dataclass(frozen=True)
class Snapshot:
    data: bytes | None
    identity: tuple[int, ...] | None
    mode: int = 0o600


def snapshot(path: Path, *, editable: bool = False) -> Snapshot:
    def identity(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | (os.O_NOFOLLOW if editable else 0))
    except FileNotFoundError:
        return Snapshot(None, None)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise TweakerError("The dictionary must be a regular file.")
        if editable and (before.st_uid != os.getuid() or before.st_nlink != 1):
            raise TweakerError("The target must be a user-owned file with one hard link.")
        data = stream.read()
        if identity(before) != identity(path.stat(follow_symlinks=not editable)):
            raise TweakerError("The dictionary changed while it was being read.")
        return Snapshot(data, identity(before), stat.S_IMODE(before.st_mode))


def fsync_dir(path: Path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def private_directory(path: Path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise TweakerError("The backup directory must be private and user-owned.")


def writable_target(path: Path):
    if path.resolve() != path or any(path.is_relative_to(root) for root in SYSTEM_ROOTS):
        raise TweakerError("Choose a user-owned dictionary outside system directories and symlinks.")
    parent = path.parent
    while not parent.exists():
        parent = parent.parent
    if parent.stat().st_uid != os.getuid():
        raise TweakerError("The target directory must be user-owned.")


@contextmanager
def file_lock(path: Path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb+") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


class History:
    def __init__(self, path: Path):
        self.path = path
        self.base = (Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
                     / "chewing-tweaker")
        self.folder = self.base / hashlib.sha256(os.fsencode(path)).hexdigest()

    @contextmanager
    def locked(self):
        private_directory(self.base)
        private_directory(self.folder)
        with file_lock(self.folder / "lock"):
            yield

    @contextmanager
    def session_locked(self):
        private_directory(self.base)
        with file_lock(self.base / "ibus-session.lock"):
            yield

    def list(self) -> list[str]:
        if not self.folder.exists():
            return []
        return sorted(
            (path.name for path in self.folder.iterdir()
             if BACKUP_ID.fullmatch(path.name) and (path / "snapshot.json").is_file()),
            reverse=True,
        )

    def save(self, current: Snapshot) -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        version = f"{stamp}-{uuid4().hex[:8]}"
        final = self.folder / version
        with tempfile.TemporaryDirectory(prefix=".pending-", dir=self.folder) as pending:
            directory = Path(pending) / version
            directory.mkdir(mode=0o700)
            data = current.data
            record = {
                "path": str(self.path),
                "mode": current.mode,
                "sha256": hashlib.sha256(data).hexdigest() if data is not None else None,
            }
            if data is not None:
                self._write(directory / "dictionary.dat", data)
            self._write(directory / "snapshot.json", json.dumps(record).encode())
            fsync_dir(directory)
            directory.rename(final)
            fsync_dir(self.folder)
        return version

    @staticmethod
    def _write(path: Path, data: bytes):
        with path.open("xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())

    def load(self, version: str) -> Snapshot:
        if not BACKUP_ID.fullmatch(version):
            raise TweakerError("Invalid backup ID.")
        directory = self.folder / version
        try:
            record = json.loads((directory / "snapshot.json").read_text(encoding="utf-8"))
            data = ((directory / "dictionary.dat").read_bytes()
                    if record["sha256"] is not None else None)
            digest = hashlib.sha256(data).hexdigest() if data is not None else None
            mode = record["mode"]
            if (digest != record["sha256"] or record["path"] != str(self.path)
                    or type(mode) is not int or not 0 <= mode <= 0o7777):
                raise ValueError
            return Snapshot(data, None, mode)
        except (ValueError, FileNotFoundError, KeyError, TypeError):
            raise TweakerError("The backup is missing or failed its integrity check.") from None

    def install(self, expected: Snapshot, replacement: Snapshot, guard) -> str:
        path = self.path
        writable_target(path)
        with self.locked():
            guard()
            if snapshot(path, editable=True) != expected:
                raise TweakerError("The dictionary changed since preview. Run the command again.")
            version = self.save(expected)
            if replacement.data is None:
                guard()
                if snapshot(path, editable=True) != expected:
                    raise TweakerError("The dictionary changed before replacement.")
                path.unlink()
                fsync_dir(path.parent)
                return version
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=".chewing-tweaker-", dir=path.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(replacement.data)
                    stream.flush()
                    os.fchmod(stream.fileno(), replacement.mode)
                    os.fsync(stream.fileno())
                guard()
                if snapshot(path, editable=True) != expected:
                    raise TweakerError("The dictionary changed before replacement.")
                os.replace(name, path)
                fsync_dir(path.parent)
            finally:
                Path(name).unlink(missing_ok=True)
            return version
