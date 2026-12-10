import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError, type Page, type Schemas } from '../api/client'
import { Empty, SeverityBadge } from '../components/audit'
import { timeAgo } from '../lib/audit'
import { Button, Panel, Skeleton } from '../components/ui'

export type Site = Schemas['Site']

/** Free outside-in website scan: the no-access first step before connecting code. */
export function Websites() {
  const qc = useQueryClient()
  const nav = useNavigate()
  const [url, setUrl] = useState('')
  const q = useQuery({ queryKey: ['sites'], queryFn: () => api<Page<Site>>('/sites') })
  const add = useMutation({
    mutationFn: () => api<Site>('/sites', { method: 'POST', body: JSON.stringify({ url }) }),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ['sites'] }); nav(`/websites/${s.id}`) },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (url.trim()) add.mutate() }
  const items = q.data?.items ?? []

  return (
    <>
      <header className="mb-8">
        <div className="label">Northwind Studio · Websites</div>
        <h1 className="display mt-1 text-[36px]">Website check</h1>
        <p className="mt-2 max-w-[64ch] text-[14px] text-muted">
          Free, and no code access needed. We look only at what anyone on the internet can already see: keys left in your
          JavaScript, files that should be private, and missing browser protections.
        </p>
      </header>

      <Panel className="mb-6">
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          <label className="min-w-[280px] flex-1 text-[12px]">
            <span className="label">Website address</span>
            <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="shop.example.com" autoComplete="off" spellCheck={false}
              className="mt-1 w-full rounded-control border border-line bg-sunken px-3 py-2 font-mono text-[13.5px] outline-none focus:border-ember" />
          </label>
          <Button type="submit" loading={add.isPending} disabled={!url.trim()}>Add website</Button>
        </form>
        {add.error && <p role="alert" className="mt-3 text-[12.5px] text-critical">{add.error instanceof ApiError ? add.error.message : 'Could not add the website.'}</p>}
        <p className="mt-3 text-[12px] text-faint">You’ll prove you own it first. We never scan a website for someone who doesn’t control it.</p>
      </Panel>

      <Panel className="p-0">
        {q.isLoading ? (
          <div className="space-y-4 p-5">{Array.from({ length: 2 }, (_, i) => <Skeleton key={i} className="h-12" />)}</div>
        ) : items.length === 0 ? (
          <Empty title="No websites yet" body="Add your website above to run your first free check." />
        ) : (
          <ul>
            {items.map((s) => (
              <li key={s.id} className="border-b border-line/60 last:border-0">
                <Link to={`/websites/${s.id}`} className="flex items-center gap-4 px-5 py-4 transition-colors duration-[120ms] hover:bg-surface-2">
                  <span className="min-w-0 flex-1 truncate font-mono text-[13.5px]">{s.origin}</span>
                  {!s.verified ? <span className="font-mono text-[11.5px] text-ember">verify ownership</span>
                    : s.last_scan?.status === 'completed' ? (
                      <span className="flex items-center gap-2 font-mono text-[11.5px] text-faint">
                        {s.last_scan.worst ? <SeverityBadge s={s.last_scan.worst} /> : <span className="text-verify">no issues</span>}
                        checked {timeAgo(s.last_scan.at)}
                      </span>
                    ) : <span className="font-mono text-[11.5px] text-faint">{s.last_scan ? s.last_scan.status : 'ready to scan'}</span>}
                  <span className="font-mono text-[12px] text-ember">Open →</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </>
  )
}
