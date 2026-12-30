"""Only operator-configured workspaces are selectable from the browser."""
import asyncio
import os
import subprocess
from pathlib import Path

from .drivers import workspace
from .services_map import ServicesMap


def choices():
    if os.getenv("AV_CONFIG_WEB_SWITCH") != "1":
        return {}
    result = {}
    for key in ("map", "vls"):
        path = Path(os.getenv(f"AV_CONFIG_{key.upper()}_WORKSPACE", ""))
        if (path.is_absolute() and (path / "run_live_1_sensors.sh").is_file()
                and (path / "config/live_env.sh").is_file()):
            result[key] = str(path.resolve())
    return result


def _foreign(root, domain):
    # Profiles in one DDS domain see one ROS graph, even after a web restart.
    try:
        owners = {}
        current = ServicesMap.load(root / "services.yaml")
        own = {s.unit for s in current.subsystems.values()}
        for path in root.parent.glob(f"*-{domain}/services.yaml"):
            if path.parent == root:
                continue
            for sub in ServicesMap.load(path).subsystems.values():
                if sub.unit and sub.unit not in own:
                    owners[sub.unit] = path.parent.name
        if not owners:
            return None
        output = subprocess.run(
            ["systemctl", "--user", "list-units", "--state=active,activating",
             "--no-legend", "--plain", "--no-pager", "--type=service"],
            check=True, capture_output=True, text=True, timeout=3,
        ).stdout
        for line in output.splitlines():
            if line.strip() and line.split()[0] in owners:
                return f"{owners[line.split()[0]]} 센서 실행 중 · 현재 프로필은 읽기 전용입니다."
    except Exception:
        return "다른 프로필의 센서 실행 상태를 확인할 수 없어 변경을 잠갔습니다."
    return None


async def conflict():
    if os.getenv("AV_CONFIG_WEB_SWITCH") == "1":
        info = workspace()
        return await asyncio.to_thread(_foreign, Path(info["root"]), info["domain"])
    return None
