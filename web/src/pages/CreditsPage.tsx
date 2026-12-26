import { Link } from 'react-router-dom'
import { ArrowLeft, ExternalLink } from 'lucide-react'
import { IMAGE_CREDITS } from '../lib/foodArt'

export function CreditsPage() {
  return (
    <div className="mx-auto max-w-4xl px-4 py-6 sm:px-6 sm:py-8">
      <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-bold text-berry hover:underline">
        <ArrowLeft size={15} aria-hidden="true" /> Back to home
      </Link>
      <p className="section-eyebrow mt-4">Credits</p>
      <h1 className="mt-1 text-3xl font-semibold sm:text-4xl">Image credits</h1>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted">
        Food photos on Twiggy Genie are illustrative stock photos from Wikimedia Commons, used under
        their stated Creative Commons licenses. They do not represent the exact dishes returned by the
        menu API. Open a source link for the original file and full license details.
      </p>
      <ul className="mt-6 space-y-3">
        {IMAGE_CREDITS.map((credit) => (
          <li key={credit.file} className="card p-4">
            <p className="font-semibold">{credit.title}</p>
            <p className="mt-1 text-xs text-muted">
              Photo by {credit.author} · {credit.license} ·{' '}
              <a
                href={credit.licenseUrl}
                target="_blank"
                rel="noreferrer noopener"
                className="font-semibold text-berry underline underline-offset-2"
              >
                License
              </a>
            </p>
            <a
              href={credit.source}
              target="_blank"
              rel="noreferrer noopener"
              className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-berry hover:underline"
            >
              Source on Wikimedia Commons <ExternalLink size={12} aria-hidden="true" />
            </a>
          </li>
        ))}
      </ul>
    </div>
  )
}
