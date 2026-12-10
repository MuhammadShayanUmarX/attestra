import '@fontsource/instrument-serif/400.css'
import '@fontsource/instrument-serif/400-italic.css'
import '@fontsource-variable/geist'
import '@fontsource-variable/jetbrains-mono'
import './styles.css'
import './seal.css'

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { RequireAuth } from './components/RequireAuth'
import { NotFound } from './pages/NotFound'
import { AuditDetail } from './pages/AuditDetail'
import { Audits } from './pages/Audits'
import { Dashboard } from './pages/Dashboard'
import { FindingDetail } from './pages/FindingDetail'
import { ReviewQueue } from './pages/ReviewQueue'
import { Certificates } from './pages/Certificates'
import { Verify } from './pages/Verify'
import { Findings } from './pages/Findings'
import { GithubCallback } from './pages/GithubCallback'
import { Repositories } from './pages/Repositories'
import { Websites } from './pages/Websites'
import { WebsiteDetail } from './pages/WebsiteDetail'
import { Settings } from './pages/Settings'
import { SignIn } from './pages/SignIn'

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 30_000 } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/sign-in" element={<SignIn />} />
          <Route path="/verify/:slug" element={<Verify />} />
          <Route element={<RequireAuth><AppShell /></RequireAuth>}>
            <Route index element={<Dashboard />} />
            <Route path="/repositories" element={<Repositories />} />
            <Route path="/websites" element={<Websites />} />
            <Route path="/websites/:id" element={<WebsiteDetail />} />
            <Route path="/github/callback" element={<GithubCallback />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/audits" element={<Audits />} />
            <Route path="/audits/:id" element={<AuditDetail />} />
            <Route path="/findings" element={<Findings />} />
            <Route path="/findings/:id" element={<FindingDetail />} />
            <Route path="/review" element={<ReviewQueue />} />
            <Route path="/certificates" element={<Certificates />} />
          </Route>
          <Route path="*" element={<NotFound />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
