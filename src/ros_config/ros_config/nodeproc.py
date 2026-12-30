"""실행 중인 노드를 띄운 프로세스와 systemd 유닛을 찾는다.

ROS 그래프는 노드가 어느 프로세스인지 알려주지 않는다. 그래서 같은 PC 의 /proc 에서
찾는다. launch 와 ros2 run 은 노드 이름과 parameter file 을 명령행으로 넘기고
(-r __node:=..., --params-file ...), 유닛은 cgroup 경로에 남는다.

찾지 못하는 경우: 다른 PC 의 노드, 다른 PID 네임스페이스의 컨테이너, component
container 안에 올라간 노드. 이때는 빈 결과를 돌려주고 추측하지 않는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .store import normalize_node_name

_REMAP = re.compile(r"^(?:[^:]+:)?__(node|name|ns):=(.*)$")


@dataclass(frozen=True)
class NodeProcess:
    pid: int
    # 명령행에 이름이 없으면 None. 이름을 코드에 박아 둔 노드가 그렇다.
    node: str | None
    executable: str
    params_files: tuple[Path, ...]
    unit: str | None
    scope: str | None  # "system" | "user"


@dataclass(frozen=True)
class Match:
    process: NodeProcess
    # False 면 실행 파일 이름이 비슷해서 고른 추정이다
    exact: bool


def unit_of_cgroup(text: str) -> tuple[str | None, str | None]:
    """/proc/<pid>/cgroup 내용에서 (유닛, system|user) 를 얻는다."""
    for line in text.splitlines():
        hierarchy, _, rest = line.partition(":")
        controllers, _, path = rest.partition(":")
        if hierarchy != "0" and controllers != "name=systemd":
            continue
        parts = path.split("/")
        user = any(re.fullmatch(r"user@\d+\.service", part) for part in parts)
        for part in reversed(parts):
            if re.fullmatch(r"user@\d+\.service", part) or part.endswith(".scope"):
                # 터미널이나 컨테이너에서 띄운 것이다. 재시작할 서비스가 없다.
                break
            if part.endswith(".service"):
                return part, "user" if user else "system"
    return None, None


def _parse(pid: int, argv: list[str], cwd: Path | None, cgroup: str) -> NodeProcess | None:
    # 인터프리터로 띄운 노드는 스크립트가 argv[1] 이다
    executable = argv[0]
    if Path(executable).name.startswith("python") and len(argv) > 1:
        executable = argv[1]
    if Path(executable).name == "ros2":
        return None  # ros2 run 은 노드와 같은 인자를 들고 부모로 남는다
    if "--ros-args" not in argv and "/lib/" not in executable:
        return None

    names: dict[str, str] = {}
    files: list[Path] = []
    in_ros_args = False
    for index, arg in enumerate(argv):
        if arg == "--ros-args":
            in_ros_args = True
        elif arg == "--":
            in_ros_args = False
        elif in_ros_args and arg == "--params-file" and index + 1 < len(argv):
            path = Path(argv[index + 1])
            files.append(path if path.is_absolute() or cwd is None else cwd / path)
        elif in_ros_args and (found := _REMAP.match(arg)):
            names["ns" if found[1] == "ns" else "node"] = found[2]

    node = None
    if "node" in names:
        node = normalize_node_name(f"{names.get('ns', '').rstrip('/')}/{names['node']}")
    unit, scope = unit_of_cgroup(cgroup)
    return NodeProcess(pid, node, executable, tuple(files), unit, scope)


class NodeLocator:
    def __init__(self, proc: Path = Path("/proc")) -> None:
        self._proc = proc

    def processes(self) -> list[NodeProcess]:
        out: list[NodeProcess] = []
        for entry in self._proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                raw = (entry / "cmdline").read_bytes()
                cgroup = (entry / "cgroup").read_text()
            except OSError:  # 방금 끝난 프로세스
                continue
            argv = [arg.decode(errors="replace") for arg in raw.rstrip(b"\0").split(b"\0")]
            if not argv[0]:
                continue
            try:
                cwd = (entry / "cwd").resolve(strict=True)
            except OSError:  # 다른 사용자의 프로세스
                cwd = None
            process = _parse(int(entry.name), argv, cwd, cgroup)
            if process is not None:
                out.append(process)
        return sorted(out, key=lambda p: p.pid)

    def own_unit(self) -> str | None:
        try:
            return unit_of_cgroup((self._proc / "self" / "cgroup").read_text())[0]
        except OSError:
            return None


def match_node(node: str, processes: list[NodeProcess]) -> list[Match]:
    """node 를 띄운 프로세스 후보. 이름이 정확히 맞는 것이 있으면 그것만 준다."""
    node = normalize_node_name(node)
    exact = [Match(p, True) for p in processes if p.node == node]
    if exact:
        return exact
    leaf = node.rsplit("/", 1)[-1]
    return [
        Match(p, False)
        for p in processes
        if p.node is None and leaf in Path(p.executable).name
    ]
