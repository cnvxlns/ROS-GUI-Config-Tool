import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { Drivers } from '../components/Drivers'
import { renderWithQuery, stubFetch } from './renderWithQuery'

afterEach(() => vi.unstubAllGlobals())

it('starts only checked available drivers in one request', async () => {
  const post = vi.fn(() => ({ started: true }))
  const rows = ['ouster_ros', 'usb_cam', 'ins', 'busy', 'missing'].map(id => ({
    id, label: id, node: '/' + id, reason: id === 'missing' ? '설치 필요' : '',
    managed: id === 'busy', group: [],
  }))
  vi.stubGlobal('fetch', stubFetch({
    '/drivers': rows, '/safety': { apply_allowed: true },
    '/measurements': { active: [], last: {}, nodes: {} },
  }, post))
  renderWithQuery(<Drivers />)
  const user = userEvent.setup()
  await user.click(await screen.findByLabelText('실행 가능 전체 선택'))
  expect(screen.getByLabelText('busy 선택').hasAttribute('disabled')).toBe(false)
  expect(screen.getByLabelText('missing 선택').hasAttribute('disabled')).toBe(true)
  await user.click(screen.getByLabelText('usb_cam 선택'))
  await user.click(screen.getByText('선택 실행 (2)'))
  expect(post).toHaveBeenCalledTimes(1)
  expect(post).toHaveBeenCalledWith('/drivers/start', { ids: ['ouster_ros', 'ins'] })
})

it('stops only checked running drivers in one request', async () => {
  const post = vi.fn(() => ({ stopped: true }))
  const rows = ['ouster_ros', 'usb_cam', 'ins', 'off'].map(id => ({
    id, label: id, node: '/' + id, reason: id === 'off' ? '' : '실행 중',
    managed: id !== 'off', group: [],
  }))
  vi.stubGlobal('fetch', stubFetch({
    '/drivers': rows, '/safety': { apply_allowed: true },
    '/measurements': { active: [], last: {}, nodes: {} },
  }, post))
  renderWithQuery(<Drivers />)
  const user = userEvent.setup()
  await user.click(await screen.findByLabelText('실행 중 전체 선택'))
  await user.click(screen.getByLabelText('usb_cam 선택'))
  await user.click(screen.getByLabelText('off 선택'))
  await user.click(screen.getByText('선택 중지 (2)'))
  expect(post).toHaveBeenCalledTimes(1)
  expect(post).toHaveBeenCalledWith('/drivers/stop', { ids: ['ouster_ros', 'ins'] })
})
