/**
 * 파라미터 표의 한 줄 (명세 §8.1 파라미터 편집, §8.2 UX 규칙).
 *
 * 한 줄이 저장값, 런타임값, drift 경고, 적용 방식, 등급, 설명을 함께 담는다.
 * 이것이 폼 자동 생성 라이브러리를 쓰지 않는 이유 중 하나다 (§8.3).
 */

import { useEffect, useState } from 'react'
import { useChangeSet } from '../api/changeset'
import {
  APPLY_LABEL,
  ParamType,
  TYPE_LABEL,
  fileName,
  formatValue,
  isEditable,
  type NodeDTO,
  type ParamDTO,
  type ParamValue,
} from '../api/types'
import { ApplyIcon, LockIcon } from './icons'
import { ValueEditor } from './fields/ValueEditor'

interface Props {
  node: NodeDTO
  param: ParamDTO
  /**
   * 노드 전체에 걸린 잠금 사유(주행 중, 미등록 등). null 이면 노드 단위 잠금은 없다.
   *
   * 이 사유는 줄마다 반복하지 않는다. 같은 문장이 수십 번 나오면 읽지 않게 되고,
   * 정작 파라미터별 사유(read_only, 등급)가 묻힌다. 화면 위 안내가 한 번 알려주고,
   * 여기서는 입력을 비활성화하고 title 로만 남긴다.
   */
  lockReason: string | null
}

export function ParamField({ node, param, lockReason }: Props) {
  const pending = useChangeSet((s) => s.find(node.name, param.name))
  const setChange = useChangeSet((s) => s.setChange)
  const removeChange = useChangeSet((s) => s.removeChange)

  // 편집 칸은 저장값이다. YAML 에 없는 값은 노드 기본값으로 돌고 있으므로
  // 런타임값에서 시작한다.
  const saved = param.saved_source !== null
  const base = saved ? param.saved_value : param.runtime_value
  // 타입을 모르면(노드가 꺼졌거나 선언하지 않은 값) 편집기를 고를 수 없다. 값만 보여준다.
  const untyped = param.type === ParamType.NOT_SET
  const editable = isEditable(param) && !untyped

  const [kept, setKept] = useState('')
  const device = param.device_value
  const source = device ?? param.runtime_value
  const restoreFrom = source === base ? param.runtime_value : source
  const pair = JSON.stringify([param.saved_value, param.runtime_value, device])
  useEffect(() => { setKept('') }, [pair, param.drift])
  const change = (before: ParamValue, value: ParamValue, resolution?: 'restore' | 'import') =>
    setChange({
      node: node.name,
      param: param.name,
      resolution,
      observed: device,
      before,
      value,
      apply: param.apply,
      unit: node.unit,
      globalRef: param.global_ref,
      // 백엔드 ParamWriter 와 같은 규칙: 지금 이기고 있는 파일, 없으면 첫 파일
      file: param.saved_source ?? node.param_files[0] ?? null,
    })

  return (
    <tr
      className={`param-row${param.drift ? ' row--warn' : ''}${pending ? ' param-row--pending' : ''}`}
      title={editable && lockReason !== null ? lockReason : undefined}
    >
      <th scope="row">
        <div className="param-name">
          <span className="mono">{param.name}</span>
          <span className="param-type">{TYPE_LABEL[param.type] ?? '?'}</span>
        </div>
        {param.label && param.label !== param.name && <div className="sub">{param.label}</div>}
        {param.description && (node.alive || param.has_schema) && <Description text={param.description} />}
        {param.global_ref ? (
          <div className="sub" title={`전역 설정 ${param.global_ref}`}>
            출처: 전역 설정{param.saved_source && ` (${fileName(param.saved_source)})`}
          </div>
        ) : (
          saved &&
          param.saved_source !== node.param_files[0] && (
            <div className="sub">출처: {param.saved_source}</div>
          )
        )}
      </th>

      <td>
        {editable ? (
          <ValueEditor
            param={param}
            value={pending ? pending.value : base}
            disabled={lockReason !== null}
            onChange={(value) => change(base, value)}
          />
        ) : (
          <div className="param-static mono">{formatValue(base)}</div>
        )}
        {pending ? (
          <div className="param-pending">
            수정됨 · 이전 {formatValue(pending.before)}
            <button
              type="button"
              className="link-button"
              onClick={() => removeChange(node.name, param.name)}
            >
              되돌리기
            </button>
          </div>
        ) : (
          node.registered && !saved && <div className="sub">YAML 미정의 · 런타임 값</div>
        )}
      </td>

      <td>
        {device != null && <div className="small">
          장치 설정 <strong>{formatValue(device)}</strong>
          {param.motor_rpm != null && <div>실측 {param.motor_rpm} RPM</div>}
          <div>ROS {formatValue(param.runtime_value)}</div>
        </div>}
        {param.device_error ? <div className="error">장치 조회 실패 · {param.device_error}</div> : param.drift ? (
          <div className="param-drift">
            {untyped ? (
              <>노드에 선언되지 않아 저장값이 적용되지 않습니다</>
            ) : (
              <>
                {device == null && <div className="mono">{formatValue(param.runtime_value)}</div>}
                <div className="small">저장값 불일치</div>
                {editable && lockReason === null && !pending && (
                  <div className="drift-actions">
                    {kept === pair ? (
                      <button type="button" className="link-button" onClick={() => setKept('')}>
                        유지 중 · 다시 선택
                      </button>
                    ) : (
                      <>
                        <button type="button" className="link-button"
                          disabled={device != null && restoreFrom === base} onClick={() => change(restoreFrom, param.saved_value, 'restore')}>
                          웹 저장값으로 복원
                        </button>
                        <button type="button" className="link-button"
                          disabled={device != null && source === base} onClick={() => change(param.saved_value, source, 'import')}>
                          장치 설정을 웹으로 가져오기
                        </button>
                        <button type="button" className="link-button" onClick={() => setKept(pair)}>
                          현재 상태 유지
                        </button>
                      </>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        ) : saved && param.runtime_value !== null && !pending ? (
          <span className="muted">일치</span>
        ) : (
          <span className="mono muted">{formatValue(param.runtime_value)}</span>
        )}
      </td>

      <td>
        <div className="with-icon" title={applyHint(param.apply)}>
          <ApplyIcon apply={param.apply} />
          {APPLY_LABEL[param.apply]}
        </div>
      </td>

      <td>
        {isEditable(param) ? (
          param.tier
        ) : (
          <div
            className="with-icon muted"
            title={
              param.read_only
                ? '드라이버에서 read_only로 선언된 파라미터입니다'
                : '편집할 수 없는 등급입니다'
            }
          >
            <LockIcon />
            읽기 전용
          </div>
        )}
        {node.display_mode === 'mapped' && !param.has_schema && (
          <div className="sub" title="스키마에 정의되지 않아 적용 방식을 재시작으로 간주합니다">
            스키마 미정의
          </div>
        )}
      </td>
    </tr>
  )
}

/** 드라이버 주석을 그대로 옮긴 긴 설명이 있다. 한 줄이 표를 다 차지하지 않게 접는다. */
function Description({ text }: { text: string }) {
  const [open, setOpen] = useState(false)
  if (text.length <= 180) return <div className="sub">{text}</div>
  return (
    <div className="sub">
      <div className={open ? undefined : 'clamp'}>{text}</div>
      <button
        type="button"
        className="link-button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {open ? '설명 접기' : '설명 더 보기'}
      </button>
    </div>
  )
}

function applyHint(apply: ParamDTO['apply']): string {
  switch (apply) {
    case 'runtime':
      return '실행 중에 즉시 반영됩니다'
    case 'reconfigure':
      return '노드 재시작 없이 장치를 재설정합니다'
    case 'restart':
      return '적용 시 이 노드가 속한 unit 전체가 재시작됩니다'
  }
}
