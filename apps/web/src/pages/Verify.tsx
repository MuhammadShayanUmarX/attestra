import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import type { Schemas } from '../api/client'
import { checkSignature, type SignatureCheck } from '../lib/verify'

type Pub = Schemas['PublicVerification']

const STATUS: Record<string, { label: string; tone: string; line: string }> = {
  valid: { label: 'Valid', tone: 'text-verify border-verify/50', line: 'This certificate is current.' },
  expiring: { label: 'Expiring soon', tone: 'text-medium border-medium/50', line: 'This certificate is current but expires soon.' },
  expired: { label: 'Expired', tone: 'text-faint border-line-strong', line: 'This certificate has expired. Ask for a new audit.' },
  revoked: { label: 'Revoked', tone: 'text-critical border-critical/60', line: 'The issuer withdrew this certificate.' },
}
const SIG: Record<SignatureCheck, [string, string]> = {
  valid: ['text-verify', 'Signature checked in your browser against Attestra’s published key. The details below have not been changed.'],
  invalid: ['text-critical', 'The signature does NOT match. Do not trust the details below.'],
  unknown_key: ['text-critical', 'Signed with a key Attestra does not publish. Do not trust the details below.'],
  unsupported: ['text-faint', 'Your browser can’t check Ed25519 signatures. The status above comes from Attestra’s server.'],
}

const day = (s: string) => new Date(s).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' })

/** Public, no login: anyone a client shows the certificate to can check it here. */
export function Verify() {
  const { slug } = useParams()
  const cert = useQuery({
    queryKey: ['verify', slug], retry: false,
    queryFn: async () => {
      const r = await fetch(`/v1/verify/${slug}`)
      if (!r.ok) throw new Error(String(r.status))
      return (await r.json()) as Pub
    },
  })
  const sig = useQuery({
    queryKey: ['verify-sig', slug], enabled: !!cert.data,
    queryFn: () => checkSignature(cert.data!.payload as never, cert.data!.signature, cert.data!.key_id),
  })

  return (
    <div className="min-h-screen bg-ink px-6 py-14">
      <main className="mx-auto max-w-[720px]">
        <div className="mb-10 flex items-center gap-2.5 text-[15px] font-medium">
          <span aria-hidden className="inline-block h-3 w-3 rotate-45 border border-paper" />Attestra
          <span className="ml-2 font-mono text-[11px] text-faint">certificate check</span>
        </div>

        {cert.isLoading ? <div className="h-64 animate-pulse rounded-panel border border-line bg-surface" /> : cert.error ? (
          <section className="rounded-panel border border-line bg-surface p-8">
            <h1 className="display text-[30px]">No certificate here</h1>
            <p className="mt-3 text-muted">This link doesn’t match any Attestra certificate. Check the address, or ask whoever sent it.</p>
          </section>
        ) : cert.data && (() => {
          const c = cert.data
          const st = STATUS[c.status] ?? STATUS.expired
          const counts = c.counts as { reviewed?: number; accepted_issues?: number; rejected?: number; by_severity?: Record<string, number> }
          const sigState = sig.data
          return (
            <section className="rounded-panel border border-line bg-surface">
              <div className="border-b border-line p-8">
                <span className={`inline-block rounded-control border px-2.5 py-1 font-mono text-[12px] uppercase tracking-wide ${st.tone}`}>{st.label}</span>
                <h1 className="display mt-4 text-[34px] leading-tight">{c.subject}</h1>
                <p className="mt-2 text-[15px] text-muted">
                  Audited by <b className="font-medium text-paper">{c.issuer}</b> with Attestra. {st.line}
                </p>
                {c.status === 'revoked' && c.revoked_reason && (
                  <p className="mt-3 rounded-control border border-critical/40 bg-critical/5 px-3 py-2 text-[13.5px]">Reason: {c.revoked_reason}</p>
                )}
              </div>

              <dl className="grid gap-x-8 gap-y-5 p-8 text-[14px] sm:grid-cols-2">
                <div><dt className="label">Repository</dt><dd className="mt-1 font-mono text-[13px]">{c.repository}</dd></div>
                <div><dt className="label">Exact code version</dt><dd className="mt-1 font-mono text-[13px]" title={c.commit_sha}>{c.commit_sha.slice(0, 12)}</dd></div>
                <div><dt className="label">Issued</dt><dd className="mt-1">{day(c.issued_at)}</dd></div>
                <div><dt className="label">Valid until</dt><dd className="mt-1">{day(c.expires_at)}</dd></div>
                <div><dt className="label">Reviewed by</dt><dd className="mt-1 font-mono text-[13px]">{c.reviewer}</dd></div>
                <div>
                  <dt className="label">Findings reviewed</dt>
                  <dd className="mt-1">
                    {counts.reviewed ?? 0} checked by a person
                    {counts.accepted_issues ? ` · ${counts.accepted_issues} accepted as lower risk` : ''}
                    {counts.rejected ? ` · ${counts.rejected} dismissed` : ''}
                  </dd>
                </div>
              </dl>

              <div className="border-t border-line px-8 py-5 text-[13px]">
                <p className={sigState ? SIG[sigState][0] : 'text-faint'}>{sigState ? SIG[sigState][1] : 'Checking the signature…'}</p>
                <p className="mt-2 text-[12px] text-faint">
                  A certificate covers this exact code version only. It means no proven critical or high issue was open when it was
                  issued, and a named reviewer signed every result. It is not a guarantee that the software has no flaws.
                </p>
              </div>
            </section>
          )
        })()}
      </main>
    </div>
  )
}
