from subprocess import CompletedProcess

import pytest

from chewing_tweaker.dictionary import TweakerError
from chewing_tweaker.environment import Environment
from chewing_tweaker.ibus import RestartError, UNITS
from chewing_tweaker.service import Service

from conftest import MA


@pytest.fixture
def managed_ibus(lab, monkeypatch):
    monkeypatch.setenv("CHEWING_USER_PATH", str(lab.env.user.parent))
    service = Service(Environment.detect(lab.env.user, lab.env.paths[-1]))
    state = {"running": True, "engine": "chewing", "events": [],
             "on_stop": lambda: None, "stop_fails": False, "restart_fails": False}
    monkeypatch.setattr("chewing_tweaker.service.engine_processes", lambda: (
        ["ibus-engine-che (PID 123)"] if state["running"] else []
    ))
    monkeypatch.setattr("chewing_tweaker.ibus.engine_parent", lambda process: 10)

    def command(*args, timeout=5):
        if args == ("systemctl", "--user", "show", "--property=MainPID", "--value", UNITS[0]):
            return CompletedProcess(args, 0, "10\n")
        if args == ("systemctl", "--user", "stop", UNITS[0]):
            if state["stop_fails"]:
                state["events"].append("stop failed")
                return CompletedProcess(args, 1, "")
            state["events"].append("stopped")
            state["running"] = False
            state["on_stop"]()
            return CompletedProcess(args, 0, "")
        if args == ("systemctl", "--user", "start", UNITS[0]):
            state["events"].append("start")
            if state["restart_fails"]:
                return CompletedProcess(args, 1, "")
            state["running"] = True
            state["engine"] = "xkb:us::eng"
            return CompletedProcess(args, 0, "")
        assert state["running"]
        if args == ("ibus", "list-engine"):
            return CompletedProcess(args, 0, "  chewing - Chewing\n")
        if args == ("ibus", "engine"):
            return CompletedProcess(args, 0, state["engine"] + "\n")
        assert args == ("ibus", "engine", "chewing")
        state["events"].append("restored chewing")
        state["engine"] = args[-1]
        return CompletedProcess(args, 0, "")

    monkeypatch.setattr("chewing_tweaker.ibus.command", command)
    return service, state


def test_save_stops_then_restores_previous_engine(managed_ibus):
    service, state = managed_ibus
    original = service.env.user.read_bytes()
    plan = service.set_frequency("嗎", MA, 400)
    assert not state["events"]
    backup = service.apply(plan)
    assert service.env.user.read_bytes() == plan.replacement.data
    assert service.history("user").load(backup).data == original
    assert state["events"] == ["stopped", "start", "restored chewing"]
    assert state["running"] and state["engine"] == "chewing"


def test_failed_save_still_restores_ibus(managed_ibus):
    service, state = managed_ibus
    plan = service.set_frequency("嗎", MA, 400)
    state["on_stop"] = lambda: service.env.user.write_bytes(b"modified during shutdown")
    with pytest.raises(TweakerError, match="changed since preview"):
        service.apply(plan)
    assert service.env.user.read_bytes() == b"modified during shutdown"
    assert not service.history("user").list()
    assert state["running"] and state["engine"] == "chewing"


def test_stale_preview_does_not_interrupt_ibus(managed_ibus):
    service, state = managed_ibus
    plan = service.set_frequency("嗎", MA, 400)
    service.env.user.write_bytes(b"modified before saving")
    with pytest.raises(TweakerError, match="changed since preview"):
        service.apply(plan)
    assert state["events"] == []
    assert state["running"]


def test_restart_failure_reports_successful_write_and_backup(managed_ibus):
    service, state = managed_ibus
    plan = service.set_frequency("嗎", MA, 400)
    state["restart_fails"] = True
    with pytest.raises(RestartError) as error:
        service.apply(plan)
    assert error.value.backup_id in service.history("user").list()
    assert error.value.save_error is None
    assert service.env.user.read_bytes() == plan.replacement.data



def test_stop_failure_blocks_write_and_attempts_recovery(managed_ibus):
    service, state = managed_ibus
    original = service.env.user.read_bytes()
    plan = service.set_frequency("嗎", MA, 400)
    state["stop_fails"] = True
    with pytest.raises(TweakerError, match="Could not stop the IBus session"):
        service.apply(plan)
    assert service.env.user.read_bytes() == original
    assert not service.history("user").list()
    assert state["events"] == ["stop failed", "start", "restored chewing"]
    assert state["running"] and state["engine"] == "chewing"
