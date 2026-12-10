import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, ApiError, type Finding, type Me } from '../api/client'
import { timeAgo } from '../lib/audit'
import { Button, Panel } from './ui'

type Check = 'severity_correct' | 'summary_accurate' | 'proof_meaningful' | 'fix_safe'
const CHECKS: { key: Check; label: string; applies: (f: Finding) => boolean }[] = [
  { key: 'severity_correct', label: 'The severity is right for this client', applies: () => true },
  { key: 'summary_accurate', label: 'The title and explanation are accurate and clear', applies: () => true },
  { key: 'proof_meaningful', label: 'The proof test really shows this problem', applies: (f) => f.verdict === 'confirmed' || f.verdict === 'verified' },
  { key: 'fix_safe', label: 'The fix is safe to merge', applies: (f) => !!f.fix },
]
const SIGNERS = ['owner', 'lead', 'reviewer']
const DECISION: Record<string, string> = { approved: 'Approved', edited: 'Approved with corrections', rejected: 'Rejected' }

export function ReviewPanel({ f, auditDone }: { f: Finding; auditDone: boolean }) {
  const qc = useQueryClient()
  const me = useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/me') })
  const checks = CHECKS.filter((c) => c.applies(f))
  const [ticked, setTicked] = useState<Record<string, boolean>>({})
  const [note, setNote] = useState('')
  const [editing, setEditing] = useState(false)
  const [severity, setSeverity] = useState(f.severity)
  const [title, setTitle] = useState(f.title)

  const submit = useMutation({
    mutationFn: (decision: 'approved' | 'rejected' | 'edited') => {
      const edits = decision === 'edited'
        ? { ...(severity !== f.severity && { severity }), ...(title.trim() !== f.title && { title: title.trim() }) }
        : undefined
      const checklist = Object.fromEntries(CHECKS.map((c) => [c.key, !!ticked[c.key] || !c.applies(f)]))
      return api(`/findings/${f.id}/review`, { method: 'POST', body: JSON.stringify({ decision, checklist, note, edits }) })
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['finding', f.id] })
      qc.invalidateQueries({ queryKey: ['review-queue'] })
    },
  })

  if (f.review) {
    return (
      <Panel title="Sign-off" meta={<span className={f.review_state === 'rejected' ? 'text-ember' : 'text-verify'}>{DECISION[f.review.decision ?? ''] ?? f.review.decision}</span>}>
        <p className="text-[13.5px]">Signed {timeAgo(f.review.signed_at ?? '')} by <span className="font-mono">{f.review.reviewer_id}</span></p>
        {f.review.note && <p className="mt-2 text-[13.5px] text-muted">“{f.review.note}”</p>}
        {f.original && Object.keys(f.original).length > 0 && (
          <p className="mt-2 font-mono text-[11.5px] text-faint">
            corrected: {Object.entries(f.original).map(([k, v]) => `${k} was “${String(v)}”`).join(' · ')}
          </p>
        )}
        <p className="mt-3 text-[12px] text-faint">Reviews can’t be changed after signing.</p>
      </Panel>
    )
  }
  if (!auditDone) return null
  if (me.data && !SIGNERS.includes(me.data.role)) {
    return <Panel title="Sign-off"><p className="text-[13px] text-muted">Waiting for an owner, lead or reviewer to sign this off.</p></Panel>
  }

  const allTicked = checks.every((c) => ticked[c.key])
  const err = submit.error instanceof ApiError ? submit.error.message : submit.error ? 'Could not save the review.' : null
  const changed = severity !== f.severity || title.trim() !== f.title

  return (
    <Panel title="Sign-off" meta="your decision is final">
      <fieldset className="space-y-2.5">
        <legend className="sr-only">Checklist</legend>
        {checks.map((c) => (
          <label key={c.key} className="flex cursor-pointer items-start gap-2.5 text-[13px]">
            <input type="checkbox" className="mt-0.5 accent-[var(--color-verify)]" checked={!!ticked[c.key]}
              onChange={(e) => setTicked((t) => ({ ...t, [c.key]: e.target.checked }))} />
            <span>{c.label}</span>
          </label>
        ))}
      </fieldset>

      {editing && (
        <div className="mt-4 space-y-3 rounded-panel border border-line p-3">
          <label className="block text-[12px]"><span className="label">Title</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120}
              className="mt-1 w-full rounded-control border border-line bg-sunken px-2.5 py-1.5 text-[13px]" />
          </label>
          <label className="block text-[12px]"><span className="label">Severity</span>
            <select value={severity} onChange={(e) => setSeverity(e.target.value as Finding['severity'])}
              className="mt-1 w-full rounded-control border border-line bg-sunken px-2.5 py-1.5 text-[13px] capitalize">
              {['critical', 'high', 'medium', 'low', 'info'].map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
        </div>
      )}

      <label className="mt-4 block text-[12px]"><span className="label">Note {editing ? '' : '(needed to reject)'}</span>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={2000}
          className="mt-1 w-full resize-y rounded-control border border-line bg-sunken px-2.5 py-1.5 text-[13px]" />
      </label>

      {err && <p role="alert" className="mt-3 text-[12.5px] text-critical">{err}</p>}

      <div className="mt-4 flex flex-wrap gap-2">
        {editing ? (
          <>
            <Button disabled={!allTicked || !changed} loading={submit.isPending} onClick={() => submit.mutate('edited')}>Approve with corrections</Button>
            <Button variant="secondary" onClick={() => { setEditing(false); setTitle(f.title); setSeverity(f.severity) }}>Cancel</Button>
          </>
        ) : (
          <>
            <Button disabled={!allTicked} loading={submit.isPending && submit.variables === 'approved'} onClick={() => submit.mutate('approved')}>Approve</Button>
            <Button variant="secondary" onClick={() => setEditing(true)}>Correct…</Button>
            <Button variant="secondary" disabled={note.trim().length < 10} loading={submit.isPending && submit.variables === 'rejected'}
              onClick={() => submit.mutate('rejected')}>Reject</Button>
          </>
        )}
      </div>
    </Panel>
  )
}
