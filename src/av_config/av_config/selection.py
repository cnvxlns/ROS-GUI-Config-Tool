"""The shared launch reads the selected ROS nodes on each service start."""
import os
import tempfile
from pathlib import Path

SWITCHES = {
    "/ouster/os_driver": "ouster",
    "/advanced_navigation_driver_20hz": "ins",
    "/velodyne_driver_node": "velodyne",
}
TOPICS = {
    "/os1_cloud_node/points": "/ouster/os_driver",
    "/INS/Imu": "/advanced_navigation_driver_20hz",
    "/velodyne_points": "/velodyne_driver_node",
}
COMPANIONS = {
    "/velodyne_transform_node": "/velodyne_driver_node",
    "/ins_ntrip_relay": "/advanced_navigation_driver_20hz",
}


def read(root):
    try:
        return set((Path(root) / ".driver-selection").read_text().splitlines())
    except FileNotFoundError:
        return None  # Legacy terminal launch uses workspace defaults.


def write(root, nodes):
    path = Path(root) / ".driver-selection"
    if nodes is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
        stream.write("\n".join(sorted(nodes)))
    Path(stream.name).replace(path)


def filter_nodes(unit, nodes):
    if unit != os.getenv("AV_CONFIG_LIVE_UNIT") or not os.getenv("AV_CONFIG_LIVE_ROOT"):
        return nodes
    selected = read(os.environ["AV_CONFIG_LIVE_ROOT"])
    if selected is None:
        return nodes
    return [n for n in nodes if COMPANIONS.get(n, n) not in SWITCHES
            or COMPANIONS.get(n, n) in selected]


def arguments(root):
    selected = read(root)
    if selected is None:
        return []
    return [f"{key}:={str(node in selected).lower()}" for node, key in SWITCHES.items()]
