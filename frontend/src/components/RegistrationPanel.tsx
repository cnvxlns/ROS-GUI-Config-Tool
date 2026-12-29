/**
 * 미등록 노드의 반자동 등록 (명세 §12.2).
 *
 * 서버가 찾은 서비스와 저장 위치를 보여주고, 사람은 "이 서비스를 재시작해도 된다"만
 * 확인한다. 서비스 이름을 직접 입력하는 칸은 두지 않는다 — 서버도 받지 않는다.
 */

import { useState } from 'react'
import { useLinkParamFile, useRegister, useRegistration } from '../api/client'
import type { NodeDTO, RegistrationDTO } from '../api/types'

export function RegistrationPanel({ node }: { node: NodeDTO }) {
  const { data, error } = useRegistration(node.name)
  // 등록 폼은 등록이 끝나면 사라지므로, 이어지는 재시작의 상태는 여기서 들고 있는다
  const link = useLinkParamFile(node.name)

  if (error) return node.registered ? null : <p className="error">등록 정보를 불러오지 못했습니다: {error.message}</p>
  if (!data) return node.registered ? null : <p className="muted">등록 가능 여부를 확인하는 중입니다…</p>
  if (data.registered) return <LinkStatus data={data} unit={node.unit} link={link} />

  return (
    <section className="panel panel--warn">
      <h2>노드 등록</h2>
      {data.can_register ? <RegisterForm data={data} onRegistered={() => link.mutate()} /> : <Blocked data={data} />}
    </section>
  )
}

function Blocked({ data }: { data: RegistrationDTO }) {
  return (
    <>
      <p>
        자동 등록을 진행할 수 없습니다. 아래 사유를 해결하거나 페이지 하단의 고급 설정에서
        직접 등록하세요.
      </p>
      <ul>
        {data.blockers.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
        {data.units.map(
          (unit) =>
            unit.blocked_reason && (
              <li key={unit.unit}>
                <code>{unit.unit}</code> — {unit.blocked_reason}
              </li>
            ),
        )}
      </ul>
    </>
  )
}

function RegisterForm({
  data,
  onRegistered,
}: {
  data: RegistrationDTO
  onRegistered: () => void
}) {
  const usable = data.units.filter((unit) => unit.blocked_reason === null)
  // 후보가 여럿이면 고르게 한다. 하나를 미리 골라 두면 보지 않고 누르게 된다.
  const [picked, setPicked] = useState<string | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [topics, setTopics] = useState<string[]>([])
  const register = useRegister(data.node)
  const unit = usable.length === 1 ? usable[0] : usable.find((u) => u.unit === picked)

  return (
    <div className="stack">
      {usable.length > 1 && (
        <fieldset className="fieldset">
          <legend>이 노드를 실행 중인 systemd unit</legend>
          {usable.map((candidate) => (
            <label key={candidate.unit} className="register__option">
              <input
                type="radio"
                name="unit"
                checked={picked === candidate.unit}
                onChange={() => {
                  setPicked(candidate.unit)
                  setConfirmed(false)
                }}
              />
              <code>{candidate.unit}</code>
            </label>
          ))}
        </fieldset>
      )}

      {unit && (
        <>
          <dl className="facts">
            <div>
              <dt>재시작 대상 unit</dt>
              <dd>
                <code>{unit.unit}</code>
              </dd>
            </div>
            <div>
              <dt>파라미터 저장 파일</dt>
              <dd>
                <code>{data.param_file}</code>
              </dd>
            </div>
            <div>
              <dt>저장할 파라미터</dt>
              <dd>{data.param_count}개</dd>
            </div>
          </dl>
          {!unit.exact && (
            <p className="notice">
              실행 명령에 노드 이름이 명시되지 않아 실행 파일 이름으로 추정했습니다. 올바른
              systemd unit인지 반드시 확인하세요.
            </p>
          )}
          {unit.warning && <p className="notice">{unit.warning}</p>}
          {unit.also_restarts.length > 0 && (
            <p className="notice">
              함께 재시작되는 노드: {unit.also_restarts.join(', ')}
            </p>
          )}

          {data.topics.length > 0 && (
            <details className="register__topics">
              <summary>
                적용 후 데이터 수신을 확인할 토픽 (선택
                {topics.length > 0 && ` · ${topics.length}개`})
              </summary>
              <p className="small muted">
                주기적으로 발행되는 토픽만 선택하세요. 적용 후 데이터가 수신되지 않으면
                실패로 처리되어 자동 롤백됩니다.
              </p>
              {data.topics.map((topic) => (
                <label key={topic} className="register__option">
                  <input
                    type="checkbox"
                    checked={topics.includes(topic)}
                    onChange={(event) =>
                      setTopics(
                        event.target.checked
                          ? [...topics, topic]
                          : topics.filter((t) => t !== topic),
                      )
                    }
                  />
                  <code>{topic}</code>
                </label>
              ))}
            </details>
          )}

          <label className="register__option">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
            />
            선택한 systemd unit이 맞으며, 등록 직후와 파라미터 적용 시 재시작을 허용합니다.
          </label>
          <div className="with-icon">
            <button
              type="button"
              className="button button--solid"
              disabled={!confirmed || register.isPending}
              onClick={() =>
                // mutate 의 콜백은 폼이 사라지면 불리지 않는다. 실패는 아래에 표시한다.
                register
                  .mutateAsync({ unit: unit.unit, confirm_restart: true, topics })
                  .then(onRegistered, () => undefined)
              }
            >
              {register.isPending ? '등록 중…' : '등록'}
            </button>
            <span className="small muted">등록하면 unit을 한 번 재시작해 파라미터 파일을 연결합니다.</span>
          </div>
        </>
      )}
      {register.error && <p className="error">등록 실패: {register.error.message}</p>}
    </div>
  )
}

/** 화면에서 등록한 노드가 저장 파일을 읽고 있는지. 읽으면 아무것도 띄우지 않는다. */
function LinkStatus({
  data,
  unit,
  link,
}: {
  data: RegistrationDTO
  unit: string | null
  link: ReturnType<typeof useLinkParamFile>
}) {
  if (link.isPending) {
    return (
      <section className="panel" role="status">
        <h2>드라이버에 파라미터 파일을 연결하는 중입니다…</h2>
        <p>
          <code>{unit ?? 'unit'}</code>을 재시작하고 파일을 읽는지 확인합니다.
        </p>
      </section>
    )
  }
  if (!data.check_param_link || data.reads_param_file !== false) {
    return link.error ? <p className="error">연결 실패: {link.error.message}</p> : null
  }
  // 재시작했는데도 읽지 않는다. 이때만 사람이 실행 명령을 고쳐야 한다.
  const manual = link.data?.reads_param_file === false
  return (
    <section className="panel panel--warn">
      <h2>드라이버에 파라미터 파일 연결</h2>
      <p>
        {manual
          ? '재시작했지만 드라이버가 파라미터 파일을 읽지 않습니다. 실행 명령에 파일을 직접 추가해야 합니다.'
          : '드라이버를 한 번 재시작하면 등록한 파라미터 파일을 읽습니다. 그 전까지 재시작이 필요한 변경은 적용이 거부됩니다.'}
      </p>
      {link.error && <p className="error">연결 실패: {link.error.message}</p>}
      <div className="with-icon">
        <button type="button" className="button button--solid" onClick={() => link.mutate()}>
          {manual ? '다시 시도' : '재시작해 연결'}
        </button>
        <span className="small muted">
          <code>{unit ?? 'unit'}</code>이 재시작되어 데이터가 잠시 끊깁니다.
        </span>
      </div>
      {manual && (
        <>
          <p>launch 파일을 사용하는 경우 parameters 목록 마지막에 추가하세요.</p>
          <pre className="draft__code">
            <code>{`parameters=[..., "${data.param_file}"]`}</code>
          </pre>
          <p>ros2 run으로 실행하는 경우 명령 끝에 다음 옵션을 추가하세요.</p>
          <pre className="draft__code">
            <code>{`--ros-args --params-file ${data.param_file}`}</code>
          </pre>
          {data.driver_param_files.length > 0 && (
            <p className="small muted">
              현재 사용 중인 파일: {data.driver_param_files.join(', ')}
            </p>
          )}
        </>
      )}
    </section>
  )
}
