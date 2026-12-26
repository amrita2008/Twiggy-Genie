import type { ReactNode } from 'react'
import { AlertCircle, RefreshCw } from 'lucide-react'
import { Button } from './Button'

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-8 text-sm text-muted" role="status">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-berry/20 border-t-magenta" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorState({
  title = 'Could not load this right now',
  message,
  onRetry,
}: {
  title?: string
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="card flex flex-col items-center gap-3 px-6 py-10 text-center" role="alert">
      <span className="flex h-11 w-11 items-center justify-center rounded-full bg-rose-50 text-danger">
        <AlertCircle size={22} aria-hidden="true" />
      </span>
      <div>
        <p className="font-display text-xl font-semibold">{title}</p>
        <p className="mt-1 max-w-md text-sm text-muted">{message}</p>
      </div>
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden="true" /> Try again
        </Button>
      ) : null}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  message,
  action,
}: {
  icon?: ReactNode
  title: string
  message: string
  action?: ReactNode
}) {
  return (
    <div className="card flex flex-col items-center gap-3 px-6 py-10 text-center">
      {icon ? (
        <span className="flex h-11 w-11 items-center justify-center rounded-full bg-berry-soft text-berry">
          {icon}
        </span>
      ) : null}
      <div>
        <p className="font-display text-xl font-semibold">{title}</p>
        <p className="mt-1 max-w-md text-sm text-muted">{message}</p>
      </div>
      {action}
    </div>
  )
}

export function InlineAlert({
  tone = 'error',
  children,
}: {
  tone?: 'error' | 'success' | 'warning' | 'info'
  children: ReactNode
}) {
  const tones = {
    error: 'border-rose-200 bg-rose-50 text-danger',
    success: 'border-emerald-200 bg-emerald-50 text-success',
    warning: 'border-amber-200 bg-amber-50 text-warning',
    info: 'border-berry/15 bg-berry-soft/70 text-berry',
  }
  return (
    <div className={`rounded-lg border px-3.5 py-2.5 text-sm ${tones[tone]}`} role="status">
      {children}
    </div>
  )
}
