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


def test_stop_owned_driver(runner):
    runner._applier.stop_unit = AsyncMock()
    state = runner._applier.unit_state.return_value
    state["ActiveState"] = "active"
    asyncio.run(runner.start_driver("usb_cam", "test", stop=True))
    runner._applier.stop_unit.assert_awaited_once_with("av-usb-cam.service")
    state["WorkingDirectory"] = "/other"
    with pytest.raises(ApplyError):
        asyncio.run(runner.start_driver("usb_cam", "test", stop=True))
    assert runner._applier.stop_unit.await_count == 1


def test_select_shared_drivers(runner, monkeypatch):
    from av_config import drivers, selection

    unit = "av-live-sensors-test.service"
    monkeypatch.setenv("AV_CONFIG_LIVE_UNIT", unit)
    monkeypatch.setattr(drivers, "executable", lambda *_: "/driver")
    root = workspace()["root"]
    drivers.Path(root).mkdir()
    runner._services.unit_of.side_effect = lambda n: unit if n in selection.SWITCHES else None
    runner._applier.restart_units = AsyncMock()
    runner._applier.stop_unit = AsyncMock()
    asyncio.run(runner.start_driver("ouster_ros", "test"))
    assert selection.read(root) == {"/ouster/os_driver"}
    runner._applier.unit_state.return_value["ActiveState"] = "active"
    asyncio.run(runner.start_driver("velodyne_driver", "test"))
    assert selection.read(root) == {"/ouster/os_driver", "/velodyne_driver_node"}
    asyncio.run(runner.start_driver("ouster_ros", "test", stop=True))
    assert selection.arguments(root) == ["ouster:=false", "ins:=false", "velodyne:=true"]
    assert runner._applier.restart_units.await_count == 2
    asyncio.run(runner.start_driver("velodyne_driver", "test", stop=True))
    runner._applier.stop_unit.assert_awaited_once_with(unit)


def test_batch_groups_units_and_keeps_active_driver(runner, monkeypatch):
    from av_config import drivers, selection

    unit = "av-live-sensors-test.service"
    monkeypatch.setenv("AV_CONFIG_LIVE_UNIT", unit)
    monkeypatch.setattr(drivers, "executable", lambda *_: "/driver")
    root = workspace()["root"]
    drivers.Path(root).mkdir()
    selection.write(root, {"/ouster/os_driver"})
    runner._services.unit_of.side_effect = lambda n: unit if n in selection.SWITCHES else "av-usb-cam.service"
    runner._applier.unit_state.side_effect = lambda u: {
        "LoadState": "loaded", "WorkingDirectory": root,
        "ActiveState": "active" if u == unit else "inactive",
    }
    runner._applier.restart_units = AsyncMock()
    asyncio.run(runner.control_drivers(["advanced_navigation_driver", "velodyne_driver", "usb_cam"], "test"))
    assert selection.read(root) == set(selection.SWITCHES)
    runner._applier.restart_units.assert_awaited_once_with([unit])
    runner._applier.start_unit.assert_awaited_once_with("av-usb-cam.service")
    assert runner.busy is None


@pytest.mark.parametrize("ids", [[], ["usb_cam", "usb_cam"], ["usb_cam", "bad"], ["usb_cam", "ouster_ros"]])
def test_invalid_batch_has_no_side_effects(runner, ids):
    with pytest.raises(ApplyError):
        asyncio.run(runner.control_drivers(ids, "test"))
    runner._applier.start_unit.assert_not_awaited()


@pytest.mark.parametrize("stop_all", [True, False])
def test_batch_stop_shared(runner, monkeypatch, stop_all):
    from av_config import drivers, selection

    unit = "av-live-sensors-test.service"
    monkeypatch.setenv("AV_CONFIG_LIVE_UNIT", unit)
    root = workspace()["root"]
    drivers.Path(root).mkdir()
    selection.write(root, set(selection.SWITCHES))
    runner._services.unit_of.side_effect = lambda n: unit if n in selection.SWITCHES else "av-usb-cam.service"
    runner._applier.unit_state.return_value["ActiveState"] = "active"
    runner._applier.restart_units = AsyncMock()
    runner._applier.stop_unit = AsyncMock()
    ids = ["advanced_navigation_driver", "velodyne_driver", "usb_cam"]
    if stop_all:
        ids.append("ouster_ros")
    asyncio.run(runner.control_drivers(ids, "test", stop=True))
    runner._applier.stop_unit.assert_any_await("av-usb-cam.service")
    if stop_all:
        runner._applier.stop_unit.assert_any_await(unit)
        runner._applier.restart_units.assert_not_awaited()
        assert selection.read(root) is None
    else:
        runner._applier.stop_unit.assert_awaited_once()
        runner._applier.restart_units.assert_awaited_once_with([unit])
        assert selection.read(root) == {"/ouster/os_driver"}
