import type { Analysis } from '../api/types'
import { formatDuration, formatNumber } from '../lib/format'

interface Tile {
  label: string
  value: string
  unit?: string
}

export function MetricTiles({ analysis }: { analysis: Analysis }) {
  const m = analysis.metrics
  if (!m) return null

  const tiles: Tile[] = [{ label: 'Duration', value: formatDuration(m.duration_s) }]
  if (m.distance_km != null) tiles.push({ label: 'Distance', value: formatNumber(m.distance_km, 2), unit: 'km' })
  if (m.fuel_used_l != null) tiles.push({ label: 'Fuel used', value: formatNumber(m.fuel_used_l, 2), unit: 'L' })
  if (m.fuel_l_per_100km != null) tiles.push({ label: 'Fuel economy', value: formatNumber(m.fuel_l_per_100km), unit: 'L/100 km' })
  if (m.avg_moving_speed_kmh != null) tiles.push({ label: 'Avg moving speed', value: formatNumber(m.avg_moving_speed_kmh), unit: 'km/h' })
  if (m.max_speed_kmh != null) tiles.push({ label: 'Max speed', value: formatNumber(m.max_speed_kmh), unit: 'km/h' })
  if (m.idle_pct != null) tiles.push({ label: 'Idling', value: formatNumber(m.idle_pct), unit: '% of time' })
  if (analysis.harsh_braking) tiles.push({ label: 'Harsh braking', value: String(analysis.harsh_braking.length), unit: 'events' })

  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {tiles.map((t) => (
        <div key={t.label} className="rounded-xl border border-line bg-surface p-4">
          <dt className="text-sm text-ink-2">{t.label}</dt>
          <dd className="mt-1 text-2xl font-semibold tracking-tight">
            {t.value}
            {t.unit && <span className="ml-1 text-sm font-normal text-ink-2">{t.unit}</span>}
          </dd>
        </div>
      ))}
    </dl>
  )
}
