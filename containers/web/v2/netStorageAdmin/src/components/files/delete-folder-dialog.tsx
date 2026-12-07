import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef } from 'react'
import { ApiError } from '@/api/client'
import { netStorageMutations } from '@/api/query'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'

type DeleteFolderDialogProps = {
  path: string
  onClose: () => void
  onDeleted: () => void
  onRestoreFocus: () => void
}

function deleteError(error: Error) {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'Папка непустая.'
    if (error.status === 403) return 'Удаление этой папки запрещено.'
    if (error.status === 404) return 'Папка не найдена.'
  }
  return 'Не удалось удалить папку. Повторите попытку.'
}

export function DeleteFolderDialog({ path, onClose, onDeleted, onRestoreFocus }: DeleteFolderDialogProps) {
  const queryClient = useQueryClient()
  const deleteFolder = useMutation(netStorageMutations.deleteEntry(queryClient))
  const cancel = useRef<HTMLButtonElement>(null)

  return (
    <Dialog open onOpenChange={open => { if (!open && !deleteFolder.isPending) onClose() }}>
      <DialogContent
        role="alertdialog"
        className="gap-5 p-6 data-closed:animate-none"
        showCloseButton={!deleteFolder.isPending}
        onOpenAutoFocus={event => {
          event.preventDefault()
          cancel.current?.focus()
        }}
        onCloseAutoFocus={event => {
          event.preventDefault()
          onRestoreFocus()
        }}
      >
        <DialogHeader>
          <DialogTitle className="text-lg font-semibold">Удалить папку?</DialogTitle>
          <DialogDescription className="break-all">
            Папка <span className="font-medium text-foreground">storage/{path}</span> будет удалена. Удалять можно только пустые папки.
          </DialogDescription>
        </DialogHeader>
        {deleteFolder.error && <p role="alert" className="text-sm text-destructive">{deleteError(deleteFolder.error)}</p>}
        <DialogFooter className="-mx-6 -mb-6 flex-row justify-end px-6">
          <Button ref={cancel} type="button" variant="outline" disabled={deleteFolder.isPending} onClick={onClose}>Отмена</Button>
          <Button
            type="button"
            variant="destructive"
            disabled={deleteFolder.isPending}
            onClick={() => deleteFolder.mutate({ path }, { onSuccess: onDeleted })}
          >
            {deleteFolder.isPending ? 'Удаляем…' : 'Удалить'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
