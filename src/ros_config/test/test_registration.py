"""반자동 등록: 프로세스 찾기, 등록 거부 조건, 파일 쓰기와 되돌리기 (명세 §12.2)."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "src" / "ros_config"))

from ros_config.api import build_app  # noqa: E402
from ros_config.changesets import ChangeSetRunner  # noqa: E402
from ros_config.errors import ApplyError  # noqa: E402
from ros_config.gitparams import GitError, GitParams  # noqa: E402
from ros_config.models import (  # noqa: E402
    NodeDTO,
    NodeParamsDTO,
    ParamDTO,
    ParamType,
    RegistrationRequest,
    SafetyMode,
    SafetyRules,
)
from ros_config.nodeproc import NodeLocator, match_node, unit_of_cgroup  # noqa: E402
from ros_config.onboarding import param_file_draft  # noqa: E402
from ros_config.registration import RegistrationError, Registrar  # noqa: E402
from ros_config.schema import SchemaRegistry  # noqa: E402
from ros_config.services_map import ServicesMap  # noqa: E402
from ros_config.store import ParamStore  # noqa: E402
from ros_config.validator import SafetyGate  # noqa: E402

CAM = "/camera/usb_cam"
UNIT = "usb-cam.service"
SYSTEM = f"0::/system.slice/{UNIT}\n"
SERVICES = "# 이 주석은 남아야 한다\nsubsystems: {}\n"


def add_process(proc: Path, pid: int, argv: list[str], cgroup: str = SYSTEM) -> None:
    entry = proc / str(pid)
    entry.mkdir(parents=True)
    (entry / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    (entry / "cgroup").write_text(cgroup)


def node_argv(node: str, *files: Path) -> list[str]:
    ns, _, name = node.rpartition("/")
    argv = ["/opt/ros/jazzy/lib/pkg/exe", "--ros-args", "-r", f"__node:={name}"]
    if ns:
        argv += ["-r", f"__ns:={ns}"]
    for path in files:
        argv += ["--params-file", str(path)]
    return argv


class FakeDiscovery:
    def __init__(self, services: ServicesMap) -> None:
        self.services = services
        self.live = [CAM, "/camera/rectify"]
        self.reason: str | None = None
        self.params = [
            ParamDTO(name="framerate", type=ParamType.DOUBLE, runtime_value=30.0),
            ParamDTO(name="video_device", type=ParamType.STRING, runtime_value="/dev/video0"),
        ]

    def live_nodes(self) -> list[str]:
        return self.live

    def published_topics(self, _node: str) -> list[str]:
        return ["/camera/image_raw"]

    async def collect_params(self, node: str) -> NodeParamsDTO:
        return NodeParamsDTO(
            node=NodeDTO(name=node, alive=node in self.live, unreachable_reason=self.reason),
            params=self.params,
        )


class FakeApplier:
    systemctl_scope: str | None = "system"
    fragment = f"/etc/systemd/system/{UNIT}"

    async def unit_file(self, _unit: str) -> str:
        return self.fragment


@pytest.fixture
def rig(tmp_path: Path) -> SimpleNamespace:
    root, proc = tmp_path / "root", tmp_path / "proc"
    (root / "params").mkdir(parents=True)
    proc.mkdir()
    (root / "services.yaml").write_text(SERVICES, encoding="utf-8")
    git = ["git", "-C", str(root / "params")]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run(
        [*git, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
         "--allow-empty", "-m", "initial"],
        check=True,
    )
    services = ServicesMap.load(root / "services.yaml")
    r = SimpleNamespace(
        root=root, proc=proc, services=services, discovery=FakeDiscovery(services),
        store=ParamStore(root), git=GitParams(root / "params"), applier=FakeApplier(),
        file=root / "params" / "camera.yaml",
    )
    r.registrar = Registrar(
        root, r.discovery, services, r.store, r.git, r.applier, NodeLocator(proc)
    )
    r.inspect = lambda node=CAM: asyncio.run(r.registrar.inspect(node))
    r.register = lambda node=CAM, unit=UNIT, confirm=True, topics=(): asyncio.run(
        r.registrar.register(
            node, RegistrationRequest(unit=unit, confirm_restart=confirm, topics=list(topics)), "kim"
        )
    )
    return r


# ---------------------------------------------------------------- 프로세스 찾기


@pytest.mark.parametrize(
    ("cgroup", "expected"),
    [
        (SYSTEM, (UNIT, "system")),
        (
            f"0::/user.slice/user-1000.slice/user@1000.service/app.slice/{UNIT}\n",
            (UNIT, "user"),
        ),
        # 터미널, 컨테이너, 로그인 세션에는 재시작할 서비스가 없다
        ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/vte-spawn-1.scope\n", (None, None)),
        ("0::/system.slice/docker-05f0.scope\n", (None, None)),
        ("0::/user.slice/user-1000.slice/session-3.scope\n", (None, None)),
        (f"12:cpu:/x\n1:name=systemd:/system.slice/{UNIT}\n", (UNIT, "system")),
    ],
)
def test_unit_of_cgroup(cgroup, expected):
    assert unit_of_cgroup(cgroup) == expected


def test_process_is_matched_by_full_node_name(tmp_path):
    add_process(tmp_path, 10, node_argv("/left/cam"))
    add_process(tmp_path, 11, node_argv("/right/cam", Path("/p/right.yaml")))
    (match,) = match_node("/right/cam", NodeLocator(tmp_path).processes())
    assert (match.process.pid, match.exact) == (11, True)
    assert match.process.params_files == (Path("/p/right.yaml"),)


def test_node_without_name_in_command_is_only_a_guess(tmp_path):
    add_process(tmp_path, 10, ["/usr/bin/python3", "/opt/ros/jazzy/bin/ros2", "run", "usb_cam", "usb_cam_node_exe"])
    add_process(tmp_path, 11, ["/opt/ros/jazzy/lib/usb_cam/usb_cam_node_exe"])
    add_process(tmp_path, 12, ["/usr/bin/vim", "usb_cam.txt"])
    (match,) = match_node("/usb_cam", NodeLocator(tmp_path).processes())
    assert (match.process.pid, match.exact) == (11, False)


def test_ros2_run_wrapper_is_not_counted_as_the_node(tmp_path):
    args = node_argv("/usb_cam")[1:]
    add_process(tmp_path, 10, ["/usr/bin/python3", "/opt/ros/jazzy/bin/ros2", "run", "usb_cam", "x", *args])
    add_process(tmp_path, 11, ["/opt/ros/jazzy/lib/usb_cam/x", *args])
    assert [m.process.pid for m in match_node("/usb_cam", NodeLocator(tmp_path).processes())] == [11]


def test_arguments_outside_ros_args_are_ignored(tmp_path):
    add_process(tmp_path, 10, ["/x/lib/p/exe", "--ros-args", "--", "-r", "__node:=cam"])
    assert NodeLocator(tmp_path).processes()[0].node is None


# ---------------------------------------------------------------- 등록


def test_register_writes_baseline_and_takes_effect_without_restart(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    add_process(rig.proc, 11, node_argv("/camera/rectify"))
    dto = rig.register(topics=["/camera/image_raw"])

    assert dto.registered
    assert rig.services.unit_of(CAM) == UNIT
    assert rig.services.nodes_in_unit(UNIT) == [CAM, "/camera/rectify"]
    saved = rig.store.saved_values(CAM, rig.services.param_files_of(CAM))
    assert {k: v.value for k, v in saved.items()} == {"framerate": 30.0, "video_device": "/dev/video0"}
    assert rig.git.is_clean()
    assert rig.git.log(1)[0].author == "kim"
    text = (rig.root / "services.yaml").read_text(encoding="utf-8")
    assert "이 주석은 남아야 한다" in text
    # 파일만 읽어도 같은 결과여야 다음 기동에서 달라지지 않는다
    assert ServicesMap.load(rig.root / "services.yaml").subsystems == rig.services.subsystems


def test_second_node_with_same_namespace_gets_its_own_file(rig):
    rig.discovery.live = ["/camera/left", "/camera/right"]
    add_process(rig.proc, 10, node_argv("/camera/left"))
    add_process(rig.proc, 11, node_argv("/camera/right"))
    rig.register("/camera/left")
    assert rig.services.subsystems["camera"].restart_companions == ["/camera/right"]
    assert rig.register("/camera/right").subsystem == "camera_right"
    # 이제 등록된 노드이므로 동반 노드 목록에서는 빠진다
    assert rig.services.subsystems["camera"].restart_companions == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: None, "프로세스를 찾지 못했습니다"),
        (lambda r: add_process(r.proc, 10, node_argv(CAM), "0::/x.slice/session-1.scope"), "systemd unit으로"),
        (lambda r: setattr(r.discovery, "reason", "응답 없음"), "현재 파라미터 값을 읽을 수 없습니다"),
        (lambda r: setattr(r.discovery, "live", []), "현재 파라미터 값을 읽을 수 없습니다"),
    ],
)
def test_blockers(rig, change, message):
    change(rig)
    dto = rig.inspect()
    assert not dto.can_register
    assert any(message in b for b in dto.blockers)
    with pytest.raises(RegistrationError):
        rig.register()
    assert (rig.root / "services.yaml").read_text(encoding="utf-8") == SERVICES


def test_only_detected_units_are_accepted(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    with pytest.raises(RegistrationError, match="확인되지 않았습니다"):
        rig.register(unit="ssh.service")
    with pytest.raises(RegistrationError, match="동의해야"):
        rig.register(confirm=False)
    with pytest.raises(RegistrationError, match="발행하지 않는"):
        rig.register(topics=["/nope"])
    assert not rig.file.exists()


@pytest.mark.parametrize("fragment", ["/usr/lib/systemd/system/ssh.service", "/run/user/1000/systemd/transient/x.service", ""])
def test_units_not_made_for_sensors_are_blocked(rig, fragment):
    rig.applier.fragment = fragment
    add_process(rig.proc, 10, node_argv(CAM))
    assert "센서용으로 작성된 systemd unit이 아닙니다" in rig.inspect().units[0].blocked_reason
    with pytest.raises(RegistrationError):
        rig.register()


def test_unit_of_the_other_systemd_and_own_unit_are_blocked(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    rig.applier.systemctl_scope = "user"
    assert "ROS_CONFIG_SYSTEMCTL_USER" in rig.inspect().units[0].blocked_reason
    rig.applier.systemctl_scope = "system"
    (rig.proc / "self").mkdir()
    (rig.proc / "self" / "cgroup").write_text(SYSTEM)
    assert "Config App 자체" in rig.inspect().units[0].blocked_reason


@pytest.mark.parametrize("failing", ["commit", "services"])
def test_failure_leaves_nothing_behind(rig, monkeypatch, failing):
    add_process(rig.proc, 10, node_argv(CAM))

    def fail(*_a, **_k):
        raise GitError("x") if failing == "commit" else OSError("x")

    if failing == "commit":
        monkeypatch.setattr(rig.git, "commit", fail)
    else:
        monkeypatch.setattr("ros_config.registration._replace_yaml", fail)
    with pytest.raises(RegistrationError, match="되돌렸습니다"):
        rig.register()
    assert not rig.file.exists()
    assert rig.git.is_clean()
    assert rig.services.all_nodes() == []
    assert (rig.root / "services.yaml").read_text(encoding="utf-8") == SERVICES


# ---------------------------------------------------------------- 저장 파일 연결


def test_apply_is_refused_until_driver_reads_the_file(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    assert rig.register().reads_param_file is False
    with pytest.raises(ApplyError, match="읽고 있지 않아"):
        asyncio.run(rig.registrar.check_linked([UNIT]))
    asyncio.run(rig.registrar.check_linked(["other.service"]))

    (rig.proc / "10" / "cmdline").write_bytes(
        b"\0".join(a.encode() for a in node_argv(CAM, rig.file)) + b"\0"
    )
    assert rig.inspect().reads_param_file is True
    asyncio.run(rig.registrar.check_linked([UNIT]))


def test_link_is_not_enforced_for_hand_written_entries(rig):
    """값을 다른 파일로 옮겨 넘기는 구성(run_live_1_sensors.sh)을 막으면 안 된다."""
    (rig.root / "services.yaml").write_text(
        f"subsystems:\n  camera:\n    unit: {UNIT}\n    param_files: [params/camera.yaml]\n    nodes: [{CAM}]\n"
    )
    rig.services.replace(ServicesMap.load(rig.root / "services.yaml").subsystems)
    add_process(rig.proc, 10, node_argv(CAM))
    asyncio.run(rig.registrar.check_linked([UNIT]))


# ---------------------------------------------------------------- 초안과 API


def test_draft_leaves_out_values_ros_cannot_parse():
    params = [
        ParamDTO(name="empty", type=ParamType.STRING_ARRAY, runtime_value=[]),
        ParamDTO(name="raw", type=ParamType.BYTE_ARRAY, runtime_value=[1]),
        ParamDTO(name="nan", type=ParamType.DOUBLE, runtime_value=float("nan")),
        ParamDTO(name="text", type=ParamType.STRING, runtime_value='a\n"b"\\'),
    ]
    loaded = YAML(typ="safe").load(param_file_draft(CAM, params))
    assert loaded == {CAM: {"ros__parameters": {"text": 'a\n"b"\\'}}}


def test_api(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    runner = SimpleNamespace(busy=None, history={})
    safety = SafetyRules()
    app = build_app(
        rig.discovery, safety, SafetyGate(safety), runner, rig.git, rig.root / "none", rig.registrar
    )
    client = TestClient(app)
    url, body = f"/api/v1/registration{CAM}", {"unit": UNIT, "confirm_restart": True}
    assert client.get(url).json()["can_register"] is True
    assert client.post(url, json=body, headers={"X-ROS-Role": "operator"}).status_code == 403
    runner.busy = "cs1"
    assert client.post(url, json=body).status_code == 409
    runner.busy = None
    assert client.post(url, json=body).json()["registered"] is True
    assert client.post(url, json=body).status_code == 409


def link_client(rig, on_restart, mode=SafetyMode.OPEN):
    """실제 ChangeSetRunner 로 재시작하는 API. on_restart 가 드라이버를 흉내낸다."""
    calls = []

    async def ok(_units):
        return None

    async def restart(units):
        calls.append(units)
        on_restart()

    rig.applier.check_restart_units, rig.applier.restart_units = ok, restart
    safety = SafetyRules(mode=mode)
    gate = SafetyGate(safety)
    runner = ChangeSetRunner(
        rig.discovery, rig.services, SchemaRegistry([]), rig.store, rig.git, rig.applier, None, gate
    )
    app = build_app(rig.discovery, safety, gate, runner, rig.git, rig.root / "none", rig.registrar)
    return TestClient(app), runner, calls


def test_link_restarts_once_and_reports_whether_the_file_is_read(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    url = f"/api/v1/link{CAM}"

    def come_back():
        shutil.rmtree(rig.proc / "10")
        add_process(rig.proc, 11, node_argv(CAM, rig.file))

    client, runner, calls = link_client(rig, come_back)
    assert client.post(url).status_code == 409  # 아직 등록하지 않았다
    rig.register()
    assert client.post(url, headers={"X-ROS-Role": "operator"}).status_code == 403
    runner._running = "cs1"
    assert client.post(url).status_code == 409
    runner._running = None
    assert calls == []

    assert client.post(url).json()["reads_param_file"] is True
    assert calls == [[UNIT]]
    assert runner.busy is None


def test_link_is_blocked_by_the_safety_gate(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    rig.register()
    client, _, calls = link_client(rig, lambda: None, SafetyMode.ENFORCE)
    assert client.post(f"/api/v1/link{CAM}").status_code == 409
    assert calls == []


def test_wait_linked_gives_up_when_the_driver_ignores_the_file(rig):
    add_process(rig.proc, 10, node_argv(CAM))
    rig.register()
    dto = asyncio.run(rig.registrar.wait_linked(CAM, timeout=0.1))
    assert dto.reads_param_file is False
