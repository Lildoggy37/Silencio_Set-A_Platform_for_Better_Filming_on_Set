import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useLayoutEffect } from 'react'

export default function DianeAnswer({ answer, failed, onRendered }: { answer: string; failed: boolean; onRendered?: () => void }) {
  useLayoutEffect(() => { onRendered?.() }, [answer, onRendered])
  return <div className="diane-answer-text" role={failed ? 'alert' : undefined}>
    <Markdown remarkPlugins={[remarkGfm]} skipHtml components={{
      img: () => null,
      a: ({ href, children }) => href
        ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
        : <span>{children}</span>,
      table: ({ children }) => <div className="diane-answer-table"><table>{children}</table></div>,
    }}>{answer}</Markdown>
  </div>
}
