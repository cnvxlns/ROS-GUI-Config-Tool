import asyncio
from unittest.mock import AsyncMock

import pytest

from av_config.velodyne import ApplyError, Sensor


def fixture_sensor():
    obj = Sensor("192.168.1.201", "abc")
    obj.old = dict(rpm=1200, motor=1200, port=2368, device_ip=obj.ip, pending_ip=obj.ip,
                   mask="255.255.255.0", dhcp="Off")
    obj.http = AsyncMock()
    obj.read = AsyncMock(return_value=dict(obj.old))
    return obj


def test_write_verify_persist_rollback():
    async def scenario():
        sensor = fixture_sensor()
        changes = {"rpm": 600.0, "port": 2369}
        await sensor.prepare(changes)
        sensor.read.return_value = dict(sensor.old, rpm=600, motor=599, port=2369)
        await sensor.write(changes)
        assert sensor.http.await_count == 2
        await sensor.persist(changes)
        sensor.read.return_value = dict(sensor.old)
        await sensor.rollback()
        assert [c.args for c in sensor.http.await_args_list] == [
            ("setting", "rpm=600"), ("setting/host", "dport=2369"), ("save", "submit"),
            ("setting/host", "dport=2368"), ("setting", "rpm=1200"), ("save", "submit"),
        ]
    asyncio.run(scenario())


@pytest.mark.parametrize("values", [{"rpm": 601}, {"rpm": 1260}, {"port": 0},
                                    {"device_ip": "127.0.0.1"}, {"device_ip": "192.168.2.1"}])
def test_invalid(values):
    sensor = fixture_sensor()
    with pytest.raises(ApplyError):
        asyncio.run(sensor.prepare(values))
    sensor.http.assert_not_awaited()


def test_wrong_serial():
    sensor = Sensor("192.168.1.201", "abc")
    sensor.http = AsyncMock(return_value={"model": "VLP-16", "serial": "different"})
    with pytest.raises(ApplyError):
        asyncio.run(sensor.prepare({"rpm": 600}))
    sensor.http.assert_awaited_once_with("info.json")


def test_motor_not_settled(monkeypatch):
    sensor = fixture_sensor()
    sensor.read.return_value["rpm"] = 600
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    with pytest.raises(ApplyError):
        asyncio.run(sensor.write({"rpm": 600}))
    sensor.http.assert_awaited_once_with("setting", "rpm=600")


def test_failed_save_restores_previous_setting():
    sensor = fixture_sensor()
    sensor.read.return_value = dict(sensor.old, rpm=600, motor=602)
    sensor.http.side_effect = [None, ApplyError("save"), None, None]
    asyncio.run(sensor.write({"rpm": 600}))
    with pytest.raises(ApplyError):
        asyncio.run(sensor.persist({"rpm": 600}))
    sensor.read.return_value = dict(sensor.old)
    asyncio.run(sensor.rollback())
    assert sensor.http.await_args_list[-2].args == ("setting", "rpm=1200")
    sensor.http.assert_awaited_with("save", "submit")


def test_ip_change_waits_for_same_device(monkeypatch):
    async def scenario():
        sensor = fixture_sensor()
        ip = "192.168.1.202"
        updated = dict(sensor.old, device_ip=ip, pending_ip=ip)
        sensor.read.side_effect = [dict(sensor.old, pending_ip=ip), updated, updated, updated]
        await sensor.write({"device_ip": ip})
        await sensor.persist({"device_ip": ip})
        assert sensor.ip == ip
        assert [c.args for c in sensor.http.await_args_list] == [
            ("setting/net", "addr=192.168.1.202"), ("save", "submit"), ("reset", "submit")
        ]
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    asyncio.run(scenario())


@pytest.mark.parametrize(("key", "value", "path", "body"), [
    ("returns", "Dual", "setting", "returns=Dual"),
    ("laser", "Off", "setting", "laser=off"),
    ("start", 45, "setting/fov", "start=45"),
    ("end", 270, "setting/fov", "end=270"),
])
def test_sensor_only_fields(key, value, path, body):
    sensor = fixture_sensor()
    asyncio.run(sensor.set_one(key, value))
    sensor.http.assert_awaited_once_with(path, body)
