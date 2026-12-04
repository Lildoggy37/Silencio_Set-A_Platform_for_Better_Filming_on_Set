import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { expect, test, vi } from 'vitest'
import { CreativeEvidenceDialog } from './CreativeEvidenceDialog'

const api = vi.hoisted(() => ({ get: vi.fn(), sourceAssessment: vi.fn(), list: vi.fn() }))
vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ creative: api, refresh: vi.fn() }) }))

test('opens the referenced draft and shows changed sources separately from approval', async () => {
  api.get.mockResolvedValue({
    id: 'breakdown-2', kind: 'breakdowns', source_id: 'script-v1', version_no: 2,
    review_status: 'confirmed', lock_version: 3,
    items: [{ id: 'scene-3', scene_number: '03', location_text: '教学楼走廊', time_of_day: 'day',
      source_start: 6, source_end: 9, production_note: '保留走廊自然光', characters: [], resource_needs: [] },
      { id: 'scene-4', scene_number: '04', location_text: '广播室', time_of_day: 'night',
        source_start: 10, source_end: 12, characters: [], resource_needs: [] }],
  })
  api.sourceAssessment.mockResolvedValue({
    script_id: 'script-1', script_title: '雨停之前', status: 'review_required',
    source_script_version_no: 1, working_script_version_no: 2,
  })
  api.list.mockResolvedValue({ items: [{ id: 'board-4', version_no: 2, review_status: 'draft' }], total: 1, page: 1, page_size: 20 })
  const navigate = vi.fn()
  const openBoard = vi.fn()
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
    <CreativeEvidenceDialog crewId="crew-1" userId="user-1" kind="breakdowns" objectId="breakdown-2"
      onClose={vi.fn()} onScript={navigate} canReadStoryboards onStoryboard={openBoard} />
  </QueryClientProvider>)
  expect(await screen.findByText('教学楼走廊', { selector: 'h4' })).toBeTruthy()
  expect(await screen.findByText('来源已变化，待复核')).toBeTruthy()
  expect(screen.getByText('已确认')).toBeTruthy()
  expect(screen.getByText('保留走廊自然光')).toBeTruthy()
  expect(api.list).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: /04.*广播室/ }))
  expect(screen.queryByText('保留走廊自然光')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '查看此场分镜' }))
  fireEvent.click(await screen.findByRole('button', { name: '分镜第 2 版 · 草稿 ↗' }))
  expect(openBoard).toHaveBeenCalledWith('board-4')
  expect(api.list).toHaveBeenCalledWith('crew-1', 'storyboards', 'scene-4', 1, expect.any(AbortSignal))
  fireEvent.click(screen.getByRole('button', { name: '打开剧本资料 ↗' }))
  expect(navigate).toHaveBeenCalledWith('script-1')
  expect(api.get).toHaveBeenCalledWith('crew-1', 'breakdowns', 'breakdown-2')
  expect(api.sourceAssessment).toHaveBeenCalledWith('crew-1', 'breakdowns', 'breakdown-2', expect.any(AbortSignal))
})
