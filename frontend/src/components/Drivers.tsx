import { OutputMeasurement } from './OutputMeasurement'
import { useState } from 'react'
import { useChangeSet } from '../api/changeset'
import { postJson } from '../api/client'
import { Link } from '@tanstack/react-router'
import { useDrivers, useSafety, useDriverControl, useWorkspace } from '../api/client'

export function WorkspaceBadge() {
  const { data, isError } = useWorkspace()
  const pending = useChangeSet(s => s.changes.length)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  async function switchTo(target: string, path: string) {
    if (!data || !window.confirm(path + '로 전환할까요? 모든 관리 드라이버가 중지됩니다. 전환 후 드라이버 탭에서 필요한 센서만 실행하세요.')) return
    setBusy(true)
    setStatus('워크스페이스 전환 중…')
    try {
      await postJson('/workspace/switch', { target, current: data.root })
      for (let i = 0; i < 230; i++) {
        await new Promise(resolve => setTimeout(resolve, 1000))
        try {
          const response = await fetch('/api/v1/workspace', { cache: 'no-store', signal: AbortSignal.timeout(2000) })
          if (!response.ok) continue
          const next = await response.json()
          if (next.instance === data.instance) continue
          if (next.switch_failed) {
            setStatus('전환 실패 · 이전 프로필로 돌아왔습니다. 드라이버 상태와 웹 서비스 로그를 확인하세요.')
            return
          }
          if (next.path === path) {
            window.location.replace('/drivers')
            return
          }
        } catch { /* web process is restarting */ }
      }
      setStatus('전환되지 않았습니다. 현재 프로필과 웹 서비스 로그를 확인하세요.')
    } catch (error) {
      setStatus(String(error))
    } finally { setBusy(false) }
  }
  if (!data) return <span>{isError ? '워크스페이스 조회 실패' : '워크스페이스 확인 중'}</span>
  return (
    <details className="workspace">
      <summary>{data.name || '워크스페이스 미지정'} · Domain {data.domain}</summary>
      <div>
        워크스페이스 <code>{data.path || '미지정'}</code>
        설정 경로 <code>{data.root || '기본 경로'}</code>
        {Object.entries(data.choices ?? {}).map(([key,path]) =>
          <button key={key} type="button" className="button workspace-option"
            disabled={busy || pending > 0 || (data.path === path && !data.lock)}
            onClick={() => switchTo(key,path)}>
            <strong>{key.toUpperCase()} {path === data.path ? '· 현재' : '전환'}</strong>
            <code>{path}</code>
          </button>)}
        {pending > 0 && <p>변경 사항을 적용하거나 취소한 후 전환하세요.</p>}
        <span role="status">{status}</span>
      </div>
    </details>
  )
}

export function Drivers() {
  const { data, error } = useDrivers()
  const control = useDriverControl()
  const [selected, setSelected] = useState({ start: [] as string[], stop: [] as string[] })
  const { data: safety } = useSafety()
  if (error) return <p role="alert">{error.message}</p>
  if (!data) return <p>설치된 드라이버를 확인하고 있습니다…</p>
  const locked = control.isPending || !safety?.apply_allowed || !!safety.busy_changeset
  function run(ids: string[], stop = false) {
    const action = stop ? 'stop' : 'start'
    control.mutate({ ids, stop }, {
      onSettled: () => setSelected(prev => ({
        ...prev, [action]: prev[action].filter(id => !ids.includes(id)),
      })),
    })
  }
  return (
    <>
      <h1>센서 드라이버</h1>
      <p className="muted">현재 ROS 환경에서 지원하는 드라이버를 조회합니다. 설치 여부와 ROS 노드 상태는 센서의 물리적 연결을 보장하지 않습니다.</p>
      <div className="driver-actions">
        {(['start', 'stop'] as const).map(action => {
          const stop = action === 'stop'
          const available = data.filter(d => stop ? d.managed : !d.managed && !d.reason).map(d => d.id)
          const ids = available.filter(id => selected[action].includes(id))
          const all = ids.length > 0 && ids.length === available.length
          const label = stop ? '중지' : '실행'
          return <div className="driver-actions__group" key={action}>
            <label><input type="checkbox" checked={all}
              ref={input => { if (input) input.indeterminate = ids.length > 0 && !all }}
              disabled={locked || !available.length}
              onChange={e => setSelected({ ...selected, [action]: e.target.checked ? available : [] })} />
              {stop ? '실행 중 전체 선택' : '실행 가능 전체 선택'}</label>
            <button className={stop ? 'button' : 'button button--solid'}
              disabled={locked || !ids.length} onClick={() => run(ids, stop)}>
              {control.isPending && control.variables.stop === stop
                ? `${control.variables.ids.length}개 ${label} 중…` : `선택 ${label} (${ids.length})`}
            </button>
          </div>
        })}
      </div>
      {control.error && <p role="alert" className="error">{control.error.message} 장치 연결과 서비스 로그를 확인하세요.</p>}
      <div className="table-scroll">
        <table className="table table--drivers">
          <thead><tr><th>선택</th><th>드라이버</th><th>설치</th><th>ROS 노드</th><th>토픽 실측</th><th>실행 제어</th></tr></thead>
          <tbody>
            {data.map(d => {
              const action = d.managed ? 'stop' : 'start'
              const changing = control.isPending && control.variables.ids.includes(d.id)

              return (
                <tr key={d.id}>
                  <td><input type="checkbox" aria-label={d.label + ' 선택'}
                    disabled={locked || (!d.managed && !!d.reason)}
                    checked={selected[action].includes(d.id) || changing}
                    onChange={e => {
                      const checked = e.target.checked
                      setSelected(prev => ({ ...prev, [action]: checked
                        ? [...prev[action], d.id] : prev[action].filter(id => id !== d.id) }))
                    }} /></td>
                  <td>
                    <details>
                      <summary>{d.label}</summary>
                      <code>{d.id} / {d.binary}</code>
                      <code>{d.executable || '실행 파일 미발견'}</code>
                      <code>{d.node}</code>
                      <code>{d.unit || '서비스 미등록'} · {d.state}</code>
                      {d.unit && <code>journalctl --user -u {d.unit} -n 30</code>}
                    </details>
                  </td>
                  <td>{d.executable ? '설치됨' : '설치 미확인'}</td>
                  <td>{d.ready
                    ? <Link to="/nodes/$node" params={{ node: d.node.slice(1) }}>● 실행 중</Link>
                    : d.alive ? '준비 중' : '○ 미감지'}</td>
                  <td>
                    <OutputMeasurement node={d.node} alive={d.alive} compact />
                  </td>
                  <td>
                    {changing ? <span role="status">{control.variables?.stop ? '중지 중…' : '시작 중…'}</span>
                      : (!d.managed && d.reason) || (
                        <>
                          <button className="button button--small button--solid"
                            disabled={locked}
                            title={safety?.reason || undefined}
                            onClick={() => run([d.id], d.managed)}>
                            {d.managed ? '중지' : '실행'}
                          </button>
                          {d.group.length > 0 && <small> {d.group.join(', ')}도 잠시 재시작됩니다.</small>}
                        </>
                      )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}
