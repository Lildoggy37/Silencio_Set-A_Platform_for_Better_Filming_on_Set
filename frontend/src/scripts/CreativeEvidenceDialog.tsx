import { Button, Modal } from 'antd'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { CreativeKind } from '../api/creative'
import { useAuth } from '../auth/AuthProvider'
import { ErrorNotice } from '../auth/AccountScreens'
import { useBusinessSession } from '../crews/useBusinessSession'
import { ScenePreparationSummary } from './ScenePreparation'
import { sourceStatuses } from './SourceReviewPanel'

const reviewStatuses = { draft: '草稿', pending_review: '待审核', confirmed: '已确认', rejected: '已退回' }
const times: Record<string, string> = { day: '日景', night: '夜景', other: '其他时段', unknown: '日夜待定' }

export function CreativeEvidenceDialog({ crewId, userId, kind, objectId, onClose, onScript, canReadStoryboards, onStoryboard, onBack }: {
  crewId: string; userId: string; kind: CreativeKind; objectId: string
  onClose: () => void; onScript: (id: string) => void
  canReadStoryboards?: boolean; onStoryboard?: (id: string) => void; onBack?: () => void
}) {
  const { creative } = useAuth()
  const title = kind === 'breakdowns' ? '场戏拆解' : '文字分镜'
  const [selectedSceneId, setSelectedSceneId] = useState<string | null>(null)
  const [showBoards, setShowBoards] = useState(false)
  const [boardPage, setBoardPage] = useState(1)
  const detail = useQuery({
    queryKey: ['crews', userId, crewId, kind, objectId],
    queryFn: () => creative.get(crewId, kind, objectId),
    retry: false,
  })
  const source = useQuery({
    queryKey: ['crews', userId, crewId, 'source-assessment', kind, objectId],
    queryFn: ({ signal }) => creative.sourceAssessment(crewId, kind, objectId, signal),
    enabled: detail.isSuccess,
    retry: false,
  })
  const current = detail.isError ? undefined : detail.data
  const assessment = source.isError ? undefined : source.data
  const scene = current?.items.find(item => item.id === selectedSceneId) ?? current?.items[0]
  const sceneId = kind === 'breakdowns' ? scene?.id : undefined
  const boards = useQuery({
    queryKey: ['crews', userId, crewId, 'storyboards', sceneId, boardPage],
    queryFn: ({ signal }) => creative.list(crewId, 'storyboards', sceneId!, boardPage, signal),
    enabled: !!sceneId && showBoards && !!canReadStoryboards,
    retry: false,
  })
  useBusinessSession(detail.error ?? source.error ?? (showBoards ? boards.error : null))
  const visibleItems = kind === 'breakdowns' ? (scene ? [scene] : []) : current?.items ?? []
  return <Modal title={title} open width={1080} footer={null} onCancel={onClose}>
    <div className="creative-evidence">
      {onBack && <Button type="text" onClick={onBack}>← 返回场戏拆解</Button>}
      <header className="creative-evidence-heading">
        <div>
          <p className="schedule-eyebrow">{kind === 'breakdowns' ? 'SCENE BREAKDOWN' : 'STORYBOARD'}</p>
          <h3>{assessment?.script_title ?? title}{current && <span>第 {current.version_no} 版</span>}</h3>
        </div>
        <Button loading={detail.isFetching || source.isFetching} onClick={() => {
          void detail.refetch()
          if (current) void source.refetch()
        }}>刷新资料</Button>
      </header>
      <ErrorNotice error={detail.error} />
      {detail.isPending && <p role="status">正在读取{title}…</p>}
      {current && <>
        <div className="creative-evidence-status">
          <span className="detail-status">{reviewStatuses[current.review_status]}</span>
          {assessment && <span role={['review_required', 'needs_revision'].includes(assessment.status) ? 'alert' : 'status'}>
            {sourceStatuses[assessment.status]}
          </span>}
          {source.isPending && <span role="status">正在核对资料来源…</span>}
        </div>
        <ErrorNotice error={source.error} />
        {source.isError && <p>当前来源状态未能读取。</p>}
        {assessment && <div className="creative-evidence-source">
          <p>来源剧本第 {assessment.source_script_version_no} 版 · 当前工作稿{assessment.working_script_version_no === null
            ? '未设置' : `第 ${assessment.working_script_version_no} 版`}</p>
          <Button type="text" onClick={() => onScript(assessment.script_id)}>打开剧本资料 ↗</Button>
        </div>}
        {current.items.length === 0 ? <p className="empty-state">此版本尚未填写{kind === 'breakdowns' ? '场戏' : '镜头'}。</p> :
          <div className={kind === 'breakdowns' ? 'creative-evidence-layout' : undefined}>
          {kind === 'breakdowns' && <nav className="creative-scene-directory" aria-label="场戏目录">
            <p>共 {current.items.length} 场</p>
            {current.items.map(item => <button key={item.id} type="button" aria-pressed={scene?.id === item.id} onClick={() => {
              setSelectedSceneId(item.id!); setShowBoards(false); setBoardPage(1)
            }}><span>{item.scene_number}</span><strong>{item.location_text}</strong></button>)}
          </nav>}
          <div className="creative-scene-reading">
          <ol className="creative-evidence-list">
            {visibleItems.map((item, index) => <li key={item.id ?? index}>
              <div className="creative-evidence-index">{kind === 'breakdowns' ? item.scene_number : item.shot_number}</div>
              <article>
                {kind === 'breakdowns' ? <>
                  <h4>{item.location_text}</h4>
                  <p className="caption">{times[item.time_of_day ?? 'unknown']}{' · '}原文段落 {item.source_start}—{item.source_end}</p>
                  {item.production_note && <p className="creative-evidence-text">{item.production_note}</p>}
                  <ScenePreparationSummary characters={item.characters ?? []} needs={item.resource_needs ?? []} />
                </> : <>
                  <h4>{item.shot_size}</h4>
                  <p className="creative-evidence-text">{item.visual_content}</p>
                  <dl className="creative-shot-notes">
                    <div><dt>运镜</dt><dd>{item.camera_movement || '未填写'}</dd></div>
                    <div><dt>对白与声音</dt><dd>{item.dialogue_sound || '未填写'}</dd></div>
                    <div><dt>预计时长</dt><dd>{item.duration_seconds === null || item.duration_seconds === undefined ? '未填写' : `${item.duration_seconds} 秒`}</dd></div>
                  </dl>
                </>}
              </article>
            </li>)}
          </ol>
          {kind === 'breakdowns' && sceneId && canReadStoryboards && onStoryboard && <section className="creative-scene-boards">
            <Button aria-expanded={showBoards} onClick={() => setShowBoards(!showBoards)}>{showBoards ? '收起此场分镜' : '查看此场分镜'}</Button>
            {showBoards && <>
              <ErrorNotice error={boards.error} />
              {boards.isPending && <p role="status">正在读取分镜版本…</p>}
              {!boards.isError && boards.data && <>
                {boards.data.items.length === 0 ? <p>此场尚无分镜版本。</p> : <div className="creative-board-versions">
                  {boards.data.items.map(board => <Button key={board.id} onClick={() => onStoryboard(board.id)}>
                    分镜第 {board.version_no} 版 · {reviewStatuses[board.review_status]} ↗
                  </Button>)}
                </div>}
                {boards.data.total > 20 && <div className="list-pagination">
                  <Button disabled={boardPage === 1 || boards.isFetching} onClick={() => setBoardPage(boardPage - 1)}>上一页分镜</Button>
                  <Button disabled={boardPage * 20 >= boards.data.total || boards.isFetching} onClick={() => setBoardPage(boardPage + 1)}>下一页分镜</Button>
                </div>}
              </>}
            </>}
          </section>}
          </div>
          </div>}
      </>}
    </div>
  </Modal>
}
