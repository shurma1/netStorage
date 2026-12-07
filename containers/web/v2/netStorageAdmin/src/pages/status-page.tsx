import { useQuery } from '@tanstack/react-query'
import { netStorageQueries } from '@/api/query'
import { StatusMetrics, StatusMetricsSkeleton } from '@/components/status/status-metrics'
import { Button } from '@/components/ui/button'

export function StatusPage() {
  const status = useQuery({ ...netStorageQueries.systemStatus(), refetchInterval: 5_000 })

  return (
    <section className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8" aria-labelledby="status-heading">
      <h1 id="status-heading" className="mb-4 text-2xl font-semibold tracking-tight">Состояние</h1>
      {status.isPending && <StatusMetricsSkeleton />}
      {status.data && <StatusMetrics status={status.data} />}
      {status.isError && (
        <div className="mt-4 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
          <p role="alert">{status.error.name === 'TimeoutError' ? 'Сервер не ответил вовремя' : 'Не удалось обновить состояние сервера'}</p>
          <Button type="button" size="sm" variant="outline" disabled={status.isFetching} onClick={() => { void status.refetch() }}>
            Повторить
          </Button>
        </div>
      )}
    </section>
  )
}
