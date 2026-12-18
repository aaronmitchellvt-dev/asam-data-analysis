import { queryOptions } from '@tanstack/react-query'
import { apiFetch } from './client'
import type { Recording, RecordingDetail, RecordingStatus, SeriesResponse } from './types'

/*
 * queryOptions() bundles a query key + fetch function in one reusable object. The same object
 * is used by route loaders (to prefetch before the page renders) and by components (to read
 * and subscribe), so they always agree on the cache key.
 *
 * Key hierarchy: ['recordings'] > ['recordings', id] > ['recordings', id, 'series', ...]
 * so invalidating ['recordings'] refreshes everything below it.
 */

const IN_PROGRESS: RecordingStatus[] = ['pending_upload', 'uploaded', 'processing']
export const isInProgress = (status: RecordingStatus) => IN_PROGRESS.includes(status)

export const recordingsQuery = queryOptions({
  queryKey: ['recordings'],
  queryFn: () => apiFetch<Recording[]>('/api/recordings'),
  // Keep polling while any recording is still being processed.
  refetchInterval: (query) =>
    query.state.data?.some((r) => isInProgress(r.status)) ? 2000 : false,
})

export const recordingQuery = (id: string) =>
  queryOptions({
    queryKey: ['recordings', id],
    queryFn: () => apiFetch<RecordingDetail>(`/api/recordings/${id}`),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && isInProgress(status) ? 1500 : false
    },
  })

export const seriesQuery = (id: string, channels: string[], maxPoints = 2000) =>
  queryOptions({
    queryKey: ['recordings', id, 'series', channels, maxPoints],
    queryFn: () =>
      apiFetch<SeriesResponse>(
        `/api/recordings/${id}/series?` +
          new URLSearchParams({ channels: channels.join(','), max_points: String(maxPoints) }),
      ),
    enabled: channels.length > 0,
    staleTime: Infinity, // processed data never changes
  })

export const deleteRecording = (id: string) =>
  apiFetch<void>(`/api/recordings/${id}`, { method: 'DELETE' })
