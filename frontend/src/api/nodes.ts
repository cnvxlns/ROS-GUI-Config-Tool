/** 노드 목록과 사이드바가 함께 쓰는 묶음과 상태 판정 (명세 §8.1). */

import type { NodeDTO } from './types'

export interface NodeGroup {
  /** null 이면 services.yaml 에 등록되지 않은 노드 묶음이다 */
  subsystem: string | null
  unit: string | null
  nodes: NodeDTO[]
}

/**
 * 서브시스템별로 묶는다. 미등록은 맨 뒤에 온다.
 *
 * ROS 가 스스로 만든 노드는 뺀다. 이름에 PID 나 메모리 주소가 들어가 실행할 때마다
 * 바뀌므로 등록 대상이 아닌데, 목록의 대부분을 차지해서 진짜 드라이버를 가린다.
 */
export function groupNodes(nodes: NodeDTO[]): NodeGroup[] {
  const groups = new Map<string | null, NodeGroup>()
  for (const node of nodes) {
    if (node.internal) continue
    const key = node.registered ? node.subsystem : null
    const group = groups.get(key) ?? { subsystem: key, unit: key ? node.unit : null, nodes: [] }
    group.nodes.push(node)
    groups.set(key, group)
  }
  const all = [...groups.values()]
  return [
    ...all.filter((g) => g.subsystem !== null),
    ...all.filter((g) => g.subsystem === null),
  ]
}

export interface NodeState {
  /** 표식 모양. 색을 구분하지 못해도 읽을 수 있게 모양을 다르게 쓴다. */
  mark: 'on' | 'off' | 'warn'
  label: string
}

export function nodeState(node: NodeDTO): NodeState {
  if (!node.alive) return { mark: 'off', label: '오프라인' }
  if (node.drift_count > 0) {
    return { mark: 'warn', label: `저장값 불일치 ${node.drift_count}건` }
  }
  if (node.unreachable_reason) return { mark: 'warn', label: '파라미터 조회 불가' }
  if (node.launch_rule_violation) return { mark: 'warn', label: 'launch 규칙 위반' }
  if (!node.registered) return { mark: 'on', label: '실행 중 · 읽기 전용' }
  return { mark: 'on', label: '정상' }
}
