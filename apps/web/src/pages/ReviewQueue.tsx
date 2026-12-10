import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api, type Audit, type Finding, type Page, type Project } from '../api/client'
import { Empty, SeverityBadge, VerdictBadge } from '../components/audit'
import { timeAgo } from '../lib/audit'
import { Panel, Skeleton } from '../components/ui'

const VERDICT_ORDER: Record<string, number> = { verified: 0, confirmed: 1, unconfirmed: 2 }
const SEV_ORDER: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3, info: 4 }

/** Findings from completed audits that nobody has signed yet, grouped by audit. Proven issues first. */
export function ReviewQueue() {
  const findings = useQuery({ queryKey: ['review-queue'], queryFn: () => api<Page<Finding>>('/findings?review_state=pending&limit=200') })
  const audits = useQuery({ queryKey: ['audits'], queryFn: () => api<Page<Audit>>('/audits?limit=100') })
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api<Page<Project>>('/projects?limit=100') })
  const repoOf = Object.fromEntries((projects.data?.items ?? []).map((p) => [p.id, p.repo.full_name]))
  const auditOf = Object.fromEntries((audits.data?.items ?? []).map((a) => [a.id, a]))

  const groups = new Map<string, Finding[]>()
  for (const f of findings.data?.items ?? []) {
    if (auditOf[f.audit_id ?? '']?.status !== 'completed') continue // still running: nothing to sign yet
    groups.set(f.audit_id!, [...(groups.get(f.audit_id!) ?? []), f])
  }
  for (const list of groups.values()) {
    list.sort((a, b) => (VERDICT_ORDER[a.verdict] ?? 9) - (VERDICT_ORDER[b.verdict] ?? 9) || (SEV_ORDER[a.severity] ?? 9) - (SEV_ORDER[b.severity] ?? 9))
  }
  const total = [...groups.values()].reduce((n, l) => n + l.length, 0)
  const loading = findings.isLoading || audits.isLoading

  return (
    <>
      <header className="mb-8">
        <div className="label">Northwind Studio · Review queue</div>
        <h1 className="display mt-1 text-[36px]">Review queue</h1>
        <p className="mt-2 max-w-[62ch] text-[14px] text-muted">
          Nothing reaches a client until a person signs it. Check each result, then approve, correct or reject it. Signed reviews can’t be changed.
        </p>
      </header>

      {loading ? (
        <div className="space-y-4">{Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-20" />)}</div>
      ) : total === 0 ? (
        <Panel><Empty title="All caught up" body="Results from finished audits show up here for sign-off." /></Panel>
      ) : (
        <div className="space-y-5">
          {[...groups.entries()].sort(([x], [y]) => String(auditOf[y].finished_at ?? auditOf[y].created_at).localeCompare(String(auditOf[x].finished_at ?? auditOf[x].created_at))).map(([auditId, list]) => {
            const a = auditOf[auditId]
            return (
              <Panel key={auditId} className="p-0"
                title={<span className="px-5"><Link to={`/audits/${auditId}`} className="hover:text-ember">{repoOf[a.project_id] ?? auditId}</Link></span>}
                meta={<span className="px-5">{list.length} to review · finished {timeAgo(a.finished_at ?? a.created_at)}</span>}>
                <ul>
                  {list.map((f) => (
                    <li key={f.id} className="border-t border-line/60">
                      <Link to={`/findings/${f.id}`} className="flex items-center gap-4 px-5 py-3.5 transition-colors duration-[120ms] hover:bg-surface-2">
                        <SeverityBadge s={f.severity} />
                        <span className="min-w-0 flex-1 truncate font-medium">{f.title}</span>
                        <VerdictBadge v={f.verdict} />
                        <span className="font-mono text-[12px] text-ember">Review →</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </Panel>
            )
          })}
        </div>
      )}
    </>
  )
}
