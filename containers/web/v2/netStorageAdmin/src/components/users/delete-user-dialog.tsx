import { useMutation, useQueryClient } from '@tanstack/react-query'
import { LoaderCircle } from 'lucide-react'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { netStorageMutations } from '@/api/query'
import type { User } from '@/api/types'
import { usersPath } from '@/app/user-paths'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { userFormError } from '@/components/users/user-form-error'

export function DeleteUserDialog({ user }: { user: User }) {
  const [open, setOpen] = useState(false)
  const cancel = useRef<HTMLButtonElement>(null)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const deletion = useMutation(netStorageMutations.deleteUser(queryClient))

  if (user.role === 'admin') return null

  function changeOpen(nextOpen: boolean) {
    if (deletion.isPending) return
    if (!nextOpen) deletion.reset()
    setOpen(nextOpen)
  }

  function removeUser() {
    if (deletion.isPending) return

    deletion.mutate(user.id, {
      onSuccess: () => { void navigate(usersPath, { replace: true }) },
    })
  }

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>
        <Button type="button" variant="destructive">Удалить пользователя</Button>
      </DialogTrigger>
      <DialogContent
        role="alertdialog"
        className="gap-5 p-6 data-closed:animate-none"
        showCloseButton={!deletion.isPending}
        onOpenAutoFocus={event => {
          event.preventDefault()
          cancel.current?.focus()
        }}
      >
        <DialogHeader>
          <DialogTitle className="text-lg font-semibold">Удалить пользователя?</DialogTitle>
          <DialogDescription>
            Учётная запись <strong className="break-all font-medium text-foreground">{user.username}</strong> будет удалена.
            Сертификаты будут отозваны, а выданные права удалены. Файлы и папки сохранятся.
          </DialogDescription>
        </DialogHeader>
        {deletion.error && (
          <p role="alert" className="text-sm text-destructive">
            {userFormError(deletion.error, 'Не удалось удалить пользователя. Повторите попытку.')}
          </p>
        )}
        <DialogFooter className="-mx-6 -mb-6 flex-row justify-end px-6">
          <Button ref={cancel} type="button" variant="outline" onClick={() => changeOpen(false)} disabled={deletion.isPending}>
            Отмена
          </Button>
          <Button type="button" variant="destructive" onClick={removeUser} disabled={deletion.isPending} aria-busy={deletion.isPending}>
            {deletion.isPending && <LoaderCircle aria-hidden="true" className="animate-spin motion-reduce:animate-none" />}
            {deletion.isPending ? 'Удаляем…' : 'Удалить'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
