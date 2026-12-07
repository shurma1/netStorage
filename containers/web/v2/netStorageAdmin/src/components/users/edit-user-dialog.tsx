import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { netStorageMutations } from '@/api/query'
import type { User, UserPatch } from '@/api/types'
import { userDetailsPath } from '@/app/user-paths'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { UserForm } from '@/components/users/user-form'
import type { UserFormValues } from '@/components/users/user-form'
import { userFormError } from '@/components/users/user-form-error'

export function EditUserDialog({ user }: { user: User }) {
  const [editingUser, setEditingUser] = useState<User | null>(null)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const updateUser = useMutation(netStorageMutations.updateUser(queryClient))
  const protectedUser = user.role === 'admin'

  function close() {
    updateUser.reset()
    setEditingUser(null)
  }

  function handleOpenChange(nextOpen: boolean) {
    if (protectedUser || updateUser.isPending) return
    if (nextOpen) setEditingUser(user)
    else close()
  }

  function handleSubmit({ username, password, active }: UserFormValues) {
    if (!editingUser) return

    const body: UserPatch = {}
    if (username !== editingUser.username) body.username = username
    if (password) body.password = password
    if (active !== (editingUser.is_active === 1)) body.is_active = active

    if (Object.keys(body).length === 0) {
      close()
      return
    }

    updateUser.mutate({ id: editingUser.id, body }, {
      onSuccess: updated => {
        close()
        if (updated.username !== editingUser.username) {
          void navigate(userDetailsPath(updated.username), { replace: true })
        }
      },
    })
  }

  return (
    <Dialog open={editingUser !== null} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button type="button" disabled={protectedUser}>Редактировать пользователя</Button>
      </DialogTrigger>
      <DialogContent
        aria-describedby={undefined}
        className="max-h-[calc(100dvh-2rem)] gap-5 overflow-y-auto p-6 data-closed:animate-none sm:max-w-md"
        showCloseButton={!updateUser.isPending}
      >
        <DialogHeader>
          <DialogTitle className="text-lg font-semibold">Редактировать пользователя</DialogTitle>
        </DialogHeader>
        {editingUser && (
          <UserForm
            user={editingUser}
            pending={updateUser.isPending}
            error={updateUser.error ? userFormError(updateUser.error, 'Не удалось сохранить изменения') : undefined}
            onCancel={close}
            onClearError={updateUser.reset}
            onSubmit={handleSubmit}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}
