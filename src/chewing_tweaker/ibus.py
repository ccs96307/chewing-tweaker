"""Temporarily stop the managed IBus session that owns the Chewing engine."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import time

from .dictionary import TweakerError

UNITS = (
    "org.freedesktop.IBus.session.GNOME.service",
    "org.freedesktop.IBus.session.generic.service",
)
UNMANAGED = "Automatic restart is unavailable for this engine. Close the input method engine before applying."
RESTORE_FAILED = "Could not restore the IBus session automatically."
STOP_FAILED = "Could not stop the IBus session before saving."


class RestartError(TweakerError):
    def __init__(self, unit: str, backup_id: str | None, save_error: BaseException | None):
        super().__init__(RESTORE_FAILED)
        self.unit = unit
        self.backup_id = backup_id
        self.save_error = save_error


def command(*args, timeout=5):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def engine_parent(process: str) -> int | None:
    name, _, pid_field = process.partition(" (PID ")
    pid = pid_field.rstrip(")")
    if not name.startswith("ibus-engine-che") or not pid.isdecimal():
        return None
    proc = Path("/proc") / pid
    try:
        if proc.stat().st_uid != os.getuid():
            return None
        lines = (proc / "status").read_text().splitlines()
        parent = next((line.split()[1] for line in lines if line.startswith("PPid:")), "")
        return int(parent) if parent.isdecimal() else None
    except OSError:
        return None


@dataclass(frozen=True)
class ManagedSession:
    unit: str

    @classmethod
    def for_processes(cls, processes: list[str]):
        parents = {engine_parent(process) for process in processes}
        if None in parents or len(parents) != 1:
            raise TweakerError(UNMANAGED)
        try:
            for unit in UNITS:
                result = command("systemctl", "--user", "show", "--property=MainPID", "--value", unit)
                value = result.stdout.strip()
                if result.returncode == 0 and value.isdecimal() and int(value) in parents:
                    return cls(unit)
        except (OSError, subprocess.TimeoutExpired):
            pass
        raise TweakerError(UNMANAGED)

    def save(self, install) -> str | None:
        try:
            if command("ibus", "list-engine").returncode != 0:
                raise TweakerError(STOP_FAILED)
            result = command("ibus", "engine")
            previous = result.stdout.strip() if result.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            raise TweakerError(STOP_FAILED) from None
        backup_id = None
        save_error = None
        try:
            try:
                stopped = command("systemctl", "--user", "stop", self.unit, timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                raise TweakerError(STOP_FAILED) from None
            if stopped.returncode != 0:
                raise TweakerError(STOP_FAILED)
            backup_id = install()
            return backup_id
        except BaseException as error:
            save_error = error
            raise
        finally:
            if not self.resume(previous):
                raise RestartError(self.unit, backup_id, save_error) from save_error

    def resume(self, previous: str) -> bool:
        try:
            if command("systemctl", "--user", "start", self.unit, timeout=20).returncode:
                return False
        except (OSError, subprocess.TimeoutExpired):
            return False
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            try:
                if previous:
                    current = command("ibus", "engine", timeout=2)
                    if current.returncode == 0 and current.stdout.strip() == previous:
                        return True
                    if command("ibus", "engine", previous, timeout=2).returncode == 0:
                        current = command("ibus", "engine", timeout=2)
                        if current.returncode == 0 and current.stdout.strip() == previous:
                            return True
                elif command("ibus", "list-engine", timeout=2).returncode == 0:
                    return True
            except (OSError, subprocess.TimeoutExpired):
                pass
            time.sleep(0.15)
        return False
