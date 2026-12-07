import { Eye, Pencil } from 'lucide-react'
import { useState } from 'react'
import type { MouseEvent } from 'react'
import type { AccessLevel, FolderAccess } from '@/api/types'
import { PermissionAvatar } from '@/components/files/permission-avatar'
import { Badge } from '@/components/ui/badge'
import { HoverCard, HoverCardContent, HoverCardTrigger } from '@/components/ui/hover-card'

type OpenPermissions = (event: MouseEvent<HTMLButtonElement>) => void

function AccessGroup({ level, users, onOpen }: { level: AccessLevel; users: string[]; onOpen: OpenPermissions }) {
  const [hovering, setHovering] = useState(false)
  if (!users.length) return null

  const Icon = level === 'rw' ? Pencil : Eye
  const label = level === 'rw' ? 'Чтение и запись' : 'Только чтение'
  const visible = users.slice(0, 3)
  const remaining = users.length - visible.length

  return (
    <HoverCard open={hovering} onOpenChange={setHovering} openDelay={150} closeDelay={100}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          className="pointer-events-auto flex h-6 cursor-pointer items-center gap-1 rounded-full border bg-card py-0.5 ps-1.5 pe-0.5 text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
          aria-label={`${label}: ${users.join(', ')}`}
          aria-haspopup="dialog"
          onClick={event => {
            setHovering(false)
            onOpen(event)
          }}
        >
          <Icon className="size-3.5 shrink-0" aria-hidden="true" />
          <span className="flex items-center -space-x-1.5" aria-hidden="true">
            {visible.map(name => <PermissionAvatar key={name} name={name} compact />)}
            {remaining > 0 && (
              <span className="relative grid h-4 min-w-4 place-items-center rounded-full bg-muted px-0.5 text-[8px] font-semibold tabular-nums ring-2 ring-card">
                +{remaining}
              </span>
            )}
          </span>
        </button>
      </HoverCardTrigger>
      <HoverCardContent align="end" className="w-52 p-2" collisionPadding={8}>
        <p className="px-1 pb-1 text-xs font-medium text-muted-foreground">{label}</p>
        <ul className="max-h-64 space-y-0.5 overflow-y-auto overscroll-contain">
          {users.map(name => (
            <li key={name} className="flex items-center gap-2 rounded-md px-1 py-1 text-sm">
              <PermissionAvatar name={name} />
              <span className="min-w-0 break-all">{name}</span>
            </li>
          ))}
        </ul>
      </HoverCardContent>
    </HoverCard>
  )
}

export function FolderAccessGroups({ access, adminId, onOpen }: {
  access: FolderAccess[]
  adminId: number
  onOpen: OpenPermissions
}) {
  const users = access.filter(grant => grant.user_id !== adminId)
  const readers = users.filter(grant => grant.access === 'ro').map(grant => grant.username)
  const writers = users.filter(grant => grant.access === 'rw').map(grant => grant.username)

  return (
    <div className="pointer-events-none absolute inset-y-0 end-2 flex w-[170px] items-center justify-end gap-1.5">
      {readers.length || writers.length ? (
        <>
          <AccessGroup level="rw" users={writers} onOpen={onOpen} />
          <AccessGroup level="ro" users={readers} onOpen={onOpen} />
        </>
      ) : (
        <Badge variant="outline" asChild className="pointer-events-auto cursor-pointer bg-card text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
          <button type="button" aria-haspopup="dialog" onClick={onOpen}>Только админ</button>
        </Badge>
      )}
    </div>
  )
}
