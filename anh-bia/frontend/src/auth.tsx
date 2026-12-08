import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from './api'
import type { User } from './api'

interface AuthCtx {
  auth: boolean
  user: User | null
  reload: () => Promise<void>
  logout: () => Promise<void>
  /** Có được sửa ảnh bìa không (người duyệt chỉ xem) */
  canEdit: boolean
  isAdmin: boolean
}

const Ctx = createContext<AuthCtx>({ auth: false, user: null, reload: async () => {}, logout: async () => {}, canEdit: true, isAdmin: true })
export const useAuth = () => useContext(Ctx)

export function AuthGate({ children }: { children: React.ReactNode }) {
  const [st, setSt] = useState<{ auth: boolean; user: User | null; needs_setup: boolean } | null>(null)
  const [err, setErr] = useState('')
  const reload = useCallback(async () => {
    try {
      setSt(await api.authMe())
      setErr('')
    } catch (e: any) {
      setErr(e.message)
    }
  }, [])
  useEffect(() => {
    reload()
    const f = () => reload()
    window.addEventListener('anhbia-auth', f)
    return () => window.removeEventListener('anhbia-auth', f)
  }, [reload])
  const logout = async () => {
    await api.logout().catch(() => {})
    await reload()
  }
  if (err) return <div className="center-msg error">Không kết nối được máy chủ: {err}</div>
  if (!st) return <div className="center-msg muted">Đang mở…</div>
  if (st.auth && !st.user) return <LoginPage needsSetup={st.needs_setup} onDone={reload} />
  const role = st.user?.role
  const value: AuthCtx = { auth: st.auth, user: st.user, reload, logout, canEdit: !st.auth || role !== 'reviewer', isAdmin: !st.auth || role === 'admin' }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

function LoginPage({ needsSetup, onDone }: { needsSetup: boolean; onDone: () => void }) {
  const [f, setF] = useState({ username: '', password: '', password2: '', display_name: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value })
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr('')
    if (needsSetup && f.password !== f.password2) return setErr('Hai lần nhập mật khẩu không khớp')
    setBusy(true)
    try {
      if (needsSetup) await api.setupAdmin(f.username, f.password, f.display_name)
      else await api.login(f.username, f.password)
      onDone()
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="login-wrap">
      <form className="card login" onSubmit={submit}>
        <div className="brand"><span className="logo">▣</span> Ảnh bìa YouTube</div>
        {needsSetup ? (
          <>
            <h2>Tạo tài khoản quản trị</h2>
            <p className="muted small">Lần đầu sử dụng: tạo tài khoản quản trị. Sau đó quản trị tạo tài khoản cho nhân viên làm ảnh bìa và người duyệt.</p>
            <label>Tên hiển thị<input value={f.display_name} onChange={set('display_name')} placeholder="Ví dụ: Anh Hùng" /></label>
          </>
        ) : (
          <h2>Đăng nhập</h2>
        )}
        <label>Tên đăng nhập<input autoFocus autoComplete="username" value={f.username} onChange={set('username')} placeholder="chữ thường không dấu" /></label>
        <label>Mật khẩu<input type="password" autoComplete={needsSetup ? 'new-password' : 'current-password'} value={f.password} onChange={set('password')} /></label>
        {needsSetup && <label>Nhập lại mật khẩu<input type="password" autoComplete="new-password" value={f.password2} onChange={set('password2')} /></label>}
        {err && <p className="error small">{err}</p>}
        <button className="primary big" disabled={busy || !f.username || !f.password}>{busy ? 'Đang xử lý…' : needsSetup ? 'Tạo tài khoản và vào' : 'Đăng nhập'}</button>
      </form>
    </div>
  )
}

export function UserMenu({ compact = false }: { compact?: boolean }) {
  const a = useAuth()
  if (!a.auth || !a.user) return null
  if (compact) {
    const initials = a.user.display_name.split(/\s+/).slice(-2).map((w) => w[0]).join('').toUpperCase()
    return (
      <span className="user-menu">
        <span className={`user-chip role-${a.user.role}`} title={`${a.user.display_name} (@${a.user.username}) · ${a.user.role_name}`}>{initials}</span>
        <button className="ghost small" onClick={a.logout} title="Đăng xuất">Thoát</button>
      </span>
    )
  }
  return (
    <span className="user-menu">
      {a.isAdmin && <a className="btn ghost small" href="#/tai-khoan">Tài khoản</a>}
      <span className="small" title={`@${a.user.username}`}>{a.user.display_name} <span className="tag">{a.user.role_name}</span></span>
      <button className="ghost small" onClick={a.logout}>Đăng xuất</button>
    </span>
  )
}
