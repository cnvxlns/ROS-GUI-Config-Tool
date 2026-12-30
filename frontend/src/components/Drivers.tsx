import { Link } from '@tanstack/react-router'
import { useDrivers, useSafety, useStartDriver, useWorkspace } from '../api/client'

export function WorkspaceBadge() {
  const { data, isError } = useWorkspace()
  if (!data) return <span>{isError ? '워크스페이스 조회 실패' : '워크스페이스 확인 중'}</span>
  return (
    <details className="workspace">
      <summary>{data.name || '워크스페이스 미지정'} · Domain {data.domain}</summary>
      <div>
        워크스페이스 <code>{data.path || '미지정'}</code>
        설정 경로 <code>{data.root || '기본 경로'}</code>
      </div>
    </details>
  )
}

export function Drivers() {
  const { data, error } = useDrivers()
  const start = useStartDriver()
  const { data: safety } = useSafety()
  if (error) return <p role="alert">{error.message}</p>
  if (!data) return <p>설치된 드라이버를 확인하고 있습니다…</p>
  const pending = start.isPending && data.find(d => d.id === start.variables)
  return (
    <>
      <h1>센서 드라이버</h1>
      <p className="muted">현재 ROS 환경에서 지원하는 드라이버를 조회합니다. 설치 여부와 ROS 노드 상태는 센서의 물리적 연결을 보장하지 않습니다.</p>
      {start.error && <p role="alert" className="error">{start.error.message} 장치 연결과 서비스 로그를 확인하세요.</p>}
      <div className="table-scroll">
        <table className="table table--drivers">
          <thead><tr><th>드라이버</th><th>설치</th><th>ROS 노드</th><th>실행 제어</th></tr></thead>
          <tbody>
            {data.map(d => {
              const starting = pending && pending.unit === d.unit
              const grouped = d.group.length > 1
              return (
                <tr key={d.id}>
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
                    {starting ? <span role="status">{d.state === 'active' || d.alive ? 'ROS 노드 확인 중…' : '시작 중…'}</span>
                      : d.state === 'active' ? (d.ready ? '서비스 실행 중' : '서비스 실행 중 · 노드 확인 필요')
                      : d.reason || (
                        <button className="button button--small button--solid"
                          disabled={start.isPending || !safety?.apply_allowed}
                          title={safety?.reason || undefined}
                          onClick={() => start.mutate(d.id)}>
                          {grouped ? d.group.join(' + ') + ' 함께 실행' : '실행'}
                        </button>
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
