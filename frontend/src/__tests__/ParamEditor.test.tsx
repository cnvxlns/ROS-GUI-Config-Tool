/** 파라미터 표의 묶음, 검색, 필터 (명세 §8.1). */

import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useChangeSet } from '../api/changeset'
import { ParamEditor } from '../components/ParamEditor'
import { makeNode, makeParam } from './factories'
import { renderWithQuery, stubFetch } from './renderWithQuery'

const SAVED = { has_schema: true, saved_source: 'params/lidar_top.yaml' }
const DATA = {
  node: makeNode({ drift_count: 1 }),
  params: [
    makeParam({ ...SAVED, name: 'lidar_mode', layer: 'device', saved_value: 'a', runtime_value: 'b', drift: true }),
    makeParam({ ...SAVED, name: 'udp_dest', layer: 'device', saved_value: 'x', runtime_value: 'x' }),
    makeParam({ ...SAVED, name: 'point_type', layer: 'driver', saved_value: 'y', runtime_value: 'y' }),
    makeParam({ ...SAVED, name: 'secret', layer: 'driver', tier: 'hidden' }),
  ],
}

beforeEach(() => {
  useChangeSet.getState().clear()
  vi.stubGlobal('fetch', stubFetch({ '/params': DATA }))
})
afterEach(() => vi.unstubAllGlobals())

describe('ParamEditor', () => {
  it('계층별 표로 나누고 hidden 은 세지도 보여주지도 않는다', async () => {
    renderWithQuery(<ParamEditor node="/ouster/os_driver" />)
    expect(await screen.findByRole('heading', { name: '장치 설정' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: '드라이버 설정' })).toBeTruthy()
    expect(screen.getByRole('button', { name: '전체 3' })).toBeTruthy()
    expect(screen.queryByText('secret')).toBeNull()
  })

  it('이름으로 찾으면 몇 개 중 몇 개인지 밝힌다', async () => {
    renderWithQuery(<ParamEditor node="/ouster/os_driver" />)
    await userEvent.type(await screen.findByRole('searchbox'), 'UDP')
    expect(screen.getByText('udp_dest')).toBeTruthy()
    expect(screen.queryByText('lidar_mode')).toBeNull()
    expect(screen.getByText(/2개 중 1개 표시/)).toBeTruthy()
  })

  it('다른 값과 바꾼 값만 골라 볼 수 있다', async () => {
    renderWithQuery(<ParamEditor node="/ouster/os_driver" />)
    await userEvent.click(await screen.findByRole('button', { name: '불일치 1' }))
    expect(screen.getByText('lidar_mode')).toBeTruthy()
    expect(screen.queryByText('udp_dest')).toBeNull()

    await userEvent.click(screen.getByRole('button', { name: '수정됨 0' }))
    expect(screen.getByText('조건에 맞는 파라미터가 없습니다.')).toBeTruthy()
  })
})

describe('꺼진 노드 (§5.3)', () => {
  it('저장값을 보여주고, 비교할 수 없는 값을 다르다고 하지 않는다', async () => {
    const offline = {
      node: makeNode({ alive: false }),
      params: [makeParam({ name: 'threshold', type: 0, saved_value: 0.15, saved_source: 'params/lidar_top.yaml', drift: true })],
    }
    vi.stubGlobal('fetch', stubFetch({ '/params': offline }))
    renderWithQuery(<ParamEditor node="/ouster/os_driver" />)
    expect(await screen.findByText('0.15')).toBeTruthy()
    expect(screen.getByRole('button', { name: '불일치 0' })).toBeTruthy()
    expect(screen.queryByText(/저장값이 적용되지 않습니다/)).toBeNull()
  })
})
