import { mutationOptions, queryOptions } from '@tanstack/react-query'
import type { QueryClient, QueryKey } from '@tanstack/react-query'
import { ApiError, netStorageApi } from './client.ts'
import { userLoginPattern } from './types.ts'
import type { AuditFilters, Job, JobParams, PermissionsDraft, User, UserFilters, UserPatch } from './types.ts'

export const netStorageKeys = {
  identity: ['netstorage', 'identity'],
  users: ['netstorage', 'users'],
  certificates: ['netstorage', 'certificates'],
  files: ['netstorage', 'files'],
  jobs: ['netstorage', 'jobs'],
  system: ['netstorage', 'system'],
  audit: ['netstorage', 'audit'],
} as const

const { identity, users, certificates, files, jobs, system, audit } = netStorageKeys
const trees = [...files, 'tree'] as const
const accountChanges = [users, files, system, audit]
const certificateChanges = [users, certificates, system, audit]
const filesystemChanges = [files, system, audit]
const queuedChanges = [system, audit]
const userLoginRegex = new RegExp(`^${userLoginPattern}$`)

async function invalidate(client: QueryClient, keys: readonly QueryKey[]) {
  await Promise.all(keys.map(queryKey => client.invalidateQueries({ queryKey })))
}

async function findUser(username: string, signal: AbortSignal) {
  if (!userLoginRegex.test(username)) return null

  try {
    return await netStorageApi.getUserByUsername(username, signal)
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) throw error
    if (error.message === 'User not found') return null
    if (error.message !== 'Not Found') throw error
  }

  // The published API may still predate the exact username route.
  for (let page = 1; ; page++) {
    const result = await netStorageApi.listUsers({ search: username, page }, signal)
    const match = result.items.find(user => user.username === username)
    if (match || !result.has_more) return match ?? null
  }
}

export class CertificateIssueAfterRevocationError extends Error {
  constructor(cause: unknown) {
    super('Certificate issuance failed after revocation', { cause })
  }
}

async function reissueCertificate({ userId, certificateId, role }: { userId: number; certificateId: number; role: User['role'] }) {
  try {
    return await netStorageApi.reissueCertificate(userId, certificateId)
  } catch (error) {
    // Older servers only support revocation and issuance as separate requests.
    if (role === 'admin' || !(error instanceof ApiError && error.status === 404 && error.message === 'Not Found')) throw error
  }

  await netStorageApi.revokeCertificate(certificateId)
  try {
    return await netStorageApi.issueCertificate(userId)
  } catch (error) {
    throw new CertificateIssueAfterRevocationError(error)
  }
}

export const netStorageQueries = {
  identity: () => queryOptions({
    queryKey: identity,
    queryFn: ({ signal }) => netStorageApi.getIdentity(signal),
  }),
  users: (filters: UserFilters = {}) => queryOptions({
    queryKey: [...users, filters],
    queryFn: ({ signal }) => netStorageApi.listUsers(filters, signal),
  }),
  allUsers: () => queryOptions({
    queryKey: [...users, 'all'],
    queryFn: async ({ signal }) => {
      const users: User[] = []
      for (let page = 1; ; page++) {
        const result = await netStorageApi.listUsers({ page }, signal)
        users.push(...result.items)
        if (!result.has_more) return users
      }
    },
  }),
  user: (username: string) => queryOptions({
    queryKey: [...users, 'details', username],
    queryFn: ({ signal }) => findUser(username, signal),
  }),
  certificates: (userId: number) => queryOptions({
    queryKey: [...certificates, userId],
    queryFn: ({ signal }) => netStorageApi.listCertificates(userId, signal),
  }),
  tree: (path = '') => queryOptions({
    queryKey: [...trees, path],
    queryFn: ({ signal }) => netStorageApi.getTree(path, signal),
  }),
  permissions: (path = '') => queryOptions({
    queryKey: [...files, 'permissions', path],
    queryFn: ({ signal }) => netStorageApi.getPermissions(path, signal),
  }),
  grants: (userId: number) => queryOptions({
    queryKey: [...files, 'grants', userId],
    queryFn: ({ signal }) => netStorageApi.getGrants(userId, signal),
  }),
  job: (id: number, params: JobParams = {}) => queryOptions({
    queryKey: [...jobs, id, params],
    queryFn: async ({ client, queryKey, signal }) => {
      const job = await netStorageApi.getJob(id, params, signal)
      if ((job.status === 'done' || job.status === 'failed') &&
          client.getQueryData<Job>(queryKey)?.status !== job.status) {
        void invalidate(client, filesystemChanges)
      }
      return job
    },
    staleTime: 0,
    refetchInterval: ({ state }) => state.data?.status === 'queued' || state.data?.status === 'running' ? 1500 : false,
  }),
  systemStatus: () => queryOptions({
    queryKey: system,
    queryFn: ({ signal }) => netStorageApi.getSystemStatus(signal),
  }),
  audit: (filters: AuditFilters = {}) => queryOptions({
    queryKey: [...audit, filters],
    queryFn: ({ signal }) => netStorageApi.listAudit(filters, signal),
  }),
}

export const netStorageMutations = {
  createUser: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.createUser,
    onSuccess: () => invalidate(client, accountChanges),
  }),
  updateUser: (client: QueryClient) => mutationOptions({
    mutationFn: ({ id, body }: { id: number; body: UserPatch }) => netStorageApi.updateUser(id, body),
    onSuccess: (_updated, { body }) => {
      const refresh = invalidate(client, [...accountChanges, certificates, identity])
      if (!body.username) return refresh

      // The detail page follows a renamed user before the old URL is refreshed.
      void refresh
    },
  }),
  deleteUser: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.deleteUser,
    onSuccess: () => {
      // Let the detail page navigate away while the deleted record is revalidated.
      void invalidate(client, [...accountChanges, certificates])
    },
  }),
  issueCertificate: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.issueCertificate,
    onSettled: () => invalidate(client, certificateChanges),
  }),
  reissueCertificate: (client: QueryClient) => mutationOptions({
    mutationFn: reissueCertificate,
    onSettled: () => invalidate(client, certificateChanges),
  }),
  revokeCertificate: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.revokeCertificate,
    onSuccess: () => invalidate(client, certificateChanges),
  }),
  applyPermissions: (client: QueryClient) => mutationOptions({
    mutationFn: ({ draft, recursive }: { draft: PermissionsDraft; recursive: boolean }) =>
      recursive ? netStorageApi.applyPermissionsRecursively(draft) : netStorageApi.applyPermissions(draft),
    onSuccess: () => invalidate(client, queuedChanges),
  }),
  reconcilePermissions: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.reconcilePermissions,
    onSuccess: () => invalidate(client, queuedChanges),
  }),
  createDirectory: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.createDirectory,
    onSuccess: () => invalidate(client, filesystemChanges),
  }),
  renameEntry: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.renameEntry,
    onSuccess: () => invalidate(client, filesystemChanges),
  }),
  deleteEntry: (client: QueryClient) => mutationOptions({
    mutationFn: netStorageApi.deleteEntry,
    onSuccess: async (_deleted, { path }) => {
      const separator = path.lastIndexOf('/')
      const parent = separator === -1 ? '' : path.slice(0, separator)
      const name = path.slice(separator + 1)
      const parentKey = netStorageQueries.tree(parent).queryKey

      await client.cancelQueries({ queryKey: parentKey, exact: true })
      client.setQueryData(parentKey, entries => entries?.filter(entry => entry.name !== name))
      client.removeQueries({
        queryKey: trees,
        predicate: ({ queryKey }) => {
          const cachedPath = queryKey[trees.length]
          return cachedPath === path || (typeof cachedPath === 'string' && cachedPath.startsWith(`${path}/`))
        },
      })
      await invalidate(client, filesystemChanges)
    },
  }),
}
