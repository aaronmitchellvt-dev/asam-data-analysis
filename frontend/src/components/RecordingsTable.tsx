import {
  columnFilteringFeature,
  createColumnHelper,
  createFilteredRowModel,
  createSortedRowModel,
  filterFn_includesString,
  globalFilteringFeature,
  rowSortingFeature,
  sortFn_alphanumeric,
  sortFn_datetime,
  tableFeatures,
  useTable,
} from '@tanstack/react-table'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'
import type { Recording } from '../api/types'
import { formatBytes, formatDateTime, formatDuration } from '../lib/format'
import { StatusBadge } from './ui'

/*
 * TanStack Table v9: every feature beyond plain rendering is registered explicitly.
 * Defined at module scope so the object is stable across renders.
 */
const features = tableFeatures({
  columnFilteringFeature, // required by globalFilteringFeature
  globalFilteringFeature, // the search box
  rowSortingFeature, // click a header to sort
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  filterFns: { includesString: filterFn_includesString },
  sortFns: { alphanumeric: sortFn_alphanumeric, datetime: sortFn_datetime },
})

const col = createColumnHelper<typeof features, Recording>()

const columns = col.columns([
  col.accessor((r) => `${r.make} ${r.model}`, {
    id: 'vehicle',
    header: 'Vehicle',
    cell: (info) => (
      <Link to="/recordings/$recordingId" params={{ recordingId: info.row.original.id }}
        className="font-medium text-accent hover:underline">
        {info.getValue()}
      </Link>
    ),
  }),
  col.accessor('description', {
    header: 'Description',
    cell: (info) => <span className="text-ink-2">{info.getValue() ?? '–'}</span>,
    enableSorting: false,
  }),
  col.accessor('created_by', { header: 'Created by' }),
  col.accessor((r) => new Date(r.created_at), {
    id: 'created_at',
    header: 'Created',
    sortFn: 'datetime',
    cell: (info) => formatDateTime(info.row.original.created_at),
  }),
  col.accessor('duration_s', {
    header: 'Duration',
    cell: (info) => formatDuration(info.getValue()),
    sortUndefined: 'last',
  }),
  col.accessor('file_size_bytes', {
    header: 'Size',
    cell: (info) => formatBytes(info.getValue()),
  }),
  col.accessor('status', {
    header: 'Status',
    cell: (info) => <StatusBadge status={info.getValue()} />,
  }),
])

export function RecordingsTable({ data }: { data: Recording[] }) {
  const [globalFilter, setGlobalFilter] = useState('')
  const table = useTable({
    features,
    columns,
    data,
    state: { globalFilter },
    onGlobalFilterChange: setGlobalFilter,
    globalFilterFn: 'includesString',
    initialState: { sorting: [{ id: 'created_at', desc: true }] },
  })

  const rows = table.getRowModel().rows
  return (
    <div>
      <input
        type="search"
        value={globalFilter}
        onChange={(e) => setGlobalFilter(e.target.value)}
        placeholder="Search vehicle, description, creator…"
        className="mb-4 w-full max-w-sm rounded-lg border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-accent"
      />
      <div className="overflow-x-auto rounded-xl border border-line bg-surface">
        <table className="w-full text-sm">
          <thead className="border-b border-line text-left text-ink-2">
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => {
                  const sorted = header.column.getIsSorted()
                  return (
                    <th key={header.id} className="px-4 py-2.5 font-medium">
                      {header.column.getCanSort() ? (
                        <button onClick={header.column.getToggleSortingHandler()}
                          className="inline-flex items-center gap-1 hover:text-ink">
                          <table.FlexRender header={header} />
                          <span aria-hidden className="w-3">
                            {sorted === 'asc' ? '▲' : sorted === 'desc' ? '▼' : ''}
                          </span>
                        </button>
                      ) : (
                        <table.FlexRender header={header} />
                      )}
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-b border-line last:border-0 hover:bg-page">
                {row.getAllCells().map((cell) => (
                  <td key={cell.id} className="tabular px-4 py-2.5">
                    <table.FlexRender cell={cell} />
                  </td>
                ))}
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={columns.length} className="px-4 py-8 text-center text-ink-2">
                  {data.length ? 'No recordings match your search.' : 'No recordings yet.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
