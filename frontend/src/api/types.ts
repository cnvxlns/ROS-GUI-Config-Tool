/**
 * 백엔드 DTO 미러 (명세 §7.3, av_config/models.py).
 *
 * ROS 2 파라미터 타입은 아래 9종으로 닫혀 있다. 그래서 JSON Schema 폼 생성기 대신
 * 타입별 렌더러를 직접 둔다 (§8.3).
 */

export const ParamType = {
  NOT_SET: 0,
  BOOL: 1,
  INTEGER: 2,
  DOUBLE: 3,
  STRING: 4,
  BYTE_ARRAY: 5,
  BOOL_ARRAY: 6,
  INTEGER_ARRAY: 7,
  DOUBLE_ARRAY: 8,
  STRING_ARRAY: 9,
} as const

export type ParamTypeValue = (typeof ParamType)[keyof typeof ParamType]

export type Layer = 'device' | 'driver' | 'global' | 'host'
export type ApplyMethod = 'runtime' | 'reconfigure' | 'restart'
export type Tier = 'operator' | 'engineer' | 'hidden' | 'read_only'

export interface ValueRange {
  from_value: number
  to_value: number
  step: number
}

/** 파라미터 값으로 올 수 있는 모든 형태. */
export type ParamValue =
  | boolean
  | number
  | string
  | boolean[]
  | number[]
  | string[]
  | null

export interface ParamDTO {
  device_value?: ParamValue
  device_error?: string | null
  motor_rpm?: number | null
  name: string
  type: ParamTypeValue

  description: string
  additional_constraints: string
  read_only: boolean
  dynamic_typing: boolean
  integer_range: ValueRange | null
  floating_point_range: ValueRange | null

  runtime_value: ParamValue
  saved_value: ParamValue
  saved_source: string | null
  drift: boolean

  has_schema: boolean
  label: string | null
  layer: Layer | null
  apply: ApplyMethod
  tier: Tier
  enum_values: string[] | null
  global_ref: string | null
  lock_while_driving: boolean
}

export interface NodeDTO {
  name: string
  alive: boolean
  /** services.yaml 에 등록됐는지. 미등록이면 변경을 저장할 곳이 없어 읽기 전용이다. */
  registered: boolean
  /** ROS 가 스스로 만든 내부 노드. 이름이 매번 바뀌어 등록할 수 없다 (§8.1). */
  internal: boolean
  subsystem: string | null
  unit: string | null
  param_files: string[]

  display_mode: 'mapped' | 'raw'
  schema_driver: string | null

  param_count: number
  drift_count: number
  downstream: string[]

  unreachable_reason: string | null
  launch_rule_violation: boolean
}

export interface NodeParamsDTO {
  velodyne?: { returns: string; laser: string; start: number; end: number; motor: number; rpm: number; port: number; device_ip: string } | null
  node: NodeDTO
  params: ParamDTO[]
}

export interface SchemaLoadError {
  file: string
  error: string
}

export interface DiscoverySnapshotDTO {
  collected_at: number
  nodes: NodeDTO[]
  schema_errors: SchemaLoadError[]
}

// --------------------------------------------------------------------------
// 온보딩 (§12.2)
// --------------------------------------------------------------------------

export interface OnboardingStepDTO {
  number: number
  title: string
  detail: string
  /** null 이면 Config App 이 판단할 수 없는 단계다 */
  done: boolean | null
}

/**
 * 드롭다운에 쓸 선택지 (§4.1 / §4.2 / §4.3).
 *
 * 타입(Layer, ApplyMethod, Tier)은 위에서 이미 정의했다. 여기서는 **열거할 수 있는
 * 값**만 따로 둔다. read_only 는 뺐다 — 드라이버가 선언하는 것이지 사람이 고르는
 * 등급이 아니다 (onboarding.py 의 editable_params 참고).
 */
export const LAYERS: readonly Layer[] = ['device', 'driver', 'global', 'host']
export const APPLY_METHODS: readonly ApplyMethod[] = [
  'runtime',
  'reconfigure',
  'restart',
]
export const TIERS: readonly Tier[] = ['operator', 'engineer', 'hidden']

/** 파라미터 하나에 대해 사람이 정한 값. 비우면 초안에 TODO 가 남는다. */
export interface ParamChoice {
  label?: string | null
  layer?: Layer | null
  apply?: ApplyMethod | null
  tier?: Tier | null
  readback_service?: string | null
  readback_json_path?: string | null
}

/** 초안의 TODO 자리에 넣을 값 (§12.2). */
export interface OnboardingChoices {
  launch?: string | null
  driver?: string | null
  /** null = 아직 안 봤다, {} = 확인했고 감시할 토픽이 없다 */
  topic_hz?: Record<string, number> | null
  /** null = 아직 안 봤다, [] = 확인했고 없다 */
  required_services?: string[] | null
  layer?: Layer | null
  apply?: ApplyMethod | null
  tier?: Tier | null
  readback_service?: string | null
  params?: Record<string, ParamChoice>
}

export interface OnboardingDTO {
  node: string
  registered: boolean
  has_schema: boolean
  alive: boolean

  subsystem: string
  unit: string
  param_file: string
  schema_file: string

  services_snippet: string
  param_file_draft: string
  schema_draft: string

  /** 화면이 무엇을 물어봐야 하는지. 초안을 파싱하지 않게 서버가 준다. */
  topics: string[]
  editable_params: string[]
  /** 초안에 남은 TODO 자리 수. 0 이면 그대로 쓸 수 있다. */
  todo_count: number

  steps: OnboardingStepDTO[]
  notes: string[]
}

/** 노드를 띄운 것으로 서버가 확인한 systemd 서비스 */
export interface UnitCandidateDTO {
  unit: string
  scope: 'system' | 'user'
  exact: boolean
  pid: number
  also_restarts: string[]
  blocked_reason: string | null
  warning: string | null
}

export interface RegistrationDTO {
  node: string
  registered: boolean
  subsystem: string
  param_file: string
  param_count: number
  topics: string[]
  units: UnitCandidateDTO[]
  driver_param_files: string[]
  /** null 이면 프로세스를 찾지 못해 모른다 */
  reads_param_file: boolean | null
  check_param_link: boolean
  can_register: boolean
  blockers: string[]
}

export interface RegistrationRequest {
  unit: string
  confirm_restart: boolean
  topics: string[]
}

export interface SafetyStateDTO {
  busy_changeset?: string | null
  mode: 'open' | 'enforce'
  apply_allowed: boolean
  reason: string
  vehicle_state_topic: string | null
}

// --------------------------------------------------------------------------
// change set (§6.1, §7.3)
// --------------------------------------------------------------------------

export type ChangeSetStatus =
  | 'rejected'
  | 'dry_run'
  | 'running'
  | 'succeeded'
  | 'rolled_back'
  | 'rollback_failed'

export type IssueCode =
  | 'unknown_node'
  | 'unknown_param'
  | 'read_only'
  | 'type_mismatch'
  | 'out_of_range'
  | 'not_in_enum'
  | 'forbidden_tier'
  | 'locked_while_driving'
  | 'safety_unknown'
  | 'check_failed'
  | 'file_changed'
  | 'no_param_file'

export interface ValidationIssue {
  node: string
  param: string | null
  code: IssueCode
  message: string
}

export type StepKind = 'set_parameters' | 'reconfigure' | 'restart_units'

export interface PlanStep {
  kind: StepKind
  node: string | null
  units: string[]
  params: string[]
  note: string | null
}

export interface ExecutionPlan {
  steps: PlanStep[]
  restart_units: string[]
  impacted_nodes: string[]
  global_params: string[]
  touches_global_file: boolean
  files_to_write: string[]
}

export interface ParamResult {
  node: string
  param: string
  requested: ParamValue
  actual: ParamValue
  success: boolean
  reason: string | null
  readback_source: string | null
}

export interface ChangeSetResult {
  id: string
  status: ChangeSetStatus
  stage: string
  issues: ValidationIssue[]
  plan: ExecutionPlan | null
  results: ParamResult[]
  commit: string | null
  rollback_commit: string | null
  message: string | null
}

export interface HistoryCommit {
  sha: string
  author: string
  when: string
  subject: string
}

export interface HistoryDTO {
  clean: boolean
  dirty_files: string[]
  commits: HistoryCommit[]
}

export const STATUS_LABEL: Record<ChangeSetStatus, string> = {
  rejected: '적용 거부 — 변경 사항이 적용되지 않았습니다',
  dry_run: '검증 통과 (미적용)',
  running: '진행 중',
  succeeded: '적용 완료',
  rolled_back: '롤백 완료 — 이전 상태로 복원되었습니다',
  rollback_failed: '롤백 실패 — 수동 조치 필요',
}

export const STAGE_ORDER = ['validate', 'plan', 'save', 'apply', 'verify', 'done'] as const

export const STAGE_LABEL: Record<string, string> = {
  validate: '검증',
  plan: '계획',
  save: '저장',
  apply: '적용',
  verify: '반영 확인',
  verify_dataflow: '데이터 흐름 확인',
  rollback: '롤백',
  rolled_back: '롤백 완료',
  rejected: '거부',
  dry_run: '사전 검증',
  done: '완료',
}

/** WebSocket 메시지. type 디스크리미네이터로 분기한다 (§7.3). */
export type StreamMessage =
  | {
      type: 'node_state'
      node: string
      alive: boolean
      unit: string | null
      drift_count: number
      unreachable_reason: string | null
    }
  | {
      type: 'changeset_progress'
      id: string
      stage: string
      detail: unknown
    }
  | {
      type: 'health_result'
      rule: string
      status: string
      detail: unknown
    }

// --------------------------------------------------------------------------
// 표시용 헬퍼
// --------------------------------------------------------------------------

export const TYPE_LABEL: Record<number, string> = {
  [ParamType.NOT_SET]: '미설정',
  [ParamType.BOOL]: 'bool',
  [ParamType.INTEGER]: 'int',
  [ParamType.DOUBLE]: 'double',
  [ParamType.STRING]: 'string',
  [ParamType.BYTE_ARRAY]: 'byte[]',
  [ParamType.BOOL_ARRAY]: 'bool[]',
  [ParamType.INTEGER_ARRAY]: 'int[]',
  [ParamType.DOUBLE_ARRAY]: 'double[]',
  [ParamType.STRING_ARRAY]: 'string[]',
}

export const APPLY_LABEL: Record<ApplyMethod, string> = {
  runtime: '즉시 반영',
  reconfigure: '장치 재설정',
  restart: '재시작',
}

export function formatValue(value: ParamValue): string {
  if (value === null || value === undefined) return '—'
  if (Array.isArray(value)) return value.length === 0 ? '[]' : `[${value.join(', ')}]`
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  return String(value)
}

/** 편집 가능 여부. read_only 와 hidden 등급은 손댈 수 없다 (§4.3). */
export function isEditable(param: ParamDTO): boolean {
  return !param.read_only && param.tier !== 'read_only' && param.tier !== 'hidden'
}

/** 경로에서 파일 이름만 남긴다. 표 안에서는 디렉터리까지 읽을 이유가 없다. */
export function fileName(path: string): string {
  return path.split('/').pop() ?? path
}
