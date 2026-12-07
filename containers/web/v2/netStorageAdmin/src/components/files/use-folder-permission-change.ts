import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent } from 'react'
import { toast } from 'sonner'
import { ApiError } from '@/api/client'
import { netStorageMutations, netStorageQueries } from '@/api/query'

const permissionErrors = new Map([
  ['Grants require an active regular user', 'Права можно выдать только активному обычному пользователю.'],
  ['A user no longer accepts new grants', 'Один из пользователей больше не может получать права.'],
  ['Grant target not found', 'Папка не найдена.'],
  ['User not found', 'Пользователь не найден.'],
])

function formatApplyError(error: Error, recursive: boolean) {
  if (error instanceof ApiError && error.status === 404 && error.message === 'Not Found' && recursive) {
    return 'Сервер пока не поддерживает применение к вложенным папкам.'
  }
  return permissionErrors.get(error.message) ?? 'Не удалось сохранить разрешения.'
}

export function useFolderPermissionChange(onSaved: () => void) {
  const client = useQueryClient()
  const apply = useMutation({
    ...netStorageMutations.applyPermissions(client),
    onError: (error, { recursive }) => { toast.error(formatApplyError(error, recursive)) },
  })
  const jobId = apply.data?.job_id
  const job = useQuery({
    ...netStorageQueries.job(jobId ?? 0),
    enabled: jobId !== undefined,
    refetchIntervalInBackground: true,
  })
  const jobStatus = job.data?.status
  const pending = apply.isPending || (jobId !== undefined && jobStatus !== 'done' && jobStatus !== 'failed')
  const jobError = job.data?.error
  const finish = useEffectEvent(onSaved)

  useEffect(() => {
    if (jobStatus === 'done') {
      toast.success('Разрешения сохранены')
      finish()
    } else if (jobStatus === 'failed') {
      toast.error(permissionErrors.get(jobError ?? '') ?? 'Не удалось применить разрешения.')
    }
  }, [jobId, jobStatus, jobError])

  const applyError = apply.error && formatApplyError(apply.error, apply.variables?.recursive ?? false)
  const error = applyError ?? (jobStatus === 'failed'
    ? permissionErrors.get(jobError ?? '') ?? 'Не удалось применить разрешения.'
    : null)

  return { apply, job, pending, error }
}
