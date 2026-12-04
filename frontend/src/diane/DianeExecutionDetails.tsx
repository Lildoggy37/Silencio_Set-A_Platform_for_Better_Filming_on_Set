import type { DianeResult } from '../api/diane'

const toolStatuses: Record<string, string> = {
  success: '已查询',
  denied: '无权查看',
  invalid: '参数无效',
  too_large: '资料超出单次大小',
  unavailable: '服务暂不可用',
}

export function DianeExecutionDetails({ result }: { result: DianeResult }) {
  const { usage } = result
  return <details className="diane-usage">
    <summary>执行详情</summary>
    <p>{(usage.elapsed_ms / 1000).toFixed(1)} 秒 · {usage.total_tokens === null
      ? 'token 用量未完整返回' : `${usage.total_tokens} tokens`}</p>
    <dl>
      <div><dt>模型耗时</dt><dd>{(usage.model_ms / 1000).toFixed(1)} 秒</dd></div>
      <div><dt>工具耗时</dt><dd>{(usage.tool_ms / 1000).toFixed(1)} 秒</dd></div>
      <div><dt>输入 / 输出 tokens</dt><dd>{usage.input_tokens ?? '未知'} / {usage.output_tokens ?? '未知'}</dd></div>
    </dl>
    {result.tools.length > 0 && <ol className="diane-tool-results" aria-label="本次资料查询">
      {result.tools.map((item, index) => <li key={index}>
        <span>{item.source?.label ?? item.name}</span>
        <span>{toolStatuses[item.status] ?? '未能查询'} · {(item.elapsed_ms / 1000).toFixed(2)} 秒</span>
      </li>)}
    </ol>}
    <p>查询标识：{result.run_id}</p>
  </details>
}
