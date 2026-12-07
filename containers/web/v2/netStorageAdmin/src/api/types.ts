export type AdminIdentity = { id: number; username: string; csrf: string }
export type CertificateStatus = 'active' | 'revoked' | 'expired' | 'suspended'

export type UserFilters = {
  search?: string
  q?: string
  page?: number
  active?: boolean
  certificate?: CertificateStatus | 'none'
}

export type NewUser = { username: string; password: string }
export const userLoginPattern = '[a-z][a-z0-9_\\-]{0,30}'
export type UserPatch = { username?: string | null; password?: string | null; is_active?: boolean | null }
export type CreatedUser = { id: number; username: string; uid: number }
export type UpdatedUser = { id: number; username: string; is_active: boolean; job_id: number | null }
export type Deleted = { deleted: true }

export type User = CreatedUser & {
  role: 'admin' | 'user'
  is_active: 0 | 1
  created_at: number
  updated_at: number
  certificate_id: number | null
  certificate_status: CertificateStatus | null
  certificate_expires_at: number | null
}

export type UsersPage = { items: User[]; page: number; has_more: boolean }

export type Certificate = {
  id: number
  serial: string
  fingerprint_sha256: string
  status: CertificateStatus
  issued_at: number
  expires_at: number
  revoked_at: number | null
}

export type CertificateArchive = { blob: Blob; filename: string; pkcs12Password: string | null }
export type Revoked = { revoked: true }

export type AccessLevel = 'ro' | 'rw'
export type FolderAccessLevel = AccessLevel | 'none'
export type FolderAccess = {
  user_id: number
  username: string
  access: FolderAccessLevel
  direct_access: FolderAccessLevel | null
  overrides_parent?: boolean
}

export type FileEntry = {
  name: string
  type: 'folder' | 'file'
  size: number
  mtime: number
  has_children: boolean
  access?: FolderAccess[]
}

export type Ace = { sid: string; username: string; type: number; flags: number; mask: string }
export type Permissions = { owner: string; aces: Ace[] }
export type GrantTarget = { user_id: number; path: string }
export type GrantChange = GrantTarget & { access: FolderAccessLevel; override?: boolean }
export type Grant = GrantChange & {
  id: number
  scope: FileEntry['type']
  parent_traverse: 0 | 1
  propagated_count: number
  created_at: number
  access: AccessLevel
}
export type Grants = { items: Grant[]; drift: string[] }
export type PermissionsDraft = { changes?: GrantChange[]; deletes?: GrantTarget[] }
export type CreateDirectory = { parent: string; name: string }
export type RenameEntry = { path: string; name: string }
export type FilePath = { path: string }

export type QueuedJob = { job_id: number }
export type JobParams = { wait?: number; progress?: number }
export type Job = {
  id: number
  type: 'apply' | 'reconcile' | 'rename'
  status: 'queued' | 'running' | 'done' | 'failed'
  progress: number
  error: string | null
  created_at: number
  finished_at: number | null
}

export type DiskUsage = { total: number; used: number; free: number; percent: number }
export type ServiceStatus = { status: 'ok' | 'unavailable'; uptime: number }
export type SmbSession = {
  username?: string
  remote_machine?: string
  hostname?: string
  session_dialect?: string
  [key: string]: unknown
}
export type SystemStatus = {
  services: Record<'api' | 'samba' | 'stunnel' | 'web', ServiceStatus>
  cpu_percent?: number | null
  disks: { system: DiskUsage; storage: DiskUsage | null }
  sessions: SmbSession[]
  pki: { ca: number; server: number }
  expiring: { username: string; serial: string; expires_at: number }[]
  jobs: Job[]
}

export type AuditFilters = { action?: string; username?: string; before?: number; limit?: number }
export type AuditEntry = {
  id: number
  actor: string
  action: string
  target: string
  details: Record<string, unknown>
  details_json: string
  ip: string
  created_at: number
}
