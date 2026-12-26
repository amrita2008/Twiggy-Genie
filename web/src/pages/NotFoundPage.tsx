import { Link } from 'react-router-dom'
import { Compass } from 'lucide-react'
import { EmptyState } from '../components/States'

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-2xl px-4 py-16 sm:px-6">
      <EmptyState
        icon={<Compass size={22} aria-hidden="true" />}
        title="That page is not on the menu"
        message="The link may be old or mistyped. Head back to discovery and find something good."
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Link to="/" className="btn-primary">
              Go home
            </Link>
            <Link to="/explore" className="btn-secondary">
              Explore food
            </Link>
          </div>
        }
      />
    </div>
  )
}
