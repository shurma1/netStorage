import { lazy, Suspense } from 'react'
import { Skeleton } from '@/components/ui/skeleton'

const FileTree = lazy(async () => ({ default: (await import('@/components/files/file-tree')).FileTree }))

export function FilesPage() {
  return (
    <section className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8" aria-labelledby="files-heading">
      <h1 id="files-heading" className="mb-4 text-2xl font-semibold tracking-tight">Файлы</h1>
      <Suspense fallback={<Skeleton className="h-12 w-full rounded-xl motion-reduce:animate-none" aria-hidden="true" />}>
        <FileTree />
      </Suspense>
    </section>
  )
}
