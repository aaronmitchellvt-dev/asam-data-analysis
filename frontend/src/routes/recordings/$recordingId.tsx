import { useMutation, useQueryClient, useSuspenseQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import type { RowSelectionState } from '@tanstack/react-table'
import { useState } from 'react'
import { deleteRecording, isInProgress, recordingQuery } from '../../api/queries'
import type { Channel, RecordingDetail } from '../../api/types'
import { ChannelTable, MAX_SELECTED } from '../../components/ChannelTable'
import { BandChart, GearChart, SignalCharts } from '../../components/charts'
import { MetricTiles } from '../../components/MetricTiles'
import { buttonClass, Card, ErrorMessage, Spinner, StatusBadge } from '../../components/ui'
import { formatBytes, formatClock, formatDateTime, formatNumber } from '../../lib/format'

export const Route = createFileRoute('/recordings/$recordingId')({
  loader: ({ context, params }) =>
    context.queryClient.ensureQueryData(recordingQuery(params.recordingId)),
  component: RecordingPage,
  errorComponent: ({ error }) => (
    <div className="space-y-4">
      <ErrorMessage error={error} />
      <Link to="/" className={buttonClass.secondary}>← Back to recordings</Link>
    </div>
  ),
})

function RecordingPage() {
  const { recordingId } = Route.useParams()
  // recordingQuery polls every 1.5 s while the status is in progress, then stops.
  const { data: recording } = useSuspenseQuery(recordingQuery(recordingId))

  return (
    <div className="space-y-6">
      <Header recording={recording} />
      {isInProgress(recording.status) && (
        <Card>
          <p className="flex items-center gap-2 text-ink-2">
            <Spinner /> Decoding and analyzing the file. This page updates automatically.
          </p>
        </Card>
      )}
      {recording.status === 'failed' && (
        <ErrorMessage error={recording.error_message ?? 'Processing failed.'} />
      )}
      {recording.status === 'processed' && <ProcessedView recording={recording} />}
    </div>
  )
}

function Header({ recording }: { recording: RecordingDetail }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const remove = useMutation({
    mutationFn: () => deleteRecording(recording.id),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: ['recordings', recording.id] })
      queryClient.invalidateQueries({ queryKey: ['recordings'] })
      navigate({ to: '/' })
    },
  })

  return (
    <div>
      <Link to="/" className="text-sm text-ink-2 hover:text-ink">← Recordings</Link>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            {recording.make} {recording.model}
          </h1>
          {recording.description && <p className="mt-1 text-ink-2">{recording.description}</p>}
        </div>
        <div className="flex items-center gap-4">
          <StatusBadge status={recording.status} />
          <button className={buttonClass.secondary} disabled={remove.isPending}
            onClick={() => confirm('Delete this recording and its files?') && remove.mutate()}>
            Delete
          </button>
        </div>
      </div>
      <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-1 text-sm">
        {[
          ['File', `${recording.original_filename} (${formatBytes(recording.file_size_bytes)})`],
          ['Created by', recording.created_by],
          ['Uploaded', formatDateTime(recording.created_at)],
          ['Measured', formatDateTime(recording.measurement_start)],
        ].map(([label, value]) => (
          <div key={label} className="flex gap-2">
            <dt className="text-ink-2">{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {remove.isError && <div className="mt-3"><ErrorMessage error={remove.error} /></div>}
    </div>
  )
}

const DEFAULT_SIGNALS = ['WheelBasedVehicleSpeed', 'EngineSpeed', 'EngineFuelRate']

function defaultSelection(channels: Channel[]): RowSelectionState {
  const names = channels.map((c) => c.name)
  const preferred = DEFAULT_SIGNALS.filter((n) => names.includes(n))
  const picked = preferred.length ? preferred : names.slice(0, 2)
  return Object.fromEntries(picked.slice(0, MAX_SELECTED).map((n) => [n, true]))
}

function ProcessedView({ recording }: { recording: RecordingDetail }) {
  const { analysis, channels } = recording
  const [selection, setSelection] = useState<RowSelectionState>(() => defaultSelection(channels))
  // Keep the table's order for the charts
  const selected = channels.filter((c) => selection[c.name])
  const events = analysis.harsh_braking ?? []

  return (
    <>
      <MetricTiles analysis={analysis} />

      <Card title="Signals"
        subtitle={`Pick up to ${MAX_SELECTED} signals to chart. Stats are computed at each signal's native rate.`}>
        <ChannelTable channels={channels} selection={selection} onSelectionChange={setSelection} />
        <div className="mt-6">
          <SignalCharts recordingId={recording.id} channels={selected} events={events} />
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        {analysis.speed_bands && (
          <Card title="Time in speed band" subtitle="Share of the drive spent in each speed range (km/h).">
            <BandChart bands={analysis.speed_bands} unitLabel="km/h" />
          </Card>
        )}
        {analysis.rpm_bands && (
          <Card title="Time in engine-speed band" subtitle="Share of the drive spent in each rpm range.">
            <BandChart bands={analysis.rpm_bands} unitLabel="rpm" />
          </Card>
        )}
        {analysis.gear_usage && (
          <Card title="Time in gear" subtitle="Minutes spent in each gear (N = neutral).">
            <GearChart gears={analysis.gear_usage} />
          </Card>
        )}
        {analysis.harsh_braking && (
          <Card title="Harsh braking events"
            subtitle="Deceleration stronger than 2.5 m/s², smoothed over 1 s.">
            {events.length === 0 ? (
              <p className="text-sm text-ink-2">✓ None detected.</p>
            ) : (
              <table className="w-full text-sm">
                <thead className="border-b border-line text-left text-ink-2">
                  <tr>
                    <th className="py-2 font-medium">Time</th>
                    <th className="py-2 font-medium">Speed (km/h)</th>
                    <th className="py-2 text-right font-medium">Peak decel (m/s²)</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((e) => (
                    <tr key={e.start_s} className="tabular border-b border-line last:border-0">
                      <td className="py-2">{formatClock(e.start_s)}</td>
                      <td className="py-2">
                        {formatNumber(e.speed_start_kmh)} → {formatNumber(e.speed_end_kmh)}
                      </td>
                      <td className="py-2 text-right">{formatNumber(e.min_accel_mps2, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        )}
      </div>
    </>
  )
}
