import {
  createColumnHelper,
  createSortedRowModel,
  rowSelectionFeature,
  rowSortingFeature,
  sortFn_alphanumeric,
  tableFeatures,
  useTable,
  type RowSelectionState,
} from '@tanstack/react-table'
import type { Channel } from '../api/types'
import { formatNumber } from '../lib/format'

export const MAX_SELECTED = 4

const features = tableFeatures({
  rowSelectionFeature, // the checkboxes pick which signals to chart
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
  sortFns: { alphanumeric: sortFn_alphanumeric },
})

const col = createColumnHelper<typeof features, Channel>()
const stat = (key: 'min' | 'mean' | 'max') =>
  col.accessor(key, {
    header: key[0].toUpperCase() + key.slice(1),
    cell: (info) => formatNumber(info.getValue(), 2),
    sortUndefined: 'last',
  })

const columns = col.columns([
  col.display({
    id: 'select',
    header: '',
    cell: ({ row }) => (
      <input type="checkbox" aria-label={`Chart ${row.original.name}`}
        checked={row.getIsSelected()} disabled={!row.getCanSelect()}
        onChange={row.getToggleSelectedHandler()} className="size-4 accent-[var(--series-1)]" />
    ),
  }),
  col.accessor('name', { header: 'Signal', sortFn: 'alphanumeric' }),
  col.accessor('unit', { header: 'Unit', cell: (info) => info.getValue() ?? '–' }),
  col.accessor('group_name', { header: 'Group' }),
  col.accessor('sample_rate_hz', {
    header: 'Rate',
    cell: (info) => (info.getValue() == null ? '–' : `${formatNumber(info.getValue(), 1)} Hz`),
  }),
  col.accessor('sample_count', { header: 'Samples', cell: (info) => formatNumber(info.getValue(), 0) }),
  stat('min'),
  stat('mean'),
  stat('max'),
])

/** Selection state lives in the parent, so the charts can read which channels are picked. */
export function ChannelTable({ channels, selection, onSelectionChange }: {
  channels: Channel[]
  selection: RowSelectionState
  onSelectionChange: (updater: RowSelectionState | ((old: RowSelectionState) => RowSelectionState)) => void
}) {
  const selectedCount = Object.values(selection).filter(Boolean).length
  const table = useTable({
    features,
    columns,
    data: channels,
    getRowId: (channel) => channel.name, // selection keys are channel names, not row indexes
    state: { rowSelection: selection },
    onRowSelectionChange: onSelectionChange,
    enableRowSelection: (row) => row.getIsSelected() || selectedCount < MAX_SELECTED,
  })

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="border-b border-line text-left text-ink-2">
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((header) => (
                <th key={header.id} className="px-3 py-2 font-medium">
                  {header.column.getCanSort() ? (
                    <button onClick={header.column.getToggleSortingHandler()}
                      className="inline-flex items-center gap-1 hover:text-ink">
                      <table.FlexRender header={header} />
                      <span aria-hidden className="w-3">
                        {{ asc: '▲', desc: '▼' }[header.column.getIsSorted() as string] ?? ''}
                      </span>
                    </button>
                  ) : (
                    <table.FlexRender header={header} />
                  )}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} onClick={() => row.getCanSelect() && row.toggleSelected()}
              className={`cursor-pointer border-b border-line last:border-0 ${row.getIsSelected() ? 'bg-accent/8' : 'hover:bg-page'}`}>
              {row.getAllCells().map((cell) => (
                <td key={cell.id} className="tabular px-3 py-2"
                  onClick={cell.column.id === 'select' ? (e) => e.stopPropagation() : undefined}>
                  <table.FlexRender cell={cell} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
