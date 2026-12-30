"""Stop managed sensor services before the new web process accepts writes."""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path


def ctl(*args):
    return subprocess.run(["systemctl", "--user", *args], check=True, text=True,
                          stdout=subprocess.PIPE, timeout=35).stdout.strip()


def digest(path):
    return hashlib.sha256(str(path).encode()).hexdigest()[:12]


def groups(root, domain):
    from live_config import read_yaml

    primary = f"av-live-sensors-{digest(root)}-{domain}.service"
    allowed = {primary, "av-usb-cam.service", f"av-velodyne-standalone-{domain}.service"}
    result = {}
    for entry in read_yaml(root / "services.yaml")["subsystems"].values():
        unit = entry.get("unit")
        if unit in allowed:
            if unit != primary and ctl("show", unit, "-p", "WorkingDirectory", "--value") != str(root):
                raise ValueError(f"{unit} does not belong to {root}")
            result.setdefault(unit, set()).update(entry["nodes"])
    return result


def running():
    output = ctl("list-units", "--state=active,activating,reloading", "--plain",
                 "--no-legend", "--no-pager", "--type=service")
    return {line.split()[0] for line in output.splitlines() if line.strip()}


def wait_stopped(expected):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        graph = subprocess.run(["ros2", "node", "list", "--no-daemon", "--spin-time", "2"],
                               check=True, capture_output=True, text=True, timeout=8)
        nodes = set(graph.stdout.splitlines())
        if not nodes.intersection(expected):
            return
    raise RuntimeError(f"Sensor nodes still visible: {expected & nodes}")


def transfer(source, target, journal):
    # Both profiles can have active units when recovering from a read-only tab.
    managed = {**source, **target}
    old = sorted(running().intersection(managed))
    if not old:
        return
    journal.write_text(json.dumps(old))
    ctl("stop", *old)
    wait_stopped(set().union(*(managed[u] for u in old)))
    if running().intersection(managed):
        raise RuntimeError("Sensor services are still running")


def restore(journal):
    if journal.exists():
        ctl("start", *json.loads(journal.read_text()))
        journal.unlink()


def main():
    from live_config import install_unit

    env = os.environ
    root = Path(env["AV_CONFIG_LIVE_ROOT"])
    domain = env["ROS_DOMAIN_ID"]
    workspace = Path(env["AV_CONFIG_SENSOR_WORKSPACE"])
    unit = env["AV_CONFIG_LIVE_UNIT"]
    if ctl("show", unit, "-p", "LoadState", "--value") == "not-found":
        install_unit(root, workspace, unit)
    services = {}
    for key in ("MAP", "VLS"):
        other = Path(env[f"AV_CONFIG_{key}_WORKSPACE"]).resolve()
        if other == workspace:
            continue
        source = root.parent / f"{other.name}-{digest(other)}-{domain}"
        if (source / "services.yaml").is_file():
            services.update(groups(source, domain))
    transfer(services, groups(root, domain), Path(env["AV_CONFIG_HANDOVER"]))


if __name__ == "__main__":
    main()
