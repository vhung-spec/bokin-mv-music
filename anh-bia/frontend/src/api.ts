/** Gọi API máy chủ app Ảnh bìa (cùng nguồn: /api/...). */
export class ApiError extends Error {
  status = 0
}

export async function req<T>(method: string, url: string, body?: unknown, form?: FormData): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: form ? undefined : body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
  })
  if (!res.ok) {
    let msg = `Lỗi ${res.status}`
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
      if (res.status === 401 && j.code === 'auth_required') window.dispatchEvent(new Event('anhbia-auth'))
    } catch {
      /* ignore */
    }
    const err = new ApiError(msg)
    err.status = res.status
    throw err
  }
  return (await res.json()) as T
}

export interface User {
  /** số phiên đăng nhập còn hiệu lực (chỉ có ở danh sách tài khoản) */
  sessions?: number
  id: string
  username: string
  display_name: string
  role: 'admin' | 'editor' | 'reviewer'
  role_name: string
  active: boolean
  last_login: string | null
}

export interface AuditRow {
  id: string
  at: string
  username: string | null
  action: string
  method: string
  path: string
  thumbnail_id?: string | null
  status: number
}

export const api = {
  authMe: () => req<{ auth: boolean; user: User | null; needs_setup: boolean }>('GET', '/api/auth/me'),
  login: (username: string, password: string) => req<{ user: User }>('POST', '/api/auth/login', { username, password }),
  setupAdmin: (username: string, password: string, display_name: string) =>
    req<{ user: User }>('POST', '/api/auth/setup', { username, password, display_name }),
  logout: () => req<{ ok: boolean }>('POST', '/api/auth/logout'),
  users: () => req<User[]>('GET', '/api/users'),
  createUser: (body: object) => req<User>('POST', '/api/users', body),
  patchUser: (uid: string, body: object) => req<User>('PATCH', `/api/users/${uid}`, body),
  logoutAll: (uid: string) => req<{ revoked: number }>('POST', `/api/users/${uid}/logout-all`),
  audit: (limit = 200) => req<AuditRow[] | { items: AuditRow[] }>('GET', `/api/audit?limit=${limit}`)
    .then((r) => (Array.isArray(r) ? r : r.items)),
}
