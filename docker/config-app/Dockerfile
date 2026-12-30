# Config App 전용 이미지 — 개발 호스트 전용 (이유는 docker/Dockerfile 머리말 참고).
#
# 라이다 드라이버를 소스 빌드하는 docker/Dockerfile 과 나눴다. 설정 화면만 띄우는 데
# 드라이버는 필요 없다. 코드는 넣지 않고 저장소를 마운트한다.
#
#   docker build -t ros-config-app -f docker/config-app/Dockerfile .
#
# 쓰는 곳: deploy/dev-host/ros-config.service
FROM osrf/ros:jazzy-desktop

# systemd 는 systemctl 클라이언트 때문에 넣는다. 데몬은 띄우지 않는다.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        git python3-venv systemd dbus \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv --system-site-packages /opt/ros_venv \
    && /opt/ros_venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt \
    && chmod 755 /root
WORKDIR /root/ros2_ws
