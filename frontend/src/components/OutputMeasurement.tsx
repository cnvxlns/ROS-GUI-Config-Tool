import { useMeasure, useMeasurements } from '../api/client'

const labels = {
  ok: '● 정상', warning: '◆ 주의', mismatch: '◆ 불일치',
  empty: '○ 데이터 없음', unknown: '확인 필요', error: '측정 실패',
}

export function OutputMeasurement({ node, alive, compact = false }: {
  node: string; alive: boolean; compact?: boolean
}) {
  const { data, isError } = useMeasurements()
  const measure = useMeasure()
  if (isError) return <span className="warn">실측 기록 조회 실패</span>
  if (!data) return null
  const id = Object.keys(data.nodes).find(key => data.nodes[key] === node)
  if (!id) return null
  const result = data.last[node]
  const busy = measure.isPending || data.active.includes(node)
  const unit = id === 'usb_cam' ? 'FPS' : 'Hz'
  const delta = result?.expected && result.hz != null
    ? (result.hz / result.expected - 1) * 100 : null
  return (
    <section className={compact ? 'output-check' : 'output-check panel'}>
      <div className="output-check__row">
        {!compact && <strong>토픽 실측</strong>}
        {alive && <button className="button button--small"
          disabled={busy || data.active.length > 0}
          onClick={() => measure.mutate(id)}>{busy ? '측정 중…' : '실측'}</button>}
        {!alive && <span className="muted">미실행</span>}
        {!result && !busy && <span className="muted">측정 기록 없음</span>}
      </div>
      {measure.error && <span role="alert" className="error">{measure.error.message}</span>}
      {result && <>
        <small>마지막 측정 · {new Date(result.at).toLocaleString('ko-KR')}</small>
        <div className="output-check__row">
          <strong className={'check-' + result.status}>{labels[result.status]}</strong>
          {result.hz != null && <span>{result.hz.toFixed(2)} {unit}</span>}
          {result.expected != null && <span>기대 {Number(result.expected.toFixed(2))} {unit}</span>}
          {delta != null && <span>({delta > 0 ? '+' : ''}{delta.toFixed(1)}%)</span>}
        </div>
        <details open={!compact}>
          <summary>{result.topic} · {result.duration}초 / {result.count}건</summary>
          <div>{result.key} · 저장 {result.saved ?? '—'} / ROS {result.runtime ?? '—'}
            {result.device != null && <> / 장치 {result.device}</>}
            {result.motor != null && <> / 모터 {result.motor} RPM</>}
          </div>
          {result.dimensions && <div>수신 크기 {result.dimensions.join(' × ')}</div>}
          {!!result.differences.length && <div className="warn">불일치 항목 · {result.differences.join(', ')}</div>}
          {result.note && <div className="warn">{result.note}</div>}
          <small>주기 오차 5% 초과 시 주의, 10% 초과 시 불일치</small>
        </details>
      </>}
    </section>
  )
}
