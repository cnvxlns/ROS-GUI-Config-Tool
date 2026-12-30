#!/usr/bin/env bash
# Clone, then run this: prepares what is missing and starts the web app as a ROS 2 node.
set -eo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cache=$project/.cache

# Pinned downloads, used only when the machine lacks pip or a recent enough Node.js.
pip_wheel=pip-25.3-py3-none-any.whl
pip_url=https://files.pythonhosted.org/packages/44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/$pip_wheel
pip_sha256=9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd
node_version=v22.24.0
node_sha256_x64=d97f6cf3dcda8aac8401ffc168b0e6b6debb387a10816752e40e4bc88de33fa2
node_sha256_arm64=2c80687029b236cb3db838be270e061391b6cee0bf32ac9aa303a3f15c405152

usage() {
    cat <<'USAGE'
Usage: ./run_node.sh [--setup-only]

Start the web app as the ROS 2 node /ros_config_app and serve it on
http://127.0.0.1:8080/. It joins the ROS graph next to the nodes already running;
it does not start, stop or restart them. No sensor workspace is needed.

The first run prepares the project without sudo (needs internet access):
Python packages in .venv, the web UI, and a config root with no sensors registered.
Later runs reuse them and need no network.

Settings, from the environment or this project's .env (.env wins):
  ROS_DOMAIN_ID        must equal the sensors' domain (default: 0)
  ROS_CONFIG_ROS_SETUP  setup.bash to source (default: the one in /opt/ros;
                       not used when ROS 2 is already sourced)
  ROS_CONFIG_HOST/PORT  default 127.0.0.1:8080
  ROS_CONFIG_ROOT       settings are kept in its node/ directory (default: ~/ros_config)

--setup-only prepares everything and exits without starting the node.
USAGE
}

fail() {
    printf '%s\n' "$@" >&2
    exit 1
}

# download URL SHA256 DESTINATION
download() {
    local partial=$3.part
    mkdir -p "$(dirname -- "$3")"
    curl -fL --retry 2 --connect-timeout 15 -sS -o "$partial" "$1" ||
        fail "Download failed: $1" 'The first run needs internet access.'
    printf '%s  %s\n' "$2" "$partial" | sha256sum --check --status ||
        fail "Checksum mismatch: $1"
    mv -- "$partial" "$3"
}

source_ros() {
    if [[ -z ${ROS_DISTRO:-} || -z ${AMENT_PREFIX_PATH:-} ]]; then
        local setup=${ROS_CONFIG_ROS_SETUP:-} found
        if [[ -z $setup ]]; then
            found=(/opt/ros/*/setup.bash)
            [[ -f ${found[0]} ]] || fail 'ROS 2 not found in /opt/ros. Source it first or set ROS_CONFIG_ROS_SETUP.'
            (( ${#found[@]} == 1 )) ||
                fail "Several ROS 2 versions found: ${found[*]}" 'Source one first or set ROS_CONFIG_ROS_SETUP.'
            setup=${found[0]}
        fi
        [[ -f $setup ]] || fail "No such file: $setup (ROS_CONFIG_ROS_SETUP)"
        source "$setup"
    fi
}

prepare_python() {
    local stamp=$cache/python.stamp wanted
    wanted=$(sha256sum < "$project/requirements.txt")
    if [[ ! -x $python ]]; then
        printf 'Preparing Python environment...\n'
        # ROS 2 binaries belong to the system Python. --without-pip works without python3-venv.
        /usr/bin/python3 -m venv --system-site-packages --without-pip "$project/.venv"
    elif [[ -f $stamp && $(< "$stamp") == "$wanted" ]]; then
        return
    fi
    [[ -f $cache/$pip_wheel ]] || download "$pip_url" "$pip_sha256" "$cache/$pip_wheel"
    # A sourced ROS overlay may carry older copies of these packages; do not count them as installed.
    env -u PYTHONPATH "$python" "$cache/$pip_wheel/pip" install --quiet --disable-pip-version-check \
        -r "$project/requirements.txt" || fail 'Installing the Python packages failed.'
    mkdir -p "$cache"
    printf '%s\n' "$wanted" > "$stamp"
}

node_is_usable() {
    command -v npm > /dev/null && node -e '
        const [major, minor] = process.versions.node.split(".").map(Number)
        process.exit(major >= 24 || (major === 22 && minor >= 12) || (major === 20 && minor >= 19) ? 0 : 1)
    ' 2> /dev/null
}

prepare_ui() {
    local static=$project/src/ros_config/ros_config/static stamp=$cache/ui.stamp wanted
    wanted=$(cd "$project/frontend" &&
        find src index.html package.json package-lock.json vite.config.ts tsconfig*.json -type f -print0 |
        LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum)
    if [[ -f $static/index.html && -f $stamp && $(< "$stamp") == "$wanted" ]]; then
        return
    fi
    printf 'Building the web UI...\n'
    (
        if ! node_is_usable; then
            case $(uname -m) in
                x86_64) arch=x64 sha256=$node_sha256_x64 ;;
                aarch64) arch=arm64 sha256=$node_sha256_arm64 ;;
                *) fail "No Node.js download for $(uname -m). Install Node.js 22 and run this again." ;;
            esac
            name=node-$node_version-linux-$arch
            if [[ ! -x $cache/$name/bin/node ]]; then
                download "https://nodejs.org/dist/$node_version/$name.tar.xz" "$sha256" "$cache/$name.tar.xz"
                rm -rf -- "$cache/node.partial"
                mkdir "$cache/node.partial"
                tar -xJf "$cache/$name.tar.xz" -C "$cache/node.partial"
                mv -- "$cache/node.partial/$name" "$cache/$name"
                rm -rf -- "$cache/node.partial" "$cache/$name.tar.xz"
            fi
            export PATH="$cache/$name/bin:$PATH"
        fi
        export NPM_CONFIG_UPDATE_NOTIFIER=false
        cd "$project/frontend"
        npm ci --no-audit --no-fund --loglevel=error
        npm run --silent build
    ) || fail 'Building the web UI failed.'
    mkdir -p "$cache"
    printf '%s\n' "$wanted" > "$stamp"
}

setup_only=
case ${1:-} in
    '') ;;
    -h | --help) usage; exit 0 ;;
    --setup-only) setup_only=1 ;;
    *) usage >&2; exit 2 ;;
esac
(( $# <= 1 )) || { usage >&2; exit 2; }

source "$project/tools/live_workspace.sh"
ros_config_load_env
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
    fail 'Python 3.11 or newer is required (Ubuntu 24.04 with ROS 2 Jazzy).'
source_ros

python=$project/.venv/bin/python
export ROS_CONFIG_HOST=${ROS_CONFIG_HOST:-127.0.0.1}
export ROS_CONFIG_PORT=${ROS_CONFIG_PORT:-8080}
if [[ -z $setup_only ]]; then
    # Checked before the slow steps. SO_REUSEADDR matches how the server binds.
    /usr/bin/python3 - "$ROS_CONFIG_HOST" "$ROS_CONFIG_PORT" <<'PY' ||
import socket, sys
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((sys.argv[1], int(sys.argv[2])))
    except (OSError, ValueError, OverflowError) as error:
        sys.exit(f"Cannot listen on {sys.argv[1]}:{sys.argv[2]}: {error}")
PY
        fail 'Set another ROS_CONFIG_PORT, for example: ROS_CONFIG_PORT=8081 ./run_node.sh'
fi

prepare_python
prepare_ui

ROS_CONFIG_ROOT=$(realpath -m -- "${ROS_CONFIG_ROOT:-$HOME/ros_config}/node")
export ROS_CONFIG_ROOT
site_packages=$("$python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
# The venv goes first: a sensor workspace may carry an older Pydantic.
export PYTHONPATH="$project/src/ros_config:$site_packages${PYTHONPATH:+:$PYTHONPATH}"
"$python" -c 'import rclpy, diagnostic_msgs' ||
    fail "ROS 2 ${ROS_DISTRO:-} cannot be used from $python. Delete .venv if it was made with another Python."
if [[ ! -f $ROS_CONFIG_ROOT/services.yaml ]]; then
    "$python" "$project/tools/init_config_root.py" --empty "$ROS_CONFIG_ROOT" > /dev/null
fi

if [[ -n $setup_only ]]; then
    printf 'Ready. Start the node with ./run_node.sh\n'
    exit 0
fi
printf 'ROS node: /ros_config_app (ROS 2 %s, ROS_DOMAIN_ID=%s)\nConfig root: %s\nWeb: http://%s:%s/\n' \
    "$ROS_DISTRO" "${ROS_DOMAIN_ID:-0}" "$ROS_CONFIG_ROOT" "$ROS_CONFIG_HOST" "$ROS_CONFIG_PORT"
exec "$python" -m ros_config.main
