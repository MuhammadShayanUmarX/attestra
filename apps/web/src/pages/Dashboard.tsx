import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Me, type Page, type Project } from '../api/client'
import { NewAuditDialog } from '../components/NewAuditDialog'
import { Badge, Button, Kpi, Meter, Panel, Skeleton } from '../components/ui'

/** U-01 Dashboard. Sprint 0 shows real projects and credits; findings arrive in S3–S4. */

function status(p: Project) {
  if (p.certificate_status === 'valid') return <Badge tone="verified">Certified</Badge>
  if (p.certificate_status === 'expiring') return <Badge tone="medium">Expiring</Badge>
  if ((p.risk_score ?? 0) >= 80) return <Badge tone="critical">Critical</Badge>
  if ((p.risk_score ?? 0) >= 50) return <Badge tone="high">High</Badge>
  return <Badge tone="neutral">Not audited</Badge>
}

function riskTone(score: number) {
  return score >= 80 ? 'critical' : score >= 50 ? 'ember' : score >= 30 ? 'medium' : 'verify'
}

export function Dashboard() {
  const me = useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/me') })
  const [newAudit, setNewAudit] = useState(false)
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api<Page<Project>>('/projects?limit=100') })

  const items = [...(projects.data?.items ?? [])].sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0))
  const certified = items.filter((p) => p.certificate_status === 'valid' || p.certificate_status === 'expiring').length
  const highest = items[0]?.risk_score ?? 0
  const [greeting] = useState(() => {
    const hour = new Date().getHours()
    return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
  })

  return (
    <>
      <NewAuditDialog open={newAudit} onClose={() => setNewAudit(false)} />
      <header className="mb-8 flex items-end justify-between">
        <div>
          <div className="label">Northwind Studio · Overview</div>
          <h1 className="display mt-1 text-[36px]">{greeting}</h1>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary">⌘K Search</Button>
          <Button onClick={() => setNewAudit(true)}>+ New audit</Button>
        </div>
      </header>

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {projects.isLoading || me.isLoading ? (
          Array.from({ length: 4 }, (_, i) => (
            <div key={i} className="rounded-panel border border-line bg-surface p-5"><Skeleton className="w-1/2" /><Skeleton className="mt-4 h-7 w-1/3" /></div>
          ))
        ) : (
          <>
            <Kpi label="Projects" value={items.length} note={`${new Set(items.map((p) => p.client_id)).size} clients`} />
            <Kpi label="Certified" value={`${certified} / ${items.length}`} note="valid or expiring" tone="verify" />
            <Kpi label="Highest risk" value={highest} note={items[0]?.repo.full_name} tone={highest >= 80 ? 'critical' : undefined} />
            <Kpi label="Credits left" value={me.data?.credits ?? '—'} note="1 quick · 2 full audit" />
          </>
        )}
      </div>

      <Panel title="Projects needing attention" meta="sorted by risk">
        {projects.isError ? (
          <div role="alert" className="rounded-control border border-critical/60 border-l-2 border-l-critical px-4 py-3 text-[13px]">
            <b className="text-critical">Could not load projects.</b> <span className="text-muted">{(projects.error as Error).message}</span>
          </div>
        ) : !projects.isLoading && items.length === 0 ? (
          <div className="py-14 text-center">
            <div className="mx-auto h-12 w-12 rotate-45 border border-dashed border-line-strong" />
            <h3 className="display mt-6 text-[22px]">No projects yet</h3>
            <p className="mt-1 text-muted">Connect a repository to run your first audit.</p>
            <Link to="/repositories"><Button className="mt-5">Connect GitHub</Button></Link>
          </div>
        ) : (
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left">
                {['Project', 'Status', 'Risk', 'Coverage', ''].map((h) => (
                  <th key={h} className="label pb-2 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {projects.isLoading
                ? Array.from({ length: 4 }, (_, i) => (
                    <tr key={i} className="border-t border-line"><td colSpan={5} className="py-3"><Skeleton className="w-2/3" /></td></tr>
                  ))
                : items.map((p) => {
                    const risk = p.risk_score ?? 0
                    return (
                      <tr key={p.id} className="group border-t border-line transition-colors duration-[120ms] hover:bg-surface-2 hover:shadow-[inset_2px_0_0_var(--color-ember)]">
                        <td className="py-2.5 pl-2">{p.repo.full_name}</td>
                        <td>{status(p)}</td>
                        <td className="font-mono">{risk}</td>
                        <td className="w-40 pr-6"><Meter value={100 - risk} tone={riskTone(risk)} /></td>
                        <td className="w-48 pr-2 text-right">
                          <span className="invisible inline-flex gap-3 text-[12px] text-muted group-hover:visible group-focus-within:visible">
                            <button className="hover:text-paper">Open</button>
                            <button className="hover:text-paper">Re-audit</button>
                            <button className="hover:text-paper">Share</button>
                          </span>
                        </td>
                      </tr>
                    )
                  })}
            </tbody>
          </table>
        )}
      </Panel>
    </>
  )
}
