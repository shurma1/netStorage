import { useState } from 'react'
import type { FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import { netStorageMutations, netStorageQueries } from '@/api/query'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'

export function SettingsPage() {
  const client = useQueryClient()
  const network = useQuery(netStorageQueries.networkSettings())
  const save = useMutation(netStorageMutations.updateSmbAllowlist(client))
  const [draft, setDraft] = useState<string | null>(null)
  const saved = network.data?.allowed_ips.join(', ') ?? ''
  const value = draft ?? saved

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const addresses = value.trim() ? value.split(',').map(address => address.trim()) : []
    save.mutate(addresses, { onSuccess: () => setDraft(null) })
  }

  return (
    <section className="mx-auto w-full max-w-4xl px-4 py-6 sm:px-6 lg:px-8" aria-labelledby="settings-heading">
      <h1 id="settings-heading" className="mb-4 text-2xl font-semibold tracking-tight">Настройки</h1>
      {network.isPending && <Skeleton className="h-52 rounded-xl" />}
      {network.isError && (
        <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
          <p role="alert">Не удалось загрузить сетевые настройки.</p>
          <Button type="button" size="sm" variant="outline" onClick={() => { void network.refetch() }}>Повторить</Button>
        </div>
      )}
      {network.data && (
        <div className="space-y-6 rounded-xl border bg-card p-5 text-sm text-card-foreground">
          <dl className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <dt className="text-muted-foreground">Ваш IP-адрес</dt>
              <dd className="break-all font-mono">{network.data.client_ip || 'Недоступен'}</dd>
            </div>
            <div className="space-y-1">
              <dt className="text-muted-foreground">IP-адрес админки</dt>
              <dd className="break-all font-mono">{network.data.admin_ip}</dd>
            </div>
          </dl>

          <form onSubmit={apply} className="space-y-3">
            <label htmlFor="smb-allowed-ips" className="block font-medium">IP-адреса с доступом к порту 445</label>
            <Input
              id="smb-allowed-ips"
              value={value}
              autoComplete="off"
              spellCheck={false}
              placeholder="192.0.2.10, 192.0.2.20"
              aria-describedby="smb-allowed-ips-help"
              aria-invalid={save.error instanceof ApiError && save.error.status === 422}
              disabled={save.isPending}
              onChange={event => {
                setDraft(event.currentTarget.value)
                save.reset()
              }}
            />
            <p id="smb-allowed-ips-help" className="text-muted-foreground">
              Введите адреса через запятую. Пустой список закрывает внешний доступ к Samba.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" disabled={save.isPending || value === saved}>
                {save.isPending ? 'Применяем…' : 'Применить'}
              </Button>
              {save.isSuccess && <p role="status">Настройки применены.</p>}
              {save.isError && (
                <p role="alert" className="text-destructive">
                  {save.error instanceof ApiError && save.error.status === 422
                    ? 'Введите до 256 отдельных IP-адресов через запятую.'
                    : 'Не удалось применить настройки доступа.'}
                </p>
              )}
            </div>
          </form>
        </div>
      )}
    </section>
  )
}
