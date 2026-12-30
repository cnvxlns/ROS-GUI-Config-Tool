"""Exercise service handover without opening sensor devices."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools import sensor_switch as switch  # noqa: E402


@pytest.fixture
def calls(monkeypatch):
    log = []

    def ctl(*args):
        if args[0] == "show":
            return "loaded"
        log.append(args)

    monkeypatch.setattr(switch, "ctl", ctl)
    monkeypatch.setattr(switch, "running", lambda: {"vls", "camera", "unrelated"})
    monkeypatch.setattr(switch, "wait_stopped", lambda nodes: log.append(("wait", nodes)))
    return log


def test_stop_both_profiles_and_restore_only_on_failure(calls, tmp_path, monkeypatch):
    journal = tmp_path / "journal"
    states = iter([{"vls", "camera", "map", "unrelated"}, {"unrelated"}])
    monkeypatch.setattr(switch, "running", lambda: next(states))
    switch.transfer({"vls": {"/lidar"}, "camera": {"/cam"}, "off": {"/ins"}},
                    {"map": {"/lidar"}}, journal)
    assert calls == [("stop", "camera", "map", "vls"), ("wait", {"/lidar", "/cam"})]
    switch.restore(journal)
    assert calls[-1] == ("start", "camera", "map", "vls")
    assert not journal.exists()


def test_no_active_services(calls, tmp_path):
    switch.transfer({"map": {"/lidar"}}, {"off": {"/ins"}}, tmp_path / "journal")
    assert not calls


def test_still_running(calls, tmp_path):
    journal = tmp_path / "journal"
    with pytest.raises(RuntimeError, match="still running"):
        switch.transfer({"vls": {"/lidar"}}, {"map": {"/lidar"}}, journal)
    switch.restore(journal)
    assert calls[-1] == ("start", "vls")
