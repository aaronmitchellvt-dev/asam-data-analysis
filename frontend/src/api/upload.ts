import { apiFetch } from './client'
import type { CreateRecordingResponse, NewRecording, Recording, UploadTarget } from './types'

export type UploadStage = 'creating' | 'uploading' | 'finishing'

/**
 * The three-step upload:
 *   1. POST metadata -> the API creates the row and returns where to upload
 *   2. PUT the file straight to that URL (S3 pre-signed URL, or Flask locally)
 *   3. POST /complete -> the API checks the file is there and starts processing
 */
export async function uploadRecording(
  meta: NewRecording,
  file: File,
  onProgress: (stage: UploadStage, fraction: number) => void,
): Promise<Recording> {
  onProgress('creating', 0)
  const { recording, upload } = await apiFetch<CreateRecordingResponse>('/api/recordings', {
    method: 'POST',
    body: JSON.stringify({ ...meta, filename: file.name, file_size_bytes: file.size }),
  })

  await putWithProgress(upload, file, (fraction) => onProgress('uploading', fraction))

  onProgress('finishing', 1)
  return apiFetch<Recording>(`/api/recordings/${recording.id}/complete`, { method: 'POST' })
}

/**
 * fetch() can't report upload progress, so this uses XMLHttpRequest, whose `upload.onprogress`
 * fires as bytes are sent.
 */
function putWithProgress(target: UploadTarget, file: File, onProgress: (f: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open(target.method, target.url)
    for (const [name, value] of Object.entries(target.headers)) xhr.setRequestHeader(name, value)
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
    xhr.onload = () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve()
        : reject(new Error(`Upload failed: ${xhr.status} ${xhr.statusText}`))
    // A network error here is often CORS: check the bucket's CORS rule allows this origin.
    xhr.onerror = () => reject(new Error('Upload failed: network error (check S3 CORS settings)'))
    xhr.send(file)
  })
}
