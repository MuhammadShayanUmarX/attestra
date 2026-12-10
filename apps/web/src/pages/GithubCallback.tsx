import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { Button } from '../components/ui'

/** GitHub sends the user back here after installing the app. We link the installation, then move on. */
export function GithubCallback() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const sent = useRef(false)
  const installationId = Number(params.get('installation_id'))
  const state = params.get('state') ?? ''

  const claim = useMutation({
    mutationFn: () => api('/github/installations', { method: 'POST', body: JSON.stringify({ installation_id: installationId, state }) }),
    onSuccess: () => nav('/repositories?installed=1', { replace: true }),
  })

  useEffect(() => {
    if (sent.current || !installationId || !state) return
    sent.current = true // StrictMode runs effects twice in dev; claim once
    claim.mutate()
  }, [installationId, state, claim])

  const missing = !installationId || !state
  return (
    <div className="grid min-h-[60vh] place-items-center">
      <div className="max-w-[420px] text-center">
        {missing || claim.isError ? (
          <>
            <h1 className="display text-[28px]">We couldn’t finish connecting GitHub</h1>
            <p className="mt-2 text-muted">
              {missing ? 'GitHub didn’t send the installation details back.' : (claim.error as Error).message}
            </p>
            <Link to="/repositories"><Button className="mt-6">Back to repositories</Button></Link>
          </>
        ) : (
          <>
            <div className="mx-auto h-10 w-10 animate-spin rounded-full border-2 border-line border-t-ember" aria-hidden />
            <h1 className="display mt-6 text-[28px]">Connecting GitHub…</h1>
            <p role="status" className="mt-2 text-muted">Linking the installation to your workspace.</p>
          </>
        )}
      </div>
    </div>
  )
}
