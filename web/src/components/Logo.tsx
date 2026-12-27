import { Link } from 'react-router-dom'

interface LogoProps {
  onDark?: boolean
  compact?: boolean
}

export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect width="40" height="40" rx="11" fill="currentColor" />
      <path
        d="M11.5 23.4c0-6.3 5.1-11.3 11.5-11.3 2.4 0 4.5.7 5.8 1.9-2.6.5-4.6 2.5-5.2 5 2.5-1.2 5.2-.7 6.5.6-2.1.8-3.4 2.7-3.4 5.1 0 5-3.9 7.7-8.8 7.7-4 0-6.4-3.2-6.4-9Z"
        fill="#F7F1E8"
      />
      <path
        d="M19.2 24.8c1.9-3.2 5.1-5.1 8.9-5.1-1.4 2.6-3.6 4.7-6.1 5.8-1.4.6-2.5.4-2.8-.7Z"
        fill="#B87983"
      />
      <circle cx="15.4" cy="14.5" r="2" fill="#D62828" />
    </svg>
  )
}

export function Logo({ onDark = false, compact = false }: LogoProps) {
  return (
    <Link to="/" className="group inline-flex items-center gap-2.5 rounded-lg py-1 pr-1">
      <span className={`${onDark ? 'text-cream' : 'text-berry'} transition group-hover:scale-[1.03]`}>
        <BrandMark size={32} />
      </span>
      <span className="sr-only"> home</span>
      {!compact ? (
        <span className="flex flex-col leading-none">
          <span
            className={`font-display text-[1.65rem] font-extrabold leading-none tracking-[-0.055em] ${
              onDark ? 'text-cream' : 'text-berry'
            }`}
          >
            twiggy
          </span>
          <span
            className={`mt-0.5 text-[9px] font-extrabold uppercase tracking-[0.26em] ${
              onDark ? 'text-rose-soft' : 'text-coral'
            }`}
          >
            genie
          </span>
        </span>
      ) : null}
    </Link>
  )
}
