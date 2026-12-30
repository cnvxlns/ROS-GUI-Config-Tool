/**
 * 변경 검토와 적용 (명세 §8.1, §8.2, §6.1).
 *
 * 편집은 즉시 적용되지 않는다. 변경이 여기에 쌓이고 한 번에 적용한다.
 */

import { useState } from 'react'
import {
  affectedUnits,
  globalChanges,
  useChangeSet,
  type PendingChange,
} from '../api/changeset'
import { useNodes, useSafety, useSubmitChangeSet } from '../api/client'
import { fileName, formatValue, type ChangeSetResult, type ExecutionPlan } from '../api/types'
import { ChangeSetResultView } from './ChangeSetResultView'

export function ChangeSetTray() {
  const changes = useChangeSet((s) => s.changes)
  const comment = useChangeSet((s) => s.comment)
  const liveStage = useChangeSet((s) => s.liveStage)
  const setComment = useChangeSet((s) => s.setComment)
  const removeChange = useChangeSet((s) => s.removeChange)
  const clear = useChangeSet((s) => s.clear)
  const { data: safety } = useSafety()
  const { data: snapshot } = useNodes()
  const submit = useSubmitChangeSet()
  const [result, setResult] = useState<ChangeSetResult | null>(null)
  // 검증이 돌려준 계획. 검증 뒤에 변경을 고치면 더는 맞지 않으므로 대상도 함께 둔다.
  const [checked, setChecked] = useState<{
    changes: PendingChange[]
    plan: ExecutionPlan
  } | null>(null)

  if (changes.length === 0 && result === null) return null

  const nodes = snapshot?.nodes ?? []
  // 재시작 영향 범위는 unit 단위다. 사용자가 직접 바꾼 노드만 보여주면 실제
  // 중단 범위를 과소평가하게 된다 (§6.1, §8.1).
  const plan = checked?.changes === changes ? checked.plan : null
  const importing = changes.some(c => c.resolution === 'import')
  const mixed = importing && changes.some(c => c.resolution !== 'import')
  const units = importing && !mixed ? [] : plan ? plan.restart_units : affectedUnits(changes, nodes)
  // 공유 파일 때문에 늘어난 unit 은 검증 전까지 상한이다 (affectedUnits 참고).
  const atMost = plan === null && units.length > affectedUnits(changes).length ? '최대 ' : ''
  const nodesOf = (unit: string) => nodes.filter((node) => node.unit === unit)
  const stopped = units.reduce((sum, unit) => sum + nodesOf(unit).length, 0)
  const globals = globalChanges(changes)
  const applyBlocked = safety ? !safety.apply_allowed : false
  const busy = submit.isPending

  const send = (dryRun: boolean) => {
    setResult(null)
    submit.mutate(
      {
        dry_run: dryRun,
        comment,
        changes: changes.map((c) => ({ node: c.node, param: c.param, value: c.value,
          ...(c.resolution && { drift_choice: { action: c.resolution, before: c.before, observed: c.observed } }),
        })),
      },
      {
        onSuccess: (data) => {
          setResult(data)
          if (data.status === 'dry_run' && data.plan) setChecked({ changes, plan: data.plan })
          // 적용이 끝났으면 보류 목록을 비운다. 거부와 검증만 수행한 경우는 남긴다.
          if (data.status === 'succeeded') clear()
        },
        onError: (error) =>
          setResult({
            id: 'local',
            status: 'rejected',
            stage: 'validate',
            issues: [],
            plan: null,
            results: [],
            commit: null,
            rollback_commit: null,
            message: `요청 실패: ${String(error.message)}`,
          }),
      },
    )
  }

  return (
    <section id="review" className="panel tray" aria-label="변경 검토">
      {changes.length === 0 ? (
        <div className="panel__head">
          <h2>적용 결과</h2>
          <button
            type="button"
            className="button button--small"
            onClick={() => setResult(null)}
          >
            닫기
          </button>
        </div>
      ) : (
        <>
          <div className="tray__title">
            <h2>변경 {changes.length}건 검토</h2>
            {units.length > 0 && (
              <span className="error strong">적용 시 센서 데이터가 일시 중단됩니다</span>
            )}
          </div>

          <div className="tray__columns">
            <div className="tray__column">
              <h3>변경 항목</h3>
              {!importing && changes.some(c => c.observed != null) && <p className="error">VLP-16 장치 설정 전체가 영구 저장됩니다. IP 변경 시 사용하지 않는 주소인지 확인하세요. 센서가 재부팅되며 연결이 끊기면 수동 복구가 필요할 수 있습니다.</p>}
              {changes.map((change) => (
                <div key={`${change.node}:${change.param}`} className="change">
                  <div>
                    <span className="mono">{change.param}</span>{' '}
                    <span className="mono sub">{change.node}</span>
                    <div className="mono change__values">
                      <span className="muted">{formatValue(change.before)}</span>
                      {' → '}
                      <strong>{formatValue(change.value)}</strong>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="link-button"
                    aria-label={`${change.param} 되돌리기`}
                    disabled={busy}
                    onClick={() => removeChange(change.node, change.param)}
                  >
                    되돌리기
                  </button>
                </div>
              ))}
              {globals.map((change) => (
                <div key={`${change.node}:${change.param}`} className="tray__global">
                  <span className="mark mark--warn" />
                  <span>
                    전역 설정 파라미터({change.param})입니다.{' '}
                    {change.file
                      ? `${fileName(change.file)} 파일을 공유하는 다른 unit에도 적용됩니다.`
                      : `${change.globalRef} 설정을 공유하는 다른 unit에도 적용됩니다.`}
                  </span>
                </div>
              ))}
            </div>

            <div className="tray__column">
              {units.length > 0 ? (
                <>
                  <h3>
                    재시작 대상 unit {atMost}
                    {units.length}개 · 중단 노드 {atMost}
                    {stopped}개
                  </h3>
                  {units.map((unit) => (
                    <div key={unit} className="mono">
                      <div className="tray__unit">{unit}</div>
                      {nodesOf(unit).map((node) => (
                        <div key={node.name} className="tray__node">
                          {node.name}
                        </div>
                      ))}
                    </div>
                  ))}
                  {atMost && (
                    <p className="small muted">
                      공유 파일을 사용하는 모든 unit을 포함한 수치입니다. 검증만 실행하면
                      실제 재시작 대상 unit만 추려집니다.
                    </p>
                  )}
                  <p className="small muted">
                    적용에 실패하면 이전 commit으로 자동 롤백하고 unit을 재시작합니다.
                  </p>
                </>
              ) : (
                <>
                  <h3>재시작 대상 unit 없음</h3>
                  <p className="small muted">노드 중단 없이 적용됩니다.</p>
                </>
              )}
            </div>
          </div>

          {mixed && <p className="error">가져오기와 장치 적용은 따로 진행하세요. 한쪽 변경을 되돌린 뒤 진행할 수 있습니다.</p>}
          {importing && !mixed && <p>ROS 실행값을 웹 설정에 저장합니다. 장치에 쓰거나 재시작하지 않습니다.</p>}
          <div className="tray__actions">
            <label className="tray__comment">
              <span>변경 사유</span>
              <input
                type="text"
                value={comment}
                placeholder="변경 사유 입력 (선택)"
                disabled={busy}
                onChange={(e) => setComment(e.target.value)}
              />
            </label>
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={() => {
                clear()
                setResult(null)
              }}
            >
              변경 취소
            </button>
            <button
              type="button"
              className="button button--strong"
              onClick={() => send(true)}
              disabled={busy || mixed}
            >
              검증만 실행
            </button>
            <button
              type="button"
              className={`button ${units.length > 0 ? 'button--danger' : 'button--solid'}`}
              onClick={() => send(false)}
              disabled={busy || applyBlocked || mixed}
              title={applyBlocked ? (safety?.reason ?? '적용이 잠겨 있습니다') : undefined}
            >
              {busy
                ? '처리 중…'
                : units.length > 0
                  ? `unit ${atMost}${units.length}개 재시작 후 적용`
                  : importing ? '웹에 저장' : '적용'}
            </button>
          </div>
          {applyBlocked && <p className="error small">{safety?.reason}</p>}
        </>
      )}

      <ChangeSetResultView result={result} liveStage={busy ? liveStage : null} />
    </section>
  )
}
