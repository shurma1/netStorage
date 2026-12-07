import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useId } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from '@/api/client'
import { netStorageMutations } from '@/api/query'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'

type CreateFolderDialogProps = {
  parent: string
  onClose: () => void
  onCreated: () => void
  onRestoreFocus: () => void
}

function folderError(error: Error) {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'Объект с таким именем уже существует.'
    if (error.status === 422) return 'Укажите допустимое имя папки.'
    if (error.status === 404) return 'Родительская папка не найдена.'
    if (error.status === 403) return 'Создание папки в этом каталоге запрещено.'
  }
  return 'Не удалось создать папку. Повторите попытку.'
}

export function CreateFolderDialog({ parent, onClose, onCreated, onRestoreFocus }: CreateFolderDialogProps) {
  const queryClient = useQueryClient()
  const createFolder = useMutation(netStorageMutations.createDirectory(queryClient))
  const nameId = useId()
  const errorId = `${nameId}-error`

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (createFolder.isPending) return

    const form = new FormData(event.currentTarget)
    const name = String(form.get('name') ?? '')
    createFolder.mutate({ parent, name }, { onSuccess: onCreated })
  }

  return (
    <Dialog open onOpenChange={open => { if (!open && !createFolder.isPending) onClose() }}>
      <DialogContent
        className="gap-5 p-6 data-closed:animate-none"
        showCloseButton={!createFolder.isPending}
        onCloseAutoFocus={event => {
          event.preventDefault()
          onRestoreFocus()
        }}
      >
        <DialogHeader>
          <DialogTitle className="text-lg font-semibold">Создать папку</DialogTitle>
          <DialogDescription className="break-all">Каталог <span className="font-medium text-foreground">{parent ? `storage/${parent}` : 'storage'}</span></DialogDescription>
        </DialogHeader>
        <form className="space-y-5" aria-busy={createFolder.isPending} onSubmit={submit}>
          <div className="grid gap-1.5">
            <label htmlFor={nameId} className="text-sm font-medium">Имя папки</label>
            <Input
              id={nameId}
              name="name"
              autoComplete="off"
              required
              maxLength={255}
              disabled={createFolder.isPending}
              aria-describedby={createFolder.error ? errorId : undefined}
              onChange={createFolder.isError ? () => createFolder.reset() : undefined}
            />
            {createFolder.error && <p id={errorId} role="alert" className="text-sm text-destructive">{folderError(createFolder.error)}</p>}
          </div>
          <DialogFooter className="-mx-6 -mb-6 flex-row justify-end px-6">
            <Button type="button" variant="outline" onClick={onClose} disabled={createFolder.isPending}>Отмена</Button>
            <Button type="submit" disabled={createFolder.isPending}>{createFolder.isPending ? 'Создаём…' : 'Создать'}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
