"""No ROS daemon, hardware or running systemd instance required."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from av_config.changesets import ChangeSetRunner
from av_config.drivers import workspace
from av_config.errors import ApplyError


@pytest.fixture
def runner(tmp_path, monkeypatch):
    root = str(tmp_path / "profile")
    monkeypatch.setenv("AV_CONFIG_SENSOR_WORKSPACE", str(tmp_path / "vls_ws"))
    monkeypatch.setenv("AV_CONFIG_LIVE_ROOT", root)
    monkeypatch.setenv("AV_CONFIG_ROOT", root)
    monkeypatch.setenv("ROS_DOMAIN_ID", "45")
    monkeypatch.setenv("AMENT_PREFIX_PATH", str(tmp_path))
    marker = tmp_path / "share/ament_index/resource_index/packages/usb_cam"
    marker.parent.mkdir(parents=True)
    marker.touch()
    binary = tmp_path / "lib/usb_cam/usb_cam_node_exe"
    binary.parent.mkdir(parents=True)
    binary.touch(mode=0o755)
    services = Mock()
    services.unit_of.side_effect = lambda node: "av-usb-cam.service" if node == "/usb_cam" else None
    services.nodes_in_unit.return_value = ["/usb_cam"]
    discovery = Mock()
    discovery.live_nodes.return_value = []
    applier = Mock(systemctl_scope="user")
    applier.unit_state = AsyncMock(return_value={
        "LoadState": "loaded", "ActiveState": "inactive", "WorkingDirectory": root,
    })
    applier.start_unit = AsyncMock()
    gate = Mock()
    gate.blocks_any.return_value = None
    obj = ChangeSetRunner(discovery, services, Mock(), Mock(), Mock(), applier, Mock(), gate)
    obj._wait_for_nodes = AsyncMock()
    return obj


def test_offline_start(runner):
    assert workspace()["name"] == "vls_ws"
    camera = next(d for d in asyncio.run(runner.drivers()) if d["id"] == "usb_cam")
    assert camera["executable"] and not camera["alive"] and not camera["reason"]
    asyncio.run(runner.start_driver("usb_cam", "test"))
    runner._applier.start_unit.assert_awaited_once_with("av-usb-cam.service")
    runner._wait_for_nodes.assert_awaited_once_with(["av-usb-cam.service"])


@pytest.mark.parametrize("case", ["workspace", "duplicate", "gate", "unknown", "active"])
def test_blocked_start(runner, case):
    state = runner._applier.unit_state.return_value
    if case == "workspace":
        state["WorkingDirectory"] = "/another/profile"
    elif case == "duplicate":
        runner._discovery.live_nodes.return_value = ["/usb_cam"]
    elif case == "gate":
        runner._gate.blocks_any.return_value = "locked"
    elif case == "active":
        state["ActiveState"] = "active"
    with pytest.raises(ApplyError):
        asyncio.run(runner.start_driver("other.service" if case == "unknown" else "usb_cam", "test"))
    runner._applier.start_unit.assert_not_awaited()
    assert runner.busy is None
