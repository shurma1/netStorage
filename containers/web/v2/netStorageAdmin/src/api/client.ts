import type {
  AdminIdentity, AuditEntry, AuditFilters, Certificate, CertificateArchive, CreateDirectory, CreatedUser,
  Deleted, FileEntry, FilePath, Grants, Job, JobParams, NewUser, Permissions, PermissionsDraft, QueuedJob,
  RenameEntry, Revoked, SystemStatus, UpdatedUser, User, UserFilters, UserPatch, UsersPage,
} from './types.ts'

type Method = 'POST' | 'PATCH' | 'DELETE'
type QueryParams = Record<string, string | number | boolean | undefined>
type RequestOptions = { params?: QueryParams; signal?: AbortSignal; method?: Method; body?: unknown; csrf?: string }

export class ApiError extends Error {
  readonly status: number
  readonly fields: string[]

  constructor(message: string, status: number, fields: string[] = []) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.fields = fields
  }
}

async function request(path: string, { params, signal, method, body, csrf }: RequestOptions = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined) query.set(key, String(value))
  }
  const search = query.toString()
  const headers = new Headers()
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (csrf) headers.set('X-CSRF-Token', csrf)

  const response = await fetch(`/api/v1${path}${search ? `?${search}` : ''}`, {
    method,
    headers,
    signal,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'same-origin',
    cache: 'no-store',
  })
  if (!response.ok) {
    const data: { detail?: unknown; fields?: unknown } | null = await response.json().catch(() => null)
    const message = typeof data?.detail === 'string' ? data.detail : `NetStorage API: HTTP ${response.status}`
    const fields = Array.isArray(data?.fields) ? data.fields.filter(field => typeof field === 'string') : []
    throw new ApiError(message, response.status, fields)
  }
  return response
}

function readJson<T>(response: Response): Promise<T> {
  if (!response.headers.get('Content-Type')?.includes('application/json')) {
    throw new ApiError('NetStorage API returned a response other than JSON', response.status)
  }
  return response.json()
}

function get<T>(path: string, signal?: AbortSignal, params?: QueryParams) {
  return request(path, { params, signal }).then(readJson<T>)
}

function withReadTimeout(signal?: AbortSignal, timeout = 12_000) {
  const deadline = AbortSignal.timeout(timeout)
  return signal ? AbortSignal.any([signal, deadline]) : deadline
}

let token: string | undefined
let tokenRequest: Promise<string> | undefined

async function getIdentity(signal?: AbortSignal) {
  const identity = await get<AdminIdentity>('/auth/me', signal)
  token = identity.csrf
  return identity
}

async function getCsrf(staleToken?: string) {
  if (tokenRequest) return tokenRequest
  if (token && token !== staleToken) return token
  tokenRequest = getIdentity().then(identity => identity.csrf).finally(() => { tokenRequest = undefined })
  return tokenRequest
}

async function write(path: string, method: Method, body?: unknown) {
  const csrf = await getCsrf()
  try {
    return await request(path, { method, body, csrf })
  } catch (error) {
    // The server rejects a stale CSRF token before applying the mutation.
    if (!(error instanceof ApiError && error.status === 403 && error.message === 'Invalid CSRF token')) throw error
    return request(path, { method, body, csrf: await getCsrf(csrf) })
  }
}

function writeJson<T>(path: string, method: Method, body?: unknown) {
  return write(path, method, body).then(readJson<T>)
}

async function certificateArchive(path: string, userId: number): Promise<CertificateArchive> {
  const response = await write(path, 'POST')
  if (!response.headers.get('Content-Type')?.includes('application/zip')) {
    throw new ApiError('NetStorage API returned a response other than ZIP', response.status)
  }
  return {
    blob: await response.blob(),
    filename: response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] ?? `netstorage-${userId}.zip`,
    pkcs12Password: response.headers.get('X-PKCS12-Password'),
  }
}

export const netStorageApi = {
  getIdentity,
  listUsers: (params: UserFilters = {}, signal?: AbortSignal) => get<UsersPage>('/users', withReadTimeout(signal), params),
  getUserByUsername: (username: string, signal?: AbortSignal) =>
    get<User>(`/users/by-username/${encodeURIComponent(username)}`, withReadTimeout(signal)),
  createUser: (body: NewUser) => writeJson<CreatedUser>('/users', 'POST', body),
  updateUser: (id: number, body: UserPatch) => writeJson<UpdatedUser>(`/users/${id}`, 'PATCH', body),
  deleteUser: (id: number) => writeJson<Deleted>(`/users/${id}`, 'DELETE'),
  listCertificates: (userId: number, signal?: AbortSignal) =>
    get<Certificate[]>(`/users/${userId}/certificates`, signal),
  issueCertificate: (userId: number) => certificateArchive(`/users/${userId}/certificates/issue`, userId),
  reissueCertificate: (userId: number, certificateId: number) =>
    certificateArchive(`/users/${userId}/certificates/${certificateId}/reissue`, userId),
  revokeCertificate: (id: number) => writeJson<Revoked>(`/certificates/${id}/revoke`, 'POST'),
  getTree: (path = '', signal?: AbortSignal) => get<FileEntry[]>('/fs/tree', withReadTimeout(signal), { path, include_access: true }),
  getPermissions: (path = '', signal?: AbortSignal) => get<Permissions>('/fs/permissions', withReadTimeout(signal), { path }),
  getGrants: (userId: number, signal?: AbortSignal) => get<Grants>('/fs/grants', withReadTimeout(signal), { user: userId }),
  applyPermissions: (body: PermissionsDraft) => writeJson<QueuedJob>('/fs/permissions/apply', 'POST', body),
  applyPermissionsRecursively: (body: PermissionsDraft) => writeJson<QueuedJob>('/fs/permissions/apply-recursive', 'POST', body),
  reconcilePermissions: () => writeJson<QueuedJob>('/fs/reconcile', 'POST'),
  createDirectory: (body: CreateDirectory) => writeJson<FilePath>('/fs/mkdir', 'POST', body),
  renameEntry: (body: RenameEntry) => writeJson<FilePath & QueuedJob>('/fs/rename', 'POST', body),
  deleteEntry: (body: FilePath) => writeJson<Deleted & QueuedJob>('/fs/delete', 'POST', body),
  getJob: (id: number, params: JobParams = {}, signal?: AbortSignal) =>
    get<Job>(`/jobs/${id}`, withReadTimeout(signal, params.wait ? 27_000 : undefined), params),
  getSystemStatus: (signal?: AbortSignal) => get<SystemStatus>('/system/status', withReadTimeout(signal)),
  listAudit: (params: AuditFilters = {}, signal?: AbortSignal) => get<AuditEntry[]>('/audit', signal, params),
}
