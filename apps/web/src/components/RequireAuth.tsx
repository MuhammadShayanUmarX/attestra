import type { ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { session } from '../api/client'

// Local development only: open http://localhost:5173/#token=<dev token>. Stripped from production builds.
if (import.meta.env.DEV && location.hash.startsWith('#token=')) {
  session.set(decodeURIComponent(location.hash.slice(7)))
  history.replaceState(null, '', location.pathname)
}

export function RequireAuth({ children }: { children: ReactNode }) {
  return session.get() ? <>{children}</> : <Navigate to="/sign-in" replace />
}
