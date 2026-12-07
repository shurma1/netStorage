export function UserStatus({ active }: { active: boolean }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span
        aria-hidden="true"
        className={active ? 'size-2 rounded-full bg-emerald-500' : 'size-2 rounded-full bg-muted-foreground/60'}
      />
      {active ? 'Активен' : 'Отключён'}
    </span>
  )
}
