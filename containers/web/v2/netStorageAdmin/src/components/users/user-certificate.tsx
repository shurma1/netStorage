import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useState } from 'react'
import { ApiError } from '@/api/client'
import { CertificateIssueAfterRevocationError, netStorageMutations } from '@/api/query'
import type { CertificateArchive, User } from '@/api/types'
import { Button } from '@/components/ui/button'
import { CertificateReissueDialog } from '@/components/users/certificate-reissue-dialog'
import { certificateStatusLabel } from '@/components/users/user-labels'

const certificateDate = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'long' })

function saveArchive({ blob, filename }: CertificateArchive) {
  const url = URL.createObjectURL(blob)
  const download = document.createElement('a')
  download.href = url
  download.download = filename
  download.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1500)
}

function errorMessage(error: Error, reissuing: boolean, admin: boolean) {
  if (error instanceof CertificateIssueAfterRevocationError) return 'Прежний сертификат отозван. Повторите выпуск нового сертификата.'
  if (error instanceof ApiError) {
    if (error.message === 'Enable the user before issuing a certificate') return 'Включите учётную запись, чтобы выпустить сертификат.'
    if (error.status === 409) return 'Состояние сертификата изменилось. Проверьте текущий статус и повторите действие.'
    if (admin && reissuing && error.status === 404 && error.message === 'Not Found') {
      return 'На этой версии сервера сертификат администратора перевыпускается командой issue-admin.'
    }
  }
  return reissuing ? 'Не удалось перевыпустить сертификат.' : 'Не удалось выпустить сертификат.'
}

export function UserCertificate({ user }: { user: User }) {
  const queryClient = useQueryClient()
  const issue = useMutation(netStorageMutations.issueCertificate(queryClient))
  const reissue = useMutation(netStorageMutations.reissueCertificate(queryClient))
  const [archive, setArchive] = useState<CertificateArchive | null>(null)
  const certificateId = user.certificate_id
  const hasCurrent = certificateId !== null && (user.certificate_status === 'active' || user.certificate_status === 'suspended')
  const admin = user.role === 'admin'
  const active = user.is_active === 1
  const pending = issue.isPending || reissue.isPending
  const error = reissue.error ?? issue.error

  function handleIssue() {
    if (!active || pending) return

    issue.reset()
    reissue.reset()
    setArchive(null)

    function handleArchive(value: CertificateArchive) {
      setArchive(value)
      saveArchive(value)
    }

    if (hasCurrent) {
      reissue.mutate({ userId: user.id, certificateId, role: user.role }, { onSuccess: handleArchive })
    } else {
      issue.mutate(user.id, { onSuccess: handleArchive })
    }
  }

  return (
    <section className="space-y-4 rounded-xl border bg-card p-5 text-sm text-card-foreground" aria-labelledby="user-certificate-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 id="user-certificate-heading" className="text-base font-semibold">Сертификат</h2>
          <p className="text-muted-foreground">
            {certificateStatusLabel(user.certificate_status)}
            {user.certificate_expires_at !== null && ` · До ${certificateDate.format(user.certificate_expires_at * 1000)}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {archive && (
            <Button type="button" variant="outline" onClick={() => saveArchive(archive)}>
              <Download aria-hidden="true" />
              Скачать ZIP
            </Button>
          )}
          {active && !pending && hasCurrent ? (
            <CertificateReissueDialog admin={admin} key={certificateId} onConfirm={handleIssue} />
          ) : (
            <Button type="button" disabled={!active || pending} onClick={handleIssue}>
              {issue.isPending && 'Выпускаем…'}
              {reissue.isPending && 'Перевыпускаем…'}
              {!pending && (hasCurrent ? 'Перевыпустить и скачать' : 'Выпустить и скачать')}
            </Button>
          )}
        </div>
      </div>
      {!active && <p className="text-muted-foreground">Для выпуска сертификата включите учётную запись.</p>}
      {error && <p role="alert" className="text-destructive">{errorMessage(error, reissue.isError, admin)}</p>}
      {archive && <p role="status" className="text-muted-foreground">Сертификат выпущен. ZIP содержит закрытый ключ.</p>}
      {archive?.pkcs12Password && (
        <p className="text-muted-foreground">
          Пароль для <code>admin.p12</code>{' '}
          <code className="text-foreground select-all break-all">{archive.pkcs12Password}</code>
        </p>
      )}
    </section>
  )
}
