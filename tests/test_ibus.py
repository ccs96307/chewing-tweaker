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
             "on_stop": lambda: None, "stop_fails": False, "restart_fails": False,
             "retiring_checks": 0}

    def processes():
        if state["running"]:
            return ["ibus-engine-che (PID 123)"]
        if state["retiring_checks"]:
            state["retiring_checks"] -= 1
            return ["ibus-engine-che (PID 123)"]
        return []

    monkeypatch.setattr("chewing_tweaker.service.engine_processes", processes)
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


def test_priority_survives_a_final_learning_checkpoint(managed_ibus):
    service, state = managed_ibus
    plan = service.prioritize("嗎", MA)
    learned = service.set_frequency("慕", ("ㄇㄨˋ",), 600).replacement.data
    state["on_stop"] = lambda: service.env.user.write_bytes(learned)
    backup = service.apply(plan)
    assert service.history("word").load(backup).data is None
    assert service.env.user.read_bytes() == learned
    result = service.candidates(MA)
    assert result.preedit == result.committed == result.menu[0] == "嗎"
    assert state["events"] == ["stopped", "start", "restored chewing"]


def test_save_waits_for_the_engine_to_finish_exiting(managed_ibus):
    service, state = managed_ibus
    plan = service.prioritize("嗎", MA)

    def retire():
        state["retiring_checks"] = 2

    state["on_stop"] = retire
    assert service.apply(plan) in service.history("word").list()
    assert state["retiring_checks"] == 0
    assert state["running"]


def test_frequency_save_preserves_final_learning(managed_ibus):
    service, state = managed_ibus
    plan = service.set_frequency("嗎", MA, 400)
    learned = service.set_frequency("慕", ("ㄇㄨˋ",), 600).replacement.data
    state["on_stop"] = lambda: service.env.user.write_bytes(learned)
    backup = service.apply(plan)
    assert service.history("user").load(backup).data == learned
    assert service.search("嗎", MA)[("嗎", MA)]["user"] == 400
    assert service.search("慕", ("ㄇㄨˋ",))[("慕", ("ㄇㄨˋ",))]["user"] == 600
    assert state["running"]


def test_priority_stops_if_shutdown_changes_the_verified_result(managed_ibus):
    service, state = managed_ibus
    plan = service.prioritize("嗎", MA)
    learned = service.set_frequency("嗎", MA, 10).replacement.data
    state["on_stop"] = lambda: service.env.user.write_bytes(learned)
    with pytest.raises(TweakerError, match="did not lead both"):
        service.apply(plan)
    assert not service.env.override.exists()
    assert service.env.user.read_bytes() == learned
    assert state["running"]


def test_dead_process_is_not_an_active_writer(tmp_path):
    import sys

    from chewing_tweaker.environment import engine_processes

    for pid, state in ((123, "Z"), (124, "S")):
        path = tmp_path / str(pid)
        path.mkdir()
        (path / "stat").write_text(f"{pid} (ibus-engine-che) {state} 10 0 0\n")
        (path / "exe").symlink_to(sys.executable)
    assert engine_processes(tmp_path) == ["ibus-engine-che (PID 124)"]
