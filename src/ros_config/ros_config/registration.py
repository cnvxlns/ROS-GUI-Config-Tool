"""미등록 노드의 반자동 등록 (명세 §12.2).

사람이 정하는 것은 "이 유닛을 재시작해도 되는가" 하나다. 나머지(parameter file 작성과
기준 commit, services.yaml 추가, 다시 읽기)는 여기서 한다.

지키는 것:
  - 유닛은 노드 프로세스의 cgroup 에서 **서버가 찾은 후보**만 받는다. 인증이 아직
    없으므로(§10.3) 임의의 유닛 이름을 받으면 아무 서비스나 재시작 대상이 된다.
  - 스키마는 만들지 않는다. 계층과 적용 방식은 ROS 가 알려주지 않는다. 스키마가 없는
    노드는 모든 값을 restart 로 적용하므로 틀릴 일이 없다 (§5.2).
  - 드라이버의 launch 는 고치지 않는다. 등록한 파일을 읽는지 확인하고, 읽지 않으면
    적용 전에 거부한다.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ruamel.yaml import YAML, YAMLError

from .errors import ApplyError
from .gitparams import GitError, GitParams
from .models import (
    RegistrationDTO,
    RegistrationRequest,
    ServicesFile,
    UnitCandidateDTO,
)
from .nodeproc import Match, NodeLocator, NodeProcess, match_node
from .onboarding import param_file_draft, saveable_params, subsystem_name
from .services_map import ServicesMap
from .store import ParamStore, is_internal_node, normalize_node_name

if TYPE_CHECKING:
    from .applier import Applier
    from .discovery import Discovery

_log = logging.getLogger(__name__)
_yaml = YAML(typ="rt")
_yaml.preserve_quotes = True

# 사람이 만든 유닛이 놓이는 곳이 아니다. 여기 있는 것은 OS 패키지의 서비스이거나
# 데스크톱이 앱마다 만든 임시 유닛이다(편집기의 터미널에서 띄운 노드가 그렇다).
_FOREIGN_UNIT_DIRS = ("/usr/lib/", "/lib/", "/run/")


class RegistrationError(Exception):
    """등록할 수 없다. 아무것도 바뀌지 않았다."""


class Registrar:
    def __init__(
        self,
        root: Path,
        discovery: Discovery,
        services: ServicesMap,
        store: ParamStore,
        git: GitParams,
        applier: Applier,
        locator: NodeLocator | None = None,
    ) -> None:
        self._root = root
        self._discovery = discovery
        self._services = services
        self._store = store
        self._git = git
        self._applier = applier
        self._locator = locator or NodeLocator()

    # ------------------------------------------------------------------ 조회

    async def inspect(self, node: str) -> RegistrationDTO:
        """등록에 쓸 값과, 등록을 막는 사유. 아무것도 바꾸지 않는다."""
        return (await self._inspect(node))[0]

    async def _inspect(self, node: str) -> tuple[RegistrationDTO, str]:
        fq = normalize_node_name(node)
        collected = await self._discovery.collect_params(fq)
        processes = await asyncio.to_thread(self._locator.processes)
        matches = match_node(fq, processes)

        found = self._services.subsystem_of(fq)
        name = found[0] if found else self._free_name(fq)
        rel = found[1].param_files[0] if found and found[1].param_files else f"params/{name}.yaml"
        path = self._store.path_of(rel).resolve()

        saveable = saveable_params(collected.params)
        dto = RegistrationDTO(
            node=fq,
            registered=found is not None,
            subsystem=name,
            param_file=str(path),
            param_count=len(saveable),
            topics=self._discovery.published_topics(fq),
            driver_param_files=[str(p) for m in matches for p in m.process.params_files],
            reads_param_file=_reads(matches, path),
            check_param_link=bool(found and found[1].check_param_link),
        )
        if found:
            return dto, ""

        if is_internal_node(fq):
            dto.blockers.append(
                "ROS가 자동 생성한 내부 노드는 실행할 때마다 이름이 바뀌어 등록할 수 없습니다."
            )
        elif not collected.node.alive or collected.node.unreachable_reason:
            dto.blockers.append(
                "노드의 현재 파라미터 값을 읽을 수 없습니다. 노드가 정상 응답하는 상태에서 등록하세요."
            )
        elif not saveable:
            dto.blockers.append("저장할 수 있는 파라미터가 없습니다.")
        if not self._git.is_repo():
            dto.blockers.append(
                f"{self._git.repo} 경로가 git 저장소가 아니므로 롤백 기준을 생성할 수 없습니다."
            )

        dto.units = await self._candidates(fq, matches, processes)
        if not matches:
            dto.blockers.append(
                "이 호스트에서 노드 프로세스를 찾지 못했습니다. 원격 장비나 컨테이너에서 실행 "
                "중이거나 단일 프로세스에 여러 노드가 포함된 경우일 수 있습니다. 아래 초안을 "
                "사용해 수동으로 등록하세요."
            )
        elif not dto.units:
            dto.blockers.append(
                "노드가 systemd unit으로 실행 중이 아닙니다. 터미널에서 직접 실행한 노드는 "
                "Config App에서 재시작할 수 없으므로 systemd unit으로 실행한 뒤 다시 확인하세요."
            )
        elif all(unit.blocked_reason for unit in dto.units):
            dto.blockers.append("재시작 대상으로 지정할 수 있는 systemd unit이 없습니다.")
        dto.can_register = not dto.blockers
        return dto, param_file_draft(fq, collected.params)

    def _free_name(self, node: str) -> str:
        """다른 서브시스템과 겹치지 않는 이름.

        /camera/left 와 /camera/right 는 둘 다 camera 로 추론되므로 전체 경로를 쓴다.
        """
        full = re.sub(r"[^a-z0-9_]", "_", node.strip("/").lower())
        candidates = [subsystem_name(node), full, *(f"{full}_{i}" for i in range(2, 100))]
        used = {rel for sub in self._services.subsystems.values() for rel in sub.param_files}
        for name in candidates:
            rel = f"params/{name}.yaml"
            if name == "global" or name in self._services.subsystems or rel in used:
                continue
            if not self._store.path_of(rel).exists():
                return name
        raise RegistrationError(f"{node} 노드에 사용할 서브시스템 이름을 결정하지 못했습니다.")

    async def _candidates(
        self, node: str, matches: list[Match], processes: list[NodeProcess]
    ) -> list[UnitCandidateDTO]:
        out: dict[str, UnitCandidateDTO] = {}
        own = self._locator.own_unit()
        live = set(self._discovery.live_nodes())
        for match in matches:
            unit, scope = match.process.unit, match.process.scope
            if unit is None or scope is None or unit in out:
                continue
            together = {
                p.node for p in processes
                if p.unit == unit and p.scope == scope and p.node in live and p.node != node
            }
            # 이미 등록된 유닛이면 거기 적힌 노드도 함께 멈춘다
            together.update(n for n in self._services.nodes_in_unit(unit) if n != node)
            candidate = UnitCandidateDTO(
                unit=unit, scope=scope, exact=match.exact, pid=match.process.pid,
                also_restarts=sorted(together),
            )
            if unit == own:
                candidate.blocked_reason = (
                    "Config App 자체가 실행 중인 unit입니다. 재시작하면 적용 작업이 중단되므로 "
                    "선택할 수 없습니다."
                )
            else:
                candidate.blocked_reason = await self._unit_problem(unit, scope)
            if (
                candidate.blocked_reason is None
                and self._applier.systemctl_scope == "system"
                and os.geteuid() != 0
            ):
                candidate.warning = (
                    "시스템 unit입니다. Config App 실행 계정에 재시작 권한(polkit)이 "
                    "없으면 적용에 실패할 수 있습니다."
                )
            out[unit] = candidate
        return list(out.values())

    async def _unit_problem(self, unit: str, scope: str) -> str | None:
        """적용할 때 쓰는 것과 같은 systemctl 로 확인한다."""
        expected = self._applier.systemctl_scope
        if expected is not None and expected != scope:
            return (
                "사용자 unit이지만 Config App은 시스템 unit을 재시작하도록 설정되어 있습니다. "
                ".env 파일에 ROS_CONFIG_SYSTEMCTL_USER=1을 추가한 뒤 다시 실행하세요."
                if scope == "user"
                else "시스템 unit이지만 Config App은 사용자 unit을 재시작하도록 설정되어 있습니다. "
                "ROS_CONFIG_SYSTEMCTL_USER 설정을 제거한 뒤 다시 실행하세요."
            )
        try:
            fragment = await self._applier.unit_file(unit)
        except ApplyError as exc:
            return f"systemd unit을 확인할 수 없습니다: {exc}"
        if not fragment or fragment.startswith(_FOREIGN_UNIT_DIRS):
            return (
                "센서용으로 작성된 systemd unit이 아닙니다(OS 기본 서비스 또는 임시 unit). "
                "재시작 시 다른 프로세스가 함께 종료될 수 있습니다."
            )
        return None

    # ------------------------------------------------------------------ 등록

    async def register(self, node: str, request: RegistrationRequest, author: str) -> RegistrationDTO:
        if not request.confirm_restart:
            raise RegistrationError("재시작 허용 여부에 동의해야 등록할 수 있습니다.")
        dto, draft = await self._inspect(node)
        if dto.registered:
            raise RegistrationError(f"이미 등록된 노드입니다: {dto.node}")
        if dto.blockers:
            raise RegistrationError(" ".join(dto.blockers))
        chosen = next((u for u in dto.units if u.unit == request.unit), None)
        if chosen is None:
            raise RegistrationError(
                f"이 노드를 실행 중인 systemd unit({request.unit})으로 확인되지 않았습니다. "
                "화면을 새로고침한 뒤 다시 시도하세요."
            )
        if chosen.blocked_reason:
            raise RegistrationError(chosen.blocked_reason)
        unknown = sorted(set(request.topics) - set(dto.topics))
        if unknown:
            raise RegistrationError(
                f"노드가 발행하지 않는 토픽이 포함되어 있습니다: {', '.join(unknown)}"
            )

        # 여기부터 await 가 없다. 다른 등록이나 change set 이 끼어들 수 없다.
        self._save(dto, chosen, draft, request.topics, author)
        _log.info("%s 를 %s 로 등록했다 (유닛 %s)", dto.node, dto.subsystem, chosen.unit)
        return await self.inspect(dto.node)

    def _save(
        self, dto: RegistrationDTO, unit: UnitCandidateDTO, draft: str, topics: list[str], author: str
    ) -> None:
        if self._services.subsystem_of(dto.node) or dto.subsystem in self._services.subsystems:
            raise RegistrationError(
                "다른 등록 작업이 먼저 완료되었습니다. 화면을 새로고침한 뒤 다시 확인하세요."
            )
        services_path = self._root / "services.yaml"
        try:
            document = self._with_subsystem(services_path, dto, unit, topics)
            parsed = ServicesFile.model_validate(document)
        except (OSError, YAMLError, ValueError) as exc:
            raise RegistrationError(f"services.yaml을 수정할 수 없습니다: {exc}") from exc

        path = Path(dto.param_file)
        try:
            # 이미 있는 파일은 덮지 않는다 ("x")
            with path.open("x", encoding="utf-8") as fh:
                fh.write(draft)
        except OSError as exc:
            raise RegistrationError(f"파라미터 파일({path})을 생성할 수 없습니다: {exc}") from exc

        commit = None
        try:
            # 첫 변경이 실패했을 때 되돌아갈 기준이다. 없으면 revert 가 파일을 지운다.
            commit = self._git.commit(
                [path.name],
                f"{dto.node} 등록\n\nuser: {author}\nunit: {unit.unit}",
                author,
            )
            _replace_yaml(services_path, document)
        except (GitError, OSError) as exc:
            self._undo(path, commit, author)
            raise RegistrationError(f"저장에 실패해 변경 사항을 되돌렸습니다: {exc}") from exc
        self._services.replace(parsed.subsystems)

    def _with_subsystem(
        self, path: Path, dto: RegistrationDTO, unit: UnitCandidateDTO, topics: list[str]
    ) -> Any:
        """주석을 지킨 채 서브시스템 하나를 더한 services.yaml 문서."""
        with path.open("r", encoding="utf-8") as fh:
            document = _yaml.load(fh)
        subsystems = document["subsystems"]
        if not subsystems:  # `subsystems: {}` 는 한 줄 표기라 그대로 더하면 읽기 어렵다
            subsystems.fa.set_block_style()
        for sub in subsystems.values():
            companions = sub.get("restart_companions")
            if companions:
                sub["restart_companions"] = [
                    n for n in companions if normalize_node_name(n) != dto.node
                ]
        entry: dict[str, Any] = {
            "unit": unit.unit,
            "param_files": [f"params/{dto.subsystem}.yaml"],
            "nodes": [dto.node],
            "check_param_link": True,
        }
        companions = [n for n in unit.also_restarts if self._services.subsystem_of(n) is None]
        if companions:
            entry["restart_companions"] = companions
        if topics:
            entry["topics"] = [{"name": topic} for topic in topics]
        subsystems[dto.subsystem] = entry
        return document

    def _undo(self, path: Path, commit: str | None, author: str) -> None:
        try:
            if commit is not None:
                self._git.revert(commit, author)
            else:
                self._git.unstage(path.name)
                path.unlink(missing_ok=True)
        except (GitError, OSError) as exc:
            _log.error("등록 취소 중 %s 를 정리하지 못했다: %s", path, exc)

    # ------------------------------------------------------------------ 연결

    def unit_to_link(self, node: str) -> str:
        """재시작해서 연결할 유닛. 화면에서 등록하며 재시작에 동의한 것만 준다."""
        found = self._services.subsystem_of(normalize_node_name(node))
        if found is None or not found[1].check_param_link:
            raise RegistrationError("화면에서 등록한 노드만 자동으로 연결할 수 있습니다.")
        return found[1].unit

    async def wait_linked(self, node: str, timeout: float = 15.0) -> RegistrationDTO:
        """재시작한 드라이버가 파일을 읽는지 본다. 끝까지 읽지 않으면 그대로 알려준다.

        그래프에는 끝난 노드가 잠시 남으므로 노드가 보인다고 새 프로세스가 뜬 것은 아니다.
        """
        fq = normalize_node_name(node)
        sub = self._services.subsystem_of(fq)
        assert sub is not None  # unit_to_link 가 확인했다
        path = self._store.path_of(sub[1].param_files[0]).resolve()
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            processes = await asyncio.to_thread(self._locator.processes)
            if _reads(match_node(fq, processes), path):
                break
            await asyncio.sleep(0.5)
        return await self.inspect(fq)

    # ------------------------------------------------------------------ 적용 전 확인

    async def check_linked(self, units: list[str]) -> None:
        """드라이버가 등록한 파일을 읽지 않으면 적용을 막는다.

        그대로 진행하면 센서를 두 번 재시작하고 롤백될 뿐이다. 읽지 않는다고
        **확인된** 경우만 막고, 프로세스를 못 찾았으면 통과시킨다.
        """
        subs = [
            sub for sub in self._services.subsystems.values()
            if sub.unit in units and sub.check_param_link
        ]
        if not subs:
            return
        processes = await asyncio.to_thread(self._locator.processes)
        for sub in subs:
            path = self._store.path_of(sub.param_files[0]).resolve()
            for node in sub.nodes:
                if _reads(match_node(node, processes), path) is False:
                    raise ApplyError(
                        f"{node} 노드가 {path} 파일을 읽고 있지 않아 값을 변경해도 반영되지 "
                        "않습니다. launch 파일의 parameters 목록 마지막에 이 파일을 추가하고 "
                        "unit을 재시작하세요."
                    )


def _reads(matches: list[Match], path: Path) -> bool | None:
    """노드가 path 를 parameter file 로 받았는지. 프로세스를 모르면 None."""
    if not matches:
        return None
    return any(p.resolve() == path for m in matches for p in m.process.params_files)


def _replace_yaml(path: Path, document: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            _yaml.dump(document, fh)
            fh.flush()
            os.fsync(fh.fileno())
        tmp.chmod(path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
