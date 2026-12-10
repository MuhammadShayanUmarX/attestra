/* Core design-system components (UI/UX Design Pack, Foundations 05).
   Screens compose these; they never restyle primitives ad hoc. */
import type { ButtonHTMLAttributes, ReactNode } from 'react'

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'

const BUTTON: Record<ButtonVariant, string> = {
  primary:
    'bg-ember text-ink hover:bg-ember-hover hover:-translate-y-px hover:shadow-[0_6px_14px_-6px_rgba(255,90,31,.55)] active:translate-y-0 active:bg-ember-press',
  secondary: 'border border-line-strong text-paper hover:border-muted hover:bg-surface-2',
  ghost: 'text-muted hover:text-paper',
  danger: 'bg-critical/15 text-critical hover:bg-critical/25',
}

export function Button({
  variant = 'primary',
  loading = false,
  className,
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; loading?: boolean }) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cx(
        'inline-flex h-9 items-center gap-2 rounded-control px-4 text-[13px] font-semibold transition duration-[120ms] ease-out-quick',
        'disabled:pointer-events-none disabled:bg-line disabled:text-faint disabled:shadow-none',
        BUTTON[variant],
        className,
      )}
    >
      {loading ? 'Working…' : children}
    </button>
  )
}

export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'
type Tone = Severity | 'verified' | 'neutral'

const TONE: Record<Tone, string> = {
  critical: 'bg-critical/14 text-critical ring-critical/40',
  high: 'bg-ember/14 text-ember ring-ember/40',
  medium: 'bg-medium/12 text-medium ring-medium/35',
  low: 'bg-info/12 text-info ring-info/35',
  info: 'bg-info/12 text-info ring-info/35',
  verified: 'bg-verify/12 text-verify ring-verify/35',
  neutral: 'bg-surface-2 text-muted ring-line-strong',
}

/** Severity is always text + colour, never colour alone (NFR-09). */
export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={cx('inline-flex items-center rounded-control px-1.5 py-0.5 font-mono text-[10.5px] font-semibold uppercase tracking-[.06em] ring-1 ring-inset', TONE[tone])}>
      {children}
    </span>
  )
}

export function Panel({ title, meta, children, className }: { title?: ReactNode; meta?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx('rounded-panel border border-line bg-surface p-5', className)}>
      {(title || meta) && (
        <header className="mb-4 flex items-baseline justify-between">
          <h2 className="text-[13px] font-semibold">{title}</h2>
          {meta && <span className="font-mono text-[11px] text-faint">{meta}</span>}
        </header>
      )}
      {children}
    </section>
  )
}

export function Kpi({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: 'critical' | 'verify' }) {
  return (
    <div className="rounded-panel border border-line bg-surface px-5 py-4 transition-colors duration-[120ms] hover:border-line-strong">
      <div className="label">{label}</div>
      <div className={cx('display mt-1.5 text-[34px]', tone === 'critical' && 'text-critical')}>{value}</div>
      {note && <div className={cx('mt-1 font-mono text-[11px]', tone === 'verify' ? 'text-verify' : 'text-faint')}>{note}</div>}
    </div>
  )
}

export function Meter({ value, tone = 'verify' }: { value: number; tone?: 'verify' | 'critical' | 'ember' | 'medium' }) {
  const bg = { verify: 'bg-verify', critical: 'bg-critical', ember: 'bg-ember', medium: 'bg-medium' }[tone]
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-line" role="meter" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
      <div className={cx('h-full rounded-full', bg)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  )
}

export function Mark({ size = 16 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect x="7" y="7" width="18" height="18" transform="rotate(45 16 16)" fill="none" stroke="currentColor" strokeWidth="2.4" />
      <rect x="12.5" y="12.5" width="7" height="7" transform="rotate(45 16 16)" fill="#FF5A1F" />
    </svg>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('skeleton h-3', className)} />
}
