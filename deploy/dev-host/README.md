# 개발 호스트 배선 (Ubuntu 26.04)

이 디렉터리는 **이 개발 호스트 전용**이다. 배포 산출물은 한 단계 위의
`deploy/ros-config.service`, `deploy/ros-lidar-top.service` 다.

## 왜 따로 필요한가

호스트가 Ubuntu 26.04 다. ROS 2 jazzy 는 noble(24.04) 바이너리만 있으므로
드라이버도 Config App 도 컨테이너에서 돈다. 그런데 Config App 의 `applier` 는
`systemctl restart <unit>` 을 호출한다 — 컨테이너에는 systemd 가 없다.

실차 IPC/Jetson 은 24.04 네이티브라 이 문제가 없다. 아래 배선은 개발 호스트에서만
필요한 우회다.

```
  호스트 systemd
    ├── ros-lidar-top.service ──> docker run ros-lidar-top
    │                               └── ros2 launch ros_bringup lidar_top.launch.py
    │                                     └── /ouster/os_driver  (LifecycleNode)
    └── ros-config.service (user) ──> docker run ros-config
                                    └── ros_config.main  ──systemctl restart──┐
                                          ^                                   │
                                          └── 호스트 D-Bus 소켓 마운트 ───────┘
```

## 1. 이미지 빌드

```bash
cd ~/ros2_ws
docker build -t ros2-jazzy-ouster:0.13.15 docker/
```

이미지가 `ouster_ros` 를 **소스에서** 빌드한다 (태그 `jazzy-0.13.15`,
`/opt/ouster_ws` 에 설치). apt 바이너리는 센서 FW 2.1.2 와 통신하지 못한다 —
근거는 `docs/driver-version-pin.md`. C++ 빌드라 10분 정도 걸린다.

그래서 드라이버를 쓰는 명령은 `/opt/ouster_ws/install/setup.bash` 를 함께
source 해야 한다.

## 2. 워크스페이스 빌드

```bash
docker run --rm -v ~/ros2_ws:/root/ros2_ws -w /root/ros2_ws \
  ros2-jazzy-ouster:0.13.15 \
  bash -lc 'source /opt/ros/jazzy/setup.bash \
            && colcon build --symlink-install \
            && chown -R 1000:1000 build install log'
```

root 로 빌드하고 마지막에 소유권을 되돌린다. `-u $(id -u):$(id -g)` 로 바꾸면
안 된다 — 이미지의 `/root` 가 700 이어서 uid 1000 이 `/root/ros2_ws` 로 들어갈
수 없다 (`PermissionError: ... /root/ros2_ws/log/.../logger_all.log`).

## 3. 설정 루트의 git 저장소

이력과 롤백이 여기에 의존한다. 아직 커밋이 없으면 Config App 이 경고를 띄운다.

```bash
python3 ~/ros2_ws/tools/init_config_root.py ~/ros_config   # 템플릿 복사 + params/ git 초기화
```

**런타임 루트는 리포 밖(`~/ros_config`)이다.** 리포의 `config/` 는 템플릿이고,
실행 중인 시스템은 사본의 `params/` 에 이력을 쌓는다 — 배포 환경의 `/opt/ros_config` 와
같은 구조다. Config App 과 `init_config_root.py` 는 git 저장소 안의 경로를 설정
루트로 받지 않는다. 리포의 `config/` 를 그대로 쓰면 추적 중인 파일이 바뀌고
`config/params` 가 중첩 저장소가 되기 때문이다.

UI 에서 바꾼 값을 템플릿에도 반영하려면 파일을 복사해 리포에 커밋한다:

```bash
cp ~/ros_config/params/*.yaml ~/ros2_ws/config/params/
```

## 4. 드라이버 유닛 설치

```bash
sudo cp deploy/dev-host/ros-lidar-top.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start ros-lidar-top
systemctl status ros-lidar-top
journalctl -u ros-lidar-top -f
```

센서가 꺼져 있으면 드라이버가 finalized 로 가고 launch 가 종료한다. 유닛의
`Restart=on-failure` 가 5초마다 다시 시도한다. 즉 **센서 전원을 올리면 알아서
붙는다.** 켜 두고 싶지 않으면 `systemctl stop ros-lidar-top`.

### USB 웹캠 (선택)

카메라가 호스트에서 보여도 컨테이너에는 `--device` 로 넘겨야 잡힌다. 드라이버
(`usb_cam`)와 유닛이 그 일을 한다. sudo 가 필요 없는 사용자 유닛이다.

```bash
docker build -t ros2-jazzy-usb-cam docker/usb-cam/
cp deploy/dev-host/ros-usb-cam.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user start ros-usb-cam
journalctl --user -u ros-usb-cam -f
```

`/usb_cam` 노드가 `/image_raw` 를 발행한다(1280x720). 다른 카메라라면 유닛의
`CAMERA=` 를 `ls /dev/v4l/by-id/` 에 나오는 `...-video-index0` 경로로 바꾼다.

값을 화면에서 바꾸려면 `/usb_cam` 에서 **등록**을 누른다. 앱이 유닛을 한 번
재시작하고, 유닛은 등록으로 생긴 `~/ros_config/params/usb_cam.yaml` 을 찾아 읽는다.

## 5. Config App 기동

사용자 유닛으로 띄운다. 라이다 드라이버 이미지는 필요 없다.

```bash
mkdir -p /tmp/empty && cp requirements.txt /tmp/empty/
docker build -t ros-config-app -f docker/config-app/Dockerfile /tmp/empty
cp deploy/dev-host/ros-config.service ~/.config/systemd/user/   # REPO= 를 저장소 위치로
systemctl --user daemon-reload
systemctl --user start ros-config        # 로그인할 때마다 띄우려면 enable
journalctl --user -u ros-config -f
```

저장소를 읽기 전용으로 마운트하므로 코드를 고친 뒤에는 `restart` 만 하면 된다.
드라이버도 사용자 유닛이라 `ROS_CONFIG_SYSTEMCTL_USER=1` 로 `systemctl --user` 를 쓴다.

브라우저에서 http://127.0.0.1:8080/ 를 연다.

플래그가 많은데 하나씩 이유가 있다. 빼면 조용히 깨진다.

| 플래그 | 없으면 |
|---|---|
| `--net=host` | DDS 로 드라이버를 못 보고, 점검 규칙 R2 가 컨테이너 주소를 보고 `udp_dest` 를 거부한다 |
| `--pid=host` | 호스트 systemd 가 호출자를 못 찾아 `systemctl` 이 **Access denied** 로 거부된다 (PID 네임스페이스가 달라 SO_PEERCRED 의 pid 를 해석하지 못한다) |
| `-u 1000:1000` | 호스트의 systemd **user** bus 는 소유자 uid 만 인증한다. root 로는 못 붙는다 |
| `-e HOME=/tmp` | uid 1000 이 쓸 수 있는 HOME 이 없어 rclpy 로그 생성이 실패한다 |
| `-e FASTDDS_BUILTIN_TRANSPORTS=UDPv4` | `/dev/shm` 의 죽은 Fast DDS 세그먼트·포트 뮤텍스 때문에 discovery 가 깨진다 (아래 참고) |
| `/run/user/1000/bus`, `/run/user/1000/systemd` | 컨테이너에서 호스트 user systemd 에 닿을 수 없다 |

### 중지할 때 — PID 1 에 신호를 보내지 마라

`systemctl --user stop ros-config` 를 쓴다. `--pid=host` 때문에 **컨테이너 안의 PID 1 은
호스트의 systemd** 다. `docker exec ros-config kill -TERM 1` 은 호스트 init 에 신호를 보낸다.

### /dev/shm 와 Fast DDS

컨테이너를 SIGKILL 로 끝내면 Fast DDS 의 공유메모리 세그먼트와 포트 뮤텍스가
`/dev/shm` 에 남는다. 쌓이면 **discovery 자체가 깨진다** — 드라이버는 정상인데
`ros2 node list` 가 빈 목록을 돌려준다(2026-11-09 실측, 40개가 쌓였고 32개가
root 소유라 지울 수도 없었다). 그래서 이 호스트는 UDP 전송만 쓰고, 유닛은
SIGINT 로 정상 종료시킨다.

## 검증 상태

2026-11-06 에 이 호스트에서 확인한 것:

| 항목 | 결과 |
|---|---|
| `colcon build` (`ros_config` + `ros_bringup`) | 통과 |
| launch 가 두 parameter file 을 순서대로 적용 | 통과. `sensor_frame` = `lidar_top_link` (global.yaml 이 덮었다), `use_sim_time` = false (`/**` 에서 왔다) |
| parameter file 의 선행 슬래시 노드 키 (`/ouster/os_driver:`) | 통과. `sensor_hostname`, `udp_dest` 가 그대로 들어갔다 |
| 노드 이름 | `/ouster/os_driver` 로 떴다. services.yaml / 스키마와 일치 |
| 드라이버 ↔ 센서 FW 2.1.2 | **실패.** 404 (docs/sensor-baseline-*.md 참고) |
| Config App 기동 (rclpy executor + uvicorn 공존) | 통과 |
| `discovery` 의 실제 파라미터 서비스 호출 | 통과. `/ouster/os_driver` 에서 64개 수집 |
| drift 탐지 | 통과. `lidar_port` 0 vs 7502, `imu_port` 0 vs 7503 을 잡았다 |
| 검증 + 계획 (dry_run) | 통과. restart 대상 `ros-lidar-top.service`, 기록 대상 `params/lidar_top.yaml` |
| git 이력 조회 | 통과 (`safe.directory` 설정 후) |
| 스키마 매칭 | **안 붙는다.** 아래 참고 |

### 센서가 없으면 lidar 는 raw 모드로만 보인다

스키마의 `match.required_services` 가 `/ouster/get_config` 와
`/ouster/get_metadata` 를 요구한다. 이 두 서비스는 드라이버의 `on_configure`
에서 만들어지므로, 센서에 연결하지 못하면 **존재하지 않는다.** 실측:

```
$ ros2 service list | grep ^/ouster
/ouster/os_driver/change_state
/ouster/os_driver/describe_parameters
...                      # lifecycle 과 파라미터 서비스만. get_config 없음
```

그래서 노드가 `display_mode: "raw"`, `schema_driver: null` 로 뜬다. 파라미터
64개는 다 보이고 drift 탐지와 검증·계획도 동작하지만, 설명·enum·계층(`layer`)·
등급(`tier`)이 붙지 않고 device 계층 되읽기도 불가능하다. 설계대로 동작하는
것이다(명세 §4.4) — 버그가 아니다.

아직 확인하지 못한 것:

- 컨테이너 안 `systemctl` 이 호스트 유닛을 재시작하는지 (위 D-Bus 브리지)
- 센서 FW 업그레이드 후 드라이버가 실제로 연결되는지
- 실패한 configure 를 종료로 바꾸는 핸들러가 동작하는지 (추가만 하고 아직
  실행해보지 못했다)

### 알아둘 것

- **컨테이너 정지에 sudo 가 필요하다.** 이 호스트의 snap docker 는
  `docker run` 은 허용하지만 `docker stop|kill|rm` 은
  `permission denied` 로 거부한다. `sudo docker rm -f <name>` 을 쓴다.
- `--symlink-install` 의 심볼릭 링크가 `/root/ros2_ws/build/...` 를 가리킨다.
  호스트에서 보면 끊어진 링크다. 항상 같은 마운트 지점(`/root/ros2_ws`)으로
  컨테이너에서 실행해야 한다.
- `-u $(id -u):$(id -g)` 로는 빌드할 수 없다. 이미지의 `/root` 가 700 이라
  그 아래 마운트를 uid 1000 이 들어갈 수 없다. root 로 빌드하고 산출물을
  `chown -R 1000:1000 build install log` 로 되돌린다 (위 2번 명령에 포함).
