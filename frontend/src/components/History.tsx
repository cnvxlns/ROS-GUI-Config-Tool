/** 변경 이력 (명세 §8.1 이력). */

import { useHistory } from '../api/client'

export function History() {
  const { data, isLoading, error } = useHistory()

  if (isLoading) return <p className="muted">변경 이력을 불러오는 중입니다…</p>
  if (error) return <p className="error">변경 이력을 불러오지 못했습니다: {String(error)}</p>
  if (!data) return null

  return (
    <>
      <div className="page-head">
        <h1>변경 이력</h1>
        <p>롤백과 복원도 새 commit으로 기록되므로 이전 이력이 유지됩니다.</p>
      </div>

      {!data.clean && (
        <section className="panel panel--warn">
          <h2>커밋되지 않은 변경 파일 {data.dirty_files.length}건</h2>
          <p>외부에서 파라미터 파일이 수정되었습니다. 설정을 적용하기 전에 변경 내용을 확인하세요.</p>
          <ul className="small">
            {data.dirty_files.map((file) => (
              <li key={file}>
                <code>{file}</code>
              </li>
            ))}
          </ul>
        </section>
      )}

      {data.commits.length === 0 ? (
        <p className="muted">
          변경 이력이 없습니다. params/ 디렉터리가 git 저장소로 초기화되었는지 확인하세요.
        </p>
      ) : (
        <div className="table-scroll">
          <table className="table table--history">
            <thead>
              <tr>
                <th scope="col">시각</th>
                <th scope="col">내용</th>
                <th scope="col">사용자</th>
                <th scope="col">commit</th>
              </tr>
            </thead>
            <tbody>
              {data.commits.map((commit) => (
                <tr key={commit.sha}>
                  <td className="nowrap">{new Date(commit.when).toLocaleString('ko-KR')}</td>
                  <td>{commit.subject}</td>
                  <td>{commit.author}</td>
                  <td className="mono muted">{commit.sha.slice(0, 10)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
