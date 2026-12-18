// Shapes of the Flask API's JSON (see backend/app/models.py and processing/analysis.py)

export type RecordingStatus = 'pending_upload' | 'uploaded' | 'processing' | 'processed' | 'failed'

export interface Recording {
  id: string
  make: string
  model: string
  description: string | null
  created_by: string
  created_at: string
  original_filename: string
  file_size_bytes: number
  status: RecordingStatus
  error_message: string | null
  processed_at: string | null
  measurement_start: string | null
  duration_s: number | null
  channel_count: number | null
}

export interface Channel {
  name: string
  unit: string | null
  group_name: string | null
  sample_count: number
  sample_rate_hz: number | null
  min: number | null
  max: number | null
  mean: number | null
  std: number | null
}

export interface Metrics {
  duration_s: number | null
  distance_km?: number | null
  max_speed_kmh?: number | null
  avg_moving_speed_kmh?: number | null
  moving_pct?: number | null
  idle_pct?: number | null
  fuel_used_l?: number | null
  fuel_l_per_100km?: number | null
  max_rpm?: number | null
}

export interface Band {
  band: string
  seconds: number
  pct: number
}

export interface HarshBrakingEvent {
  start_s: number
  end_s: number
  speed_start_kmh: number
  speed_end_kmh: number
  min_accel_mps2: number
}

export interface GearUsage {
  gear: number
  seconds: number
  avg_fuel_lph?: number | null
}

/** Each key is present only if the file had the signals that analysis needs. */
export interface Analysis {
  metrics?: Metrics
  speed_bands?: Band[]
  rpm_bands?: Band[]
  harsh_braking?: HarshBrakingEvent[]
  gear_usage?: GearUsage[]
}

export interface RecordingDetail extends Recording {
  channels: Channel[]
  analysis: Analysis
}

export interface SeriesResponse {
  channels: string[]
  available: string[]
  t: (number | null)[]
  series: Record<string, (number | null)[]>
}

export interface UploadTarget {
  url: string
  method: 'PUT'
  headers: Record<string, string>
}

export interface CreateRecordingResponse {
  recording: Recording
  upload: UploadTarget
}

export interface NewRecording {
  make: string
  model: string
  description: string
  created_by: string
}
