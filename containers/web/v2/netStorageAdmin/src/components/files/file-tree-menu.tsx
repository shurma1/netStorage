import { FolderPlus, Shield, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent, ReactNode } from 'react'
import { Toaster } from 'sonner'
import 'sonner/dist/styles.css'
import { CreateFolderDialog } from '@/components/files/create-folder-dialog'
import { DeleteFolderDialog } from '@/components/files/delete-folder-dialog'
import { FolderPermissionsDialog } from '@/components/files/folder-permissions-dialog'
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from '@/components/ui/context-menu'

export type FolderTarget = { path: string; element: HTMLElement | null }
type FolderDialog = { action: 'create' | 'delete' | 'permissions'; target: FolderTarget }
type FileTreeMenuProps = {
  children: (openPermissions: (target: FolderTarget) => void) => ReactNode
  onFolderCreated: (parent: string) => void
  onFolderDeleted: (path: string) => void
}

const rowSelector = '[data-directory-path]'

function openKeyboardMenu(event: KeyboardEvent) {
  if (event.key !== 'ContextMenu' && !(event.shiftKey && event.key === 'F10')) return
  if (!(event.target instanceof HTMLElement)) return
  const row = event.target.closest<HTMLElement>(rowSelector)
  if (!row) return

  event.preventDefault()
  const { left, bottom } = row.getBoundingClientRect()
  event.target.dispatchEvent(new MouseEvent('contextmenu', {
    bubbles: true,
    cancelable: true,
    clientX: left,
    clientY: bottom,
  }))
}

export function FileTreeMenu({ children, onFolderCreated, onFolderDeleted }: FileTreeMenuProps) {
  const treeRef = useRef<HTMLDivElement>(null)
  const contextTarget = useRef<FolderTarget | null>(null)
  const [menuTarget, setMenuTarget] = useState<FolderTarget | null>(null)
  const [dialog, setDialog] = useState<FolderDialog | null>(null)

  function selectTarget(target: EventTarget | null) {
    const element = target instanceof Element ? target : null
    const row = element?.closest<HTMLElement>(rowSelector)
    contextTarget.current = row ? {
      path: row.dataset.directoryPath ?? '',
      element: element?.closest('button') ?? row.querySelector('button'),
    } : null
    if (menuTarget) setMenuTarget(contextTarget.current)
  }

  function closeDialog() {
    setDialog(null)
  }

  function restoreFocus() {
    if (document.activeElement !== document.body || !dialog) return
    const { path, element } = dialog.target
    const row = treeRef.current?.querySelector(`[data-directory-path="${CSS.escape(path)}"]`)
    const target = element?.isConnected ? element : row?.querySelector('button') ?? treeRef.current
    target?.focus({ preventScroll: true })
  }

  return (
    <>
      <ContextMenu modal={false} open={menuTarget !== null} onOpenChange={open => setMenuTarget(open ? contextTarget.current : null)}>
        <ContextMenuTrigger
          asChild
          onContextMenu={event => selectTarget(event.target)}
          onKeyDown={openKeyboardMenu}
          onPointerDown={event => { if (event.pointerType !== 'mouse') selectTarget(event.target) }}
          onTouchEnd={event => { if (menuTarget) event.preventDefault() }}
        >
          <div ref={treeRef} tabIndex={-1} className="overflow-x-auto rounded-xl border bg-card p-2 text-card-foreground">
            {children(target => setDialog({ action: 'permissions', target }))}
          </div>
        </ContextMenuTrigger>
        <ContextMenuContent
          className="data-closed:animate-none"
          onCloseAutoFocus={event => { if (dialog) event.preventDefault() }}
        >
          {menuTarget && (
            <>
              <ContextMenuItem onSelect={() => setDialog({ action: 'create', target: menuTarget })}>
                <FolderPlus aria-hidden="true" /> Создать папку
              </ContextMenuItem>
              {menuTarget.path && (
                <>
                  <ContextMenuItem variant="destructive" onSelect={() => setDialog({ action: 'delete', target: menuTarget })}>
                    <Trash2 aria-hidden="true" /> Удалить папку
                  </ContextMenuItem>
                  <ContextMenuSeparator />
                  <ContextMenuItem onSelect={() => setDialog({ action: 'permissions', target: menuTarget })}>
                    <Shield aria-hidden="true" /> Разрешения
                  </ContextMenuItem>
                </>
              )}
            </>
          )}
        </ContextMenuContent>
      </ContextMenu>
      {dialog?.action === 'create' && (
        <CreateFolderDialog
          parent={dialog.target.path}
          onClose={closeDialog}
          onCreated={() => {
            onFolderCreated(dialog.target.path)
            closeDialog()
          }}
          onRestoreFocus={restoreFocus}
        />
      )}
      {dialog?.action === 'delete' && (
        <DeleteFolderDialog
          path={dialog.target.path}
          onClose={closeDialog}
          onDeleted={() => {
            onFolderDeleted(dialog.target.path)
            closeDialog()
          }}
          onRestoreFocus={restoreFocus}
        />
      )}
      {dialog?.action === 'permissions' && (
        <FolderPermissionsDialog
          path={dialog.target.path}
          onClose={closeDialog}
          onRestoreFocus={restoreFocus}
        />
      )}
      <Toaster
        position="bottom-right"
        style={{
          '--normal-bg': 'var(--popover)',
          '--normal-text': 'var(--popover-foreground)',
          '--normal-border': 'var(--border)',
        } as CSSProperties}
      />
    </>
  )
}
