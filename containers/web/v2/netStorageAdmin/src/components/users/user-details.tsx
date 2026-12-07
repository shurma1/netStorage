import type { User } from '@/api/types'
import { roleLabels } from '@/components/users/user-labels'
import { UserStatus } from '@/components/users/user-status'

export function UserDetails({ user }: { user: User }) {
  return (
    <dl className="grid gap-x-6 gap-y-5 rounded-xl border bg-card p-5 text-sm text-card-foreground sm:grid-cols-2">
      <div>
        <dt className="text-muted-foreground">Роль</dt>
        <dd className="mt-1">{roleLabels[user.role]}</dd>
      </div>
      <div>
        <dt className="text-muted-foreground">Статус</dt>
        <dd className="mt-1"><UserStatus active={user.is_active === 1} /></dd>
      </div>
    </dl>
  )
}
