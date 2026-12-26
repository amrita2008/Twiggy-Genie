import { ApiError, apiUrl } from './api'
import type { AgentSsePayload } from '../types/api'

export interface RawSseFrame {
  id: string | null
  event: string | null
  data: string
}

export function parseSseFrame(raw: string): RawSseFrame | null {
  const lines = raw.split(/\r?\n/)
  const dataLines: string[] = []
  let id: string | null = null
  let event: string | null = null
  for (const line of lines) {
    if (!line || line.startsWith(':')) continue
    const separator = line.indexOf(':')
    const field = separator === -1 ? line : line.slice(0, separator)
    let value = separator === -1 ? '' : line.slice(separator + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'data') dataLines.push(value)
    else if (field === 'id') id = value
    else if (field === 'event') event = value
  }
  if (dataLines.length === 0) return null
  return { id, event, data: dataLines.join('\n') }
}

export function parseAgentFrame(frame: RawSseFrame): AgentSsePayload {
  let parsed: unknown
  try {
    parsed = JSON.parse(frame.data)
  } catch {
    throw new ApiError('INVALID_SSE', 'The assistant sent an unreadable response', 0)
  }
  if (
    typeof parsed !== 'object' ||
    parsed === null ||
    typeof (parsed as { event?: unknown }).event !== 'string'
  ) {
    throw new ApiError('INVALID_SSE', 'The assistant sent an unexpected response', 0)
  }
  const payload = parsed as AgentSsePayload
  if (!payload.event_id && frame.id) {
    return { ...payload, event_id: frame.id } as AgentSsePayload
  }
  return payload
}

export async function readSseStream(
  body: ReadableStream<Uint8Array>,
  onPayload: (payload: AgentSsePayload) => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let sawEvent = false
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      for (;;) {
        const match = /\r?\n\r?\n/.exec(buffer)
        if (!match || match.index === undefined) break
        const raw = buffer.slice(0, match.index)
        buffer = buffer.slice(match.index + match[0].length)
        const frame = parseSseFrame(raw)
        if (!frame) continue
        onPayload(parseAgentFrame(frame))
        sawEvent = true
      }
    }
    buffer += decoder.decode()
    const tail = parseSseFrame(buffer)
    if (tail) {
      onPayload(parseAgentFrame(tail))
      sawEvent = true
    }
    if (!sawEvent) {
      throw new ApiError('SSE_INTERRUPTED', 'The assistant response ended unexpectedly', 0)
    }
  } finally {
    reader.releaseLock()
  }
}

export interface StreamAgentOptions {
  signal?: AbortSignal
  onPayload: (payload: AgentSsePayload) => void
}

export async function streamAgentMessage(
  conversationId: string,
  payload: { message: string; client_message_id: string },
  options: StreamAgentOptions,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(
      apiUrl(`/api/agent/conversations/${encodeURIComponent(conversationId)}/stream`),
      {
        method: 'POST',
        credentials: 'include',
        headers: {
          Accept: 'text/event-stream',
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
        signal: options.signal,
      },
    )
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('NETWORK', 'Could not reach the server', 0)
  }
  if (!response.ok) {
    let code = `HTTP_${response.status}`
    let message = 'The assistant request failed'
    try {
      const body = (await response.json()) as {
        error?: { code?: string; message?: string }
      }
      if (body.error?.code) code = body.error.code
      if (body.error?.message) message = body.error.message
    } catch {
      // Keep the generic message when the error body is not JSON.
    }
    throw new ApiError(code, message, response.status)
  }
  if (!response.body) {
    throw new ApiError('SSE_UNAVAILABLE', 'Streaming is not available in this browser', 0)
  }
  await readSseStream(response.body, options.onPayload)
}
