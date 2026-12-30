#!/usr/bin/env bash
set -eo pipefail
ros_config_project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
    cat <<'USAGE'
Usage: ./run_config_app.sh [--dry-run]

Start the web app in the existing live sensor workspace's ROS environment.
ROS_CONFIG_SENSOR_WORKSPACE=map (default when available), vls, or a workspace path.
map and vls stand for the paths in ROS_CONFIG_MAP_WORKSPACE and ROS_CONFIG_VLS_WORKSPACE.
Live profiles are stored under ROS_CONFIG_ROOT/live (default: ~/ros_config/live).
ROS_CONFIG_HOST/PORT defaults to 127.0.0.1:8080.
ROS_CONFIG_PYTHON defaults to this project's .venv/bin/python.
Set these in this project's .env (template: .env.example); it overrides the shell environment.
--dry-run prints the environment and command without starting the app.
USAGE
    exit 0
fi
if (( $# > 1 )) || { (( $# == 1 )) && [[ $1 != --dry-run ]]; }; then
    printf 'Usage: ./run_config_app.sh [--dry-run]\n' >&2
    exit 2
fi
# Read .env before the first setting is used; live_env.sh would load it too late for these.
source "$ros_config_project/tools/live_workspace.sh"
ros_config_load_env
ros_config_python=${ROS_CONFIG_PYTHON:-"$ros_config_project/.venv/bin/python"}
if [[ ! -x $ros_config_python ]]; then
    printf 'Python environment not found: %s. Follow the native setup in README.md.\n' "$ros_config_python" >&2
    exit 2
fi
export ROS_CONFIG_HOST=${ROS_CONFIG_HOST:-127.0.0.1}
export ROS_CONFIG_PORT=${ROS_CONFIG_PORT:-8080}
source "$ros_config_project/config/live_env.sh"
ros_config_live_profile
export ROS_CONFIG_ROOT=$ROS_CONFIG_LIVE_ROOT
export ROS_CONFIG_SYSTEMCTL_USER=1
# The sensor dependency cache includes Pydantic 1; the web app needs its venv's
# Pydantic 2 first, while retaining ROS libraries and driver service types.
ros_config_site_packages=$("$ros_config_python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export PYTHONPATH="$ros_config_project/src/ros_config:$ros_config_site_packages${PYTHONPATH:+:$PYTHONPATH}"
printf 'Sensor workspace: %s\nROS_DOMAIN_ID=%s; discovery=%s\nConfig root: %s\nSensor unit: %s\nWeb: http://%s:%s/\n' \
    "$ROS_CONFIG_SENSOR_WORKSPACE" "$ROS_DOMAIN_ID" "$ROS_AUTOMATIC_DISCOVERY_RANGE" \
    "$ROS_CONFIG_ROOT" "$ROS_CONFIG_LIVE_UNIT" "$ROS_CONFIG_HOST" "$ROS_CONFIG_PORT"
if [[ ${1:-} == --dry-run ]]; then
    printf 'PREVIEW ONLY: '
    printf '%q ' "$ros_config_python" -m ros_config.main
    printf '\n'
    exit 0
fi
"$ros_config_python" "$ros_config_project/tools/live_config.py" prepare \
    "$ROS_CONFIG_ROOT" "$ROS_CONFIG_SENSOR_WORKSPACE" "$ROS_CONFIG_LIVE_UNIT"
exec "$ros_config_python" -m ros_config.main
