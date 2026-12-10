import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type Me, type ModelConnection, type ModelProvider } from '../api/client'
import { Badge, Button, Panel, Skeleton } from '../components/ui'

/** U-12 Settings → AI models. The workspace brings its own key (BYOK); we encrypt it and never show it again. */

const field =
  'h-9 w-full rounded-control border border-line-strong bg-sunken px-3 text-[13px] text-paper placeholder:text-faint focus:border-ember focus:outline-none'

function Monogram({ id }: { id: string }) {
  const letters: Record<string, string> = { anthropic: 'A', openai: 'O', google: 'G', mistral: 'M', openrouter: 'R', openai_compatible: '⌂' }
  return (
    <span className="grid h-8 w-8 flex-none place-items-center rounded-control border border-line-strong bg-surface-2 font-mono text-[13px] font-semibold">
      {letters[id] ?? '·'}
    </span>
  )
}

function ConnectForm({ provider, existing, onDone }: { provider: ModelProvider; existing?: ModelConnection; onDone: () => void }) {
  const qc = useQueryClient()
  const [key, setKey] = useState('')
  const [baseUrl, setBaseUrl] = useState(existing?.base_url ?? '')
  const save = useMutation({
    mutationFn: () =>
      api<ModelConnection>(`/settings/models/${provider.id}`, {
        method: 'PUT',
        body: JSON.stringify({ ...(key ? { api_key: key } : {}), ...(provider.needs_base_url ? { base_url: baseUrl } : {}) }),
      }),
    onSuccess: () => {
      setKey('')
      qc.invalidateQueries({ queryKey: ['model-connections'] })
      qc.invalidateQueries({ queryKey: ['me'] })
      onDone()
    },
  })
  return (
    <form
      className="mt-4 space-y-3 border-t border-line pt-4"
      onSubmit={(e) => { e.preventDefault(); save.mutate() }}
    >
      {provider.needs_base_url && (
        <div>
          <label htmlFor={`url-${provider.id}`} className="label mb-1.5 block">Endpoint URL</label>
          <input id={`url-${provider.id}`} value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} className={field}
            placeholder="https://llm.your-company.com/v1" autoComplete="off" />
        </div>
      )}
      <div>
        <label htmlFor={`key-${provider.id}`} className="label mb-1.5 block">
          API key {provider.needs_key ? '' : '(optional)'}
        </label>
        <input id={`key-${provider.id}`} type="password" value={key} onChange={(e) => setKey(e.target.value)} className={`${field} font-mono`}
          placeholder={existing?.key_last4 ? `•••• ${existing.key_last4} — paste a new key to replace` : provider.key_hint || 'Paste your key'}
          autoComplete="off" spellCheck={false} />
      </div>
      {save.isError && (
        <p role="alert" className="text-[13px] text-critical">{(save.error as Error).message}</p>
      )}
      <div className="flex items-center justify-between gap-3">
        <a href={provider.docs} target="_blank" rel="noreferrer" className="text-[12px] text-faint hover:text-paper">Where do I find this? ↗</a>
        <div className="flex gap-2">
          <Button type="button" variant="ghost" onClick={onDone}>Cancel</Button>
          <Button type="submit" loading={save.isPending} disabled={provider.needs_key && !key && !existing}>
            Test and save
          </Button>
        </div>
      </div>
    </form>
  )
}

function ConnectionRow({ c, canEdit, provider }: { c: ModelConnection; canEdit: boolean; provider?: ModelProvider }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const refresh = () => { qc.invalidateQueries({ queryKey: ['model-connections'] }); qc.invalidateQueries({ queryKey: ['me'] }) }
  const patch = useMutation({
    mutationFn: (body: { model?: string; is_default?: boolean }) =>
      api<ModelConnection>(`/settings/models/${c.provider}`, { method: 'PATCH', body: JSON.stringify(body) }),
    onSuccess: refresh,
  })
  const remove = useMutation({
    mutationFn: () => api<void>(`/settings/models/${c.provider}`, { method: 'DELETE' }),
    onSuccess: refresh,
  })
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center gap-4">
        <Monogram id={c.provider} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 font-medium">
            {c.name} {c.is_default && <Badge tone="verified">Default</Badge>}
          </div>
          <div className="font-mono text-[11.5px] text-faint">
            {c.key_last4 ? `key •••• ${c.key_last4}` : c.base_url}
            {c.validated_at && ` · checked ${new Date(c.validated_at).toLocaleDateString()}`}
          </div>
        </div>
        <label className="sr-only" htmlFor={`model-${c.provider}`}>Model for {c.name}</label>
        <select id={`model-${c.provider}`} value={c.model ?? ''} disabled={!canEdit || patch.isPending}
          onChange={(e) => patch.mutate({ model: e.target.value })}
          className="h-9 max-w-[260px] rounded-control border border-line-strong bg-sunken px-3 font-mono text-[12px] focus:border-ember focus:outline-none">
          {c.available_models.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        {canEdit && (
          <div className="flex gap-1">
            {!c.is_default && <Button variant="secondary" onClick={() => patch.mutate({ is_default: true })}>Make default</Button>}
            <Button variant="ghost" onClick={() => setEditing((v) => !v)}>Replace key</Button>
            <Button variant="ghost" className="hover:text-critical" loading={remove.isPending}
              onClick={() => { if (confirm(`Remove the ${c.name} key? Audits will use another connection, if any.`)) remove.mutate() }}>
              Remove
            </Button>
          </div>
        )}
      </div>
      {patch.isError && <p role="alert" className="mt-2 text-[13px] text-critical">{(patch.error as Error).message}</p>}
      {editing && provider && <ConnectForm provider={provider} existing={c} onDone={() => setEditing(false)} />}
    </li>
  )
}

export function Settings() {
  const me = useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/me') })
  const providers = useQuery({ queryKey: ['model-providers'], queryFn: () => api<{ items: ModelProvider[] }>('/settings/models/providers') })
  const conns = useQuery({ queryKey: ['model-connections'], queryFn: () => api<{ items: ModelConnection[] }>('/settings/models') })
  const [open, setOpen] = useState<string | null>(null)
  const canEdit = me.data?.role === 'owner' || me.data?.role === 'lead'
  const connected = new Set(conns.data?.items.map((c) => c.provider))
  const byId = Object.fromEntries((providers.data?.items ?? []).map((p) => [p.id, p]))

  return (
    <>
      <header className="mb-8">
        <div className="label">Northwind Studio · Settings</div>
        <h1 className="display mt-1 text-[36px]">AI models</h1>
        <p className="mt-2 max-w-[640px] text-muted">
          Attestra uses your own model account. Agents send only the code regions our scanners flag, and you pay your provider directly.
          Keys are encrypted and never shown again.
        </p>
      </header>

      {conns.isLoading || providers.isLoading ? (
        <Panel><Skeleton className="w-1/3" /><Skeleton className="mt-4 h-16" /></Panel>
      ) : (
        <div className="space-y-6">
          {(conns.data?.items.length ?? 0) > 0 && (
            <Panel title="Connected" meta="the default is used for every audit" className="p-0 [&>header]:px-5 [&>header]:pt-5">
              <ul className="divide-y divide-line border-t border-line">
                {conns.data!.items.map((c) => <ConnectionRow key={c.provider} c={c} canEdit={canEdit} provider={byId[c.provider]} />)}
              </ul>
            </Panel>
          )}

          <section>
            <h2 className="label mb-3">{connected.size ? 'Add another provider' : 'Choose a provider to get started'}</h2>
            {!canEdit && <p className="mb-3 text-[13px] text-muted">Only owners and leads can add or change keys.</p>}
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {providers.data?.items.filter((p) => !connected.has(p.id)).map((p) => {
                const isOpen = open === p.id
                return (
                  <div key={p.id}
                    className={`rounded-panel border bg-surface p-5 transition-colors duration-[120ms] ${isOpen ? 'border-ember' : 'border-line hover:border-line-strong'}`}>
                    <div className="flex items-center gap-3">
                      <Monogram id={p.id} />
                      <div className="flex-1">
                        <div className="font-medium">{p.name}</div>
                        <div className="text-[12px] text-faint">
                          {p.needs_base_url ? 'vLLM, Ollama, LM Studio, any /v1 endpoint' : 'Bring your API key'}
                        </div>
                      </div>
                      {!isOpen && canEdit && <Button variant="secondary" onClick={() => setOpen(p.id)}>Connect</Button>}
                    </div>
                    {isOpen && <ConnectForm provider={p} onDone={() => setOpen(null)} />}
                  </div>
                )
              })}
            </div>
          </section>
        </div>
      )}
    </>
  )
}
