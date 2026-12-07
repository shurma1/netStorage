import type { CertificateStatus, User } from '@/api/types'

export const roleLabels: Record<User['role'], string> = {
  admin: 'Администратор',
  user: 'Пользователь',
}

const certificateLabels: Record<CertificateStatus, string> = {
  active: 'Действует',
  revoked: 'Отозван',
  expired: 'Истёк',
  suspended: 'Приостановлен',
}

export function certificateStatusLabel(status: User['certificate_status']) {
  return status ? certificateLabels[status] : 'Нет сертификата'
}
