import { useEffect, useState } from 'react'
import { Utensils } from 'lucide-react'

interface FoodArtProps {
  src: string
  alt: string
  className?: string
  imageClassName?: string
  showBadge?: boolean
}

export function FoodArt({
  src,
  alt,
  className = '',
  imageClassName = '',
  showBadge = true,
}: FoodArtProps) {
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    setFailed(false)
  }, [src])

  return (
    <div className={`relative overflow-hidden bg-berry-soft ${className}`}>
      {!failed ? (
        <img
          src={src}
          alt={alt}
          loading="lazy"
          onError={() => setFailed(true)}
          className={`h-full w-full object-cover ${imageClassName}`}
        />
      ) : (
        <div
          role="img"
          aria-label={`${alt}. Image unavailable.`}
          className="flex h-full w-full items-center justify-center bg-[radial-gradient(circle_at_30%_25%,#f8e8ef_0%,#f3d6e0_55%,#e7b8ca_100%)] text-berry"
        >
          <Utensils size={28} aria-hidden="true" />
        </div>
      )}
      {showBadge && !failed ? (
        <span className="pointer-events-none absolute bottom-1.5 right-1.5 rounded bg-ink/65 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider text-white backdrop-blur-sm">
          Illustrative
        </span>
      ) : null}
    </div>
  )
}
