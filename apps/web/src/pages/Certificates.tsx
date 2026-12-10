import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError, type Page, type Project, type Schemas } from '../api/client'
import { Empty } from '../components/audit'
import { timeAgo } from '../lib/audit'
import { Button, Panel, Skeleton } from '../components/ui'

export type Certificate = Schemas['Certificate']
const TONE: Record<string, string> = {
  valid: 'text-verify border-verify/50', expiring: 'text-medium border-medium/50',
  expired: 'text-faint border-line-strong', revoked: 'text-critical border-critical/60',
}

export function CertStatus({ s }: { s: string }) {
  return <span className={`rounded-control border px-2 py-0.5 font-mono text-[11px] uppercase ${TONE[s] ?? TONE.expired}`}>{s}</span>
}

function Row({ c, repo }: { c: Certificate; repo: string }) {
  const qc = useQueryClient()
  const [revoking, setRevoking] = useState(false)
  const [reason, setReason] = useState('')
  const [copied, setCopied] = useState(false)
  const revoke = useMutation({
    mutationFn: () => api(`/certificates/${c.id}/revoke`, { method: 'POST', body: JSON.stringify({ reason }) }),
    onSuccess: () => { setRevoking(false); qc.invalidateQueries({ queryKey: ['certificates'] }) },
  })
  const md = `[![Attestra](${c.badge_url})](${c.verify_url})`
  return (
    <li className="border-t border-line/60 px-5 py-4 first:border-0">
      <div className="flex flex-wrap items-center gap-4">
        <CertStatus s={c.status} />
        <div className="min-w-0 flex-1">
          <div className="font-medium">{c.payload?.subject ?? repo}</div>
          <div className="mt-0.5 font-mono text-[11.5px] text-faint">
            {repo} @ {c.payload?.commit_sha?.slice(0, 10)} · issued {timeAgo(c.issued_at)} · until {new Date(c.expires_at).toLocaleDateString()}
          </div>
        </div>
        {c.badge_url && <img src={c.badge_url} alt={`Attestra ${c.status}`} height={20} />}
        <a href={c.verify_url} target="_blank" rel="noreferrer" className="font-mono text-[12px] text-ember hover:underline">Public page ↗</a>
        <button type="button" onClick={() => { navigator.clipboard?.writeText(md); setCopied(true); setTimeout(() => setCopied(false), 1200) }}
          className="rounded-control border border-line px-2 py-1 font-mono text-[11px] text-muted hover:text-paper">{copied ? 'copied' : 'copy badge'}</button>
        {c.status !== 'revoked' && !revoking && (
          <button type="button" onClick={() => setRevoking(true)} className="font-mono text-[11.5px] text-faint hover:text-critical">revoke</button>
        )}
      </div>
      {c.status === 'revoked' && c.revoked_reason && <p className="mt-2 text-[12.5px] text-muted">Revoked: {c.revoked_reason}</p>}
      {revoking && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why? Shown on the public page." maxLength={500}
            className="min-w-[280px] flex-1 rounded-control border border-line bg-sunken px-2.5 py-1.5 text-[13px]" />
          <Button variant="secondary" disabled={reason.trim().length < 5} loading={revoke.isPending} onClick={() => revoke.mutate()}>Revoke</Button>
          <Button variant="secondary" onClick={() => setRevoking(false)}>Cancel</Button>
          {revoke.error && <span className="text-[12px] text-critical">{revoke.error instanceof ApiError ? revoke.error.message : 'Failed'}</span>}
        </div>
      )}
    </li>
  )
}

export function Certificates() {
  const q = useQuery({ queryKey: ['certificates'], queryFn: () => api<Page<Certificate>>('/certificates') })
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api<Page<Project>>('/projects?limit=100') })
  const repoOf = Object.fromEntries((projects.data?.items ?? []).map((p) => [p.id, p.repo.full_name]))
  const items = q.data?.items ?? []
  return (
    <>
      <header className="mb-8">
        <div className="label">Northwind Studio · Certificates</div>
        <h1 className="display mt-1 text-[36px]">Certificates</h1>
        <p className="mt-2 max-w-[64ch] text-[14px] text-muted">
          A signed statement that a named reviewer checked an audit of one exact code version. Your client can share the public
          page or the badge; anyone can check the signature.
        </p>
      </header>
      <Panel className="p-0">
        {q.isLoading ? <div className="space-y-4 p-5">{Array.from({ length: 2 }, (_, i) => <Skeleton key={i} className="h-12" />)}</div>
          : items.length === 0 ? (
            <Empty title="No certificates yet" body="Issue one from a completed audit once every result is signed and no critical or high issue is open."
              action={<Link to="/audits"><Button variant="secondary">Go to audits</Button></Link>} />
          ) : <ul>{items.map((c) => <Row key={c.id} c={c} repo={repoOf[c.project_id] ?? c.payload?.repository ?? ''} />)}</ul>}
      </Panel>
    </>
  )
}
