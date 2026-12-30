"""Verify that the sensor workspace comes from .env and the environment alone."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[3]
SCRIPTS = ("tools/live_workspace.sh", "config/live_env.sh", "run_config_app.sh")
SELECT = 'source "$1" && ros_config_select_sensor_workspace && printf %s "$ROS_CONFIG_SENSOR_WORKSPACE"'


def make_workspace(path: Path) -> Path:
    (path / "config").mkdir(parents=True)
    (path / "run_live_1_sensors.sh").touch()
    (path / "config/live_env.sh").write_text(
        "export ROS_DOMAIN_ID=${MAP_LIVE_ROS_DOMAIN_ID:-45} ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST\n"
    )
    return path.resolve()


def bash(project: Path, home: Path, *command: str, **variables: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", *command], capture_output=True, text=True, cwd=project,
        env={"PATH": os.environ["PATH"], "HOME": str(home), **variables},
    )


def select(project: Path, home: Path, **variables: str) -> subprocess.CompletedProcess[str]:
    library = str(project / "tools/live_workspace.sh")
    return bash(project, home, "-c", SELECT, "bash", library, **variables)


@pytest.fixture
def project(tmp_path):
    """A copy of the scripts, so that the developer's own .env stays out of the tests."""
    root = tmp_path / "project"
    for script in SCRIPTS:
        (root / script).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPOSITORY / script, root / script)
    return root.resolve()


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    path.mkdir()
    return path.resolve()


def test_path_is_used_as_given(tmp_path, project, home):
    workspace = make_workspace(tmp_path / "any_ws")
    selected = select(project, home, ROS_CONFIG_SENSOR_WORKSPACE=str(workspace))
    assert selected.stdout == str(workspace)


@pytest.mark.parametrize("name", ["map", "vls"])
def test_name_stands_for_the_registered_path(tmp_path, project, home, name):
    workspace = make_workspace(tmp_path / "registered_ws")
    registered = {f"ROS_CONFIG_{name.upper()}_WORKSPACE": str(workspace)}
    selected = select(project, home, ROS_CONFIG_SENSOR_WORKSPACE=name, **registered)
    assert selected.stdout == str(workspace)


def test_unset_selection_prefers_map_then_vls(tmp_path, project, home):
    map_ws = make_workspace(tmp_path / "first")
    vls_ws = make_workspace(tmp_path / "second")
    both = {"ROS_CONFIG_MAP_WORKSPACE": str(map_ws), "ROS_CONFIG_VLS_WORKSPACE": str(vls_ws)}
    assert select(project, home, **both).stdout == str(map_ws)
    assert select(project, home, ROS_CONFIG_VLS_WORKSPACE=str(vls_ws)).stdout == str(vls_ws)
    both["ROS_CONFIG_MAP_WORKSPACE"] = str(tmp_path / "missing")
    assert select(project, home, **both).stdout == str(vls_ws)


def test_no_workspace_location_is_built_in(project, home):
    make_workspace(home / "map_ws")
    unset = select(project, home)
    assert unset.returncode == 2
    assert "No sensor workspace selected" in unset.stderr
    assert str(project / ".env") in unset.stderr
    named = select(project, home, ROS_CONFIG_SENSOR_WORKSPACE="map")
    assert named.returncode == 2
    assert "ROS_CONFIG_MAP_WORKSPACE" in named.stderr


def test_rejects_directories_that_are_not_sensor_workspaces(tmp_path, project, home):
    plain = tmp_path / "colcon_ws"
    (plain / "install").mkdir(parents=True)
    not_a_workspace = select(project, home, ROS_CONFIG_SENSOR_WORKSPACE=str(plain))
    assert not_a_workspace.returncode == 2
    assert "Not a sensor workspace" in not_a_workspace.stderr
    (project / "run_live_1_sensors.sh").touch()
    wrapper = select(project, home, ROS_CONFIG_SENSOR_WORKSPACE=str(project))
    assert wrapper.returncode == 2
    assert "not this wrapper project" in wrapper.stderr


def test_env_file_overrides_the_environment(tmp_path, project, home):
    map_ws = make_workspace(home / "map_ws")
    vls_ws = make_workspace(tmp_path / "vls_ws")
    (project / ".env").write_text(
        "ROS_CONFIG_MAP_WORKSPACE=~/map_ws\n"
        f"ROS_CONFIG_VLS_WORKSPACE={vls_ws}\n"
        "ROS_CONFIG_SENSOR_WORKSPACE=map\n"
    )
    assert select(project, home).stdout == str(map_ws)
    assert select(project, home, ROS_CONFIG_SENSOR_WORKSPACE="vls").stdout == str(map_ws)


def test_environment_selects_when_env_file_only_registers_paths(tmp_path, project, home):
    map_ws = make_workspace(tmp_path / "map_ws")
    vls_ws = make_workspace(tmp_path / "vls_ws")
    (project / ".env").write_text(
        f"ROS_CONFIG_MAP_WORKSPACE={map_ws}\nROS_CONFIG_VLS_WORKSPACE={vls_ws}\n"
    )
    assert select(project, home).stdout == str(map_ws)
    assert select(project, home, ROS_CONFIG_SENSOR_WORKSPACE="vls").stdout == str(vls_ws)


def test_terminal_that_already_loaded_the_env_file_follows_a_later_switch(tmp_path, project, home):
    map_ws = make_workspace(tmp_path / "map_ws")
    vls_ws = make_workspace(tmp_path / "vls_ws")
    env_file = project / ".env"
    env_file.write_text(
        f"ROS_CONFIG_MAP_WORKSPACE={map_ws}\nROS_CONFIG_VLS_WORKSPACE={vls_ws}\n"
        "ROS_CONFIG_SENSOR_WORKSPACE=map\n"
    )
    switched = bash(
        project, home, "-c",
        f'{SELECT} && sed -i "s/=map$/=vls/" "$2" && echo && {SELECT}',
        "bash", str(project / "tools/live_workspace.sh"), str(env_file),
    )
    assert switched.stdout == f"{map_ws}\n{vls_ws}"


def test_env_file_values_reach_child_processes_without_leaving_allexport_on(project, home):
    (project / ".env").write_text("MAP_LIVE_ROS_DOMAIN_ID=46\n")
    child = "printf %s \"$MAP_LIVE_ROS_DOMAIN_ID|${later:-not exported}\""
    loaded = bash(
        project, home, "-c", 'source "$1" && ros_config_load_env && later=1 && bash -c "$2"',
        "bash", str(project / "tools/live_workspace.sh"), child,
    )
    assert loaded.stdout == "46|not exported"


def test_web_app_takes_its_settings_from_the_env_file(tmp_path, project, home):
    workspace = make_workspace(tmp_path / "map_ws")
    (project / ".env").write_text(
        f"ROS_CONFIG_MAP_WORKSPACE={workspace}\nMAP_LIVE_ROS_DOMAIN_ID=46\n"
        f"ROS_CONFIG_PYTHON={sys.executable}\nROS_CONFIG_PORT=9090\n"
    )
    preview = bash(project, home, str(project / "run_config_app.sh"), "--dry-run")
    assert preview.returncode == 0, preview.stderr
    assert f"Sensor workspace: {workspace}\nROS_DOMAIN_ID=46; discovery=LOCALHOST\n" in preview.stdout
    assert f"Config root: {home}/ros_config/live/map_ws-" in preview.stdout
    assert "Web: http://127.0.0.1:9090/" in preview.stdout
    assert "PREVIEW ONLY" in preview.stdout
