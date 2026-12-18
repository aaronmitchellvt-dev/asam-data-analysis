import type { ReactNode } from 'react'
import type { RecordingStatus } from '../api/types'

export function Card({ title, subtitle, children, className = '' }: {
  title?: string
  subtitle?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`rounded-xl border border-line bg-surface p-5 ${className}`}>
      {title && <h2 className="font-semibold">{title}</h2>}
      {subtitle && <p className="mt-0.5 text-sm text-ink-2">{subtitle}</p>}
      <div className={title ? 'mt-4' : ''}>{children}</div>
    </section>
  )
}

export function Spinner({ className = 'size-4' }: { className?: string }) {
  return (
    <span aria-hidden
      className={`inline-block animate-spin rounded-full border-2 border-current border-r-transparent ${className}`} />
  )
}

// Status is shown as icon + label, never color alone.
const STATUS: Record<RecordingStatus, { label: string; icon: ReactNode; className: string }> = {
  pending_upload: { label: 'Waiting for upload', icon: '○', className: 'text-ink-2' },
  uploaded: { label: 'Queued', icon: <Spinner className="size-3" />, className: 'text-ink-2' },
  processing: { label: 'Processing', icon: <Spinner className="size-3" />, className: 'text-accent' },
  processed: { label: 'Processed', icon: '✓', className: 'text-good-text' },
  failed: { label: 'Failed', icon: '✕', className: 'text-critical' },
}

export function StatusBadge({ status }: { status: RecordingStatus }) {
  const s = STATUS[status]
  return (
    <span className={`inline-flex items-center gap-1.5 text-sm font-medium ${s.className}`}>
      <span className="inline-flex w-3 justify-center">{s.icon}</span>
      {s.label}
    </span>
  )
}

export function ErrorMessage({ error }: { error: unknown }) {
  return (
    <div role="alert" className="rounded-lg border border-critical/40 bg-critical/5 p-4 text-sm">
      <span className="font-medium text-critical">✕ Error: </span>
      {error instanceof Error ? error.message : String(error)}
    </div>
  )
}

export const buttonClass = {
  primary:
    'inline-flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:opacity-90 disabled:opacity-50',
  secondary:
    'inline-flex items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-sm hover:bg-line disabled:opacity-50',
}
