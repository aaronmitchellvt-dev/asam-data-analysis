import { useSuspenseQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { recordingsQuery } from '../api/queries'
import { RecordingsTable } from '../components/RecordingsTable'
import { buttonClass, ErrorMessage } from '../components/ui'

export const Route = createFileRoute('/')({
  // Runs before the page renders (and on link hover): fills the Query cache.
  loader: ({ context }) => context.queryClient.ensureQueryData(recordingsQuery),
  component: RecordingsPage,
  errorComponent: ({ error }) => <ErrorMessage error={error} />,
})

function RecordingsPage() {
  // Data is already in the cache thanks to the loader, so this never shows a loading state.
  const { data } = useSuspenseQuery(recordingsQuery)
  return (
    <div>
      <div className="mb-6 flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Recordings</h1>
          <p className="text-sm text-ink-2">Uploaded MF4 measurement files and their analysis.</p>
        </div>
        <Link to="/recordings/new" className={buttonClass.primary}>
          Upload MF4
        </Link>
      </div>
      <RecordingsTable data={data} />
    </div>
  )
}
