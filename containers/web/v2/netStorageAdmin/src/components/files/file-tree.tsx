import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, Folder, FolderOpen, LoaderCircle } from 'lucide-react'
import { useId, useState } from 'react'
import { netStorageQueries } from '@/api/query'
import type { FileEntry, FolderAccess } from '@/api/types'
import { FileTreeFile } from '@/components/files/file-tree-file'
import { FileTreeMenu, type FolderTarget } from '@/components/files/file-tree-menu'
import { FolderAccessGroups } from '@/components/files/folder-access-groups'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

type FolderExpansion = {
  requestedPaths: ReadonlySet<string>
  toggleFolder: (path: string) => void
  adminId: number | undefined
  openPermissions: (target: FolderTarget) => void
}

function closeBranch(paths: ReadonlySet<string>, path: string) {
  const prefix = path ? `${path}/` : ''
  return new Set([...paths].filter(item => item !== path && !item.startsWith(prefix)))
}

function FileTreeFolderContent({ path, entries, expansion }: { path: string; entries: FileEntry[]; expansion: FolderExpansion }) {
  if (!entries.length) {
    return <p className="px-2 py-2 text-sm text-muted-foreground">Папка пуста</p>
  }

  return (
    <ul>
      {entries.map(entry => {
        const childPath = path ? `${path}/${entry.name}` : entry.name
        if (entry.type === 'file') return <FileTreeFile key={entry.name} path={childPath} name={entry.name} size={entry.size} />
        return <FileTreeFolder key={entry.name} name={entry.name} path={childPath} access={entry.access} expansion={expansion} />
      })}
    </ul>
  )
}

type FileTreeFolderProps = { name: string; path: string; access?: FolderAccess[]; expansion: FolderExpansion }

function FileTreeFolder({ name, path, access, expansion }: FileTreeFolderProps) {
  const requested = expansion.requestedPaths.has(path)
  const contentId = useId()
  const { adminId, openPermissions } = expansion
  const hasAccessGroups = path !== '' && access !== undefined && adminId !== undefined
  const children = useQuery({ ...netStorageQueries.tree(path), enabled: requested })
  const entries = requested ? children.data : undefined
  const open = entries !== undefined
  const loading = requested && children.isPending
  const Chevron = open ? ChevronDown : ChevronRight
  const Icon = open ? FolderOpen : Folder

  return (
    <li>
      <div data-directory-path={path} className={cn('relative rounded-md hover:bg-muted/70', hasAccessGroups && 'min-w-60')}>
        <button
          type="button"
          className={cn(
            'flex min-h-9 w-full min-w-36 cursor-pointer items-center gap-2 rounded-md px-2 text-start text-sm font-medium focus-visible:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring',
            hasAccessGroups && 'pe-[178px]',
          )}
          aria-label={name}
          aria-expanded={open}
          aria-controls={contentId}
          aria-busy={loading}
          onClick={() => expansion.toggleFolder(path)}
        >
          <Chevron className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="truncate" title={name}>{name}</span>
          {loading && <LoaderCircle className="size-4 shrink-0 animate-spin text-muted-foreground motion-reduce:animate-none" aria-hidden="true" />}
        </button>
        {hasAccessGroups && (
          <FolderAccessGroups
            access={access}
            adminId={adminId}
            onOpen={event => openPermissions({ path, element: event.currentTarget })}
          />
        )}
      </div>
      {loading && <span role="status" className="sr-only">Загрузка папки {name}</span>}
      <div id={contentId} hidden={!open} className="ms-4 border-s ps-2 sm:ms-5 sm:ps-3">
        {open && <FileTreeFolderContent path={path} entries={entries} expansion={expansion} />}
      </div>
      {requested && children.isLoadingError && (
        <div className="ms-4 flex flex-wrap items-center gap-2 px-2 py-3 text-sm text-muted-foreground">
          <p role="alert">
            {children.error.name === 'TimeoutError' ? 'Сервер не ответил вовремя' : 'Не удалось загрузить содержимое папки'}
          </p>
          <Button type="button" size="sm" variant="outline" onClick={() => { void children.refetch() }}>Повторить</Button>
        </div>
      )}
    </li>
  )
}

export function FileTree() {
  const [requestedPaths, setRequestedPaths] = useState(() => new Set(['']))
  const identity = useQuery(netStorageQueries.identity())

  function toggleFolder(path: string) {
    setRequestedPaths(current => {
      if (!current.has(path)) return new Set([...current, path])
      return closeBranch(current, path)
    })
  }

  return (
    <FileTreeMenu
      onFolderCreated={path => setRequestedPaths(current => new Set([...current, path]))}
      onFolderDeleted={path => setRequestedPaths(current => closeBranch(current, path))}
    >
      {openPermissions => (
        <ul aria-label="Дерево файлов">
          <FileTreeFolder name="storage" path="" expansion={{ requestedPaths, toggleFolder, adminId: identity.data?.id, openPermissions }} />
        </ul>
      )}
    </FileTreeMenu>
  )
}
