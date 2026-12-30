# USB 웹캠(UVC) 드라이버 — 개발 호스트 전용 이미지.
#
# 호스트가 Ubuntu 26.04 라 jazzy 바이너리를 직접 설치할 수 없다(docker/Dockerfile 참고).
# 라이다 이미지와 나눈 이유: 저쪽은 소스 빌드라 오래 걸리고, 카메라와 무관하다.
#
#   docker build -t ros2-jazzy-usb-cam docker/usb-cam/
#
# 쓰는 곳: deploy/dev-host/ros-usb-cam.service
FROM osrf/ros:jazzy-desktop

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ros-jazzy-usb-cam \
        v4l-utils \
    && rm -rf /var/lib/apt/lists/*
