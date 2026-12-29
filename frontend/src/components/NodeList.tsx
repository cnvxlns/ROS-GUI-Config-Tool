/** 노드 목록 화면 (명세 §8.1). */

import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { useNodeParams, useNodes } from '../api/client'
import { groupNodes, nodeState } from '../api/nodes'
import { formatValue, type NodeDTO } from '../api/types'

export function NodeList() {
  const { data, isLoading, error } = useNodes()

  if (isLoading) return <p className="muted">노드 목록을 불러오는 중입니다…</p>
  if (error) return <p className="error">노드 목록을 불러오지 못했습니다: {String(error)}</p>
  if (!data) return null

  const internal = data.nodes.filter((node) => node.internal)
  const groups = groupNodes(data.nodes)
  const nodes = groups.flatMap((group) => group.nodes)
  const drifted = nodes.filter((node) => node.alive && node.drift_count > 0).length

  return (
    <>
      <h1>
        {nodes.length === 0
          ? '실행 중이거나 등록된 노드가 없습니다'
          : drifted > 0
            ? `노드 ${nodes.length}개 중 ${drifted}개가 저장값과 다릅니다`
            : `노드 ${nodes.length}개 · 모두 저장값과 일치합니다`}
      </h1>

      {data.schema_errors.length > 0 && (
        <section className="panel panel--error">
          <h2>스키마 {data.schema_errors.length}건을 불러오지 못했습니다</h2>
          <p className="muted">
            해당 드라이버는 원본 모드로 표시됩니다. 스키마 오류를 수정하기 전까지 적용
            방식과 등급 정보가 정확하지 않을 수 있습니다.
          </p>
          <ul>
            {data.schema_errors.map((err) => (
              <li key={err.file}>
                <code>{err.file}</code> — {err.error}
              </li>
            ))}
          </ul>
        </section>
      )}

      {nodes.length > 0 && (
        <div className="table-scroll">
          <table className="table table--nodes">
            <thead>
              <tr>
                <th scope="col">노드</th>
                <th scope="col">서브시스템 · unit</th>
                <th scope="col">상태</th>
                <th scope="col">파라미터</th>
              </tr>
            </thead>
            <tbody>
              {groups.flatMap((group) =>
                group.nodes.map((node) => (
                  <NodeRow key={node.name} node={node} siblings={group.nodes.length} />
                )),
              )}
            </tbody>
          </table>
        </div>
      )}

      {internal.length > 0 && <InternalNodes nodes={internal} />}
    </>
  )
}

/**
 * ROS 내부 노드 (§8.1).
 *
 * 감추지 않고 접어 둔다. 아예 안 보이면 드라이버가 안 떴는지 필터에 걸렸는지
 * 구분할 수 없고, 그 혼동이 디버깅에서 더 비싸다.
 */
function InternalNodes({ nodes }: { nodes: NodeDTO[] }) {
  const [open, setOpen] = useState(false)
  return (
    <section className="panel">
      <div className="panel__head">
        <h2>ROS 내부 노드 {nodes.length}개</h2>
        <button
          type="button"
          className="button button--small"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? '접기' : '펼치기'}
        </button>
      </div>
      <p className="small muted">
        tf2 리스너, launch 관리 노드, ros2 CLI 데몬 등 ROS가 자동 생성한 내부 노드입니다.
        실행할 때마다 이름이 바뀌어 등록할 수 없으며, 대부분 파라미터 서비스를 제공하지
        않습니다.
      </p>
      {open && (
        <ul className="internal-nodes">
          {nodes.map((node) => (
            <li key={node.name}>
              <span className={`mark mark--${node.alive ? 'on' : 'off'}`} />
              <NodeLink node={node} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function NodeLink({ node }: { node: NodeDTO }) {
  return (
    <Link
      to="/nodes/$node"
      params={{ node: node.name.replace(/^\//, '') }}
      className="node-link"
    >
      {node.name}
    </Link>
  )
}

function NodeRow({ node, siblings }: { node: NodeDTO; siblings: number }) {
  const state = nodeState(node)
  return (
    <tr
      className={`node-row${state.mark === 'warn' ? ' row--warn' : ''}`}
      data-alive={node.alive}
      data-registered={node.registered}
    >
      <th scope="row">
        <NodeLink node={node} />
      </th>
      <td>
        {node.registered ? (
          <>
            <div>{node.subsystem}</div>
            <div className="mono sub">{node.unit}</div>
            {siblings > 1 && (
              <div className="sub">재시작 시 노드 {siblings}개가 함께 중단됩니다</div>
            )}
          </>
        ) : (
          <span className="muted">미등록</span>
        )}
      </td>
      <td>
        <div className={`state state--${state.mark}`}>
          <span className={`mark mark--${state.mark}`} />
          {state.label}
        </div>
        <div className="state__detail">
          {!node.alive && <p>저장값만 조회할 수 있습니다.</p>}
          {node.alive && node.drift_count > 0 && <DriftDetail node={node} />}
          {node.alive && node.unreachable_reason && <p>{node.unreachable_reason}</p>}
          {node.launch_rule_violation && (
            <p>
              launch 파일의 인라인 parameters가 저장값을 덮어씁니다. 이 화면에서는 해결할
              수 없습니다.
            </p>
          )}
          {!node.registered && (
            <p>
              파라미터를 수정하려면{' '}
              <Link
                to="/nodes/$node"
                params={{ node: node.name.replace(/^\//, '') }}
                className="strong"
              >
                노드 등록
              </Link>
            </p>
          )}
        </div>
      </td>
      <td>
        <div>{node.param_count}개</div>
        <div className="sub">
          {node.display_mode === 'mapped' ? node.schema_driver : '스키마 없음'}
        </div>
      </td>
    </tr>
  )
}

/** 어떤 값이 다른지 목록에서 바로 읽게 한다. 다른 값이 있는 노드만 조회한다. */
function DriftDetail({ node }: { node: NodeDTO }) {
  const { data } = useNodeParams(node.name)
  const drifted = data?.params.filter((p) => p.drift && p.tier !== 'hidden') ?? []
  const first = drifted[0]
  if (!first) return null
  return (
    <p>
      <span className="mono">{first.name}</span> 저장값 {formatValue(first.saved_value)} /
      런타임 값 {formatValue(first.runtime_value)}
      {drifted.length > 1 && ` 외 ${drifted.length - 1}건`}
    </p>
  )
}
