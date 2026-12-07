import { Activity, FolderOpen, UsersRound } from 'lucide-react'
import { usersPath } from '@/app/user-paths'
import { FilesPage } from '@/pages/files-page'
import { StatusPage } from '@/pages/status-page'
import { UsersPage } from '@/pages/users-page'

export const adminRoutes = [
  { path: usersPath, label: 'Пользователи', Icon: UsersRound, Page: UsersPage },
  { path: '/files', label: 'Файлы', Icon: FolderOpen, Page: FilesPage },
  { path: '/status', label: 'Состояние', Icon: Activity, Page: StatusPage },
] as const

export const defaultAdminPath = adminRoutes[0].path
