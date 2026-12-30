#!/usr/bin/env bash
# Source this in the app/inspection terminal to join the sensor launch's domain.
ros_config_live_project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ros_config_live_project/tools/live_workspace.sh"
ros_config_select_sensor_workspace || return
source "$ROS_CONFIG_SENSOR_WORKSPACE/config/live_env.sh" || return
# Keep the selected driver's dependencies and service types visible to the app.
export PYTHONPATH="$ros_config_live_project/src/ros_config${PYTHONPATH:+:$PYTHONPATH}"
export ROS_LOG_DIR="$ros_config_live_project/log/ros"
unset ros_config_live_project
