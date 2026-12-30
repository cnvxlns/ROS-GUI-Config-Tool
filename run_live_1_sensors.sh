#!/usr/bin/env bash
set -eo pipefail
ros_config_project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
    cat <<'USAGE'
Usage: ./run_live_1_sensors.sh [--select] [--dry-run] [name:=value ...]
       ./run_live_1_sensors.sh --managed | --stop

Run the existing terminal 1 command: Ouster + Velodyne + INS/NTRIP + sensor TF.
All arguments and the original sensor/NTRIP defaults are passed through.
ROS_CONFIG_SENSOR_WORKSPACE=map (default when available), vls, or a workspace path.
map and vls stand for the paths in ROS_CONFIG_MAP_WORKSPACE and ROS_CONFIG_VLS_WORKSPACE.
Set these in this project's .env (template: .env.example); it overrides the shell environment.
./run_config_app.sh in another terminal reads the same file, so both use one workspace.
Stop the sensors with Ctrl+C in this terminal.
--managed starts the same sensor launch under user systemd for web changes.
Stop that launch with --stop, and read its log with journalctl --user -fu UNIT.
USAGE
    exit 0
fi
source "$ros_config_project/tools/live_workspace.sh"
ros_config_select_sensor_workspace
printf 'Sensor workspace: %s\n' "$ROS_CONFIG_SENSOR_WORKSPACE" >&2
if [[ ${1:-} == --managed || ${1:-} == --stop ]]; then
    if (( $# != 1 )); then
        printf 'Pass --managed or --stop on its own.\n' >&2
        exit 2
    fi
    source "$ros_config_project/config/live_env.sh"
    ros_config_live_profile
    if [[ $1 == --stop ]]; then
        exec systemctl --user stop "$ROS_CONFIG_LIVE_UNIT"
    fi
    if systemctl --user is-active --quiet "$ROS_CONFIG_LIVE_UNIT"; then
        printf 'Sensor unit already running: %s\n' "$ROS_CONFIG_LIVE_UNIT"
        exit 0
    fi
    live_nodes=$(timeout 8s ros2 node list --no-daemon)
    if grep -Eqx '/(ouster/os_driver|velodyne_driver_node|advanced_navigation_driver_20hz|ins_ntrip_relay)' <<< "$live_nodes"; then
        printf 'Sensors are already running in ROS domain %s. Stop that launch before using --managed.\n' "$ROS_DOMAIN_ID" >&2
        exit 1
    fi
    ros_config_python=${ROS_CONFIG_PYTHON:-"$ros_config_project/.venv/bin/python"}
    "$ros_config_python" "$ros_config_project/tools/live_config.py" install-unit \
        "$ROS_CONFIG_LIVE_ROOT" "$ROS_CONFIG_SENSOR_WORKSPACE" "$ROS_CONFIG_LIVE_UNIT"
    systemctl --user start "$ROS_CONFIG_LIVE_UNIT"
    printf 'Sensor unit: %s\n' "$ROS_CONFIG_LIVE_UNIT"
    exit 0
fi
exec bash "$ROS_CONFIG_SENSOR_WORKSPACE/run_live_1_sensors.sh" "$@"
