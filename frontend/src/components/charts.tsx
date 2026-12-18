import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useMemo, type ReactNode } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { seriesQuery } from '../api/queries'
import type { Band, Channel, GearUsage, HarshBrakingEvent } from '../api/types'
import { formatClock, formatDuration, formatNumber } from '../lib/format'
import { ErrorMessage, Spinner } from './ui'

/*
 * Chart conventions:
 * - One signal per chart. Signals with different units get stacked charts that share the time
 *   axis ("small multiples"), never one chart with two y-axes.
 * - syncId links the stacked charts, so hovering one shows the crosshair and values on all.
 * - Colors come from CSS variables in index.css, so dark mode just works.
 */
const axis = { stroke: 'var(--axis)', tick: { fill: 'var(--ink-2)', fontSize: 12 } }
const grid = <CartesianGrid stroke="var(--gridline)" vertical={false} />

function TooltipBox({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2 text-sm shadow-md">{children}</div>
  )
}

// ---------------------------------------------------------------- time series

export function SignalCharts({ recordingId, channels, events }: {
  recordingId: string
  channels: Channel[]
  events: HarshBrakingEvent[]
}) {
  const names = channels.map((c) => c.name)
  const { data, isPending, isFetching, error } = useQuery({
    ...seriesQuery(recordingId, names),
    placeholderData: keepPreviousData, // keep showing old charts while new channels load
  })

  // API shape {t: [...], series: {A: [...]}} -> Recharts shape [{t, A}, ...]
  const rows = useMemo(() => {
    if (!data) return []
    return data.t.map((t, i) => {
      const row: Record<string, number | null> = { t }
      for (const name of data.channels) row[name] = data.series[name][i]
      return row
    })
  }, [data])

  if (names.length === 0) return <p className="text-sm text-ink-2">Select one or more signals above to chart them.</p>
  if (error) return <ErrorMessage error={error} />
  if (isPending) return <p className="flex items-center gap-2 text-sm text-ink-2"><Spinner /> Loading signals…</p>

  const shown = channels.filter((c) => data?.channels.includes(c.name))
  return (
    <div className={isFetching ? 'opacity-60 transition-opacity' : ''}>
      {shown.map((channel, i) => (
        <div key={channel.name} className="mb-2">
          <div className="text-sm font-medium">
            {channel.name}
            {channel.unit && <span className="ml-1 font-normal text-ink-2">({channel.unit})</span>}
          </div>
          <ResponsiveContainer width="100%" height={i === shown.length - 1 ? 160 : 135}>
            <LineChart data={rows} syncId="signals" margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
              {grid}
              <XAxis dataKey="t" type="number" domain={['dataMin', 'dataMax']} {...axis}
                tickFormatter={formatClock} hide={i !== shown.length - 1} />
              <YAxis width={56} domain={['auto', 'auto']} {...axis}
                tickFormatter={(v: number) => formatNumber(v, 0)} />
              {events.map((e) => (
                <ReferenceArea key={e.start_s} x1={e.start_s} x2={e.end_s + 0.5}
                  fill="var(--critical)" fillOpacity={0.18} stroke="none" />
              ))}
              <Tooltip isAnimationActive={false} cursor={{ stroke: 'var(--axis)' }}
                content={({ active, payload, label }) =>
                  active && payload?.length ? (
                    <TooltipBox>
                      <div className="text-ink-2">t = {formatClock(Number(label))}</div>
                      <div className="tabular font-medium">
                        {formatNumber(payload[0].value as number, 2)} {channel.unit}
                      </div>
                    </TooltipBox>
                  ) : null
                } />
              <Line dataKey={channel.name} stroke="var(--series-1)" strokeWidth={2} dot={false}
                activeDot={{ r: 4 }} isAnimationActive={false} connectNulls={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ))}
      <p className="mt-2 text-xs text-ink-2">
        Time in min:s. {events.length > 0 && (
          <><span className="mx-1 inline-block size-2.5 rounded-sm bg-critical/30 align-middle" />
            Shaded: harsh braking ({events.length}). </>
        )}
        Gaps in a line are missing data. Charts show up to 2,000 points.
      </p>
    </div>
  )
}

// ---------------------------------------------------------------- time in band

export function BandChart({ bands, unitLabel }: { bands: Band[]; unitLabel: string }) {
  return (
    <ResponsiveContainer width="100%" height={bands.length * 36 + 20}>
      <BarChart data={bands} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 0 }}>
        <XAxis type="number" hide domain={[0, 'dataMax']} />
        <YAxis type="category" dataKey="band" width={92} {...axis} tickLine={false}
          axisLine={false} />
        <Tooltip isAnimationActive={false} cursor={{ fill: 'var(--gridline)', opacity: 0.5 }}
          content={({ active, payload }) => {
            const band = payload?.[0]?.payload as Band | undefined
            return active && band ? (
              <TooltipBox>
                <div className="text-ink-2">{band.band} {unitLabel}</div>
                <div className="tabular font-medium">
                  {formatDuration(band.seconds)} · {formatNumber(band.pct)}%
                </div>
              </TooltipBox>
            ) : null
          }} />
        {/* minPointSize: a 0% band still gets a sliver + "0%" label instead of looking missing */}
        <Bar dataKey="pct" fill="var(--series-1)" radius={[0, 4, 4, 0]} barSize={20}
          minPointSize={2} isAnimationActive={false}>
          <LabelList dataKey="pct" position="right" fill="var(--ink-2)" fontSize={12}
            formatter={(v) => `${formatNumber(Number(v), 0)}%`} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

// ---------------------------------------------------------------- gears

export function GearChart({ gears }: { gears: GearUsage[] }) {
  const data = gears.map((g) => ({ ...g, label: g.gear === 0 ? 'N' : String(g.gear), minutes: g.seconds / 60 }))
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        {grid}
        <XAxis dataKey="label" {...axis} tickLine={false} />
        <YAxis width={44} {...axis} tickFormatter={(v: number) => formatNumber(v, 0)} />
        <Tooltip isAnimationActive={false} cursor={{ fill: 'var(--gridline)', opacity: 0.5 }}
          content={({ active, payload }) => {
            const g = payload?.[0]?.payload as (typeof data)[number] | undefined
            return active && g ? (
              <TooltipBox>
                <div className="text-ink-2">{g.gear === 0 ? 'Neutral' : `Gear ${g.gear}`}</div>
                <div className="tabular font-medium">{formatDuration(g.seconds)}</div>
                {g.avg_fuel_lph != null && (
                  <div className="tabular text-ink-2">avg fuel {formatNumber(g.avg_fuel_lph)} L/h</div>
                )}
              </TooltipBox>
            ) : null
          }} />
        <Bar dataKey="minutes" fill="var(--series-1)" radius={[4, 4, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  )
}
