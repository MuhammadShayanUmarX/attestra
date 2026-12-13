import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, type Page, type Schemas } from '../api/client'
import { Empty, SeverityBadge } from '../components/audit'
import { SEVERITIES, timeAgo } from '../lib/audit'
import { Button, Kpi, Panel, Skeleton } from '../components/ui'
import type { Site } from './Websites'

type Scan = Schemas['SiteScan']
const CHECK_NAMES: Record<string, string> = {
  https: 'HTTPS', headers: 'Security headers', cookies: 'Cookies', cors: 'Cross-site access',
  'exposed-files': 'Exposed files', 'secrets-in-javascript': 'Keys in JavaScript',
}

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <button type="button" onClick={() => { navigator.clipboard?.writeText(text); setDone(true); setTimeout(() => setDone(false), 1200) }}
      className="rounded-control border border-line px-2 py-1 font-mono text-[11px] text-muted hover:border-line-strong hover:text-paper">
      {done ? 'copied' : 'copy'}
    </button>
  )
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center gap-3">
      <span className="label w-20 flex-none">{label}</span>
      <code className="min-w-0 flex-1 truncate rounded-control border border-line bg-sunken px-2.5 py-1.5 font-mono text-[12.5px]">{value}</code>
      <Copy text={value} />
    </div>
  )
}

function Verify({ site }: { site: Site }) {
  const qc = useQueryClient()
  const [tab, setTab] = useState<'file' | 'dns'>('file')
  const v = useMutation({
    mutationFn: () => api<Site>(`/sites/${site.id}/verify`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['site', site.id] }),
  })
  const file = site.verification.file!, dns = site.verification.dns!
  return (
    <Panel title="Prove you own this website" meta="one of the two">
      <div role="tablist" className="mb-4 flex gap-1.5">
        {(['file', 'dns'] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} type="button" onClick={() => setTab(t)}
            className={`rounded-control border px-3 py-1.5 text-[12.5px] ${tab === t ? 'border-ember bg-ember/10' : 'border-line text-muted hover:text-paper'}`}>
            {t === 'file' ? 'Upload a file' : 'Add a DNS record'}
          </button>
        ))}
      </div>
      {tab === 'file' ? (
        <div className="space-y-2.5">
          <p className="text-[13.5px] text-muted">Create this file on your website, with exactly this text inside:</p>
          <Field label="Address" value={file.url!} />
          <Field label="Contents" value={file.content!} />
        </div>
      ) : (
        <div className="space-y-2.5">
          <p className="text-[13.5px] text-muted">Add this record where you manage your domain. It can take a few minutes to appear.</p>
          <Field label="Name" value={dns.name!} />
          <Field label="Type" value={dns.type!} />
          <Field label="Value" value={dns.value!} />
        </div>
      )}
      {v.error && <p role="alert" className="mt-4 text-[12.5px] text-critical">{v.error instanceof ApiError ? v.error.message : 'Could not check.'}</p>}
      <div className="mt-5 flex items-center gap-3">
        <Button loading={v.isPending} onClick={() => v.mutate()}>Check now</Button>
        <span className="text-[12px] text-faint">You can remove the file or record after the first scan; we ask again after 30 days.</span>
      </div>
    </Panel>
  )
}

function ScanResults({ scan }: { scan: Scan }) {
  const items = scan.findings ?? []
  const counts = scan.counts ?? {}
  if (scan.status === 'failed') {
    return <Panel title="Scan stopped"><p className="text-[13.5px] text-muted">{scan.error?.message ?? 'The scan could not finish.'}</p></Panel>
  }
  if (scan.status !== 'completed') {
    return (
      <Panel title="Checking your website" meta={scan.status}>
        <div className="space-y-3">{Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-10" />)}</div>
        <p className="mt-3 text-[12px] text-faint">Usually under a minute. We make about 20 polite requests, like a normal visitor.</p>
      </Panel>
    )
  }
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Critical" value={counts.critical ?? 0} tone={counts.critical ? 'critical' : undefined} />
        <Kpi label="High" value={counts.high ?? 0} />
        <Kpi label="Medium + low" value={(counts.medium ?? 0) + (counts.low ?? 0)} />
        <Kpi label="Checks run" value={scan.checks_run?.length ?? 0} note={`${scan.scripts ?? 0} script${scan.scripts === 1 ? '' : 's'} read`} />
      </div>
      <Panel className="p-0" title={<span className="px-5">What anyone can see</span>} meta={<span className="px-5">checked {timeAgo(scan.finished_at ?? scan.created_at!)}</span>}>
        {items.length === 0 ? <Empty title="Nothing found from the outside" body="Good start. The checks below all passed." /> : (
          <ul>
            {items.map((f, i) => (
              <li key={f.check + i} className="border-t border-line/60 px-5 py-4">
                <div className="flex items-start gap-3">
                  <SeverityBadge s={f.severity} />
                  <div className="min-w-0 flex-1">
                    <div className="font-medium">{f.title}</div>
                    <p className="mt-1 text-[13.5px] leading-relaxed text-muted">{f.summary}</p>
                    <p className="mt-2 text-[13px]"><span className="label mr-2">Fix</span>{f.fix}</p>
                    {(f.evidence || f.url) && (
                      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11.5px] text-faint">
                        {f.evidence && <span>found: {f.evidence}</span>}
                        {f.url && <span className="truncate">{f.url}</span>}
                      </div>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <div className="flex flex-wrap gap-2 font-mono text-[11.5px] text-faint">
        {(scan.checks_run ?? []).map((c) => <span key={c} className="rounded-control border border-line px-2 py-1">✓ {CHECK_NAMES[c] ?? c}</span>)}
        {scan.depth === 'public' && <span className="px-2 py-1 text-faint">public check · hidden files not probed</span>}
      </div>
    </>
  )
}

export function WebsiteDetail() {
  const { id } = useParams()
  const qc = useQueryClient()
  const site = useQuery({ queryKey: ['site', id], queryFn: () => api<Site>(`/sites/${id}`) })
  const scans = useQuery({
    queryKey: ['site-scans', id], queryFn: () => api<Page<Scan>>(`/sites/${id}/scans`), enabled: !!site.data,
    refetchInterval: (q) => (['queued', 'running'].includes(q.state.data?.items[0]?.status ?? '') ? 1500 : false),
  })
  const start = useMutation({
    mutationFn: () => api<Scan>(`/sites/${id}/scans`, { method: 'POST' }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['site-scans', id] }); qc.invalidateQueries({ queryKey: ['sites'] }) },
  })
  if (site.isLoading) return <Skeleton className="h-40" />
  if (!site.data) return <Empty title="Website not found" body="It may have been removed." />
  const s = site.data
  const latest = scans.data?.items[0]
  const busy = latest && ['queued', 'running'].includes(latest.status)
  const worst = latest?.status === 'completed' ? latest.worst : null

  return (
    <>
      <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="label"><Link to="/websites" className="hover:text-paper">Websites</Link> / check</div>
          <h1 className="display mt-1 break-all text-[34px]">{s.origin.replace(/^https?:\/\//, '')}</h1>
          <div className="mt-2 font-mono text-[12px] text-faint">
            {s.verified ? <span className="text-verify">ownership verified · {s.verified_method}</span> : <span className="text-ember">ownership not verified</span>}
          </div>
        </div>
        <Button loading={start.isPending} disabled={!!busy} onClick={() => start.mutate()}>{latest ? 'Scan again' : s.verified ? 'Run full scan' : 'Run public check'}</Button>
      </header>
      {start.error && <p role="alert" className="mb-4 text-[12.5px] text-critical">{start.error instanceof ApiError ? start.error.message : 'Could not start.'}</p>}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-5">
          {latest ? <ScanResults scan={latest} /> : (
            <Panel><Empty title="Ready when you are" body={s.verified
              ? 'Run the full scan: everything a visitor sees, plus a search for exposed files.'
              : 'The public check needs nothing from you. It loads your home page and its scripts, exactly as a visitor\'s browser does.'} /></Panel>
          )}
          {!s.verified && (
            <Panel title="Want the deeper check?">
              <p className="mb-4 text-[13px] text-muted">
                The public check never asks for hidden files. To also look for exposed <code>.env</code>, <code>.git</code> and backup files, prove you own the site first.
              </p>
              <Verify site={s} />
            </Panel>
          )}
        </div>
        <aside className="space-y-5">
          <Panel title="Go deeper">
            <p className="text-[13.5px] leading-relaxed">
              {worst && (SEVERITIES.indexOf(worst as never) <= 1)
                ? 'This check only sees the outside. Problems this serious usually have a cause in the code.'
                : 'This check only sees the outside: most real problems live in the code.'}
            </p>
            <p className="mt-2 text-[13px] text-muted">
              Connect GitHub (read-only, repos you pick) and Attestra proves each issue with a test, writes a fix, and a person signs it off.
            </p>
            <Link to="/repositories" className="mt-4 inline-block"><Button variant="secondary">Connect GitHub</Button></Link>
          </Panel>
          <Panel title="What we do and don’t do">
            <ul className="space-y-2 text-[12.5px] text-muted">
              <li>Only what a normal visitor can see. No logins, no attacks, no form submissions.</li>
              <li>About 20 requests per scan, identified as AttestraScanner.</li>
              <li>Keys we find are stored masked; we keep only the first characters.</li>
            </ul>
          </Panel>
        </aside>
      </div>
    </>
  )
}
