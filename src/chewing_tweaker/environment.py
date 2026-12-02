"""Discover the dictionary paths used by libchewing 0.11 on Linux."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess

from .dictionary import TweakerError, official

SYSTEM = Path("/usr/share/libchewing")
FILES = ("word.dat", "tsi.dat", "swkb.dat", "symbols.dat")
PACKAGE = "0.11.0"


def data_dir() -> Path:
    if "CHEWING_USER_PATH" in os.environ:
        return Path(os.environ["CHEWING_USER_PATH"]).absolute()
    legacy = Path.home() / ".chewing"
    if legacy.is_dir():
        return legacy
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")).absolute() / "chewing"


@dataclass(frozen=True)
class Environment:
    user: Path
    paths: tuple[Path, ...]
    override: Path
    live_dir: Path

    @classmethod
    def detect(cls, user: Path | None = None, system: Path | None = None):
        live_dir = data_dir()
        root = user.absolute().parent if user else live_dir
        override = root / "dictionary.d" / "word.dat"
        if system:
            paths = (override.parent, system.absolute())
        elif "CHEWING_PATH" in os.environ:
            paths = tuple(Path(path).absolute() for path in os.environ["CHEWING_PATH"].split(":"))
        else:
            paths = (override.parent, root, SYSTEM / "dictionary.d", SYSTEM)
        return cls(user.absolute() if user else root / "chewing.dat", paths, override, live_dir)

    def files(self) -> dict[str, Path]:
        found = {}
        for filename in FILES:
            candidate = next((path / filename for path in self.paths if (path / filename).is_file()), None)
            if candidate is None:
                raise TweakerError(f"Cannot find {filename} in the Chewing data paths.")
            found[filename] = candidate
        return found

    def can_override(self):
        if not self.paths or self.paths[0] != self.override.parent:
            raise TweakerError("The effective CHEWING_PATH does not prioritize the user override directory.")



def engine_processes(proc: Path = Path("/proc")) -> list[str]:
    matches = []
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        name = ""
        try:
            _, _, process = (entry / "stat").read_text(errors="replace").partition("(")
            name, _, fields = process.rpartition(") ")
            if not fields or fields[0] in "ZXx":
                continue
            target = os.readlink(entry / "exe") if name.startswith("ibus-engine") else ""
        except OSError:
            # Linux truncates comm to 15 bytes. Keep matching IBus names even
            # when the process does not expose its executable to this user.
            target = ""
            if not name.startswith("ibus-engine-che"):
                continue
        if name == "ibus-engine-che" or "ibus-engine-chewing" in target or name.startswith("fcitx"):
            matches.append(f"{name} (PID {entry.name})")
    return matches


def package_version(package: str) -> str:
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${Version}", package], capture_output=True, text=True,
            timeout=5, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def require_tools():
    if official("--version").strip() != f"chewing-cli {PACKAGE}":
        raise TweakerError(f"Dictionary editing requires chewing-cli {PACKAGE}.")
