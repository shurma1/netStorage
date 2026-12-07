import { ApiError } from '@/api/client'

export function userFormError(error: Error, fallback: string) {
  if (error instanceof ApiError) {
    if (error.status === 403 && ['The administrator cannot be edited', 'The administrator cannot be deleted'].includes(error.message)) {
      return 'Учётная запись администратора защищена'
    }
    if (error.status === 404) return 'Пользователь не найден'
    if (error.status === 409) return 'Этот логин уже используется'
    if (error.status === 422 && error.message === 'Reserved username') return 'Этот логин зарезервирован'
  }
  return fallback
}
