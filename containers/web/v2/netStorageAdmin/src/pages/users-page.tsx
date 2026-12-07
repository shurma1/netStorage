import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { netStorageQueries } from '@/api/query'
import { CreateUserDialog } from '@/components/users/create-user-dialog'
import { UsersPagination } from '@/components/users/users-pagination'
import { UsersSearch } from '@/components/users/users-search'
import { UsersTable } from '@/components/users/users-table'

export function UsersPage() {
  const [input, setInput] = useState('')
  const [filters, setFilters] = useState({ search: '', page: 1 })
  const search = input.trim()

  useEffect(() => {
    if (search === filters.search) return

    const timer = window.setTimeout(() => setFilters({ search, page: 1 }), 250)
    return () => window.clearTimeout(timer)
  }, [search, filters.search])

  const users = useQuery(netStorageQueries.users({ page: filters.page, search: filters.search || undefined }))

  return (
    <section className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8" aria-labelledby="users-heading">
      <div className="flex items-center justify-between gap-3">
        <h1 id="users-heading" className="text-2xl font-semibold tracking-tight">Пользователи</h1>
        <CreateUserDialog />
      </div>
      <div className="mt-4 mb-3">
        <UsersSearch value={input} onChange={setInput} />
      </div>
      <UsersTable
        users={users.data?.items ?? []}
        loading={users.isPending}
        error={users.isLoadingError ? users.error : null}
        onRetry={() => { void users.refetch() }}
      />
      {(filters.page > 1 || users.data?.has_more) && (
        <UsersPagination
          page={filters.page}
          hasMore={users.data?.has_more ?? false}
          onPageChange={page => setFilters(current => ({ ...current, page }))}
        />
      )}
    </section>
  )
}
