"""Bounded ROS output checks. Only snapshots, never messages, are retained."""
import asyncio
import json
import logging
import math
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from . import velodyne
from .drivers import CATALOG
from .errors import ApplyError
from .models import ServiceRef

_log = logging.getLogger(__name__)
OUSTER = "/ouster/os_driver"
INS = "/advanced_navigation_driver_20hz"
CAM = "/usb_cam"
VLP = velodyne.NODE
SPECS = {
    OUSTER: ("lidar_mode", "/os1_cloud_node/points", 2, 5),
    INS: ("system_packet_divisor", "/INS/Imu", 1, 3),
    VLP: ("rpm", "/velodyne_points", 2, 5),
    CAM: ("framerate", "/usb_cam/image_raw", 2, 5),
}
NODES = {d["id"]: d["node"] for d in CATALOG if d["node"] in SPECS}


def expected(node, value):
    try:
        if node == OUSTER:
            value = str(value).split("x")[1]
        rate = float(value)
        if rate <= 0 or not math.isfinite(rate):
            return None
        if node == INS:
            return 100 / rate  # Certus system state packets at 100 Hz
        return rate / 60 if node == VLP else rate
    except (TypeError, ValueError, IndexError):
        return None


def assess(result):
    if not result["count"]:
        return "empty"
    target = result["expected"]
    if not target:
        return "unknown"
    error = abs(result["hz"] - target) / target
    if error > .10 or result["differences"]:
        return "mismatch"
    if error > .05:
        return "warning"
    return "unknown" if result["note"] else "ok"


class Measurements:
    def __init__(self, node, discovery, store, verifier):
        self.node = node
        self.discovery = discovery
        self.store = store
        self.verifier = verifier
        self.path = store.root / "measurements.json"
        self.active = set()
        self.last = {}
        try:
            data = json.loads(self.path.read_text())
            if isinstance(data, dict):
                self.last = data
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            _log.warning("이전 실측 결과를 읽을 수 없습니다.")

    async def run(self, nodes):
        targets = set(nodes).intersection(SPECS)
        if not targets:
            return {}
        self.active.update(targets)
        try:
            records = await asyncio.gather(*(self._check(node) for node in targets))
            results = dict(zip(targets, records))
            self.last.update(results)
            try:
                with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent,
                                                 delete=False) as file:
                    json.dump(self.last, file, ensure_ascii=False, allow_nan=False)
                Path(file.name).replace(self.path)
            except (OSError, ValueError):
                _log.exception("실측 결과 저장 실패")
            return results
        finally:
            self.active.difference_update(targets)

    async def _check(self, node):
        key, topic, delay, duration = SPECS[node]
        result = dict(topic=topic, duration=duration, differences=[], note="", key=key,
                      saved=None, runtime=None, device=None, motor=None, dimensions=None,
                      expected=None, count=0, hz=None)
        try:
            dto = await self.discovery.collect_params(node)
            params = {p.name: p for p in dto.params}
            param = params.get(key)
            if param:
                result.update(saved=param.saved_value, runtime=param.runtime_value,
                              expected=expected(node, param.saved_value))
                if param.saved_value is not None and param.runtime_value is not None:
                    if param.saved_value != param.runtime_value:
                        result["differences"].append("ROS 실행값")
                if param.runtime_value is None:
                    result["note"] = "ROS 실행값 미확인"
            if node == INS and "topic_prefix" in params:
                prefix = params["topic_prefix"].runtime_value
                if prefix:
                    topic = "/" + prefix.strip("/") + "/Imu"
            if node == OUSTER:
                points = [t for t in self.discovery.published_topics(node) if t.endswith("/points")]
                if len(points) == 1:
                    topic = points[0]
            if node == CAM:
                images = [t for t in self.discovery.published_topics(node)
                          if t.endswith("/image_raw")]
                if len(images) == 1:
                    topic = images[0]
            result["topic"] = topic
            try:
                await asyncio.wait_for(self._device(node, params, result), timeout=10)
            except asyncio.TimeoutError:
                result["note"] = "장치 확인 시간 초과"
            await asyncio.sleep(delay)
            await self._sample(node, topic, duration, result)
            dims = result["dimensions"]
            if dims and node == CAM:
                for i, field in enumerate(("image_width", "image_height")):
                    if field in params and params[field].saved_value not in (None, dims[i]):
                        result["differences"].append(field)
            if dims and node == OUSTER and dims[1] > 1 and result["expected"]:
                if str(dims[0]) != str(result["saved"]).split("x")[0]:
                    result["differences"].append("포인트클라우드 폭")
            result["status"] = assess(result)
        except Exception as exc:
            _log.exception("%s 실측 실패", node)
            result.update(status="error", note=str(exc))
        result["at"] = datetime.now(timezone.utc).isoformat()
        return result

    async def _device(self, node, params, result):
        try:
            if node == OUSTER:
                ref = ServiceRef(service="/ouster/get_config", json_path="$.lidar_mode")
                result["device"] = (await self.verifier.device_readback(ref)).value
            if node == VLP:
                serial = velodyne.paired(self.store)
                if not serial:
                    result["note"] = "장치 미연결 프로필 · 모터 RPM 미확인"
                    return
                sensor = velodyne.Sensor(params["device_ip"].saved_value, serial)
                for attempt in range(6):
                    snapshot = await sensor.read()
                    result.update(device=snapshot["rpm"], motor=snapshot["motor"])
                    if abs(snapshot["motor"] - snapshot["rpm"]) <= 10:
                        break
                    if attempt < 5:
                        await asyncio.sleep(1)
                else:
                    result["differences"].append("모터 RPM")
            if result["device"] is not None and result["saved"] is not None:
                if result["device"] != result["saved"]:
                    result["differences"].append("장치 설정")
        except Exception as exc:
            result["note"] = f"장치값 미확인 · {exc}"

    async def _sample(self, node, topic, duration, result):
        from sensor_msgs.msg import Image, Imu, PointCloud2
        from rclpy.qos import QoSProfile, ReliabilityPolicy

        msg_type = {CAM: Image, INS: Imu}.get(node, PointCloud2)
        lock = Lock()
        count = 0
        dims = None
        start = None

        def receive(msg):
            nonlocal dims, count
            with lock:
                now = time.monotonic()
                if start is not None and start <= now < start + duration:
                    count += 1
                    if node in (CAM, OUSTER):
                        dims = [msg.width, msg.height]

        qos = QoSProfile(depth=2, reliability=ReliabilityPolicy.BEST_EFFORT)
        sub = self.node.create_subscription(msg_type, topic, receive, qos)
        try:
            # Allow DDS discovery before opening the timed window.
            for _ in range(20):
                if sub.get_publisher_count():
                    break
                await asyncio.sleep(.05)
            if sub.get_publisher_count() > 1:
                raise ApplyError("같은 토픽에 발행자가 여러 개 있습니다.")
            start = time.monotonic()
            await asyncio.sleep(duration)
        finally:
            self.node.destroy_subscription(sub)
        with lock:
            result.update(count=count, dimensions=dims, hz=round(count / duration, 2))
