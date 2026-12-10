import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, type Client, type GitRepo, type Installation, type Page, type Project } from '../api/client'
import { Badge, Button, Panel, Skeleton } from '../components/ui'

/** U-02 Connect repositories: install the GitHub App, then choose which repos become projects. */

function GitHubGlyph() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="currentColor">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
    </svg>
  )
}

function Alert({ tone = 'critical', children }: { tone?: 'critical' | 'verify'; children: React.ReactNode }) {
  const c = tone === 'critical' ? 'border-critical/60 border-l-critical' : 'border-verify/50 border-l-verify'
  return <div role={tone === 'critical' ? 'alert' : 'status'} className={`rounded-control border border-l-2 px-4 py-3 text-[13px] ${c}`}>{children}</div>
}

function useInstall() {
  return useMutation({
    mutationFn: () => api<{ url: string }>('/github/install-url'),
    onSuccess: ({ url }) => { window.location.assign(url) },
  })
}

function InstallEmpty() {
  const install = useInstall()
  return (
    <Panel>
      <div className="grid gap-10 py-6 md:grid-cols-[1.1fr_1fr] md:items-center">
        <div className="px-2">
          <div className="label">Step 1 of 2</div>
          <h2 className="display mt-2 text-[30px] leading-tight">Give Attestra read-only access<br />to the repos you want audited.</h2>
          <p className="mt-3 max-w-[460px] text-muted">
            You choose the repositories on GitHub. We can read code and metadata — we can never push, merge or change settings.
            Pull requests with fixes come from your own account, after review.
          </p>
          <Button className="mt-6" loading={install.isPending} onClick={() => install.mutate()}>
            <GitHubGlyph /> Install the GitHub App
          </Button>
          {install.isError && <div className="mt-4"><Alert>{(install.error as Error).message}</Alert></div>}
        </div>
        <ul className="space-y-px overflow-hidden rounded-panel border border-line text-[13px]">
          {[
            ['Contents', 'Read', 'Clone into a single-use sandbox'],
            ['Metadata', 'Read', 'Names, branches, languages'],
            ['Pull requests', 'None', 'Fixes are opened by you'],
            ['Administration', 'None', 'No settings, no webhooks you didn’t approve'],
          ].map(([what, level, why]) => (
            <li key={what} className="flex items-center justify-between gap-4 bg-sunken px-4 py-3">
              <div>
                <div className="font-medium">{what}</div>
                <div className="text-[12px] text-faint">{why}</div>
              </div>
              <Badge tone={level === 'Read' ? 'verified' : 'neutral'}>{level}</Badge>
            </li>
          ))}
        </ul>
      </div>
    </Panel>
  )
}

function ClientPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const qc = useQueryClient()
  const clients = useQuery({ queryKey: ['clients'], queryFn: () => api<Page<Client>>('/clients') })
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const create = useMutation({
    mutationFn: (n: string) => api<Client>('/clients', { method: 'POST', body: JSON.stringify({ name: n }) }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ['clients'] }); onChange(c.id); setAdding(false); setName('') },
  })
  const field = 'h-9 rounded-control border border-line-strong bg-sunken px-3 text-[13px] text-paper focus:border-ember focus:outline-none'

  if (adding) {
    return (
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(name.trim()) }}>
        <label className="sr-only" htmlFor="new-client">New client name</label>
        <input id="new-client" autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Client name" className={`${field} w-52`} />
        <Button type="submit" loading={create.isPending}>Add</Button>
        <Button type="button" variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
      </form>
    )
  }
  return (
    <div className="flex items-center gap-2">
      <label className="sr-only" htmlFor="client">Client</label>
      <select id="client" value={value} onChange={(e) => onChange(e.target.value)} className={`${field} w-52`}>
        <option value="">Choose a client…</option>
        {clients.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
      <Button type="button" variant="ghost" onClick={() => setAdding(true)}>+ New client</Button>
    </div>
  )
}

function RepoTable({ installation }: { installation: Installation }) {
  const qc = useQueryClient()
  const id = installation.installation_id
  const repos = useQuery({
    queryKey: ['repos', id],
    queryFn: () => api<{ items: GitRepo[] }>(`/github/installations/${id}/repos`),
  })
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [clientId, setClientId] = useState('')
  const [schedule, setSchedule] = useState<'on_pr' | 'weekly' | 'manual'>('on_pr')
  const [filter, setFilter] = useState('')

  const run = useMutation({
    mutationFn: () => api<{ created: Project[]; skipped: string[] }>('/github/import', {
      method: 'POST',
      body: JSON.stringify({ installation_id: id, client_id: clientId, repos: [...picked], schedule }),
    }),
    onSuccess: () => {
      setPicked(new Set())
      qc.invalidateQueries({ queryKey: ['repos', id] })
      qc.invalidateQueries({ queryKey: ['projects'] })
    },
  })

  const items = (repos.data?.items ?? []).filter((r) => r.full_name.toLowerCase().includes(filter.toLowerCase()))
  const open = items.filter((r) => !r.project_id)
  const allPicked = open.length > 0 && open.every((r) => picked.has(r.full_name))
  const toggle = (name: string) => setPicked((s) => { const n = new Set(s); if (n.has(name)) n.delete(name); else n.add(name); return n })

  return (
    <Panel
      title={<span className="flex items-center gap-2"><GitHubGlyph /> {installation.account_login}</span>}
      meta={`${repos.data?.items.length ?? '…'} repos shared · ${installation.repository_selection === 'all' ? 'all repositories' : 'selected repositories'}`}
    >
      {run.isSuccess && (
        <div className="mb-4">
          <Alert tone="verify">
            <b className="text-verify">{run.data.created.length} project{run.data.created.length === 1 ? '' : 's'} created.</b>{' '}
            <span className="text-muted">{run.data.skipped.length ? `${run.data.skipped.length} already connected, skipped.` : 'Ready for their first audit.'}</span>
          </Alert>
        </div>
      )}
      {run.isError && <div className="mb-4"><Alert>{(run.error as ApiError).message}</Alert></div>}

      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <label className="sr-only" htmlFor={`filter-${id}`}>Filter repositories</label>
        <input id={`filter-${id}`} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter repositories"
          className="h-9 w-64 rounded-control border border-line-strong bg-sunken px-3 text-[13px] focus:border-ember focus:outline-none" />
        <a href={`https://github.com/settings/installations/${id}`} target="_blank" rel="noreferrer" className="text-[12px] text-faint hover:text-paper">
          Change which repos are shared ↗
        </a>
      </div>

      {repos.isLoading ? (
        <div className="space-y-3 py-2">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-5" />)}</div>
      ) : repos.isError ? (
        <Alert>{(repos.error as Error).message}</Alert>
      ) : items.length === 0 ? (
        <p className="py-10 text-center text-muted">{filter ? 'No repositories match.' : 'No repositories are shared with Attestra yet.'}</p>
      ) : (
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left">
              <th className="w-10 pb-2">
                <input type="checkbox" aria-label="Select all unconnected repositories" checked={allPicked} disabled={open.length === 0}
                  onChange={() => setPicked(allPicked ? new Set() : new Set(open.map((r) => r.full_name)))} className="accent-[var(--color-ember)]" />
              </th>
              {['Repository', 'Language', 'Branch', 'Status'].map((h) => <th key={h} className="label pb-2 font-medium">{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {items.map((r) => {
              const connected = !!r.project_id
              return (
                <tr key={r.id} onClick={() => !connected && toggle(r.full_name)}
                  className={`border-b border-line/60 transition-colors duration-[120ms] ${connected ? 'text-faint' : 'cursor-pointer hover:bg-surface-2'} ${picked.has(r.full_name) ? 'bg-ember/[.06]' : ''}`}>
                  <td className="py-2.5" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" aria-label={`Select ${r.full_name}`} disabled={connected} checked={connected || picked.has(r.full_name)}
                      onChange={() => toggle(r.full_name)} className="accent-[var(--color-ember)]" />
                  </td>
                  <td className="py-2.5 font-mono text-[12.5px]">
                    {r.full_name}{r.private && <span className="ml-2 font-sans text-[11px] text-faint">private</span>}
                  </td>
                  <td className="py-2.5 text-muted">{r.language ?? '—'}</td>
                  <td className="py-2.5 font-mono text-[12px] text-muted">{r.default_branch}</td>
                  <td className="py-2.5">{connected ? <Badge tone="verified">Connected</Badge> : <Badge tone="neutral">Not connected</Badge>}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}

      <footer className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
        <div className="flex flex-wrap items-center gap-3">
          <ClientPicker value={clientId} onChange={setClientId} />
          <label className="sr-only" htmlFor={`schedule-${id}`}>Audit schedule</label>
          <select id={`schedule-${id}`} value={schedule} onChange={(e) => setSchedule(e.target.value as typeof schedule)}
            className="h-9 rounded-control border border-line-strong bg-sunken px-3 text-[13px] focus:border-ember focus:outline-none">
            <option value="on_pr">Audit every pull request</option>
            <option value="weekly">Audit weekly</option>
            <option value="manual">Audit manually</option>
          </select>
        </div>
        <Button disabled={picked.size === 0 || !clientId} loading={run.isPending} onClick={() => run.mutate()}>
          {picked.size === 0 ? 'Select repositories' : `Connect ${picked.size} repositor${picked.size === 1 ? 'y' : 'ies'}`}
        </Button>
      </footer>
    </Panel>
  )
}

export function Repositories() {
  const [params] = useSearchParams()
  const installs = useQuery({ queryKey: ['installations'], queryFn: () => api<Page<Installation>>('/github/installations') })
  const install = useInstall()
  const active = installs.data?.items.filter((i) => i.status === 'active') ?? []
  const inactive = installs.data?.items.filter((i) => i.status !== 'active') ?? []

  return (
    <>
      <header className="mb-8 flex items-end justify-between">
        <div>
          <div className="label">Northwind Studio · Repositories</div>
          <h1 className="display mt-1 text-[36px]">Connect repositories</h1>
        </div>
        {active.length > 0 && (
          <Button variant="secondary" loading={install.isPending} onClick={() => install.mutate()}><GitHubGlyph /> Add a GitHub account</Button>
        )}
      </header>

      {params.get('installed') && (
        <div className="mb-5"><Alert tone="verify"><b className="text-verify">GitHub connected.</b> <span className="text-muted">Now choose the repositories to audit and the client they belong to.</span></Alert></div>
      )}

      {installs.isLoading ? (
        <Panel><Skeleton className="w-1/3" /><Skeleton className="mt-4 h-24" /></Panel>
      ) : installs.isError ? (
        <Alert>{(installs.error as Error).message}</Alert>
      ) : active.length === 0 ? (
        <InstallEmpty />
      ) : (
        <div className="space-y-5">{active.map((i) => <RepoTable key={i.id} installation={i} />)}</div>
      )}

      {inactive.map((i) => (
        <div key={i.id} className="mt-5">
          <Alert><b className="text-critical">{i.account_login} is {i.status}.</b> <span className="text-muted">Its projects can’t be audited until the app is reinstalled.</span></Alert>
        </div>
      ))}
    </>
  )
}
