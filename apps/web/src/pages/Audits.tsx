import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type Audit, type Page, type Project } from '../api/client'
import { AuditStatusBadge, Empty, SeverityBadge } from '../components/audit'
import { duration, timeAgo } from '../lib/audit'
import { NewAuditDialog } from '../components/NewAuditDialog'
import { Button, Panel, Skeleton } from '../components/ui'

/** U-03 Audits: every run, newest first. Live while anything is running. */
export function Audits() {
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const audits = useQuery({
    queryKey: ['audits'],
    queryFn: () => api<Page<Audit>>('/audits?limit=50'),
    refetchInterval: (q) => (q.state.data?.items.some((a) => a.status === 'queued' || a.status === 'running') ? 2000 : false),
  })
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api<Page<Project>>('/projects?limit=100') })
  const repoOf = Object.fromEntries((projects.data?.items ?? []).map((p) => [p.id, p.repo.full_name]))
  const items = audits.data?.items ?? []

  return (
    <>
      <header className="mb-8 flex items-end justify-between">
        <div>
          <div className="label">Northwind Studio · Audits</div>
          <h1 className="display mt-1 text-[36px]">Audits</h1>
        </div>
        <Button onClick={() => setOpen(true)}>+ New audit</Button>
      </header>
      <NewAuditDialog open={open} onClose={() => setOpen(false)} />

      <Panel className="p-0">
        {audits.isLoading ? (
          <div className="space-y-4 p-5">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-5" />)}</div>
        ) : items.length === 0 ? (
          <Empty title="No audits yet" body="Run your first audit on a connected repository. Quick audits take about five minutes."
            action={<Button onClick={() => setOpen(true)}>+ New audit</Button>} />
        ) : (
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line text-left">
                {['Repository', 'Status', 'Depth', 'Findings', 'Started', 'Duration'].map((h) => (
                  <th key={h} className="label px-5 py-3 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((a) => {
                const sev = a.counts?.by_severity ?? {}
                const worst = (['critical', 'high', 'medium', 'low'] as const).find((s) => sev[s])
                return (
                  <tr key={a.id} tabIndex={0} onClick={() => nav(`/audits/${a.id}`)} onKeyDown={(e) => e.key === 'Enter' && nav(`/audits/${a.id}`)}
                    className="cursor-pointer border-b border-line/60 transition-colors duration-[120ms] hover:bg-surface-2 focus-visible:bg-surface-2">
                    <td className="px-5 py-3.5 font-mono text-[12.5px]">{repoOf[a.project_id] ?? a.project_id}</td>
                    <td className="px-5 py-3.5"><AuditStatusBadge status={a.status} /></td>
                    <td className="px-5 py-3.5 capitalize text-muted">{a.depth}</td>
                    <td className="px-5 py-3.5">
                      {a.status === 'completed' ? (
                        <span className="flex items-center gap-2">
                          <span className="font-mono">{a.counts?.candidates ?? 0}</span>
                          {worst && <SeverityBadge s={worst} />}
                        </span>
                      ) : <span className="text-faint">—</span>}
                    </td>
                    <td className="px-5 py-3.5 text-muted">{timeAgo(a.created_at)}</td>
                    <td className="px-5 py-3.5 font-mono text-[12px] text-muted">
                      {duration((a as { started_at?: string }).started_at ?? a.created_at, a.finished_at)}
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
