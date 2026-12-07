export const usersPath = '/users'
export const userDetailsRoute = `${usersPath}/:username`

export function userDetailsPath(username: string) {
  return `${usersPath}/${encodeURIComponent(username)}`
}
