import { Skeleton } from '@/components/ui/skeleton'
import { TableCell, TableRow } from '@/components/ui/table'

const columnWidths = ['w-28', 'w-20', 'w-16', 'w-24']

export function UsersTableSkeleton() {
  return Array.from({ length: 5 }, (_, row) => (
    <TableRow key={row} aria-hidden="true" className="hover:bg-transparent">
      {columnWidths.map(width => (
        <TableCell key={width} className="h-11 px-3 sm:px-4">
          <Skeleton className={`h-4 ${width} max-w-full motion-reduce:animate-none`} />
        </TableCell>
      ))}
    </TableRow>
  ))
}
