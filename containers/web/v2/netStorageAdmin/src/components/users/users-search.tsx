import { Search } from 'lucide-react'
import { Input } from '@/components/ui/input'

type UsersSearchProps = {
  value: string
  onChange: (value: string) => void
}

export function UsersSearch({ value, onChange }: UsersSearchProps) {
  return (
    <div className="relative w-full" role="search" aria-label="Поиск пользователей">
      <Search className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
      <Input
        type="search"
        aria-label="Поиск по логину"
        aria-controls="users-table"
        placeholder="Поиск по логину"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        maxLength={80}
        value={value}
        onChange={event => onChange(event.currentTarget.value)}
        className="h-9 ps-9"
      />
    </div>
  )
}
