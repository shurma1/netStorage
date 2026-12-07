import { ThemeToggle } from '@/components/theme-toggle'
import { SidebarTrigger } from '@/components/ui/sidebar'

export function AdminHeader() {
  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b px-4">
      <SidebarTrigger aria-label="Переключить боковое меню" />
      <ThemeToggle />
    </header>
  )
}
