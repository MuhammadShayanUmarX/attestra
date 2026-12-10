/* Shared pieces for audit and finding screens. */
import type { ReactNode } from 'react'
import type { Audit, Finding } from '../api/client'
import { SEVERITIES } from '../lib/audit'
import { Badge, type Severity } from './ui'

export function SeverityBadge({ s }: { s: string }) {
  return <Badge tone={(SEVERITIES as string[]).includes(s) ? (s as Severity) : 'neutral'}>{s}</Badge>
}

export function AuditStatusBadge({ status }: { status: Audit['status'] }) {
  const map: Record<string, [Parameters<typeof Badge>[0]['tone'], string]> = {
    queued: ['neutral', 'Queued'],
    running: ['info', 'Running'],
    awaiting_review: ['medium', 'Awaiting review'],
    completed: ['verified', 'Completed'],
    failed: ['critical', 'Failed'],
    cancelled: ['neutral', 'Cancelled'],
  }
  const [tone, label] = map[status] ?? ['neutral', status]
  return (
    <span className="inline-flex items-center gap-1.5">
      {status === 'running' && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-info" aria-hidden />}
      <Badge tone={tone}>{label}</Badge>
    </span>
  )
}

export function VerdictBadge({ v }: { v: Finding['verdict'] }) {
  const map: Record<string, [Parameters<typeof Badge>[0]['tone'], string]> = {
    unconfirmed: ['neutral', 'Unconfirmed'],
    confirmed: ['high', 'Proven by test'],
    verified: ['verified', 'Fix verified'],
    rejected: ['neutral', 'Rejected'],
  }
  const [tone, label] = map[v] ?? ['neutral', v]
  return <Badge tone={tone}>{label}</Badge>
}

/** Code with real line numbers; highlighted lines get an ember gutter. */
export function CodeBlock({ code, start = 1, highlight, file }: { code: string; start?: number; highlight?: [number, number]; file?: ReactNode }) {
  const lines = code.split('\n')
  return (
    <figure className="overflow-hidden rounded-panel border border-line bg-sunken">
      {file && <figcaption className="border-b border-line px-4 py-2 font-mono text-[11.5px] text-faint">{file}</figcaption>}
      <pre className="overflow-x-auto py-2 font-mono text-[12.5px] leading-[1.7]">
        {lines.map((l, i) => {
          const n = start + i
          const hot = highlight && n >= highlight[0] && n <= highlight[1]
          return (
            <div key={i} className={`flex ${hot ? 'bg-critical/[.08] shadow-[inset_2px_0_0_var(--color-critical)]' : ''}`}>
              <span className="w-12 flex-none select-none pr-4 text-right text-faint">{n}</span>
              <code className="whitespace-pre pr-4 text-paper/90">{l || ' '}</code>
            </div>
          )
        })}
      </pre>
    </figure>
  )
}

export function Empty({ title, body, action }: { title: string; body: string; action?: ReactNode }) {
  return (
    <div className="py-14 text-center">
      <div className="mx-auto h-12 w-12 rotate-45 border border-dashed border-line-strong" />
      <h3 className="display mt-6 text-[22px]">{title}</h3>
      <p className="mx-auto mt-1 max-w-[420px] text-muted">{body}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function DiffBlock({ diff }: { diff: string }) {
  const lines = diff.replace(/\n$/, '').split('\n')
  return (
    <figure className="mt-4 overflow-hidden rounded-panel border border-line bg-sunken">
      <pre className="overflow-x-auto py-2 font-mono text-[12.5px] leading-[1.7]">
        {lines.map((l, i) => {
          const meta = l.startsWith('---') || l.startsWith('+++')
          const tone = meta ? 'text-faint' : l.startsWith('@@') ? 'text-faint bg-line/40'
            : l.startsWith('+') ? 'bg-verify/10 text-verify' : l.startsWith('-') ? 'bg-critical/10 text-critical' : 'text-muted'
          return <div key={i} className={`px-4 ${tone}`}>{l || ' '}</div>
        })}
      </pre>
    </figure>
  )
}
