import { useMutation, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { useRef, useState, type FormEvent, type InputHTMLAttributes } from 'react'
import type { NewRecording } from '../../api/types'
import { uploadRecording, type UploadStage } from '../../api/upload'
import { buttonClass, Card, ErrorMessage, Spinner } from '../../components/ui'
import { formatBytes } from '../../lib/format'

export const Route = createFileRoute('/recordings/new')({
  component: NewRecordingPage,
})

const CREATED_BY_KEY = 'asam.createdBy' // remember the name between uploads
const STAGE_LABEL: Record<UploadStage, string> = {
  creating: 'Creating recording…',
  uploading: 'Uploading',
  finishing: 'Starting processing…',
}

function NewRecordingPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const fileInput = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [progress, setProgress] = useState<{ stage: UploadStage; fraction: number } | null>(null)
  const [form, setForm] = useState<NewRecording>({
    make: '',
    model: '',
    description: '',
    created_by: localStorage.getItem(CREATED_BY_KEY) ?? '',
  })

  const upload = useMutation({
    mutationFn: ({ meta, file }: { meta: NewRecording; file: File }) =>
      uploadRecording(meta, file, (stage, fraction) => setProgress({ stage, fraction })),
    onSuccess: (recording) => {
      localStorage.setItem(CREATED_BY_KEY, form.created_by)
      queryClient.invalidateQueries({ queryKey: ['recordings'] })
      navigate({ to: '/recordings/$recordingId', params: { recordingId: recording.id } })
    },
    onSettled: () => setProgress(null),
  })

  const pickFile = (picked: File | undefined) => {
    setFileError(null)
    if (!picked) return
    if (!picked.name.toLowerCase().endsWith('.mf4')) {
      setFileError('Please choose an .mf4 file.')
      return
    }
    setFile(picked)
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!file) {
      setFileError('Please choose an .mf4 file.')
      return
    }
    upload.mutate({ meta: form, file })
  }

  const field = (key: keyof NewRecording) => ({
    value: form[key],
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }),
    disabled: upload.isPending,
  })

  return (
    <div className="max-w-2xl">
      <h1 className="mb-1 text-2xl font-semibold tracking-tight">Upload a recording</h1>
      <p className="mb-6 text-sm text-ink-2">
        The file is uploaded, then decoded and analyzed in the background.
      </p>

      <form onSubmit={submit}>
        <Card className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField label="Make" required {...field('make')} placeholder="e.g. Northwind" />
            <TextField label="Model" required {...field('model')} placeholder="e.g. NX-12" />
          </div>
          <TextField label="Created by" required {...field('created_by')} />
          <label className="block">
            <span className="mb-1 block text-sm font-medium">
              Description <span className="font-normal text-ink-2">(optional)</span>
            </span>
            <textarea {...field('description')} rows={3} className={inputClass} />
          </label>

          <div>
            <span className="mb-1 block text-sm font-medium">MF4 file</span>
            <input ref={fileInput} type="file" accept=".mf4,.MF4" className="hidden"
              onChange={(e) => pickFile(e.target.files?.[0])} />
            <div className="flex items-center gap-3">
              <button type="button" className={buttonClass.secondary} disabled={upload.isPending}
                onClick={() => fileInput.current?.click()}>
                Choose file…
              </button>
              <span className="text-sm text-ink-2">
                {file ? `${file.name} (${formatBytes(file.size)})` : 'No file selected'}
              </span>
            </div>
            {fileError && <p className="mt-1 text-sm text-critical">✕ {fileError}</p>}
          </div>
        </Card>

        {upload.isError && <div className="mt-4"><ErrorMessage error={upload.error} /></div>}

        <div className="mt-4 flex items-center gap-4">
          <button type="submit" className={buttonClass.primary} disabled={upload.isPending}>
            {upload.isPending && <Spinner />}
            Upload and analyze
          </button>
          {progress && <UploadProgress {...progress} />}
        </div>
      </form>
    </div>
  )
}

function UploadProgress({ stage, fraction }: { stage: UploadStage; fraction: number }) {
  const pct = Math.round(fraction * 100)
  return (
    <div className="flex flex-1 items-center gap-3 text-sm text-ink-2" aria-live="polite">
      <span>{STAGE_LABEL[stage]}{stage === 'uploading' && ` ${pct}%`}</span>
      {stage === 'uploading' && (
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-line" role="progressbar"
          aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
        </div>
      )}
    </div>
  )
}

const inputClass =
  'w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-accent disabled:opacity-60'

function TextField({ label, ...props }: { label: string } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{label}</span>
      <input {...props} maxLength={100} className={inputClass} />
    </label>
  )
}
