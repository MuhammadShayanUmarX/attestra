import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api, session, type Me } from '../api/client'
import { Mark } from './ui'

const NAV: { to: string; label: string; ready?: boolean }[] = [
  { to: '/', label: 'Overview', ready: true },
  { to: '/repositories', label: 'Repositories', ready: true },
  { to: '/websites', label: 'Websites', ready: true },
  { to: '/clients', label: 'Clients' },
  { to: '/audits', label: 'Audits', ready: true },
  { to: '/findings', label: 'Findings', ready: true },
  { to: '/certificates', label: 'Certificates', ready: true },
  { to: '/ask', label: 'Ask the audit' },
]
const AGENCY: { to: string; label: string; ready?: boolean }[] = [
  { to: '/review', label: 'Review queue', ready: true },
  { to: '/white-label', label: 'White-label' },
  { to: '/team', label: 'Team' },
  { to: '/billing', label: 'Billing' },
  { to: '/settings', label: 'Settings', ready: true },
]

function Item({ to, label, ready }: { to: string; label: string; ready?: boolean }) {
  if (!ready) {
    return (
      <span className="flex items-center justify-between rounded-control px-3 py-1.5 text-[13px] text-faint" title="Arrives in a later sprint">
        {label}
        <span className="font-mono text-[9.5px] tracking-wider">SOON</span>
      </span>
    )
  }
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) =>
        [
          'block rounded-control px-3 py-1.5 text-[13px] transition-colors duration-[120ms]',
          isActive ? 'bg-surface-2 text-paper shadow-[inset_2px_0_0_var(--color-ember)]' : 'text-muted hover:bg-surface hover:text-paper',
        ].join(' ')
      }
    >
      {label}
    </NavLink>
  )
}

export function AppShell() {
  const nav = useNavigate()
  const loc = useLocation()
  const me = useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/me') })

  return (
    <div className="grid min-h-screen grid-cols-[232px_1fr]">
      <aside className="sticky top-0 flex h-screen flex-col border-r border-line bg-sunken px-3 py-5">
        <div className="mb-6 flex items-center gap-2 px-2 text-[15px] font-semibold tracking-tight">
          <Mark size={18} /> Attestra
        </div>
        <div className="mb-5 rounded-control border border-line bg-surface px-3 py-2 text-[13px]">
          Northwind Studio <span className="text-faint">▾</span>
        </div>
        <nav aria-label="Main" className="space-y-0.5">
          {NAV.map((n) => <Item key={n.to} {...n} />)}
          <div className="label px-3 pb-1.5 pt-5">Agency</div>
          {AGENCY.map((n) => <Item key={n.to} {...n} />)}
        </nav>
        <div className="mt-auto flex items-center gap-2.5 border-t border-line px-2 pt-4">
          <span className="grid h-7 w-7 place-items-center rounded-full border border-line-strong bg-surface-2 font-mono text-[10px] font-semibold">
            {me.data ? me.data.role.slice(0, 2).toUpperCase() : '··'}
          </span>
          <div className="min-w-0 flex-1 text-[12px] leading-tight">
            <div className="truncate capitalize">{me.data?.role ?? '—'}</div>
            <div className="font-mono text-[10.5px] uppercase text-faint">region {me.data?.region ?? '—'}</div>
          </div>
          <button
            className="text-[12px] text-faint hover:text-paper"
            onClick={() => { session.clear(); nav('/sign-in') }}
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="min-w-0 px-10 py-8">
        <div className="mx-auto max-w-[1200px]">
          {me.data && !me.data.model_configured && loc.pathname !== '/settings' && (
            <div role="status" className="mb-6 flex items-center justify-between gap-4 rounded-panel border border-ember/50 bg-ember/[.07] px-5 py-3.5">
              <div className="text-[13px]">
                <b>Add your AI model key to run audits.</b>{' '}
                <span className="text-muted">Use Anthropic, OpenAI, Gemini, Mistral, OpenRouter or your own server. You pay your provider directly.</span>
              </div>
              <Link to="/settings" className="flex-none rounded-control bg-ember px-4 py-2 text-[13px] font-semibold text-ink transition hover:-translate-y-px hover:bg-ember-hover">
                Add a key
              </Link>
            </div>
          )}
          <Outlet />
        </div>
      </main>
    </div>
  )
}
