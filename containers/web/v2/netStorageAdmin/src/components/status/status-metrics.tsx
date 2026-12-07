import type { DiskUsage, SystemStatus } from '@/api/types'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { formatSize } from '@/lib/format-size'

const gridClassName = 'grid items-stretch gap-4 md:grid-cols-2 xl:grid-cols-3'
const cardClassName = 'min-w-0 space-y-3 rounded-xl border bg-card p-5 text-card-foreground'
const percentFormat = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 1 })

function formatPercent(value: number) {
  return percentFormat.format(value / 100)
}

type UsageCardProps = {
  label: string
  value: number | null
  description?: string
  unavailableMessage?: string
}

function UsageCard({ label, value, description, unavailableMessage = 'Данные недоступны' }: UsageCardProps) {
  return (
    <section className={cardClassName} aria-label={label}>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-base font-medium">{label}</h2>
        {value !== null && <span className="shrink-0 text-xl font-semibold tabular-nums">{formatPercent(value)}</span>}
      </div>
      <Progress aria-label={label} aria-hidden={value === null} value={value} getValueLabel={formatPercent} className="h-2" />
      {value === null && <p className="text-sm text-muted-foreground">{unavailableMessage}</p>}
      {description && <p className="text-sm text-muted-foreground">{description}</p>}
    </section>
  )
}

function DiskUsageCard({ label, usage }: { label: string; usage: DiskUsage | null }) {
  return (
    <UsageCard
      label={label}
      value={usage?.percent ?? null}
      description={usage ? `Занято ${formatSize(usage.used)} · Свободно ${formatSize(usage.free)}` : undefined}
    />
  )
}

export function StatusMetrics({ status }: { status: SystemStatus }) {
  return (
    <div className={gridClassName}>
      <UsageCard
        label="Загрузка ЦП"
        value={status.cpu_percent ?? null}
        unavailableMessage={status.cpu_percent === undefined ? 'Данные ЦП появятся после обновления API сервера' : undefined}
      />
      <DiskUsageCard label="Хранилище" usage={status.disks.storage} />
      <DiskUsageCard label="Системный диск" usage={status.disks.system} />
    </div>
  )
}

export function StatusMetricsSkeleton() {
  return (
    <div className={gridClassName} role="status" aria-label="Загрузка состояния сервера">
      {[0, 1, 2].map(index => (
        <div className={cardClassName} key={index} aria-hidden="true">
          <Skeleton className="h-6 w-32 motion-reduce:animate-none" />
          <Skeleton className="h-2 rounded-full motion-reduce:animate-none" />
          <Skeleton className="h-5 w-3/4 motion-reduce:animate-none" />
        </div>
      ))}
    </div>
  )
}
