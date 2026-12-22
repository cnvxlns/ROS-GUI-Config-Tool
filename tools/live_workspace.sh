#!/usr/bin/env bash
# Resolve the existing sensor workspace without sourcing ROS or opening devices.
# Workspace locations differ per machine, so they are set in the project's
# untracked .env file (template: .env.example):
#   AV_CONFIG_SENSOR_WORKSPACE  a workspace path, or the name map or vls
#   AV_CONFIG_MAP_WORKSPACE     the path that map stands for
#   AV_CONFIG_VLS_WORKSPACE     the path that vls stands for

# Apply the project's .env. Its values replace those already in the environment,
# so every terminal follows the file, including one that sourced live_env.sh before.
av_config_load_env() {
    local av_config_env_file av_config_status=0 av_config_allexport=+a
    av_config_env_file=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)/.env || return
    [[ -f $av_config_env_file ]] || return 0
    [[ $- == *a* ]] && av_config_allexport=-a
    set -a
    source "$av_config_env_file" || av_config_status=$?
    set "$av_config_allexport"
    return "$av_config_status"
}

av_config_is_sensor_workspace() {
    [[ -n $1 && -f "$1/run_live_1_sensors.sh" && -f "$1/config/live_env.sh" ]]
}

av_config_select_sensor_workspace() {
    av_config_load_env || return
    local av_config_requested=${AV_CONFIG_SENSOR_WORKSPACE:-}
    local av_config_candidate av_config_project av_config_name_variable=
    av_config_project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)

    case "$av_config_requested" in
        map)
            av_config_name_variable=AV_CONFIG_MAP_WORKSPACE
            av_config_requested=${AV_CONFIG_MAP_WORKSPACE:-}
            ;;
        vls)
            av_config_name_variable=AV_CONFIG_VLS_WORKSPACE
            av_config_requested=${AV_CONFIG_VLS_WORKSPACE:-}
            ;;
        '')
            for av_config_candidate in "${AV_CONFIG_MAP_WORKSPACE:-}" "${AV_CONFIG_VLS_WORKSPACE:-}"; do
                if av_config_is_sensor_workspace "$av_config_candidate"; then
                    av_config_requested=$av_config_candidate
                    break
                fi
            done
            ;;
    esac

    if [[ -z $av_config_requested ]]; then
        if [[ -n $av_config_name_variable ]]; then
            printf 'AV_CONFIG_SENSOR_WORKSPACE=%s needs %s set to the path of that workspace.\n' \
                "$AV_CONFIG_SENSOR_WORKSPACE" "$av_config_name_variable"
        else
            printf '%s\n' \
                'No sensor workspace selected. Set AV_CONFIG_SENSOR_WORKSPACE to a workspace path, or point AV_CONFIG_MAP_WORKSPACE or AV_CONFIG_VLS_WORKSPACE at one.'
        fi >&2
        printf 'Local settings belong in %s (template: .env.example).\n' "$av_config_project/.env" >&2
        return 2
    fi
    if ! av_config_is_sensor_workspace "$av_config_requested"; then
        printf 'Not a sensor workspace: %s (it needs run_live_1_sensors.sh and config/live_env.sh).\n' \
            "$av_config_requested" >&2
        return 2
    fi
    av_config_requested=$(cd -- "$av_config_requested" && pwd -P) || return
    if [[ $av_config_requested == "$av_config_project" ]]; then
        printf 'Select a sensor workspace, not this wrapper project.\n' >&2
        return 2
    fi
    export AV_CONFIG_SENSOR_WORKSPACE=$av_config_requested
}

# Keep each workspace/domain's settings and restart target paired.
av_config_live_profile() {
    local workspace_id unit_id
    workspace_id=$(printf '%s' "$AV_CONFIG_SENSOR_WORKSPACE" | sha256sum) || return
    local profile="$(basename -- "$AV_CONFIG_SENSOR_WORKSPACE")-${workspace_id:0:12}-$ROS_DOMAIN_ID"
    export AV_CONFIG_LIVE_ROOT="$(realpath -m -- "${AV_CONFIG_ROOT:-$HOME/av_config}/live/$profile")"
    unit_id=$(printf '%s' "$AV_CONFIG_LIVE_ROOT" | sha256sum) || return
    export AV_CONFIG_LIVE_UNIT="av-live-sensors-${unit_id:0:12}-$ROS_DOMAIN_ID.service"
}
