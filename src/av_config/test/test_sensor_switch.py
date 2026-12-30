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
    monkeypatch.setattr(switch, "wait_nodes", lambda units, nodes, present: log.append(
        ("wait", nodes, present)))
    return log


def test_transfer_and_web_failure_rollback(calls, tmp_path):
    journal = tmp_path / "journal"
    switch.transfer({"vls": {"/lidar"}, "camera": {"/cam"}, "off": {"/ins"}},
                    {"map": {"/lidar", "/ins"}}, journal)
    assert calls == [
        ("stop", "camera", "vls"), ("wait", {"/lidar", "/cam"}, False),
        ("daemon-reload",), ("start", "map"), ("wait", {"/lidar", "/ins"}, True),
    ]
    switch.restore(journal)
    assert calls[-2:] == [("stop", "map"), ("start", "camera", "vls")]
    assert not journal.exists()


def test_no_active_source(calls, tmp_path):
    switch.transfer({"map": {"/lidar"}}, {"vls": {"/lidar"}}, tmp_path / "journal")
    assert not calls


def test_failed_target_ready(calls, tmp_path, monkeypatch):
    def wait(units, nodes, present):
        if present:
            raise RuntimeError("missing node")

    journal = tmp_path / "journal"
    monkeypatch.setattr(switch, "wait_nodes", wait)
    with pytest.raises(RuntimeError, match="missing node"):
        switch.transfer({"vls": {"/lidar"}}, {"map": {"/lidar"}}, journal)
    switch.restore(journal)
    assert calls[-2:] == [("stop", "map"), ("start", "vls")]
