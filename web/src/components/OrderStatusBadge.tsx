import { ORDER_STATUS_LABEL } from '../lib/format'

export function OrderStatusBadge({ status }: { status: string }) {
  const tone =
    status === 'DELIVERED'
      ? 'bg-emerald-50 text-success border-emerald-200'
      : status === 'CANCELLED'
        ? 'bg-rose-50 text-danger border-rose-200'
        : status === 'OUT_FOR_DELIVERY'
          ? 'bg-orange-50 text-warning border-orange-200'
          : 'bg-berry-soft text-berry border-berry/15'
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-1 text-[10px] font-extrabold uppercase tracking-wider ${tone}`}
    >
      {ORDER_STATUS_LABEL[status as keyof typeof ORDER_STATUS_LABEL] ?? status.replaceAll('_', ' ')}
    </span>
  )
}
