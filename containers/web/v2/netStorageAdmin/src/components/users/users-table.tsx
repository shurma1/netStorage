import { Link } from 'react-router'
import type { User } from '@/api/types'
import { userDetailsPath } from '@/app/user-paths'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { certificateStatusLabel, roleLabels } from '@/components/users/user-labels'
import { UserStatus } from '@/components/users/user-status'
import { UsersTableSkeleton } from '@/components/users/users-table-skeleton'

const columns = ['Логин', 'Роль', 'Статус', 'Сертификат']

type UsersTableProps = {
  users: User[]
  loading: boolean
  error: Error | null
  onRetry: () => void
}

function UserRow({ user }: { user: User }) {
  return (
    <TableRow className="relative cursor-pointer focus-within:bg-muted/50">
      <TableCell className="h-11 truncate px-3 font-medium sm:px-4">
        <Link
          to={userDetailsPath(user.username)}
          title={user.username}
          className="underline-offset-4 outline-none after:absolute after:inset-0 hover:underline focus-visible:underline focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring"
        >
          {user.username}
        </Link>
      </TableCell>
      <TableCell className="px-3 sm:px-4">{roleLabels[user.role]}</TableCell>
      <TableCell className="px-3 sm:px-4"><UserStatus active={user.is_active === 1} /></TableCell>
      <TableCell className="px-3 text-muted-foreground sm:px-4">
        {certificateStatusLabel(user.certificate_status)}
      </TableCell>
    </TableRow>
  )
}

function UsersTableRows({ users, loading, error, onRetry }: UsersTableProps) {
  if (loading) return <UsersTableSkeleton />

  if (error) {
    const message = error.name === 'TimeoutError' ? 'Сервер не ответил вовремя' : 'Не удалось загрузить пользователей'

    return (
      <TableRow className="hover:bg-transparent">
        <TableCell colSpan={columns.length} className="h-28 text-center">
          <div className="flex flex-col items-center gap-2">
            <p role="alert" className="text-muted-foreground">{message}</p>
            <Button type="button" size="sm" variant="outline" onClick={onRetry}>Повторить</Button>
          </div>
        </TableCell>
      </TableRow>
    )
  }

  if (!users.length) {
    return (
      <TableRow className="hover:bg-transparent">
        <TableCell colSpan={columns.length} className="h-24 text-center text-muted-foreground">
          Пользователи не найдены
        </TableCell>
      </TableRow>
    )
  }

  return users.map(user => <UserRow key={user.id} user={user} />)
}

export function UsersTable(props: UsersTableProps) {
  return (
    <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
      {props.loading && <span className="sr-only" role="status">Загрузка пользователей</span>}
      <Table id="users-table" aria-label="Пользователи" aria-busy={props.loading} className="min-w-[30rem] table-fixed">
        <TableHeader className="bg-muted/40">
          <TableRow className="hover:bg-transparent">
            {columns.map((column, index) => (
              <TableHead key={column} scope="col" className={index === 0 ? 'h-10 w-28 px-3 sm:w-1/3 sm:px-4' : 'h-10 px-3 sm:px-4'}>
                {column}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          <UsersTableRows {...props} />
        </TableBody>
      </Table>
    </div>
  )
}
