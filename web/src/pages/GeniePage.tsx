import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  History,
  LoaderCircle,
  MapPin,
  MessageCircle,
  Plus,
  ReceiptText,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  ShoppingCart,
  Square,
  TriangleAlert,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useCart } from '../context/CartContext'
import { ApiError, agentApi, userFacingError } from '../lib/api'
import {
  assistantErrorCopy,
  friendlyToolError,
  isSafetyCode,
  summarizeToolResult,
  toolLabel,
} from '../lib/agentDisplay'
import { ALLERGEN_LABEL, allergenLabel, dietLabel, formatClock, formatInr } from '../lib/format'
import { streamAgentMessage } from '../lib/sse'
import type {
  AgentApprovalData,
  AgentSsePayload,
  AgentToolResult,
  Cart,
  ConversationHistoryResponse,
  ConversationSummary,
  HistoryMessage,
  RecoveredApproval,
} from '../types/api'
import { ActiveOrderTracker } from '../components/ActiveOrderTracker'
import { VoiceInput } from '../components/VoiceInput'
import { BrandMark } from '../components/Logo'
import { CartPanel } from '../components/CartPanel'
import { Button } from '../components/Button'
import { InlineAlert, ErrorState, Spinner } from '../components/States'
import { OrderStatusBadge } from '../components/OrderStatusBadge'

type ApprovalStatus =
  | 'awaiting'
  | 'approving'
  | 'awaiting_ack'
  | 'acking'
  | 'approved'
  | 'placed'
  | 'expired'
  | 'failed'

interface PendingApproval {
  data: AgentApprovalData | RecoveredApproval
  status: ApprovalStatus
  highValueChecked: boolean
  error: string | null
  orderId: string | null
  orderStatus: string | null
  revision: number
}

interface MessageItem {
  kind: 'message'
  id: string
  role: 'user' | 'assistant'
  text: string
  createdAt?: string
  streaming?: boolean
  note?: string
  turnId?: string
}

interface ToolItem {
  kind: 'tool'
  id: string
  tool: string
  label: string
  status: 'running' | 'done' | 'blocked'
  summary: string
  safety?: boolean
  turnId?: string
}

type TimelineItem = MessageItem | ToolItem

interface StreamErrorState {
  message: string
  retryable: boolean
  retryText?: string
  retryClientMessageId?: string
}

const ACTIVE_APPROVAL_STATUSES: ApprovalStatus[] = [
  'awaiting',
  'approving',
  'awaiting_ack',
  'acking',
  'approved',
]

const SUGGESTIONS = [
  'Find something spicy.',
  'Dinner under ₹300.',
  'Show me vegetarian options.',
  'Find highly rated restaurants.',
  'Something quick for lunch.',
]

function newId(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

function historyToTimeline(response: ConversationHistoryResponse): MessageItem[] {
  const items: MessageItem[] = []
  response.messages.forEach((message: HistoryMessage, index) => {
    const content =
      typeof message.content === 'string'
        ? ({ text: message.content } as Record<string, unknown>)
        : (message.content ?? {})
    const text = typeof content.text === 'string' ? content.text : ''
    if (message.role === 'user' && text) {
      items.push({
        kind: 'message',
        id: `history-${index}-user`,
        role: 'user',
        text,
        createdAt: message.created_at,
      })
    } else if (message.role === 'assistant' && text) {
      const hasError = typeof content.error === 'string' && content.error.length > 0
      items.push({
        kind: 'message',
        id: `history-${index}-assistant`,
        role: 'assistant',
        text,
        createdAt: message.created_at,
        note: hasError ? 'This earlier reply did not finish.' : undefined,
      })
    }
  })
  return items
}

function ApprovalSummary({
  approval,
  cart,
  secondsLeft,
}: {
  approval: PendingApproval
  cart: Cart | null
  secondsLeft: number
}) {
  const data = approval.data
  const active = ACTIVE_APPROVAL_STATUSES.includes(approval.status)
  const recovered = approval.data as RecoveredApproval | AgentApprovalData
  const restaurantName =
    (recovered as { restaurant?: { name?: string } | null })?.restaurant?.name ??
    cart?.restaurant?.name ??
    null
  const recoveredItems = (recovered as { items?: Cart['items'] })?.items
  const items = recoveredItems && recoveredItems.length > 0 ? recoveredItems : cart?.items ?? []

  return (
    <div className="mt-3 rounded-xl border border-line bg-cream p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          {restaurantName ? (
            <p className="font-display text-lg font-semibold">{restaurantName}</p>
          ) : null}
          {active ? (
            <p className="mt-0.5 inline-flex items-center gap-1 text-xs font-semibold text-muted" role="timer">
              <Clock size={13} aria-hidden="true" /> Confirmation expires in {formatClock(secondsLeft)}
            </p>
          ) : null}
        </div>
        {data.total_inr !== null ? (
          <div className="text-right">
            <p className="text-[10px] font-extrabold uppercase tracking-wider text-muted">Total</p>
            <p className="font-display text-2xl font-semibold text-berry">
              {formatInr(data.total_inr)}
            </p>
          </div>
        ) : null}
      </div>

      {items.length > 0 ? (
        <ul className="mt-3 divide-y divide-line rounded-lg border border-line bg-white">
          {items.map((item) => (
            <li key={item.dish_id} className="flex items-start justify-between gap-3 px-3 py-2 text-sm">
              <div>
                <p className="font-semibold">{item.name}</p>
                <p className="text-xs text-muted">
                  {item.qty} × {formatInr(item.unit_price_inr)}
                </p>
              </div>
              <span className="shrink-0 font-bold">{formatInr(item.line_total_inr)}</span>
            </li>
          ))}
        </ul>
      ) : null}

      <div className="mt-3 grid gap-1.5 text-xs text-muted">
        {data.eta_min !== null ? (
          <span className="inline-flex items-center gap-1.5">
            <Clock size={13} aria-hidden="true" /> {data.eta_min} min estimated delivery
          </span>
        ) : null}
        {data.delivery_address ? (
          <span className="inline-flex items-start gap-1.5">
            <MapPin size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{data.delivery_address}</span>
          </span>
        ) : null}
      </div>

      {data.warnings.length > 0 ? (
        <div className="mt-3 space-y-1.5">
          {data.warnings.map((warning) => (
            <InlineAlert key={warning} tone="warning">
              <span className="flex items-start gap-1.5">
                <TriangleAlert size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                <span>{warning}</span>
              </span>
            </InlineAlert>
          ))}
        </div>
      ) : null}

      {data.summary ? (
        <div className="mt-3 border-t border-line pt-3">
          <p className="label">Exact preview from the server</p>
          <p className="whitespace-pre-line text-xs leading-relaxed text-ink">{data.summary}</p>
        </div>
      ) : null}
    </div>
  )
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export function GeniePage() {
  const { profile } = useAuth()
  const { cart, revision, refresh: refreshCart } = useCart()

  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  const [timeline, setTimeline] = useState<TimelineItem[]>([])
  const [pendingApproval, setPendingApproval] = useState<PendingApproval | null>(null)
  const [composer, setComposer] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [streamError, setStreamError] = useState<StreamErrorState | null>(null)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [listError, setListError] = useState<string | null>(null)
  const [loadingConversations, setLoadingConversations] = useState(true)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [creatingConversation, setCreatingConversation] = useState(false)
  const [conversationsRetry, setConversationsRetry] = useState(0)
  const [ordersRefreshKey, setOrdersRefreshKey] = useState(0)
  const [nowTick, setNowTick] = useState(() => Date.now())
  const [showJump, setShowJump] = useState(false)

  const mountedRef = useRef(true)
  const activeIdRef = useRef<string | null>(null)
  const streamingRef = useRef(false)
  const revisionRef = useRef(revision)
  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const nearBottomRef = useRef(true)
  const assistantCounterRef = useRef(0)

  useEffect(() => {
    revisionRef.current = revision
  }, [revision])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      abortRef.current?.abort()
    }
  }, [])

  function setStreamingState(value: boolean) {
    streamingRef.current = value
    setStreaming(value)
  }

  const loadHistory = useCallback(async (id: string) => {
    setLoadingHistory(true)
    setHistoryError(null)
    setPendingApproval(null)
    setStreamError(null)
    try {
      const response = await agentApi.history(id)
      if (!mountedRef.current || activeIdRef.current !== id) return
      setTimeline(historyToTimeline(response))
      nearBottomRef.current = true
      setShowJump(false)
      try {
        const recovery = await agentApi.pendingApproval(id)
        if (!mountedRef.current || activeIdRef.current !== id) return
        const recovered = recovery.approval
        if (!recovered) {
          setPendingApproval(null)
        } else {
          const status =
            recovered.status === 'pending'
              ? recovered.stage === 'awaiting_high_value_ack'
                ? 'awaiting_ack'
                : recovered.stage === 'approved'
                  ? 'approved'
                  : 'awaiting'
              : recovered.status === 'expired'
                ? 'expired'
                : recovered.status === 'used'
                  ? 'placed'
                  : 'failed'
          setPendingApproval({
            data: recovered,
            status,
            highValueChecked:
              recovered.status === 'pending' && recovered.stage === 'awaiting_high_value_ack'
                ? recovered.requires_high_value_ack
                : false,
            error:
              recovered.status === 'expired'
                ? 'This confirmation expired. Ask Genie to preview your cart again.'
                : recovered.status === 'stale'
                  ? 'Your cart changed after the preview. Ask Genie to preview the order again.'
                  : recovered.status === 'invalid'
                    ? 'This order confirmation is no longer available.'
                    : null,
            orderId: recovered.existing_order_id,
            orderStatus: recovered.status === 'used' ? 'PLACED' : null,
            revision: revisionRef.current,
          })
        }
      } catch (caught) {
        if (!mountedRef.current || activeIdRef.current !== id) return
        if (!isAbortError(caught)) {
          // A missing recovery endpoint or 404 means there is no pending approval.
          setPendingApproval(null)
        }
      }
      setLoadingHistory(false)
    } catch (caught) {
      if (!mountedRef.current || activeIdRef.current !== id) return
      if (isAbortError(caught)) return
      setHistoryError(userFacingError(caught))
      setTimeline([])
      setLoadingHistory(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    let cancelled = false
    setLoadingConversations(true)
    setListError(null)
    agentApi
      .listConversations(controller.signal)
      .then((list) => {
        if (cancelled) return
        setConversations(list)
        setLoadingConversations(false)
        if (list.length > 0) {
          if (!activeIdRef.current) {
            activeIdRef.current = list[0].conversation_id
            setActiveConversationId(list[0].conversation_id)
            void loadHistory(list[0].conversation_id)
          }
        } else {
          setTimeline([])
          setLoadingHistory(false)
        }
      })
      .catch((caught) => {
        if (cancelled || isAbortError(caught)) return
        setListError(userFacingError(caught))
        setLoadingConversations(false)
      })
    return () => {
      cancelled = true
      controller.abort()
    }
  }, [conversationsRetry, loadHistory])

  const approvalExpiresAt = pendingApproval
    ? new Date(pendingApproval.data.expires_at).getTime()
    : 0
  const approvalActive = pendingApproval
    ? ACTIVE_APPROVAL_STATUSES.includes(pendingApproval.status)
    : false

  useEffect(() => {
    if (!pendingApproval || !approvalActive) return
    setNowTick(Date.now())
    const timer = window.setInterval(() => setNowTick(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [approvalExpiresAt, approvalActive, pendingApproval])

  useEffect(() => {
    if (!pendingApproval) return
    if (!ACTIVE_APPROVAL_STATUSES.includes(pendingApproval.status)) return
    if (approvalExpiresAt > 0 && nowTick >= approvalExpiresAt) {
      setPendingApproval((current) =>
        current && ACTIVE_APPROVAL_STATUSES.includes(current.status)
          ? {
              ...current,
              status: 'expired',
              error: 'This confirmation expired. Ask Genie to preview your cart again.',
            }
          : current,
      )
    }
  }, [nowTick, approvalExpiresAt, pendingApproval])

  useEffect(() => {
    if (!pendingApproval) return
    if (!ACTIVE_APPROVAL_STATUSES.includes(pendingApproval.status)) return
    if (pendingApproval.revision !== revision) {
      setPendingApproval((current) =>
        current && ACTIVE_APPROVAL_STATUSES.includes(current.status)
          ? {
              ...current,
              status: 'failed',
              error: 'Your cart changed after the preview. Ask Genie to preview the order again.',
            }
          : current,
      )
    }
  }, [revision, pendingApproval])

  const secondsLeft = pendingApproval
    ? Math.max(0, Math.floor((approvalExpiresAt - nowTick) / 1000))
    : 0

  useEffect(() => {
    if (!nearBottomRef.current) return
    const element = scrollRef.current
    if (!element) return
    const reduced =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (typeof element.scrollTo === 'function') {
      try {
        element.scrollTo({ top: element.scrollHeight, behavior: reduced ? 'auto' : 'smooth' })
      } catch {
        element.scrollTop = element.scrollHeight
      }
    } else {
      element.scrollTop = element.scrollHeight
    }
  }, [timeline, streaming, pendingApproval])

  function handleScroll() {
    const element = scrollRef.current
    if (!element) return
    const near =
      element.scrollHeight - element.scrollTop - element.clientHeight < 120
    nearBottomRef.current = near
    setShowJump(!near)
  }

  function scrollToLatest() {
    const element = scrollRef.current
    if (!element) return
    nearBottomRef.current = true
    setShowJump(false)
    if (typeof element.scrollTo === 'function') {
      try {
        element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' })
      } catch {
        element.scrollTop = element.scrollHeight
      }
    } else {
      element.scrollTop = element.scrollHeight
    }
  }

  function resetPendingAfterFailure(message?: string) {
    setPendingApproval((current) => {
      if (!current) return current
      const copy = message ?? 'The request did not finish. Please try again.'
      if (current.status === 'approving') {
        return { ...current, status: 'awaiting', error: copy }
      }
      if (current.status === 'acking') {
        return { ...current, status: 'awaiting_ack', error: copy }
      }
      return current
    })
  }

  function applyPlaceOrderResult(data: AgentToolResult) {
    if (data.tool !== 'place_order') return
    setPendingApproval((current) => {
      if (!current) return current
      if (data.ok) {
        const result = data.result ?? {}
        const orderId = typeof result.id === 'string' ? result.id : null
        const orderStatus = typeof result.status === 'string' ? result.status : null
        return {
          ...current,
          status: 'placed',
          orderId: orderId ?? current.orderId,
          orderStatus: orderStatus ?? 'PLACED',
          error: null,
        }
      }
      const code = data.error?.code ?? 'INTERNAL'
      if (code === 'CONFIRMATION_EXPIRED') {
        return {
          ...current,
          status: 'expired',
          error: 'This confirmation expired. Ask Genie to preview your cart again.',
        }
      }
      if (code === 'HIGH_VALUE_ACK_REQUIRED') {
        return {
          ...current,
          status: current.data.requires_high_value_ack ? 'awaiting_ack' : 'approved',
          error: 'A separate high-value acknowledgement is required before Genie can place this order.',
        }
      }
      if (code === 'PLACE_ORDER_REQUIRES_APPROVAL' || code === 'APPROVAL_CONFIRMATION_MISMATCH') {
        return { ...current, status: 'awaiting', error: friendlyToolError(code) }
      }
      if (
        code === 'CONFIRMATION_CART_CHANGED' ||
        code === 'CONFIRMATION_USED' ||
        code === 'CONFIRMATION_NOT_FOUND'
      ) {
        return { ...current, status: 'failed', error: friendlyToolError(code) }
      }
      return { ...current, status: 'failed', error: friendlyToolError(code) }
    })
    if (data.ok) setOrdersRefreshKey((value) => value + 1)
  }

  async function sendMessage(
    rawText: string,
    options: { retryClientMessageId?: string; retryText?: string } = {},
  ): Promise<void> {
    if (streamingRef.current) return
    const text = (options.retryClientMessageId ? (options.retryText ?? rawText) : rawText).trim()
    if (!text) return
    const clientMessageId = options.retryClientMessageId ?? newId('msg')
    setStreamError(null)
    setStreamingState(true)
    const controller = new AbortController()
    abortRef.current = controller

    let conversationId = activeIdRef.current
    if (!conversationId) {
      try {
        const created = await agentApi.createConversation()
        if (!mountedRef.current) {
          setStreamingState(false)
          return
        }
        conversationId = created.conversation_id
        setConversations((current) => [
          created,
          ...current.filter((item) => item.conversation_id !== created.conversation_id),
        ])
        activeIdRef.current = conversationId
        setActiveConversationId(conversationId)
      } catch (caught) {
        setStreamingState(false)
        setStreamError({
          message: userFacingError(caught),
          retryable: true,
          retryText: text,
          retryClientMessageId: clientMessageId,
        })
        resetPendingAfterFailure()
        abortRef.current = null
        return
      }
    }

    if (!options.retryClientMessageId) {
      const userItem: MessageItem = {
        kind: 'message',
        id: `user-${clientMessageId}`,
        role: 'user',
        text,
        createdAt: new Date().toISOString(),
        turnId: clientMessageId,
      }
      setTimeline((current) => [...current, userItem])
      setComposer('')
    } else {
      setTimeline((current) =>
        current.filter(
          (item) =>
            item.turnId !== clientMessageId ||
            (item.kind === 'message' && item.role === 'user'),
        ),
      )
    }
    nearBottomRef.current = true
    setShowJump(false)

    let completed = false
    let assistantId: string | null = null
    const seenEventIds = new Set<string>()

    const handlePayload = (payload: AgentSsePayload) => {
      if (!mountedRef.current) return
      if (payload.event_id) {
        if (seenEventIds.has(payload.event_id)) return
        seenEventIds.add(payload.event_id)
      }
      switch (payload.event) {
        case 'message_start':
          break
        case 'assistant_delta': {
          const chunk = payload.data.text
          if (!chunk) break
          if (!assistantId) {
            const id = `assistant-${clientMessageId}-${++assistantCounterRef.current}`
            assistantId = id
            setTimeline((current) => [
              ...current,
              {
                kind: 'message',
                id,
                role: 'assistant',
                text: chunk,
                streaming: true,
                turnId: clientMessageId,
              },
            ])
          } else {
            const activeId = assistantId
            setTimeline((current) =>
              current.map((item) =>
                item.kind === 'message' && item.id === activeId
                  ? { ...item, text: item.text + chunk, streaming: true }
                  : item,
              ),
            )
          }
          break
        }
        case 'tool_call': {
          assistantId = null
          setTimeline((current) => [
            ...current.map((item) =>
              item.kind === 'message' && item.streaming ? { ...item, streaming: false } : item,
            ),
            {
              kind: 'tool',
              id: `tool-${payload.event_id}`,
              tool: payload.data.tool,
              label: toolLabel(payload.data.tool),
              status: 'running',
              summary: 'Working…',
              turnId: clientMessageId,
            },
          ])
          break
        }
        case 'tool_result': {
          const data = payload.data
          const tool = data.tool
          const summary = data.ok
            ? summarizeToolResult(tool, data.result)
            : friendlyToolError(data.error?.code ?? 'INTERNAL')
          const safety = !data.ok && isSafetyCode(data.error?.code ?? '')
          const nextStatus = data.ok ? 'done' : 'blocked'
          setTimeline((current) => {
            let matched = false
            const updated = current.map((item) => {
              if (!matched && item.kind === 'tool' && item.tool === tool && item.status === 'running') {
                matched = true
                return {
                  ...item,
                  status: nextStatus as ToolItem['status'],
                  summary,
                  safety,
                }
              }
              return item
            })
            if (matched) return updated
            return [
              ...updated,
              {
                kind: 'tool',
                id: `tool-result-${payload.event_id}`,
                tool,
                label: toolLabel(tool),
                status: nextStatus as ToolItem['status'],
                summary,
                safety,
                turnId: clientMessageId,
              },
            ]
          })
          if (tool === 'place_order') applyPlaceOrderResult(data)
          break
        }
        case 'approval_required': {
          setPendingApproval({
            data: payload.data,
            status: 'awaiting',
            highValueChecked: false,
            error: null,
            orderId: null,
            orderStatus: null,
            revision: revisionRef.current,
          })
          void refreshCart()
          break
        }
        case 'message_complete': {
          completed = true
          const finalText = payload.data.text
          const replyId = assistantId
          setTimeline((current) => {
            if (replyId) {
              return current.map((item) =>
                item.kind === 'message' && item.id === replyId
                  ? { ...item, text: finalText || item.text, streaming: false }
                  : item,
              )
            }
            const hasReply = current.some(
              (item) =>
                item.kind === 'message' &&
                item.role === 'assistant' &&
                item.turnId === clientMessageId &&
                item.text.trim() === finalText.trim(),
            )
            if (finalText && !hasReply) {
              return [
                ...current,
                {
                  kind: 'message',
                  id: `assistant-${clientMessageId}-${++assistantCounterRef.current}`,
                  role: 'assistant',
                  text: finalText,
                  streaming: false,
                  turnId: clientMessageId,
                },
              ]
            }
            return current.map((item) =>
              item.kind === 'message' && item.streaming ? { ...item, streaming: false } : item,
            )
          })
          assistantId = null
          setPendingApproval((current) => {
            if (!current) return current
            if (current.status === 'approving') {
              return {
                ...current,
                status: current.data.requires_high_value_ack ? 'awaiting_ack' : 'approved',
                error: null,
              }
            }
            if (current.status === 'acking') {
              return { ...current, status: 'approved', error: null }
            }
            return current
          })
          break
        }
        case 'error': {
          completed = true
          setStreamError({
            message: assistantErrorCopy(payload.data.code, payload.data.message),
            retryable: false,
          })
          setTimeline((current) =>
            current.map((item) =>
              item.kind === 'message' && item.streaming ? { ...item, streaming: false } : item,
            ),
          )
          resetPendingAfterFailure('The last request did not finish. Please check the conversation.')
          break
        }
      }
    }

    try {
      await streamAgentMessage(
        conversationId,
        { message: text, client_message_id: clientMessageId },
        { signal: controller.signal, onPayload: handlePayload },
      )
      if (!mountedRef.current) return
      if (!completed) {
        setStreamError({
          message: assistantErrorCopy('SSE_INTERRUPTED'),
          retryable: true,
          retryText: text,
          retryClientMessageId: clientMessageId,
        })
      }
    } catch (caught) {
      if (!mountedRef.current) return
      if (isAbortError(caught)) {
        setStreamError({
          message:
            'The response was stopped. Check your cart or orders before you start a new request.',
          retryable: false,
        })
        resetPendingAfterFailure('The request was stopped before confirmation. Check the conversation.')
      } else if (caught instanceof ApiError) {
        const retryable =
          caught.code === 'NETWORK' ||
          caught.code === 'SSE_INTERRUPTED' ||
          caught.code === 'SSE_UNAVAILABLE'
        setStreamError({
          message: assistantErrorCopy(caught.code, caught.message),
          retryable,
          retryText: text,
          retryClientMessageId: clientMessageId,
        })
        resetPendingAfterFailure()
      } else {
        setStreamError({
          message: assistantErrorCopy('INTERNAL'),
          retryable: true,
          retryText: text,
          retryClientMessageId: clientMessageId,
        })
        resetPendingAfterFailure()
      }
    } finally {
      if (mountedRef.current) {
        setStreamingState(false)
        setTimeline((current) =>
          current.map((item) =>
            item.kind === 'message' && item.streaming ? { ...item, streaming: false } : item,
          ),
        )
        void refreshCart()
      }
      abortRef.current = null
    }
  }

  async function selectConversation(id: string) {
    if (streamingRef.current || id === activeIdRef.current) return
    activeIdRef.current = id
    setActiveConversationId(id)
    await loadHistory(id)
  }

  async function startNewConversation() {
    if (streamingRef.current) return
    setCreatingConversation(true)
    setStreamError(null)
    setHistoryError(null)
    try {
      const created = await agentApi.createConversation()
      if (!mountedRef.current) return
      setConversations((current) => [
        created,
        ...current.filter((item) => item.conversation_id !== created.conversation_id),
      ])
      activeIdRef.current = created.conversation_id
      setActiveConversationId(created.conversation_id)
      setTimeline([])
      setPendingApproval(null)
      setComposer('')
      nearBottomRef.current = true
      setShowJump(false)
      window.setTimeout(() => composerRef.current?.focus(), 0)
    } catch (caught) {
      setStreamError({ message: userFacingError(caught), retryable: false })
    } finally {
      setCreatingConversation(false)
    }
  }

  function stopStream() {
    abortRef.current?.abort()
  }

  function submitComposer(event: FormEvent) {
    event.preventDefault()
    if (streamingRef.current) return
    const text = composer.trim()
    if (!text) return
    void sendMessage(text)
  }

  function onComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      if (event.currentTarget.value.trim() && !streamingRef.current) {
        event.preventDefault()
        void sendMessage(composer)
      }
    }
  }

  function approveOrder() {
    if (!pendingApproval || streamingRef.current) return
    setPendingApproval((current) =>
      current ? { ...current, status: 'approving', error: null } : current,
    )
    void sendMessage('Yes, I approve this order.')
  }

  function acknowledgeHighValue() {
    if (!pendingApproval || streamingRef.current || !pendingApproval.highValueChecked) return
    const total = pendingApproval.data.total_inr
    const message =
      total !== null
        ? `Yes, I understand the high value total of ₹${total} and confirm this order.`
        : 'Yes, I understand the high value total and confirm this order.'
    setPendingApproval((current) =>
      current ? { ...current, status: 'acking', error: null } : current,
    )
    void sendMessage(message)
  }

  function askToPlace() {
    if (streamingRef.current) return
    void sendMessage('Please place the order now.')
  }

  function askForNewPreview() {
    if (streamingRef.current) return
    void sendMessage('Please preview my order again.')
  }

  const conversationOptions = useMemo(
    () =>
      conversations.map((conversation, index) => ({
        id: conversation.conversation_id,
        label: `Chat ${conversations.length - index}`,
      })),
    [conversations],
  )

  const composerDisabled = loadingConversations || loadingHistory || Boolean(historyError)
  const hasMessages = timeline.length > 0 || pendingApproval !== null

  return (
    <div className="mx-auto max-w-7xl px-4 py-4 sm:px-6 sm:py-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="section-eyebrow">Genie assistant</p>
          <h1 className="mt-1 text-3xl font-semibold sm:text-4xl">
            What are you in the mood for?
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-muted">
            Tell me what you&apos;re in the mood for, and I&apos;ll help you find it. Nothing is
            ordered until you approve it.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {conversationOptions.length > 0 ? (
            <div className="relative">
              <History
                size={14}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                aria-hidden="true"
              />
              <label htmlFor="conversation-select" className="sr-only">
                Conversation history
              </label>
              <select
                id="conversation-select"
                value={activeConversationId ?? ''}
                disabled={streaming}
                onChange={(event) => void selectConversation(event.target.value)}
                className="input min-h-10 appearance-none pl-8 pr-8 text-xs font-semibold"
              >
                {conversationOptions.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
          <Button
            variant="secondary"
            size="sm"
            loading={creatingConversation}
            disabled={streaming}
            onClick={() => void startNewConversation()}
          >
            <Plus size={14} aria-hidden="true" /> New chat
          </Button>
        </div>
      </div>

      {profile ? (
        <div className="mt-3 inline-flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-burgundy/15 bg-ivory/55 px-3 py-1.5 text-[11px] font-medium text-burgundy">
          <ShieldCheck size={13} aria-hidden="true" />
          <span className="font-bold">Genie sees your profile:</span>
          <span>{dietLabel(profile.diet)}</span>
          <span aria-hidden="true">·</span>
          <span>
            {profile.allergens.length > 0
              ? `Allergens: ${profile.allergens.map((token) => ALLERGEN_LABEL[token] ?? allergenLabel(token)).join(', ')}`
              : 'No allergens declared'}
          </span>
          <span aria-hidden="true">·</span>
          <span>{profile.city}</span>
        </div>
      ) : null}

      <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section
          className="card flex h-[calc(100vh-16rem)] min-h-[560px] max-h-[800px] flex-col overflow-hidden"
          aria-label="Genie conversation"
        >
          <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3 sm:px-5">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-berry text-cream">
                <BrandMark size={24} />
              </span>
              <div className="min-w-0">
                <p className="truncate font-display text-lg font-semibold leading-tight">Genie</p>
                <p className="truncate text-[11px] text-muted">
                  {streaming
                    ? 'Working on your request…'
                    : activeConversationId
                      ? 'Conversation saved'
                      : 'New conversation'}
                </p>
              </div>
            </div>
            <span className="hidden items-center gap-1.5 text-[11px] font-semibold text-muted sm:inline-flex">
              <ShieldCheck size={13} className="text-success" aria-hidden="true" /> You approve every
              order
            </span>
          </div>

          <div
            ref={scrollRef}
            onScroll={handleScroll}
            className="relative flex-1 overflow-y-auto bg-cream/40 px-4 py-5 sm:px-6"
            aria-label="Conversation messages"
            aria-live="polite"
          >
            {listError && !activeConversationId ? (
              <ErrorState
                title="Could not load conversations"
                message={listError}
                onRetry={() => setConversationsRetry((value) => value + 1)}
              />
            ) : loadingConversations || loadingHistory ? (
              <Spinner label="Loading conversation" />
            ) : historyError ? (
              <ErrorState
                title="Could not load conversation"
                message={historyError}
                onRetry={() => {
                  if (activeConversationId) void loadHistory(activeConversationId)
                }}
              />
            ) : !hasMessages ? (
              <div className="flex h-full flex-col items-center justify-center py-10 text-center">
                <span className="flex h-12 w-12 items-center justify-center rounded-full bg-berry-soft text-berry">
                  <MessageCircle size={24} aria-hidden="true" />
                </span>
                <h2 className="mt-3 font-display text-2xl font-semibold">Hey! What are we craving today?</h2>
                <p className="mt-1 max-w-md text-sm leading-relaxed text-muted">
                  Tell me what you're in the mood for. I'll help you find something delicious.
                </p>
                <div className="mt-5 flex max-w-lg flex-wrap justify-center gap-2">
                  {SUGGESTIONS.map((suggestion) => (
                    <button
                      key={suggestion}
                      type="button"
                      onClick={() => void sendMessage(suggestion)}
                      className="rounded-lg border border-line bg-white px-3 py-2 text-xs font-semibold text-ink transition hover:border-burgundy/35 hover:bg-ivory/60 hover:text-burgundy"
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                {timeline.map((item) => {
                  if (item.kind === 'message') {
                    if (item.role === 'user') {
                      return (
                        <div key={item.id} className="flex justify-end">
                          <div className="max-w-[86%] rounded-2xl rounded-br-md bg-berry px-4 py-2.5 text-sm leading-relaxed text-white shadow-sm">
                            <p className="whitespace-pre-wrap break-words">{item.text}</p>
                          </div>
                        </div>
                      )
                    }
                    return (
                      <div key={item.id} className="flex items-start gap-2.5">
                        <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-berry text-cream">
                          <BrandMark size={20} />
                        </span>
                        <div className="max-w-[86%] rounded-2xl rounded-tl-md border border-line bg-white px-4 py-2.5 text-sm leading-relaxed shadow-sm">
                          <p className="whitespace-pre-wrap break-words">
                            {item.text}
                            {item.streaming ? (
                              <span
                                className="ml-0.5 inline-block h-3.5 w-1.5 animate-pulse bg-magenta align-middle"
                                aria-hidden="true"
                              />
                            ) : null}
                          </p>
                          {item.note ? (
                            <p className="mt-1 text-[11px] font-medium text-muted">{item.note}</p>
                          ) : null}
                        </div>
                      </div>
                    )
                  }
                  return (
                    <div
                      key={item.id}
                      className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
                        item.status === 'blocked'
                          ? 'border-burgundy-300 bg-ivory/70 text-burgundy'
                          : item.status === 'done'
                            ? 'border-emerald-200 bg-emerald-50/60 text-ink'
                            : 'border-line bg-white text-ink'
                      }`}
                    >
                      <span className="mt-0.5 shrink-0">
                        {item.status === 'running' ? (
                          <LoaderCircle size={14} className="animate-spin text-magenta" aria-hidden="true" />
                        ) : item.status === 'done' ? (
                          <CheckCircle2 size={14} className="text-success" aria-hidden="true" />
                        ) : item.safety ? (
                          <ShieldAlert size={14} className="text-warning" aria-hidden="true" />
                        ) : (
                          <AlertCircle size={14} className="text-warning" aria-hidden="true" />
                        )}
                      </span>
                      <div className="min-w-0">
                        <p className="font-bold">{item.label}</p>
                        <p className="mt-0.5 text-[11px] leading-relaxed text-muted">
                          {item.status === 'blocked' && item.safety
                            ? `Blocked for your safety: ${item.summary}`
                            : item.summary}
                        </p>
                      </div>
                    </div>
                  )
                })}

                {pendingApproval ? (
                  <section
                    className="rounded-2xl border-2 border-burgundy/20 bg-white p-4 shadow-card sm:p-5"
                    aria-label="Order review and approval"
                  >
                    <div className="flex items-center gap-2">
                      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-berry-soft text-berry">
                        {pendingApproval.status === 'placed' ? (
                          <CheckCircle2 size={18} aria-hidden="true" />
                        ) : pendingApproval.status === 'expired' ? (
                          <Clock size={18} aria-hidden="true" />
                        ) : pendingApproval.status === 'failed' ? (
                          <AlertCircle size={18} aria-hidden="true" />
                        ) : (
                          <ReceiptText size={18} aria-hidden="true" />
                        )}
                      </span>
                      <div>
                        <p className="section-eyebrow">Secure order approval</p>
                        <h3 className="font-display text-xl font-semibold leading-tight">
                          {pendingApproval.status === 'placed'
                            ? 'Order placed'
                            : pendingApproval.status === 'expired'
                              ? 'Preview expired'
                              : pendingApproval.status === 'failed'
                                ? 'Order not placed'
                                : pendingApproval.status === 'awaiting_ack'
                                  ? 'One more confirmation needed'
                                  : pendingApproval.status === 'approved'
                                    ? 'Approval received'
                                    : 'Review your order'}
                        </h3>
                      </div>
                    </div>

                    {pendingApproval.status === 'placed' ? (
                      <>
                        <div className="mt-3">
                          <InlineAlert tone="success">
                            The backend confirmed this order. You can follow the delivery status on
                            the order page.
                          </InlineAlert>
                        </div>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          {pendingApproval.orderStatus ? (
                            <OrderStatusBadge status={pendingApproval.orderStatus} />
                          ) : null}
                          {pendingApproval.orderId ? (
                            <Link
                              to={`/orders/${pendingApproval.orderId}`}
                              className="btn-primary btn-sm"
                            >
                              Track order
                            </Link>
                          ) : (
                            <Link to="/orders" className="btn-primary btn-sm">
                              Open orders
                            </Link>
                          )}
                        </div>
                      </>
                    ) : pendingApproval.status === 'expired' ? (
                      <>
                        <div className="mt-3">
                          <InlineAlert tone="error">
                            {pendingApproval.error ??
                              'This confirmation expired. Ask Genie to preview your cart again.'}
                          </InlineAlert>
                        </div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={streaming}
                            onClick={() => askForNewPreview()}
                          >
                            <RefreshCw size={13} aria-hidden="true" /> Ask for a new preview
                          </Button>
                          <Link to="/cart" className="btn-ghost btn-sm">
                            Open cart
                          </Link>
                        </div>
                      </>
                    ) : pendingApproval.status === 'failed' ? (
                      <>
                        <div className="mt-3">
                          <InlineAlert tone="error">
                            {pendingApproval.error ?? 'This order was not placed.'}
                          </InlineAlert>
                        </div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={streaming}
                            onClick={() => askForNewPreview()}
                          >
                            <RefreshCw size={13} aria-hidden="true" /> Ask Genie to preview again
                          </Button>
                          <Link to="/cart" className="btn-ghost btn-sm">
                            Edit cart
                          </Link>
                        </div>
                      </>
                    ) : (
                      <>
                        <ApprovalSummary
                          approval={pendingApproval}
                          cart={cart}
                          secondsLeft={secondsLeft}
                        />

                        {pendingApproval.data.requires_high_value_ack ? (
                          <div className="mt-3 rounded-xl border-2 border-burgundy/50 bg-ivory/80 p-4">
                            <p className="flex items-start gap-1.5 text-sm font-extrabold text-danger">
                              <TriangleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
                              <span>
                                High-value order
                                {pendingApproval.data.total_inr !== null
                                  ? `: ${formatInr(pendingApproval.data.total_inr)}`
                                  : ''}
                              </span>
                            </p>
                            <p className="mt-1 text-xs leading-relaxed text-ink/75">
                              This order needs two separate confirmations. First approve the order.
                              Then tick the separate acknowledgement of the full total. Neither step
                              is preselected.
                            </p>
                          </div>
                        ) : null}

                        {pendingApproval.error ? (
                          <div className="mt-3">
                            <InlineAlert tone="error">{pendingApproval.error}</InlineAlert>
                          </div>
                        ) : null}

                        {pendingApproval.status === 'awaiting' ||
                        pendingApproval.status === 'approving' ? (
                          <div className="mt-4 space-y-2">
                            <p className="text-xs leading-relaxed text-muted">
                              Nothing is placed until you approve. The backend checks your approval,
                              the exact confirmation id, expiry and current cart state.
                            </p>
                            <div className="flex flex-wrap gap-2">
                              <Button
                                loading={pendingApproval.status === 'approving'}
                                disabled={streaming && pendingApproval.status !== 'approving'}
                                onClick={() => approveOrder()}
                              >
                                {pendingApproval.status === 'approving'
                                  ? 'Sending approval…'
                                  : 'Approve order'}
                              </Button>
                              <Link to="/cart" className="btn-secondary">
                                Edit cart
                              </Link>
                            </div>
                          </div>
                        ) : null}

                        {pendingApproval.status === 'awaiting_ack' ||
                        pendingApproval.status === 'acking' ? (
                          <div className="mt-4 space-y-3">
                            <InlineAlert tone="success">
                              First approval received. This is a high-value order, so it needs one
                              more separate confirmation.
                            </InlineAlert>
                            <div className="rounded-xl border border-line bg-cream p-3.5">
                              <label className="flex items-start gap-2.5 text-sm font-semibold">
                                <input
                                  type="checkbox"
                                  className="mt-0.5 h-4 w-4 shrink-0 accent-magenta"
                                  checked={pendingApproval.highValueChecked}
                                  disabled={
                                    streaming || pendingApproval.status === 'acking'
                                  }
                                  onChange={(event) =>
                                    setPendingApproval((current) =>
                                      current
                                        ? { ...current, highValueChecked: event.target.checked }
                                        : current,
                                    )
                                  }
                                />
                                <span>
                                  I understand the total is{' '}
                                  {pendingApproval.data.total_inr !== null
                                    ? formatInr(pendingApproval.data.total_inr)
                                    : 'above the high-value threshold'}
                                  , and I confirm this high-value order.
                                </span>
                              </label>
                              <Button
                                className="mt-3 w-full sm:w-auto"
                                loading={pendingApproval.status === 'acking'}
                                disabled={
                                  !pendingApproval.highValueChecked || streaming
                                }
                                onClick={() => acknowledgeHighValue()}
                              >
                                {pendingApproval.status === 'acking'
                                  ? 'Confirming…'
                                  : 'Confirm high-value order'}
                              </Button>
                            </div>
                            <p className="text-[11px] leading-relaxed text-muted">
                              The acknowledgement is only sent after you tick the box and press the
                              button. The backend records it as a separate step.
                            </p>
                          </div>
                        ) : null}

                        {pendingApproval.status === 'approved' ? (
                          <div className="mt-4 space-y-3">
                            <InlineAlert tone="success">
                              {pendingApproval.data.requires_high_value_ack
                                ? 'High-value acknowledgement received. Waiting for the backend to confirm the order.'
                                : 'Approval received. Waiting for the backend to confirm the order.'}
                            </InlineAlert>
                            {!streaming ? (
                              <div className="flex flex-wrap gap-2">
                                <Button variant="secondary" size="sm" onClick={() => askToPlace()}>
                                  Ask Genie to place the order
                                </Button>
                                <Link to="/cart" className="btn-ghost btn-sm">
                                  Open cart
                                </Link>
                              </div>
                            ) : null}
                          </div>
                        ) : null}
                      </>
                    )}
                  </section>
                ) : null}

                {streaming &&
                !timeline.some((item) => item.kind === 'message' && item.streaming) ? (
                  <div className="inline-flex items-center gap-2 rounded-2xl border border-line bg-white px-3.5 py-2.5 text-xs font-medium text-muted">
                    <LoaderCircle size={14} className="animate-spin text-magenta" aria-hidden="true" />
                    Genie is working on it…
                  </div>
                ) : null}
              </div>
            )}
          </div>

          {showJump ? (
            <div className="pointer-events-none relative h-0">
              <button
                type="button"
                onClick={scrollToLatest}
                className="pointer-events-auto absolute bottom-2 left-1/2 z-10 -translate-x-1/2 rounded-full border border-line bg-white px-3 py-1.5 text-xs font-bold text-berry shadow-card hover:bg-berry-soft"
              >
                Jump to latest ↓
              </button>
            </div>
          ) : null}

          {streamError ? (
            <div className="border-t border-line bg-white px-4 py-2.5 sm:px-5">
              <InlineAlert tone="error">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{streamError.message}</span>
                  <div className="flex items-center gap-2">
                    {streamError.retryable &&
                    streamError.retryText &&
                    streamError.retryClientMessageId ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={streaming}
                        onClick={() =>
                          void sendMessage(streamError.retryText ?? '', {
                            retryClientMessageId: streamError.retryClientMessageId,
                            retryText: streamError.retryText,
                          })
                        }
                      >
                        Retry safely
                      </Button>
                    ) : null}
                    <button
                      type="button"
                      onClick={() => setStreamError(null)}
                      className="text-xs font-bold underline"
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              </InlineAlert>
            </div>
          ) : null}

          <form onSubmit={submitComposer} className="border-t border-line bg-white p-3 sm:p-4">
            <label htmlFor="genie-composer" className="sr-only">
              Message Genie
            </label>
            <div className="flex items-end gap-2">
              <textarea
                id="genie-composer"
                ref={composerRef}
                rows={1}
                value={composer}
                disabled={composerDisabled}
                maxLength={12000}
                onChange={(event) => {
                  setComposer(event.target.value)
                  const element = event.target
                  element.style.height = 'auto'
                  element.style.height = `${Math.min(element.scrollHeight, 144)}px`
                }}
                onKeyDown={onComposerKeyDown}
                placeholder="Tell Genie what you want to eat…"
                aria-describedby="genie-composer-hint"
                className="input max-h-36 min-h-[46px] flex-1 resize-none py-3"
              />
              {streaming ? (
                <Button
                  variant="secondary"
                  onClick={() => stopStream()}
                  aria-label="Stop response"
                >
                  <Square size={14} aria-hidden="true" /> Stop
                </Button>
              ) : (
                <>
                  <VoiceInput
                    onTranscript={(text) => {
                      if (!streamingRef.current) {
                        void sendMessage(text)
                      }
                    }}
                    disabled={composerDisabled || streaming}
                  />
                  <Button
                    type="submit"
                    disabled={composerDisabled || !composer.trim()}
                    aria-label="Send message"
                  >
                    <Send size={15} aria-hidden="true" /> Send
                  </Button>
                </>
              )}
            </div>
            <div
              id="genie-composer-hint"
              className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-muted"
            >
              <span>Enter to send · Shift+Enter for a new line</span>
              <span>{composer.length}/12000</span>
            </div>
          </form>
        </section>

        <aside className="hidden space-y-4 lg:block">
          <section className="card p-4" aria-labelledby="live-cart-heading">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShoppingCart size={16} className="text-berry" aria-hidden="true" />
                <h2 id="live-cart-heading" className="font-display text-lg font-semibold">
                  Live cart
                </h2>
              </div>
              <Link to="/cart" className="text-xs font-bold text-berry hover:underline">
                Open cart
              </Link>
            </div>
            <CartPanel />
          </section>
          <ActiveOrderTracker refreshKey={ordersRefreshKey} />
        </aside>
      </div>

      <div className="mt-4 grid gap-4 lg:hidden">
        <section className="card p-4" aria-labelledby="mobile-live-cart-heading">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShoppingCart size={16} className="text-berry" aria-hidden="true" />
              <h2 id="mobile-live-cart-heading" className="font-display text-lg font-semibold">
                Live cart
              </h2>
            </div>
            <Link to="/cart" className="text-xs font-bold text-berry hover:underline">
              Open cart
            </Link>
          </div>
          <CartPanel />
        </section>
        <ActiveOrderTracker refreshKey={ordersRefreshKey} />
      </div>
    </div>
  )
}
