import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError, session, type Me } from '../api/client'
import { Button, Mark } from '../components/ui'

/** A-01. Sprint 0: local dev token. Sprint 1 adds GitHub OAuth and SSO (WorkOS). */
export function SignIn() {
  const nav = useNavigate()
  const [token, setToken] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    session.set(token.trim())
    try {
      await api<Me>('/me')
      nav('/')
    } catch (err) {
      session.clear()
      setError(err instanceof ApiError ? err.body.message : 'Could not reach the API. Is it running on port 8000?')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-screen grid-cols-1 lg:grid-cols-[1fr_1.1fr]">
      <div className="flex flex-col justify-center px-8 py-16 sm:px-16">
        <div className="mx-auto w-full max-w-[380px]">
          <div className="mb-12 flex items-center gap-2 text-[15px] font-semibold"><Mark size={18} /> Attestra</div>
          <h1 className="display text-[40px]">Welcome back</h1>
          <p className="mt-2 text-muted">Sign in to your workspace.</p>

          <div className="mt-8 space-y-2.5">
            <Button variant="secondary" className="w-full justify-center" disabled title="Available in Sprint 1">Continue with GitHub</Button>
            <Button variant="secondary" className="w-full justify-center" disabled title="Available in Sprint 1">Continue with SSO</Button>
          </div>

          <div className="my-6 flex items-center gap-3 font-mono text-[11px] text-faint">
            <span className="h-px flex-1 bg-line" /> LOCAL DEVELOPMENT <span className="h-px flex-1 bg-line" />
          </div>

          <form onSubmit={submit} noValidate>
            <label htmlFor="token" className="label">Dev token</label>
            <textarea
              id="token"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              rows={3}
              spellCheck={false}
              aria-invalid={!!error}
              aria-describedby={error ? 'token-error' : 'token-help'}
              placeholder="Paste the token printed by scripts/seed.py"
              className={[
                'mt-1.5 block w-full resize-none rounded-control border bg-sunken px-3 py-2.5 font-mono text-[12px] text-paper placeholder:text-faint',
                'transition-colors duration-[120ms] focus:outline-none focus:ring-2',
                error ? 'border-critical focus:ring-critical/30' : 'border-line-strong focus:border-ember focus:ring-ember/30',
              ].join(' ')}
            />
            {error
              ? <p id="token-error" role="alert" className="mt-1.5 text-[12px] text-critical">{error}</p>
              : <p id="token-help" className="mt-1.5 text-[12px] text-faint">Run <code className="font-mono text-muted">python scripts/seed.py</code> in services/api.</p>}
            <Button type="submit" className="mt-5" loading={busy} disabled={!token.trim()}>Sign in</Button>
          </form>
        </div>
      </div>

      <div className="relative hidden overflow-hidden border-l border-line lg:block">
        <div className="absolute inset-0 bg-[radial-gradient(520px_420px_at_60%_45%,rgba(255,90,31,.16),transparent_70%)]" />
        <div className="absolute inset-0 grid place-items-center">
          <div className="seal" aria-hidden="true">
            <div className="plate p1" /><div className="plate p2" /><div className="plate p3" /><div className="plate p4" />
          </div>
        </div>
        <blockquote className="absolute bottom-14 left-14 right-14">
          <p className="display text-[26px] leading-snug">Every AI-built app, <em className="text-ember">independently verified.</em></p>
        </blockquote>
      </div>
    </div>
  )
}
