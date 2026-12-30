import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from av_config import measurements as m


@pytest.mark.parametrize("node,value,rate", [
    (m.CAM, 24, 24), (m.INS, 5, 20), (m.VLP, 600, 10),
    (m.OUSTER, "1024x20", 20), (m.INS, 0, None), (m.OUSTER, "", None),
])
def test_target(node, value, rate):
    assert m.expected(node, value) == rate


@pytest.mark.parametrize("hz,status", [
    (0, "empty"), (17, "mismatch"), (18, "warning"),
    (19, "ok"), (21, "ok"), (22, "warning"), (23, "mismatch"),
])
def test_thresholds(hz, status):
    assert m.assess(dict(count=hz, expected=20, hz=hz, note="", differences=[])) == status


def test_camera_dimension_mismatch_persisted(tmp_path, monkeypatch):
    def param(name, value):
        return SimpleNamespace(name=name, saved_value=value, runtime_value=value)
    dto = SimpleNamespace(params=[param("framerate", 30), param("image_width", 1920),
                                  param("image_height", 1080)])
    discovery = SimpleNamespace(collect_params=AsyncMock(return_value=dto),
                                published_topics=lambda _: ["/cam/image_raw"])
    store = SimpleNamespace(root=tmp_path)
    monitor = m.Measurements(None, discovery, store, None)
    monkeypatch.setitem(m.SPECS, m.CAM, ("framerate", "/image_raw", 0, 5))

    async def sample(node, topic, duration, result):
        assert monitor.active == {node}
        assert topic == "/cam/image_raw" and duration == 5
        result.update(hz=30, count=150, dimensions=[1280, 720])

    monitor._sample = sample
    asyncio.run(monitor.run([m.CAM, "/unrelated"]))
    assert not monitor.active
    last = m.Measurements(None, discovery, store, None).last[m.CAM]
    assert last["status"] == "mismatch"
    assert last["differences"] == ["image_width", "image_height"]
