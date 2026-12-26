import { vi } from 'vitest'

export interface MockRequest {
  method: string
  pathname: string
  search: string
  url: string
  body: unknown
  headers: Record<string, string>
}

export interface MockResult {
  status?: number
  body?: unknown
  stream?: string
  headers?: Record<string, string>
  networkError?: boolean
}

export type MockHandler = (request: MockRequest) => MockResult | Promise<MockResult>

export interface MockRoute {
  method?: string
  path: string | RegExp | ((request: MockRequest) => boolean)
  handler: MockHandler | MockResult
}

export function json(body: unknown, status = 200): MockResult {
  return { status, body }
}

export function errorEnvelope(
  code: string,
  message: string,
  status: number,
  details: Record<string, unknown> = {},
): MockResult {
  return { status, body: { error: { code, message, details } } }
}

export interface SseInput {
  event: string
  data: unknown
  event_id?: string
}

export function sse(events: SseInput[]): MockResult {
  const text = events
    .map((item, index) => {
      const eventId = item.event_id ?? `evt-${index + 1}`
      return `id: ${eventId}\ndata: ${JSON.stringify({
        event: item.event,
        event_id: eventId,
        data: item.data,
      })}\n\n`
    })
    .join('')
  return { status: 200, stream: text, headers: { 'Content-Type': 'text/event-stream' } }
}

function formatHandler(handler: MockHandler | MockResult): MockHandler {
  return typeof handler === 'function' ? handler : () => handler
}

function matches(route: MockRoute, method: string, request: MockRequest): boolean {
  if (route.method && route.method.toUpperCase() !== method) return false
  const fullPath = `${request.pathname}${request.search}`
  if (typeof route.path === 'string') return fullPath === route.path
  if (route.path instanceof RegExp) return route.path.test(fullPath)
  return route.path(request)
}

export function createFetchMock(routes: MockRoute[]) {
  const calls: MockRequest[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
    const parsed = new URL(url, 'http://localhost')
    const method = (init?.method ?? 'GET').toUpperCase()
    const headers: Record<string, string> = {}
    if (init?.headers) {
      const entries =
        init.headers instanceof Headers
          ? Array.from(init.headers.entries())
          : Array.isArray(init.headers)
            ? init.headers
            : Object.entries(init.headers as Record<string, string>)
      for (const [key, value] of entries) headers[key.toLowerCase()] = String(value)
    }
    let body: unknown = undefined
    if (typeof init?.body === 'string') {
      try {
        body = JSON.parse(init.body)
      } catch {
        body = init.body
      }
    }
    const request: MockRequest = {
      method,
      pathname: parsed.pathname,
      search: parsed.search,
      url,
      body,
      headers,
    }
    calls.push(request)

    for (const route of routes) {
      if (matches(route, method, request)) {
        const result = await formatHandler(route.handler)(request)
        if (result.networkError) throw new TypeError('Network request failed')
        const status = result.status ?? 200
        const responseHeaders = { 'Content-Type': 'application/json', ...result.headers }
        if (result.stream !== undefined) {
          return new Response(result.stream, { status, headers: responseHeaders })
        }
        return new Response(result.body === undefined ? null : JSON.stringify(result.body), {
          status,
          headers: responseHeaders,
        })
      }
    }
    return new Response(
      JSON.stringify({
        error: {
          code: 'NOT_FOUND',
          message: `No mock for ${method} ${parsed.pathname}${parsed.search}`,
          details: {},
        },
      }),
      { status: 404, headers: { 'Content-Type': 'application/json' } },
    )
  })
  return { fetchMock, calls }
}
