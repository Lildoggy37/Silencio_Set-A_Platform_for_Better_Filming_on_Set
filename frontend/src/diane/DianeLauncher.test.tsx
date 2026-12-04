import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, expect, test, vi } from 'vitest'
import { DianeLauncher } from './DianeLauncher'
import { AccountError } from '../api/accounts'

const api = vi.hoisted(() => ({ status: vi.fn(), query: vi.fn(), conversations:vi.fn(), history:vi.fn(),
  createConversation:vi.fn(), converse:vi.fn(), preferences:vi.fn(), savePreferences:vi.fn(),enqueue:vi.fn(),watchTurn:vi.fn() }))
vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ diane: api, refresh: vi.fn() }) }))
const source = { kind: 'task', record_id: 'task-1', label: '核对收音设备' }
const result = { run_id: 'run-1', status: 'completed', answer: '还有一项任务待完成。', stop_reason: null,
  sources: [source], tools: [{name:'get_task', status:'success', elapsed_ms:20, source}],
  usage: { elapsed_ms:2000, model_ms:1980, tool_ms:20, input_tokens:80, output_tokens:20, total_tokens:100 } }
beforeEach(() => {
  vi.resetAllMocks()
  api.status.mockResolvedValue({ enabled:true, mode:'read_only', timeout_seconds:60 })
  api.query.mockResolvedValue(result)
  api.conversations.mockResolvedValue([])
  api.createConversation.mockResolvedValue({id:'conversation-1',title:'新对话',created_at:'',updated_at:''})
  api.history.mockResolvedValue({conversation:{id:'conversation-1',title:'新对话'},turns:[],has_earlier:false})
  api.converse.mockResolvedValue({id:'turn-1',ordinal:1,question:'还有什么没做完？',status:'completed',result,created_at:''})
  api.preferences.mockResolvedValue({response_style:'concise',focus:'general'})
  api.watchTurn.mockReturnValue(vi.fn())
})
function start() {
  const navigate = vi.fn()
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0}}})}><DianeLauncher crewId="crew-1" userId="user-1" crewName="寂静剧组" onSource={navigate} /></QueryClientProvider>)
  return navigate
}

test('disabled Diane exposes no usable launcher', async () => {
  api.status.mockResolvedValue({ enabled:false, mode:'read_only', timeout_seconds:60 })
  start()
  await waitFor(() => expect(api.status).toHaveBeenCalled())
  expect(screen.queryByRole('button',{name:'Diane'})).toBeNull()
  expect(api.query).not.toHaveBeenCalled()
})

test('a query uses the selected crew and renders real evidence and usage', async () => {
  const navigate = start()
  fireEvent.click(await screen.findByRole('button',{name:'Diane'}))
  await waitFor(()=>expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(false))
  fireEvent.change(screen.getByLabelText('想了解什么？'),{target:{value:'还有什么没做完？'}})
  fireEvent.click(screen.getByRole('button',{name:'查询剧组资料'}))
  expect(await screen.findByText('还有一项任务待完成。')).toBeTruthy()
  expect(api.converse).toHaveBeenCalledExactlyOnceWith('crew-1','conversation-1',{question:'还有什么没做完？',turn_id:expect.any(String)},60)
  expect(screen.getByText(/2.0 秒 · 100 tokens/)).toBeTruthy()
  fireEvent.click(screen.getByText('查看依据 ↗'))
  fireEvent.click(screen.getByRole('button',{name:'核对收音设备 ↗'}))
  expect(navigate).toHaveBeenCalledWith(source)
})

test('unknown usage is not displayed as zero and non-completion is visible', async () => {
  api.query.mockResolvedValue({...result,status:'timed_out',answer:'查询超时。',stop_reason:'timeout',
    usage:{...result.usage,input_tokens:null,output_tokens:null,total_tokens:null}})
  api.converse.mockResolvedValue({id:'turn-1',ordinal:1,question:'查询筹备进展',status:'failed',
    result:{...result,status:'timed_out',answer:'查询超时。',usage:{...result.usage,input_tokens:null,output_tokens:null,total_tokens:null}}})
  start(); fireEvent.click(await screen.findByRole('button',{name:'Diane'}))
  await waitFor(()=>expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(false))
  fireEvent.change(screen.getByLabelText('想了解什么？'),{target:{value:'查询筹备进展'}})
  fireEvent.click(screen.getByRole('button',{name:'查询剧组资料'}))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent','查询超时。')
  expect(screen.getByText(/token 用量未完整返回/)).toBeTruthy()
})


test('closing folds the non-modal panel and keeps the current question',async()=>{
  start(); const trigger=await screen.findByRole('button',{name:'Diane'})
  fireEvent.click(trigger)
  expect(screen.getByRole('dialog',{name:'Diane聊天'}).getAttribute('aria-modal')).toBe('false')
  fireEvent.change(screen.getByLabelText('想了解什么？'),{target:{value:'保留这段问题'}})
  fireEvent.click(screen.getByRole('button',{name:'收起Diane'}))
  expect(screen.queryByRole('dialog',{name:'Diane聊天'})).toBeNull()
  fireEvent.click(trigger)
  expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).value).toBe('保留这段问题')
  expect(api.query).not.toHaveBeenCalled()
})

test('restores a saved conversation and keeps prior turns when following up',async()=>{
  api.conversations.mockResolvedValue([{id:'saved-1',title:'收音准备'}])
  api.history.mockResolvedValue({conversation:{id:'saved-1',title:'收音准备'},turns:[
    {id:'previous',ordinal:1,question:'昨天的问题',status:'completed',result:{...result,answer:'上次的回答'}}],has_earlier:false})
  api.converse.mockResolvedValue({id:'followup',ordinal:2,question:'接着说',status:'completed',result})
  start();fireEvent.click(await screen.findByRole('button',{name:'Diane'}))
  expect(await screen.findByText('上次的回答')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('想了解什么？'),{target:{value:'接着说'}})
  fireEvent.click(screen.getByRole('button',{name:'查询剧组资料'}))
  expect(await screen.findByText('还有一项任务待完成。')).toBeTruthy()
  expect(screen.getByText('上次的回答')).toBeTruthy()
  expect(api.createConversation).not.toHaveBeenCalled()
  expect(api.converse).toHaveBeenCalledWith('crew-1','saved-1',expect.objectContaining({question:'接着说'}),60)
})

test('background chat subscribes to progress and reconnects after folding without resubmitting',async()=>{
  api.status.mockResolvedValue({enabled:true,mode:'queries_and_task_proposals',execution_mode:'background',timeout_seconds:60})
  const queued={id:'queued-1',ordinal:1,question:'后台查询',status:'queued',phase:'queued',progress_version:1,result:null,created_at:''}
  api.enqueue.mockResolvedValue(queued)
  const closeStream=vi.fn()
  api.watchTurn.mockReturnValue(closeStream)
  start();fireEvent.click(await screen.findByRole('button',{name:'Diane'}))
  await waitFor(()=>expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(false))
  fireEvent.change(screen.getByLabelText('想了解什么？'),{target:{value:'后台查询'}})
  fireEvent.click(screen.getByRole('button',{name:'查询剧组资料'}))
  expect(await screen.findByText('Diane · 排队中…')).toBeTruthy()
  await waitFor(()=>expect(api.watchTurn).toHaveBeenCalledTimes(1))
  api.history.mockResolvedValue({conversation:{id:'conversation-1',title:'后台查询'},turns:[queued],has_earlier:false})
  fireEvent.click(screen.getByRole('button',{name:'收起Diane'}))
  expect(closeStream).toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button',{name:'Diane'}))
  await waitFor(()=>expect(api.watchTurn).toHaveBeenCalledTimes(2))
  const onTurn=api.watchTurn.mock.calls[1][3]
  const {act}=await import('@testing-library/react')
  act(()=>onTurn({...queued,status:'completed',phase:'completed',progress_version:5,result}))
  expect(await screen.findByText('还有一项任务待完成。')).toBeTruthy()
  expect(api.enqueue).toHaveBeenCalledTimes(1)
  expect(api.converse).not.toHaveBeenCalled()
})

test('failed runs without a model result show a failure and diagnostic identifier',async()=>{
  api.conversations.mockResolvedValue([{id:'saved-1',title:'后台故障'}])
  api.history.mockResolvedValue({conversation:{id:'saved-1',title:'后台故障'},turns:[
    {id:'failed-run-1',ordinal:1,question:'团队人数',status:'failed',phase:'execution_error',
      progress_version:4,result:null}],has_earlier:false})
  start();fireEvent.click(await screen.findByRole('button',{name:'Diane'}))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent',expect.stringContaining('Diane 执行失败'))
  expect(screen.getByText('查询标识：failed-run-1')).toBeTruthy()
  expect(screen.queryByText('上次执行未完成，可以重新提问。')).toBeNull()
  expect(api.enqueue).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: '编辑后重新提问' }))
  expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).value).toBe('团队人数')
  expect(api.converse).not.toHaveBeenCalled()
})

test('crew directory evidence can navigate to the member page',async()=>{
  const members={kind:'members',record_id:null,label:'当前剧组成员'}
  api.converse.mockResolvedValue({id:'turn-1',ordinal:1,question:'剧组人数',status:'completed',
    result:{...result,answer:'当前剧组有7名成员。',sources:[members]}})
  const navigate=start();fireEvent.click(await screen.findByRole('button',{name:'Diane'}))
  await waitFor(()=>expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(false))
  fireEvent.change(screen.getByLabelText('想了解什么？'),{target:{value:'剧组人数'}})
  fireEvent.click(screen.getByRole('button',{name:'查询剧组资料'}))
  await screen.findByText('当前剧组有7名成员。')
  fireEvent.click(screen.getByText('查看依据 ↗'))
  fireEvent.click(screen.getByRole('button',{name:'当前剧组成员 ↗'}))
  expect(navigate).toHaveBeenCalledWith(members)
})

test('background completion preserves the reading position until the user asks for the latest message', async () => {
  api.status.mockResolvedValue({ enabled: true, mode: 'read_only', execution_mode: 'background', timeout_seconds: 60 })
  api.conversations.mockResolvedValue([{ id: 'saved-1', title: '筹备检查' }])
  const running = { id: 'queued-1', ordinal: 1, question: '检查筹备', status: 'running', phase: 'tools', progress_version: 2, result: null }
  api.history.mockResolvedValue({ conversation: { id: 'saved-1', title: '筹备检查' }, turns: [running], has_earlier: false })
  start()
  fireEvent.click(await screen.findByRole('button', { name: 'Diane' }))
  await waitFor(() => expect(api.watchTurn).toHaveBeenCalledTimes(1))
  const feed = screen.getByRole('log', { name: '当前对话' })
  Object.defineProperties(feed, {
    scrollHeight: { configurable: true, value: 1000 },
    clientHeight: { configurable: true, value: 200 },
  })
  feed.scrollTop = 100
  fireEvent.scroll(feed)
  act(() => api.watchTurn.mock.calls[0][3]({ ...running, status: 'completed', progress_version: 3, result }))
  expect(feed.scrollTop).toBe(100)
  fireEvent.click(screen.getByRole('button', { name: '查看最新消息 ↓' }))
  expect(feed.scrollTop).toBe(1000)
})

test('prepending earlier messages preserves the visible history position', async () => {
  api.conversations.mockResolvedValue([{ id: 'saved-1', title: '筹备检查' }])
  const current = { id: 'current', ordinal: 2, question: '当前问题', status: 'completed', result }
  api.history.mockResolvedValueOnce({ conversation: { id: 'saved-1', title: '筹备检查' }, turns: [current], has_earlier: true })
  start()
  fireEvent.click(await screen.findByRole('button', { name: 'Diane' }))
  await screen.findByText('当前问题')
  const feed = screen.getByRole('log', { name: '当前对话' })
  Object.defineProperties(feed, {
    scrollHeight: { configurable: true, get: () => feed.querySelectorAll('.diane-exchange').length * 400 },
    clientHeight: { configurable: true, value: 200 },
  })
  feed.scrollTop = 20
  fireEvent.scroll(feed)
  api.history.mockResolvedValueOnce({ turns: [{ ...current, id: 'earlier', ordinal: 1, question: '更早问题' }], has_earlier: false })
  fireEvent.click(screen.getByRole('button', { name: '加载更早消息 ↑' }))
  await screen.findByText('更早问题')
  expect(feed.scrollTop).toBe(420)
  expect(api.history).toHaveBeenLastCalledWith('crew-1', 'saved-1', undefined, 2)
})

test.each(['synchronous', 'background'])('%s retries preserve the original query ID through connection loss and rate limiting', async mode => {
  api.status.mockResolvedValue({ enabled: true, mode: 'read_only', execution_mode: mode, timeout_seconds: 60 })
  const send = mode === 'background' ? api.enqueue : api.converse
  send.mockRejectedValueOnce(new AccountError('NETWORK_UNCONFIRMED'))
    .mockRejectedValueOnce(new AccountError('DIANE_BUSY', 429))
    .mockImplementation(async (_crew, _conversation, body) => ({
      id: body.turn_id, ordinal: 1, question: body.question, status: 'completed', result,
    }))
  start()
  fireEvent.click(await screen.findByRole('button', { name: 'Diane' }))
  await waitFor(() => expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(false))
  fireEvent.change(screen.getByLabelText('想了解什么？'), { target: { value: '团队人数' } })
  fireEvent.click(screen.getByRole('button', { name: '查询剧组资料' }))
  const retry = await screen.findByRole('button', { name: '重试原请求' })
  await waitFor(() => expect((retry as HTMLButtonElement).disabled).toBe(false))
  expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(true)
  expect((screen.getByRole('button', { name: '新对话 ＋' }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(retry)
  await screen.findByText('Diane 正在处理其他查询，请稍后再试。')
  await waitFor(() => expect((retry as HTMLButtonElement).disabled).toBe(false))
  fireEvent.click(retry)
  await screen.findByText('还有一项任务待完成。')
  expect(send).toHaveBeenCalledTimes(3)
  expect(send.mock.calls[1]).toEqual(send.mock.calls[0])
  expect(send.mock.calls[2]).toEqual(send.mock.calls[0])
  expect(api.createConversation).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('button', { name: '重试原请求' })).toBeNull()
  expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(false)
})

test('refreshing an accepted query after connection loss restores the result without a second submission', async () => {
  api.converse.mockRejectedValueOnce(new AccountError('NETWORK_UNCONFIRMED'))
  start()
  fireEvent.click(await screen.findByRole('button', { name: 'Diane' }))
  await waitFor(() => expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).disabled).toBe(false))
  fireEvent.change(screen.getByLabelText('想了解什么？'), { target: { value: '检查筹备' } })
  fireEvent.click(screen.getByRole('button', { name: '查询剧组资料' }))
  await screen.findByRole('button', { name: '重试原请求' })
  const body = api.converse.mock.calls[0][2]
  api.history.mockResolvedValue({ conversation: { id: 'conversation-1', title: '筹备检查' }, has_earlier: false,
    turns: [{ id: body.turn_id, ordinal: 1, question: body.question, status: 'completed', result }] })
  const refresh = screen.getByRole('button', { name: '刷新对话核对' })
  await waitFor(() => expect((refresh as HTMLButtonElement).disabled).toBe(false))
  fireEvent.click(refresh)
  await screen.findByText('还有一项任务待完成。')
  await waitFor(() => expect(screen.queryByRole('button', { name: '重试原请求' })).toBeNull())
  expect(api.converse).toHaveBeenCalledTimes(1)
  expect((screen.getByLabelText('想了解什么？') as HTMLTextAreaElement).value).toBe('')
})
