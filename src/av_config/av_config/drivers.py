"""Discover catalogued sensor packages independently of the ROS graph."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import selection
from .errors import ApplyError

CATALOG = json.loads(Path(__file__).with_name("drivers.json").read_text(encoding="utf-8"))


def workspace() -> dict[str, str]:
    path = os.getenv("AV_CONFIG_SENSOR_WORKSPACE", "")
    return {
        "name": Path(path).name,
        "path": path,
        "domain": os.getenv("ROS_DOMAIN_ID", "0"),
        "root": os.getenv("AV_CONFIG_ROOT", ""),
    }


def executable(package: str, binary: str) -> Path | None:
    # Respect overlay order, including a broken overlay shadowing an underlay.
    for value in os.getenv("AMENT_PREFIX_PATH", "").split(os.pathsep):
        prefix = Path(value)
        if not prefix.is_absolute():
            continue
        marker = prefix / "share/ament_index/resource_index/packages" / package
        if marker.is_file():
            path = prefix / "lib" / package / binary
            return path if path.is_file() and os.access(path, os.X_OK) else None
    return None


async def inventory(services, discovery, applier, ready) -> list[dict[str, Any]]:
    live = set(discovery.live_nodes())
    profile = workspace()
    rows = []
    states = {}
    for spec in CATALOG:
        node = spec["node"]
        unit = services.unit_of(node)
        path = executable(spec["id"], spec["binary"])
        row = dict(spec, unit=unit, executable=str(path) if path else None,
                   alive=node in live, ready=node in live and ready(node),
                   state="unknown", reason="", group=[])
        rows.append(row)
        if (not unit or not profile["path"] or not profile["root"]
                or profile["root"] != os.getenv("AV_CONFIG_LIVE_ROOT")
                or applier.systemctl_scope != "user"):
            row["reason"] = "현재 프로필에 사용자 서비스를 연결하세요."
            continue
        camera = unit == "av-usb-cam.service" and spec["id"] == "usb_cam"
        standalone = (unit == f"av-velodyne-standalone-{profile['domain']}.service"
                      and spec["id"] == "velodyne_driver")
        if not (camera or standalone) and unit != os.getenv("AV_CONFIG_LIVE_UNIT"):
            row["reason"] = "현재 워크스페이스의 실행 서비스 설정이 필요합니다."
            continue
        if unit not in states:
            try:
                states[unit] = await applier.unit_state(unit)
            except ApplyError:
                states[unit] = {}
        state = states[unit]
        if state.get("LoadState") != "loaded":
            row["reason"] = "사용자 서비스 설치 및 systemd 연결을 확인하세요."
        elif (camera or standalone) and state.get("WorkingDirectory") != profile["root"]:
            row["reason"] = "서비스의 작업 경로가 현재 프로필과 다릅니다."
        else:
            row["state"] = state.get("ActiveState", "unknown")

    selected = selection.read(profile["root"]) if profile["root"] else None
    for row in rows:
        unit = row["unit"]
        shared = bool(unit and unit == os.getenv("AV_CONFIG_LIVE_UNIT"))
        row["managed"] = row["state"] == "active" and (
            not shared or selected is None or row["node"] in selected)
    for row in rows:
        unit = row["unit"]
        row["group"] = [r["label"] for r in rows if r is not row and r["managed"]
                        and r["unit"] == unit]
        if row["reason"]:
            continue
        if row["managed"]:
            row["reason"] = "이미 실행 중입니다."
        elif not row["executable"]:
            row["reason"] = "드라이버 설치 및 실행 권한을 확인하세요."
        elif row["state"] not in ("inactive", "failed", "active"):
            row["reason"] = "서비스 상태 전환 중입니다."
        elif row["alive"] or (row["state"] != "active" and any(
                r["alive"] for r in rows if r["unit"] == unit)):
            row["reason"] = "같은 ROS 노드가 이미 실행 중입니다. 기존 실행을 확인하세요."
    return rows
