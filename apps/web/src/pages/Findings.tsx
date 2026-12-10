import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Finding, type Page, type Project } from '../api/client'
import { Empty, SeverityBadge, VerdictBadge } from '../components/audit'
import { SEVERITIES } from '../lib/audit'
import { Panel, Skeleton } from '../components/ui'

/** U-06 Findings across all projects, most severe first. */
export function Findings() {
  const [sev, setSev] = useState<string | null>(null)
  const q = useQuery({
    queryKey: ['findings-all', sev],
    queryFn: () => api<Page<Finding>>(`/findings?limit=200${sev ? `&severity=${sev}` : ''}`),
  })
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api<Page<Project>>('/projects?limit=100') })
  const repoOf = Object.fromEntries((projects.data?.items ?? []).map((p) => [p.id, p.repo.full_name]))
  const items = q.data?.items ?? []
  return (
    <>
      <header className="mb-8">
        <div className="label">Northwind Studio · Findings</div>
        <h1 className="display mt-1 text-[36px]">Findings</h1>
      </header>
      <div role="group" aria-label="Filter by severity" className="mb-4 flex flex-wrap gap-1.5">
        {[null, ...SEVERITIES].map((s) => (
          <button key={s ?? 'all'} type="button" aria-pressed={sev === s} onClick={() => setSev(s)}
            className={`rounded-control border px-3 py-1.5 font-mono text-[12px] capitalize transition-colors duration-[120ms] ${sev === s ? 'border-ember bg-ember/10 text-paper' : 'border-line text-muted hover:border-line-strong hover:text-paper'}`}>
            {s ?? 'all'}
          </button>
        ))}
      </div>
      <Panel className="p-0">
        {q.isLoading ? (
          <div className="space-y-4 p-5">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-10" />)}</div>
        ) : items.length === 0 ? (
          <Empty title="Nothing here" body={sev ? `No ${sev} findings.` : 'Findings appear here after your first audit.'} />
        ) : (
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line text-left">
                {['Severity', 'Issue', 'Repository', 'Location', 'Proof'].map((h) => <th key={h} className="label px-5 py-3 font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {items.map((f) => (
                <tr key={f.id} className="border-b border-line/60 transition-colors duration-[120ms] hover:bg-surface-2">
                  <td className="px-5 py-3.5"><SeverityBadge s={f.severity} /></td>
                  <td className="px-5 py-3.5"><Link to={`/findings/${f.id}`} className="font-medium hover:text-ember">{f.title}</Link></td>
                  <td className="px-5 py-3.5 font-mono text-[12px] text-muted">{repoOf[f.project_id ?? ''] ?? '—'}</td>
                  <td className="px-5 py-3.5 font-mono text-[12px] text-faint">{f.location?.file}:{f.location?.start_line}</td>
                  <td className="px-5 py-3.5"><VerdictBadge v={f.verdict} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </>
  )
}
