import { useId, useState } from 'react'
import type { FormEvent } from 'react'
import { userLoginPattern } from '@/api/types'
import type { User } from '@/api/types'
import { Button } from '@/components/ui/button'
import { DialogFooter } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { PasswordInput } from '@/components/ui/password-input'

export type UserFormValues = { username: string; password: string; active: boolean }

type UserFormProps = {
  user?: User
  pending: boolean
  error?: string
  onCancel: () => void
  onClearError: () => void
  onSubmit: (values: UserFormValues) => void
}

export function UserForm({ user, pending, error, onCancel, onClearError, onSubmit }: UserFormProps) {
  const [passwordMismatch, setPasswordMismatch] = useState(false)
  const id = useId()
  const passwordHintId = `${id}-password-help`
  const passwordErrorId = `${id}-password-error`

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return

    const form = new FormData(event.currentTarget)
    const password = String(form.get('password') ?? '')
    const mismatch = password !== form.get('passwordConfirmation')
    setPasswordMismatch(mismatch)
    if (mismatch) {
      const confirmation = event.currentTarget.elements.namedItem('passwordConfirmation')
      if (confirmation instanceof HTMLInputElement) confirmation.focus()
      return
    }

    onSubmit({ username: String(form.get('username') ?? ''), password, active: form.has('active') })
  }

  return (
    <form onSubmit={handleSubmit} onChange={error ? onClearError : undefined} className="space-y-5" aria-busy={pending}>
      <div className="space-y-4">
        <div className="grid gap-1.5">
          <label htmlFor={`${id}-login`} className="text-sm font-medium">Логин</label>
          <Input
            id={`${id}-login`}
            name="username"
            defaultValue={user?.username}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={31}
            pattern={userLoginPattern}
            title="Строчные латинские буквы, цифры, дефис и подчёркивание. Начните с буквы."
            required
            disabled={pending}
          />
        </div>
        <div className="grid gap-1.5">
          <label htmlFor={`${id}-password`} className="text-sm font-medium">Пароль</label>
          <PasswordInput
            id={`${id}-password`}
            name="password"
            autoComplete="new-password"
            minLength={15}
            maxLength={128}
            aria-describedby={passwordHintId}
            required={!user}
            disabled={pending}
            onChange={() => setPasswordMismatch(false)}
          />
          <p id={passwordHintId} className="text-sm text-muted-foreground">
            От 15 до 128 символов.{user && ' Пустые поля сохраняют текущий пароль.'}
          </p>
        </div>
        <div className="grid gap-1.5">
          <label htmlFor={`${id}-confirmation`} className="text-sm font-medium">Повторите пароль</label>
          <PasswordInput
            id={`${id}-confirmation`}
            name="passwordConfirmation"
            visibilityLabel="подтверждение пароля"
            autoComplete="new-password"
            maxLength={128}
            aria-invalid={passwordMismatch}
            aria-describedby={passwordMismatch ? passwordErrorId : undefined}
            required={!user}
            disabled={pending}
            onChange={() => setPasswordMismatch(false)}
          />
          {passwordMismatch && (
            <p id={passwordErrorId} role="alert" className="text-sm text-destructive">Пароли не совпадают</p>
          )}
        </div>
        {user && (
          <label className="inline-flex items-center gap-2 text-sm font-medium">
            <input name="active" type="checkbox" defaultChecked={user.is_active === 1} className="size-4 accent-primary" disabled={pending} />
            Активен
          </label>
        )}
        {error && !passwordMismatch && <p role="alert" className="text-sm text-destructive">{error}</p>}
      </div>
      <DialogFooter className="-mx-6 -mb-6 flex-row justify-end px-6">
        <Button type="button" variant="outline" disabled={pending} onClick={onCancel}>Отмена</Button>
        <Button type="submit" disabled={pending}>
          {user ? (pending ? 'Сохраняем…' : 'Сохранить') : (pending ? 'Создаём…' : 'Создать')}
        </Button>
      </DialogFooter>
    </form>
  )
}
