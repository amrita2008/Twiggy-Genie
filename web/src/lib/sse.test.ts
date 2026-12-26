import { describe, expect, it } from 'vitest'
import { parseAgentFrame, parseSseFrame, readSseStream } from './sse'
import type { AgentSsePayload } from '../types/api'
import { ApiError } from './api'

function streamFromChunks(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
}

describe('parseSseFrame', () => {
  it('parses id, event and multiline data and ignores comments', () => {
    const frame = parseSseFrame(': heartbeat\r\nevent: order_update\r\nid: 42\r\ndata: line one\r\ndata: line two')
    expect(frame).toEqual({ id: '42', event: 'order_update', data: 'line one\nline two' })
  })

  it('returns null when a frame has no data', () => {
    expect(parseSseFrame(': heartbeat')).toBeNull()
  })

  it('rejects non-JSON agent payloads with a structured error', () => {
    const frame = parseSseFrame('id: 1\ndata: not-json')
    expect(frame).not.toBeNull()
    expect(() => parseAgentFrame(frame!)).toThrow(ApiError)
  })

  it('falls back to the SSE id when event_id is missing', () => {
    const frame = parseSseFrame(
      'id: abc\ndata: {"event":"assistant_delta","data":{"text":"hi"}}',
    )
    const payload = parseAgentFrame(frame!) as AgentSsePayload
    expect(payload.event_id).toBe('abc')
  })
})

describe('readSseStream', () => {
  it('preserves event order across split chunks and CRLF boundaries', async () => {
    const first = 'id: e1\ndata: {"event":"message_start","event_id":"e1","data":{"conversation_id":"c1"}}\r\n\r\n'
    const second = 'id: e2\ndata: {"event":"assistant_delta","event_id":"e2","data":{"text":"Hel'
    const third = 'lo"}}\n\nid: e3\ndata: {"event":"message_complete","event_id":"e3","data":{"text":"Hello","conversation_id":"c1"}}\n\n'
    const received: AgentSsePayload[] = []
    await readSseStream(streamFromChunks([first, second, third]), (payload) => received.push(payload))
    expect(received.map((item) => item.event)).toEqual([
      'message_start',
      'assistant_delta',
      'message_complete',
    ])
    expect(received[1].data).toEqual({ text: 'Hello' })
  })

  it('throws when the stream ends without any event', async () => {
    await expect(readSseStream(streamFromChunks([]), () => undefined)).rejects.toMatchObject({
      code: 'SSE_INTERRUPTED',
    })
  })
})
