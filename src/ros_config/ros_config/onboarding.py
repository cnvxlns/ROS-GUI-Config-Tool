"""신규 센서 온보딩 보조 (명세 §12.2).

자동 수집(§5.1)으로 얻은 파라미터 정보를 바탕으로 사람이 채워야 할 설정 파일의
초안을 만든다. 손으로 ros2 param describe 를 돌려 YAML 을 쓰는 공수를 줄이는 것이
목적이다.

**초안은 초안이다.** 계층(layer), 적용 방식(apply), 노출 등급(tier) 은 ROS 가
알려주지 않는다. 어떤 파라미터가 장치 펌웨어에 쓰이는지, 실행 중 바꿀 수 있는지는
드라이버 문서와 장치 명세를 봐야 한다. 그래서 그 자리는 TODO 로 남긴다.

사람이 그 자리를 정하면 OnboardingChoices 로 받아 초안에 박아 넣는다. 생성 로직을
여기 한 곳에 두는 이유는, 화면에서 문자열을 치환하면 들여쓰기와 YAML 따옴표 규칙이
두 곳으로 갈라지기 때문이다. 화면은 무엇을 물어볼지만 알면 된다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from math import isfinite
from typing import Any

from .models import ParamDTO, ParamType, Tier
from .paramdoc import ParamDoc

# 사람이 반드시 확인해야 하는 자리
TODO = "TODO"


@dataclass
class ParamChoice:
    """파라미터 하나에 대해 사람이 정한 값. None 은 아직 정하지 않았다는 뜻이다."""

    label: str | None = None
    layer: str | None = None
    apply: str | None = None
    tier: str | None = None
    # layer 가 device 면 필수다 (§4.4). 노드 파라미터를 되읽으면 요청값이 그대로
    # 돌아와서, 장치가 값을 거부하거나 보정한 경우를 감지할 수 없기 때문이다.
    #
    # ServiceRef 형태로 들어간다: { service: "...", json_path: "$...." }.
    # 장치 전체 설정을 JSON 으로 돌려주는 조회 서비스가 흔하므로(ouster 의
    # /ouster/get_config 가 그렇다) 서비스는 노드 전체가 공유하고 json_path 만
    # 파라미터마다 다른 경우가 보통이다.
    readback_service: str | None = None
    readback_json_path: str | None = None


@dataclass
class OnboardingChoices:
    """초안의 TODO 자리에 넣을 값.

    params 의 항목이 기본값(layer/apply/tier)을 덮는다. 대부분의 파라미터가 같은
    계층·적용 방식을 쓰므로 기본값을 한 번 고르고 예외만 덮는 편이 빠르다.
    """

    launch: str | None = None
    driver: str | None = None
    # 토픽 이름 -> 기대 주기(Hz). None 은 "아직 안 봤다", 빈 dict 는 "확인했고
    # 감시할 토픽이 없다"는 뜻이다. 둘을 구분해야 TODO 가 영영 남지 않는다.
    topic_hz: dict[str, float] | None = None
    required_services: list[str] | None = None

    # 모든 파라미터에 적용할 기본값
    layer: str | None = None
    apply: str | None = None
    tier: str | None = None
    readback_service: str | None = None

    params: dict[str, ParamChoice] = field(default_factory=dict)

    def for_param(self, name: str) -> ParamChoice:
        """기본값 위에 파라미터별 선택을 덮은 결과."""
        override = self.params.get(name) or ParamChoice()
        return ParamChoice(
            label=override.label,
            layer=override.layer or self.layer,
            apply=override.apply or self.apply,
            tier=override.tier or self.tier,
            readback_service=override.readback_service or self.readback_service,
            readback_json_path=override.readback_json_path,
        )


_NO_CHOICES = OnboardingChoices()

_TYPE_NAME = {
    ParamType.NOT_SET: "미설정",
    ParamType.BOOL: "bool",
    ParamType.INTEGER: "int",
    ParamType.DOUBLE: "double",
    ParamType.STRING: "string",
    ParamType.BYTE_ARRAY: "byte[]",
    ParamType.BOOL_ARRAY: "bool[]",
    ParamType.INTEGER_ARRAY: "int[]",
    ParamType.DOUBLE_ARRAY: "double[]",
    ParamType.STRING_ARRAY: "string[]",
}


@dataclass
class OnboardingStep:
    """§12.2 절차의 한 단계."""

    number: int
    title: str
    detail: str
    done: bool | None = None  # None = Config App 이 판단할 수 없다


@dataclass
class OnboardingDraft:
    node: str
    subsystem: str
    unit: str
    param_file: str
    schema_file: str
    services_snippet: str
    param_file_draft: str
    schema_draft: str
    steps: list[OnboardingStep] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# 이름 추론
# --------------------------------------------------------------------------


def subsystem_name(node: str) -> str:
    """노드 이름에서 서브시스템 이름을 추론한다.

    /gnss_imu/driver -> gnss_imu
    /talker          -> talker
    네임스페이스가 여러 단계면 첫 단계를 쓴다.
    """
    parts = [p for p in node.split("/") if p]
    if not parts:
        return "unnamed"
    name = parts[0] if len(parts) > 1 else parts[-1]
    return re.sub(r"[^a-z0-9_]", "_", name.lower())


def unit_name(subsystem: str) -> str:
    return "ros-" + subsystem.replace("_", "-") + ".service"


def driver_name(node: str) -> str:
    """스키마의 driver 필드 후보. 실제 패키지 이름은 사람이 확인해야 한다."""
    return subsystem_name(node) + "_driver"


# --------------------------------------------------------------------------
# YAML 스칼라
# --------------------------------------------------------------------------

_PLAIN_SAFE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")
# YAML 1.1 에서 따옴표 없이 쓰면 bool 로 읽히는 값들
_AMBIGUOUS = {
    "y", "n", "yes", "no", "true", "false", "on", "off",
    "null", "~", "none",
}


def yaml_scalar(value: Any) -> str:
    """값을 YAML 리터럴로 바꾼다. 애매하면 따옴표를 씌운다."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(yaml_scalar(v) for v in value) + "]"

    text = str(value)
    if text == "":
        return '""'
    if text.lower() in _AMBIGUOUS or not _PLAIN_SAFE.match(text):
        # JSON 문자열은 YAML 큰따옴표 문자열이기도 하다. 줄바꿈과 제어 문자까지 처리한다.
        return json.dumps(text, ensure_ascii=False)
    return text


# --------------------------------------------------------------------------
# 초안 생성
# --------------------------------------------------------------------------


def services_snippet(
    node: str,
    topics: list[str],
    existing_subsystem: str | None = None,
    existing_unit: str | None = None,
    existing_param_files: list[str] | None = None,
    choices: OnboardingChoices = _NO_CHOICES,
) -> str:
    """services.yaml 의 subsystems 아래에 붙여 넣을 조각 (§11.2).

    이미 등록된 노드면 실제 등록 이름을 쓴다. 추론한 이름을 보여주면 그대로
    붙여 넣었을 때 같은 노드가 두 서브시스템에 중복 등록된다.
    """
    sub = existing_subsystem or subsystem_name(node)
    unit = existing_unit or unit_name(sub)
    param_files = existing_param_files or [f"params/{sub}.yaml", "params/global.yaml"]
    registered = existing_subsystem is not None

    header = (
        "# 이미 등록된 노드입니다. 현재 services.yaml 내용을 그대로 표시합니다."
        if registered
        else "# config/services.yaml의 subsystems: 하위에 추가하세요."
    )
    lines = [
        header,
        "# unit, launch는 실제 배포 구성에 맞게 수정해야 합니다.",
        f"  {sub}:",
        f"    unit: {unit}",
        _launch_line(sub, choices.launch),
        "    # 나열 순서대로 병합됩니다. global.yaml이 뒤에 오므로 전역 설정이 우선 적용됩니다.",
        f"    param_files: [{', '.join(param_files)}]",
        f'    nodes: ["{node}"]',
    ]
    picked_hz = choices.topic_hz or {}
    if topics:
        lines.append("    topics:")
        for topic in topics:
            lines.append(_topic_line(topic, picked_hz.get(topic)))
    elif choices.topic_hz is not None:
        # 사람이 "감시할 토픽 없음"을 명시했다.
        lines.append("    # topics: 감시할 토픽 없음")
    else:
        lines.append(f"    # topics: 점검 규칙에서 감시할 주요 토픽을 입력하세요 ({TODO})")
    return "\n".join(lines) + "\n"


def _launch_line(sub: str, launch: str | None) -> str:
    if launch:
        return f"    launch: {yaml_scalar(launch)}"
    return (
        f'    launch: "ros2 launch ros_bringup {sub}.launch.py"'
        f"   # {TODO}: 실제 launch 파일"
    )


def _topic_line(topic: str, hz: float | None) -> str:
    """점검 규칙이 감시할 토픽 한 줄.

    expect_hz 는 측정값이 아니라 **공칭값**이다. 지금 측정한 값을 그대로 적으면
    현재의 성능 저하를 정상으로 굳히게 된다. 그래서 자동으로 채우지 않는다.
    """
    if hz is None:
        return f'      - {{ name: "{topic}", expect_hz: 0.0 }}   # {TODO}: ros2 topic hz로 확인'
    return f'      - {{ name: "{topic}", expect_hz: {hz!r} }}' 


def saveable_params(params: list[ParamDTO]) -> list[ParamDTO]:
    """parameter file 에 적을 수 있는 파라미터.

    ROS 의 YAML 파서는 빈 배열과 byte 배열을 읽지 못한다. 하나라도 들어가면 노드가 아예
    뜨지 않으므로 빼고, 그 값은 드라이버 기본값에 맡긴다.
    """
    return [
        param
        for param in sorted(params, key=lambda p: p.name)
        if not (param.read_only or param.tier is Tier.READ_ONLY)
        and param.type not in (ParamType.NOT_SET, ParamType.BYTE_ARRAY)
        and param.runtime_value is not None
        and param.runtime_value != []
        and _finite(param.runtime_value)
    ]


def _finite(value: Any) -> bool:
    values = value if isinstance(value, (list, tuple)) else [value]
    return all(isfinite(v) for v in values if isinstance(v, float))


def param_file_draft(node: str, params: list[ParamDTO]) -> str:
    """현재 런타임 값으로 parameter file 초안을 만든다.

    read_only 파라미터는 넣지 않는다. YAML 에 써도 드라이버가 거부한다.
    """
    sub = subsystem_name(node)
    lines = [
        f"# config/params/{sub}.yaml",
        f"# {node} 노드의 현재 런타임 값으로 생성한 초안입니다.",
        "# 드라이버 기본값과 같은 항목은 생략해도 되지만, 명시해 두면 설정 의도를 파악하기 좋습니다.",
        "",
        f"{node}:",
        "  ros__parameters:",
    ]
    written = 0
    for param in saveable_params(params):
        lines.append(f"    {param.name}: {yaml_scalar(param.runtime_value)}")
        written += 1
    if written == 0:
        lines.append("    # 수집된 값이 없습니다. 노드가 실행 중인지 확인하세요.")
    return "\n".join(lines) + "\n"


def schema_draft(
    node: str,
    params: list[ParamDTO],
    services: list[str],
    docs: dict[str, ParamDoc] | None = None,
    choices: OnboardingChoices = _NO_CHOICES,
) -> str:
    """스키마 초안 (§4.4).

    이름, 타입, 범위는 자동 수집 결과로 채운다. layer / apply / tier 는 ROS 가
    알려줄 수 없으므로 TODO 로 둔다.

    docs 는 드라이버가 배포하는 parameter file 주석에서 뽑아낸 문서다(§12.2).
    ParameterDescriptor 를 채우지 않는 드라이버에서는 설명과 허용 값을 여기서만
    얻을 수 있다. 다만 드라이버 문서가 틀렸을 수 있으므로 사람이 확인해야 한다.
    """
    driver = choices.driver or driver_name(node)
    lines = [
        f"driver: {driver}"
        if choices.driver
        else f"driver: {driver}   # {TODO}: 실제 드라이버 패키지 이름",
        "match:",
        f'  node_name_regex: "^{re.escape(node)}$"',
    ]
    required = choices.required_services if choices.required_services is not None else services
    if required:
        lines.append("  required_services:")
        for service in required:
            lines.append(f'    - "{service}"')
    elif choices.required_services is not None:
        # 사람이 "없음"을 명시했다. 더 물어볼 것이 없다.
        lines.append("  required_services: []")
    else:
        lines.append(
            f"  required_services: []   # {TODO}: ros2 service list로 확인"
        )
    lines.append("")
    lines.append("params:")

    if not params:
        lines.append("  # 수집된 파라미터가 없습니다. 노드가 실행 중인지 확인하세요.")
        return _with_header(node, driver, lines)

    for param in sorted(params, key=lambda p: p.name):
        lines.extend(
            _param_block(
                param, (docs or {}).get(param.name), choices.for_param(param.name)
            )
        )

    return _with_header(node, driver, lines)


def _with_header(node: str, driver: str, body: list[str]) -> str:
    """머리말을 붙여 완성한다.

    머리말을 본문보다 **뒤에** 만드는 이유는 count_todo 때문이다. "아래 TODO 를
    채워라"라는 안내문에 TODO 라는 낱말이 들어가면 남은 자리 수가 부풀려지고,
    다 채운 초안도 영영 0 이 되지 않는다. 그래서 본문을 먼저 만들어 세고, 남은
    자리가 있을 때만 안내문을 붙인다.
    """
    text = "\n".join(body) + "\n"
    header = [
        f"# config/schemas/{driver}.yaml",
        "#",
        f"# {node} 노드의 자동 수집 결과로 생성한 초안입니다.",
        "# 이름, 타입, 범위, 설명은 describe_parameters에서 가져왔습니다.",
    ]
    if TODO in text:
        header += [
            "#",
            f"# 아래 {TODO} 항목을 모두 입력해야 사용할 수 있습니다. 특히 다음 사항을 확인하세요.",
            "#   layer: device로 지정하면 readback_via 설정이 필수입니다.",
            "#          노드 파라미터만 다시 읽으면 요청값이 그대로 반환되어",
            "#          장치가 값을 거부하거나 보정한 경우를 감지할 수 없습니다.",
            "#   apply: runtime / reconfigure / restart 중 하나를 선택합니다.",
            "#          드라이버가 add_on_set_parameters_callback을 구현했는지 확인하세요.",
        ]
    return "\n".join(header) + "\n\n" + text


def _param_block(
    param: ParamDTO,
    doc: ParamDoc | None = None,
    choice: ParamChoice | None = None,
) -> list[str]:
    type_name = _TYPE_NAME.get(param.type, str(param.type))
    facts = [f"타입 {type_name}"]
    if param.runtime_value is not None:
        facts.append(f"현재값 {param.runtime_value!r}")
    rng = param.integer_range or param.floating_point_range
    if rng is not None:
        facts.append(f"범위 {rng.from_value} ~ {rng.to_value}")
    if param.read_only:
        facts.append("드라이버에서 read_only로 선언")

    if doc is not None and doc.required:
        facts.append("드라이버 문서상 필수")

    lines = [f"  {param.name}:", f"    # {', '.join(facts)}"]

    lines.append("")  # 설명 필드는 아래에서 넣는다 (자리 표시)

    if param.read_only:
        # 드라이버가 못 바꾼다고 선언했으므로 등급만 정해 주면 된다
        lines.append("    layer: driver")
        lines.append("    apply: restart")
        lines.append("    tier: read_only")
        lines.append("")
        return lines

    # 설명은 수집 결과를 우선하고, 비어 있으면 드라이버 문서를 쓴다.
    # 주석이 아니라 필드로 넣어야 UI 가 읽을 수 있다.
    description = param.description or (doc.description if doc else "")
    if description:
        lines[-1] = "    description: " + yaml_scalar(description)
        if not param.description and doc is not None:
            lines.insert(
                len(lines) - 1, "    # 설명 출처: 드라이버의 parameter file 주석"
            )
    else:
        lines.pop()

    choice = choice or ParamChoice()
    enum_values = param.enum_values or (doc.enum if doc else None)

    if choice.label:
        lines.append(f"    label: {yaml_scalar(choice.label)}")
    else:
        # label 은 선택 항목이다 (ParamSchema.label 은 None 을 허용하고, 화면은
        # 없으면 파라미터 이름을 그대로 쓴다). TODO 로 두면 파라미터 수만큼
        # 가짜 숙제가 쌓여서 "다 채웠는데 TODO 41개"가 된다.
        lines.append('    # label: "표시 이름"   # 비우면 파라미터 이름을 사용합니다')

    if choice.layer:
        lines.append(f"    layer: {choice.layer}")
        if choice.layer == "device":
            # §4.4 가 요구하는 짝이다. 고르지 않았으면 비워 두지 않고 TODO 를
            # 남긴다 — 빈 값으로 넘어가면 스키마 로드가 조용히 깨진다.
            lines.append(_readback_line(choice))
    else:
        lines.append(f"    layer: driver        # {TODO}: device 계층은 readback_via 필수")

    if choice.apply:
        lines.append(f"    apply: {choice.apply}")
    else:
        lines.append(f"    apply: restart       # {TODO}: runtime / reconfigure / restart")

    if choice.tier:
        lines.append(f"    tier: {choice.tier}")
    else:
        lines.append(f"    tier: engineer       # {TODO}: operator / engineer / hidden")
    if enum_values:
        # 드라이버 문서에서 가져온 값이다. 펌웨어 버전에 따라 다를 수 있으므로
        # 장치에서 한 번 확인하는 편이 안전하다.
        lines.append("    # 허용 값 출처: 드라이버 파라미터 파일 주석")
        lines.append("    enum: [" + ", ".join(_quote(v) for v in enum_values) + "]")
    elif param.type == ParamType.STRING:
        lines.append("    # enum: []          # 허용 값이 정해져 있으면 입력하세요")
    if _looks_like_frame(param.name):
        # 선택 항목이라 TODO 로 세지 않는다. 전역 frame 규칙을 쓰는 프로젝트만
        # 주석을 풀면 된다.
        lines.append("    # global_ref: frames.<이름>   # 전역 frame 규칙을 사용하는 경우")
    lines.append("    lock_while_driving: true")
    lines.append("")
    return lines


def _readback_line(choice: ParamChoice) -> str:
    """device 계층 파라미터의 readback_via 한 줄 (§4.4).

    ServiceRef 는 매핑이다. 문자열로 쓰면 스키마 로드가 거부한다.
    """
    if not choice.readback_service:
        return f"    readback_via: {TODO}   # device 계층 필수 항목"
    parts = [f"service: {yaml_scalar(choice.readback_service)}"]
    if choice.readback_json_path:
        parts.append(f"json_path: {yaml_scalar(choice.readback_json_path)}")
    return "    readback_via: { " + ", ".join(parts) + " }"


def _looks_like_frame(name: str) -> bool:
    """TF 프레임 파라미터로 보이는 이름.

    명세 §12.1-6 은 *_frame 접미사를 규칙으로 두지만, ROS 표준인 frame_id 와
    *_frame_id 도 흔하다. 셋 다 전역 frame 규칙의 후보로 본다.
    """
    leaf = name.rsplit(".", 1)[-1]
    return leaf == "frame_id" or leaf.endswith(("_frame", "_frame_id"))


def count_todo(*drafts: str) -> int:
    """초안에 남은 TODO 자리 수.

    화면이 정규식으로 다시 세지 않게 서버가 알려준다. 초안 문자열을 만드는 쪽이
    세야 두 곳의 규칙이 갈라지지 않는다.
    """
    return sum(draft.count(TODO) for draft in drafts)


def editable_params(params: list[ParamDTO]) -> list[str]:
    """layer / apply / tier 를 사람이 정해야 하는 파라미터 이름.

    read_only 는 드라이버가 못 바꾼다고 선언했으므로 초안이 driver/restart/read_only
    로 확정해 둔다. 물어볼 필요가 없다 (_param_block 참고).
    """
    return [
        param.name
        for param in sorted(params, key=lambda p: p.name)
        if not (param.read_only or param.tier is Tier.READ_ONLY)
    ]


def build_steps(
    registered: bool, has_schema: bool, alive: bool, has_param_file: bool
) -> list[OnboardingStep]:
    """§12.2 온보딩 절차. Config App 이 판단할 수 있는 것만 done 을 채운다."""
    return [
        OnboardingStep(
            1,
            "ROS 2 드라이버 확보",
            "제조사 문서 → 제조사 GitHub → ROS Index 순으로 확인하세요. "
            "대상 ROS 배포판과 ARM64(Jetson) 빌드 지원 여부를 점검합니다.",
            done=None,
        ),
        OnboardingStep(
            2,
            "드라이버 작성 규칙 적용",
            "직접 구현한 드라이버는 드라이버 작성 규칙(9개 항목)을 따라야 합니다. "
            "특히 장치 설정값을 직접 조회할 수 있는 서비스를 제공해야 합니다.",
            done=None,
        ),
        OnboardingStep(
            3,
            "실제 장치로 파라미터 수집",
            "장치를 연결한 상태에서 파라미터를 수집합니다. 현재 화면의 파라미터 목록이 수집 결과입니다.",
            done=alive,
        ),
        OnboardingStep(
            4,
            "드라이버 미지원 설정 확인",
            "장치 매뉴얼과 비교해 드라이버로 변경할 수 없는 설정이 있으면 드라이버를 수정하세요. "
            "Config App에서 장치 API를 직접 호출하는 예외는 허용하지 않습니다.",
            done=None,
        ),
        OnboardingStep(
            5,
            "스키마 파일 작성",
            "아래 초안을 다운로드해 TODO 항목을 입력한 뒤 config/schemas/ 경로에 저장하세요.",
            done=has_schema,
        ),
        OnboardingStep(
            6,
            "파라미터 파일 및 services.yaml 등록, systemd unit 생성",
            "아래 초안을 사용해 등록하세요. unit에 포함된 모든 노드를 nodes 항목에 기재해야 합니다.",
            done=registered and has_param_file,
        ),
        OnboardingStep(
            7,
            "주요 토픽 및 기대 주기 등록",
            "config/rules/health.yaml과 services.yaml의 topics 항목을 입력하세요.",
            done=None,
        ),
        OnboardingStep(
            8,
            "실제 장치 테스트",
            "적용 방식별 변경, 반영 확인(장치 조회 경로 포함), 롤백 동작을 검증하세요.",
            done=None,
        ),
    ]


def _wrap(text: str, width: int) -> list[str]:
    """설명을 주석 폭에 맞게 접는다."""
    if not text:
        return []
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _quote(value: str) -> str:
    """enum 항목을 YAML 문자열로. 숫자처럼 보이면 반드시 따옴표가 필요하다."""
    return yaml_scalar(value) if not _PLAIN_SAFE.match(value) else f'"{value}"'
