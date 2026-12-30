"""REST / WebSocket 엔드포인트와 정적 파일 서빙 (명세 §7.3).

프론트엔드 빌드 산출물을 Config App 이 직접 서빙하므로 별도 웹 서버를 두지 않는다
(§8). 따라서 프로세스는 하나이고 CORS 문제도 없다.
"""

from __future__ import annotations

import asyncio
import logging
import os
from urllib.parse import unquote
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi import Request

from . import workspaces
from fastapi.staticfiles import StaticFiles

from .changesets import ChangeSetRunner
from .errors import ApplyError, ChangeSetBusy
from .gitparams import GitError, GitParams
from .models import (
    ChangeSetRequest,
    ChangeSetResult,
    DiscoverySnapshotDTO,
    NodeParamsDTO,
    OnboardingChoicesDTO,
    OnboardingDTO,
    OnboardingStepDTO,
    RegistrationDTO,
    RegistrationRequest,
    Role,
    SafetyMode,
    SafetyRules,
)
from .onboarding import (
    OnboardingChoices,
    ParamChoice,
    build_steps,
    count_todo,
    driver_name,
    editable_params,
    param_file_draft,
    schema_draft,
    services_snippet,
    subsystem_name,
    unit_name,
)
from .registration import Registrar, RegistrationError
from .store import normalize_node_name
from .validator import SafetyGate

if TYPE_CHECKING:  # rclpy 를 끌어오지 않는다. 라우터는 덕 타이핑으로 쓴다.
    from .discovery import Discovery

_log = logging.getLogger(__name__)

_STREAM_PERIOD_SEC = 2.0


class StreamHub:
    """/api/v1/stream 연결 묶음.

    끊긴 동안의 이벤트는 재전송하지 않는다. 클라이언트가 재연결 시 상태를
    재동기화한다 (§7.3).
    """

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def add(self, socket: WebSocket) -> None:
        async with self._lock:
            self._clients.add(socket)

    async def remove(self, socket: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(socket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._clients)
        for socket in targets:
            try:
                await socket.send_json(message)
            except Exception:
                await self.remove(socket)


def _decode_header(value: str | None) -> str | None:
    """HTTP 헤더 값을 UTF-8 로 복구한다.

    ASGI 서버는 헤더를 latin-1 로 디코딩한다(RFC 9110). 그래서 한글 사용자
    이름이 들어오면 글자가 깨져 감사 로그(§10.3)가 손상된다. latin-1 로 되돌린
    뒤 UTF-8 로 다시 읽어 복구한다.
    """
    if value is None:
        return None
    try:
        return value.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return value


def _identity(
    role_header: str | None, user_header: str | None
) -> tuple[Role, str]:
    """요청자의 역할과 이름.

    인증은 M3 에서 붙인다 (§13.1). 그때까지는 헤더로 받고, 없으면 engineer 로
    간주하되 경고를 남긴다. 운영 배포 전에 반드시 교체해야 한다.
    """
    user = _decode_header(user_header) or "anonymous"
    if role_header is None:
        _log.warning(
            "X-AV-Role 헤더가 없어 engineer 로 간주한다. 인증은 M3 에서 붙는다."
        )
        return Role.ENGINEER, user
    try:
        return Role(role_header), user
    except ValueError:
        raise HTTPException(
            status_code=400, detail=f"알 수 없는 역할: {role_header}"
        ) from None


def build_router(
    discovery: Discovery,
    safety: SafetyRules,
    gate: SafetyGate,
    runner: ChangeSetRunner,
    git: GitParams,
    hub: StreamHub,
    registrar: Registrar | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    # ------------------------------------------------------------------ 조회

    @router.get("/workspace")
    async def current_workspace() -> dict[str, Any]:
        from .drivers import workspace

        return {
            **workspace(), "choices": workspaces.choices(), "lock": await workspaces.conflict(),
            "instance": os.getpid(), "switch_failed": os.getenv("AV_CONFIG_SWITCH_FAILED") == "1",
        }

    @router.post("/workspace/switch")
    async def switch_workspace(
        request: Request, payload: dict[str, str],
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> dict[str, str]:
        role, author = _identity(x_av_role, x_av_user)
        if role not in (Role.ENGINEER, Role.ADMIN):
            raise HTTPException(403, "워크스페이스 전환에는 engineer 이상 권한이 필요합니다.")
        info = workspaces.workspace()
        target = payload.get("target", "")
        path = workspaces.choices().get(target)
        if not path or (path == info["path"] and not await workspaces.conflict()):
            raise HTTPException(400, "전환할 수 없는 워크스페이스입니다.")
        if payload.get("current") != info["root"]:
            raise HTTPException(409, "현재 워크스페이스가 변경되었습니다. 새로고침하세요.")
        state = request.app.state
        if runner.busy or state.writes > 1 or state.switching:
            raise HTTPException(409, "다른 작업이 진행 중입니다.")
        if reason := gate.blocks_any():
            raise HTTPException(409, reason)
        _log.info("%s 워크스페이스 전환 %s → %s", author, info["path"], path)
        state.switching = target
        asyncio.get_running_loop().call_later(0.4, state.shutdown_web)
        return {"path": path}

    @router.post("/velodyne/settings")
    async def configure_velodyne(
        values: dict[str, Any],
        expected: dict[str, Any],
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> dict[str, bool]:
        role, author = _identity(x_av_role, x_av_user)
        if role not in (Role.ENGINEER, Role.ADMIN):
            raise HTTPException(403, "장치 설정은 engineer 이상 권한이 필요합니다.")
        try:
            await runner.configure_velodyne(values, expected, author)
        except (ChangeSetBusy, ApplyError, KeyError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"saved": True}

    @router.get("/measurements")
    async def measurements():
        monitor = runner.measurements
        if not monitor:
            return {"active": [], "last": {}, "nodes": {}}
        from .measurements import NODES
        return {"active": sorted(monitor.active), "last": monitor.last, "nodes": NODES}

    @router.post("/drivers/{driver_id}/measure")
    async def measure_driver(driver_id: str):
        try:
            return await runner.measure(driver_id)
        except ChangeSetBusy as exc:
            raise HTTPException(409, "다른 작업이 진행 중입니다.") from exc
        except ApplyError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/drivers")
    async def drivers() -> list[dict[str, Any]]:
        return await runner.drivers()

    @router.post("/drivers/start")
    @router.post("/drivers/stop")
    async def control_selected_drivers(
        request: Request,
        payload: dict[str, list[str]],
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> dict[str, bool]:
        role, author = _identity(x_av_role, x_av_user)
        if role not in (Role.ENGINEER, Role.ADMIN):
            raise HTTPException(403, "드라이버 제어는 engineer 이상 권한이 필요합니다.")
        if set(payload) != {"ids"} or not payload["ids"]:
            raise HTTPException(400, "제어할 드라이버를 선택하세요.")
        try:
            stop = request.url.path.endswith("/stop")
            await runner.control_drivers(payload["ids"], author, stop=stop)
        except ChangeSetBusy as exc:
            raise HTTPException(409, "다른 작업이 진행 중입니다.") from exc
        except ApplyError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"stopped" if stop else "started": True}

    @router.post("/drivers/{driver_id}/start")
    @router.post("/drivers/{driver_id}/stop")
    async def control_driver(
        request: Request,
        driver_id: str,
        payload: dict[str, Any],
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> dict[str, bool]:
        role, author = _identity(x_av_role, x_av_user)
        if role not in (Role.ENGINEER, Role.ADMIN):
            raise HTTPException(403, "드라이버 제어는 engineer 이상 권한이 필요합니다.")
        if payload:
            raise HTTPException(400, "별도 실행 옵션은 지원하지 않습니다.")
        try:
            stop = request.url.path.endswith("/stop")
            await runner.start_driver(driver_id, author, stop=stop)
        except ChangeSetBusy as exc:
            raise HTTPException(409, "다른 작업이 진행 중입니다.") from exc
        except ApplyError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"stopped" if stop else "started": True}

    @router.get("/nodes", response_model=DiscoverySnapshotDTO)
    async def list_nodes() -> DiscoverySnapshotDTO:
        """노드 목록, 매칭된 스키마, unit 매핑, 상태 (§8.1 노드 목록)."""
        return await discovery.snapshot()

    # 주의: 초안의 /nodes/{node}/params 는 라우팅할 수 없다. 노드 이름이 슬래시를
    # 포함하므로 path 변환기가 뒤의 /params 까지 먹는다. 노드 이름을 마지막에 둔다.
    @router.get("/params/{node:path}", response_model=NodeParamsDTO)
    async def node_params(node: str) -> NodeParamsDTO:
        """파라미터 목록 (런타임값, 저장값, drift, 스키마 정보)."""
        fq = normalize_node_name(node)
        result = await discovery.collect_params(fq)
        if result.node.unreachable_reason and not result.params:
            # 404 가 아니라 503 이다. 노드는 ROS 그래프에 **있고**, 응답하지 않는
            # 것은 그 노드의 파라미터 서비스다. 404 로 두면 "그런 노드 없음"으로
            # 읽혀서, 목록에 보이는 노드를 눌렀는데 없다고 하는 모순이 된다.
            raise HTTPException(
                status_code=503, detail=f"{fq}: {result.node.unreachable_reason}"
            )
        return result

    @router.get("/safety")
    async def safety_state() -> dict[str, Any]:
        """현재 적용 가능 여부와 사유 (§10.1)."""
        locked = gate.blocks_any() or await workspaces.conflict()
        return {
            "mode": safety.mode.value,
            "apply_allowed": locked is None,
            "reason": locked
            or (
                "safety.mode=open(개발 모드)입니다. 적용 시마다 경고 로그가 기록됩니다."
                if safety.mode is SafetyMode.OPEN
                else "차량이 정차 상태입니다."
            ),
            "vehicle_state_topic": safety.vehicle_state.topic or None,
            "vehicle_state_known": gate.state_known,
            "busy_changeset": runner.busy,
        }

    @router.get("/onboarding/{node:path}", response_model=OnboardingDTO)
    async def onboarding(node: str) -> OnboardingDTO:
        """신규 센서 등록에 필요한 초안과 절차 (§12.2).

        자동 수집 결과로 services.yaml 조각, parameter file, 스키마 초안을 만든다.
        계층·적용 방식·등급은 ROS 가 알려줄 수 없으므로 TODO 로 남는다.
        """
        return await _onboarding(node, OnboardingChoicesDTO())

    @router.post("/onboarding/{node:path}", response_model=OnboardingDTO)
    async def onboarding_draft(
        node: str, choices: OnboardingChoicesDTO
    ) -> OnboardingDTO:
        """사람이 정한 값을 박아 넣은 초안 (§12.2).

        아무것도 저장하지 않는다. services.yaml 과 스키마는 코드 리뷰를 거쳐
        리포에 들어가야 하므로, 이 엔드포인트는 붙여 넣을 본문만 돌려준다.
        """
        return await _onboarding(node, choices)

    async def _onboarding(node: str, choices: OnboardingChoicesDTO) -> OnboardingDTO:
        fq = normalize_node_name(node)
        collected = await discovery.collect_params(fq)
        dto = collected.node
        sub = subsystem_name(fq)

        topics = discovery.published_topics(fq)
        services = sorted(discovery.services_of(fq))
        # 표준 파라미터 서비스는 모든 노드가 가지므로 매칭 조건으로 쓸모가 없다
        services = [
            srv
            for srv in services
            if not srv.endswith(
                (
                    "/list_parameters",
                    "/get_parameters",
                    "/set_parameters",
                    "/describe_parameters",
                    "/get_parameter_types",
                    "/set_parameters_atomically",
                    "/get_type_description",
                )
            )
        ]

        notes: list[str] = []
        if not dto.alive:
            notes.append(
                "노드가 실행 중이 아니므로 파라미터 파일에 저장된 값만 초안에 반영됩니다. "
                "장치를 연결하고 노드를 실행한 뒤 다시 생성하는 것을 권장합니다."
            )
        if dto.registered and dto.schema_driver is None:
            notes.append(
                "services.yaml에는 등록되어 있으나 매칭된 스키마가 없습니다. 모든 파라미터가 "
                "restart / engineer로 간주되며 device 계층 검증을 수행할 수 없습니다."
            )
        if not dto.registered:
            notes.append(
                "services.yaml에 등록되지 않아 변경 사항을 저장할 파일이 없습니다. "
                "등록 전까지 이 노드는 읽기 전용입니다."
            )
        if not services:
            notes.append(
                "표준 파라미터 서비스 외에 드라이버 전용 서비스가 감지되지 않았습니다. "
                "reconfigure 적용 및 device 계층 반영 확인을 사용할 수 없으므로 "
                "드라이버 수정이 필요할 수 있습니다."
            )

        steps = build_steps(
            registered=dto.registered,
            has_schema=dto.schema_driver is not None,
            alive=dto.alive,
            has_param_file=bool(dto.param_files),
        )

        picked = OnboardingChoices(
            launch=choices.launch,
            driver=choices.driver,
            topic_hz=None if choices.topic_hz is None else dict(choices.topic_hz),
            required_services=choices.required_services,
            layer=choices.layer.value if choices.layer else None,
            apply=choices.apply.value if choices.apply else None,
            tier=choices.tier.value if choices.tier else None,
            readback_service=choices.readback_service,
            params={
                name: ParamChoice(
                    label=item.label,
                    layer=item.layer.value if item.layer else None,
                    apply=item.apply.value if item.apply else None,
                    tier=item.tier.value if item.tier else None,
                    readback_service=item.readback_service,
                    readback_json_path=item.readback_json_path,
                )
                for name, item in choices.params.items()
            },
        )

        snippet = services_snippet(
            fq,
            topics,
            existing_subsystem=dto.subsystem,
            existing_unit=dto.unit,
            existing_param_files=dto.param_files or None,
            choices=picked,
        )
        params_draft = param_file_draft(fq, collected.params)
        schema = schema_draft(fq, collected.params, services, choices=picked)

        return OnboardingDTO(
            node=fq,
            registered=dto.registered,
            has_schema=dto.schema_driver is not None,
            alive=dto.alive,
            subsystem=dto.subsystem or sub,
            unit=dto.unit or unit_name(sub),
            param_file=f"params/{sub}.yaml",
            schema_file=f"schemas/{driver_name(fq)}.yaml",
            services_snippet=snippet,
            param_file_draft=params_draft,
            schema_draft=schema,
            topics=topics,
            editable_params=editable_params(collected.params),
            todo_count=count_todo(snippet, params_draft, schema),
            steps=[OnboardingStepDTO(**vars(step)) for step in steps],
            notes=notes,
        )

    # ------------------------------------------------------------------ 등록

    def _registrar() -> Registrar:
        if registrar is None:
            raise HTTPException(
                status_code=503, detail="이 서버에서는 노드 등록 기능을 사용할 수 없습니다."
            )
        return registrar

    @router.get("/registration/{node:path}", response_model=RegistrationDTO)
    async def registration(node: str) -> RegistrationDTO:
        """등록에 쓸 유닛과 parameter file, 등록을 막는 사유 (§12.2)."""
        return await _registrar().inspect(node)

    @router.post("/registration/{node:path}", response_model=RegistrationDTO)
    async def register(
        node: str,
        request: RegistrationRequest,
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> RegistrationDTO:
        """parameter file 과 services.yaml 에 노드를 등록한다. 재시작하지 않는다."""
        role, author = _identity(x_av_role, x_av_user)
        if role not in (Role.ENGINEER, Role.ADMIN):
            raise HTTPException(
                status_code=403, detail="노드 등록은 engineer 이상 권한이 필요합니다."
            )
        if runner.busy is not None:
            raise HTTPException(
                status_code=409,
                detail="설정 적용이 진행 중입니다. 완료된 뒤 다시 시도하세요.",
            )
        try:
            return await _registrar().register(node, request, author)
        except RegistrationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/link/{node:path}", response_model=RegistrationDTO)
    async def link(
        node: str,
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> RegistrationDTO:
        """등록한 노드의 유닛을 재시작해 parameter file 을 읽게 하고, 읽는지 확인한다."""
        role, author = _identity(x_av_role, x_av_user)
        if role not in (Role.ENGINEER, Role.ADMIN):
            raise HTTPException(
                status_code=403, detail="unit 재시작은 engineer 이상 권한이 필요합니다."
            )
        reg = _registrar()
        try:
            unit = reg.unit_to_link(node)
            _log.info("%s 가 %s 를 재시작해 %s 를 연결한다", author, unit, node)
            await runner.restart_unit(unit)
            return await reg.wait_linked(node)
        except ChangeSetBusy as exc:
            raise HTTPException(
                status_code=409, detail="설정 적용이 진행 중입니다. 완료된 뒤 다시 시도하세요."
            ) from exc
        except (RegistrationError, ApplyError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    # ------------------------------------------------------------------ 적용

    @router.post("/changesets", response_model=ChangeSetResult)
    async def submit_changeset(
        request: ChangeSetRequest,
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> ChangeSetResult:
        """change set 검증만(dry_run=true) 또는 적용 (§6.1)."""
        role, author = _identity(x_av_role, x_av_user)
        try:
            return await runner.submit(request, role, author, progress=hub.broadcast)
        except ChangeSetBusy as exc:
            # 두 번째 요청은 대기열이 아니라 거부한다 (§6.3)
            raise HTTPException(
                status_code=409,
                detail=f"이미 실행 중인 변경 작업이 있습니다: {exc}",
            ) from exc

    @router.get("/changesets/{changeset_id}", response_model=ChangeSetResult)
    async def changeset_status(changeset_id: str) -> ChangeSetResult:
        result = runner.history.get(changeset_id)
        if result is None:
            raise HTTPException(status_code=404, detail="해당 변경 작업을 찾을 수 없습니다.")
        return result

    # ------------------------------------------------------------------ 이력

    @router.get("/history")
    async def history(limit: int = 50) -> dict[str, Any]:
        """변경 이력 (git log 기반, §7.3)."""
        if not git.is_repo():
            raise HTTPException(
                status_code=503,
                detail=f"{git.repo} 경로가 git 저장소가 아닙니다. git init으로 저장소를 초기화하세요.",
            )
        return {
            "clean": git.is_clean(),
            "dirty_files": git.dirty_files(),
            "commits": [c.__dict__ for c in git.log(limit)],
        }

    @router.get("/history/{commit}/diff")
    async def history_diff(commit: str) -> dict[str, str]:
        try:
            return {"diff": git.show_diff(commit)}
        except GitError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/history/{commit}/restore")
    async def restore(
        commit: str,
        x_av_role: str | None = Header(default=None),
        x_av_user: str | None = Header(default=None),
    ) -> dict[str, str]:
        """특정 시점으로 복원한다. 새 commit 으로 쌓이므로 이력이 사라지지 않는다."""
        role, author = _identity(x_av_role, x_av_user)
        if role not in (Role.ENGINEER, Role.ADMIN):
            raise HTTPException(
                status_code=403, detail="이력 복원은 engineer 이상 권한이 필요합니다."
            )
        try:
            sha = git.restore(commit, author, f"{commit[:8]} 시점으로 복원")
        except GitError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "commit": sha,
            "note": (
                "파라미터 파일만 복원되었습니다. 노드에 반영하려면 해당 unit을 재시작해 "
                "변경 사항을 적용하세요."
            ),
        }

    # ------------------------------------------------------------------ 스트림

    @router.websocket("/stream")
    async def stream(websocket: WebSocket) -> None:
        """적용 진행, 노드 상태, 점검 결과 실시간 푸시 (§7.3).

        모든 메시지에 type 디스크리미네이터를 둔다.
        """
        await websocket.accept()
        await hub.add(websocket)
        try:
            while True:
                snapshot = await discovery.snapshot()
                for node in snapshot.nodes:
                    await websocket.send_json(
                        {
                            "type": "node_state",
                            "node": node.name,
                            "alive": node.alive,
                            "unit": node.unit,
                            "drift_count": node.drift_count,
                            "unreachable_reason": node.unreachable_reason,
                        }
                    )
                await asyncio.sleep(_STREAM_PERIOD_SEC)
        except WebSocketDisconnect:
            _log.debug("WebSocket 연결 종료")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.warning("WebSocket 오류: %s", exc)
        finally:
            await hub.remove(websocket)

    return router


def build_app(
    discovery: Discovery,
    safety: SafetyRules,
    gate: SafetyGate,
    runner: ChangeSetRunner,
    git: GitParams,
    static_dir: Path,
    registrar: Registrar | None = None,
) -> FastAPI:
    app = FastAPI(
        title="AV Web Configure App",
        version="0.2.0",
        description="ROS 2 파라미터 설정 도구 (M1 조회 + M2 적용)",
    )
    app.state.switching = None
    app.state.writes = 0

    @app.middleware("http")
    async def profile_guard(request: Request, call_next):
        if request.method != "POST":
            return await call_next(request)
        state = request.app.state
        if state.switching:
            return JSONResponse({"detail": "워크스페이스 전환 중입니다."}, status_code=409)
        profile = request.headers.get("x-av-profile")
        if profile and unquote(profile) != workspaces.workspace()["root"]:
            return JSONResponse({"detail": "워크스페이스가 바뀌었습니다. 새로고침하세요."}, status_code=409)
        state.writes += 1
        try:
            if request.url.path != "/api/v1/workspace/switch":
                if reason := await workspaces.conflict():
                    return JSONResponse({"detail": reason}, status_code=409)
            return await call_next(request)
        finally:
            state.writes -= 1

    hub = StreamHub()
    app.include_router(build_router(discovery, safety, gate, runner, git, hub, registrar))

    if static_dir.is_dir():
        _mount_spa(app, static_dir)
        _log.info("정적 파일 서빙: %s", static_dir)
    else:
        _log.warning("정적 파일 디렉터리 없음: %s. frontend 를 빌드하라.", static_dir)

        @app.get("/")
        async def placeholder() -> dict[str, str]:
            return {
                "status": "ok",
                "note": "프론트엔드가 빌드되지 않았습니다. /docs에서 API 문서를 확인하세요.",
            }

    return app


def _mount_spa(app: FastAPI, static_dir: Path) -> None:
    """SPA 를 서빙한다.

    StaticFiles 만 쓰면 /history 같은 클라이언트 라우트를 직접 요청할 때 404 가
    난다. 브라우저 새로고침, 북마크, URL 공유가 모두 깨지므로 라우트처럼 보이는
    경로는 index.html 로 넘긴다.
    """
    root = static_dir.resolve()
    index = root / "index.html"

    assets = root / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str) -> FileResponse:
        # API 경로는 라우터가 먼저 받는다. 여기 오면 없는 엔드포인트다.
        if full_path.startswith(("api/", "docs", "openapi.json", "redoc")):
            raise HTTPException(status_code=404, detail="존재하지 않는 엔드포인트입니다.")

        if full_path:
            candidate = (root / full_path).resolve()
            # 경로 탈출 방지: 반드시 static 디렉터리 안이어야 한다
            if candidate.is_file() and (candidate == root or root in candidate.parents):
                return FileResponse(candidate)
            # 확장자가 있는데 파일이 없으면 진짜 404 다. index.html 을 주면
            # 잘못된 Content-Type 으로 응답하게 된다.
            if Path(full_path).suffix:
                raise HTTPException(
                    status_code=404, detail=f"파일을 찾을 수 없습니다: {full_path}"
                )

        return FileResponse(index)
