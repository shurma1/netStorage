import { Activity, FolderOpen, Settings, UsersRound } from 'lucide-react'
import { usersPath } from '@/app/user-paths'
import { FilesPage } from '@/pages/files-page'
import { SettingsPage } from '@/pages/settings-page'
import { StatusPage } from '@/pages/status-page'
import { UsersPage } from '@/pages/users-page'

export const adminRoutes = [
  { path: usersPath, label: 'Пользователи', Icon: UsersRound, Page: UsersPage },
  { path: '/files', label: 'Файлы', Icon: FolderOpen, Page: FilesPage },
  { path: '/status', label: 'Состояние', Icon: Activity, Page: StatusPage },
  { path: '/settings', label: 'Настройки', Icon: Settings, Page: SettingsPage },
] as const

export const defaultAdminPath = adminRoutes[0].path
