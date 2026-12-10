import type { User } from '@/api/types'

export const roleLabels: Record<User['role'], string> = {
  admin: 'Администратор',
  user: 'Пользователь',
}
