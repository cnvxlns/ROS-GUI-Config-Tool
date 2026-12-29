/** 적용 진행과 결과 (명세 §8.1 적용 진행). */

import {
  STAGE_LABEL,
  STATUS_LABEL,
  formatValue,
  type ChangeSetResult,
} from '../api/types'

const STAGES = ['validate', 'plan', 'save', 'apply', 'verify'] as const

export function ChangeSetResultView({
  result,
  liveStage,
}: {
  result: ChangeSetResult | null
  liveStage: string | null
}) {
  if (!result && !liveStage) return null

  const status = result?.status
  const tone =
    !status || status === 'running' || status === 'succeeded' || status === 'dry_run'
      ? 'result'
      : status === 'rollback_failed'
        ? 'result result--error'
        : 'result result--warn'

  const currentStage = result?.stage ?? liveStage ?? 'validate'
  // 끝난 change set 의 stage 는 'done' 이라 목록에 없다. 전부 지난 것으로 표시한다.
  const reached =
    status === 'succeeded'
      ? STAGES.length
      : status === 'dry_run'
        ? STAGES.indexOf('save') // 검증과 계획까지만 했다
        : STAGES.indexOf(currentStage as (typeof STAGES)[number])

  return (
    <div className={tone} role="status">
      <h3>
        {status ? STATUS_LABEL[status] : `진행 중 — ${STAGE_LABEL[currentStage] ?? currentStage}`}
      </h3>

      <ol className="stages">
        {STAGES.map((stage, index) => (
          <li
            key={stage}
            className={
              reached < 0
                ? ''
                : index < reached
                  ? 'stage stage--done'
                  : index === reached && status !== 'dry_run'
                    ? 'stage stage--current'
                    : 'stage'
            }
          >
            {STAGE_LABEL[stage]}
          </li>
        ))}
      </ol>

      {result?.message && <p>{result.message}</p>}

      {result && result.issues.length > 0 && (
        <>
          <h4>검증 실패 {result.issues.length}건</h4>
          <ul className="small">
            {result.issues.map((issue, index) => (
              <li key={index}>
                <code>{issue.param ?? issue.node}</code> — {issue.message}
                <span className="muted"> ({issue.code})</span>
              </li>
            ))}
          </ul>
        </>
      )}

      {result && result.results.length > 0 && (
        <>
          <h4>반영 확인</h4>
          <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>대상</th>
                <th>요청값</th>
                <th>실제값</th>
                <th>조회 출처</th>
                <th>결과</th>
              </tr>
            </thead>
            <tbody>
              {result.results.map((entry, index) => (
                <tr key={index}>
                  <td>
                    <div className="mono">{entry.param}</div>
                    <div className="mono sub">{entry.node}</div>
                  </td>
                  <td className="mono">{formatValue(entry.requested)}</td>
                  <td className="mono">{formatValue(entry.actual)}</td>
                  <td className="small muted">{entry.readback_source ?? '—'}</td>
                  <td>
                    {entry.success ? (
                      <span className="strong">통과</span>
                    ) : (
                      <span className="error strong">
                        실패
                      </span>
                    )}
                    {entry.reason && <p className="small error">{entry.reason}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </>
      )}

      {result?.commit && (
        <p className="small muted">
          commit <code>{result.commit.slice(0, 10)}</code>
          {result.rollback_commit && (
            <>
              {' → revert '}
              <code>{result.rollback_commit.slice(0, 10)}</code>
            </>
          )}
        </p>
      )}
    </div>
  )
}
