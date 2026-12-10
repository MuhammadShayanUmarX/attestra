import { Link } from 'react-router-dom'

export function NotFound() {
  return (
    <div className="grid min-h-screen place-items-center px-8">
      <div>
        <div className="display text-[72px] text-ember">404</div>
        <h1 className="display text-[28px]">This page isn’t here.</h1>
        <p className="mt-2 text-muted">It may have moved, or the link is wrong.</p>
        <Link to="/" className="mt-6 inline-block rounded-control border border-line-strong px-4 py-2 text-[13px] font-semibold hover:bg-surface-2">Go to dashboard</Link>
      </div>
    </div>
  )
}
