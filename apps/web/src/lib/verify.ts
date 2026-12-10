/** Check an Attestra certificate signature in the browser, against our published public keys.
 *  Canonical form must match the server exactly: keys sorted, no whitespace, UTF-8 (Python json.dumps sort_keys). */

type Json = null | boolean | number | string | Json[] | { [k: string]: Json }

export function canonical(v: Json): string {
  if (Array.isArray(v)) return `[${v.map(canonical).join(',')}]`
  if (v && typeof v === 'object') {
    // Python sorts by code point; JS default sort compares UTF-16 units, identical for the ASCII keys we use
    return `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canonical(v[k])}`).join(',')}}`
  }
  return JSON.stringify(v)
}

const b64 = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0))
const b64url = (s: string) => b64(s.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (s.length % 4)) % 4))

export type SignatureCheck = 'valid' | 'invalid' | 'unknown_key' | 'unsupported'

export async function checkSignature(payload: Json, signature: string, keyId: string): Promise<SignatureCheck> {
  if (!globalThis.crypto?.subtle) return 'unsupported'
  const res = await fetch('/.well-known/attestra-keys.json')
  const { keys } = (await res.json()) as { keys: { kid: string; x: string }[] }
  const jwk = keys.find((k) => k.kid === keyId)
  if (!jwk) return 'unknown_key'
  try {
    const key = await crypto.subtle.importKey('raw', b64url(jwk.x), { name: 'Ed25519' }, false, ['verify'])
    const ok = await crypto.subtle.verify({ name: 'Ed25519' }, key, b64(signature), new TextEncoder().encode(canonical(payload)))
    return ok ? 'valid' : 'invalid'
  } catch {
    return 'unsupported' // older browsers without Ed25519 in WebCrypto
  }
}
