import { useState } from 'react'
import { Button, Input, Modal } from 'antd'
import type { CreativeGeneration, CreativeItem, CreativeKind } from '../api/creative'
import { useAuth } from '../auth/AuthProvider'
import { ErrorNotice } from '../auth/AccountScreens'
import { useBusinessSession } from '../crews/useBusinessSession'
import { DianeExecutionDetails } from '../diane/DianeExecutionDetails'

export function CreativeGenerator({ crewId, sourceId, kind, onClose, onApply, existingCount = 0, nextParagraph }: {
  crewId: string; sourceId: string; kind: CreativeKind; onClose: () => void
  onApply: (items: CreativeItem[], append?: boolean) => void; existingCount?: number; nextParagraph?: number
}) {
  const { creative } = useAuth()
  const [requirements, setRequirements] = useState('')
  const [start, setStart] = useState(1)
  const [end, setEnd] = useState(50)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [result, setResult] = useState<CreativeGeneration | null>(null)
  useBusinessSession(error)
  const title = kind === 'breakdowns' ? '场戏拆解' : '文字分镜'
  async function generate() {
    setPending(true); setError(null); setResult(null)
    try {
      setResult(await creative.generate(crewId, kind, {
        source_id: sourceId, requirements, source_start: start, source_end: end,
      }))
    } catch (failure) { setError(failure) }
    finally { setPending(false) }
  }
  return <Modal className="diane-creative-dialog" title={<span className="diane-creative-title"><span aria-hidden="true">✦</span><strong>Diane</strong><span>AI 创作助手 / {title}</span></span>} open width={900} footer={null} onCancel={onClose}
    closable={!pending} keyboard={!pending} mask={{ closable: !pending }}>
    <form className="role-editor" onSubmit={event => { event.preventDefault(); void generate() }}>
      <div className="diane-creative-intro"><p className="schedule-eyebrow">CREATE WITH DIANE</p><h3>{kind === 'breakdowns' ? '把剧本变成拍摄准备。' : '一起构思这场戏。'}</h3><p>告诉 Diane 你的要求，生成后预览、采纳与编辑。保存后才会成为剧组资料。</p></div>
      <fieldset className="creative-generation-fields" disabled={pending}>
        {kind === 'breakdowns' && <div className="resource-time-grid">
          <label>原文起始段落<Input type="number" required min={1} max={100000} value={start}
            onChange={event => setStart(Number(event.target.value))} /></label>
          <label>原文结束段落<Input type="number" required min={start} max={Math.min(100000, start + 199)} value={end}
            onChange={event => setEnd(Number(event.target.value))} /></label>
        </div>}
        {kind === 'breakdowns' && nextParagraph && nextParagraph <= 100000 && <Button onClick={() => {
          setStart(nextParagraph); setEnd(Math.min(100000, nextParagraph + 49))
        }}>从第 {nextParagraph} 段继续</Button>}
        <label>创作要求<Input.TextArea maxLength={2000} rows={3} value={requirements}
          placeholder={kind === 'breakdowns' ? '例如：按实际拍摄地点拆分，标出人物和关键道具。' : '例如：学生短片，单机拍摄，优先自然光，避免复杂运镜。'}
          onChange={event => setRequirements(event.target.value)} /></label>
      </fieldset>
      <Button className="diane-generate-button" htmlType="submit" loading={pending}><span aria-hidden="true">✦</span> {result ? '请 Diane 重新生成' : '请 Diane 生成草稿'}</Button>
      {pending && <p role="status">Diane 正在阅读原文并生成草稿…</p>}
      <ErrorNotice error={error} />
    </form>
    {result && <div className="creative-generation-preview">
      <p role={result.run.status === 'completed' ? 'status' : 'alert'}>{result.run.answer}</p>
      {kind === 'breakdowns' && !!result.basis?.unreferenced_paragraphs?.length && <p role="alert">
        本批未引用的原文段落：{result.basis.unreferenced_paragraphs.join('、')}。请核对是否需要补充场戏。
      </p>}
      {kind === 'storyboards' && result.basis && <details className="creative-generation-basis">
        <summary>查看本次参考条件</summary>
        {result.basis.conditions_changed && <p role="alert">生成期间筹备条件发生了变化，请核对资源页面后再采纳这些建议。</p>}
        <p>人物：{result.basis.characters.join('、') || '尚未登记'}</p>
        <p>场戏资源需求：{result.basis.resource_needs.map(need => `${need.name} ${need.quantity}${need.unit}`).join('、') || '尚未登记'}</p>
        {result.basis.resource_conditions_status === 'permission_denied' && <p>当前无权读取关联资源的实时资料，建议中仍需核实设备及场地条件。</p>}
        {result.basis.resource_conditions_status === 'no_linked_resources' && <p>场戏需求尚未关联具体资源。</p>}
        {result.basis.missing_resource_count > 0 && <p>有 {result.basis.missing_resource_count} 项关联资源资料未读取到。</p>}
        {result.basis.resource_conditions.map((resource, index) => <div key={index}>
          <p><strong>{resource.name}</strong> · {resource.status === 'available' ? '登记有效' : '已停用'}
            {' · '}登记数量 {resource.registered_quantity} {resource.unit}</p>
          {resource.description && <p className="creative-evidence-text">{resource.description}</p>}
          {resource.type === 'location' && <p className="creative-evidence-text">场地限制：{resource.shooting_constraints || '尚未登记'}</p>}
        </div>)}
        <p>预约时段和实物借还情况需在资源页面核对。</p>
      </details>}
      <ol className="creative-evidence-list">{result.items.map((item, index) => <li key={index}>
        <div className="creative-evidence-index">{kind === 'breakdowns' ? item.scene_number : item.shot_number}</div>
        <article>{kind === 'breakdowns' ? <>
          <h4>{item.location_text}</h4><p>原文段落 {item.source_start}—{item.source_end}</p>
          <p className="creative-evidence-text">{item.production_note}</p>
          <p>人物：{item.characters?.map(person => person.name).join('、') || '未识别'}</p>
          <p>资源建议：{item.resource_needs?.map(need => `${need.name} ${need.quantity}${need.unit}`).join('、') || '未列出'}</p>
        </> : <>
          <h4>{item.shot_size}</h4><p className="creative-evidence-text">{item.visual_content}</p>
          <p className="creative-evidence-text">运镜：{item.camera_movement || '未填写'}</p>
          <p className="creative-evidence-text">对白与声音：{item.dialogue_sound || '未填写'}</p>
          <p>估计时长：{item.duration_seconds === null || item.duration_seconds === undefined ? '未估计' : `${item.duration_seconds} 秒`}</p>
        </>}</article>
      </li>)}</ol>
      {result.items.length > 0 && <div className="member-actions">
        <Button type="primary" disabled={pending} onClick={() => onApply(result.items)}>采纳到编辑区</Button>
        {existingCount > 0 && <Button disabled={pending || existingCount + result.items.length > 100}
          onClick={() => onApply(result.items, true)}>追加到现有内容</Button>}
        {existingCount > 0 && <p className="caption">追加会保留现有 {existingCount} 条，为新增条目分配编号；每版最多100条。</p>}
      </div>}
      <DianeExecutionDetails result={result.run} />
    </div>}
  </Modal>
}
