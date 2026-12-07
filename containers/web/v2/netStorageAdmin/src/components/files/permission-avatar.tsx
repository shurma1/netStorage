import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { cn } from '@/lib/utils'

const colors = [
  'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200',
  'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-200',
  'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200',
  'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200',
  'bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200',
  'bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-200',
  'bg-pink-100 text-pink-800 dark:bg-pink-950 dark:text-pink-200',
]

export function PermissionAvatar({ name, compact = false }: { name: string; compact?: boolean }) {
  let hash = 0
  for (const character of name) hash = (Math.imul(hash, 31) + character.charCodeAt(0)) >>> 0

  return (
    <Avatar aria-hidden="true" className={compact ? 'size-4 ring-2 ring-card' : 'size-7'}>
      <AvatarFallback className={cn(
        'font-semibold',
        compact ? 'text-[8px]' : 'text-xs',
        colors[hash % colors.length],
      )}>
        {name.slice(0, 2).toUpperCase()}
      </AvatarFallback>
    </Avatar>
  )
}
