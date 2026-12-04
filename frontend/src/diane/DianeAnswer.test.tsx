import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import DianeAnswer from './DianeAnswer'

test('renders readable Markdown and tables while keeping model HTML and executable URLs inert', () => {
  const answer = [
    '**结论**：还有一项任务。',
    '',
    '- 核对收音',
    '',
    '| 场次 | 时间 |',
    '| --- | --- |',
    '| 03 | 09:00 |',
    '',
    '<script>window.attack = true</script>',
    '',
    '[危险链接](javascript:alert%281%29)',
    '',
    '![外部跟踪图](https://example.com/track.png)',
    '',
    '[参考资料](https://example.com/reference)',
  ].join('\n')
  const { container } = render(<DianeAnswer answer={answer} failed={false} />)
  expect(screen.getByText('结论').tagName).toBe('STRONG')
  expect(screen.getByRole('listitem').textContent).toBe('核对收音')
  expect(screen.getByRole('cell', { name: '03' })).toBeTruthy()
  expect(container.querySelector('script, img, [href^="javascript:"]')).toBeNull()
  expect(screen.getByRole('link', { name: '参考资料' }).getAttribute('rel')).toBe('noopener noreferrer')
})
