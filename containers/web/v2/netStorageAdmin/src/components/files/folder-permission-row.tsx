import { Ban, Eye, Lock, Pencil, RotateCcw } from 'lucide-react'
import type { FolderAccessLevel, User } from '@/api/types'
import { PermissionAvatar } from '@/components/files/permission-avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { cn } from '@/lib/utils'

export type PermissionChoice = FolderAccessLevel | 'inherit'

const options = [
  { value: 'none', label: 'Нет', icon: Ban },
  { value: 'ro', label: 'Чтение', icon: Eye },
  { value: 'rw', label: 'Запись', icon: Pencil },
] as const

type FolderPermissionRowProps = {
  user: User
  choice: FolderAccessLevel
  changed: boolean
  restoring: boolean
  canInherit: boolean
  saving: boolean
  onChange: (choice: PermissionChoice) => void
}

export function FolderPermissionRow({ user, choice, changed, restoring, canInherit, saving, onChange }: FolderPermissionRowProps) {
  const locked = user.role === 'admin' ? 'Администратор' : !user.is_active ? 'Заблокирован' : null

  return (
    <li className={cn(
      'flex min-h-11 flex-wrap items-center justify-between gap-x-2 gap-y-1 rounded-lg px-2 py-1.5',
      changed && 'bg-muted',
    )}>
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <PermissionAvatar name={user.username} />
        <span className="min-w-0 truncate text-sm font-medium" title={user.username}>{user.username}</span>
        {canInherit && !locked && (
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            aria-label={`Наследовать права для ${user.username}`}
            title="Наследовать права"
            aria-pressed={restoring}
            disabled={saving}
            className={cn('shrink-0 text-muted-foreground', restoring && 'bg-background text-foreground')}
            onClick={() => onChange('inherit')}
          >
            <RotateCcw aria-hidden="true" />
          </Button>
        )}
      </div>
      {locked ? (
        <Badge variant="outline" className="text-muted-foreground">
          <Lock aria-hidden="true" />
          {locked}
        </Badge>
      ) : (
        <ToggleGroup
          type="single"
          spacing={0}
          size="sm"
          variant="outline"
          disabled={saving}
          value={choice}
          onValueChange={value => {
            if (value) onChange(value as FolderAccessLevel)
          }}
          aria-label={`Доступ для ${user.username}`}
          className="shrink-0"
        >
          {options.map(({ value, label, icon: Icon }) => (
            <ToggleGroupItem
              value={value}
              key={value}
              title={value === 'rw' ? 'Чтение и запись' : undefined}
              className="gap-1 text-[11px] data-[state=on]:border-primary data-[state=on]:bg-primary data-[state=on]:text-primary-foreground min-[420px]:text-xs [&>svg]:size-3"
            >
              <Icon className="hidden min-[420px]:block" aria-hidden="true" />
              {label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}
    </li>
  )
}
