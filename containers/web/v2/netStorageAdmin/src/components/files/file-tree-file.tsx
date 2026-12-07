import { File } from 'lucide-react'
import { useState } from 'react'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { formatSize } from '@/lib/format-size'

export function FileTreeFile({ path, name, size }: { path: string; name: string; size: number }) {
  const [open, setOpen] = useState(false)
  const displaySize = formatSize(size)

  return (
    <li>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger asChild>
          <button
            type="button"
            className="flex min-h-9 w-full min-w-36 cursor-pointer items-center gap-2 rounded-md ps-8 pe-2 text-start text-sm hover:bg-muted/70 focus-visible:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
            onContextMenu={event => {
              event.preventDefault()
              setOpen(true)
            }}
          >
            <File className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="truncate" title={name}>{name}</span>
            <span className="ms-auto shrink-0 text-xs tabular-nums text-muted-foreground">{displaySize}</span>
          </button>
        </DialogTrigger>
        <DialogContent className="gap-5 p-6">
          <DialogHeader className="pr-6">
            <DialogTitle className="break-all text-lg">{name}</DialogTitle>
            <DialogDescription className="break-all">storage/{path}</DialogDescription>
          </DialogHeader>
          <dl className="flex items-center justify-between gap-3">
            <dt className="text-muted-foreground">Размер</dt>
            <dd className="tabular-nums">{displaySize}</dd>
          </dl>
        </DialogContent>
      </Dialog>
    </li>
  )
}
