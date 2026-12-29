/** 서브시스템별 노드 탐색. 노드 목록과 파라미터 편집 화면에 함께 보인다. */

import { Link } from '@tanstack/react-router'
import { useNodes } from '../api/client'
import { groupNodes, nodeState } from '../api/nodes'

export function Sidebar() {
  const { data } = useNodes()

  return (
    <aside className="sidebar" aria-label="노드 탐색">
      <Link to="/" className="sidebar__all" activeOptions={{ exact: true }}>
        전체 노드
      </Link>
      {groupNodes(data?.nodes ?? []).map((group) => (
        <div
          key={group.subsystem ?? ''}
          className={`sidebar__group${group.subsystem === null ? ' sidebar__group--unregistered' : ''}`}
        >
          <div className="sidebar__name">{group.subsystem ?? '미등록'}</div>
          {group.unit && <div className="sidebar__unit">{group.unit}</div>}
          {group.nodes.map((node) => {
            const state = nodeState(node)
            return (
              <Link
                key={node.name}
                to="/nodes/$node"
                params={{ node: node.name.replace(/^\//, '') }}
                className={`sidebar__node${node.alive ? '' : ' sidebar__node--off'}`}
                title={`${node.name} · ${state.label}`}
              >
                <span className={`mark mark--${state.mark}`} role="img" aria-label={state.label} />
                <span className="sidebar__label">{node.name}</span>
              </Link>
            )
          })}
        </div>
      ))}
    </aside>
  )
}
