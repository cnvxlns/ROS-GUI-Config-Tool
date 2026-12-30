import { OutputMeasurement } from './OutputMeasurement'
import { Velodyne } from "./Velodyne"
/** 파라미터 편집 화면 (명세 §8.1, §8.2). */

import { useState } from 'react'
import { useChangeSet } from '../api/changeset'
import { useNodeParams, useSafety } from '../api/client'
import { nodeState } from '../api/nodes'
import { ParamType, isEditable, type Layer, type NodeDTO, type ParamDTO } from '../api/types'
import { OnboardingPanel } from './OnboardingPanel'
import { ParamField } from './ParamField'
import { RegistrationPanel } from './RegistrationPanel'

/**
 * 파라미터를 못 읽었을 때 (§5.3).
 *
 * 서버가 503 과 함께 사유를 준다. 그 사유를 그대로 보여주고 무엇을 확인해야
 * 하는지 덧붙인다 — 날 에러 문자열만 띄우면 노드가 사라진 것처럼 읽힌다.
 */
function UnreachableNode({ node, error }: { node: string; error: unknown }) {
  const message = error instanceof Error ? error.message : String(error)
  // "503 /x: 파라미터 서비스에 ..." 에서 상태 코드를 떼어 사유만 남긴다
  const reason = message.replace(/^\d{3}\s+/, '')
  const unavailable = message.startsWith('503')

  return (
    <>
      <h1 className="mono">{node}</h1>
      <section className="panel panel--warn">
        <p>{reason}</p>
        {unavailable && (
          <>
            <p className="muted">
              노드는 ROS 그래프에서 실행 중으로 표시되지만 파라미터 서비스가 응답하지
              않습니다.
            </p>
            <ul className="muted small">
              <li>
                tf2 리스너처럼 파라미터 서비스를 <strong>제공하지 않는</strong> 내부
                노드일 수 있습니다. 내부 노드는 노드 목록 하단에 접혀 표시됩니다.
              </li>
              <li>
                원격 장비에서 실행 중인 노드라면 네트워크 지연으로 제한 시간(3초) 내에
                응답하지 못했을 수 있습니다.
              </li>
              <li>
                직접 구현한 드라이버라면 <code>start_parameter_services=false</code> 옵션으로
                실행되었는지 확인하세요.
              </li>
            </ul>
          </>
        )}
      </section>
    </>
  )
}

type Filter = 'all' | 'drift' | 'changed'

export function ParamEditor({ node }: { node: string }) {
  const { data, isLoading, error } = useNodeParams(node)
  const { data: safety } = useSafety()
  const changes = useChangeSet((s) => s.changes)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('all')

  if (isLoading) return <p className="muted">파라미터를 불러오는 중입니다…</p>
  if (error) return <UnreachableNode node={node} error={error} />
  if (!data) return null

  // 주행 중이거나 권한이 없으면 적용 버튼을 비활성화하고 사유를 표시한다 (§8.2).
  // 등록되지 않은 노드는 저장할 parameter file 이 없어 애초에 편집할 수 없다.
  const lockReason = !data.node.registered
    ? 'services.yaml에 등록되지 않아 변경 사항을 저장할 파일이 없습니다.'
    : safety && !safety.apply_allowed
      ? safety.reason
      : null

  // hidden 등급은 UI 에 노출하지 않는다 (§4.3).
  // 꺼진 노드는 비교할 런타임값이 없다. 다른 것이 아니라 알 수 없는 것이다 (§5.1).
  const visible = data.params
    .filter((p) => p.tier !== 'hidden')
    .map((p) => (data.node.alive ? p : { ...p, drift: false }))
  const changed = new Set(
    changes.filter((c) => c.node === data.node.name).map((c) => c.param),
  )
  const needle = query.trim().toLowerCase()
  const shows = (param: ParamDTO) =>
    (filter === 'all' || (filter === 'drift' ? param.drift : changed.has(param.name))) &&
    (param.name.toLowerCase().includes(needle) ||
      (param.label ?? '').toLowerCase().includes(needle))

  const sections = groupParams(visible)
    .map((section) => ({ ...section, shown: section.params.filter(shows) }))
    .filter((section) => section.shown.length > 0)

  const filters: { key: Filter; label: string; count: number }[] = [
    { key: 'all', label: '전체', count: visible.length },
    { key: 'drift', label: '불일치', count: visible.filter((p) => p.drift).length },
    { key: 'changed', label: '수정됨', count: changed.size },
  ]

  return (
    <>
      <NodeHeader node={data.node} params={visible} lockReason={lockReason} />
      <OutputMeasurement node={data.node.name} alive={data.node.alive} />
      {data.velodyne && <Velodyne device={data.velodyne} locked={!!lockReason || !safety?.apply_allowed} />}

      {!data.node.internal && <RegistrationPanel node={data.node} />}

      <div className="filters">
        <input
          type="search"
          aria-label="파라미터 검색"
          placeholder="파라미터 이름 또는 라벨 검색"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {filters.map(({ key, label, count }) => (
          <button
            key={key}
            type="button"
            className={`button${filter === key ? ' button--solid' : ''}`}
            aria-pressed={filter === key}
            onClick={() => setFilter(key)}
          >
            {label} {count}
          </button>
        ))}
      </div>

      {sections.length === 0 && <p className="muted">조건에 맞는 파라미터가 없습니다.</p>}

      {sections.map(({ title, note, params, shown }) => (
        <section key={title} className="param-section">
          <div className="section-head">
            <h2>{title}</h2>
            <span className="small muted">
              {note && `${note} · `}
              {shown.length === params.length
                ? `${params.length}개`
                : `${params.length}개 중 ${shown.length}개 표시`}
            </span>
          </div>
          <div className="table-scroll">
            <table className="table table--params">
              <thead>
                <tr>
                  <th scope="col">파라미터</th>
                  <th scope="col">저장값 (YAML)</th>
                  <th scope="col">런타임 값</th>
                  <th scope="col">적용 방식</th>
                  <th scope="col">등급</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((param) => (
                  <ParamField
                    key={param.name}
                    node={data.node}
                    param={param}
                    lockReason={lockReason}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}

      {/* 등록과 편집에는 필요 없는 선택 사항이라 맨 아래에 접어 둔다 */}
      <OnboardingPanel node={data.node} />
    </>
  )
}

function NodeHeader({
  node,
  params,
  lockReason,
}: {
  node: NodeDTO
  params: ParamDTO[]
  lockReason: string | null
}) {
  const state = nodeState(node)
  const editable = params.filter((p) => isEditable(p) && p.type !== ParamType.NOT_SET)
  const restarts = editable.filter((p) => p.apply === 'restart').length

  return (
    <div className="page-head">
      <div className="page-head__title">
        <h1 className="mono">{node.name}</h1>
        <div className={`state state--${state.mark}`}>
          <span className={`mark mark--${state.mark}`} />
          {state.mark === 'warn' && '주의 · '}
          {state.label}
        </div>
      </div>
      {!node.alive && <p>노드가 실행 중이 아니므로 저장값만 조회할 수 있습니다.</p>}
      {node.unit && restarts > 0 && (
        <p>
          {restarts === editable.length
            ? '이 노드의 파라미터는 실행 중에 변경할 수 없으며, 적용 시 '
            : `파라미터 ${restarts}개는 실행 중에 변경할 수 없으며, 적용 시 `}
          <span className="mono">{node.unit}</span> unit이 재시작됩니다.
        </p>
      )}
      {node.param_files.length > 0 && (
        <p>
          파라미터 파일: <span className="mono">{node.param_files.join(' → ')}</span>
          {node.param_files.length > 1 && ' (동일한 파라미터는 뒤의 파일이 우선 적용됩니다)'}
        </p>
      )}
      {node.registered && node.display_mode === 'raw' && (
        <p className="warn">
          매칭된 스키마가 없어 원본 모드로 표시합니다. 모든 파라미터의 적용 방식은 재시작으로
          간주됩니다.
        </p>
      )}
      {lockReason && (
        <p className="error">
          <strong>편집 잠김</strong> — {lockReason} 현재 모든 항목이 읽기 전용입니다.
        </p>
      )}
    </div>
  )
}

interface ParamSection {
  title: string
  note: string | null
  params: ParamDTO[]
}

const LAYER_SECTIONS: { layer: Layer; title: string; note: string }[] = [
  { layer: 'device', title: '장치 설정', note: '센서 펌웨어에 기록됩니다' },
  { layer: 'driver', title: '드라이버 설정', note: 'ROS 노드에만 적용됩니다' },
  { layer: 'global', title: '전역 설정', note: '여러 unit이 공유합니다' },
  { layer: 'host', title: '호스트 설정', note: '호스트 PC에 적용됩니다' },
]

/**
 * 계층별로 묶는다 (§4.1). 계층을 모르는 파라미터는 점 표기 이름의 첫 조각으로
 * 묶는다. device.* 가 한 그룹이 된다.
 */
function groupParams(params: ParamDTO[]): ParamSection[] {
  const sections: ParamSection[] = LAYER_SECTIONS.map(({ layer, title, note }) => ({
    title,
    note,
    params: params.filter((p) => p.layer === layer),
  })).filter((section) => section.params.length > 0)

  const mapped = sections.length > 0
  const rest = new Map<string, ParamDTO[]>()
  for (const param of params) {
    if (param.layer !== null) continue
    const dot = param.name.indexOf('.')
    const key = dot > 0 ? param.name.slice(0, dot) : mapped ? '기타 파라미터' : '일반'
    rest.set(key, [...(rest.get(key) ?? []), param])
  }
  for (const [title, list] of rest) {
    sections.push({ title, note: mapped ? '스키마 미정의' : null, params: list })
  }
  return sections
}
