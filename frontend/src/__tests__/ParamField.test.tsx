/** 복합 필드가 저장값·런타임값·drift·적용 방식·잠금을 함께 표시하는지 (명세 §8.1, §8.2). */

import { render as renderPlain, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import type { ReactElement } from 'react'
import { ParamField } from '../components/ParamField'
import { useChangeSet } from '../api/changeset'
import { ParamType } from '../api/types'
import { makeNode, makeParam } from './factories'

// 표의 한 줄이므로 표 안에 넣어야 한다
const render = (row: ReactElement) =>
  renderPlain(
    <table>
      <tbody>{row}</tbody>
    </table>,
  )

beforeEach(() => useChangeSet.getState().clear())

describe('ParamField 표시', () => {
  it('런타임값과 저장값을 모두 내고, 저장값 출처 파일도 적는다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({
          name: 'sensor_frame',
          type: ParamType.STRING,
          runtime_value: 'lidar_top_link',
          saved_value: 'lidar_top_link',
          saved_source: 'params/global.yaml',
        })}
        lockReason={null}
      />,
    )
    expect((screen.getByRole('textbox') as HTMLInputElement).value).toBe('lidar_top_link')
    expect(screen.getByText('일치')).toBeTruthy()
    expect(screen.getByText(/params\/global\.yaml/)).toBeTruthy()
  })

  it('drift 가 있으면 경고를 붙인다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({
          type: ParamType.STRING,
          runtime_value: '512x10',
          saved_value: '1024x10',
          saved_source: 'params/lidar_top.yaml',
          drift: true,
        })}
        lockReason={null}
      />,
    )
    // 편집 칸은 저장값, 옆 칸은 런타임값이다
    expect((screen.getByRole('textbox') as HTMLInputElement).value).toBe('1024x10')
    expect(screen.getByText('512x10')).toBeTruthy()
    expect(screen.getByText('저장값 불일치')).toBeTruthy()
  })

  it('노드가 선언하지 않은 값은 YAML 이 적용되지 않는다고 알린다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({
          type: ParamType.NOT_SET,
          runtime_value: null,
          saved_value: 'x',
          saved_source: 'params/lidar_top.yaml',
          drift: true,
        })}
        lockReason={null}
      />,
    )
    expect(screen.getByText(/저장값이 적용되지 않습니다/)).toBeTruthy()
  })

  it('restart 파라미터는 unit 재시작을 미리 알린다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({ type: ParamType.STRING, apply: 'restart' })}
        lockReason={null}
      />,
    )
    expect(screen.getByText('재시작')).toBeTruthy()
    expect(screen.getByTitle(/unit 전체가 재시작/)).toBeTruthy()
  })

  it('전역 참조가 있으면 전역 설정에서 왔다고 적는다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({
          type: ParamType.STRING,
          has_schema: true,
          global_ref: 'frames.lidar_top',
        })}
        lockReason={null}
      />,
    )
    expect(screen.getByText(/출처: 전역 설정/)).toBeTruthy()
  })

  it('매핑된 노드에서 스키마에 빠진 값을 표시한다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({ type: ParamType.STRING, has_schema: false })}
        lockReason={null}
      />,
    )
    expect(screen.getByText('스키마 미정의')).toBeTruthy()
  })
})

describe('ParamField 편집 잠금', () => {
  it('노드 전체 잠금이면 입력을 잠그되 사유를 필드마다 반복하지 않는다', () => {
    const { container } = render(
      <ParamField
        node={makeNode()}
        param={makeParam({ type: ParamType.STRING, runtime_value: 'x' })}
        lockReason="주행 중이다"
      />,
    )
    expect((screen.getByRole('textbox') as HTMLInputElement).disabled).toBe(true)
    // 같은 문장이 필드마다 나오면 파라미터별 사유가 묻힌다. 본문에는 쓰지 않는다.
    expect(screen.queryByText('주행 중이다')).toBeNull()
    // 대신 title 로 남겨 어디서든 확인할 수 있게 한다
    expect(container.querySelector('.param-row')?.getAttribute('title')).toBe('주행 중이다')
  })

  it('편집할 수 없는 등급은 입력 대신 값과 사유를 보여준다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({ type: ParamType.STRING, tier: 'hidden', runtime_value: 'x' })}
        lockReason={null}
      />,
    )
    expect(screen.getByTitle('편집할 수 없는 등급입니다')).toBeTruthy()
  })

  it('노드 전체 잠금 중에도 read_only 사유는 그대로 보인다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({ type: ParamType.STRING, read_only: true, runtime_value: 'x' })}
        lockReason="주행 중이다"
      />,
    )
    expect(screen.getByTitle(/read_only로 선언된 파라미터/)).toBeTruthy()
    expect(screen.queryByText('주행 중이다')).toBeNull()
  })

  it('read_only 파라미터는 표시만 한다', () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({ type: ParamType.STRING, read_only: true, runtime_value: 'x' })}
        lockReason={null}
      />,
    )
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(screen.getByTitle(/read_only로 선언된 파라미터/)).toBeTruthy()
  })
})

describe('ParamField 편집', () => {
  it('값을 바꾸면 change set 에 쌓이고 즉시 적용되지 않는다', async () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({
          name: 'lidar_mode',
          type: ParamType.STRING,
          has_schema: true,
          apply: 'reconfigure',
          enum_values: ['512x10', '1024x10'],
          runtime_value: '512x10',
        })}
        lockReason={null}
      />,
    )
    await userEvent.selectOptions(screen.getByRole('combobox'), '1024x10')

    const changes = useChangeSet.getState().changes
    expect(changes).toHaveLength(1)
    expect(changes[0]).toMatchObject({
      node: '/ouster/os_driver',
      param: 'lidar_mode',
      before: '512x10',
      value: '1024x10',
      apply: 'reconfigure',
      unit: 'av-lidar-top.service',
    })
    expect(screen.getByText(/수정됨 · 이전 512x10/)).toBeTruthy()
  })

  it('원래 값으로 되돌리면 change set 에서 빠진다', async () => {
    render(
      <ParamField
        node={makeNode()}
        param={makeParam({
          name: 'lidar_mode',
          type: ParamType.STRING,
          has_schema: true,
          enum_values: ['512x10', '1024x10'],
          runtime_value: '512x10',
        })}
        lockReason={null}
      />,
    )
    const select = screen.getByRole('combobox')
    await userEvent.selectOptions(select, '1024x10')
    expect(useChangeSet.getState().changes).toHaveLength(1)
    await userEvent.selectOptions(select, '512x10')
    expect(useChangeSet.getState().changes).toHaveLength(0)
  })

  const drifted = makeParam({
    name: 'lidar_port',
    type: ParamType.INTEGER,
    has_schema: true,
    runtime_value: 7000,
    saved_value: 7502,
    saved_source: 'params/lidar_top.yaml',
    drift: true,
  })

  it('이전 값은 런타임이 아니라 저장값이고, 되돌리면 입력도 저장값으로 돌아온다', async () => {
    render(<ParamField node={makeNode()} param={drifted} lockReason={null} />)
    const input = screen.getByRole('spinbutton') as HTMLInputElement
    await userEvent.clear(input)
    await userEvent.type(input, '7000')

    // 런타임값과 같아도 저장값과 다르면 변경이다
    expect(useChangeSet.getState().changes[0]).toMatchObject({
      before: 7502,
      value: 7000,
      file: 'params/lidar_top.yaml',
    })
    await userEvent.click(screen.getByRole('button', { name: '되돌리기' }))
    expect(useChangeSet.getState().changes).toHaveLength(0)
    expect(input.value).toBe('7502')
  })

  it('저장값을 그대로 다시 적용해 drift 를 풀 수 있다', async () => {
    render(<ParamField node={makeNode()} param={drifted} lockReason={null} />)
    await userEvent.click(screen.getByRole('button', { name: '웹 저장값으로 복원' }))
    expect(useChangeSet.getState().changes[0]).toMatchObject({ before: 7000, value: 7502 })
  })

  it('유지 후 다시 선택하면 실행값을 웹으로 가져올 수 있다', async () => {
    render(<ParamField node={makeNode()} param={drifted} lockReason={null} />)
    await userEvent.click(screen.getByText('현재 상태 유지'))
    expect(useChangeSet.getState().changes).toHaveLength(0)
    await userEvent.click(screen.getByText('유지 중 · 다시 선택'))
    await userEvent.click(screen.getByText('장치 설정을 웹으로 가져오기'))
    expect(useChangeSet.getState().changes[0]).toMatchObject({
      before: 7502, value: 7000, resolution: 'import',
    })
  })
})
