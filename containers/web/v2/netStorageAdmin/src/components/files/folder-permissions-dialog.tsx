import { useQuery } from '@tanstack/react-query'
import { Folder, LoaderCircle } from 'lucide-react'
import { useId, useState } from 'react'
import { netStorageQueries } from '@/api/query'
import type { FolderAccess, FolderAccessLevel, PermissionsDraft } from '@/api/types'
import { FolderPermissionRow, type PermissionChoice } from '@/components/files/folder-permission-row'
import { useFolderPermissionChange } from '@/components/files/use-folder-permission-change'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'

type FolderPermissionsDialogProps = { path: string; onClose: () => void; onRestoreFocus: () => void }
type PermissionEdit = { original: FolderAccessLevel; choice: PermissionChoice }

function splitPath(path: string) {
  const separator = path.lastIndexOf('/')
  return { parent: separator === -1 ? '' : path.slice(0, separator), name: path.slice(separator + 1) }
}

function accessMap(access: FolderAccess[] | undefined) {
  return new Map(access?.map(grant => [grant.user_id, grant]))
}

function PermissionRowsSkeleton() {
  return (
    <div role="status" className="space-y-2.5 px-2 py-2">
      <span className="sr-only">Загружаем разрешения</span>
      {[0, 1, 2].map(row => (
        <div key={row} className="flex h-8 items-center gap-2" aria-hidden="true">
          <Skeleton className="size-7 rounded-full motion-reduce:animate-none" />
          <Skeleton className="h-3 w-16 motion-reduce:animate-none" />
          <Skeleton className="ms-auto h-7 w-32 motion-reduce:animate-none" />
        </div>
      ))}
    </div>
  )
}

export function FolderPermissionsDialog({ path, onClose, onRestoreFocus }: FolderPermissionsDialogProps) {
  const [draft, setDraft] = useState<Partial<Record<number, PermissionEdit>>>({})
  const [recursive, setRecursive] = useState(false)
  const recursiveId = useId()
  const { name, parent } = splitPath(path)
  const { name: parentName, parent: grandparent } = splitPath(parent)
  const nested = parent !== ''
  const users = useQuery(netStorageQueries.allUsers())
  const folder = useQuery({
    ...netStorageQueries.tree(parent),
    select: entries => entries.find(entry => entry.type === 'folder' && entry.name === name),
  })
  const parentFolder = useQuery({
    ...netStorageQueries.tree(grandparent),
    enabled: nested,
    select: entries => entries.find(entry => entry.type === 'folder' && entry.name === parentName),
  })
  const { apply, job, pending, error } = useFolderPermissionChange(onClose)
  const loading = users.isPending || folder.isPending || (nested && parentFolder.isPending)
  const loadError = users.isLoadingError || folder.isLoadingError || (nested && parentFolder.isLoadingError)
  const ready = users.data !== undefined && folder.data?.access !== undefined &&
    (!nested || parentFolder.data?.access !== undefined)
  const current = accessMap(folder.data?.access)
  const inherited = accessMap(parentFolder.data?.access)
  const entries = [...(users.data ?? [])].sort((a, b) =>
    Number(b.role === 'admin') - Number(a.role === 'admin') ||
    Number(activeAccess(b.id)) - Number(activeAccess(a.id)) || a.username.localeCompare(b.username),
  )
  const changedUsers = entries.filter(user => user.role === 'user' && !!user.is_active && draft[user.id])
  const jobCheckFailed = pending && job.isError
  const canClose = !pending || jobCheckFailed

  function activeAccess(userId: number) {
    const level = current.get(userId)?.access ?? 'none'
    return level !== 'none'
  }

  function changeChoice(userId: number, choice: PermissionChoice) {
    setDraft(previous => {
      const edit = previous[userId]
      const original = edit?.original ?? current.get(userId)?.access ?? 'none'
      const updated = { ...previous }
      if (choice === original || (choice === 'inherit' && edit?.choice === 'inherit')) {
        delete updated[userId]
      } else {
        updated[userId] = { original, choice }
      }
      return updated
    })
  }

  function save() {
    if (!ready || !changedUsers.length || pending) return

    const changes: NonNullable<PermissionsDraft['changes']> = []
    const deletes: NonNullable<PermissionsDraft['deletes']> = []
    for (const { id } of changedUsers) {
      const access = draft[id]?.choice
      if (!access) continue

      const target = { path, user_id: id }
      if (access === 'inherit' || (access === 'none' && !nested)) {
        deletes.push(target)
      } else {
        const override = access === 'ro' && inherited.get(id)?.access === 'rw'
        changes.push({ ...target, access, ...(override && { override: true }) })
      }
    }

    apply.mutate({ draft: { changes, deletes }, recursive })
  }

  return (
    <Dialog open onOpenChange={open => { if (!open && canClose) onClose() }}>
      <DialogContent
        className="flex max-h-[calc(100dvh-2rem)] flex-col gap-0 overflow-hidden p-0 sm:max-w-[480px] data-closed:animate-none"
        showCloseButton={canClose}
        onCloseAutoFocus={event => {
          event.preventDefault()
          onRestoreFocus()
        }}
      >
        <DialogHeader className="shrink-0 gap-1.5 border-b p-4 pe-12">
          <DialogTitle className="flex min-w-0 items-center gap-2 text-base">
            <Folder className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="truncate">Разрешения · {name}</span>
          </DialogTitle>
          <DialogDescription className="truncate font-mono text-xs" title={`storage/${path}`}>storage/{path}</DialogDescription>
        </DialogHeader>

        <div className="min-h-0 overflow-y-auto overscroll-contain p-2" aria-busy={loading}>
          {loading && !ready && <PermissionRowsSkeleton />}
          {loadError && (
            <div className="space-y-2 p-2">
              <p role="alert" className="text-destructive">Не удалось загрузить список пользователей или права.</p>
              <Button type="button" variant="outline" size="sm" onClick={() => {
                if (users.isError) void users.refetch()
                if (folder.isError) void folder.refetch()
                if (nested && parentFolder.isError) void parentFolder.refetch()
              }}>Повторить</Button>
            </div>
          )}
          {!ready && !loading && !loadError && (
            <p role="alert" className="p-2 text-destructive">Папка или её разрешения недоступны.</p>
          )}
          {ready && (
            <ul aria-label="Права пользователей">
              {entries.map(user => {
                const existing = current.get(user.id)
                const edit = draft[user.id]
                const restoring = edit?.choice === 'inherit'
                const choice = restoring
                  ? inherited.get(user.id)?.access ?? 'none'
                  : edit?.choice ?? existing?.access ?? 'none'

                return (
                  <FolderPermissionRow
                    key={user.id}
                    user={user}
                    choice={choice === 'inherit' ? 'none' : choice}
                    changed={edit !== undefined}
                    restoring={restoring}
                    canInherit={nested && existing?.direct_access != null}
                    saving={pending}
                    onChange={choice => changeChoice(user.id, choice)}
                  />
                )
              })}
            </ul>
          )}
        </div>

        <DialogFooter className="mx-0 mb-0 shrink-0 flex-col gap-2.5 px-4 py-3 sm:flex-col">
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          {jobCheckFailed && (
            <div className="flex flex-wrap items-center gap-2">
              <p role="alert" className="text-sm text-destructive">Не удалось проверить результат сохранения.</p>
              <Button type="button" variant="outline" size="sm" disabled={job.isFetching} onClick={() => { void job.refetch() }}>
                Повторить проверку
              </Button>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
            <div className="flex items-center gap-2">
              <Checkbox
                id={recursiveId}
                checked={recursive}
                disabled={!ready || pending}
                onCheckedChange={value => setRecursive(value === true)}
              />
              <label htmlFor={recursiveId} className="text-xs">Применить к вложенным папкам</label>
            </div>
            <div className="ms-auto flex gap-2">
              <Button type="button" size="sm" variant="outline" onClick={onClose} disabled={!canClose}>Отмена</Button>
              <Button type="button" size="sm" onClick={save} disabled={!ready || !changedUsers.length || pending} aria-busy={pending}>
                {pending && <LoaderCircle className="animate-spin motion-reduce:animate-none" aria-hidden="true" />}
                {pending ? 'Сохраняем…' : `Сохранить${changedUsers.length ? ` (${changedUsers.length})` : ''}`}
              </Button>
            </div>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
