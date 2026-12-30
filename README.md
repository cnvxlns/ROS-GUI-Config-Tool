# ROS Node GUI Web Configure App

자율주행 IPC/Jetson에 연결된 센서와 ROS 2 노드의 설정을 하나의 웹 UI에서 조회, 수정, 적용하는 도구입니다. 센서마다 제각각인 설정 방식(벤더 웹 UI, SDK, CLI)을 한 화면으로 통합하고, 모든 변경 이력을 Git으로 관리해 적용에 실패하더라도 안전하게 되돌릴 수 있습니다.

- 동작 구조 (다이어그램): [`docs/architecture.md`](docs/architecture.md)
- 설계 명세: [`docs/web-configure-app-spec.md`](docs/web-configure-app-spec.md)

전체 구조는 아래 두 가지 원칙을 기준으로 동작합니다.

1. **YAML이 기준입니다.** 모든 설정 변경은 먼저 파라미터 파일에 저장되며, 노드의 런타임 상태는 이를 반영한 결과일 뿐입니다.
2. **장치 제어는 드라이버만 담당합니다.** Config App은 센서 API를 직접 호출하지 않고, YAML을 수정한 뒤 드라이버 노드에 적용을 요청합니다.

---

## 1. 구현 현황

| 단계 | 범위 | 상태 |
|---|---|---|
| M0 | 설정 디렉터리, `services.yaml`, 스키마, systemd 유닛 | 구현 완료 |
| M1 | 노드 탐색, 파라미터 자동 수집, 저장값 병합, drift 표시, 조회 UI | 구현 완료 |
| M2 | Change Set, 검증, atomic write + Git, 유닛 단위 적용, 계층별 read-back, revert 롤백 | 구현 완료 |
| M3 | 안전 게이트(차량 상태 구독), 로그인 및 권한 관리, 감사 로그 | 미구현 |
| M4 | 점검 규칙 R1~R4, 대시보드 | 미구현 |
| M5 | 나머지 센서 스키마, 프로파일, 점검 규칙 R5~R9 | 미구현 |

상세한 검증 현황은 [9장](#9-검증-상태)에 정리되어 있습니다. 개발 호스트 컨테이너에서의 `colcon build`·앱 기동·파라미터 수집과 Ouster 실센서 연동 기록이 있으며, 일부 적용·검증 경로와 M3~M5 기능은 미확인·미구현 상태입니다.

---

## 실차에서 바로 실행하기 (클론 후 실행)

ROS 2 Jazzy(Ubuntu 24.04)가 설치된 PC라면 별도의 센서 워크스페이스나 `.env` 설정 없이 바로 실행할 수 있습니다.

```bash
git clone https://github.com/cnvxlns/ROS-GUI-Config-Tool.git
cd ROS-GUI-Config-Tool
ROS_DOMAIN_ID=45 ./run_node.sh      # 센서가 사용하는 도메인 번호 (0이면 생략)
```

실행 후 브라우저에서 **http://127.0.0.1:8080/** 으로 접속합니다(로컬 PC에서만 접속 가능). 종료할 때는 `Ctrl+C`를 누릅니다.

웹앱은 `/ros_config_app` 노드로 ROS 그래프에 참여합니다. 이미 실행 중인 센서 노드를 시작하거나 재시작하지 않고, 탐색된 노드와 파라미터를 조회합니다.

- 최초 실행 시에는 인터넷 연결이 필요합니다. `sudo` 권한 없이 Python 가상환경(`.venv`)과 프론트엔드 빌드를 준비하며, `pip`나 Node.js가 없으면 `.cache/`에 자동으로 내려받습니다. 환경만 미리 준비하려면 `./run_node.sh --setup-only`를 실행하세요.
- 초기 상태에서는 등록된 센서가 없으므로 **모든 노드가 읽기 전용**으로 표시됩니다. 값을 변경하려면 웹 UI의 **노드 등록** 기능을 사용하거나 `~/ros_config/node/services.yaml`에 센서를 등록해야 합니다([4장](#4-신규-센서-추가) 참고).
- 노드가 하나도 보이지 않으면 `ROS_DOMAIN_ID`와 `RMW_IMPLEMENTATION`이 센서를 실행한 터미널과 일치하는지 확인하세요. 매번 입력하기 번거롭다면 `.env` 파일에 적어 두면 됩니다.
- 8080 포트가 이미 사용 중이라면 `ROS_CONFIG_PORT=8081 ./run_node.sh`로 포트를 변경해 실행합니다.

`map_ws`/`vls_ws` 센서의 설정을 웹에서 **변경**할 때는 아래의 `run_config_app.sh`를 사용합니다.

---

## ROS 2 PC에서 기존 실센서와 함께 실행하기

`map_ws` 또는 `vls_ws`가 이미 빌드되어 있다면 기존 **터미널 1** 실행 명령을 그대로 사용할 수 있습니다. 원래 스크립트에 인수를 그대로 전달하므로 Ouster, Velodyne, INS/NTRIP, 센서 TF 및 설정 모두 해당 워크스페이스의 구성을 따릅니다.

워크스페이스 경로는 PC마다 다르므로 저장소에 직접 적지 않고, 프로젝트 루트의 `.env` 파일에 설정합니다(`.env`는 Git 추적 제외). 처음 한 번 예시 파일을 복사해 경로를 수정하세요.

```bash
cp .env.example .env
```

```bash
# .env
ROS_CONFIG_MAP_WORKSPACE=/path/to/map_ws     # 사용하는 항목만 작성해도 됩니다
ROS_CONFIG_VLS_WORKSPACE=/path/to/vls_ws
ROS_CONFIG_SENSOR_WORKSPACE=map              # map, vls 또는 워크스페이스 경로
```

`run_live_1_sensors.sh`, `run_config_app.sh`, `run_node.sh`, `config/live_env.sh` 모두 시작 시 이 파일을 읽으므로 모든 터미널이 동일한 환경을 사용합니다. `.env`에 지정한 값은 셸 환경변수나 명령 앞에 붙인 값보다 우선 적용됩니다.

`ROS_CONFIG_SENSOR_WORKSPACE`를 비워 두면 `map_ws`를 우선 사용하며, 해당 경로가 없거나 등록되지 않았으면 `vls_ws`를 사용합니다. 루트에 `run_live_1_sensors.sh`와 `config/live_env.sh`가 모두 있는 디렉터리만 센서 워크스페이스로 인식합니다.

```bash
# 터미널 1 — 기존 센서 실행
cd ~/cnvxlns/ROS-GUI-Config-Tool
./run_live_1_sensors.sh

# 터미널 2 — 센서와 동일한 ROS 환경에서 웹앱 실행
cd ~/cnvxlns/ROS-GUI-Config-Tool
./run_config_app.sh
```

브라우저에서 **http://127.0.0.1:8080/** 으로 접속하고, 각 터미널에서 `Ctrl+C`로 프로세스를 종료합니다. 두 워크스페이스의 센서 명령을 동시에 실행하지 마세요.

센서는 기본적으로 `ROS_DOMAIN_ID=45`와 `LOCALHOST` 탐색을 사용합니다. 웹앱 실행 스크립트도 선택한 워크스페이스의 `config/live_env.sh`를 읽어 동일한 도메인과 드라이버 서비스 타입을 맞춥니다. 기존에 도메인 0으로 실행해 둔 웹앱이 있다면 먼저 종료하세요. 웹앱은 FastAPI/Pydantic 버전 충돌을 피하기 위해 가상환경의 Python 패키지를 센서 의존성 캐시보다 먼저 불러옵니다.

워크스페이스를 전환하려면 실행 중인 센서와 웹앱을 **먼저 종료한 뒤**, `.env`의 `ROS_CONFIG_SENSOR_WORKSPACE`를 `vls`(또는 `map`)로 바꾸고 둘 다 다시 실행합니다. `--managed` 옵션으로 띄운 센서는 `.env`를 수정하기 전에 반드시 `--stop`으로 중지해야 합니다(`--stop`은 현재 선택된 워크스페이스의 서비스만 중지하기 때문입니다).

`ROS_CONFIG_SENSOR_WORKSPACE`에 워크스페이스의 절대 경로를 직접 적으면 위 두 개의 경로 변수는 생략할 수 있습니다. 기존 인수와 도메인 변경도 그대로 지원합니다. `map_ws`는 `MAP_LIVE_ROS_DOMAIN_ID`, `vls_ws`는 `VLS_LIVE_ROS_DOMAIN_ID`를 사용하며, 이 값도 `.env`에 적어 두면 두 터미널에 동일하게 적용됩니다.

```bash
./run_live_1_sensors.sh --dry-run          # 장치를 열지 않고 기존 실행 명령만 확인
./run_config_app.sh --dry-run             # 웹앱이 사용할 워크스페이스와 도메인 확인
./run_live_1_sensors.sh --select           # 기존 센서 선택 메뉴 실행
source config/live_env.sh                 # 별도 점검용 터미널 환경 로드
ros2 node list --no-daemon
```

웹앱은 프로젝트 내부의 `.venv/bin/python`을 사용합니다. 최초 환경 구성 명령은 다음과 같습니다.

```bash
source /opt/ros/jazzy/setup.bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install \
  "fastapi>=0.115" "uvicorn[standard]" "pydantic>=2.9" ruamel.yaml
cd frontend && npm install && npm run build && cd ..
```

실행 스크립트가 Python 소스 경로를 자동으로 추가하므로 웹앱에 대한 별도의 `colcon build`는 필요하지 않습니다.

웹 UI에서 Ouster, Velodyne 또는 INS 드라이버 설정을 변경하려면, 일반 터미널에서 실행 중인 센서를 `Ctrl+C`로 종료한 뒤 `./run_live_1_sensors.sh --managed`로 실행합니다. 기존 터미널 1 스크립트가 사용자 systemd 서비스로 실행되며, 사용할 워크스페이스는 `.env` 설정을 따릅니다.

웹앱과 센서 서비스는 `~/ros_config/live/` 아래에 워크스페이스·도메인별 설정과 Git 이력을 공유합니다. 초기값은 센서 워크스페이스의 `hardware.yaml`과 터미널 1의 기본 인수에서 가져옵니다. 설정을 적용하면 터미널 1 전체가 재시작되므로 Ouster, Velodyne, INS 데이터가 일시 중단될 수 있습니다. 드라이버별 변경 사항은 Ouster(`params/ouster.yaml`), Velodyne(`params/velodyne.yaml`), INS(`params/ins.yaml`)에 각각 기록됩니다. NTRIP 릴레이가 할당하는 가상 시리얼 포트는 웹에서 조회할 수 있습니다.

서비스를 종료할 때는 `./run_live_1_sensors.sh --stop`을 실행합니다. 센서 로그는 시작 시 출력되는 유닛 이름으로 `journalctl --user -fu <유닛 이름>`을 실행해 확인할 수 있습니다. 만약 일반 터미널에서 센서를 실행한 상태라면, 웹앱은 설정을 저장하기 전에 관리 서비스로 전환하는 방법을 안내합니다.

---

## 2. Docker 없이 5분 만에 UI 실행해 보기

ROS 2 컨테이너 없이도 전체 UI를 바로 테스트해 볼 수 있습니다. `tools/mock_backend.py`는 **실제 FastAPI 앱과 트랜잭션 엔진**을 그대로 사용하며, `rclpy`가 필요한 세 계층(노드 탐색, 적용, read-back)만 Mock으로 대체합니다.

### 2.1 사전 준비

- Node.js 22.22.2 이상 (`node -v`, 빌드는 20.19+에서도 가능하나 `npm test`의 `vitest`/`jsdom`은 22.22.2 이상 필요)
- Python 3.11 이상 (`python3 -V`, 3.12 권장)
- Git

Python 가상환경 도구가 필요합니다. **`uv` 사용을 권장합니다.** `python3 -m venv`는 배포판에 따라 `python3-venv` 패키지를 별도로 설치해야 하며, 이 과정에서 `sudo` 권한이 필요합니다.

```bash
# uv가 설치되어 있지 않다면
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2.2 실행 명령

```bash
cd ROS-GUI-Config-Tool   # 클론한 프로젝트 루트 경로

# (1) 프론트엔드 빌드 — 결과물은 백엔드가 서빙하는 경로에 생성됩니다
cd frontend && npm install && npm run build && cd ..

# (2) 개발용 Python 환경 구성
uv venv --python 3.12 .venv-dev
uv pip install --python .venv-dev/bin/python \
  "fastapi>=0.115" "uvicorn[standard]" "pydantic>=2.9" ruamel.yaml httpx pytest

# (3) 개발 서버 실행
.venv-dev/bin/python tools/mock_backend.py --port 8080
```

브라우저에서 **http://127.0.0.1:8080/** 으로 접속합니다. API 문서는 http://127.0.0.1:8080/docs 에서 확인할 수 있습니다. 종료는 `Ctrl+C`입니다.

신규 센서 온보딩 화면을 확인하려면 `--new-sensor` 옵션을 붙입니다. `services.yaml`과 스키마에 등록되지 않은 미등록 노드가 하나 추가로 표시됩니다.

```bash
.venv-dev/bin/python tools/mock_backend.py --port 8080 --new-sensor
```

<details>
<summary>uv 대신 표준 venv를 사용하는 경우</summary>

```bash
# ensurepip 오류가 발생하면 배포판 패키지를 먼저 설치합니다
sudo apt install python3-venv     # 또는 python3.12-venv 등 버전에 맞는 패키지

python3 -m venv .venv-dev
.venv-dev/bin/pip install --upgrade pip
.venv-dev/bin/pip install "fastapi>=0.115" "uvicorn[standard]" "pydantic>=2.9" \
    ruamel.yaml httpx pytest
```

Python 3.13 이상에서는 `pydantic-core` 휠이 아직 제공되지 않을 수 있으므로 `uv`로 3.12 버전을 사용하는 편이 빠릅니다.
</details>

### 2.3 확인할 수 있는 기능

`src/ros_config/test/fixtures/config/`를 임시 디렉터리로 복사해 동작하므로 **저장소의 원본 설정 파일은 변경되지 않습니다.** 서버를 종료하면 임시 디렉터리도 함께 삭제되며, 유지하고 싶다면 `--keep` 옵션을 추가하세요.

| 화면 | 확인 항목 |
|---|---|
| 노드 목록 | 3개 서브시스템 표시. `/perception/lidar_segmentation`은 오프라인 상태 확인용으로 의도적으로 꺼져 있습니다. 데모는 실제 `config/`가 아닌 `src/ros_config/test/fixtures/config/`를 사용합니다. |
| 파라미터 편집 | `lidar_mode`가 drift 상태로 시작합니다(저장값 `1024x10` vs 런타임 값 `512x10`). |
| 타입별 입력 | ROS 2 파라미터 9종 전체 지원(bool, int, double, string, 배열 4종, byte 배열). |
| 변경 검토 | 재시작 대상 unit과 **해당 unit에 속한 모든 노드**가 중단 범위로 표시됩니다. |
| 전역 설정 경고 | `sensor_frame`을 수정하면 전역 설정 파일이 변경된다는 경고가 표시됩니다. |
| 적용 진행 | 검증 → 계획 → 저장 → 적용 → 반영 확인 단계가 순서대로 표시됩니다. |
| 이력 | 적용할 때마다 Git 커밋이 생성되며 변경 사유와 사용자 정보가 기록됩니다. |
| 딥링크 | `/history` 등 하위 경로로 직접 접속하거나 새로고침해도 정상 렌더링됩니다. |
| 온보딩 (`--new-sensor`) | 미등록 노드(`/gnss_imu/driver`)에서 **노드 등록** 패널을 확인할 수 있으며, 하단의 **고급 (선택)** 패널에서 **설정 초안 보기**를 누르면 등록 절차와 설정 파일 초안 3종을 확인할 수 있습니다. |

적용 버튼을 누르면 실제로 YAML 파일을 수정하고 Git 커밋을 생성합니다. 적용 후 노드 목록으로 돌아오면 drift 상태가 해소된 것을 확인할 수 있습니다.

### 2.4 터미널에서 API 테스트하기

```bash
B=http://127.0.0.1:8080/api/v1

# 노드 목록 조회
curl -s $B/nodes | python3 -m json.tool

# 파라미터 조회 (노드 이름이 경로 끝에 옵니다)
curl -s $B/params/ouster/os_driver | python3 -m json.tool

# 검증만 실행 (dry_run) — 실제 파일이나 상태는 바뀌지 않습니다
curl -s -X POST $B/changesets -H 'Content-Type: application/json' -d '{
  "dry_run": true,
  "changes": [{"node":"/ouster/os_driver","param":"lidar_mode","value":"2048x10"}]
}' | python3 -m json.tool

# 실제 적용
curl -s -X POST $B/changesets -H 'Content-Type: application/json' \
  -H 'X-ROS-User: engineer1' -d '{
  "comment": "해상도 상향 테스트",
  "changes": [{"node":"/ouster/os_driver","param":"lidar_mode","value":"2048x10"}]
}' | python3 -m json.tool

# 변경 이력 조회
curl -s $B/history | python3 -m json.tool
```

거부되는 케이스도 아래와 같이 테스트해 볼 수 있습니다.

```bash
# 허용 범위(enum) 밖의 값 입력 -> not_in_enum
curl -s -X POST $B/changesets -H 'Content-Type: application/json' -d '{
  "changes": [{"node":"/ouster/os_driver","param":"lidar_mode","value":"9999x99"}]
}' | python3 -m json.tool

# operator 권한으로 engineer 등급 파라미터 수정 시도 -> forbidden_tier
curl -s -X POST $B/changesets -H 'Content-Type: application/json' \
  -H 'X-ROS-Role: operator' -d '{
  "changes": [{"node":"/ouster/os_driver","param":"lidar_mode","value":"512x10"}]
}' | python3 -m json.tool
```

> **주의:** 이 개발 서버는 컨테이너 환경 검증을 대체하지 못합니다. 실제 센서 반영, `systemctl restart`, ROS 2 파라미터 서비스 호출은 검증되지 않습니다. 자세한 내용은 8장을 참고하세요.

---

## 3. 디렉터리 구조

```
.env.example               # 로컬 환경 설정 예시 (.env로 복사해 사용)
requirements.txt           # 웹앱 Python 의존성 (run_node.sh가 .venv에 설치)
run_node.sh                # 별도 워크스페이스 없이 /ros_config_app 노드 바로 실행
run_config_app.sh          # 기존 실센서 워크스페이스(map_ws/vls_ws) 환경에서 웹앱 실행
run_live_1_sensors.sh      # 기존 터미널 1 실센서 실행 / 사용자 systemd unit 관리
config/                    # 설정 템플릿. tools/init_config_root.py로 저장소 밖에 복사해 사용
├── live_env.sh             #   실센서 워크스페이스 ROS 환경 로드 스크립트
├── services.yaml           #   노드 <-> systemd unit <-> 파라미터 파일 매핑
├── params/                 #   파라미터 파일 템플릿. 복사본의 params/가 Git 저장소가 됨
│   ├── global.yaml         #     시스템 전역 설정 (frame, extrinsic)
│   └── lidar_top.yaml      #     등록된 서브시스템만 포함
├── schemas/                #   드라이버별 파라미터 스키마 (ouster_ros, velodyne_driver, advanced_navigation_driver_20hz)
├── overlays/               #   스키마 생성용 입력. ROS에서 얻을 수 없는 메타데이터만 관리
└── rules/                  #   안전 게이트, 점검 규칙 설정
deploy/
├── ros-config.service      # Config App unit (자원 제한 포함)
├── ros-lidar-top.service   # lidar_top 드라이버 unit — 실차(Ubuntu 24.04 네이티브) 기준
└── dev-host/               #   개발 호스트(26.04) 전용 구성 (ros-config, ros-lidar-top, ros-usb-cam 등). 내부 README 참고
docker/
├── Dockerfile              # 개발 호스트용 이미지 (jazzy + ouster_ros 0.13.15 소스 빌드)
├── config-app/Dockerfile   # Config App 전용 컨테이너 이미지
└── usb-cam/Dockerfile      # USB 웹캠 드라이버 컨테이너 이미지
docs/
├── architecture.md         # 동작 구조 다이어그램
├── driver-version-pin.md   # ouster_ros jazzy-0.13.15 버전 고정 배경
├── web-configure-app-spec.md
└── sensor-baseline-*.md    # 실장치 기준값 및 펌웨어 제약 사항
frontend/                  # Vite + React + TS — 호스트에서 빌드
└── scripts/smoke.mjs       #   실제 Chrome 브라우저로 렌더링 검증
src/
├── ros_config/            # ament_python 백엔드 — 컨테이너/ROS 2 환경에서 빌드
│   ├── ros_config/         #   모듈
│   └── test/               #   pytest (대부분 rclpy 없이 실행 가능)
│       └── fixtures/config/ #     서브시스템 3개짜리 테스트·Mock 설정
└── ros_bringup/           # 서브시스템 launch. 파라미터는 파일로만 전달
    └── launch/
tools/
├── init_config_root.py     # config/ 템플릿 -> 저장소 밖 설정 루트 생성 (params/ Git 초기화)
├── live_config.py          # 실센서 프로파일(~/ros_config/live/) 준비 및 관리형 실행
├── live_workspace.sh       # .env 기반 센서 워크스페이스 선택 헬퍼
├── mock_backend.py         # Docker 없이 UI를 띄우는 개발 서버
└── import_driver_params.py # 드라이버 파라미터 파일 -> 스키마 초안 생성
ruff.toml                  # 백엔드 린트 규칙
```

프론트엔드 빌드 결과물은 `src/ros_config/ros_config/static/`에 생성되며 Config App이 직접 서빙합니다. **별도의 웹 서버가 없으므로 프로덕션 프로세스는 하나로 동작합니다.**

---

## 4. 신규 센서 추가

새로운 센서 드라이버 노드가 실행되면 **조회는 자동으로 지원**됩니다. 코드나 설정을 수정할 필요가 없습니다.

| 자동 지원 항목 | 동작 근거 |
|---|---|
| 노드 목록 표시 | DDS discovery |
| 드라이버 기준 파라미터 목록 수집 | `list_parameters` |
| 타입, 범위, 설명, `read_only` 속성 수집 | `describe_parameters` |
| 타입 검증 및 입력 위젯 자동 선택 | 수집된 타입 정보 활용 |
| 드라이버 업그레이드 시 파라미터 증감 자동 반영 | 시작 시, 그래프 변경 시, 새로고침 시 재수집 |

단, **설정 변경은 등록 이후에만 가능**합니다. `services.yaml`에 등록되지 않은 노드는 저장할 파라미터 파일이 없으므로 읽기 전용으로 표시됩니다. 어떤 systemd 유닛이 해당 노드를 실행했는지는 ROS 그래프만으로 알 수 없기 때문입니다(명세 §11.2).

### 웹 UI에서 등록하기 (반자동)

드라이버가 **같은 PC에서 systemd unit으로** 실행 중이라면, 미등록 노드 화면의 **노드 등록** 패널에서 바로 등록할 수 있습니다.

1. Config App이 노드의 프로세스를 추적해 어떤 systemd unit이 실행했는지 찾아 표시합니다.
2. 사용자가 해당 unit이 맞고 등록 직후와 파라미터 적용 시 재시작을 허용할지 확인한 뒤 **등록**을 누릅니다. 필요하면 적용 후 데이터 수신을 검증할 토픽도 함께 선택할 수 있습니다.
3. 현재 파라미터 값이 `params/<이름>.yaml`에 저장 및 커밋되고, `services.yaml`에 항목이 추가됩니다.
4. 등록이 완료되면 드라이버 unit을 한 번 재시작해 방금 생성한 파라미터 파일을 읽는지 확인합니다(이 과정에서 센서 데이터가 일시 중단됩니다). 재시작 후에도 파일을 읽지 않는 경우에만 launch 파일이나 `ros2 run` 명령에 추가할 옵션을 화면에 안내하며, 연결이 확인될 때까지 재시작이 필요한 변경은 적용 전에 차단됩니다.

재시작 대상은 서버가 직접 탐지한 unit만 허용합니다. OS 패키지 기본 서비스(`/usr/lib`), 임시 unit, Config App 자기 자신의 unit은 거부됩니다. 사용자 unit(`systemctl --user`)으로 실행한 드라이버를 등록하려면 `.env`에 `ROS_CONFIG_SYSTEMCTL_USER=1`이 설정되어 있어야 합니다. 별도의 등록 취소 화면은 없으므로, 등록을 해제하려면 `services.yaml`에서 해당 항목을 지우고 앱을 재시작하세요.

systemd unit이 `docker run ... --ros-args -r __node:=<이름>` 형태로 직접 띄운 노드도 등록할 수 있습니다. 이때 파라미터 파일은 컨테이너 내부에서도 동일한 경로로 마운트되어 있어야 합니다(예: `deploy/dev-host/ros-usb-cam.service`).

터미널에서 직접 실행한 노드, 다른 PC의 노드, 그 외 컨테이너 노드, component container에 올라간 노드는 자동 등록을 지원하지 않으므로 아래의 직접 등록 방식을 사용하세요.

### 직접 등록하기

노드 화면 하단의 **고급 (선택)** 패널은 기본으로 접혀 있으며, **설정 초안 보기**를 누르면 **등록 절차(8단계), 추가 입력 항목 폼, 설정 파일 초안 3종**이 표시됩니다. 기본 등록과 편집에 필수는 아니지만, 설명·허용 값·적용 방식까지 정의하려면 스키마가 필요하므로 이 초안을 활용합니다.

| 초안 파일 | 포함 내용 | 자동 생성 항목 |
|---|---|---|
| `services.yaml` 조각 | 서브시스템, unit, param_files, nodes, topics | 노드 이름에서 추론한 이름, 발행 토픽 목록 |
| `params/<이름>.yaml` | 현재 런타임 값 | 수집한 값 전체 (`read_only` 제외) |
| `schemas/<드라이버>.yaml` | 파라미터별 스키마 | 이름, 타입, 범위, 설명, 매칭 정규식, 드라이버 서비스 |

**계층(`layer`), 적용 방식(`apply`), 등급(`tier`)은 ROS에서 자동으로 수집할 수 없습니다.** 초안에는 기본값(`driver` / `restart` / `engineer`)과 함께 `TODO` 표시가 들어가며, UI의 **추가 입력 항목** 폼에서 값을 지정하면 초안에 즉시 반영되고 남은 `TODO` 개수도 함께 갱신됩니다.

초안은 복사하거나 파일로 **다운로드**할 수 있습니다. 생성된 YAML이 실제 로더를 통과하는지 단위 테스트(`test_onboarding.py`)로 검증하고 있어, 복사해 바로 사용할 수 있습니다.

### 드라이버 문서에서 스키마 추출하기 (노드 미실행 시)

상당수의 ROS 2 드라이버는 `declare_parameter`를 호출할 때 `ParameterDescriptor`를 채우지 않습니다. 이 경우 자동 수집으로는 이름과 타입만 얻을 수 있고 **설명·범위·허용 값은 비어 있게 됩니다.** 이러한 정보는 보통 드라이버가 제공하는 `config/*.yaml`의 **주석**에 적혀 있습니다.

참고 분석 결과 — [ouster-ros](https://github.com/ouster-lidar/ouster-ros) (`ros2` 브랜치, 2026-09-24 기준; 현재 프로젝트는 FW v2.1.2 호환을 위해 `jazzy-0.13.15` 태그의 파라미터 33개로 고정됨 — [`docs/driver-version-pin.md`](docs/driver-version-pin.md) 참고):

| 항목 | 수치 |
|---|---|
| `declare_parameter` 호출 수 | 99 |
| `ParameterDescriptor` 사용 수 | **0** |
| `add_on_set_parameters_callback` | **0** (런타임 변경 불가 → 모두 restart) |
| `driver_params.yaml` 파라미터 수 | 57 |
| 주석에서 추출한 허용 값 목록 | 23 |

```bash
python3 tools/import_driver_params.py \
  ~/ros2_ws/src/ouster-ros/ouster-ros/config/driver_params.yaml \
  --overlay config/overlays/ouster_ros.yaml \
  --out config/schemas/ouster_ros.yaml
```

이 스크립트는 두 가지 입력을 조합해 스키마를 생성합니다.

| 입력 파일 | 채워지는 정보 |
|---|---|
| 드라이버 파라미터 파일 | 이름, 기본값, 타입, 설명, 허용 값 |
| `config/overlays/<driver>.yaml` | 계층, 적용 방식, 등급, `readback_via`, `global_ref` |

오버레이 파일에는 ROS나 드라이버 설정에서 얻을 수 없는 정보만 기록합니다. **드라이버가 업데이트되더라도 같은 명령으로 스키마를 다시 생성**하면 수동으로 작성한 오버레이 내용이 유지됩니다. `config/schemas/ouster_ros.yaml`처럼 오버레이로 자동 생성된 스키마 파일은 직접 수정하지 말고 오버레이를 수정한 뒤 다시 생성하세요.

---

## 5. 개발 환경

프론트엔드는 **호스트**에서, 백엔드는 **컨테이너**에서 개발합니다.

- `osrf/ros:jazzy-desktop` 이미지에는 Node.js가 없습니다.
- 호스트 환경에는 `rclpy`가 없습니다.
- 호스트와 컨테이너의 Python 버전이 달라 가상환경(`.venv`)을 공유할 수 없습니다.

따라서 `node_modules`는 호스트 전용, `.venv`는 컨테이너 전용으로 분리하며 둘 다 `.gitignore`에 포함되어 있습니다.

### 5.1 프론트엔드 (호스트)

```bash
cd frontend
npm install          # 최초 1회
npm run dev          # http://localhost:5173 실행 (/api 요청은 127.0.0.1:8080으로 프록시)
npm run build        # ../src/ros_config/ros_config/static/ 경로로 빌드
npm test             # vitest 실행
npm run typecheck    # tsc 타입 검사만 실행
```

`npm run dev`는 백엔드가 `127.0.0.1:8080`에서 실행 중이라고 가정합니다. 2장의 개발 서버나 컨테이너의 Config App 중 하나를 띄워 두세요. 컨테이너를 `--net=host` 옵션으로 실행했다면 별도 포트 매핑 없이 그대로 연결됩니다.

### 5.2 백엔드 (컨테이너)

워크스페이스를 마운트해 컨테이너를 실행합니다. 이미 컨테이너가 있다면 이 단계는 건너뜁니다.

```bash
docker run -it --name ros2-jazzy --net=host --ipc=host \
  -v ~/ros2_ws:/root/ros2_ws osrf/ros:jazzy-desktop bash
```

기존 컨테이너에 다시 접속할 때는 아래 명령을 사용합니다.

```bash
docker start ros2-jazzy
docker exec -it ros2-jazzy bash
```

**이하 명령은 컨테이너 내부에서 실행합니다.**

```bash
# (1) 의존성 설치. Ubuntu 24.04는 시스템 pip 설치를 제한하므로(PEP 668) venv를 사용합니다.
#     apt의 python3-fastapi는 Pydantic v1에 묶여 있으므로 사용하지 않습니다 (명세 §7.1).
#     osrf/ros:jazzy-desktop 이미지에는 python3-venv가 없으므로 먼저 설치합니다.
#     컨테이너 내부는 root 권한이므로 sudo가 필요 없습니다.
apt-get update && apt-get install -y python3-venv
mkdir -p /opt/ros_config
python3 -m venv --system-site-packages /opt/ros_config/.venv
/opt/ros_config/.venv/bin/pip install \
  "fastapi>=0.115" "uvicorn[standard]" "pydantic>=2.9" ruamel.yaml

# (2) 빌드
source /opt/ros/jazzy/setup.bash
cd /root/ros2_ws
colcon build --symlink-install
source install/setup.bash

# (3) 설정 루트 생성. 저장소의 config/는 템플릿이므로 직접 사용하지 않습니다.
#     복사된 경로의 params/가 Git 저장소가 되어 이력과 롤백을 관리합니다.
#     최초 1회만 실행하며, 이미 존재하는 경로에는 실행되지 않습니다.
python3 tools/init_config_root.py /root/ros_config

# (4) 실행
ROS_CONFIG_ROOT=/root/ros_config \
ROS_CONFIG_HOST=127.0.0.1 \
ROS_CONFIG_PORT=8080 \
  /opt/ros_config/.venv/bin/python -m ros_config.main
```

`--symlink-install` 옵션을 사용하면 Python 파일을 수정할 때마다 다시 빌드하지 않고 프로세스만 재시작해 변경 사항을 반영할 수 있습니다.

> **파일 소유권 주의:** 컨테이너가 `root`로 실행되므로 `colcon build` 결과물이 호스트에서 `root` 소유로 생성됩니다. 권한 문제가 불편하다면 컨테이너 내에서 `chown -R <uid>:<gid> build install log`로 소유권을 되돌리세요(`osrf/ros:jazzy-desktop`의 `/root` 권한 때문에 `-u $(id -u):$(id -g)`는 `/root/ros2_ws` 마운트에서 실패할 수 있습니다).

### 5.3 환경 변수

| 변수 | 기본값 | 설명 |
|---|---|---|
| `ROS_CONFIG_ROOT` | `/opt/ros_config` (스크립트 실행 시 `~/ros_config/node` 또는 `~/ros_config/live/<프로파일>` 사용) | 설정 루트 경로 (`services.yaml`, `params/`, `schemas/`, `rules/` 위치) |
| `ROS_CONFIG_HOST` | `127.0.0.1` | 바인딩 주소. **외부 노출 금지** (명세 §10.3) |
| `ROS_CONFIG_PORT` | `8080` | 서비스 포트 |
| `ROS_CONFIG_LOG_LEVEL` | `INFO` | `DEBUG`로 설정하면 서비스 호출 내역까지 출력 |
| `ROS_CONFIG_SYSTEMCTL_USER` | (미설정) | `1`로 설정하면 `systemctl --user`로 사용자 unit을 관리 |
| `ROS_CONFIG_SYSTEMCTL_PREFIX` | (없음) | `systemctl` 앞에 붙일 접두 명령 (polkit 사용 시 비워 둠) |
| `ROS_CONFIG_ROS_SETUP` | `/opt/ros/*/setup.bash` | `run_node.sh`에서 source할 ROS 2 `setup.bash` 경로 |
| `ROS_CONFIG_PYTHON` | `.venv/bin/python` | `run_config_app.sh` / `run_live_1_sensors.sh --managed`가 사용할 Python 경로 |
| `ROS_CONFIG_SENSOR_WORKSPACE` | `map` (없으면 `vls`) | 실센서 연동 워크스페이스 (`map`, `vls` 또는 절대 경로) |
| `ROS_CONFIG_MAP_WORKSPACE` / `ROS_CONFIG_VLS_WORKSPACE` | (없음) | `map` / `vls` 단축 이름이 가리키는 워크스페이스 경로 |

별도 노트북에서 접속해야 한다면 `ROS_CONFIG_HOST`를 차량 내부 NIC 주소로 지정하세요. `0.0.0.0` 설정 시 경고가 출력되며, 인터넷 노출은 금지합니다.

### 5.4 실센서 연동

실제 Ouster 센서를 연결해 `/ouster/os_driver`까지 구동하는 방법은 [`deploy/dev-host/README.md`](deploy/dev-host/README.md)에 이미지 빌드, 워크스페이스 빌드, 드라이버 unit 설치, Config App 기동 순으로 정리되어 있습니다.

센서 기준값과 펌웨어 제약 사항은 [`docs/sensor-baseline-992134000971.md`](docs/sensor-baseline-992134000971.md)와 [`docs/driver-version-pin.md`](docs/driver-version-pin.md)를 참고하세요. 현재 센서 FW v2.1.2는 최신 `ouster-sdk`(0.16.0 이상 / apt `ros-jazzy-ouster-ros` 0.15.1)와 통신하지 못하므로, 개발 이미지(`docker/Dockerfile`)에서는 `ouster-ros jazzy-0.13.15` 태그를 소스 빌드해 고정 사용하고 있습니다. 센서를 FW 2.2 이상으로 업그레이드하면 apt 패키지로 전환할 수 있습니다.

---

## 6. 테스트

### 6.1 백엔드 — 호스트 (rclpy 불필요)

오케스트레이터(`changesets.py`)와 라우터(`api.py`)가 ROS 의존 모듈을 `TYPE_CHECKING`으로만 참조하므로, `rclpy` 없이도 대부분의 백엔드 테스트를 호스트에서 실행할 수 있습니다(`test_verifier_diagnostics.py`는 `rclpy`가 없으면 자동으로 건너뜁니다).

2장에서 만든 `.venv-dev`가 있다면 그대로 사용하면 됩니다. 처음 구성한다면 아래 명령을 실행하세요.

```bash
cd ROS-GUI-Config-Tool
uv venv --python 3.12 .venv-dev
uv pip install --python .venv-dev/bin/python \
  "pydantic>=2.9" ruamel.yaml "fastapi>=0.115" httpx pytest

.venv-dev/bin/python -m pytest src/ros_config/test/ -q
```

파일별로 개별 실행할 수도 있습니다.

```bash
V=.venv-dev/bin/python
$V -m pytest src/ros_config/test/test_store_and_schema.py -q   # 저장값 병합, 스키마 검증, drift
$V -m pytest src/ros_config/test/test_write_and_git.py -q      # atomic write, 주석 보존, git revert
$V -m pytest src/ros_config/test/test_validate_and_plan.py -q  # 검증 규칙, unit 단위 계획
$V -m pytest src/ros_config/test/test_changesets.py -q         # 트랜잭션 및 롤백
$V -m pytest src/ros_config/test/test_api.py -q                # REST 라우팅, SPA 서빙, 상태 코드
$V -m pytest src/ros_config/test/test_onboarding.py -q         # 설정 파일 초안 생성
$V -m pytest src/ros_config/test/test_paramdoc.py -q           # 드라이버 문서 파싱 (실물 픽스처)
$V -m pytest src/ros_config/test/test_registration.py -q       # 미등록 노드 반자동 등록
$V -m pytest src/ros_config/test/test_config_root.py -q        # 설정 루트 초기화
$V -m pytest src/ros_config/test/test_bringup_wiring.py -q     # bringup launch / 스키마 배선 검증
$V -m pytest src/ros_config/test/test_live_config.py -q        # 실센서 프로파일 준비 및 마이그레이션
$V -m pytest src/ros_config/test/test_live_workspace.py -q     # .env 기반 워크스페이스 선택
$V -m pytest src/ros_config/test/test_run_node.py -q           # run_node.sh 사전 검사

# 특정 테스트만 상세 출력과 함께 실행
$V -m pytest src/ros_config/test/test_changesets.py -k rollback -v
```

**ROS 2 필요 항목:** `discovery.py`, `applier.py`, `verifier.py`(`test_verifier_diagnostics.py` 포함), `main.py`는 `rclpy`가 필요하므로 ROS 2 환경(네이티브 또는 컨테이너)에서 검증해야 합니다.

### 6.2 프론트엔드 — 호스트

```bash
cd frontend
npm test                                  # 80개 테스트 (jsdom 컴포넌트 테스트)
npm test -- ValueEditor                   # 특정 파일만 실행
npm run test:watch                        # 파일 변경 감지 모드
```

### 6.3 실제 브라우저 스모크 테스트

빌드된 번들을 **시스템에 설치된 Chrome**으로 직접 열어 검증합니다(`puppeteer-core`만 사용하며 별도 브라우저를 내려받지 않습니다).

먼저 2장의 개발 서버나 컨테이너의 Config App을 실행해 두세요.

```bash
cd frontend
npm run smoke                                       # 기본 http://127.0.0.1:8080 대상
node scripts/smoke.mjs http://127.0.0.1:8080        # 주소 직접 지정
node scripts/smoke.mjs --screenshot /tmp/ui.png     # 스크린샷 저장 포함
```

문서 내 다이어그램도 동일한 방식으로 검사합니다. 문법 오류가 있는 Mermaid 다이어그램은 뷰어에서 빈 칸으로 표시되어 육안으로 놓치기 쉽기 때문입니다.

```bash
npm run check:docs
```

스모크 테스트는 노드 표 렌더링, 오프라인 노드 표시, 스키마 매핑, 파라미터 타입 9종의 입력 요소, 적용 방식·등급 표시, 값 수정 시 변경 검토 화면, 딥링크 직접 접속을 검증합니다. 콘솔 오류나 실패한 요청이 하나라도 있으면 종료 코드 `1`을 반환합니다.

Chrome 실행 경로를 자동으로 찾지 못하면 `CHROME_PATH=/경로/chrome npm run smoke`로 경로를 지정하세요.

### 6.4 백엔드 — 컨테이너

```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
colcon test --packages-select ros_config
colcon test-result --verbose
```

### 6.5 린트

린트 규칙은 `ruff.toml`에 정의되어 있습니다. 단순 스타일 취향보다는 잠재적 버그 위주로 규칙을 구성했으며, 현재 **경고 0건**을 유지하고 있습니다.

```bash
uv pip install --python .venv-dev/bin/python ruff
.venv-dev/bin/python -m ruff check .          # All checks passed! 출력 확인
.venv-dev/bin/python -m ruff check . --fix    # 자동 수정
```

---

## 7. 자주 겪는 문제

**`docker: permission denied while trying to connect to the docker API`**
현재 사용자가 `docker` 그룹에 속해 있지 않습니다. `sudo usermod -aG docker $USER` 실행 후 다시 로그인하면 `sudo` 없이 사용할 수 있습니다. 임시로는 `sudo docker ...`를 사용하세요.

**`ensurepip is not available` 또는 `python3-venv` 설치 안내**
배포판에서 `venv` 모듈이 별도 패키지로 분리된 경우입니다. `uv`를 사용하면 `sudo` 없이 해결할 수 있으며(2.1절 참고), `sudo apt install python3-venv`로 설치할 수도 있습니다.

**`Chrome을 찾을 수 없다` (`npm run smoke`)**
`CHROME_PATH` 환경 변수로 실행 파일 경로를 직접 지정하세요.
예: `CHROME_PATH=/opt/google/chrome/chrome npm run smoke`

**`error: externally-managed-environment` (`pip`)**
Ubuntu 24.04의 PEP 668 정책 때문입니다. 5.2절처럼 가상환경(`venv`)을 사용하세요. `--break-system-packages` 옵션은 권장하지 않습니다.

**`ModuleNotFoundError: No module named 'rclpy'`**
호스트 환경에서 백엔드를 직접 실행한 경우입니다. 백엔드는 컨테이너에서 실행해야 하며, UI만 확인하려면 2장의 개발 서버를 사용하세요.

**`ModuleNotFoundError: No module named 'fastapi'` (컨테이너)**
가상환경이 아닌 시스템 Python으로 실행한 경우입니다. `python -m ros_config.main` 대신 `/opt/ros_config/.venv/bin/python -m ros_config.main`으로 실행하세요.

**UI가 `정적 파일 디렉터리 없음` 경고와 함께 빈 화면으로 표시됨**
프론트엔드가 빌드되지 않았습니다. `cd frontend && npm run build`를 실행하세요.

**이력 화면이 비어 있고 설정 적용에 실패함**
설정 루트의 `params/` 디렉터리가 Git 저장소로 초기화되어 있지 않습니다. 5.2절 (3)단계 명령으로 설정 루트를 생성하세요. 저장소가 없으면 Config App 시작 시 오류 로그가 남습니다.

**`설정 루트(...)가 git 저장소(...) 내부에 있습니다` 오류로 시작하지 않음**
`ROS_CONFIG_ROOT`가 프로젝트 저장소 내부의 `config/`를 가리키고 있습니다. 이 상태로 사용하면 Git이 추적 중인 파일이 수정되어 `git pull` 시 충돌이 발생합니다. 5.2절 (3)단계처럼 저장소 외부에 설정 루트를 만드세요.

**노드 목록이 비어 있음**
Config App과 드라이버 노드의 `ROS_DOMAIN_ID` 및 RMW 설정이 일치해야 서로 탐색할 수 있습니다. `ros2 node list`로 먼저 확인하세요.

**노드가 `스키마 없음` / 원본 모드로만 표시됨**
스키마 매칭에 실패한 상태입니다. `config/schemas/*.yaml`의 `node_name_regex`와 `required_services`가 실제 노드 이름 및 `ros2 service list` 출력과 일치하는지 확인하세요. 스키마 로드 자체에 실패한 경우 노드 목록 화면 상단에 원인이 표시됩니다.

---

## 8. ROS 2 환경 동작 확인 명령

컨테이너 또는 ROS 2 네이티브 환경에서 기본 동작을 점검할 때 아래 명령을 사용할 수 있습니다.

```bash
# 1. 패키지 빌드 통과 여부
colcon build --packages-select ros_config

# 2. 앱 기동 및 API 응답 확인
ROS_CONFIG_ROOT=/root/ros_config /opt/ros_config/.venv/bin/python -m ros_config.main &
curl -s http://127.0.0.1:8080/api/v1/nodes

# 3. 임의 노드 대상 파라미터 수집 확인
ros2 run demo_nodes_cpp talker &
curl -s http://127.0.0.1:8080/api/v1/params/talker

# 4. Ouster 드라이버 서비스 확인 (스키마 매칭 조건: /ouster/get_config, /ouster/get_metadata)
ros2 service list | grep ouster
```

---

## 9. 검증 상태

### 확인 완료

| 검증 항목 | 방법 |
|---|---|
| 저장값 병합 순서 (`global`이 노드별 값을 덮어쓰는지) | 단위 테스트 |
| 주석 및 키 순서 보존 round-trip | 단위 테스트 (`ruamel.yaml`) |
| 정확한 노드 키에만 쓰기 (`/**` 오염 방지) | 단위 테스트 |
| `layer: device` 항목의 `readback_via` 필수 강제 | 단위 테스트 |
| 타입 검증, 범위/enum 검증, drift 비교 | 단위 테스트 |
| unit 단위 재시작 집합, 전역 fan-out 선별 | 단위 테스트 + 개발 서버 |
| `git revert`/`restore` 시 이력 보존 여부 | 단위 테스트 |
| 롤백 4경로 (반영 확인 불일치, 적용 실패, 0 Hz, 롤백 실패) | 단위 테스트 |
| 동시 Change Set 요청 시 `409` 거부 | 단위 테스트 |
| 미등록 노드 반자동 등록 및 파라미터 파일 연결 검사 | 단위 테스트 + 개발 서버 |
| ROS 2 파라미터 9종 렌더링 | 컴포넌트 테스트 |
| REST 라우팅, 상태 코드, 권한 거부 | TestClient + 개발 서버 `curl` |
| 적용 전체 흐름 (검증 → 저장 → 커밋 → 적용 → 반영 확인) | 개발 서버 E2E |
| SPA 딥링크 새로고침, 경로 탈출 차단 | TestClient + `curl` |
| **실제 Chrome 렌더링** — 노드 표, 타입 9종 입력, 적용 방식·등급, 변경 검토 | `npm run smoke` |
| 생성된 설정 초안의 실제 로더 통과 여부 | 단위 테스트 (`ServicesFile` / `ParamStore` / `DriverSchema`) |
| 드라이버 문서 파싱 (중괄호형·불릿형 enum, 줄바꿈된 여는 말) | `ouster-ros` 실물 발췌 픽스처 테스트 |
| Ouster 스키마와 드라이버 소스 간 정합성 | 단위 테스트 (`config/schemas/ouster_ros.yaml`: 전체 restart, device 7개 readback 보유; 픽스처 스키마는 27개) |
| 온보딩 화면 렌더링, 절차 표시, 초안 3종 | `mock_backend.py --new-sensor` + `npm run smoke` |
| `colcon build` (`ros_config` + `ros_bringup`), `main.py` 기동 (`rclpy` + `uvicorn`), 실제 파라미터 수집 및 drift 탐지 | 개발 호스트 컨테이너 실측 ([`deploy/dev-host/README.md`](deploy/dev-host/README.md)) |
| 실센서 Ouster(`jazzy-0.13.15`) `/ouster/get_config` 서비스 호출 및 재시작 후 수렴 동작 | 실센서 환경 실측 |

### 추가 검증 및 미구현 항목

- `applier`의 `set_parameters` / `reconfigure` 드라이버 전용 서비스 경로 실장치 검증 (현재 Ouster·Velodyne·INS 스키마는 모두 `restart` 방식)
- `verifier`의 토픽 Hz 실측 및 `/diagnostics` 실환경 연동 검증
- 컨테이너 D-Bus 브리지를 통한 호스트 시스템 unit 재시작 검증 (`deploy/dev-host/README.md` 참고)
- M3~M5 범위 기능 (인증/권한, 안전 게이트 차량 상태 토픽 구독, 점검 규칙 R1~R9, 프로파일)

---

## 10. 알려진 제약 사항

- **인증 미구현:** 현재 역할과 사용자는 `X-ROS-Role`, `X-ROS-User` 헤더로 전달받으며, 헤더가 없으면 `engineer`로 간주합니다. M3 단계에서 교체할 예정이며 **그전까지 외부 네트워크에 노출해서는 안 됩니다.**
- **안전 게이트 차량 상태 미연동:** `config/rules/safety.yaml`의 `mode: open`은 개발 전용 설정입니다. 실차 탑재 전에는 반드시 `enforce`로 전환하고 차량 상태 토픽을 연결해야 합니다. `enforce` 모드에서 차량 상태를 알 수 없으면 모든 잠긴 파라미터의 적용이 거부됩니다(fail-safe).
- **launch 규칙 위반 미감지:** `services.yaml`이 launch 명령 문자열만 보유하고 있어 정적 검사를 수행하지 못합니다(명세 §12.1-8). launch 파일에 인라인 `parameters=[{...}]`를 사용하면 Config App이 해소할 수 없는 drift가 발생합니다.
- **점검 규칙 미구현 (명세 9장):** `config/rules/health.yaml`은 현재 설정 구조만 존재합니다.
- **프로파일 미구현 (명세 §7.3):** M5 범위입니다.
- **설정 파일형 적용 서비스 미지원:** `ouster-ros`의 `set_config`는 단일 파라미터 값이 아니라 설정 파일 경로를 받아 센서 전체를 재설정합니다. 현재 `apply_via` 모델은 값 하나를 요청 필드에 담는 형태만 지원하므로 해당 파라미터는 `restart`로 분류했습니다(명세 §4.2).
- **`config/`에 `lidar_top`만 등록됨:** 현재 실물이 연결된 센서가 OS-2-128 하나뿐이기 때문입니다. 장착되지 않은 센서를 미리 등록해 두면 UI에 영구 오프라인 노드로 남고, 전역 설정 변경 시 존재하지 않는 유닛까지 재시작 대상에 포함됩니다. 새 장치가 장착되면 온보딩 화면(§12.2)을 통해 `services.yaml` 조각을 생성할 수 있습니다. 다중 유닛이나 오프라인 노드 검증에는 `src/ros_config/test/fixtures/config/`의 서브시스템 3개짜리 설정을 사용하세요.