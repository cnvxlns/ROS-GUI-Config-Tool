"""run_node.sh 가 준비 작업을 시작하기 전에 거르는 것들. ROS 2 가 필요 없다."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[3]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "tools").mkdir(parents=True)
    for script in ("run_node.sh", "tools/live_workspace.sh"):
        shutil.copy(REPOSITORY / script, root / script)
    return root


def run(project: Path, *args: str, **variables: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(project / "run_node.sh"), *args], capture_output=True, text=True, timeout=30,
        env={"PATH": os.environ["PATH"], "HOME": str(project.parent), **variables},
    )


def test_help_and_unknown_option(project):
    assert run(project, "--help").returncode == 0
    assert run(project, "--bogus").returncode == 2


def test_missing_ros_setup_is_named(project):
    result = run(project, ROS_CONFIG_ROS_SETUP="/missing/setup.bash")
    assert result.returncode == 1
    assert "/missing/setup.bash" in result.stderr


def test_port_in_use_stops_before_anything_is_prepared(project):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        (project / ".env").write_text(f"ROS_CONFIG_PORT={port}\n")
        result = run(project, ROS_DISTRO="jazzy", AMENT_PREFIX_PATH="/opt/ros/jazzy")
    assert result.returncode == 1
    assert f"Cannot listen on 127.0.0.1:{port}" in result.stderr
    assert not (project / ".venv").exists()
