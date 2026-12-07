import { Eye, EyeOff } from 'lucide-react'
import { useState } from 'react'
import type { ComponentProps } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

type PasswordInputProps = Omit<ComponentProps<typeof Input>, 'type'> & {
  id: string
  visibilityLabel?: string
}

export function PasswordInput({ id, visibilityLabel = 'пароль', className, disabled, ...props }: PasswordInputProps) {
  const [visible, setVisible] = useState(false)
  const Icon = visible ? EyeOff : Eye

  return (
    <div className="relative">
      <Input
        {...props}
        id={id}
        type={visible ? 'text' : 'password'}
        autoCapitalize="none"
        spellCheck={false}
        className={cn('pe-9', className)}
        disabled={disabled}
      />
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        className="absolute inset-y-0 end-0.5 my-auto text-muted-foreground active:not-aria-[haspopup]:translate-none"
        aria-label={`${visible ? 'Скрыть' : 'Показать'} ${visibilityLabel}`}
        aria-controls={id}
        disabled={disabled}
        onClick={() => setVisible(current => !current)}
      >
        <Icon aria-hidden="true" />
      </Button>
    </div>
  )
}
