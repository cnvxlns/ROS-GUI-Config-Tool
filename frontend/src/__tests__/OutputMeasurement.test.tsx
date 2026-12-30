import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { OutputMeasurement } from '../components/OutputMeasurement'
import { renderWithQuery, stubFetch } from './renderWithQuery'

afterEach(() => vi.unstubAllGlobals())

it('shows the last output mismatch and requests a fresh measurement only on click', async () => {
  const post = vi.fn(() => ({}))
  vi.stubGlobal('fetch', stubFetch({
    '/measurements': {
      nodes: { usb_cam: '/usb_cam' }, active: [],
      last: { '/usb_cam': {
        status: 'mismatch', expected: 24, hz: 30, count: 150, duration: 5,
        topic: '/usb_cam/image_raw', dimensions: [1920, 1080], differences: [],
        at: '2026-12-30T00:00:00Z', key: 'framerate', saved: 24, runtime: 24,
      } },
    },
  }, post))
  renderWithQuery(<OutputMeasurement node="/usb_cam" alive />)
  expect(await screen.findByText(/◆ 불일치/)).toBeTruthy()
  expect(screen.getByText('30.00 FPS')).toBeTruthy()
  expect(post).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: '실측' }))
  expect(post).toHaveBeenCalledWith('/drivers/usb_cam/measure', {})
})
