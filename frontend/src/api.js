export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

const CONTEXT_SCORE_FLOOR = 0.4

async function request(path, options) {
  let response
  try {
    response = await fetch(`/api${path}`, options)
  } catch {
    throw new ApiError('無法連線到後端，請確認 FastAPI 已啟動。')
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = typeof body?.detail === 'string' ? `，${body.detail}` : ''
    throw new ApiError(`請求失敗（HTTP ${response.status}）${detail}`, response.status)
  }

  try {
    return await response.json()
  } catch {
    throw new ApiError('後端回傳格式異常。', response.status)
  }
}

function postJson(path, data) {
  return request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
}

export function uploadDocument(file) {
  const body = new FormData()
  body.append('file', file)
  return request('/documents', { method: 'POST', body })
}

export async function searchDocuments(query) {
  const hits = await postJson('/search', { query, strategy: 'dense', limit: 3 })
  return hits.filter((hit, index) => index === 0 || hit.score >= CONTEXT_SCORE_FLOOR)
}

export function generateAnswer(question, sources) {
  const passages = sources
    .map((source, index) => {
      const text = source.text.replace(/^#{1,6}[ \t]+.*$/gm, '')
        .replaceAll('`', '')
        .replace(/\s+/g, ' ')
        .trim()
      return `[${index + 1}] ${text || source.text}`
    })
    .join('\n')
  const message = [
    'Use the excerpts to answer the question. Mention only facts that directly answer it. Write a brief Traditional Chinese answer and its source number at the end.',
    `Excerpts:\n${passages}`,
    `問題：${question}`,
    '回答：',
  ].join('\n\n')
  return postJson('/chat', { message })
}

export function loadEvaluation() {
  return request('/evaluation')
}
