import { useMutation, useQueryClient } from '@tanstack/react-query'
import { postJson } from '../api/client'
import type { NodeParamsDTO } from '../api/types'

type Device = NonNullable<NodeParamsDTO['velodyne']>

export function Velodyne({ device, locked }: { device: Device; locked: boolean }) {
  const client = useQueryClient()
  const save = useMutation({
    mutationFn: (values: Record<string, string | number>) =>
      postJson('/velodyne/settings', { values, expected: device }),
    onSettled: () => client.invalidateQueries({ queryKey: ['params'] }),
  })
  return <section className="panel">
    <h2>VLP-16 · {device.device_ip}</h2>
    <p>실측 {device.motor} RPM · 설정 {device.rpm} RPM · UDP {device.port}</p>
    <p className="small">아래 항목은 센서에서 직접 변경합니다. 저장 시 장치의 다른 미저장 설정도 함께 저장됩니다.</p>
    <fieldset disabled={locked || save.isPending} className="vlp-controls">
      {(['returns', 'laser', 'fov'] as const).map(key =>
        <form key={key + (key === 'fov' ? [device.start,device.end].join() : device[key])}
          onSubmit={event => {
            event.preventDefault()
            const data = new FormData(event.currentTarget)
            const values = key === 'fov'
              ? { start: Number(data.get('start')), end: Number(data.get('end')) }
              : { [key]: String(data.get(key)) }
            if (window.confirm('VLP-16에 ' + JSON.stringify(values) + ' 설정을 적용하고 영구 저장할까요?')) save.mutate(values)
          }}>
          {key === 'fov' ? <>
            {(['start', 'end'] as const).map(k => <label key={k}>FOV {k === 'start' ? '시작' : '끝'}
              <input type="number" required name={k} min="0" max="359" defaultValue={device[k]} />°</label>)}
          </> : <label>{key === 'returns' ? '반환 모드' : '레이저'}
            <select name={key} defaultValue={device[key]}>
              {(key === 'returns' ? ['Strongest', 'Last', 'Dual'] : ['On','Off']).map(v => <option key={v}>{v}</option>)}
            </select></label>}
          <button className="button button--small">장치에 저장</button>
        </form>)}
    </fieldset>
    <div role="status">{save.isPending ? '장치 확인 중…' : save.error?.message || (save.isSuccess && '장치 저장 및 확인 완료')}</div>
  </section>
}
