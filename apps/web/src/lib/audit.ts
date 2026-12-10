/* Plain helpers for audit screens (kept apart from components for fast refresh). */
import type { Severity } from '../components/ui'

export const AGENTS: Record<string, { name: string; verb: string }> = {
  prepare: { name: 'Sandbox', verb: 'prepares' },
  cartographer: { name: 'Cartographer', verb: 'maps' },
  security: { name: 'Security', verb: 'finds' },
  reliability: { name: 'Reliability', verb: 'finds' },
  reproducer: { name: 'Reproducer', verb: 'proves' },
  fixer: { name: 'Fixer', verb: 'repairs' },
  referee: { name: 'Referee', verb: 'verifies' },
  reporter: { name: 'Reporter', verb: 'explains' },
}

export const SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low', 'info']

export function timeAgo(iso?: string | null) {
  if (!iso) return '—'
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return new Date(iso).toLocaleDateString()
}

export function duration(from?: string | null, to?: string | null) {
  if (!from) return '—'
  const s = Math.max(0, ((to ? new Date(to) : new Date()).getTime() - new Date(from).getTime()) / 1000)
  if (s < 60) return `${Math.round(s)} s`
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`
}

