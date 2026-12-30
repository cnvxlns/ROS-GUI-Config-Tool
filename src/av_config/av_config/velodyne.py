"""VLP-16 HTTP adapter. Only an explicitly paired live profile may write."""
from __future__ import annotations

import asyncio
import http.client
import ipaddress
import json
from urllib.parse import urlencode

from .errors import ApplyError

NODE = "/velodyne_driver_node"
FIELDS = {"rpm", "port", "device_ip"}


def paired(store):
    file = store.root / "velodyne.serial"
    return file.read_text().strip() if file.is_file() else ""


def address(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")):
        raise ValueError("사설 IPv4 주소만 지원합니다.")
    return str(ip)


class Sensor:
    def __init__(self, ip, serial):
        self.ip = address(ip)
        self.serial = serial
        self.old = {}
        self.touched = {}
        self.saving = False
        self.moving = False

    def _http(self, path, body):
        conn = http.client.HTTPConnection(self.ip, timeout=2)
        try:
            conn.request("GET" if body is None else "POST", "/cgi/" + path, body,
                         {"Content-Type": "application/x-www-form-urlencoded", "Connection": "close"}
                         if body is not None else {"Accept": "*/*", "Connection": "close"})
            response = conn.getresponse()
            data = response.read(65536)
            if response.status not in (200, 204, 302, 303):
                raise ApplyError(f"VLP-16 {path} HTTP {response.status}")
            return json.loads(data) if body is None else None
        finally:
            conn.close()

    async def http(self, path, body=None):
        try:
            return await asyncio.to_thread(self._http, path, body)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise ApplyError(f"VLP-16 {self.ip} {path} 통신 실패: {exc}") from exc

    async def read(self):
        try:
            info = await self.http("info.json")
            if not info["model"].startswith("VLP-16") or str(info["serial"]) != self.serial:
                raise ApplyError("VLP-16 모델 또는 일련번호가 일치하지 않습니다.")
            s = await self.http("settings.json")
            m = (await self.http("status.json"))["motor"]
            return dict(rpm=int(s["rpm"]), motor=int(m["rpm"]), port=int(s["host"]["dport"]),
                        device_ip=s["active_net"]["addr"], pending_ip=s["net"]["addr"],
                        returns=s["returns"], laser=s["laser"], start=int(s["fov"]["start"]),
                        end=int(s["fov"]["end"]), mask=s["net"]["mask"], dhcp=s["net"]["dhcp"])
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ApplyError("VLP-16 응답 형식을 확인하세요.") from exc

    async def prepare(self, values):
        self.old = await self.read()
        if self.old["pending_ip"] != self.ip or self.old["device_ip"] != self.ip:
            raise ApplyError("장치에 보류 중인 네트워크 설정이 있습니다.")
        for key, value in values.items():
            if key == "rpm" and (not 300 <= value <= 1200 or value % 60):
                raise ApplyError("RPM은 300~1200 범위에서 60 단위로 선택하세요.")
            if key == "port" and not 1024 <= value <= 65535:
                raise ApplyError("데이터 포트 범위는 1024~65535입니다.")
            if key == "device_ip" and value != self.ip:
                try:
                    net = ipaddress.IPv4Network((self.ip, self.old["mask"]), strict=False)
                    target = ipaddress.IPv4Address(address(value))
                    if (len(values) != 1 or self.old["dhcp"] != "Off" or target not in net
                            or target in (net.network_address, net.broadcast_address)):
                        raise ValueError
                except ValueError as exc:
                    raise ApplyError("고정 IP만 같은 서브넷 내에서 단독 변경할 수 있습니다.") from exc

    async def write(self, values):
        for key, value in values.items():
            if value == self.old[key]:
                continue
            self.touched[key] = self.old[key]
            await self.set_one(key, value)
        await self.verify(values)

    async def set_one(self, key, value):
        route, field = {"port": ("setting/host", "dport"), "device_ip": ("setting/net", "addr"),
                        "start": ("setting/fov", "start"), "end": ("setting/fov", "end")
                        }.get(key, ("setting", key))
        if key in ("rpm", "port"):
            value = int(value)
        if key == "laser":
            value = value.lower()
        await self.http(route, urlencode({field: value}))
        if key == "device_ip":
            if (await self.read())["pending_ip"] != value:
                raise ApplyError("장치 IP 저장 대기값 불일치")
            self.saving = True
            await self.http("save", "submit")
            self.moving = True
            try:
                await self.http("reset", "submit")
            except ApplyError:
                pass  # A reboot can close HTTP before the response arrives.
            self.ip = value
            for _ in range(35):
                await asyncio.sleep(1)
                try:
                    if (await self.read())["device_ip"] == value:
                        self.moving = False
                        return
                except ApplyError:
                    continue
            raise ApplyError(f"재부팅 후 {value}에서 VLP-16 확인 실패")

    async def verify(self, values):
        for attempt in range(21):
            actual = await self.read()
            if all(actual[k] == v for k, v in values.items()) and (
                "rpm" not in values or abs(actual["motor"] - values["rpm"]) <= 10
            ):
                return
            if attempt < 20:
                await asyncio.sleep(0.5)
        raise ApplyError(f"VLP-16 반영 실패. 요청 {values}, 실제 {actual}")

    async def persist(self, values):
        await self.verify(values)
        if not self.saving:
            self.saving = True
            await self.http("save", "submit")
            await self.verify(values)

    async def rollback(self):
        if not self.touched:
            return
        if self.moving:
            for ip in (self.ip, self.old["device_ip"]):
                self.ip = ip
                try:
                    await self.read()
                    break
                except ApplyError:
                    continue
            else:
                raise ApplyError("장치 재연결 실패. 이전 IP와 새 IP를 수동 확인하세요.")
        await self.read()
        for key, value in reversed(self.touched.items()):
            await self.set_one(key, value)
        await self.verify(self.touched)
        if self.saving and "device_ip" not in self.touched:
            await self.http("save", "submit")


async def configure(store, services, values, expected, gate):
    serial = paired(store)
    if not serial:
        raise ApplyError("연결된 VLP-16이 없습니다.")
    saved = store.saved_values(NODE, services.param_files_of(NODE))
    sensor = Sensor(saved["device_ip"].value, serial)
    if set(values) not in ({"returns"}, {"laser"}, {"start", "end"}):
        raise ApplyError("항목을 하나씩 변경하세요.")
    for key, value in values.items():
        if key in ("start", "end"):
            if type(value) is not int or not 0 <= value <= 359:
                raise ApplyError("FOV 범위는 0~359도입니다.")
        elif value not in (("On", "Off") if key == "laser" else ("Strongest", "Last", "Dual")):
            raise ApplyError("잘못된 VLP-16 설정입니다.")
    await sensor.prepare(values)
    if any(sensor.old[k] != expected.get(k) for k in values):
        raise ApplyError("장치 설정이 바뀌었습니다. 다시 확인하세요.")
    if reason := gate.blocks_any():
        raise ApplyError(reason)
    try:
        await sensor.write(values)
        await sensor.persist(values)
    except ApplyError as exc:
        try:
            await sensor.rollback()
        except ApplyError as failure:
            raise ApplyError(f"{exc} / 장치 복구 실패: {failure}") from failure
        raise
