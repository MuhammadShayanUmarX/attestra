import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError, newIdempotencyKey, type Audit, type Me, type Page, type Project } from '../api/client'
import { Button } from './ui'

const DEPTHS = [
  { id: 'quick', name: 'Quick', credits: 1, note: 'Map + security scan. About 5 minutes.' },
  { id: 'full', name: 'Full', credits: 2, note: 'Every agent, deeper review, fixes as pull requests.' },
] as const

/** Native <dialog>: focus trap, Esc to close and inert background come from the browser. */
export function NewAuditDialog({ open, onClose, projectId }: { open: boolean; onClose: () => void; projectId?: string }) {
  const ref = useRef<HTMLDialogElement>(null)
  const nav = useNavigate()
  const qc = useQueryClient()
  const me = useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/me'), enabled: open })
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api<Page<Project>>('/projects?limit=100'), enabled: open })
  const [project, setProject] = useState(projectId ?? '')
  const [depth, setDepth] = useState<'quick' | 'full'>('quick')
  const [key] = useState(newIdempotencyKey) // one key per dialog: double clicks can't double-charge

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])

  const items = projects.data?.items ?? []
  const chosen = project || items[0]?.id || ''
  const cost = DEPTHS.find((d) => d.id === depth)!.credits

  const start = useMutation({
    mutationFn: () => api<Audit>('/audits', {
      method: 'POST', headers: { 'Idempotency-Key': key }, body: JSON.stringify({ project_id: chosen, depth }),
    }),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['audits'] })
      qc.invalidateQueries({ queryKey: ['me'] })
      onClose()
      nav(`/audits/${a.id}`)
    },
  })
  const err = start.error as ApiError | null

  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="new-audit-title"
      className="m-auto w-[560px] max-w-[calc(100vw-32px)] rounded-card border border-line-strong bg-surface p-0 text-paper shadow-[0_30px_80px_-20px_rgba(0,0,0,.8)] backdrop:bg-ink/70 backdrop:backdrop-blur-sm">
      <form method="dialog" onSubmit={(e) => { e.preventDefault(); start.mutate() }} className="p-6">
        <div className="label">New audit</div>
        <h2 id="new-audit-title" className="display mt-1 text-[28px]">What should we audit?</h2>

        <label htmlFor="audit-project" className="label mt-6 mb-1.5 block">Project</label>
        {items.length === 0 && !projects.isLoading ? (
          <p className="text-[13px] text-muted">No projects yet. <Link to="/repositories" onClick={onClose} className="text-ember hover:underline">Connect a repository</Link> first.</p>
        ) : (
          <select id="audit-project" value={chosen} onChange={(e) => setProject(e.target.value)}
            className="h-10 w-full rounded-control border border-line-strong bg-sunken px-3 font-mono text-[13px] focus:border-ember focus:outline-none">
            {items.map((p) => <option key={p.id} value={p.id}>{p.repo.full_name}</option>)}
          </select>
        )}

        <fieldset className="mt-5">
          <legend className="label mb-1.5">Depth</legend>
          <div className="grid grid-cols-2 gap-2">
            {DEPTHS.map((d) => (
              <label key={d.id} className={`cursor-pointer rounded-panel border p-4 transition-colors duration-[120ms] ${depth === d.id ? 'border-ember bg-ember/[.06]' : 'border-line hover:border-line-strong'}`}>
                <input type="radio" name="depth" value={d.id} checked={depth === d.id} onChange={() => setDepth(d.id)} className="sr-only" />
                <div className="flex items-baseline justify-between">
                  <span className="font-semibold">{d.name}</span>
                  <span className="font-mono text-[11px] text-faint">{d.credits} credit{d.credits > 1 ? 's' : ''}</span>
                </div>
                <p className="mt-1 text-[12.5px] leading-snug text-muted">{d.note}</p>
              </label>
            ))}
          </div>
        </fieldset>

        {err && (
          <div role="alert" className="mt-5 rounded-control border border-l-2 border-critical/60 border-l-critical px-4 py-3 text-[13px]">
            {err.body?.code === 'model_key_required' ? (
              <>Add an AI model key first. <Link to="/settings" onClick={onClose} className="font-semibold text-ember hover:underline">Open Settings → AI models</Link></>
            ) : err.status === 402 ? (
              <>Not enough credits for a {depth} audit.</>
            ) : err.message}
          </div>
        )}

        <div className="mt-6 flex items-center justify-between border-t border-line pt-5">
          <span className="font-mono text-[11.5px] text-faint">
            {me.data ? `${me.data.credits} credits left · uses ${cost}` : ' '}
          </span>
          <div className="flex gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={start.isPending} disabled={!chosen}>Start audit</Button>
          </div>
        </div>
      </form>
    </dialog>
  )
}
