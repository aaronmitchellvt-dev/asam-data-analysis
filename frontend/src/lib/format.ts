export const formatNumber = (value: number | null | undefined, digits = 1) =>
  value == null
    ? '–'
    : value.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: digits })

export function formatDuration(seconds: number | null | undefined) {
  if (seconds == null) return '–'
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const rest = s % 60
  if (h) return `${h} h ${m} min`
  if (m) return `${m} min ${rest} s`
  return `${rest} s`
}

/** 75.5 -> "1:15", the time-axis format for charts */
export function formatClock(seconds: number) {
  const s = Math.round(seconds)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export function formatBytes(bytes: number) {
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let i = 0
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024
    i++
  }
  return `${formatNumber(value, i === 0 ? 0 : 1)} ${units[i]}`
}

export const formatDateTime = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '–'
