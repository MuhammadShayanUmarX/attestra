import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, type Audit, type Finding } from '../api/client'
import { ReviewPanel } from '../components/ReviewPanel'
import { CodeBlock, DiffBlock, Empty, SeverityBadge, VerdictBadge } from '../components/audit'
import { Button, Panel, Skeleton } from '../components/ui'

/** U-05 Finding: what is wrong in plain words, where, the evidence, and how it will be proven. */

const PROOF_STEPS = [
  { agent: 'Reproducer', text: 'writes a test that should fail if this issue is real, and runs it in the sandbox.' },
  { agent: 'Fixer', text: 'proposes the smallest change that makes that test pass.' },
  { agent: 'Referee', text: 'reruns the proof and the fix twice, and a separate check confirms both.' },
  { agent: 'Reviewer', text: 'a named human expert signs the result before it reaches a certificate.' },
]

export function FindingDetail() {
  const { id = '' } = useParams()
  const q = useQuery({ queryKey: ['finding', id], queryFn: () => api<Finding>(`/findings/${id}`) })
  const auditId = q.data?.audit_id
  const audit = useQuery({ queryKey: ['audit', auditId], queryFn: () => api<Audit>(`/audits/${auditId}`), enabled: !!auditId })

  if (q.isLoading) return <Panel><Skeleton className="w-1/2" /><Skeleton className="mt-4 h-48" /></Panel>
  if (q.isError) {
    const e = q.error as ApiError
    return <Empty title={e.status === 404 ? 'Finding not found' : 'Could not load this finding'} body={e.message}
      action={<Link to="/findings"><Button variant="secondary">All findings</Button></Link>} />
  }
  const f = q.data!
  const loc = f.location
  return (
    <>
      <nav aria-label="Breadcrumb" className="label mb-2">
        <Link to="/audits" className="hover:text-paper">Audits</Link> / <Link to={`/audits/${f.audit_id}`} className="hover:text-paper">{f.audit_id}</Link> / finding
      </nav>
      <header className="mb-8 max-w-[860px]">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge s={f.severity} />
          <VerdictBadge v={f.verdict} />
          <span className="font-mono text-[11.5px] uppercase tracking-wider text-faint">{f.category}</span>
        </div>
        <h1 className="display mt-3 text-[38px] leading-[1.1]">{f.title}</h1>
        <p className="mt-3 text-[16px] leading-relaxed text-paper/85">{f.summary}</p>
      </header>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-5">
          <Panel title="Evidence" meta={loc ? `${loc.file}:${loc.start_line}${loc.end_line && loc.end_line !== loc.start_line ? `–${loc.end_line}` : ''}` : undefined}>
            {f.snippet ? (
              <CodeBlock code={f.snippet} start={loc?.start_line ?? 1} file={loc?.file} />
            ) : (
              <p className="text-muted">The code excerpt was removed after the retention period.</p>
            )}
            <p className="mt-3 text-[12px] text-faint">At most 20 lines are kept. Your full source code was deleted when the audit finished.</p>
          </Panel>

          {f.referee && (
            <div className={`rounded-panel border border-l-2 px-5 py-3.5 text-[13.5px] ${f.referee.proof === 'upheld' ? 'border-line border-l-verify' : 'border-line border-l-ember'}`}>
              <b className={f.referee.proof === 'upheld' ? 'text-verify' : 'text-ember'}>
                {f.referee.proof === 'upheld' ? (f.referee.fix === 'upheld' ? 'Referee upheld the proof and the fix.' : 'Referee upheld the proof.') : 'Referee overturned the proof.'}
              </b>{' '}
              <span className="text-muted">{f.referee.notes}</span>
              {f.referee.runs && (
                <div className="mt-1.5 font-mono text-[11.5px] text-faint">
                  current code: {f.referee.runs.before?.join(' · ')}{f.referee.runs.after ? `  ·  with fix: ${f.referee.runs.after.join(' · ')}` : ''}
                </div>
              )}
            </div>
          )}

          <Panel title="Proof" meta={f.verdict === 'unconfirmed' ? 'not yet proven' : undefined}>
            {f.repro ? (
              <div className="space-y-4">
                {f.repro.explanation && <p className="text-[14px] leading-relaxed">{f.repro.explanation}</p>}
                <dl className="grid grid-cols-3 gap-4 font-mono text-[12.5px]">
                  <div><dt className="label">Test</dt><dd className="mt-1 break-all">{f.repro.test_path}</dd></div>
                  <div><dt className="label">Current code</dt><dd className="mt-1 text-critical uppercase">{f.repro.before === 'fail' ? 'fails' : f.repro.before}</dd></div>
                  <div><dt className="label">After fix</dt><dd className={`mt-1 uppercase ${f.repro.after === 'pass' ? 'text-verify' : 'text-faint'}`}>{f.repro.after ?? 'not fixed yet'}</dd></div>
                </dl>
                {f.repro.test_code && <CodeBlock code={f.repro.test_code.trimEnd()} file={f.repro.test_path} />}
                {f.repro.output && (
                  <details className="group rounded-panel border border-line">
                    <summary className="cursor-pointer select-none px-4 py-2 font-mono text-[11.5px] text-faint hover:text-paper">pytest output from the failing run</summary>
                    <pre className="max-h-80 overflow-auto border-t border-line bg-sunken px-4 py-3 font-mono text-[12px] leading-[1.6] text-muted">{f.repro.output}</pre>
                  </details>
                )}
                <p className="text-[12px] text-faint">Run in an isolated sandbox with no network. The finding counts only because this test failed at an assertion.</p>
              </div>
            ) : (
              <>
                <p className="text-[13.5px] text-muted">
                  A model flagged this from the code. We don’t count it as an issue until a test proves it.
                </p>
                <ol className="mt-4 space-y-3">
                  {PROOF_STEPS.map((s, i) => (
                    <li key={s.agent} className="flex gap-3 text-[13px]">
                      <span className="grid h-5 w-5 flex-none place-items-center rounded-full border border-line-strong font-mono text-[10px] text-faint">{i + 1}</span>
                      <span><b className="font-medium">{s.agent}</b> <span className="text-muted">{s.text}</span></span>
                    </li>
                  ))}
                </ol>
              </>
            )}
          </Panel>

          {f.fix && (
            <Panel title="Fix" meta={<span className="text-verify">verified</span>}>
              <p className="text-[14px] leading-relaxed">{f.fix.reason}</p>
              <dl className="mt-4 grid grid-cols-2 gap-4 font-mono text-[12.5px]">
                <div><dt className="label">Proof test</dt><dd className="mt-1 text-verify uppercase">passes with fix</dd></div>
                <div><dt className="label">Project tests</dt><dd className="mt-1">
                  {f.repro?.suite_total ? `${f.repro.suite_passed} of ${f.repro.suite_total} pass · no new failures` : 'none in the repo'}
                </dd></div>
              </dl>
              <DiffBlock diff={f.fix.diff ?? ""} />
              <p className="mt-3 text-[12px] text-faint">Not applied to your repository. A reviewer signs it off before a pull request is opened.</p>
            </Panel>
          )}
        </div>

        <aside className="space-y-5">
          {audit.data && <ReviewPanel key={f.id + (f.review_state ?? '')} f={f} auditDone={audit.data.status === 'completed'} />}
          <Panel title="Compliance">
            {f.mappings?.length ? (
              <ul className="space-y-2 text-[13px]">
                {f.mappings.map((m) => (
                  <li key={m.framework + m.control} className="flex items-baseline justify-between gap-3">
                    <span className="text-muted">{m.framework}</span>
                    <span className="font-mono">{m.control}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="text-muted">No framework mapping.</p>}
          </Panel>
          <Panel title="Details">
            <dl className="space-y-2.5 text-[13px]">
              {[
                ['Status', f.status],
                ['Rule', f.rule_id ?? '—'],
                ['Review', f.review_state ?? 'pending'],
                ['Fingerprint', f.fingerprint?.slice(0, 12)],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-3">
                  <dt className="text-muted">{k}</dt><dd className="truncate font-mono text-[12px]">{v}</dd>
                </div>
              ))}
            </dl>
          </Panel>
        </aside>
      </div>
    </>
  )
}
