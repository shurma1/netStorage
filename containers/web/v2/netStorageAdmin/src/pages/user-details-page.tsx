import { useQuery } from '@tanstack/react-query'
import type { UseQueryResult } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { netStorageQueries } from '@/api/query'
import type { User } from '@/api/types'
import { usersPath } from '@/app/user-paths'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { DeleteUserDialog } from '@/components/users/delete-user-dialog'
import { EditUserDialog } from '@/components/users/edit-user-dialog'
import { UserCertificate } from '@/components/users/user-certificate'
import { UserDetails } from '@/components/users/user-details'

function UserDetailsContent({ user }: { user: UseQueryResult<User | null> }) {
  if (user.isPending || (user.isFetching && !user.data)) {
    return (
      <div role="status" aria-label="Загрузка пользователя">
        <Skeleton className="h-36 w-full motion-reduce:animate-none" aria-hidden="true" />
      </div>
    )
  }

  if (user.isLoadingError) {
    const message = user.error.name === 'TimeoutError' ? 'Сервер не ответил вовремя' : 'Не удалось загрузить пользователя'

    return (
      <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
        <p role="alert">{message}</p>
        <Button type="button" size="sm" variant="outline" onClick={() => { void user.refetch() }}>Повторить</Button>
      </div>
    )
  }

  if (!user.data) return <p className="text-sm text-muted-foreground">Пользователь не найден</p>

  return (
    <div className="space-y-4">
      <UserDetails user={user.data} />
      <UserCertificate key={user.data.id} user={user.data} />
    </div>
  )
}

export function UserDetailsPage() {
  const { username = '' } = useParams()
  const user = useQuery(netStorageQueries.user(username))

  return (
    <section className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8" aria-labelledby="user-heading">
      <Button asChild size="sm" variant="ghost" className="-ms-2">
        <Link to={usersPath}>
          <ArrowLeft aria-hidden="true" />
          К списку пользователей
        </Link>
      </Button>
      <div className="mt-3 mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 id="user-heading" className="min-w-0 text-2xl font-semibold break-all tracking-tight">{username}</h1>
        {user.data && (
          <div key={user.data.id} className="flex flex-wrap gap-2">
            <EditUserDialog user={user.data} />
            <DeleteUserDialog user={user.data} />
          </div>
        )}
      </div>
      <UserDetailsContent user={user} />
    </section>
  )
}
