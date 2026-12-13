import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, type AgentStep, type Audit, type AuditEvent, type Finding, type Page, type Project, type RepoMap } from '../api/client'
import { CertStatus, type Certificate } from './Certificates'
import { AuditStatusBadge, Empty, SeverityBadge, VerdictBadge } from '../components/audit'
import { AGENTS, duration, SEVERITIES, timeAgo } from '../lib/audit'
import { Button, Kpi, Panel, Skeleton } from '../components/ui'

/** U-04 Audit detail: live agent timeline, what the Cartographer saw, and the findings. */

const live = (s?: string) => s === 'queued' || s === 'running'

function StepDot({ status }: { status: AgentStep['status'] }) {
  const c: Record<string, string> = {
    done: 'border-verify bg-verify', running: 'border-info bg-info animate-pulse', failed: 'border-critical bg-critical',
    cancelled: 'border-faint bg-faint', skipped: 'border-line-strong bg-transparent', waiting: 'border-line-strong bg-transparent',
  }
  return <span className={`relative z-10 mt-1 h-2.5 w-2.5 flex-none rounded-full border-2 ${c[status] ?? c.waiting}`} aria-hidden />
}

function Timeline({ steps }: { steps: AgentStep[] }) {
  return (
    <ol className="relative">
      <span className="absolute bottom-3 left-[4.5px] top-3 w-px bg-line" aria-hidden />
      {steps.map((s) => {
        const a = AGENTS[s.agent] ?? { name: s.agent, verb: '' }
        const muted = s.status === 'waiting' || s.status === 'skipped'
        return (
          <li key={s.agent} className="relative flex gap-4 pb-5 last:pb-0">
            <StepDot status={s.status} />
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-3">
                <span className={`text-[13.5px] font-medium ${muted ? 'text-faint' : ''}`}>
                  {a.name} <span className="font-mono text-[10.5px] uppercase tracking-wider text-faint">{a.verb}</span>
                </span>
                <span className="font-mono text-[11px] text-faint">
                  {s.status === 'skipped' ? 'not in this sprint' : s.status === 'running' ? 'working…' : s.status === 'done' ? duration(s.started_at, s.finished_at) : s.status}
                </span>
              </div>
              {s.summary && <p className={`mt-0.5 text-[12.5px] ${s.status === 'failed' ? 'text-critical' : 'text-muted'}`}>{s.summary}</p>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function MapPanel({ auditId, ready }: { auditId: string; ready: boolean }) {
  // only ask once the Cartographer has finished; avoids polling a map that doesn't exist yet
  const map = useQuery({ queryKey: ['map', auditId], queryFn: () => api<RepoMap>(`/audits/${auditId}/map`), retry: false, enabled: ready })
  if (!ready) return null
  if (map.isLoading) return <Panel title="Repository map"><Skeleton className="h-16" /></Panel>
  if (!map.data) return null
  const m = map.data
  const langs = Object.entries(m.languages ?? {}).slice(0, 4)
  const unguarded = m.routes.filter((r) => r.auth === 'absent')
  return (
    <Panel title="Repository map" meta="Cartographer">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px]">
        <div><dt className="label">Frameworks</dt><dd className="mt-0.5">{m.frameworks.join(', ') || '—'}</dd></div>
        <div><dt className="label">Languages</dt><dd className="mt-0.5">{langs.map(([k, v]) => `${k} ${v.lines}`).join(' · ') || '—'}</dd></div>
        <div><dt className="label">Tests</dt><dd className="mt-0.5 font-mono text-[12px]">{m.tests.command ?? 'none found'}</dd></div>
        <div><dt className="label">Routes</dt><dd className="mt-0.5">{m.routes.length} · <span className={unguarded.length ? 'text-medium' : ''}>{unguarded.length} without a visible auth guard</span></dd></div>
      </dl>
      {unguarded.length > 0 && (
        <ul className="mt-4 space-y-1 border-t border-line pt-3 font-mono text-[12px]">
          {unguarded.slice(0, 6).map((r) => (
            <li key={`${r.method}${r.path}${r.line}`} className="flex justify-between gap-3">
              <span><span className="text-faint">{r.method}</span> {r.path}</span>
              <span className="text-faint">{r.tags?.join(' · ')}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

function FindingRow({ f }: { f: Finding }) {
  return (
    <li>
      <Link to={`/findings/${f.id}`}
        className="group flex items-start gap-4 px-5 py-4 transition-colors duration-[120ms] hover:bg-surface-2 focus-visible:bg-surface-2">
        <div className="w-[76px] flex-none pt-0.5"><SeverityBadge s={f.severity} /></div>
        <div className="min-w-0 flex-1">
          <div className="font-medium group-hover:text-paper">{f.title}</div>
          <p className="mt-0.5 line-clamp-2 text-[13px] text-muted">{f.summary}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2 font-mono text-[11.5px] text-faint">
            <span>{f.location?.file}:{f.location?.start_line}</span>
            {f.mappings?.map((m) => <span key={m.control} className="rounded-control border border-line px-1.5">{m.control}</span>)}
          </div>
        </div>
        <div className="flex-none pt-0.5"><VerdictBadge v={f.verdict} /></div>
      </Link>
    </li>
  )
}

export function AuditDetail() {
  const { id = '' } = useParams()
  const qc = useQueryClient()
  const [sev, setSev] = useState<string | null>(null)
  const audit = useQuery({
    queryKey: ['audit', id],
    queryFn: () => api<Audit>(`/audits/${id}`),
    refetchInterval: (q) => (live(q.state.data?.status) ? 1500 : false),
  })
  const status = audit.data?.status
  const events = useQuery({
    queryKey: ['events', id, status], // refetch once more when the status changes, so the final events appear
    queryFn: () => api<{ items: AuditEvent[] }>(`/audits/${id}/events`),
    refetchInterval: live(status) ? 1500 : false,
  })
  const findings = useQuery({
    queryKey: ['findings', id, status],
    queryFn: () => api<Page<Finding>>(`/findings?audit_id=${id}&limit=200`),
    enabled: !!status && !live(status),
  })
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api<Page<Project>>('/projects?limit=100') })
  const cancel = useMutation({
    mutationFn: () => api<Audit>(`/audits/${id}/cancel`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['audit', id] }),
  })

  if (audit.isLoading) return <Panel><Skeleton className="w-1/3" /><Skeleton className="mt-4 h-40" /></Panel>
  if (audit.isError) {
    const e = audit.error as ApiError
    return <Empty title={e.status === 404 ? 'Audit not found' : 'Could not load this audit'} body={e.message} action={<Link to="/audits"><Button variant="secondary">All audits</Button></Link>} />
  }
  const a = audit.data!
  const repo = projects.data?.items.find((p) => p.id === a.project_id)?.repo.full_name ?? a.project_id
  const items = findings.data?.items ?? []
  const counts = Object.fromEntries(SEVERITIES.map((s) => [s, items.filter((f) => f.severity === s).length]))
  const proven = items.filter((f) => f.verdict === 'confirmed' || f.verdict === 'verified').length
  const fixed = items.filter((f) => f.verdict === 'verified').length
  const shown = sev ? items.filter((f) => f.severity === sev) : items
  const error = a.error as unknown as { code: string; message: string } | null
  const model = (a as { model?: { provider: string; model: string } }).model
  const tokens = a.cost as { input_tokens?: number; output_tokens?: number } | undefined

  return (
    <>
      <nav aria-label="Breadcrumb" className="label mb-2"><Link to="/audits" className="hover:text-paper">Audits</Link> / {a.id}</nav>
      <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="display text-[34px] leading-tight">{repo}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-3 font-mono text-[12px] text-faint">
            <AuditStatusBadge status={a.status} />
            <span className="capitalize">{a.depth}</span>
            <span>{a.ref ?? 'main'}{a.commit_sha && a.commit_sha !== '0'.repeat(40) ? ` @ ${a.commit_sha.slice(0, 7)}` : ''}</span>
            <span>started {timeAgo(a.created_at)}</span>
            {model && <span>model {model.model}</span>}
          </div>
        </div>
        {live(a.status) && <Button variant="secondary" loading={cancel.isPending} onClick={() => cancel.mutate()}>Cancel audit</Button>}
      </header>

      {error && (
        <div role="alert" className="mb-6 flex items-center justify-between gap-4 rounded-panel border border-l-2 border-critical/60 border-l-critical px-5 py-3.5 text-[13px]">
          <span><b className="text-critical">The audit stopped.</b> <span className="text-muted">{error.message}</span></span>
          {error.code.startsWith('model_key') && <Link to="/settings"><Button variant="secondary">Open AI models</Button></Link>}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-5">
          {a.status === 'completed' && <CertifyPanel audit={a} findings={items} />}
          {a.report && <ReportPanel r={a.report} />}

          {!live(a.status) && a.status === 'completed' && (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Kpi label="Proven by test" value={proven} note={`of ${items.length} candidate${items.length === 1 ? '' : 's'}`} tone={proven ? 'verify' : undefined} />
              <Kpi label="Critical" value={counts.critical} tone={counts.critical ? 'critical' : undefined} />
              <Kpi label="Verified fixes" value={fixed} note={fixed ? "proof test passes" : "none yet"} tone={fixed ? "verify" : undefined} />
              <Kpi label="Model tokens" value={((tokens?.input_tokens ?? 0) + (tokens?.output_tokens ?? 0)).toLocaleString()} note="billed by your provider" />
            </div>
          )}

          <Panel className="p-0" title={<span className="px-5">Findings</span>}
            meta={<span className="px-5">{live(a.status) ? 'appear when the audit finishes' : `${items.length} total`}</span>}>
            {items.length > 0 && (
              <div role="group" aria-label="Filter by severity" className="flex flex-wrap gap-1.5 border-b border-line px-5 pb-3">
                <FilterChip on={sev === null} onClick={() => setSev(null)}>All {items.length}</FilterChip>
                {SEVERITIES.filter((s) => counts[s]).map((s) => (
                  <FilterChip key={s} on={sev === s} onClick={() => setSev(sev === s ? null : s)}>
                    <span className="capitalize">{s}</span> {counts[s]}
                  </FilterChip>
                ))}
              </div>
            )}
            {live(a.status) ? (
              <div className="space-y-3 p-5">{Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-12" />)}</div>
            ) : findings.isLoading ? (
              <div className="p-5"><Skeleton className="h-12" /></div>
            ) : items.length === 0 ? (
              <Empty title={a.status === 'completed' ? 'No issues found' : 'No findings'}
                body={a.status === 'completed' ? 'The agents reviewed every flagged location and found nothing exploitable.' : 'This audit did not finish, so nothing was reviewed.'} />
            ) : (
              <ul className="divide-y divide-line">{shown.map((f) => <FindingRow key={f.id} f={f} />)}</ul>
            )}
          </Panel>
        </div>

        <aside className="space-y-5">
          <Panel title="Agents" meta={live(a.status) ? 'live' : duration((a as { started_at?: string }).started_at ?? a.created_at, a.finished_at)}>
            <Timeline steps={a.steps ?? []} />
          </Panel>
          <MapPanel auditId={id} ready={a.steps?.some((s) => s.agent === 'cartographer' && s.status === 'done') ?? false} />
          <Panel title="Activity" meta={`${events.data?.items.length ?? 0} events`}>
            <ol className="max-h-[260px] space-y-2 overflow-y-auto font-mono text-[11.5px]" aria-live="polite">
              {(events.data?.items ?? []).map((e) => (
                <li key={e.seq} className="flex gap-3">
                  <span className="flex-none text-faint">{new Date(e.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</span>
                  <span className={e.type === 'failed' ? 'text-critical' : e.type === 'completed' ? 'text-verify' : 'text-muted'}>{e.message}</span>
                </li>
              ))}
            </ol>
          </Panel>
        </aside>
      </div>
    </>
  )
}

function FilterChip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick}
      className={`rounded-control border px-2.5 py-1 font-mono text-[11.5px] transition-colors duration-[120ms] ${on ? 'border-ember bg-ember/10 text-paper' : 'border-line text-muted hover:border-line-strong hover:text-paper'}`}>
      {children}
    </button>
  )
}

const RISK: Record<string, [string, string]> = {
  critical: ['text-critical', 'Critical risk'],
  high: ['text-critical', 'High risk'],
  elevated: ['text-ember', 'Elevated risk'],
  low: ['text-verify', 'Low risk'],
}

function ReportPanel({ r }: { r: NonNullable<Audit['report']> }) {
  const [tone, label] = RISK[r.risk ?? 'low'] ?? RISK.low
  return (
    <Panel title="Summary for your client" meta={r.source === 'template' ? 'written from the results' : 'written by your model from the results'}>
      <div className={`display text-[26px] ${tone}`}>{label}</div>
      <p className="mt-3 max-w-[68ch] text-[15px] leading-relaxed">{r.summary}</p>
      {!!r.next_steps?.length && (
        <ol className="mt-4 space-y-2">
          {r.next_steps.map((s, i) => (
            <li key={i} className="flex gap-3 text-[13.5px]">
              <span className="grid h-5 w-5 flex-none place-items-center rounded-full border border-line-strong font-mono text-[10px] text-faint">{i + 1}</span>
              <span>{s}</span>
            </li>
          ))}
        </ol>
      )}
      <p className="mt-4 text-[12px] text-faint">Risk and numbers are computed from proven issues only. A reviewer signs this off before it is sent.</p>
    </Panel>
  )
}

function CertifyPanel({ audit, findings }: { audit: Audit; findings: Finding[] }) {
  const qc = useQueryClient()
  const certs = useQuery({
    queryKey: ['certificates', audit.project_id],
    queryFn: () => api<Page<Certificate>>(`/certificates?project_id=${audit.project_id}`),
  })
  const issue = useMutation({
    mutationFn: () => api<Certificate>('/certificates', { method: 'POST', body: JSON.stringify({ project_id: audit.project_id, audit_id: audit.id }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['certificates'] }),
  })
  const existing = certs.data?.items.find((c) => c.audit_id === audit.id)
  const unsigned = findings.filter((f) => (f.review_state ?? 'pending') === 'pending').length
  const blocking = findings.filter((f) => f.review_state !== 'rejected' && (f.verdict === 'confirmed' || f.verdict === 'verified')
    && (f.severity === 'critical' || f.severity === 'high')).length
  const err = issue.error instanceof ApiError ? issue.error.message : issue.error ? 'Could not issue.' : null

  if (existing) {
    return (
      <Panel title="Certificate" meta={<CertStatus s={existing.status} />}>
        <p className="text-[13.5px]">Issued {timeAgo(existing.issued_at)} for this exact code version, valid until {new Date(existing.expires_at).toLocaleDateString()}.</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          {existing.badge_url && <img src={existing.badge_url} alt="Attestra badge" height={20} />}
          <a href={existing.verify_url} target="_blank" rel="noreferrer" className="font-mono text-[12px] text-ember hover:underline">Public page ↗</a>
          <Link to="/certificates" className="font-mono text-[12px] text-muted hover:text-paper">All certificates</Link>
        </div>
      </Panel>
    )
  }
  return (
    <Panel title="Certificate" meta="for this exact code version">
      <ul className="space-y-1.5 text-[13.5px]">
        <li className={unsigned ? 'text-muted' : 'text-verify'}>{unsigned ? `○ ${unsigned} result${unsigned === 1 ? '' : 's'} still need a signed review` : '✓ Every result is signed by a reviewer'}</li>
        <li className={blocking ? 'text-muted' : 'text-verify'}>{blocking
          ? `○ ${blocking} proven critical/high issue${blocking === 1 ? ' is' : 's are'} still in this code. Merge the fix, run a new audit, certify that one.`
          : '✓ No proven critical or high issue is open'}</li>
      </ul>
      {err && <p role="alert" className="mt-3 text-[12.5px] text-critical">{err}</p>}
      <div className="mt-4 flex items-center gap-3">
        <Button disabled={!!unsigned || !!blocking} loading={issue.isPending} onClick={() => issue.mutate()}>Issue certificate</Button>
        {!!unsigned && <Link to="/review" className="font-mono text-[12px] text-ember">Open review queue →</Link>}
      </div>
    </Panel>
  )
}
