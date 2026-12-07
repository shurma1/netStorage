import { Monitor, Moon, Sun } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useTheme } from '@/hooks/use-theme'

const options = {
  light: { label: 'Светлая', Icon: Sun },
  dark: { label: 'Тёмная', Icon: Moon },
  system: { label: 'Как в системе', Icon: Monitor },
}

export function ThemeToggle() {
  const { theme, chooseTheme } = useTheme()
  const CurrentIcon = options[theme].Icon

  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="icon" aria-label="Сменить тему">
          <CurrentIcon aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="data-closed:animate-none">
        <DropdownMenuRadioGroup value={theme} onValueChange={chooseTheme}>
          {Object.entries(options).map(([value, { label, Icon }]) => (
            <DropdownMenuRadioItem key={value} value={value}>
              <Icon aria-hidden="true" />
              {label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
