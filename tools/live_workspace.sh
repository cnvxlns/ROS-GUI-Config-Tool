#!/usr/bin/env bash
# Resolve the existing sensor workspace without sourcing ROS or opening devices.
# Workspace locations differ per machine, so they are set in the project's
# untracked .env file (template: .env.example):
#   ROS_CONFIG_SENSOR_WORKSPACE  a workspace path, or the name map or vls
#   ROS_CONFIG_MAP_WORKSPACE     the path that map stands for
#   ROS_CONFIG_VLS_WORKSPACE     the path that vls stands for

# Apply the project's .env. Its values replace those already in the environment,
# so every terminal follows the file, including one that sourced live_env.sh before.
ros_config_load_env() {
    local ros_config_env_file ros_config_status=0 ros_config_allexport=+a
    ros_config_env_file=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)/.env || return
    [[ -f $ros_config_env_file ]] || return 0
    [[ $- == *a* ]] && ros_config_allexport=-a
    set -a
    source "$ros_config_env_file" || ros_config_status=$?
    set "$ros_config_allexport"
    return "$ros_config_status"
}

ros_config_is_sensor_workspace() {
    [[ -n $1 && -f "$1/run_live_1_sensors.sh" && -f "$1/config/live_env.sh" ]]
}

ros_config_select_sensor_workspace() {
    ros_config_load_env || return
    local ros_config_requested=${ROS_CONFIG_SENSOR_WORKSPACE:-}
    local ros_config_candidate ros_config_project ros_config_name_variable=
    ros_config_project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)

    case "$ros_config_requested" in
        map)
            ros_config_name_variable=ROS_CONFIG_MAP_WORKSPACE
            ros_config_requested=${ROS_CONFIG_MAP_WORKSPACE:-}
            ;;
        vls)
            ros_config_name_variable=ROS_CONFIG_VLS_WORKSPACE
            ros_config_requested=${ROS_CONFIG_VLS_WORKSPACE:-}
            ;;
        '')
            for ros_config_candidate in "${ROS_CONFIG_MAP_WORKSPACE:-}" "${ROS_CONFIG_VLS_WORKSPACE:-}"; do
                if ros_config_is_sensor_workspace "$ros_config_candidate"; then
                    ros_config_requested=$ros_config_candidate
                    break
                fi
            done
            ;;
    esac

    if [[ -z $ros_config_requested ]]; then
        if [[ -n $ros_config_name_variable ]]; then
            printf 'ROS_CONFIG_SENSOR_WORKSPACE=%s needs %s set to the path of that workspace.\n' \
                "$ROS_CONFIG_SENSOR_WORKSPACE" "$ros_config_name_variable"
        else
            printf '%s\n' \
                'No sensor workspace selected. Set ROS_CONFIG_SENSOR_WORKSPACE to a workspace path, or point ROS_CONFIG_MAP_WORKSPACE or ROS_CONFIG_VLS_WORKSPACE at one.'
        fi >&2
        printf 'Local settings belong in %s (template: .env.example).\n' "$ros_config_project/.env" >&2
        return 2
    fi
    if ! ros_config_is_sensor_workspace "$ros_config_requested"; then
        printf 'Not a sensor workspace: %s (it needs run_live_1_sensors.sh and config/live_env.sh).\n' \
            "$ros_config_requested" >&2
        return 2
    fi
    ros_config_requested=$(cd -- "$ros_config_requested" && pwd -P) || return
    if [[ $ros_config_requested == "$ros_config_project" ]]; then
        printf 'Select a sensor workspace, not this wrapper project.\n' >&2
        return 2
    fi
    export ROS_CONFIG_SENSOR_WORKSPACE=$ros_config_requested
}

# Keep each workspace/domain's settings and restart target paired.
ros_config_live_profile() {
    local workspace_id unit_id
    workspace_id=$(printf '%s' "$ROS_CONFIG_SENSOR_WORKSPACE" | sha256sum) || return
    local profile="$(basename -- "$ROS_CONFIG_SENSOR_WORKSPACE")-${workspace_id:0:12}-$ROS_DOMAIN_ID"
    export ROS_CONFIG_LIVE_ROOT="$(realpath -m -- "${ROS_CONFIG_ROOT:-$HOME/ros_config}/live/$profile")"
    unit_id=$(printf '%s' "$ROS_CONFIG_LIVE_ROOT" | sha256sum) || return
    export ROS_CONFIG_LIVE_UNIT="ros-live-sensors-${unit_id:0:12}-$ROS_DOMAIN_ID.service"
}
