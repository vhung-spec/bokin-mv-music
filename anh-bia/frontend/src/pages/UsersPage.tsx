import { useEffect, useState } from 'react'
import { api } from '../api'
import type { AuditRow, User } from '../api'
import { UserMenu, useAuth } from '../auth'
import { timeAgo, useToast } from '../util'

const ROLES = [
  { v: 'admin', l: 'Quản trị', d: 'Mọi việc + quản lý tài khoản, logo kênh, danh mục tên bài' },
  { v: 'editor', l: 'Người làm ảnh bìa', d: 'Tạo, sửa, xuất ảnh bìa, dùng Claude đề xuất, đặt ảnh bìa YouTube' },
  { v: 'reviewer', l: 'Người duyệt', d: 'Chỉ xem và tải ảnh bìa đã xuất' },
]

export default function UsersPage() {
  const a = useAuth()
  const toast = useToast()
  const [list, setList] = useState<User[] | null>(null)
  const [log, setLog] = useState<AuditRow[] | null>(null)
  const [f, setF] = useState({ username: '', display_name: '', password: '', role: 'editor' })
  const load = () => api.users().then(setList).catch((e) => toast(e.message, 'error'))
  useEffect(() => {
    load()
    api.audit(200).then(setLog).catch(() => setLog([]))
  }, [])
  const create = async () => {
    try {
      await api.createUser(f)
      toast('Đã tạo tài khoản', 'ok')
      setF({ username: '', display_name: '', password: '', role: 'editor' })
      load()
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  const patch = async (u: User, body: object, msg: string) => {
    try {
      await api.patchUser(u.id, body)
      toast(msg, 'ok')
      load()
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  return (
    <div className="home">
      <header className="topbar">
        <a className="brand" href="#/"><span className="logo">▣</span> Ảnh bìa YouTube</a>
        <span className="muted">Tài khoản & phân quyền</span>
        <span className="grow" />
        <UserMenu />
      </header>
      <main className="settings-main">
        {!a.auth && <p className="notice">Máy chủ đang tắt đăng nhập (<code>[auth] enabled = false</code>): ai mở được trang đều có toàn quyền.</p>}
        <section className="card">
          <h3>Thêm tài khoản</h3>
          <div className="grid4">
            <label>Tên đăng nhập<input value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} placeholder="vd: lan.duyet" /></label>
            <label>Tên hiển thị<input value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} placeholder="vd: Chị Lan" /></label>
            <label>Mật khẩu (≥ 8 ký tự)<input type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></label>
            <label>Vai trò<select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map((r) => <option key={r.v} value={r.v}>{r.l}</option>)}</select></label>
          </div>
          <p className="muted small">{ROLES.find((r) => r.v === f.role)?.d}</p>
          <button className="primary" onClick={create} disabled={!f.username || f.password.length < 8}>Tạo tài khoản</button>
        </section>
        <section className="card">
          <h3>Danh sách tài khoản</h3>
          <table className="table">
            <thead><tr><th>Tài khoản</th><th>Vai trò</th><th>Đăng nhập gần nhất</th><th>Đang đăng nhập</th><th>Trạng thái</th><th></th></tr></thead>
            <tbody>
              {list?.map((u) => (
                <tr key={u.id} className={u.active ? '' : 'muted'}>
                  <td><b>{u.display_name}</b> <span className="muted small">@{u.username}</span></td>
                  <td>
                    <select value={u.role} disabled={u.id === a.user?.id} onChange={(e) => patch(u, { role: e.target.value }, 'Đã đổi vai trò')}>
                      {ROLES.map((r) => <option key={r.v} value={r.v}>{r.l}</option>)}
                    </select>
                  </td>
                  <td className="small">{u.last_login ? timeAgo(u.last_login) : 'chưa'}</td>
                  <td className="small">{u.sessions ? `${u.sessions} máy / trình duyệt` : '—'}</td>
                  <td>{u.active ? <span className="ok">Đang dùng</span> : <span className="warn">Đã khóa</span>}</td>
                  <td className="row-end">
                    <button className="ghost small" onClick={() => {
                      const pw = prompt(`Mật khẩu mới cho ${u.username} (≥ 8 ký tự)`)
                      if (pw) patch(u, { password: pw }, 'Đã đặt lại mật khẩu')
                    }}>Đặt lại mật khẩu</button>
                    {!!u.sessions && (
                      <button className="ghost small" title="Thu hồi mọi phiên đăng nhập của tài khoản này (vd. quên đăng xuất ở máy dùng chung)"
                        onClick={() => window.confirm(`Đăng xuất ${u.username} khỏi mọi máy?`) && api.logoutAll(u.id)
                          .then((r) => {
                            toast(`Đã đăng xuất ${r.revoked} phiên`, 'ok')
                            load()
                          }).catch((e) => toast(e.message, 'error'))}>Đăng xuất mọi máy</button>
                    )}
                    {u.id !== a.user?.id && (
                      <button className="ghost small" onClick={() => patch(u, { active: !u.active }, u.active ? 'Đã khóa tài khoản' : 'Đã mở khóa')}>
                        {u.active ? 'Khóa' : 'Mở khóa'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="card">
          <h3>Nhật ký thao tác <span className="muted small">(200 mục gần nhất)</span></h3>
          {log === null ? <p className="muted">Đang tải…</p> : log.length === 0 ? <p className="muted small">Chưa có thao tác nào.</p> : (
            <table className="table">
              <thead><tr><th>Lúc</th><th>Ai</th><th>Việc</th><th>Ảnh bìa</th></tr></thead>
              <tbody>
                {log.map((r) => (
                  <tr key={r.id}>
                    <td className="small">{timeAgo(r.at)}</td>
                    <td className="small">{r.username || '—'}</td>
                    <td>{r.action}</td>
                    <td className="small">{r.thumbnail_id ? <a href={`#/sua/${r.thumbnail_id}`}>{r.thumbnail_id}</a> : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </main>
    </div>
  )
}
