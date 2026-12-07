import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { netStorageMutations } from '@/api/query'
import { userDetailsPath } from '@/app/user-paths'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { UserForm } from '@/components/users/user-form'
import type { UserFormValues } from '@/components/users/user-form'
import { userFormError } from '@/components/users/user-form-error'

export function CreateUserDialog() {
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const createUser = useMutation(netStorageMutations.createUser(queryClient))

  function close() {
    createUser.reset()
    setOpen(false)
  }

  function handleOpenChange(nextOpen: boolean) {
    if (createUser.isPending) return
    if (nextOpen) setOpen(true)
    else close()
  }

  function handleSubmit({ username, password }: UserFormValues) {
    createUser.mutate({ username, password }, {
      onSuccess: user => {
        close()
        void navigate(userDetailsPath(user.username))
      },
    })
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button type="button">Создать</Button>
      </DialogTrigger>
      <DialogContent
        aria-describedby={undefined}
        className="max-h-[calc(100dvh-2rem)] gap-5 overflow-y-auto p-6 data-closed:animate-none sm:max-w-md"
        showCloseButton={!createUser.isPending}
      >
        <DialogHeader>
          <DialogTitle className="text-lg font-semibold">Создать пользователя</DialogTitle>
        </DialogHeader>
        <UserForm
          pending={createUser.isPending}
          error={createUser.error ? userFormError(createUser.error, 'Не удалось создать пользователя') : undefined}
          onCancel={close}
          onClearError={createUser.reset}
          onSubmit={handleSubmit}
        />
      </DialogContent>
    </Dialog>
  )
}
