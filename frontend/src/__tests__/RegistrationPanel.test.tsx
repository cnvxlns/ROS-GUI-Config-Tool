/** 미등록 노드의 반자동 등록 (명세 §12.2). */

import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { RegistrationDTO, UnitCandidateDTO } from '../api/types'
import { RegistrationPanel } from '../components/RegistrationPanel'
import { makeNode } from './factories'
import { renderWithQuery, stubFetch } from './renderWithQuery'

const UNIT: UnitCandidateDTO = {
  unit: 'usb-cam.service',
  scope: 'system',
  exact: true,
  pid: 10,
  also_restarts: [],
  blocked_reason: null,
  warning: null,
}

const READY: RegistrationDTO = {
  node: '/usb_cam',
  registered: false,
  subsystem: 'usb_cam',
  param_file: '/root/ros_config/node/params/usb_cam.yaml',
  param_count: 20,
  topics: ['/image_raw'],
  units: [UNIT],
  driver_param_files: [],
  reads_param_file: false,
  check_param_link: false,
  can_register: true,
  blockers: [],
}

const node = makeNode({ name: '/usb_cam', registered: false, unit: null, schema_driver: null })

function show(data: RegistrationDTO, onPost?: (path: string, body: unknown) => unknown) {
  vi.stubGlobal('fetch', stubFetch({ '/registration': data }, onPost))
  return renderWithQuery(<RegistrationPanel node={{ ...node, registered: data.registered }} />)
}

afterEach(() => vi.unstubAllGlobals())

describe('RegistrationPanel', () => {
  it('확인해야 등록할 수 있고, 고른 내용을 보낸다', async () => {
    const sent: unknown[] = []
    const paths: string[] = []
    show(READY, (path, body) => {
      paths.push(path)
      if (path.startsWith('/registration')) sent.push(body)
      return { ...READY, registered: true }
    })
    const button = await screen.findByRole('button', { name: '등록' })
    expect(button).toHaveProperty('disabled', true)

    await userEvent.click(screen.getByLabelText('/image_raw'))
    await userEvent.click(screen.getByLabelText(/재시작을 허용합니다/))
    await userEvent.click(button)
    await waitFor(() =>
      expect(sent).toEqual([
        { unit: 'usb-cam.service', confirm_restart: true, topics: ['/image_raw'] },
      ]),
    )
    // 등록에 이어 재시작까지 한다
    await waitFor(() => expect(paths).toEqual(['/registration/usb_cam', '/link/usb_cam']))
  })

  it('후보가 여럿이면 미리 고르지 않는다', async () => {
    show({ ...READY, units: [UNIT, { ...UNIT, unit: 'other.service' }] })
    await screen.findByText('이 노드를 실행 중인 systemd unit')
    expect(screen.queryByRole('button', { name: '등록' })).toBeNull()
    await userEvent.click(screen.getByLabelText('other.service'))
    expect(screen.getByRole('button', { name: '등록' })).toBeTruthy()
  })

  it('함께 멈추는 노드와 추정이라는 사실을 알린다', async () => {
    show({ ...READY, units: [{ ...UNIT, exact: false, also_restarts: ['/rectify'] }] })
    expect(await screen.findByText(/함께 재시작되는 노드: \/rectify/)).toBeTruthy()
    expect(screen.getByText(/실행 파일 이름으로 추정했습니다/)).toBeTruthy()
  })

  it('등록할 수 없으면 사유만 보여준다', async () => {
    show({ ...READY, can_register: false, units: [], blockers: ['서비스로 떠 있지 않다'] })
    expect(await screen.findByText('서비스로 떠 있지 않다')).toBeTruthy()
    expect(screen.queryByRole('button', { name: '등록' })).toBeNull()
  })

  it('연결되지 않았으면 버튼으로 재시작하고, 그래도 안 되면 방법을 알린다', async () => {
    const data = { ...READY, registered: true, check_param_link: true }
    const option = `--ros-args --params-file ${READY.param_file}`
    const paths: string[] = []
    show(data, (path) => {
      paths.push(path)
      return data
    })
    const button = await screen.findByRole('button', { name: '재시작해 연결' })
    expect(screen.queryByText(option)).toBeNull()
    await userEvent.click(button)
    expect(await screen.findByText(option)).toBeTruthy()
    expect(paths).toEqual(['/link/usb_cam'])
  })
})
